#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务工作台 → CyberEgg 外部通知桥（可选模块，默认关闭）

职责边界：
- 只做「读取工作台 HTTP /api/status → 基线 + 差异检测 → 输出标准化提醒事件」
- 不导入、不调用 CyberEgg 内部实现，也不修改工作台任何任务数据
- 只负责把结构化事件通过信号交回宿主；胶囊绘制/提示音由宿主完成

配置示例（CyberEgg 目录下 bridge.json，已被 .gitignore 忽略）：
{
  "enabled": true,
  "workbench": {
    "url": "http://127.0.0.1:8765/api/status",
    "interval_sec": 3,
    "states": ["inbox", "doing", "review"],
    "announce_baseline": false
  }
}
"""
import json
import os
import re

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply, QNetworkProxy

DEFAULT_URL = "http://127.0.0.1:8765/api/status"
DEFAULT_INTERVAL_SEC = 3
DEFAULT_STATES = ("inbox", "doing", "review")
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT_MS = 5000
INITIAL_DELAY_MS = 700
STATE_VERSION = 1

STATE_LABEL = {
    "inbox": "待处理",
    "doing": "进行中",
    "review": "待你验收",
    "done": "已完成",
    "dropped": "已搁置",
    "archive": "已归档",
}


def load_bridge_config(path):
    """读取 bridge.json；文件不存在或损坏时保持关闭，绝不影响 CyberEgg 启动。"""
    cfg = {"enabled": False, "workbench": {}}
    if not path or not os.path.exists(path):
        return cfg
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return cfg
    if not isinstance(raw, dict):
        return cfg
    wb = raw.get("workbench") if isinstance(raw.get("workbench"), dict) else {}
    enabled = bool(raw.get("enabled", False)) and bool(wb.get("enabled", True))
    url = str(wb.get("url") or DEFAULT_URL).strip()
    if not re.match(r"^https?://", url, re.I):
        url = DEFAULT_URL
    try:
        interval = int(wb.get("interval_sec", DEFAULT_INTERVAL_SEC))
    except Exception:
        interval = DEFAULT_INTERVAL_SEC
    interval = max(1, min(60, interval))
    raw_states = wb.get("states")
    if isinstance(raw_states, list):
        states = [str(s).strip() for s in raw_states if str(s).strip()]
    else:
        states = list(DEFAULT_STATES)
    if not states:
        states = list(DEFAULT_STATES)
    return {
        "enabled": enabled,
        "workbench": {
            "url": url,
            "interval_sec": interval,
            "states": states,
            "announce_baseline": bool(wb.get("announce_baseline", False)),
        },
    }


def task_sig(task):
    """任务变化签名：状态 + history 长度 + updated；与工作台 notify_watcher 的口径一致。"""
    if not isinstance(task, dict):
        return ""
    hist = task.get("history")
    hist_len = len(hist) if isinstance(hist, list) else 0
    return f"{task.get('state', '')}|{hist_len}|{task.get('updated', '')}"


def extract_tasks(payload):
    if not isinstance(payload, dict):
        raise ValueError("响应不是 JSON 对象")
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        raise ValueError("响应缺少 tasks 列表")
    return [t for t in tasks if isinstance(t, dict) and t.get("id")]


def snapshot_tasks(tasks):
    out = {}
    for t in tasks or []:
        if isinstance(t, dict) and t.get("id"):
            out[str(t["id"])] = task_sig(t)
    return out


def diff_tasks(prev, tasks, states, baseline_kind=False):
    """对比上次快照，只对当前处于关注状态的任务产出变化；prev 为 None 时视为无基线。"""
    prev = prev or {}
    watched = set(states or DEFAULT_STATES)
    changes = []
    for t in tasks or []:
        if not isinstance(t, dict) or t.get("id") is None:
            continue
        if str(t.get("state") or "") not in watched:
            continue
        tid = str(t["id"])
        sg = task_sig(t)
        if tid not in prev:
            kind = "baseline" if baseline_kind else "new"
        elif prev[tid] != sg:
            kind = "updated"
        else:
            continue
        changes.append({"kind": kind, "task": t, "old_sig": prev.get(tid, "")})
    return changes


def _short_title(title, limit=14):
    s = re.sub(r"\s+", " ", str(title or "")).strip()
    if len(s) <= limit:
        return s
    return s[:max(1, limit - 1)] + "…"


def _state_counts(changes):
    counts = {}
    for c in changes:
        st = str(c["task"].get("state") or "")
        counts[st] = counts.get(st, 0) + 1
    parts = []
    for st in ("review", "inbox", "doing", "done", "dropped"):
        if st in counts:
            label = "待你验收" if st == "review" else STATE_LABEL.get(st, st)
            parts.append(f"{label} {counts[st]}")
    return " · ".join(parts) or f"{len(changes)} 条更新"


def format_events(changes):
    """把一批任务变化合并成一条标准外部提醒事件（一次轮询最多弹一个胶囊）。"""
    if not changes:
        return []
    task_ids = [str(c["task"].get("id") or "") for c in changes]
    if len(changes) > 1:
        summary = _state_counts(changes)
        return [{
            "source": "workbench",
            "event": "batch",
            "task_ids": task_ids,
            "title": "任务工作台 · 多条任务更新",
            "body": f"共 {len(changes)} 条变化：{summary}",
            "capsule_text": f"📋 工作台有 {len(changes)} 条任务更新 · 点我查看",
            "capsule_width": 460,
            "tray_title": "任务工作台 · 任务更新",
            "tray_body": f"{len(changes)} 条任务有变化：{summary}",
            "toast_text": f"工作台有 {len(changes)} 条任务更新：{summary}",
        }]
    c = changes[0]
    t = c["task"]
    state = str(t.get("state") or "")
    label = STATE_LABEL.get(state, state or "更新")
    full_title = str(t.get("title") or t.get("id") or "未命名任务")
    short = _short_title(full_title)
    assignee = str(t.get("assignee") or "")
    if c.get("kind") == "new":
        tray_title = "任务工作台 · 新任务提醒"
        capsule = f"📋 工作台 · 新任务：{short} · 点我查看"
        toast = f"工作台新任务：{full_title}" + (f"（@{assignee}）" if assignee else "")
    elif c.get("kind") == "baseline":
        tray_title = f"任务工作台 · {label}"
        capsule = f"📋 工作台 · {label}：{short} · 点我查看"
        toast = f"工作台{label}：{full_title}" + (f"（@{assignee}）" if assignee else "")
    else:
        tray_title = "任务工作台 · 任务状态变化"
        if state == "review":
            capsule = f"📋 工作台 · 待你验收：{short} · 点我查看"
        else:
            capsule = f"📋 工作台 · {label}：{short} · 点我查看"
        toast = f"工作台任务更新：{label} · {full_title}"
    body_line = (f"@{assignee} · " if assignee else "") + label
    tray_body = f"{body_line}\n{full_title}\n{t.get('id')}"
    if len(tray_body) > 220:
        tray_body = tray_body[:219] + "…"
    return [{
        "source": "workbench",
        "event": c.get("kind") or "updated",
        "task_ids": task_ids,
        "title": tray_title,
        "body": f"{body_line}\n{full_title}",
        "capsule_text": capsule,
        "capsule_width": 460,
        "tray_title": tray_title,
        "tray_body": tray_body,
        "toast_text": toast[:180],
    }]


class WorkbenchBridge(QObject):
    """轮询工作台 HTTP API 的轻量桥接器；events_ready 输出标准化提醒事件列表。"""

    events_ready = pyqtSignal(list)
    status = pyqtSignal(bool, str)  # ok, 简短状态；仅在基线/恢复/出错变化时发，不刷日志

    def __init__(self, cfg, state_path, parent=None):
        super().__init__(parent)
        wb = (cfg or {}).get("workbench") or {}
        self.url = str(wb.get("url") or DEFAULT_URL)
        self.interval_sec = max(1, min(60, int(wb.get("interval_sec", DEFAULT_INTERVAL_SEC) or DEFAULT_INTERVAL_SEC)))
        self.states = list(wb.get("states") or DEFAULT_STATES)
        self.announce_baseline = bool(wb.get("announce_baseline", False))
        self.state_path = state_path
        self._state = self._load_state()
        self._reply = None
        self._started = False
        self._last_err = ""

        self._nam = QNetworkAccessManager(self)
        self._nam.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))

        self._timer = QTimer(self)
        self._timer.setInterval(self.interval_sec * 1000)
        self._timer.timeout.connect(self.poll_now)

        self._initial_timer = QTimer(self)
        self._initial_timer.setSingleShot(True)
        self._initial_timer.timeout.connect(self.poll_now)

        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

    def start(self):
        if self._started:
            return
        self._started = True
        self._timer.start()
        self._initial_timer.start(INITIAL_DELAY_MS)

    def stop(self):
        self._started = False
        self._timer.stop()
        self._initial_timer.stop()
        self._timeout_timer.stop()
        if self._reply is not None:
            try:
                self._reply.abort()
            except Exception:
                pass
            self._reply = None

    def _load_state(self):
        if self.state_path and os.path.exists(self.state_path):
            try:
                with open(self.state_path, encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict) and isinstance(raw.get("tasks"), dict):
                    return {
                        "version": STATE_VERSION,
                        "initialized": bool(raw.get("initialized", True)),
                        "tasks": {str(k): str(v) for k, v in raw["tasks"].items()},
                    }
            except Exception:
                pass
        return {"version": STATE_VERSION, "initialized": False, "tasks": {}}

    def _save_state(self):
        if not self.state_path:
            return
        try:
            parent = os.path.dirname(os.path.abspath(self.state_path))
            os.makedirs(parent, exist_ok=True)
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._state, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.state_path)
        except Exception:
            pass

    def poll_now(self):
        if not self._started or self._reply is not None:
            return
        req = QNetworkRequest(QUrl(self.url))
        req.setRawHeader(b"Accept", b"application/json")
        try:
            req.setTransferTimeout(REQUEST_TIMEOUT_MS)
        except Exception:
            pass
        self._reply = self._nam.get(req)
        self._reply.finished.connect(self._on_reply)
        self._timeout_timer.start(REQUEST_TIMEOUT_MS + 500)

    def _on_timeout(self):
        if self._reply is not None:
            try:
                self._reply.abort()
            except Exception:
                pass

    def _on_reply(self):
        reply = self._reply
        if reply is None:
            return
        self._reply = None
        self._timeout_timer.stop()
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise RuntimeError(reply.errorString() or "network error")
            raw = bytes(reply.readAll())
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError("响应过大")
            payload = json.loads(raw.decode("utf-8"))
            tasks = extract_tasks(payload)
            self._handle_tasks(tasks)
        except Exception as e:
            self._report_error(str(e) or e.__class__.__name__)
        finally:
            reply.deleteLater()

    def _report_error(self, msg):
        msg = str(msg)[:160]
        if msg != self._last_err:
            self._last_err = msg
            self.status.emit(False, msg)

    def _handle_tasks(self, tasks):
        cur = snapshot_tasks(tasks)
        was_err = self._last_err
        self._last_err = ""
        if not self._state.get("initialized"):
            changes = []
            if self.announce_baseline:
                changes = diff_tasks({}, tasks, self.states, baseline_kind=True)
            self._state = {"version": STATE_VERSION, "initialized": True, "tasks": cur}
            self._save_state()
            self.status.emit(True, f"baseline tasks={len(cur)}")
            if changes:
                events = format_events(changes)
                if events:
                    self.events_ready.emit(events)
            return
        prev = self._state.get("tasks") or {}
        changes = diff_tasks(prev, tasks, self.states)
        if cur != prev:
            self._state["tasks"] = cur
            self._save_state()
        if was_err:
            self.status.emit(True, f"recovered tasks={len(cur)}")
        if changes:
            events = format_events(changes)
            if events:
                self.events_ready.emit(events)
