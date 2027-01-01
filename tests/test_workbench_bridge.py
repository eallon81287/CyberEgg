import os, sys, json, copy, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import workbench_bridge as wb
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)
work = os.path.join(tempfile.gettempdir(), "cyberegg_test_workbench_bridge")
if os.path.exists(work):
    shutil.rmtree(work)
os.makedirs(work)

results = []
def chk(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail if not cond or detail else ''}")

# 1) 配置加载：缺失默认关闭；合法配置生效；坏 URL 回退默认
missing_cfg = wb.load_bridge_config(os.path.join(work, "missing.json"))
chk("bridge.json 缺失时默认关闭", missing_cfg["enabled"] is False)
cfg_path = os.path.join(work, "bridge.json")
with open(cfg_path, "w", encoding="utf-8") as f:
    json.dump({"enabled": True, "workbench": {"url": "http://127.0.0.1:8765/api/status",
                                               "interval_sec": 3, "states": ["inbox", "review"],
                                               "announce_baseline": False}}, f)
cfg = wb.load_bridge_config(cfg_path)
chk("合法 bridge.json 正确加载", cfg["enabled"] is True and cfg["workbench"]["url"].endswith("/api/status")
    and cfg["workbench"]["interval_sec"] == 3 and cfg["workbench"]["states"] == ["inbox", "review"])

# 2) 快照签名 / 提取校验
tasks0 = [
    {"id": "t1", "title": "示例任务一", "state": "review", "assignee": "doubao",
     "updated": "2027-01-01 08:00:00", "history": ["created", "moved"]},
    {"id": "t2", "title": "示例任务二", "state": "archive", "assignee": "codex",
     "updated": "2027-01-01 07:00:00", "history": ["created"]},
]
snap0 = wb.snapshot_tasks(tasks0)
chk("快照签名包含状态/history长度/updated", snap0["t1"] == "review|2|2027-01-01 08:00:00")
bad = False
try:
    wb.extract_tasks({"no_tasks": []})
except ValueError:
    bad = True
chk("异常 HTTP 响应结构会被拒绝", bad)

# 3) 纯函数差异检测：基线不报、重复不报、新任务/变化才报、非关注状态忽略
chk("相同快照不产生事件", wb.diff_tasks(snap0, tasks0, ["inbox", "doing", "review"]) == [])
sim = copy.deepcopy(tasks0)
sim.append({"id": "t3", "title": "新任务", "state": "inbox", "assignee": "doubao",
            "updated": "2027-01-01 08:01:00", "history": ["created"]})
sim[0]["history"].append("review -> done")
changes = wb.diff_tasks(snap0, sim, ["inbox", "doing", "review"])
chk("识别新任务和已关注任务变化", len(changes) == 2 and {c["kind"] for c in changes} == {"new", "updated"},
    f"changes={[(c['kind'], c['task']['id']) for c in changes]}")
sim_arch = copy.deepcopy(sim)
sim_arch[0]["state"] = "archive"
sim_arch[0]["history"].append("archived")
chk("移出关注状态的任务不产生提醒",
    [c["task"]["id"] for c in wb.diff_tasks(wb.snapshot_tasks(sim), sim_arch, ["inbox", "doing", "review"])] == [])

# 4) 事件文案合并与截断
ev_review = wb.format_events([c for c in changes if c["task"]["id"] == "t1"])[0]
chk("待验收任务生成可读胶囊文案并截断长标题",
    "待你验收" in ev_review["capsule_text"] and ev_review["capsule_text"].endswith("点我查看")
    and len(ev_review["capsule_text"]) < 60,
    ev_review["capsule_text"])
ev_batch = wb.format_events(changes)[0]
chk("同轮多条变化合并为一条摘要事件",
    "2 条任务更新" in ev_batch["capsule_text"] and ev_batch["event"] == "batch",
    ev_batch["capsule_text"])

# 5) 状态机：首轮建基线不弹；后续新任务只弹一次；状态文件持久化
state_path = os.path.join(work, "workbench_state.json")
bridge = wb.WorkbenchBridge(cfg, state_path)
emitted = []
bridge.events_ready.connect(lambda evs: emitted.extend(evs))
bridge._handle_tasks(tasks0)
chk("首轮基线不产生提醒并持久化", emitted == [] and os.path.exists(state_path)
    and json.load(open(state_path, encoding="utf-8"))["initialized"] is True)
bridge._handle_tasks(tasks0)
chk("快照不变不重复提醒", emitted == [])
bridge._handle_tasks(sim)
chk("首次发现新任务/变化弹出一条摘要", len(emitted) == 1 and emitted[0]["event"] == "batch")
emitted.clear()
bridge._handle_tasks(sim)
chk("相同变化再次轮询不重复弹出", emitted == [])
bridge2 = wb.WorkbenchBridge(cfg, state_path)
emitted2 = []
bridge2.events_ready.connect(lambda evs: emitted2.extend(evs))
bridge2._handle_tasks(sim)
chk("重启加载状态后不重复提醒", emitted2 == [])
# announce_baseline 仅用于一次性连通性测试
cfg_test = copy.deepcopy(cfg)
cfg_test["workbench"]["announce_baseline"] = True
bridge3 = wb.WorkbenchBridge(cfg_test, os.path.join(work, "state_baseline.json"))
emitted3 = []
bridge3.events_ready.connect(lambda evs: emitted3.extend(evs))
bridge3._handle_tasks(tasks0)
chk("announce_baseline 可对已有待验收任务做一次性可见测试",
    len(emitted3) == 1 and "待你验收" in emitted3[0]["capsule_text"], f"emitted={emitted3}")

fails = [r for r in results if not r[1]]
print(f"\nTOTAL={len(results)} PASS={len(results)-len(fails)} FAIL={len(fails)}")
sys.exit(1 if fails else 0)
