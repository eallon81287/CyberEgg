#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛博鸡蛋灵动岛 CyberEgg
Windows 顶部灵动岛胶囊：拖快捷方式/网址建蛋、四状态手动登记、独立周期重置、灵动岛闪烁提醒、打开/一键关闭应用，以及 Codex 全员重置追踪。
不调用个人账号业务接口、不自动领取；联网请求仅用于开启「联网获取网址图标」后的站点 favicon，以及 Codex 追踪开启时的公开重置信息接口（免 Key）。
依赖: PyQt6、pywin32（Windows 解析 .lnk 用，原生 Unicode、无子进程注入面）
"""
import copy
import ctypes
import datetime
import faulthandler
import functools
import inspect
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
from contextlib import contextmanager

from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve, QRect, QFileInfo, QSize, QUrl,
    QBuffer, QIODevice, QObject, pyqtSignal, pyqtProperty, QVariantAnimation,
    QPoint, QPointF, QRectF, QAbstractAnimation,
)
from PyQt6.QtGui import (
    QPainter, QColor, QBrush, QPen, QCursor, QAction, QPixmap, QIcon,
    QImageReader, QGuiApplication, QFont, QPainterPath, QRegion, QLinearGradient,
)
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QHBoxLayout, QVBoxLayout, QInputDialog,
    QDialog, QMenu, QScrollArea, QFrame, QSizePolicy, QFileIconProvider,
    QSystemTrayIcon, QLineEdit, QFormLayout, QDialogButtonBox,
    QGraphicsOpacityEffect, QGridLayout,
)

try:
    import workbench_bridge as wb_bridge_mod
except Exception:
    wb_bridge_mod = None

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "data.json")
BACKUP_FILE = os.path.join(APP_DIR, "data.json.bak")
LOG_FILE = os.path.join(APP_DIR, "cyber_egg.log")
FAULT_LOG_FILE = os.path.join(APP_DIR, "cyber_egg_fault.log")
ICON_DIR = os.path.join(APP_DIR, "icons")
FAVICON_FAIL_FILE = os.path.join(ICON_DIR, "_favicon_failures.json")
CODEX_TRACK_FILE = os.path.join(APP_DIR, "codex_tracker.json")
BRIDGE_CONFIG_FILE = os.path.join(APP_DIR, "bridge.json")
WORKBENCH_STATE_FILE = os.path.join(APP_DIR, "workbench_state.json")
OPEN_SESSION_FILE = os.path.join(APP_DIR, "open_sessions.json")
EXTERNAL_PEEK_W = 460             # 外部通知（如任务工作台）胶囊宽度
OPEN_STATE_POLL_MS = 2500          # 已打开应用的存活轮询间隔（决定按钮显示打开/关闭）
OPEN_STATE_CLOSING_POLL_MS = 400   # 关闭中加快轮询
OPEN_CLOSE_GRACE_SEC = 3.0         # 先优雅 WM_CLOSE，超时且无可见窗口才强制结束
OPEN_LAUNCH_GRACE_SEC = 4.0        # 点击打开后等待进程出现的宽限
OPENING_TRANSIENT_SEC = 1.2       # 网址蛋「打开中」短暂显示的时长
CODEX_POLL_INTERVAL_MS = 5 * 60 * 1000
CODEX_FETCH_TIMEOUT_MS = 30000
CODEX_MANUAL_COOLDOWN_SEC = 20
CODEX_MAX_BYTES = 256 * 1024
CODEX_INITIAL_DELAY_MS = 2500
CODEX_SOURCES = (
    {"key": "gpt-resets", "url": "https://gpt-resets.com/api/v1/status",
     "name": "GPT Resets", "home": "https://gpt-resets.com/"},
    {"key": "codex-resets", "url": "https://codex-resets.com/api/v1/status",
     "name": "Codex Resets", "home": "https://codex-resets.com/zh-CN"},
)
CODEX_ALIAS_WINDOW_SEC = 45 * 60   # 同一重置跨源别名时间窗：ID 不同但落地时间相近时按同一事件去重

__version__ = "1.0.0"
SCHEMA_VERSION = 2
MAX_HISTORY = 2000
MAX_FAVICON_BYTES = 512 * 1024
FAVICON_TIMEOUT_MS = 5000
FAVICON_FAIL_TTL_SEC = 24 * 3600
REMIND_CATCHUP_MINUTES = 30
MUTEX_NAME = r"Local\CyberEggIsland_SingleInstance_Mutex"
ERROR_ALREADY_EXISTS = 183

# 状态: pending 待领 / claimed 已领 / none 今日无蛋 / failed 失败重试
# 业务定位：每日福利/免费额度领取提醒与登记（模型保留通用目标，不限定具体平台）
STATES = {
    "pending": {"label": "待领", "color": "#2ee6c8"},
    "claimed": {"label": "已领", "color": "#f5c542"},
    "none": {"label": "无蛋", "color": "#8e8e93"},
    "failed": {"label": "重试", "color": "#ff6b6b"},
}
EMOJI_BY_STATE = {"pending": "🥚", "claimed": "🐣", "none": "🪺", "failed": "⚠️"}
# 无蛋=今日平台无奖励/无需领（不计待领）；重试=没领到需稍后跟进（计入待领与提醒）
STATE_HINTS = {
    "pending": "待领取",
    "claimed": "今日已领",
    "none": "无蛋：今日无奖励/无需领",
    "failed": "重试：未领到需跟进",
}

# ---------------- 视觉常量（仅样式与动效，不参与任何业务逻辑、不写入 data.json） ----------------
FONT_FAMILIES = ["Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Segoe UI", "sans-serif"]
FONT_LETTER_SPACING = 0.2          # 全局字距（px），统一层级观感
BODY_BG = "#000000"                # 胶囊纯黑底
CARD_BG = "#1c1c1e"                # 蛋卡片深灰
TEXT_PRIMARY = "#ffffff"
TEXT_SECONDARY = "#8e8e93"
TEXT_TERTIARY = "#636366"
ACCENT_CYAN = "#2ee6c8"
ACCENT_GOLD = "#f5c542"
ACCENT_RED = "#ff6b6b"
CARD_RADIUS = 16                   # 蛋卡片圆角
BTN_RADIUS = 16                    # 胶囊按钮圆角（= 按钮高度 32 / 2）
ICON_RADIUS_RATIO = 0.22           # 应用图标圆角裁切比例
SHADOW_MARGIN = 12                 # 窗口四周留给投影/光晕的透明边距（透明区不拦截点击）
SHADOW_LAYERS = 8                  # 投影层数
SHADOW_STEP = 1.4                  # 每层外扩像素
SHADOW_OFFSET_Y = 2                # 投影整体下移像素
PULSE_GROW_PX = 8                  # 提醒缩放脉冲：主体宽度总增量（两侧各约 4px，不超出投影边距）
ALERT_GLOW_INTERVAL_MS = 120       # 提醒边框柔化重绘间隔（约 8 FPS，仅提醒态运行）
ALERT_WAVE_PERIOD_MS = 1300        # 青↔金一次完整过渡周期（约等于两次 650ms 相位切换）
RADIUS_COLLAPSED = 20              # 收起态圆角（= 收起胶囊高度 40 / 2，全圆）
RADIUS_EXPANDED = 28               # 展开态圆角
PULSE_INTERVAL_MS = 100            # 呼吸光晕低帧率（约 10 FPS，不吃 CPU）
PULSE_PERIOD_MS = 3200             # 呼吸一次约 3.2 秒，柔和不刺眼
ROW_STAGGER_MS = 55                # 蛋卡片错落入场间隔
MAX_STAGGER_ROWS = 10              # 最多错落的行数，超出部分直接显示（性能保护）
EXPAND_MS = 420                    # 展开弹性形变时长
COLLAPSE_MS = 300                  # 收起形变时长

# QQ 式贴边收起：闲置时滑出屏幕顶端，只留 EDGE_PEEK_PX 像素高的细条（纯视觉/交互状态，不入库）
EDGE_PEEK_PX = 6
EDGE_HOVER_ZONE_PX = 16           # 细条附近的悬停保护区高度（防止滑出后因光标在细条旁被误判离开而抖动）
EDGE_HOVER_DELAY_MS = 110         # 鼠标进入细条需停留 110ms 才自动展开（路过屏幕顶端不误触发）
COLLAPSE_DELAY_MS = 500           # 鼠标离开面板后的收起延迟（单一定时器复用，不叠加多个定时器）
EXPAND_SLIDE_MS = 280             # 展开纯位移下滑时长（OutCubic 平滑减速，无过冲回弹）
COLLAPSE_SLIDE_MS = 220           # 收起纯位移上滑时长（更快离开，不拖沓）
# Codex 新重置「灵动岛」胶囊提醒：不展开整块面板，只在顶端浮出胶囊提示条，数秒后自动收回细条
CODEX_PEEK_W = 224               # 新重置/风声提醒胶囊宽度
CODEX_SCHED_PEEK_W = 380         # 预告/倒计时提醒胶囊宽度（要显示具体时间/剩余小时）
CODEX_PEEK_DURATION_MS = 9000    # 提醒胶囊停留时长
CODEX_PEEK_EXTEND_MS = 3000      # 光标停在胶囊上时的续时
CODEX_SCHED_MILESTONES = (("10h", 10 * 3600), ("5h", 5 * 3600))  # 预告重置前 10 小时、5 小时提醒
# 到期 / 每日定时提醒「灵动岛」电子屏胶囊：收起态弹出显示具体文字，不再只靠 6px 细条变色闪烁
ALERT_PEEK_W = 500               # 提醒胶囊宽度（可随屏幕宽度自动收敛）
ALERT_PEEK_H = 56                # 提醒胶囊高度（比收起态更高，突出文字）
ALERT_PEEK_DURATION_MS = 15000   # 提醒胶囊停留时长
ALERT_PEEK_EXTEND_MS = 3000      # 光标停在胶囊上时的续时

ROW_NORMAL_STYLE = (
    f"QFrame#eggRow{{background:{CARD_BG};border:1px solid rgba(255,255,255,0.06);"
    f"border-radius:{CARD_RADIUS}px;}}"
)
ROW_ALERT_STYLE = (
    # 提醒高亮：低对比深青底 + 弱描边，避免整行 1.5Hz 硬切刺眼（仅呈现，不改提醒状态机）
    "QFrame#eggRow{background:#16262a;border:1px solid rgba(46,230,200,0.28);"
    f"border-radius:{CARD_RADIUS}px;}}"
)
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
URL_SCHEME_RE = re.compile(r"(?i)^https?://")

# 右键菜单统一样式：与主界面同风格（#1c1c1e 深灰 + 细描边 + 中性高亮）；
# 父窗口透明背景下 QMenu 默认样式会全黑，必须显式给深色底+白字
MENU_STYLE = """
QMenu {
    background-color: #1c1c1e;
    color: #ffffff;
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 12px;
    padding: 6px;
    font-size: 13px;
}
QMenu::item {
    background-color: transparent;
    color: #ffffff;
    padding: 7px 26px 7px 12px;
    border-radius: 7px;
    margin: 1px 4px;
}
QMenu::item:selected {
    background-color: rgba(255,255,255,0.12);
    color: #ffffff;
}
QMenu::item:disabled {
    color: #8e8e93;
    background-color: transparent;
}
QMenu::separator {
    height: 1px;
    background-color: rgba(255,255,255,0.10);
    margin: 5px 10px;
}
QMenu::indicator {
    width: 14px;
    height: 14px;
    left: 6px;
}
QMenu::right-arrow {
    width: 8px;
    height: 8px;
    right: 10px;
}
"""

def _rgba(color_hex, alpha):
    c = QColor(color_hex)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"

_PANEL_STYLE = (
    "QPushButton{background:rgba(255,255,255,0.07);color:#f5f5f7;"
    "border:1px solid rgba(255,255,255,0.10);border-radius:17px;padding:6px 8px;"
    "font-size:12px;font-weight:600;}"
    "QPushButton:hover{background:rgba(255,255,255,0.13);border-color:rgba(255,255,255,0.22);}"
    "QPushButton:pressed{background:rgba(255,255,255,0.20);}"
)
_PANEL_PRIMARY_STYLE = (
    f"QPushButton{{background:rgba(46,230,200,0.14);color:{ACCENT_CYAN};"
    f"border:1px solid rgba(46,230,200,0.38);border-radius:17px;padding:6px 8px;"
    f"font-size:12px;font-weight:600;}}"
    "QPushButton:hover{background:rgba(46,230,200,0.24);}"
    "QPushButton:pressed{background:rgba(46,230,200,0.32);}"
)
_SOUND_ON_STYLE = (
    f"QPushButton{{background:rgba(46,230,200,0.11);color:{ACCENT_CYAN};"
    f"border:1px solid rgba(46,230,200,0.30);border-radius:17px;padding:6px 8px;"
    f"font-size:12px;font-weight:600;}}"
    "QPushButton:hover{background:rgba(46,230,200,0.20);}"
    "QPushButton:pressed{background:rgba(46,230,200,0.28);}"
)
_SOUND_OFF_STYLE = (
    "QPushButton{background:rgba(255,255,255,0.04);color:#8e8e93;"
    "border:1px solid rgba(255,255,255,0.08);border-radius:17px;padding:6px 8px;"
    "font-size:12px;font-weight:600;}"
    "QPushButton:hover{background:rgba(255,255,255,0.10);color:#e5e5ea;}"
    "QPushButton:pressed{background:rgba(255,255,255,0.16);}"
)
_OPEN_BTN_STYLE = (
    "QPushButton#openBtn{background:rgba(255,255,255,0.08);color:#e5e5ea;"
    "border:1px solid rgba(255,255,255,0.12);border-radius:16px;font-size:12px;font-weight:600;}"
    f"QPushButton#openBtn:hover{{background:{_rgba('#2ee6c8', 0.14)};color:{ACCENT_CYAN};"
    "border:1px solid rgba(46,230,200,0.50);}"
    f"QPushButton#openBtn:pressed{{background:{_rgba('#2ee6c8', 0.24)};}}"
)  # end _OPEN_BTN_STYLE
_CLOSE_BTN_STYLE = (
    "QPushButton#openBtn{background:rgba(255,107,107,0.14);color:#ff8585;"
    "border:1px solid rgba(255,107,107,0.48);border-radius:16px;font-size:12px;font-weight:600;}"
    "QPushButton#openBtn:hover{background:rgba(255,107,107,0.26);color:#ffa3a3;"
    "border:1px solid rgba(255,107,107,0.72);}"
    "QPushButton#openBtn:pressed{background:rgba(255,107,107,0.36);}"
)
_OPENING_BTN_STYLE = (
    "QPushButton#openBtn{background:rgba(46,230,200,0.10);color:#2ee6c8;"
    "border:1px solid rgba(46,230,200,0.45);border-radius:16px;font-size:12px;font-weight:600;}"
    "QPushButton#openBtn:hover{background:rgba(46,230,200,0.16);border:1px solid rgba(46,230,200,0.60);}"
    "QPushButton#openBtn:pressed{background:rgba(46,230,200,0.24);}"
)

_CODEX_MINI_BTN_STYLE = (
    "QPushButton{background:rgba(255,255,255,0.07);color:#e5e5ea;"
    "border:1px solid rgba(255,255,255,0.12);border-radius:11px;padding:1px 9px;"
    "font-size:11px;font-weight:600;}"
    "QPushButton:hover{background:rgba(46,230,200,0.16);color:#2ee6c8;border-color:rgba(46,230,200,0.45);}"
    "QPushButton:pressed{background:rgba(46,230,200,0.26);}"
    "QPushButton:disabled{color:#636366;background:rgba(255,255,255,0.03);border-color:rgba(255,255,255,0.06);}"
)
_CODEX_BADGE_STYLE_MAP = {
    "normal": f"color:{TEXT_SECONDARY};background:rgba(255,255,255,0.06);",
    "new": f"color:#000000;background:{ACCENT_CYAN};font-weight:700;",
    "sched": f"color:{ACCENT_GOLD};background:rgba(245,197,66,0.14);border:1px solid rgba(245,197,66,0.35);",
    "watch": f"color:{ACCENT_CYAN};background:rgba(46,230,200,0.12);",
}


def state_button_style(color_hex, filled=False):
    """状态按钮胶囊样式：主操作有柔和填充 + 描边，悬停/按压层次分明（不改变尺寸，避免位移抖动）。"""
    if filled:
        hover = QColor(color_hex).lighter(110).name()
        pressed = QColor(color_hex).darker(112).name()
        return (
            f"QPushButton{{background:{color_hex};color:#1a1400;border:1px solid {color_hex};"
            f"border-radius:{BTN_RADIUS}px;font-size:13px;font-weight:600;}}"
            f"QPushButton:hover{{background:{hover};border-color:{hover};}}"
            f"QPushButton:pressed{{background:{pressed};border-color:{pressed};}}"
        )
    return (
        f"QPushButton{{background:{_rgba(color_hex, 0.12)};color:{color_hex};"
        f"border:1px solid {_rgba(color_hex, 0.85)};border-radius:{BTN_RADIUS}px;"
        f"font-size:13px;font-weight:600;}}"
        f"QPushButton:hover{{background:{_rgba(color_hex, 0.22)};border-color:{color_hex};}}"
        f"QPushButton:pressed{{background:{_rgba(color_hex, 0.32)};}}"
    )


def _lerp(a, b, t):
    return a + (b - a) * t


def _mix_rgb(c1, c2, t):
    return (int(round(_lerp(c1[0], c2[0], t))),
            int(round(_lerp(c1[1], c2[1], t))),
            int(round(_lerp(c1[2], c2[2], t))))


def _btn_parts(color_hex, filled):
    c = QColor(color_hex)
    rgb = (c.red(), c.green(), c.blue())
    if filled:
        return {"border": rgb, "bg": rgb, "bg_alpha": 1.0, "text": (26, 20, 0)}
    return {"border": rgb, "bg": rgb, "bg_alpha": 0.12, "text": rgb}


def _mix_parts(p1, p2, t):
    return {
        "border": _mix_rgb(p1["border"], p2["border"], t),
        "bg": _mix_rgb(p1["bg"], p2["bg"], t),
        "bg_alpha": _lerp(p1["bg_alpha"], p2["bg_alpha"], t),
        "text": _mix_rgb(p1["text"], p2["text"], t),
    }


def _btn_style_from_parts(parts):
    b, bg, tr = parts["border"], parts["bg"], parts["text"]
    return (
        f"QPushButton{{background:rgba({bg[0]},{bg[1]},{bg[2]},{parts['bg_alpha']:.3f});"
        f"color:rgb({tr[0]},{tr[1]},{tr[2]});"
        f"border:1px solid rgba({b[0]},{b[1]},{b[2]},0.85);"
        f"border-radius:{BTN_RADIUS}px;font-size:13px;font-weight:600;}}"
        f"QPushButton:hover{{background:rgba({bg[0]},{bg[1]},{bg[2]},{min(1.0, parts['bg_alpha'] + 0.12):.3f});"
        f"border:1px solid rgb({b[0]},{b[1]},{b[2]});}}"
        f"QPushButton:pressed{{background:rgba({bg[0]},{bg[1]},{bg[2]},{min(1.0, parts['bg_alpha'] + 0.20):.3f});}}"
    )


def apply_app_font(app):
    """全局字体：微软雅黑 / 苹方回退 + 统一字距（仅样式，不影响任何功能逻辑）。"""
    try:
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, FONT_LETTER_SPACING)
        app.setFont(font)
        return True
    except Exception:
        log_exception("set app font")
        return False


def _is_gone(exc):
    """延迟回调触发时控件可能已被销毁（重建/删除），这类 RuntimeError 属正常情况，静默忽略。"""
    return isinstance(exc, RuntimeError) and "deleted" in str(exc)


def _log_unless_gone(ctx, exc):
    if not _is_gone(exc):
        log_exception(ctx)


def _safe_call(fn, ctx):
    """延迟回调安全包装：对象已销毁时静默忽略，其余异常照常记日志。"""
    try:
        fn()
    except RuntimeError as e:
        _log_unless_gone(ctx, e)
    except Exception as e:
        log_exception(ctx)


def make_menu(parent):
    m = QMenu(parent)
    m.setStyleSheet(MENU_STYLE)
    return m


def _build_logger():
    logger = logging.getLogger("cyber_egg")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        try:
            handler = RotatingFileHandler(LOG_FILE, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8")
            handler.setFormatter(logging.Formatter(
                "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
            logger.addHandler(handler)
        except Exception:
            pass
        if not logger.handlers:
            logger.addHandler(logging.NullHandler())
    return logger


_LOGGER = _build_logger()


def log(msg, level=logging.INFO):
    try:
        _LOGGER.log(level, str(msg))
    except Exception:
        pass


def log_exception(context):
    try:
        _LOGGER.error("%s\n%s", context, traceback.format_exc())
    except Exception:
        pass


def safe_slot(fn):
    """装饰 Qt 信号/定时器/事件入口：
    1) 像 Qt 原生槽函数一样按被装饰函数签名裁剪多余信号参数（例如 clicked 多带的 checked=False）；
    2) 捕获异常写完整堆栈，避免 PyQt6 把 Python 异常升级为 0xC0000409 硬退出。
    """
    try:
        params = list(inspect.signature(fn).parameters.values())
        has_var_pos = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
        max_pos = sum(1 for p in params if p.kind in (
            inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD))
        allowed_kw = {p.name for p in params if p.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)}
    except Exception:
        has_var_pos = True
        has_var_kw = True
        max_pos = 0
        allowed_kw = set()

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            call_args = args if has_var_pos else args[:max_pos]
            call_kwargs = kwargs if has_var_kw else {k: v for k, v in kwargs.items() if k in allowed_kw}
            return fn(*call_args, **call_kwargs)
        except Exception:
            log_exception(f"slot {fn.__name__} failed")
    return wrapper


def today_str():
    return datetime.date.today().isoformat()


def now_iso():
    # 保留到秒：避免 24h 周期因截断秒数提前最多 59 秒到期
    return datetime.datetime.now().isoformat(timespec="seconds")


def parse_iso(v):
    if not isinstance(v, str) or not v:
        return None
    try:
        return datetime.datetime.fromisoformat(v)
    except Exception:
        return None


def normalize_iso(v):
    d = parse_iso(v)
    return d.isoformat(timespec="seconds") if d else None


def parse_date(v):
    if not isinstance(v, str):
        return None
    try:
        return datetime.date.fromisoformat(v)
    except Exception:
        return None


def fmt_ts(v):
    d = parse_iso(v)
    return d.strftime("%m-%d %H:%M") if d else "—"


def parse_hhmm(s):
    """严格校验 24 小时 HH:MM；合法返回规范化字符串，否则返回 None。"""
    if not isinstance(s, str):
        return None
    t = s.strip()
    return t if TIME_RE.match(t) else None


def is_valid_reset_mode(mode):
    if mode == "rolling24":
        return True
    return isinstance(mode, str) and mode.startswith("daily:") and parse_hhmm(mode[6:]) is not None


def _next_daily_after(hh, mm, after_dt):
    cand = after_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if cand <= after_dt:
        cand += datetime.timedelta(days=1)
    return cand


def next_reset_at(egg):
    """下次可领时刻。claimed 状态下按上次领取时间计算；非法配置回退 rolling24 不抛异常。"""
    if not isinstance(egg, dict):
        return None
    last = parse_iso(egg.get("last_claimed_at"))
    if not last:
        return None
    mode = egg.get("reset_mode")
    if not is_valid_reset_mode(mode):
        mode = "rolling24"
    if mode.startswith("daily:"):
        hh, mm = (int(x) for x in mode[6:].split(":"))
        return _next_daily_after(hh, mm, last)
    return last + datetime.timedelta(hours=24)


def countdown_text(egg):
    nxt = next_reset_at(egg)
    if not isinstance(egg, dict) or egg.get("state") != "claimed" or not nxt:
        return ""
    try:
        left = nxt - datetime.datetime.now()
    except Exception:
        return ""
    if left.total_seconds() <= 0:
        return "已可领"
    mins = int(left.total_seconds() // 60)
    return f"还剩 {mins // 60}h{mins % 60:02d}m"


# ---------------- 原子写入与数据结构 ----------------

def atomic_write_json(path, obj, backup_path=None):
    """同目录临时文件 + fsync + os.replace 原子替换。backup_path 非空且主文件存在时原子更新备份。"""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp_path = os.path.join(directory, f".{os.path.basename(path)}.{os.getpid()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if backup_path and os.path.exists(path):
            btmp = backup_path + f".{os.getpid()}.tmp"
            try:
                shutil.copy2(path, btmp)
                os.replace(btmp, backup_path)
            finally:
                if os.path.exists(btmp):
                    try:
                        os.remove(btmp)
                    except OSError:
                        pass
        os.replace(tmp_path, path)
        return True
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def default_name_for_url(url):
    """按网址主机名推导易读默认名称（去掉 www.）。"""
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
        if host.startswith("www."):
            host = host[4:]
        return (host or "网址蛋")[:80]
    except Exception:
        return "网址蛋"


def default_data():
    return {
        "version": SCHEMA_VERSION,
        "eggs": [],
        "remind_time": "09:00",
        "sound": True,
        "fetch_favicon": True,
        "expiry_visual_alert": True,
        "streak": 0,
        "last_all_done": None,
        "streak_prev_done": None,
        "streak_prev_value": None,
        "last_reminded_date": None,
        "screen_name": "",
        "history": [],
    }


def make_egg(name, target, reset_mode="rolling24", icon_source="", account=""):
    if not is_valid_reset_mode(reset_mode):
        reset_mode = "rolling24"
    return {
        "id": uuid.uuid4().hex[:12],
        "name": str(name).strip()[:80] or "未命名",
        "target": str(target).strip(),
        "icon_source": icon_source if isinstance(icon_source, str) else "",
        "account": account if isinstance(account, str) else "",
        "state": "pending",
        "date": today_str(),
        "reset_mode": reset_mode,
        "first_claimed_at": None,
        "last_claimed_at": None,
        "state_updated_at": now_iso(),
        "claim_count": 0,
        # 当前周期是否已计过一次有效领取；撤销本次领取时按 pre_claim_* 精确回退
        "claim_counted_cycle": False,
        "pre_claim_count": None,
        "pre_claim_last_at": None,
    }


def _clean_egg(raw, used_ids):
    if not isinstance(raw, dict):
        return None
    target = raw.get("target")
    if not isinstance(target, str) or not target.strip():
        return None
    target = target.strip()
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        base = os.path.basename(urllib.parse.urlsplit(target).path) if target.lower().startswith("http") else os.path.basename(target)
        name = (os.path.splitext(base)[0] or base or "未命名").strip()
    cid = raw.get("id")
    if not isinstance(cid, str) or not cid or cid in used_ids:
        cid = uuid.uuid4().hex[:12]
        while cid in used_ids:
            cid = uuid.uuid4().hex[:12]
    used_ids.add(cid)
    state = raw.get("state") if raw.get("state") in STATES else "pending"
    mode = raw.get("reset_mode") if is_valid_reset_mode(raw.get("reset_mode")) else "rolling24"
    cc = raw.get("claim_count", 0)
    if isinstance(cc, bool) or not isinstance(cc, int) or cc < 0:
        cc = 0
    icon_source = raw.get("icon_source") if isinstance(raw.get("icon_source"), str) else ""
    account = raw.get("account") if isinstance(raw.get("account"), str) else ""
    return {
        "id": cid,
        "name": name.strip()[:80] or "未命名",
        "target": target,
        "icon_source": icon_source,
        "account": account,
        "state": state,
        "date": raw.get("date") if parse_date(raw.get("date")) else today_str(),
        "reset_mode": mode,
        "first_claimed_at": normalize_iso(raw.get("first_claimed_at")),
        "last_claimed_at": normalize_iso(raw.get("last_claimed_at")),
        "state_updated_at": normalize_iso(raw.get("state_updated_at")),
        "claim_count": cc,
        "claim_counted_cycle": raw.get("claim_counted_cycle") if isinstance(raw.get("claim_counted_cycle"), bool) else False,
        "pre_claim_count": raw.get("pre_claim_count") if (isinstance(raw.get("pre_claim_count"), int) and not isinstance(raw.get("pre_claim_count"), bool) and raw.get("pre_claim_count") >= 0) else None,
        "pre_claim_last_at": normalize_iso(raw.get("pre_claim_last_at")),
    }


def normalize_data(raw):
    """纯函数：校验根/字段类型、收敛非法值、补齐默认字段并迁移到当前 schema。返回 (clean, changed)。"""
    base = default_data()
    if not isinstance(raw, dict):
        return base, True
    raw_eggs = raw.get("eggs")
    if not isinstance(raw_eggs, list):
        raw_eggs = []
    used_ids = set()
    eggs = []
    for item in raw_eggs:
        ce = _clean_egg(item, used_ids)
        if ce is not None:
            eggs.append(ce)

    rt = parse_hhmm(raw.get("remind_time")) or "09:00"
    streak = raw.get("streak", 0)
    if isinstance(streak, bool) or not isinstance(streak, int) or streak < 0:
        streak = 0
    last_all_done = raw.get("last_all_done") if parse_date(raw.get("last_all_done")) else None
    last_reminded = raw.get("last_reminded_date") if parse_date(raw.get("last_reminded_date")) else None

    history = []
    raw_history = raw.get("history")
    if isinstance(raw_history, list):
        for h in raw_history[-MAX_HISTORY:]:
            if not isinstance(h, dict):
                continue
            hid = h.get("egg_id") if isinstance(h.get("egg_id"), str) else ""
            hat = normalize_iso(h.get("at"))
            hto = h.get("to") if h.get("to") in STATES else None
            hfrom = h.get("from") if h.get("from") in STATES else ""
            if hat and hto:
                history.append({"egg_id": hid, "at": hat, "from": hfrom, "to": hto})

    clean = {
        "version": SCHEMA_VERSION,
        "eggs": eggs,
        "remind_time": rt,
        "sound": raw["sound"] if isinstance(raw.get("sound"), bool) else True,
        "fetch_favicon": raw["fetch_favicon"] if isinstance(raw.get("fetch_favicon"), bool) else True,
        "expiry_visual_alert": raw["expiry_visual_alert"] if isinstance(raw.get("expiry_visual_alert"), bool) else True,
        "streak": streak,
        "last_all_done": last_all_done,
        "streak_prev_done": raw.get("streak_prev_done") if parse_date(raw.get("streak_prev_done")) else None,
        "streak_prev_value": raw.get("streak_prev_value") if (isinstance(raw.get("streak_prev_value"), int) and not isinstance(raw.get("streak_prev_value"), bool) and raw.get("streak_prev_value") >= 0) else None,
        "last_reminded_date": last_reminded,
        "screen_name": raw["screen_name"] if isinstance(raw.get("screen_name"), str) else "",
        "history": history,
    }
    return clean, clean != raw


def normalize_user_url(raw):
    """清理并校验用户输入的网址，返回 (规范化URL, 错误说明)。"""
    u = (raw or "").strip()
    if not u:
        return None, "网址不能为空"
    if not URL_SCHEME_RE.match(u):
        u = "https://" + u
    try:
        parts = urllib.parse.urlsplit(u)
        port = parts.port  # 触发非法端口 ValueError
    except ValueError as e:
        return None, f"网址无法解析：{e}"
    if parts.scheme.lower() not in ("http", "https"):
        return None, "只支持 http:// 或 https:// 网址"
    if parts.username is not None or parts.password is not None:
        return None, "请去掉网址中 @ 前面的账号密码后再添加"
    if not parts.hostname or any(ch.isspace() for ch in parts.netloc):
        return None, "网址缺少有效域名"
    host = parts.hostname.lower()
    host_fmt = f"[{host}]" if ":" in host and not host.startswith("[") else host
    netloc = host_fmt + (f":{port}" if port else "")
    return urllib.parse.urlunsplit((parts.scheme.lower(), netloc, parts.path or "", parts.query, parts.fragment)), None


def _safe_target_for_log(target):
    if isinstance(target, str) and target.lower().startswith(("http://", "https://")):
        try:
            p = urllib.parse.urlsplit(target)
            return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, "", ""))
        except ValueError:
            return "<url>"
    return str(target)


def _dedup_key(target, account=""):
    t = target.strip()
    suffix = f"|acct:{account.strip()}" if isinstance(account, str) and account.strip() else ""
    if t.lower().startswith(("http://", "https://")):
        norm, _ = normalize_user_url(t)
        return "url:" + (norm or t).lower() + suffix
    return "path:" + os.path.normcase(os.path.abspath(t)) + suffix


# ---------------- 快捷方式与打开目标 ----------------

def inspect_lnk(path):
    """用 pywin32 直接读 Shell Link COM，原生 Unicode、无子进程命令拼接。失败返回 None。"""
    if sys.platform != "win32" or not isinstance(path, str):
        return None
    if not path.lower().endswith(".lnk"):
        return None
    pythoncom = shell = lnk = None
    inited = False
    try:
        import pythoncom as _pc
        import win32com.client as _wcc
        pythoncom = _pc
        pythoncom.CoInitialize()
        inited = True
        shell = _wcc.Dispatch("WScript.Shell")
        lnk = shell.CreateShortcut(path)
        return {
            "target": str(lnk.TargetPath or "").strip(),
            "arguments": str(lnk.Arguments or "").strip(),
            "workdir": str(lnk.WorkingDirectory or "").strip(),
            "icon_location": str(lnk.IconLocation or "").strip(),
        }
    except Exception as e:
        log(f"resolve_lnk failed ({os.path.basename(str(path))}): {e}", logging.WARNING)
        return None
    finally:
        # 先释放 COM 引用，再配对 CoUninitialize，避免进程退出时 IUnknown 释放告警
        lnk = None
        shell = None
        if inited and pythoncom is not None:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def resolve_lnk(path):
    """解析 .lnk 目标 exe 路径（仅用于图标/展示参考），失败或空目标返回原路径。"""
    info = inspect_lnk(path)
    if info and info.get("target"):
        return info["target"]
    return path


def is_url_target(target):
    return isinstance(target, str) and target.lower().startswith(("http://", "https://"))


def open_target(target):
    """用系统默认方式打开；返回 (是否成功, 用户可读错误说明)。"""
    target = (target or "").strip() if isinstance(target, str) else ""
    if not target:
        return False, "目标为空"
    try:
        if sys.platform == "win32":
            os.startfile(target)
        elif is_url_target(target):
            import subprocess
            subprocess.Popen(["xdg-open", target])
        else:
            import subprocess
            subprocess.Popen([target])
        return True, ""
    except Exception as e:
        log(f"open failed ({_safe_target_for_log(target)}): {e}", logging.WARNING)
        if isinstance(e, FileNotFoundError):
            return False, "打不开：目标文件不存在或已被卸载"
        return False, f"打不开：{e}"


# ---------------- 应用打开/关闭：进程识别与一键关闭 ----------------

_APP_HOST_BLOCKLIST = {
    "python.exe", "pythonw.exe", "cmd.exe", "powershell.exe", "pwsh.exe",
    "wscript.exe", "cscript.exe", "rundll32.exe", "explorer.exe", "svchost.exe",
    "conhost.exe", "msiexec.exe", "regsvr32.exe",
}


def resolve_app_exe(target):
    """解析目标对应的可管理 exe 规范路径；网址/脚本/宿主程序返回 None（不提供一键关闭）。"""
    try:
        t = (target or "").strip() if isinstance(target, str) else ""
        if not t or is_url_target(t):
            return None
        path = os.path.abspath(t)
        low = path.lower()
        if low.endswith(".url") or not (low.endswith(".lnk") or low.endswith(".exe")):
            return None
        if low.endswith(".lnk"):
            info = inspect_lnk(path)
            if not info:
                return None
            exe = str(info.get("target") or "").strip()
            if not exe.lower().endswith(".exe"):
                return None
        else:
            exe = path
        exe = os.path.abspath(exe)
        if os.path.basename(exe).lower() in _APP_HOST_BLOCKLIST:
            return None
        return os.path.normcase(exe)
    except Exception:
        return None


def _win_list_process_exes():
    """枚举当前可查询进程 -> {pid: normcase(exe 绝对路径)}；非 Windows 或失败返回 {}。"""
    out = {}
    if sys.platform != "win32":
        return out
    try:
        import ctypes
        from ctypes import wintypes
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi.EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
                                        ctypes.POINTER(wintypes.DWORD)]
        psapi.EnumProcesses.restype = wintypes.BOOL
        arr = (wintypes.DWORD * 2048)()
        needed = wintypes.DWORD(0)
        if not psapi.EnumProcesses(ctypes.cast(arr, ctypes.POINTER(wintypes.DWORD)),
                                   ctypes.sizeof(arr), ctypes.byref(needed)):
            return out
        n = min(int(needed.value // ctypes.sizeof(wintypes.DWORD)), 2048)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        for i in range(n):
            pid = int(arr[i])
            if pid <= 4 or pid in out:
                continue
            h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) and buf.value:
                    out[pid] = os.path.normcase(os.path.abspath(buf.value))
            finally:
                k32.CloseHandle(h)
    except Exception:
        log_exception("enum processes")
    return out


def _win_top_windows_by_pid(pids):
    """返回 ({pid: [hwnd...]} 顶层窗口（含隐藏）, 有可见窗口的 pid 集合)。"""
    res = {}
    visible = set()
    if sys.platform != "win32":
        return res, visible
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        want = set(int(p) for p in pids)
        if not want:
            return res, visible
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [proc, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL

        def _cb(hwnd, _lparam):
            try:
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                p = int(pid.value)
                if p in want:
                    res.setdefault(p, []).append(int(hwnd))
                    if user32.IsWindowVisible(hwnd):
                        visible.add(p)
            except Exception:
                pass
            return True

        user32.EnumWindows(proc(_cb), 0)
    except Exception:
        log_exception("enum windows")
    return res, visible


def visible_window_pids(pids):
    _wins, vis = _win_top_windows_by_pid(pids)
    return vis


def post_close_to_pids(pids):
    """向匹配进程的顶层窗口发送 WM_CLOSE（优雅关闭，不抢焦点）；返回发送的窗口数。"""
    if sys.platform != "win32":
        return 0
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        wins, _vis = _win_top_windows_by_pid(pids)
        sent = 0
        for _pid, hwnds in wins.items():
            for hwnd in hwnds:
                if user32.PostMessageW(hwnd, 0x0010, 0, 0):
                    sent += 1
        return sent
    except Exception:
        log_exception("post close")
        return 0


def terminate_pids(pids):
    """强制结束匹配进程（仅优雅关闭超时且无可见确认窗口时兜底）；返回成功数。"""
    if sys.platform != "win32":
        return 0
    killed = 0
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.TerminateProcess.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        me = os.getpid()
        for pid in set(int(p) for p in pids):
            if pid <= 4 or pid == me:
                continue
            h = k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
            if not h:
                continue
            try:
                if k32.TerminateProcess(h, 1):
                    killed += 1
            finally:
                k32.CloseHandle(h)
    except Exception:
        log_exception("terminate pids")
    return killed


# ---------------- Codex 全员重置追踪（网站公开接口，免 Key） ----------------

def _utc_dt(value):
    """解析 ISO-8601（含 Z 后缀）或 Unix 时间戳为 UTC aware datetime；失败返回 None。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            ts = value / 1000.0 if value > 1e11 else float(value)
            return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
        except Exception:
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = datetime.datetime.fromisoformat(s)
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(datetime.timezone.utc)


def _fmt_local(value):
    d = _utc_dt(value)
    return d.astimezone().strftime("%m-%d %H:%M") if d is not None else "—"


def _fmt_local_hm(value):
    d = _utc_dt(value)
    return d.astimezone().strftime("%H:%M") if d is not None else "—"


def clean_codex_text(text, limit=240):
    if not isinstance(text, str):
        return ""
    s = re.sub(r"https?://t\.co/\S+", "", text)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit - 1] + "…" if len(s) > limit else s


def codex_type_label(t):
    return {
        "full": "全员重置", "regular": "全员重置",
        "banked": "储存重置", "partial": "部分重置",
    }.get(str(t or "").lower(), "额度重置")


def codex_event_key(latest):
    """跨来源同一重置去重：优先用 X 状态 ID（两个追踪站对同一公告解析出的状态 ID 相同）。"""
    url = latest.get("tweet_url") or ""
    m = re.search(r"/status(?:es)?/(\d+)", url)
    if m:
        return "tw:" + m.group(1)
    lid = str(latest.get("latest_id") or "")
    if lid.isdigit() and len(lid) >= 12:
        return "tw:" + lid
    return "at:" + str(latest.get("latest_at") or "")


def codex_message_key(prefix, tweet_id="", url="", observed_at="", *fallback):
    """预告/风声消息去重 key：优先 X 状态 ID；其次 observed_at/正文等稳定字段。"""
    tid = str(tweet_id or "").strip()
    if not tid and isinstance(url, str):
        m = re.search(r"/status(?:es)?/(\d{10,})", url)
        if m:
            tid = m.group(1)
    if tid:
        return f"{prefix}:tw:{tid}"
    obs = str(observed_at or "").strip()
    if obs:
        raw = "|".join([obs] + [str(x or "").strip() for x in fallback])
        return f"{prefix}:at:{raw[:220]}"
    if isinstance(url, str) and url.strip():
        return f"{prefix}:url:{url.strip()}"
    raw = "|".join(str(x or "").strip() for x in fallback)
    return f"{prefix}:raw:{raw[:220]}" if raw.strip("|") else ""


def codex_tweet_dt(status):
    """由推文 ID（X snowflake）还原真实发布时间；解析不了返回 None。"""
    if not isinstance(status, dict):
        return None
    url = status.get("tweet_url") or ""
    m = re.search(r"/status(?:es)?/(\d{12,})", str(url))
    tid = m.group(1) if m else ""
    if not tid:
        lid = str(status.get("latest_id") or "")
        if lid.isdigit() and len(lid) >= 12:
            tid = lid
    if not tid:
        return None
    try:
        ms = (int(tid) >> 22) + 1288834974657
        return datetime.datetime.fromtimestamp(ms / 1000.0, tz=datetime.timezone.utc)
    except Exception:
        return None


def choose_codex_status(statuses):
    """一次轮询同时拿到主备源时，选「所引用推文发布时间最新」的来源；同事件优先主源（字段更全）。"""
    valid = []
    for idx, s in enumerate(statuses or []):
        if isinstance(s, dict) and _utc_dt(s.get("latest_at")) is not None:
            valid.append((idx, s))
    if not valid:
        return None
    if len(valid) == 1:
        return valid[0][1]
    with_tweet = [(idx, s, codex_tweet_dt(s)) for idx, s in valid]
    newest_dt = max((dt for _, _, dt in with_tweet if dt is not None), default=None)
    if newest_dt is not None:
        tied = [(idx, s) for idx, s, dt in with_tweet if dt == newest_dt]
        tied.sort(key=lambda it: it[0])
        return tied[0][1]
    # 两源都没有可解析的推文 ID 时退回 latest_at 更新者，同时间主源优先
    max_latest = max(_utc_dt(s.get("latest_at")) for _, s in valid)
    for _, s in valid:
        if _utc_dt(s.get("latest_at")) == max_latest:
            return s
    return valid[0][1]


def _safe_float(v, default=0.0):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return default


def _safe_int(v, default=0):
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return default


def parse_codex_status(provider_key, raw):
    """把两个追踪站的 status JSON 归一化为纯字符串/数字结构；结构不合格抛 ValueError 供切备用源。"""
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
        raise ValueError("status JSON 根结构无效")
    meta = next((s for s in CODEX_SOURCES if s["key"] == provider_key), None) or {}
    d = raw["data"]
    lr = d.get("latest_reset")
    if not isinstance(lr, dict):
        raise ValueError("latest_reset 缺失")
    latest_at = lr.get("announced_at") or lr.get("confirmed_at")
    if _utc_dt(latest_at) is None:
        raise ValueError("latest_reset 时间无效")
    source = lr.get("source") if isinstance(lr.get("source"), dict) else {}
    tweet_url = lr.get("tweet_url") if isinstance(lr.get("tweet_url"), str) and lr.get("tweet_url") else (
        source.get("url") if isinstance(source.get("url"), str) else "")
    usable_until = lr.get("usable_until") if _utc_dt(lr.get("usable_until")) is not None else None
    announced = lr.get("announced") if isinstance(lr.get("announced"), bool) else True

    unannounced_at = None
    ur = d.get("unannounced_reset")
    if isinstance(ur, dict):
        cand = ur.get("announced_at") or ur.get("at") or ur.get("confirmed_at")
        if _utc_dt(cand) is not None:
            unannounced_at = cand

    watch_level, watch_expires_at, watch_text, watch_url = None, None, "", ""
    watch_id, watch_observed_at = "", None
    aw = d.get("active_watch")
    if isinstance(aw, dict) and (aw.get("level") or aw.get("text") or aw.get("expires_at")):
        watch_level = str(aw.get("level") or "elevated")
        watch_expires_at = aw.get("expires_at") if _utc_dt(aw.get("expires_at")) is not None else None
        watch_text = clean_codex_text(aw.get("text"), 240)
        watch_url = aw.get("tweet_url") if isinstance(aw.get("tweet_url"), str) else ""
        watch_id = str(aw.get("tweet_id") or "")
        watch_observed_at = aw.get("observed_at") if _utc_dt(aw.get("observed_at")) is not None else None

    sched_for, sched_type, sched_status, sched_text, sched_url = None, "", "", "", ""
    sched_id, sched_observed_at = "", None
    sr = d.get("scheduled_reset")
    if isinstance(sr, dict) and _utc_dt(sr.get("scheduled_for")) is not None:
        sched_for = sr.get("scheduled_for")
        sched_type = str(sr.get("reset_type") or "")
        sched_status = str(sr.get("status") or "")
        sched_text = clean_codex_text(sr.get("text"), 240)
        sched_url = sr.get("tweet_url") if isinstance(sr.get("tweet_url"), str) else ""
        sched_id = str(sr.get("tweet_id") or "")
        sched_observed_at = sr.get("observed_at") if _utc_dt(sr.get("observed_at")) is not None else None

    forecast_claim, forecast_days = None, 7
    fc = d.get("forecast")
    if isinstance(fc, dict):
        claim = _safe_float(fc.get("claim"), -1.0)
        if 0.0 <= claim <= 1.0:
            forecast_claim = claim
            days = _safe_int(fc.get("days"), _safe_int(fc.get("bound_days"), 7))
            forecast_days = min(30, max(1, days))

    st = d.get("stats") if isinstance(d.get("stats"), dict) else {}
    total = max(0, _safe_int(st.get("total"), 0))
    avg_days = round(max(0.0, _safe_float(st.get("avg_interval_days"), 0.0)), 1)
    meta_obj = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    checked_at = d.get("checked_at") or raw.get("generated_at") or meta_obj.get("generated_at")
    if _utc_dt(checked_at) is None:
        checked_at = None

    out = {
        "provider": provider_key,
        "source_name": meta.get("name", "Codex Resets"),
        "source_home": meta.get("home", "https://gpt-resets.com/"),
        "latest_id": str(lr.get("id") or ""),
        "latest_at": latest_at,
        "reset_type": str(lr.get("reset_type") or "full"),
        "usable_until": usable_until,
        "announced": announced,
        "text": clean_codex_text(lr.get("text"), 400),
        "tweet_url": tweet_url,
        "total": total,
        "avg_days": avg_days,
        "forecast_days": forecast_days,
        "forecast_claim": forecast_claim,
        "unannounced_at": unannounced_at,
        "watch_level": watch_level,
        "watch_expires_at": watch_expires_at,
        "watch_text": watch_text,
        "watch_url": watch_url,
        "watch_id": watch_id,
        "watch_observed_at": watch_observed_at,
        "sched_for": sched_for,
        "sched_type": sched_type,
        "sched_status": sched_status,
        "sched_text": sched_text,
        "sched_url": sched_url,
        "sched_id": sched_id,
        "sched_observed_at": sched_observed_at,
        "checked_at": checked_at,
    }
    out["event_key"] = codex_event_key(out)
    return out


def build_codex_view(status, now_utc, unread=False, loading=False, error="", last_ok_at=None):
    """纯函数：由状态生成卡片各标签文本与视觉级别，不碰任何 Qt 控件。"""
    now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if not status:
        return {
            "badge_text": "同步中" if loading else ("离线" if error else "未连接"),
            "badge_kind": "watch" if loading else "normal",
            "line1": "正在获取 Codex 全员重置状态…" if loading or not error else "Codex 重置状态暂不可用",
            "stats_text": "",
            "line3": error if error else "连接追踪网站中（首次约需十几秒）",
            "l3_tone": "error" if error else "muted",
            "tooltip": "数据来源：GPT Resets / Codex Resets 公开接口（免 Key）。个人 5 小时/每周窗口倒计时无全球统一时间。",
        }
    latest_dt = _utc_dt(status.get("latest_at")) or now_utc
    days_since = max(0.0, (now_utc - latest_dt).total_seconds() / 86400.0)
    if unread:
        badge_text, badge_kind = "新重置已落地", "new"
    elif status.get("sched_for"):
        badge_text, badge_kind = "有定时预告", "sched"
    elif status.get("watch_level"):
        badge_text, badge_kind = "重置风声", "watch"
    elif status.get("unannounced_at"):
        badge_text, badge_kind = "未官宣重置", "watch"
    else:
        badge_text, badge_kind = ("今天已重置" if days_since < 0.04 else f"距上次 {days_since:.1f}天"), "normal"

    rtype = status.get("reset_type")
    if rtype == "banked" and status.get("usable_until"):
        line1 = f"储存重置 · 有效至 {_fmt_local(status.get('usable_until'))}"
    else:
        line1 = f"最近：{_fmt_local(status.get('latest_at'))} · {codex_type_label(rtype)}"

    stats_parts = [f"均{status.get('avg_days', 0.0):.1f}天"]
    if status.get("forecast_claim") is not None:
        pct = int(round(float(status["forecast_claim"]) * 100))
        stats_parts.append(f"{status.get('forecast_days', 7)}天概率 {pct}%")
    elif status.get("total"):
        stats_parts.append(f"累计 {status['total']} 次")
    stats_text = " · ".join(stats_parts)

    last_sync_hm = _fmt_local_hm(last_ok_at) if last_ok_at else _fmt_local_hm(status.get("checked_at"))
    if error and last_ok_at:
        line3, l3_tone = f"离线缓存 · {last_sync_hm} 更新（源暂不可达）", "muted"
    elif loading:
        line3, l3_tone = f"正在同步最新信号…（当前为 {last_sync_hm} 数据）", "muted"
    elif status.get("sched_for"):
        line3, l3_tone = f"预告：{_fmt_local(status['sched_for'])} 重置（待官方确认）", "signal"
    elif status.get("watch_level"):
        lvl_cn = "较强" if status.get("watch_level") == "strong" else "一般"
        line3, l3_tone = f"风声：{lvl_cn}观察信号（非官方承诺）", "signal"
    elif status.get("unannounced_at"):
        line3, l3_tone = f"社区监测到未官宣重置（{_fmt_local(status['unannounced_at'])}）", "signal"
    else:
        line3, l3_tone = f"来源 {status.get('source_name', 'GPT Resets')} · {last_sync_hm} 已同步", "muted"

    tt_lines = [
        f"来源：{status.get('source_name')}（{status.get('source_home')}，CC BY 4.0）",
        f"最近重置时间（本机本地时区）：{_fmt_local(status.get('latest_at'))} · 类型：{codex_type_label(rtype)}",
        f"平均间隔 {status.get('avg_days', 0.0):.1f} 天 · 追踪累计 {status.get('total', 0)} 次",
    ]
    if status.get("forecast_claim") is not None:
        tt_lines.append(f"{status.get('forecast_days', 7)} 天历史频率参考概率：{int(round(status['forecast_claim']*100))}%（模型估算，非官方承诺）")
    if status.get("usable_until"):
        tt_lines.append(f"储存重置有效期至（本地时间）：{_fmt_local(status.get('usable_until'))}（需在 Codex 用量页或 /usage 手动使用）")
    if status.get("text"):
        tt_lines.append(f"原推内容：{status['text']}")
    tt_lines.append("个人 5h/每周窗口重置时间因人而异，请在 Codex /status 或用量页查看；本卡片追踪官方额外全员重置。")
    if error:
        tt_lines.append(f"最近同步异常：{error}（显示缓存数据）")
    return {
        "badge_text": badge_text, "badge_kind": badge_kind,
        "line1": line1, "stats_text": stats_text, "line3": line3,
        "l3_tone": l3_tone, "tooltip": "\n".join(tt_lines),
    }


class CodexTrackerCore:
    """独立持久化 codex_tracker.json：不动 data.json；首次仅建基线不报警；跨来源按推文 ID/时间去重。"""

    def __init__(self, path=None):
        self.path = path or CODEX_TRACK_FILE
        self.data = {
            "version": 2, "enabled": True, "notify_new": True,
            "seen_key": "", "seen_at": "", "unread": False,
            "cache": None, "last_ok_at": None,
            # 预告/风声消息提醒：独立于最近一次重置；sched_reminded 记录当前预告已提醒的节点
            "sched_key": "", "sched_for": "", "sched_reminded": [], "watch_key": "",
            "messages_initialized": False,
        }
        self._load()

    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                return
            if isinstance(raw.get("enabled"), bool):
                self.data["enabled"] = raw["enabled"]
            if isinstance(raw.get("notify_new"), bool):
                self.data["notify_new"] = raw["notify_new"]
            for k in ("seen_key", "seen_at", "sched_key", "sched_for", "watch_key"):
                if isinstance(raw.get(k), str):
                    self.data[k] = raw[k]
            # 兼容旧版 codex_tracker.json：没有预告/风声字段时沿用默认值
            reminded = raw.get("sched_reminded")
            if isinstance(reminded, list):
                valid_ms = {k for k, _ in CODEX_SCHED_MILESTONES}
                self.data["sched_reminded"] = [m for m in reminded if m in valid_ms]
            if isinstance(raw.get("messages_initialized"), bool):
                self.data["messages_initialized"] = raw["messages_initialized"]
            if isinstance(raw.get("unread"), bool):
                self.data["unread"] = raw["unread"]
            if isinstance(raw.get("cache"), dict):
                self.data["cache"] = raw["cache"]
            if isinstance(raw.get("last_ok_at"), str):
                self.data["last_ok_at"] = raw["last_ok_at"]
        except Exception as e:
            log(f"codex_tracker load failed: {e}; using defaults", logging.WARNING)

    def _save(self):
        try:
            atomic_write_json(self.path, self.data)
            return True
        except Exception:
            log_exception("save codex_tracker.json")
            return False

    def set_enabled(self, flag):
        flag = bool(flag)
        if self.data["enabled"] == flag:
            return True
        self.data["enabled"] = flag
        if not flag:
            self.data["unread"] = False
        return self._save()

    def set_notify_new(self, flag):
        flag = bool(flag)
        if self.data["notify_new"] == flag:
            return True
        self.data["notify_new"] = flag
        if not flag:
            self.data["unread"] = False
        return self._save()

    def mark_read(self):
        if not self.data.get("unread"):
            return True
        self.data["unread"] = False
        return self._save()

    def apply_status(self, status):
        """返回 (is_new_reset, accepted)。旧于缓存超过 45 分钟的迟到/落后响应直接忽略。"""
        latest_dt = _utc_dt(status.get("latest_at"))
        cache_dt = _utc_dt((self.data.get("cache") or {}).get("latest_at"))
        if latest_dt is None:
            return False, False
        if cache_dt is not None and latest_dt < cache_dt - datetime.timedelta(minutes=45):
            return False, False

        seen_key = self.data.get("seen_key") or ""
        seen_dt = _utc_dt(self.data.get("seen_at"))
        key = status.get("event_key") or codex_event_key(status)
        is_new = False
        if not seen_key:
            # 首次启动：把当前最近一次重置设为基线，绝不拿几天前旧闻触发提醒
            self.data["seen_key"] = key
            self.data["seen_at"] = status.get("latest_at") or ""
        elif key != seen_key:
            near_seen = (seen_dt is not None and
                         abs((latest_dt - seen_dt).total_seconds()) <= CODEX_ALIAS_WINDOW_SEC)
            if near_seen:
                # 同一重置在不同来源可能挂不同推文或落地占位 ID：时间窗内视为同一事件，不重复提醒。
                # 若新来源指向更新的推文（如主源占位还挂着旧推文），静默升级缓存与已读键，不响铃不弹窗。
                cache_tweet = codex_tweet_dt(self.data.get("cache") or {})
                new_tweet = codex_tweet_dt(status)
                if new_tweet is not None and (cache_tweet is None or new_tweet > cache_tweet):
                    self.data["seen_key"] = key
                    self.data["seen_at"] = status.get("latest_at") or ""
                    self.data["cache"] = copy.deepcopy(status)
                self.data["last_ok_at"] = datetime.datetime.now().isoformat(timespec="seconds")
                self._save()
                return False, True
            if latest_dt >= seen_dt - datetime.timedelta(seconds=CODEX_ALIAS_WINDOW_SEC):
                is_new = True
                self.data["seen_key"] = key
                self.data["seen_at"] = status.get("latest_at") or ""
                if self.data.get("notify_new", True):
                    self.data["unread"] = True

        self.data["cache"] = copy.deepcopy(status)
        self.data["last_ok_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        self._save()
        return is_new, True

    def check_schedule_countdown(self, now_utc=None):
        """检查当前有效预告是否进入 T-10h / T-5h 窗口；每个节点只提醒一次，并落盘防重启重复。"""
        sched_for = self.data.get("sched_for") or ""
        sched_dt = _utc_dt(sched_for)
        if sched_dt is None:
            return []
        now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
        remaining = (sched_dt - now_utc).total_seconds()
        if remaining <= 0:
            return []
        # 只取“当前所在窗口”的最近一个节点：若睡过了 10h，到了 5h 窗口只补发当前有效的 5h，不连发旧节点
        milestone = None
        if CODEX_SCHED_MILESTONES[1][1] < remaining <= CODEX_SCHED_MILESTONES[0][1]:
            milestone = CODEX_SCHED_MILESTONES[0][0]
        elif 0 < remaining <= CODEX_SCHED_MILESTONES[1][1]:
            milestone = CODEX_SCHED_MILESTONES[1][0]
        if milestone is None:
            return []
        reminded = list(self.data.get("sched_reminded") or [])
        if milestone in reminded:
            return []
        reminded.append(milestone)
        self.data["sched_reminded"] = reminded
        self._save()
        hours = max(1, int(math.ceil(remaining / 3600.0)))
        return [{"milestone": milestone, "sched_for": sched_for,
                 "remaining_sec": remaining, "hours": hours}]

    def apply_messages(self, status, now_utc=None, include_countdown=True):
        """处理「有明确时间的重置预告」与「重置风声」消息。

        返回事件字典：scheduled_new（新预告消息即时提醒）、watch_new（新风声消息即时提醒）、
        countdowns（T-10h/T-5h 倒计时提醒列表）。首次见到某类消息只建基线不即时提醒；
        预告状态与已提醒节点持久化到 codex_tracker.json，重启不重复提醒。
        """
        status = status if isinstance(status, dict) else {}
        now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
        events = {"scheduled_new": False, "watch_new": False, "countdowns": []}
        changed = False
        was_initialized = bool(self.data.get("messages_initialized"))
        if not was_initialized:
            # 旧版升级/首次运行的首轮只建消息基线；之后哪怕第一条预告/风声出现也要即时提醒
            self.data["messages_initialized"] = True
            changed = True

        sched_for = status.get("sched_for")
        sched_dt = _utc_dt(sched_for)
        if sched_dt is not None:
            key = codex_message_key(
                "sched", status.get("sched_id"), status.get("sched_url"),
                status.get("sched_observed_at"), sched_for,
                status.get("sched_type"), status.get("sched_text"))
            prev_key = self.data.get("sched_key") or ""
            if key and key != prev_key:
                remaining = (sched_dt - now_utc).total_seconds()
                self.data["sched_key"] = key
                self.data["sched_for"] = sched_for
                self.data["sched_reminded"] = []
                changed = True
                if was_initialized:
                    events["scheduled_new"] = True
                    # 新预告到达时若已进入倒计时窗口，即时消息本身已告知准确时间，不叠加同刻倒计时
                    if remaining <= CODEX_SCHED_MILESTONES[0][1]:
                        self.data["sched_reminded"].append("10h")
                    if remaining <= CODEX_SCHED_MILESTONES[1][1]:
                        self.data["sched_reminded"].append("5h")
            else:
                prev_for = self.data.get("sched_for") or ""
                prev_dt = _utc_dt(prev_for)
                if prev_dt != sched_dt:
                    self.data["sched_for"] = sched_for
                    if prev_dt is not None:
                        # 同一条消息后续改口改了时间：按新时间重排 10h/5h 节点
                        self.data["sched_reminded"] = []
                    changed = True
        else:
            # API 已不再给出预告（取消/已落地/过期）：清空有效时间；保留 sched_key 防旧源反复抖动静默重报
            if self.data.get("sched_for"):
                self.data["sched_for"] = ""
                changed = True

        watch_key = ""
        if status.get("watch_level") or status.get("watch_url") or status.get("watch_text"):
            watch_key = codex_message_key(
                "watch", status.get("watch_id"), status.get("watch_url"),
                status.get("watch_observed_at"), status.get("watch_level"),
                status.get("watch_expires_at"), status.get("watch_text"))
            prev_watch = self.data.get("watch_key") or ""
            if watch_key and watch_key != prev_watch:
                self.data["watch_key"] = watch_key
                changed = True
                if was_initialized:
                    events["watch_new"] = True

        if changed:
            self._save()
        if include_countdown:
            events["countdowns"] = self.check_schedule_countdown(now_utc=now_utc)
        return events


class CodexStatusFetcher(QObject):
    """基于 QNetworkAccessManager 的非阻塞拉取：每轮并行核对主备两源，汇总后只回传一个最优结果。"""

    done = pyqtSignal(bool, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)
        self._replies = {}        # QNetworkReply -> bytearray 响应缓冲
        self._pending = 0
        self._results = []
        self._last_err = ""
        self._stopped = False

    @property
    def busy(self):
        return self._pending > 0

    def start(self):
        if self._stopped or self.busy:
            return False
        self._results = []
        self._last_err = ""
        sources = list(CODEX_SOURCES)
        self._pending = len(sources)
        for src in sources:
            self._launch(src)
        return True

    def abort_all(self):
        self._stopped = True
        self._pending = 0
        self._results = []
        replies = list(self._replies.keys())
        self._replies.clear()
        for r in replies:
            try:
                r.abort()
                r.deleteLater()
            except Exception:
                pass

    def _abort_if_stuck(self, reply):
        if reply in self._replies and not reply.isFinished():
            log("codex request watchdog abort", logging.WARNING)
            reply.abort()

    def _complete_one(self, status, err):
        if status is not None:
            self._results.append(status)
        if err:
            self._last_err = err
            log(f"codex fetch source failed: {err}", logging.WARNING)
        if self._pending > 0:
            self._pending -= 1
        if self._pending == 0:
            self._emit_result()

    def _emit_result(self):
        if self._stopped:
            return
        results = self._results
        self._results = []
        if results:
            best = choose_codex_status(results)
            if best is not None:
                self.done.emit(True, best, "")
                return
        self.done.emit(False, None, self._last_err or "网络请求失败")

    def _launch(self, src):
        if self._stopped:
            return
        req = QNetworkRequest(QUrl(src["url"]))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "CyberEgg-CodexTracker/1.0")
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setTransferTimeout(CODEX_FETCH_TIMEOUT_MS)
        try:
            reply = self.nam.get(req)
        except Exception as e:
            self._complete_one(None, f"{src['name']} 启动请求失败：{e}")
            return
        buf = bytearray()
        self._replies[reply] = buf

        @safe_slot
        def on_ready_read(r=reply, b=buf):
            if r not in self._replies:
                return
            while r.bytesAvailable() > 0:
                raw_chunk = r.read(65536)
                if not raw_chunk:
                    break
                chunk = bytes(raw_chunk)
                if not chunk:
                    break
                b.extend(chunk)
                if len(b) > CODEX_MAX_BYTES:
                    r.abort()
                    break

        @safe_slot
        def on_finished(r=reply, s=src, b=buf):
            self._on_finished(r, s, b)

        reply.readyRead.connect(on_ready_read)
        reply.finished.connect(on_finished)
        QTimer.singleShot(CODEX_FETCH_TIMEOUT_MS + 8000, lambda r=reply: self._abort_if_stuck(r))

    def _on_finished(self, reply, src, buf):
        stored = self._replies.pop(reply, None)
        if stored is None or self._stopped:
            try:
                reply.deleteLater()
            except Exception:
                pass
            return
        try:
            err = reply.error()
            err_text = reply.errorString()
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if len(buf) <= CODEX_MAX_BYTES:
                remaining = max(0, CODEX_MAX_BYTES + 1 - len(buf))
                tail = reply.read(remaining)
                if tail:
                    buf.extend(bytes(tail))
        except Exception as e:
            err = QNetworkReply.NetworkError.UnknownNetworkError
            err_text = str(e)
            status = None
            log_exception("codex reply read tail")
        body = bytes(buf)
        try:
            reply.deleteLater()
        except Exception:
            pass

        http_ok = (status is None or 200 <= int(status) < 300)
        if err == QNetworkReply.NetworkError.NoError and http_ok and 0 < len(body) <= CODEX_MAX_BYTES:
            try:
                raw = json.loads(body.decode("utf-8"))
                parsed = parse_codex_status(src["key"], raw)
                self._complete_one(parsed, "")
                return
            except Exception as e:
                self._complete_one(None, f"{src['name']} 数据格式异常：{e}")
                return
        if status == 429:
            msg = f"{src['name']} 限流（HTTP 429）"
        elif status is not None and int(status) >= 400:
            msg = f"{src['name']} 服务异常（HTTP {int(status)}）"
        else:
            msg = f"{src['name']} 连接失败（{err_text or '网络超时'}）"
        self._complete_one(None, msg)


# ---------------- 图标缓存与异步 favicon ----------------

_icon_cache = {}  # (icon_key, logical_size, dpr_key) -> QPixmap | None


def _icon_cache_path(key):
    return os.path.join(ICON_DIR, hashlib.md5(key.encode("utf-8")).hexdigest() + ".png")


def url_icon_host(target):
    try:
        p = urllib.parse.urlsplit(target)
        if not p.hostname:
            return None
        host = p.hostname.lower()
        host_fmt = f"[{host}]" if ":" in host and not host.startswith("[") else host
        return host_fmt + (f":{p.port}" if p.port else "")
    except ValueError:
        return None


def resolve_icon_source(egg):
    """返回本地图标来源文件路径；目标不存在返回 None。"""
    if not isinstance(egg, dict):
        return None
    target = (egg.get("target") or "").strip()
    if not target or is_url_target(target):
        return None
    icon_source = egg.get("icon_source")
    if isinstance(icon_source, str) and icon_source and os.path.exists(icon_source):
        return icon_source
    if target.lower().endswith(".lnk"):
        resolved = resolve_lnk(target)
        if resolved and resolved != target and os.path.exists(resolved):
            return resolved
    return target if os.path.exists(target) else None


def icon_cache_key(egg):
    if not isinstance(egg, dict):
        return None
    target = (egg.get("target") or "").strip()
    if is_url_target(target):
        host = url_icon_host(target)
        return f"favicon:{host.lower()}" if host else None
    src = resolve_icon_source(egg)
    return f"file:{os.path.normcase(os.path.abspath(src))}" if src else None


def _prepare_display_pixmap(src_pix, size, dpr):
    if src_pix is None or src_pix.isNull():
        return None
    dpr = float(dpr or 1.0)
    out_px = max(1, int(round(size * dpr)))
    scaled = src_pix.scaled(out_px, out_px, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
    canvas = QPixmap(out_px, out_px)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    # 应用图标圆角裁切：仅显示样式，不改变图标提取/缓存逻辑
    radius = max(2.0, out_px * ICON_RADIUS_RATIO)
    clip = QPainterPath()
    clip.addRoundedRect(0.0, 0.0, float(out_px), float(out_px), radius, radius)
    p.setClipPath(clip)
    p.drawPixmap((out_px - scaled.width()) // 2, (out_px - scaled.height()) // 2, scaled)
    p.end()
    canvas.setDevicePixelRatio(dpr)
    return canvas


def _decode_favicon_pixmap(data):
    try:
        buf = QBuffer()
        buf.setData(data)
        if not buf.open(QIODevice.OpenModeFlag.ReadOnly):
            return None
        reader = QImageReader(buf)
        sz = reader.size()
        if sz.isValid() and (sz.width() <= 0 or sz.height() <= 0 or sz.width() > 1024 or sz.height() > 1024):
            return None
        img = reader.read()
        buf.close()
        if img.isNull():
            return None
        return QPixmap.fromImage(img)
    except Exception:
        log_exception("decode favicon image")
        return None


def get_egg_pixmap(egg, size=36, dpr=1.0, fetcher=None):
    """非阻塞取图标：内存/磁盘缓存命中立即返回；未缓存的网址蛋交给 fetcher 异步拉取，失败回退 None。"""
    key = icon_cache_key(egg)
    if not key:
        return None
    dpr_key = round(float(dpr or 1.0), 3)
    mem_key = (key, size, dpr_key)
    if mem_key in _icon_cache:
        return _icon_cache[mem_key]

    cache_file = _icon_cache_path(key)
    pix = None
    if os.path.exists(cache_file):
        try:
            if os.path.getsize(cache_file) > 0:
                raw = QPixmap(cache_file)
                if not raw.isNull():
                    pix = _prepare_display_pixmap(raw, size, dpr_key)
        except Exception:
            log_exception(f"load cached icon {key}")

    if pix is None and key.startswith("favicon:") and fetcher is not None:
        fetcher.request_favicon(key)

    if pix is None and key.startswith("file:"):
        src = key[5:]
        try:
            if os.path.exists(src):
                os.makedirs(ICON_DIR, exist_ok=True)
                icon = QFileIconProvider().icon(QFileInfo(src))
                if not icon.isNull():
                    base = icon.pixmap(QSize(64, 64))
                    if not base.isNull():
                        try:
                            base.save(cache_file, "PNG")
                        except Exception:
                            log_exception("save local icon cache")
                        pix = _prepare_display_pixmap(base, size, dpr_key)
        except Exception:
            log_exception(f"extract local icon {src}")

    _icon_cache[mem_key] = pix
    return pix


class FaviconFetcher(QObject):
    """基于 QNetworkAccessManager 的非阻塞 favicon 下载：仅 HTTPS、限大小/限时、带 24h 失败负缓存。"""

    done = pyqtSignal(str, bool)

    def __init__(self, parent=None, enabled_getter=None):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)
        self._inflight = set()
        self._failures = self._load_failures()
        self.enabled_getter = enabled_getter or (lambda: True)

    def _load_failures(self):
        try:
            with open(FAVICON_FAIL_FILE, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                now = time.time()
                return {k: ts for k, ts in raw.items()
                        if isinstance(ts, (int, float)) and now - ts < FAVICON_FAIL_TTL_SEC}
        except FileNotFoundError:
            pass
        except Exception:
            log_exception("load favicon negative cache")
        return {}

    def _save_failures(self):
        try:
            atomic_write_json(FAVICON_FAIL_FILE, self._failures)
        except Exception:
            log_exception("save favicon negative cache")

    def request_favicon(self, key):
        if not key.startswith("favicon:") or not self.enabled_getter() or key in self._inflight:
            return
        ts = self._failures.get(key)
        if ts is not None and time.time() - ts < FAVICON_FAIL_TTL_SEC:
            return
        host = key.split(":", 1)[1]
        url = f"https://{host}/favicon.ico"
        req = QNetworkRequest(QUrl(url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "CyberEgg/1.0")
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setTransferTimeout(FAVICON_TIMEOUT_MS)
        try:
            reply = self.nam.get(req)
        except Exception:
            log_exception(f"favicon request start {host}")
            self._failures[key] = time.time()
            self._save_failures()
            return

        self._inflight.add(key)
        buf = bytearray()

        @safe_slot
        def on_ready_read():
            while reply.bytesAvailable() > 0:
                chunk = bytes(reply.read(65536))
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > MAX_FAVICON_BYTES:
                    log(f"favicon too large, abort {host}", logging.WARNING)
                    reply.abort()
                    break

        @safe_slot
        def on_finished():
            ok = False
            try:
                if len(buf) <= MAX_FAVICON_BYTES:
                    remaining = max(0, MAX_FAVICON_BYTES + 1 - len(buf))
                    buf.extend(bytes(reply.read(remaining)))
                err = reply.error()
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                http_ok = (status is None or 200 <= int(status) < 300)
                if err == QNetworkReply.NetworkError.NoError and http_ok and 0 < len(buf) <= MAX_FAVICON_BYTES:
                    pix = _decode_favicon_pixmap(bytes(buf))
                    if pix is not None:
                        os.makedirs(ICON_DIR, exist_ok=True)
                        if pix.save(_icon_cache_path(key), "PNG"):
                            for mk in [k for k in _icon_cache if k[0] == key]:
                                _icon_cache.pop(mk, None)
                            self._failures.pop(key, None)
                            self._save_failures()
                            ok = True
            except Exception:
                log_exception(f"favicon decode failed {host}")
            finally:
                self._inflight.discard(key)
                reply.deleteLater()

            if not ok:
                self._failures[key] = time.time()
                self._save_failures()
            log(f"favicon {'ok' if ok else 'failed'} host={host}")
            self.done.emit(key, ok)

        reply.readyRead.connect(on_ready_read)
        reply.finished.connect(on_finished)


def cleanup_orphan_icons(eggs):
    """清理不再被任何蛋引用的图标 PNG，保留负缓存文件等非目标文件。"""
    try:
        os.makedirs(ICON_DIR, exist_ok=True)
        expected = set()
        for egg in eggs:
            key = icon_cache_key(egg)
            # file key 可能因 lnk 暂不可达算不出，额外保留当前 target 原串 key 防误删
            raw_target = (egg.get("target") or "").strip()
            raw_key = f"file:{os.path.normcase(os.path.abspath(raw_target))}" if raw_target and not is_url_target(raw_target) else ""
            for k in (key, raw_key):
                if k:
                    expected.add(hashlib.md5(k.encode("utf-8")).hexdigest() + ".png")
        removed = 0
        for fn in os.listdir(ICON_DIR):
            if fn.endswith(".png") and fn not in expected:
                try:
                    os.remove(os.path.join(ICON_DIR, fn))
                    removed += 1
                except OSError:
                    pass
        if removed:
            log(f"cleaned {removed} orphan icon caches")
    except Exception:
        log_exception("cleanup orphan icons")


# ---------------- 持久化 Store ----------------

class Store:
    def __init__(self, data_file=None, backup_file=None):
        self.data_file = data_file or DATA_FILE
        self.backup_file = backup_file or BACKUP_FILE
        self.data = default_data()
        self.load_error = None
        self.last_save_error = None
        self.protect_corrupt = False
        self.recovered_from_backup = False
        self._pending_migration_save = False
        self._main_file_trusted = False
        self.load()
        self.migrate()
        self.apply_expiry()

    # ---- 读写基础 ----
    def _read_and_normalize(self, path):
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict) or not isinstance(raw.get("eggs"), list):
            raise ValueError("data.json 根节点不是对象或缺少 eggs 数组")
        return normalize_data(raw)

    def _archive_corrupt_main(self):
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        dst = self.data_file + f".corrupt-{ts}"
        try:
            shutil.copy2(self.data_file, dst)
            log(f"archived unreadable data.json to {os.path.basename(dst)}", logging.WARNING)
            return True
        except Exception:
            log_exception("archive corrupt data.json")
            return False

    def load(self):
        if not os.path.exists(self.data_file):
            return
        try:
            clean, changed = self._read_and_normalize(self.data_file)
            self.data = clean
            self._main_file_trusted = True
            self._pending_migration_save = changed
            return
        except Exception as e:
            self.load_error = str(e)
            log(f"load failed ({e}); trying backup", logging.ERROR)

        archived = self._archive_corrupt_main()
        if os.path.exists(self.backup_file):
            try:
                clean_bak, _ = self._read_and_normalize(self.backup_file)
                self.data = clean_bak
                self.recovered_from_backup = True
                # 从可信备份恢复主文件，且不把损坏的主文件覆盖到 .bak
                self._main_file_trusted = False
                if self._write_main_only():
                    self._main_file_trusted = True
                    self._pending_migration_save = False
                    log("data.json restored from backup")
                    return
                # 备份可用但主文件暂时写不回：内存保留备份数据并开启防覆盖，下次启动再试
                self.protect_corrupt = True
                log("backup loaded in memory but main file write failed; protected", logging.ERROR)
                return
            except Exception as e:
                log(f"backup restore failed: {e}", logging.ERROR)

        self.data = default_data()
        self._main_file_trusted = False
        # 原文件损坏且备份不可用时保护原文件不被后续操作覆盖（除非用户显式重置）
        self.protect_corrupt = True
        log("data recovery failed; entered protect_corrupt mode", logging.ERROR)

    def _write_main_only(self):
        try:
            atomic_write_json(self.data_file, self.data, backup_path=None)
            self.last_save_error = None
            return True
        except Exception as e:
            self.last_save_error = str(e)
            log(f"save failed: {e}", logging.ERROR)
            return False

    def save(self):
        if self.protect_corrupt:
            self.last_save_error = "原数据文件损坏，已开启防覆盖保护（未覆盖原文件）"
            return False
        try:
            backup = self.backup_file if self._main_file_trusted else None
            atomic_write_json(self.data_file, self.data, backup_path=backup)
            self._main_file_trusted = True
            self.last_save_error = None
            return True
        except Exception as e:
            self.last_save_error = str(e)
            log(f"save failed: {e}", logging.ERROR)
            return False

    def reset_corrupt_and_init(self):
        """用户在界面显式确认后重新初始化存档；损坏原文件已在 load 时留档，再补一次备份。"""
        self._archive_corrupt_main()
        self.protect_corrupt = False
        self.data = default_data()
        self._main_file_trusted = False
        return self.save()

    def migrate(self):
        clean, changed = normalize_data(self.data)
        if changed:
            self.data = clean
            self._pending_migration_save = True
        if self._pending_migration_save and not self.protect_corrupt:
            if self.save():
                self._pending_migration_save = False
                log("data migrated / normalized")

    # ---- 内部状态与历史 ----
    @staticmethod
    def _record_history(d, egg, from_state, to_state, at_iso):
        h = d.setdefault("history", [])
        h.append({"egg_id": egg.get("id", ""), "at": at_iso, "from": from_state or "", "to": to_state})
        if len(h) > MAX_HISTORY:
            del h[:-MAX_HISTORY]

    def _recalc_streak_inplace(self):
        t = today_str()
        last = self.data.get("last_all_done")
        changed = False
        # 连击口径：当前无待领/重试，且今天至少真实领取过一次（全标无蛋不能白赚连击）
        eligible = self.all_done() and self.has_claim_today()
        if eligible and last != t:
            yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
            self.data["streak_prev_done"] = last
            self.data["streak_prev_value"] = int(self.data.get("streak", 0))
            new_streak = (int(self.data.get("streak", 0)) + 1) if last == yesterday else 1
            self.data["streak"] = new_streak
            self.data["last_all_done"] = t
            changed = True
        elif not eligible and last == t:
            prev_val = self.data.get("streak_prev_value")
            if isinstance(prev_val, int) and not isinstance(prev_val, bool) and prev_val >= 0:
                self.data["streak"] = prev_val
            else:
                self.data["streak"] = max(0, int(self.data.get("streak", 0)) - 1)
            self.data["last_all_done"] = self.data.get("streak_prev_done")
            self.data["streak_prev_value"] = None
            self.data["streak_prev_done"] = None
            changed = True
        return changed

    def _apply_expiry_inplace(self, now=None):
        now = now or datetime.datetime.now()
        t = today_str()
        expired_names = []
        changed = False
        ts_iso = now.isoformat(timespec="seconds")
        for egg in self.data["eggs"]:
            st = egg.get("state")
            mode = egg.get("reset_mode")
            if not is_valid_reset_mode(mode):
                mode = "rolling24"
            new_state = None
            if st == "claimed":
                nxt = next_reset_at(egg)
                if nxt and now >= nxt:
                    new_state = "pending"
            elif st in ("none", "failed"):
                su = parse_iso(egg.get("state_updated_at"))
                if mode.startswith("daily:") and su is not None:
                    hh, mm = (int(x) for x in mode[6:].split(":"))
                    boundary = _next_daily_after(hh, mm, su)
                    if now >= boundary:
                        new_state = "pending"
                elif egg.get("date") != t:
                    # rolling24 或旧数据无精确时间戳时沿用次日重置
                    new_state = "pending"
            if new_state and new_state != st:
                egg["state"] = new_state
                egg["date"] = t
                egg["state_updated_at"] = ts_iso
                if new_state == "pending":
                    # 进入新领取周期：清除上一周期的防重复计数标记
                    egg["claim_counted_cycle"] = False
                    egg["pre_claim_count"] = None
                    egg["pre_claim_last_at"] = None
                self._record_history(self.data, egg, st, new_state, ts_iso)
                expired_names.append(egg["name"])
                changed = True
        return expired_names, changed

    def apply_expiry(self):
        """到期自动变待领。返回本次到期蛋名列表（保存失败回滚内存并返回空列表）。"""
        snapshot = copy.deepcopy(self.data)
        expired, changed = self._apply_expiry_inplace()
        if changed:
            if self.save():
                log(f"expired -> pending: {expired}")
            else:
                self.data = snapshot
                return []
        return expired

    # ---- 查询 ----
    def all_eggs(self):
        return self.data["eggs"]

    def get_egg(self, egg_id):
        if not egg_id:
            return None
        for e in self.data["eggs"]:
            if e.get("id") == egg_id:
                return e
        return None

    def pending_count(self):
        return sum(1 for e in self.data["eggs"] if e.get("state") in ("pending", "failed"))

    def all_done(self):
        # 无待领/重试：none（今日无蛋）不算待领；至少有一枚蛋才算无待领
        return bool(self.data["eggs"]) and self.pending_count() == 0

    def all_claimed(self):
        eggs = self.data["eggs"]
        return bool(eggs) and all(e.get("state") == "claimed" for e in eggs)

    def has_claim_today(self):
        """今天是否发生过真实领取（未撤销的 last_claimed_at 落在今天）。"""
        today = datetime.date.today()
        for e in self.data["eggs"]:
            d = parse_iso(e.get("last_claimed_at"))
            if d is not None and d.date() == today:
                return True
        return False

    def display_streak(self):
        """连击实时展示：last_all_done 既不是今天也不是昨天说明已断签，展示 0。"""
        last = parse_date(self.data.get("last_all_done"))
        today = datetime.date.today()
        if last in (today, today - datetime.timedelta(days=1)):
            return self.data.get("streak", 0)
        return 0

    def check_streak(self):
        snapshot = copy.deepcopy(self.data)
        changed = self._recalc_streak_inplace()
        if changed and not self.save():
            self.data = snapshot
            return False
        return True

    # ---- 统一变更入口（改内存 -> 单次原子保存 -> 成功后写日志；失败回滚）----
    def add_eggs(self, specs):
        """批量添加蛋（单次落盘）。返回 (added_list, skipped_count)。"""
        snapshot = copy.deepcopy(self.data)
        existing_keys = {_dedup_key(e["target"], e.get("account", "")) for e in self.data["eggs"] if e.get("target")}
        seen = set(existing_keys)
        added = []
        skipped = 0
        for spec in specs:
            try:
                target = (spec.get("target") or "").strip()
                name = (spec.get("name") or "").strip()
                if not target or not name:
                    skipped += 1
                    continue
                dk = _dedup_key(target, spec.get("account", ""))
                if dk in seen:
                    skipped += 1
                    continue
                egg = make_egg(name, target, spec.get("reset_mode", "rolling24"),
                               spec.get("icon_source", ""), spec.get("account", ""))
                self.data["eggs"].append(egg)
                seen.add(dk)
                added.append(egg)
            except Exception:
                skipped += 1
                log_exception("add_eggs one spec failed")
        if added:
            self._recalc_streak_inplace()
            if self.save():
                log(f"added {len(added)} egg(s)")
            else:
                self.data = snapshot
                return [], len(specs)
        return added, skipped

    def add_egg(self, name, target, reset_mode="rolling24", icon_source="", account=""):
        added, _ = self.add_eggs([{
            "name": name, "target": target, "reset_mode": reset_mode,
            "icon_source": icon_source, "account": account,
        }])
        return added[0] if added else None

    def set_egg_state(self, egg_id, key):
        if key not in STATES:
            return False, "未知状态"
        egg = self.get_egg(egg_id)
        if egg is None:
            return False, "这枚蛋已被删除"
        prev = egg["state"]
        if prev == key:
            return True, None  # 幂等：重复登记同状态不刷新领取时间、不重复写盘
        snapshot = copy.deepcopy(self.data)
        ts = now_iso()
        if key == "claimed" and prev != "claimed":
            # 同一领取周期内只计 1 次 claim_count；撤销后重领不重复累加
            if not egg.get("claim_counted_cycle"):
                egg["pre_claim_count"] = int(egg.get("claim_count", 0))
                egg["pre_claim_last_at"] = egg.get("last_claimed_at")
                egg["claim_count"] = int(egg.get("claim_count", 0)) + 1
                egg["claim_counted_cycle"] = True
            egg["last_claimed_at"] = ts
            if not egg.get("first_claimed_at"):
                egg["first_claimed_at"] = ts
        egg["state"] = key
        egg["date"] = today_str()
        egg["state_updated_at"] = ts
        self._record_history(self.data, egg, prev, key, ts)
        self._recalc_streak_inplace()
        if self.save():
            log(f"state {egg['name']} {prev}->{key} count={egg['claim_count']}")
            return True, None
        self.data = snapshot
        return False, self.last_save_error or "保存失败"

    def undo_claim(self, egg_id):
        """撤销本次领取：精确回退本次新增的计数与领取时间，恢复待领。"""
        egg = self.get_egg(egg_id)
        if egg is None:
            return False, "这枚蛋已被删除"
        if egg.get("state") != "claimed":
            return False, "当前不是已领状态"
        snapshot = copy.deepcopy(self.data)
        if egg.get("claim_counted_cycle"):
            pre_cnt = egg.get("pre_claim_count")
            if isinstance(pre_cnt, int) and not isinstance(pre_cnt, bool) and pre_cnt >= 0:
                egg["claim_count"] = pre_cnt
            else:
                egg["claim_count"] = max(0, int(egg.get("claim_count", 0)) - 1)
            egg["last_claimed_at"] = egg.get("pre_claim_last_at")
            egg["claim_counted_cycle"] = False
            egg["pre_claim_count"] = None
            egg["pre_claim_last_at"] = None
        ts = now_iso()
        egg["state"] = "pending"
        egg["date"] = today_str()
        egg["state_updated_at"] = ts
        self._record_history(self.data, egg, "claimed", "pending", ts)
        self._recalc_streak_inplace()
        if self.save():
            log(f"undo claim {egg['name']} count={egg['claim_count']}")
            return True, None
        self.data = snapshot
        return False, self.last_save_error or "保存失败"

    def edit_egg(self, egg_id, name, target, account=None):
        """编辑名称、目标网址/路径和可选账号备注。"""
        egg = self.get_egg(egg_id)
        if egg is None:
            return False, "这枚蛋已被删除"
        name = (name or "").strip()
        target = (target or "").strip()
        if not name:
            return False, "名称不能为空"
        if not target:
            return False, "目标网址或路径不能为空"
        is_url_input = target.lower().startswith(("http://", "https://"))
        if not is_url_input:
            # 允许省略协议头的裸域名（如 example.com/path）；排除本地盘符/UNC/.lnk/已存在路径
            first_seg = target.split("/")[0]
            looks_local = (":\\" in target or target.startswith("\\\\") or target.startswith("/")
                           or target.lower().endswith((".lnk", ".exe")) or os.path.exists(target))
            if not looks_local and "." in first_seg and " " not in first_seg:
                is_url_input = True
        if is_url_input:
            norm_url, err = normalize_user_url(target)
            if not norm_url:
                return False, err or "网址格式不正确"
            target = norm_url
        new_account = (egg.get("account") or "") if account is None else str(account).strip()
        dk = _dedup_key(target, new_account)
        for other in self.data["eggs"]:
            if other.get("id") != egg_id and other.get("target"):
                if _dedup_key(other["target"], other.get("account", "")) == dk:
                    return False, "该目标（同账号）已在列表中，不能重复"
        snapshot = copy.deepcopy(self.data)
        target_changed = (egg.get("target") != target)
        egg["name"] = name[:80]
        egg["target"] = target
        egg["account"] = new_account[:40]
        if target_changed:
            if target.lower().endswith(".lnk") and os.path.exists(target):
                egg["icon_source"] = resolve_lnk(target)
            elif is_url_target(target):
                # 网址蛋直接用自身域名抓 favicon
                egg["icon_source"] = ""
            else:
                egg["icon_source"] = ""
        if self.save():
            log(f"edited egg {egg['id']}")
            return True, None
        self.data = snapshot
        return False, self.last_save_error or "保存失败"

    def set_reset_mode(self, egg_id, mode):
        if not is_valid_reset_mode(mode):
            return False, "重置周期格式无效（仅支持 rolling24 或 daily:HH:MM 且时间合法）"
        egg = self.get_egg(egg_id)
        if egg is None:
            return False, "这枚蛋已被删除"
        if egg.get("reset_mode") == mode:
            return True, None
        snapshot = copy.deepcopy(self.data)
        egg["reset_mode"] = mode
        self._apply_expiry_inplace()
        self._recalc_streak_inplace()
        if self.save():
            log(f"reset_mode {egg['name']} -> {mode}")
            return True, None
        self.data = snapshot
        return False, self.last_save_error or "保存失败"

    def set_remind(self, hhmm):
        norm = parse_hhmm(hhmm)
        if not norm:
            return False, "提醒时间格式无效，请输入 00:00~23:59 的 HH:MM"
        if self.data.get("remind_time") == norm:
            return True, None
        snapshot = copy.deepcopy(self.data)
        self.data["remind_time"] = norm
        if self.save():
            log(f"remind_time -> {norm}")
            return True, None
        self.data = snapshot
        return False, self.last_save_error or "保存失败"

    def mark_reminded(self):
        t = today_str()
        if self.data.get("last_reminded_date") == t:
            return True
        self.data["last_reminded_date"] = t
        return self.save()

    def delete_egg_by_id(self, egg_id):
        eggs = self.data["eggs"]
        idx = next((i for i, e in enumerate(eggs) if e.get("id") == egg_id), None)
        if idx is None:
            return None
        snapshot = copy.deepcopy(self.data)
        removed = eggs.pop(idx)
        self._recalc_streak_inplace()
        if self.save():
            log(f"deleted egg {removed['name']}")
            return idx, removed
        self.data = snapshot
        return None

    def restore_egg(self, egg_snapshot, index):
        snapshot = copy.deepcopy(self.data)
        item = copy.deepcopy(egg_snapshot)
        existing_ids = {e.get("id") for e in self.data["eggs"]}
        if item.get("id") in existing_ids:
            item["id"] = uuid.uuid4().hex[:12]
        pos = min(max(0, int(index)), len(self.data["eggs"]))
        self.data["eggs"].insert(pos, item)
        self._recalc_streak_inplace()
        if self.save():
            log(f"undo delete {item['name']}")
            return True
        self.data = snapshot
        return False

    def set_sound(self, enabled):
        enabled = bool(enabled)
        if self.data.get("sound", True) == enabled:
            return True
        snapshot = copy.deepcopy(self.data)
        self.data["sound"] = enabled
        if self.save():
            log(f"sound -> {enabled}")
            return True
        self.data = snapshot
        return False

    def set_expiry_visual_alert(self, enabled):
        enabled = bool(enabled)
        if self.data.get("expiry_visual_alert", True) == enabled:
            return True
        snapshot = copy.deepcopy(self.data)
        self.data["expiry_visual_alert"] = enabled
        if self.save():
            log(f"expiry_visual_alert -> {enabled}")
            return True
        self.data = snapshot
        return False

    def set_fetch_favicon(self, enabled):
        enabled = bool(enabled)
        if self.data.get("fetch_favicon") == enabled:
            return True
        snapshot = copy.deepcopy(self.data)
        self.data["fetch_favicon"] = enabled
        if self.save():
            log(f"fetch_favicon -> {enabled}")
            return True
        self.data = snapshot
        return False

    def set_screen_name(self, name):
        name = name if isinstance(name, str) else ""
        if self.data.get("screen_name", "") == name:
            return True
        snapshot = copy.deepcopy(self.data)
        self.data["screen_name"] = name
        if self.save():
            log(f"screen_name -> {name}")
            return True
        self.data = snapshot
        return False


# ---------------- 行控件 ----------------

class EggWidget(QFrame):
    def __init__(self, egg_or_id, parent_island):
        super().__init__()
        self.egg_id = egg_or_id.get("id") if isinstance(egg_or_id, dict) else egg_or_id
        self.island = parent_island
        self._last_state = None
        self._has_icon = False
        # 纯动效状态（入场淡入 / 按钮配色过渡 / 图标弹跳），不参与任何业务逻辑
        self._btn_tween = None
        self._dot_bounce = None
        self._dot_token = None
        self._entrance_anim = None
        self._entrance_effect = None
        self._entrance_played = False
        self._applied_row_style = ROW_NORMAL_STYLE
        self._applied_btn_style = ""
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        # 用对象名限定选择器：避免 QFrame 规则级联到 QLabel 子控件（QLabel 继承自 QFrame）
        self.setObjectName("eggRow")
        self.setStyleSheet(ROW_NORMAL_STYLE)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        # 图标放在固定尺寸容器里：弹跳动画只改容器内几何，不与行布局打架
        self._dot_wrap = QWidget()
        self._dot_wrap.setFixedSize(38, 38)
        self._dot_wrap.setStyleSheet("background:transparent;")
        self.dot = QLabel("🥚", self._dot_wrap)
        self.dot.setGeometry(0, 0, 38, 38)
        self.dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dot.setScaledContents(True)
        self.dot.setStyleSheet("font-size:22px;background:transparent;")
        lay.addWidget(self._dot_wrap)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.name_label = QLabel("")
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.name_label.setMinimumWidth(0)
        self.name_label.setStyleSheet(
            f"color:{TEXT_PRIMARY};font-size:15px;font-weight:600;background:transparent;")
        col.addWidget(self.name_label)
        self.info = QLabel()
        self.info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.info.setMinimumWidth(0)
        self.info.setStyleSheet(
            f"color:{TEXT_SECONDARY};font-size:12px;background:transparent;")
        col.addWidget(self.info)
        lay.addLayout(col, 1)

        self.state_btn = QPushButton()
        self.state_btn.setFixedSize(64, 32)
        self.state_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.state_btn.clicked.connect(self.cycle_state)
        # 主按钮上右键同样弹出行菜单，方便直接标记「无蛋 / 重试」
        self.state_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.state_btn.customContextMenuRequested.connect(self._state_btn_menu)
        lay.addWidget(self.state_btn)

        open_btn = QPushButton("打开")
        self.open_btn = open_btn
        self._open_btn_mode = "open"
        open_btn.setObjectName("openBtn")
        open_btn.setFixedSize(56, 32)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.setToolTip("直接打开该应用或网址")
        open_btn.setStyleSheet(_OPEN_BTN_STYLE)
        open_btn.clicked.connect(self.open_egg)
        lay.addWidget(open_btn)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)

        self._raw_name = ""
        self._raw_info = ""
        egg = self.egg
        if egg is not None:
            pix = get_egg_pixmap(egg, 36, self.devicePixelRatioF(), self.island.favicon_fetcher)
            if pix is not None:
                self.dot.setPixmap(pix)
                self.dot.setText("")
                self._has_icon = True
        self.refresh()
        QTimer.singleShot(0, self._elide_labels)

    @property
    def egg(self):
        return self.island.store.get_egg(self.egg_id)

    def icon_key(self):
        return icon_cache_key(self.egg)

    @safe_slot
    def reload_icon(self):
        egg = self.egg
        if egg is None:
            return
        pix = get_egg_pixmap(egg, 36, self.devicePixelRatioF(), self.island.favicon_fetcher)
        if pix is not None:
            self.dot.setPixmap(pix)
            self.dot.setText("")
            self._has_icon = True
        else:
            self.dot.setPixmap(QPixmap())
            self._has_icon = False
            self.refresh()

    @safe_slot
    def on_favicon_done(self, key):
        if self.icon_key() == key:
            self.reload_icon()

    @safe_slot
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide_labels()

    def _elide_labels(self):
        try:
            for lbl, full in ((self.name_label, self._raw_name), (self.info, self._raw_info)):
                w = lbl.width()
                if w > 10:
                    lbl.setText(lbl.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, w))
        except Exception:
            log_exception("elide labels")

    # ---------- 纯动效：卡片错落入场 / 状态色过渡 / 蛋图标弹跳 ----------
    def reset_entrance(self):
        self._entrance_played = False

    def play_entrance(self, delay_ms=0):
        """蛋卡片入场淡入；动画结束即移除透明度效果，避免长期重绘开销。"""
        if self._entrance_played:
            return
        self._entrance_played = True
        try:
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.0)
            self.setGraphicsEffect(eff)
            self._entrance_effect = eff
            anim = QPropertyAnimation(eff, b"opacity", self)
            anim.setDuration(220)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            self._entrance_anim = anim

            def _cleanup():
                try:
                    a = self._entrance_anim
                    self._entrance_anim = None
                    self._entrance_effect = None
                    if a is not None:
                        try:
                            a.stop()
                        except Exception:
                            pass
                        a.deleteLater()
                    self.setGraphicsEffect(None)
                except Exception as e:
                    _log_unless_gone("row entrance cleanup", e)

            anim.finished.connect(lambda: _safe_call(_cleanup, "row entrance cleanup"))
            delay = max(0, int(delay_ms))
            QTimer.singleShot(delay, lambda: _safe_call(anim.start, "row entrance start"))
            # 兜底：即使动画被中断也一定摘掉效果，避免残留重绘开销
            QTimer.singleShot(delay + 520, lambda: _safe_call(_cleanup, "row entrance cleanup"))
        except Exception:
            log_exception("row entrance setup")
            try:
                self.setGraphicsEffect(None)
            except Exception:
                pass

    def _bounce_dot(self):
        """状态切换时蛋图标小弹跳（0.72 -> 1，OutBack）；在固定容器内缩放，不影响布局。"""
        token = object()
        self._dot_token = token
        try:
            old = self._dot_bounce
            self._dot_bounce = None
            if old is not None:
                try:
                    old.stop()
                except Exception:
                    pass
                try:
                    old.deleteLater()
                except Exception:
                    pass
            w = max(1, self._dot_wrap.width())
            h = max(1, self._dot_wrap.height())
            full = QRect(0, 0, w, h)
            small = QRect(int(round(w * 0.14)), int(round(h * 0.14)),
                          max(1, int(round(w * 0.72))), max(1, int(round(h * 0.72))))
            anim = QPropertyAnimation(self.dot, b"geometry", self)
            anim.setDuration(280)
            anim.setEasingCurve(QEasingCurve.Type.OutBack)
            anim.setStartValue(small)
            anim.setEndValue(full)
            self._dot_bounce = anim
            anim.start()

            def _restore():
                if self._dot_token is not token:
                    return
                try:
                    self.dot.setGeometry(0, 0, self._dot_wrap.width(), self._dot_wrap.height())
                except Exception as e:
                    _log_unless_gone("dot bounce restore", e)

            QTimer.singleShot(460, lambda: _safe_call(_restore, "dot bounce restore"))
        except Exception:
            log_exception("dot bounce setup")

    def _tween_state_btn(self, from_parts, to_parts, final_style):
        """状态按钮配色平滑过渡（180ms），结束落回带 hover 的最终样式。"""
        try:
            if self._btn_tween is not None:
                self._btn_tween.stop()
            anim = QVariantAnimation(self)
            anim.setDuration(180)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)

            def _on_value(v):
                try:
                    t = float(v)
                    self.state_btn.setStyleSheet(
                        _btn_style_from_parts(_mix_parts(from_parts, to_parts, t)))
                except Exception as e:
                    _log_unless_gone("state btn tween value", e)

            def _on_done():
                try:
                    self.state_btn.setStyleSheet(final_style)
                except Exception as e:
                    _log_unless_gone("state btn tween done", e)
                self._btn_tween = None

            anim.valueChanged.connect(lambda v: _safe_call(lambda: _on_value(v), "state btn tween value"))
            anim.finished.connect(lambda: _safe_call(_on_done, "state btn tween done"))
            self._btn_tween = anim
            anim.start()
        except Exception:
            log_exception("state btn tween setup")
            try:
                self.state_btn.setStyleSheet(final_style)
            except Exception:
                pass

    def refresh(self):
        egg = self.egg
        if egg is None:
            return
        st_key = egg["state"]
        st = STATES[st_key]
        prev_state = self._last_state
        # 主按钮固定为「领取 / 已领（点按撤销）」动作语义，不再是四态转盘
        if st_key == "claimed":
            btn_text = "已领"
            btn_tip = "已领取。点击撤销本次领取：回退本次计数与领取时间，恢复为待领"
        else:
            btn_text = "领取"
            if st_key == "none":
                btn_tip = "当前标记为「无蛋」（今日无奖励/无需领，不计待领）。若已补领可点「领取」；右键可改状态"
            elif st_key == "failed":
                btn_tip = "当前标记为「重试」（未领到需稍后跟进，计入待领与提醒）。点「领取」登记已领；右键可改状态"
            else:
                btn_tip = "点击登记为「已领取」"
        self.state_btn.setText(btn_text)
        # 按钮配色跟随当前状态（四状态统一配色）；状态变化时做颜色过渡 + 图标弹跳
        filled = (st_key == "claimed")
        final_style = state_button_style(st["color"], filled=filled)
        if prev_state is not None and prev_state != st_key:
            self._tween_state_btn(
                _btn_parts(STATES[prev_state]["color"], filled=(prev_state == "claimed")),
                _btn_parts(st["color"], filled=filled),
                final_style)
            self._applied_btn_style = final_style
            self._bounce_dot()
        elif self._applied_btn_style != final_style:
            # 样式未变就不重复 setStyleSheet（20 秒一次的时钟刷新不产生重绘开销）
            self.state_btn.setStyleSheet(final_style)
            self._applied_btn_style = final_style
        self.state_btn.setToolTip(btn_tip)
        self._last_state = st_key
        if not self._has_icon:
            self.dot.setPixmap(QPixmap())
            self.dot.setText(EMOJI_BY_STATE[st_key])
        self.dot.setToolTip(f"{st['label']}：{STATE_HINTS[st_key]}")

        self._raw_name = egg["name"] + (f"（{egg['account']}）" if egg.get("account") else "")
        self.name_label.setToolTip(f"{self._raw_name}\n{egg['target']}\n{STATE_HINTS[st_key]}")

        # 副行减负：只放当前最关键的状态含义 / 剩余可领时间；其余放 tooltip
        cd = countdown_text(egg)
        if st_key == "claimed":
            short_cd = cd.replace("还剩 ", "可领倒计时 ") if cd and cd.startswith("还剩") else ""
            if cd == "已可领":
                short_cd = "已可再次领取"
            sub_text = f"已领 · {short_cd}" if short_cd else "今日已领取"
        else:
            sub_text = STATE_HINTS[st_key]
        if not is_url_target(egg["target"]) and not os.path.exists(egg["target"]):
            sub_text += " · 目标缺失"
        new_info = sub_text
        if new_info != self._raw_info:
            self._raw_info = new_info
        mode = egg.get("reset_mode") or "rolling24"
        mode_tip = "24h滚动：已领满24h重置，无蛋/重试次日00:00重置" if mode == "rolling24" else f"每日 {mode[6:]} 周期重置"
        tip_parts = [STATE_HINTS[st_key]]
        if egg.get("last_claimed_at"):
            tip_parts.append(f"上次领取 {fmt_ts(egg['last_claimed_at'])}")
        if cd:
            tip_parts.append(f"倒计时：{cd}")
        tip_parts.append(mode_tip)
        tip_parts.append(f"累计领取 {egg.get('claim_count', 0)} 次")
        self.info.setToolTip(" · ".join(tip_parts))
        self._sync_open_btn()
        self._elide_labels()

    def _sync_open_btn(self):
        """打开按钮三态：打开 / 关闭（应用由本按钮打开且运行中）/ 关闭中。"""
        mode = "open"
        try:
            if hasattr(self.island, "app_button_mode"):
                mode = self.island.app_button_mode(self.egg_id)
        except Exception:
            mode = "open"
        if mode == self._open_btn_mode:
            return
        self._open_btn_mode = mode
        if mode == "opening":
            self.open_btn.setText("打开中")
            self.open_btn.setToolTip("正在启动应用，请稍候…")
            self.open_btn.setStyleSheet(_OPENING_BTN_STYLE)
        elif mode == "close":
            self.open_btn.setText("关闭")
            self.open_btn.setToolTip("一键关闭由本按钮打开的应用")
            self.open_btn.setStyleSheet(_CLOSE_BTN_STYLE)
        elif mode == "closing":
            self.open_btn.setText("关闭中")
            self.open_btn.setToolTip("正在关闭应用…")
            self.open_btn.setStyleSheet(_CLOSE_BTN_STYLE)
        else:
            self.open_btn.setText("打开")
            self.open_btn.setToolTip("直接打开该应用或网址")
            self.open_btn.setStyleSheet(_OPEN_BTN_STYLE)

    @safe_slot
    def _state_btn_menu(self, pos):
        self.menu(self.state_btn.mapTo(self, pos))

    @safe_slot
    def cycle_state(self):
        """动作入口：未领/重试/无蛋 -> 已领；已领 -> 撤销本次领取回待领。"""
        egg = self.egg
        if egg is None:
            return
        if egg["state"] == "claimed":
            self.island.undo_egg_claim(self.egg_id)
        else:
            self.island.set_egg_state(self.egg_id, "claimed")

    @safe_slot
    def open_egg(self):
        egg = self.egg
        if egg is None:
            return
        if hasattr(self.island, "toggle_egg_app"):
            self.island.toggle_egg_app(self.egg_id)
            return
        ok, err = open_target(egg["target"])
        if not ok:
            self.island.show_toast(err or "打不开目标", is_error=True)

    @safe_slot
    def menu(self, pos):
        m = self._build_menu()
        with self.island.ui_busy_ctx():
            m.exec(self.mapToGlobal(pos))
        m.deleteLater()

    def _build_menu(self):
        m = make_menu(self.island)
        for key, st in STATES.items():
            label = f"登记为「{st['label']}」"
            act = QAction(label, m)
            act.setToolTip(STATE_HINTS[key])
            act.triggered.connect(lambda _, k=key: self.island.set_egg_state(self.egg_id, k))
            m.addAction(act)
        m.addSeparator()
        egg = self.egg
        cur = (egg.get("reset_mode") if egg else None) or "rolling24"
        for label, mode in [("重置：24小时滚动（默认）", "rolling24"),
                            ("重置：每日 00:00 周期", "daily:00:00"),
                            ("重置：每日 08:00 周期", "daily:08:00"),
                            ("重置：每日自定义时刻…", "custom")]:
            act = QAction(("✓ " if cur == mode else "") + label, m)
            act.triggered.connect(lambda _, md=mode: self.set_reset_mode(md))
            m.addAction(act)
        m.addSeparator()
        edit_act = QAction("重命名 / 编辑…", m)
        edit_act.triggered.connect(lambda: self.island.edit_egg(self.egg_id))
        m.addAction(edit_act)
        if egg and egg.get("first_claimed_at"):
            m.addSeparator()
            info_act = QAction(
                f"首次领取 {fmt_ts(egg['first_claimed_at'])} · 共{egg.get('claim_count', 0)}次", m)
            info_act.setEnabled(False)
            m.addAction(info_act)
        m.addSeparator()
        dele = QAction("删除这枚蛋", m)
        dele.triggered.connect(lambda: self.island.delete_egg(self.egg_id))
        m.addAction(dele)
        return m

    @safe_slot
    def set_state(self, key):
        self.island.set_egg_state(self.egg_id, key)

    @safe_slot
    def set_reset_mode(self, mode):
        if mode == "custom":
            egg = self.egg
            cur = egg.get("reset_mode", "") if egg else ""
            default_t = cur[6:] if cur.startswith("daily:") else "08:00"
            t = self.island.prompt_time("每日重置时刻", "每日重置时刻 HH:MM（00:00~23:59）：", default_t)
            if not t:
                return
            mode = "daily:" + t
        ok, err = self.island.store.set_reset_mode(self.egg_id, mode)
        if not ok:
            self.island.show_toast(err or "设置重置周期失败", is_error=True)
        self.island.refresh_egg_rows()
        self.island.refresh_collapsed()


# ---------------- 主窗口灵动岛 ----------------

class CodexCardFrame(QFrame):
    clicked = pyqtSignal()
    context_requested = pyqtSignal(QPoint)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)

    def contextMenuEvent(self, e):
        self.context_requested.emit(e.globalPos())
        e.accept()


class CodexAlertBar(QFrame):
    clicked = pyqtSignal()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class Island(QWidget):
    COLLAPSED_W, COLLAPSED_H = 168, 40
    EXPANDED_W = 380
    SHADOW_M = SHADOW_MARGIN      # 窗口四周透明边距：留给投影/光晕，透明区不拦截点击

    def _get_radius(self):
        return self._radius

    def _set_radius(self, v):
        self._radius = float(v)
        # 圆角动画期间不重算命中掩膜：掩膜已在 animate_to 里 clearMask，
        # 动画结束后由 _on_anim_finished 统一回填；
        # 既避免每帧 SetWindowRgn 开销，也避免按当前（尚小）尺寸算出的掩膜裁切正在变大的窗口
        busy = False
        for a in (getattr(self, "anim", None), getattr(self, "radius_anim", None)):
            if a is not None and a.state() == QAbstractAnimation.State.Running:
                busy = True
                break
        if not busy:
            self._update_mask()
        self.update()

    # 圆角随展开/收起同步过渡（纯动效）
    cornerRadius = pyqtProperty(float, _get_radius, _set_radius)

    def _get_pulse_scale(self):
        return self._pulse_scale

    def _set_pulse_scale(self, v):
        self._pulse_scale = float(v)
        self.update()

    # 提醒缩放脉冲走绘制层（不改窗口几何，避免与展开/收起动画抢 geometry）
    pulseScale = pyqtProperty(float, _get_pulse_scale, _set_pulse_scale)

    def __init__(self, store=None):
        super().__init__()
        self.store = store or Store()
        self.expanded = False
        self.retracted = False       # True = 目标状态为收回顶端（语义状态，滑动开始时立即更新）
        self._sliver_docked = False  # True = 窗口当前已停靠在细条矩形并启用细条掩膜
        self.pulse = 0.0
        self._ui_busy = 0
        self._reminded_session_date = None
        self._deleted = None
        self._bound_screens = set()
        self.egg_widgets = []
        self.visual_alert = False
        self.alert_reason = ""
        self._alert_phase = False
        self.tray_icon = None
        self.tray_available = False
        self._cleaned_up = False
        # 纯动效状态
        self._radius = float(RADIUS_COLLAPSED)
        self._panel_effect = None
        self._panel_op_anim = None
        self._panel_pos_anim = None
        self._panel_base_pos = None
        self._pulse_scale = 1.0
        self._pulse_anim = None
        self._animating = False
        self._alert_wave = 0.0
        self._alert_sweep = 0.0
        self._alert_peek_active = False

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        self.collapsed_label = QLabel(self)
        self.collapsed_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.collapsed_label.setStyleSheet(
            f"color:{TEXT_PRIMARY};font-size:13px;font-weight:600;background:transparent;")
        self.collapsed_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.panel = QWidget(self)
        self.panel.setStyleSheet("background:transparent;")
        pv = QVBoxLayout(self.panel)
        pv.setContentsMargins(16, 14, 16, 14)
        pv.setSpacing(8)

        title = QLabel("🥚 赛博鸡蛋")
        title.setStyleSheet(
            f"color:{TEXT_PRIMARY};font-size:17px;font-weight:600;background:transparent;")
        pv.addWidget(title)
        self.subtitle = QLabel()
        self.subtitle.setTextFormat(Qt.TextFormat.RichText)
        self.subtitle.setStyleSheet(
            f"color:{TEXT_SECONDARY};font-size:12px;background:transparent;")
        pv.addWidget(self.subtitle)

        # 新重置提醒条：仅检测到新重置且未确认时显示（按钮/整条点击均可消除）
        self._codex_alert_bar = CodexAlertBar(self.panel)
        self._codex_alert_bar.setObjectName("codexAlert")
        self._codex_alert_bar.setCursor(Qt.CursorShape.PointingHandCursor)
        self._codex_alert_bar.setStyleSheet(
            "QFrame#codexAlert{background:rgba(245,197,66,0.14);"
            "border:1px solid rgba(245,197,66,0.50);border-radius:12px;}")
        ab = QHBoxLayout(self._codex_alert_bar)
        ab.setContentsMargins(10, 6, 6, 6)
        ab.setSpacing(8)
        self.codex_alert_label = QLabel("Codex 有新重置！")
        self.codex_alert_label.setStyleSheet(
            f"color:{ACCENT_GOLD};font-size:12px;font-weight:600;background:transparent;")
        self.codex_alert_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        alert_ack_btn = QPushButton("知道了")
        alert_ack_btn.setFixedHeight(24)
        alert_ack_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        alert_ack_btn.setStyleSheet(_CODEX_MINI_BTN_STYLE)
        alert_ack_btn.setToolTip("确认已看到这次新重置提醒（细条停止闪烁）")
        alert_ack_btn.clicked.connect(self.mark_codex_read)
        ab.addWidget(self.codex_alert_label, 1)
        ab.addWidget(alert_ack_btn, 0)
        self._codex_alert_bar.clicked.connect(self.mark_codex_read)
        self._codex_alert_bar.hide()
        pv.addWidget(self._codex_alert_bar)

        self._codex_card = CodexCardFrame(self.panel)
        self._codex_card.setObjectName("codexCard")
        self._codex_card.setFixedHeight(86)
        self._codex_card.setCursor(Qt.CursorShape.PointingHandCursor)
        cv = QVBoxLayout(self._codex_card)
        cv.setContentsMargins(10, 7, 10, 7)
        cv.setSpacing(4)
        c_top = QHBoxLayout()
        c_top.setSpacing(6)
        c_title = QLabel("Codex 重置雷达")
        c_title.setStyleSheet(f"color:{TEXT_PRIMARY};font-size:12px;font-weight:600;background:transparent;")
        self.codex_badge = QLabel("同步中")
        self.codex_badge.setStyleSheet(f"{_CODEX_BADGE_STYLE_MAP['normal']}border:none;border-radius:8px;padding:1px 6px;font-size:10px;")
        self.codex_refresh_btn = QPushButton("刷新")
        self.codex_refresh_btn.setFixedHeight(24)
        self.codex_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.codex_refresh_btn.setStyleSheet(_CODEX_MINI_BTN_STYLE)
        self.codex_refresh_btn.setToolTip("立即刷新 Codex 重置状态（20 秒防连点冷却）")
        self.codex_detail_btn = QPushButton("详情")
        self.codex_detail_btn.setFixedHeight(24)
        self.codex_detail_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.codex_detail_btn.setStyleSheet(_CODEX_MINI_BTN_STYLE)
        self.codex_detail_btn.setToolTip("查看最近重置详情、原推链接与数据来源")
        self.codex_refresh_btn.clicked.connect(lambda: self.refresh_codex(manual=True))
        self.codex_detail_btn.clicked.connect(self.show_codex_details)
        c_top.addWidget(c_title)
        c_top.addWidget(self.codex_badge)
        c_top.addStretch(1)
        c_top.addWidget(self.codex_refresh_btn)
        c_top.addWidget(self.codex_detail_btn)
        cv.addLayout(c_top)

        c_mid = QHBoxLayout()
        c_mid.setSpacing(6)
        self.codex_l1 = QLabel("正在获取 Codex 重置状态…")
        self.codex_l1.setStyleSheet(f"color:{TEXT_PRIMARY};font-size:12px;background:transparent;")
        self.codex_stats = QLabel()
        self.codex_stats.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.codex_stats.setStyleSheet(f"color:{ACCENT_CYAN};font-size:11px;background:transparent;")
        c_mid.addWidget(self.codex_l1, 1)
        c_mid.addWidget(self.codex_stats, 0)
        cv.addLayout(c_mid)

        self.codex_l3 = QLabel("连接追踪网站中…")
        self.codex_l3.setStyleSheet(f"color:{TEXT_SECONDARY};font-size:11px;background:transparent;")
        cv.addWidget(self.codex_l3)
        self._codex_card_style_key = None
        self._codex_card.clicked.connect(self._on_codex_card_clicked)
        self._codex_card.context_requested.connect(self._show_island_menu)
        pv.addWidget(self._codex_card)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setStyleSheet(
            "QScrollArea{background:transparent;border:none;}"
            "QScrollBar:vertical{width:5px;background:transparent;margin:3px 0;}"
            "QScrollBar::handle:vertical{background:rgba(255,255,255,0.20);border-radius:2px;min-height:32px;}"
            "QScrollBar::handle:vertical:hover{background:rgba(255,255,255,0.34);}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}")
        self.egg_box = QWidget()
        self.egg_box.setStyleSheet("background:transparent;")
        self.egg_box.setMinimumWidth(0)
        self.egg_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.egg_layout = QVBoxLayout(self.egg_box)
        self.egg_layout.setContentsMargins(0, 0, 0, 0)
        self.egg_layout.setSpacing(6)
        self.scroll.setWidget(self.egg_box)
        pv.addWidget(self.scroll)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_add_url = QPushButton("+ 网址蛋")
        self.btn_remind = QPushButton("提醒时间")
        self.btn_remind.setToolTip("用时间选择器修改每日提醒时间")
        self.btn_sound = QPushButton()
        self.btn_collapse = QPushButton("收起")
        self.btn_collapse.setToolTip("收回屏幕顶端细条，不再遮挡下方窗口（鼠标碰到细条即展开）")
        self.btn_add_url.setToolTip("添加一个网址蛋")
        sound_on = bool(self.store.data.get("sound", True))
        self.btn_sound.setText("🔊 声音" if sound_on else "🔇 静音")
        self.btn_sound.setStyleSheet(_SOUND_ON_STYLE if sound_on else _SOUND_OFF_STYLE)
        self.btn_sound.setToolTip("切换提示音（仅作用于每日提醒铃声；到期提醒默认只用视觉闪烁）")
        self.btn_add_url.setStyleSheet(_PANEL_PRIMARY_STYLE)
        self.btn_remind.setStyleSheet(_PANEL_STYLE)
        self.btn_collapse.setStyleSheet(_PANEL_STYLE)
        for b, fn in [(self.btn_add_url, self.add_url_egg), (self.btn_remind, self.set_remind),
                      (self.btn_sound, self.toggle_sound), (self.btn_collapse, self.collapse)]:
            b.setFixedHeight(34)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            btn_row.addWidget(b, 1)
        pv.addLayout(btn_row)

        legend = QLabel("状态说明：无蛋 = 今日无奖励/无需领（不计待领）；重试 = 没领到需稍后跟进（计入待领）")
        legend.setStyleSheet(
            f"color:{TEXT_SECONDARY};font-size:11px;background:transparent;")
        legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
        legend.setWordWrap(True)
        pv.addWidget(legend)

        hint = QLabel("点「领取/已领」登记或撤销 · 右键行标无蛋/重试、改周期、编辑 · 右键胶囊更多设置")
        hint.setStyleSheet(
            f"color:{TEXT_TERTIARY};font-size:11px;background:transparent;")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        pv.addWidget(hint)

        self.toast_label = QLabel()
        self.toast_label.setWordWrap(True)
        self.toast_label.setStyleSheet(
            f"color:{ACCENT_GOLD};font-size:12px;background:rgba(255,255,255,0.06);"
            f"border-radius:10px;padding:6px 10px;")
        self.toast_label.hide()
        pv.addWidget(self.toast_label)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._expire_toast)

        # 删除撤销条：与蛋卡片同风格（#1c1c1e 圆角条），非模态、不遮挡，8 秒内可撤销最近一次删除
        self.undo_row = QWidget()
        self.undo_row.setObjectName("undoRow")
        self.undo_row.setStyleSheet(
            f"QWidget#undoRow{{background:{CARD_BG};border-radius:12px;}}")
        ur = QHBoxLayout(self.undo_row)
        ur.setContentsMargins(10, 6, 8, 6)
        ur.setSpacing(8)
        self.undo_label = QLabel()
        self.undo_label.setStyleSheet(
            f"color:{ACCENT_GOLD};font-size:12px;background:transparent;")
        undo_btn = QPushButton("撤销删除")
        undo_btn.setStyleSheet(
            f"QPushButton{{background:rgba(245,197,66,0.18);color:{ACCENT_GOLD};"
            f"border:none;border-radius:{BTN_RADIUS}px;padding:6px 12px;font-size:12px;}}"
            f"QPushButton:hover{{background:rgba(245,197,66,0.30);}}")
        undo_btn.clicked.connect(self.undo_delete)
        ur.addWidget(self.undo_label, 1)
        ur.addWidget(undo_btn)
        self.undo_row.hide()
        pv.addWidget(self.undo_row)
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.timeout.connect(self._expire_undo)
        self.panel.hide()

        # 弹出/收起只做纯位置平移（pos）：窗口尺寸在滑动中固定不变 -> 不触发逐帧重排、
        # 不需要 clearMask、掩膜全程有效，彻底避免几何形变与透明区误命中造成的卡顿/连弹
        self.anim = QPropertyAnimation(self, b"pos", self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.setDuration(COLLAPSE_SLIDE_MS)
        self.anim.finished.connect(self._on_anim_finished)
        # 圆角与宽高同步过渡（纯动效）
        self.radius_anim = QPropertyAnimation(self, b"cornerRadius", self)
        self.radius_anim.setEasingCurve(QEasingCurve.Type.OutQuint)
        self.radius_anim.setDuration(COLLAPSE_MS)
        # 圆角动画收尾同样要回填掩膜（两者时长一致，但保险起见各自触发一次，幂等）
        self.radius_anim.finished.connect(self._on_anim_finished)
        # 提醒缩放脉冲（绘制层缩放，不占窗口 geometry）
        self._pulse_anim = QPropertyAnimation(self, b"pulseScale", self)
        self._pulse_anim.setDuration(300)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.OutQuad)

        # 呼吸定时器与图标抓取器必须先于首次 refresh_collapsed / rebuild_eggs 创建
        self.pulse_timer = QTimer(self)
        self.pulse_timer.timeout.connect(self.tick_pulse)
        self.alert_timer = QTimer(self)
        self.alert_timer.setInterval(650)
        self.alert_timer.timeout.connect(self.tick_alert)
        # 提醒边框柔化：仅重绘用的高频定时器（不改提醒状态机）
        self._alert_glow_timer = QTimer(self)
        self._alert_glow_timer.setInterval(ALERT_GLOW_INTERVAL_MS)
        self._alert_glow_timer.timeout.connect(self._tick_alert_glow)
        # 到期/定时提醒的「灵动岛」电子屏胶囊：停留计时 + 悬停续时
        self._alert_peek_timer = QTimer(self)
        self._alert_peek_timer.setSingleShot(True)
        self._alert_peek_timer.setInterval(ALERT_PEEK_DURATION_MS)
        self._alert_peek_timer.timeout.connect(self._on_alert_peek_timeout)
        # 复用的单发定时器（替代每次 leave/关弹窗都新建 singleShot 导致旧定时器堆积连弹）
        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(COLLAPSE_DELAY_MS)
        self._collapse_timer.timeout.connect(self._maybe_collapse)
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(EDGE_HOVER_DELAY_MS)
        self._hover_timer.timeout.connect(self._on_sliver_hover_timeout)
        self.favicon_fetcher = FaviconFetcher(self, enabled_getter=lambda: bool(self.store.data.get("fetch_favicon", True)))
        self.favicon_fetcher.done.connect(self._on_favicon_done)

        # Codex 全员重置追踪：独立缓存文件、后台异步轮询（每 5 分钟），不碰蛋业务数据
        self._codex_core = CodexTrackerCore(CODEX_TRACK_FILE)
        self._codex_fetcher = CodexStatusFetcher(self)
        self._codex_fetcher.done.connect(self._on_codex_fetch_done)
        self._codex_loading = False
        self._codex_error = ""
        self._codex_last_manual_ts = 0.0
        self._codex_blink_phase = False
        self._codex_blink_timer = QTimer(self)
        self._codex_blink_timer.setInterval(1200)
        self._codex_blink_timer.timeout.connect(self._tick_codex_blink)
        self._codex_peek_active = False
        self._codex_peek_text = ""
        self._codex_peek_w = CODEX_PEEK_W
        self._codex_peek_timer = QTimer(self)
        self._codex_peek_timer.setSingleShot(True)
        self._codex_peek_timer.setInterval(CODEX_PEEK_DURATION_MS)
        self._codex_peek_timer.timeout.connect(self._on_codex_peek_timeout)
        self._codex_poll_timer = QTimer(self)
        self._codex_poll_timer.setInterval(CODEX_POLL_INTERVAL_MS)
        self._codex_poll_timer.timeout.connect(self._on_codex_poll_timeout)
        if self._codex_core.data.get("enabled", True):
            self._codex_poll_timer.start()
        self._sync_codex_card()
        QTimer.singleShot(CODEX_INITIAL_DELAY_MS, self._codex_initial_fetch)

        # 外部通知桥（可选）：目前内置「任务工作台 HTTP API」适配器，由 bridge.json 开启；
        # 只在正式数据文件实例上启用，离屏/临时数据测试不会访问外部服务，也不影响开源默认行为。
        self._wb_bridge = None
        self._external_pending = []
        self._external_retry_timer = QTimer(self)
        self._external_retry_timer.setInterval(1500)
        self._external_retry_timer.timeout.connect(self._flush_external_alerts)
        self._init_workbench_bridge()

        # 应用「打开/关闭」状态：只记录经本按钮打开且仍在运行的应用（独立 open_sessions.json，不动 data.json）
        self._open_apps = self._load_open_sessions()
        self._opening_eggs = {}  # 网址/脚本类「打开中」短暂提示到期时间（monotonic）
        self._open_state_timer = QTimer(self)
        self._open_state_timer.setInterval(OPEN_STATE_POLL_MS)
        self._open_state_timer.timeout.connect(self._tick_open_state)
        if self._open_apps:
            self._open_state_timer.start()

        self.top_y = 8
        self.center_x = 960
        self._update_anchor(initial=True)
        # 启动即进入 QQ 式贴边收起：只露顶端细条，不遮挡下方软件窗口
        self.retracted = True
        self._sliver_docked = True
        self.collapsed_label.hide()
        self.setGeometry(self._retracted_rect())
        self._update_mask()
        self.refresh_collapsed()
        self.rebuild_eggs()
        cleanup_orphan_icons(self.store.data["eggs"])

        # 启动恢复/防覆盖提示（非模态横幅，待展开时可见）
        if self.store.protect_corrupt:
            self.show_toast("data.json 损坏且备份不可用，已进入防覆盖保护（原文件未动）", is_error=True)
        elif self.store.recovered_from_backup:
            self.show_toast("data.json 曾损坏，已自动从备份恢复", is_error=False)
        elif self.store.load_error:
            self.show_toast("原存档读取异常，已备份留档后重建", is_error=True)

        # 呼吸动画：仅「收起 + 有待领」时运行
        self._sync_pulse_timer()

        # 每 20 秒检查到期与提醒；倒计时只原地刷新文本，不销毁重建行控件
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.tick_clock)
        self.clock_timer.start(20000)

        # 多显示器/分辨率/任务栏/远控拓扑变化自适应
        self._screen_debounce = QTimer(self)
        self._screen_debounce.setSingleShot(True)
        self._screen_debounce.setInterval(200)
        self._screen_debounce.timeout.connect(self._reanchor_now)
        self._bind_screen_signals()
        self._setup_tray()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.cleanup)
        log("island started")

    # ---------- 绘制胶囊 ----------
    def paintEvent(self, _):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            m = self.SHADOW_M
            body = QRectF(float(m), float(m),
                          float(max(0, self.width() - 2 * m)),
                          float(max(0, self.height() - 2 * m)))
            if body.width() < 4 or body.height() < 4:
                return
            radius = max(0.0, min(float(self._radius), body.height() / 2.0))
            pending = self.store.pending_count()

            # 提醒缩放脉冲：整幅（投影+主体+描边）绕主体中心等比缩放，绘制层实现
            scale = float(getattr(self, "_pulse_scale", 1.0) or 1.0)
            scaled = abs(scale - 1.0) > 1e-4
            if scaled:
                cx, cy = body.center().x(), body.center().y()
                p.save()
                p.translate(cx, cy)
                p.scale(scale, scale)
                p.translate(-cx, -cy)

            # 1) 柔和投影：多层低透明度圆角矩形叠在透明边距内（整体略向下偏移）
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(SHADOW_LAYERS, 0, -1):
                grow = i * SHADOW_STEP
                p.setBrush(QBrush(QColor(0, 0, 0, 9)))
                p.drawRoundedRect(body.adjusted(-grow, -grow + SHADOW_OFFSET_Y, grow, grow + SHADOW_OFFSET_Y),
                                  radius + grow, radius + grow)

            # 2) 纯黑主体 #000
            p.setBrush(QBrush(QColor(0, 0, 0, 255)))
            p.drawRoundedRect(body, radius, radius)

            # 3) 细微内描边：1px 半透明白，勾勒纯黑边界质感
            inner = body.adjusted(0.5, 0.5, -0.5, -0.5)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 26), 1))
            p.drawRoundedRect(inner, max(0.0, radius - 0.5), max(0.0, radius - 0.5))

            # 4) 状态描边 / 呼吸光晕
            if self.visual_alert:
                # 到期/定时提醒：青↔金平滑交替（余弦过渡，alpha 峰值受限），避免 650ms 硬切刺眼
                k = 0.5 - 0.5 * math.cos(2 * math.pi * float(getattr(self, "_alert_wave", 0.0)))
                col = QColor(int(46 + (245 - 46) * k),
                             int(230 + (197 - 230) * k),
                             int(200 + (66 - 200) * k),
                             210)
                if getattr(self, "_alert_peek_active", False):
                    # 电子屏提醒胶囊：外圈柔光 + 扫描高光，像门头 LED 广告屏一样醒目但不刺眼
                    glow_k = 0.5 + 0.5 * math.sin(2 * math.pi * float(getattr(self, "_alert_wave", 0.0)))
                    for i in range(4, 0, -1):
                        grow = i * 2.0
                        p.setPen(QPen(QColor(col.red(), col.green(), col.blue(),
                                             int(16 + 16 * (i / 4.0) * (0.6 + 0.4 * glow_k))), 2.0))
                        p.drawRoundedRect(body.adjusted(-grow, -grow, grow, grow),
                                          radius + grow, radius + grow)
                    p.save()
                    clip = QPainterPath()
                    clip.addRoundedRect(body, radius, radius)
                    p.setClipPath(clip)
                    band_w = 120.0
                    sweep = float(getattr(self, "_alert_sweep", 0.0))
                    sx = body.left() - band_w + (body.width() + band_w * 2) * sweep
                    grad = QLinearGradient(sx, 0.0, sx + band_w, 0.0)
                    grad.setColorAt(0.0, QColor(255, 255, 255, 0))
                    grad.setColorAt(0.5, QColor(255, 255, 255, 26))
                    grad.setColorAt(1.0, QColor(255, 255, 255, 0))
                    p.fillRect(body, grad)
                    p.restore()
                    p.setPen(QPen(col, 2.5))
                else:
                    p.setPen(QPen(col, 3))
                p.drawRoundedRect(body, radius, radius)
            elif getattr(self, "_codex_peek_active", False):
                # 新重置提醒胶囊：金色描边（与细条未读亮线同一提醒语义）
                p.setPen(QPen(QColor(245, 197, 66, 235), 2))
                p.drawRoundedRect(body, radius, radius)
            elif pending > 0 and not self.expanded:
                # 待机呼吸光晕：低帧率 + 小振幅柔和脉冲，不刺眼
                strength = 0.5 + 0.5 * math.sin(self.pulse)
                for i in range(5, 0, -1):
                    grow = i * 2.0
                    p.setPen(QPen(QColor(46, 230, 200, int(5 + 20 * strength)), 2.0))
                    p.drawRoundedRect(body.adjusted(-grow, -grow, grow, grow),
                                      radius + grow, radius + grow)
                p.setPen(QPen(QColor(46, 230, 200, int(110 + 80 * strength)), 2))
                p.drawRoundedRect(body, radius, radius)
            elif self.store.all_done():
                p.setPen(QPen(QColor(245, 197, 66, 190), 2))
                p.drawRoundedRect(body, radius, radius)
            # QQ 式贴边细条：黑底 + 底边实色状态亮线，位于细条掩膜内部完整可见，清晰不刺眼
            if (self.retracted and not self.expanded
                    and not getattr(self, "_codex_peek_active", False)
                    and not getattr(self, "_alert_peek_active", False)):
                if self.visual_alert:
                    k = 0.5 - 0.5 * math.cos(2 * math.pi * float(getattr(self, "_alert_wave", 0.0)))
                    accent_col = QColor(int(46 + (245 - 46) * k),
                                        int(230 + (197 - 230) * k),
                                        int(200 + (66 - 200) * k), 255)
                elif hasattr(self, "_codex_core") and self._codex_core.data.get("unread"):
                    accent_col = QColor(46, 230, 200, 245) if self._codex_blink_phase else QColor(245, 197, 66, 245)
                elif pending > 0:
                    accent_col = QColor(46, 230, 200, 245)
                elif self.store.all_done():
                    accent_col = QColor(245, 197, 66, 240)
                else:
                    accent_col = QColor(142, 142, 147, 210)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(0, 0, 0, 245)))
                p.drawRect(QRectF(float(m), body.bottom() - EDGE_PEEK_PX, float(body.width()), float(EDGE_PEEK_PX)))
                p.setBrush(QBrush(accent_col))
                p.drawRoundedRect(QRectF(float(m + 2), body.bottom() - 2.0,
                                        float(body.width()) - 4.0, 2.0), 1.0, 1.0)
            if scaled:
                p.restore()
        except Exception:
            log_exception("paintEvent")
        finally:
            p.end()

    def _sync_pulse_timer(self):
        need = self.store.pending_count() > 0 and not self.expanded
        if need and not self.pulse_timer.isActive():
            self.pulse_timer.start(PULSE_INTERVAL_MS)  # 约 10 FPS：低帧率呼吸，不吃 CPU
        elif not need and self.pulse_timer.isActive():
            self.pulse_timer.stop()

    @safe_slot
    def tick_pulse(self):
        if self.store.pending_count() <= 0 or self.expanded:
            self._sync_pulse_timer()
            return
        step = 2 * math.pi * (PULSE_INTERVAL_MS / float(PULSE_PERIOD_MS))
        self.pulse = (self.pulse + step) % (2 * math.pi)
        self.update()

    # ---------- 屏幕与尺寸 ----------
    def _resolve_screen(self):
        screens = QApplication.screens()
        preferred = self.store.data.get("screen_name", "") if hasattr(self, "store") else ""
        if preferred:
            for s in screens:
                if s.name() == preferred:
                    return s
        return QApplication.primaryScreen() or (screens[0] if screens else None)

    def _update_anchor(self, initial=False):
        s = self._resolve_screen()
        if s is not None:
            ag = s.availableGeometry()
            self.top_y = ag.y() + 8
            self.center_x = ag.x() + ag.width() // 2
        else:
            self.top_y, self.center_x = 8, 960

    def _bind_screen_signals(self):
        try:
            QApplication.instance().screenAdded.connect(self._on_screen_topology_changed)
            QApplication.instance().screenRemoved.connect(self._on_screen_topology_changed)
        except Exception:
            pass
        self._connect_each_screen()

    def _connect_each_screen(self):
        for s in QApplication.screens():
            if s in self._bound_screens:
                continue
            self._bound_screens.add(s)
            try:
                s.availableGeometryChanged.connect(self._schedule_reanchor)
                s.geometryChanged.connect(self._schedule_reanchor)
                s.logicalDotsPerInchChanged.connect(self._schedule_reanchor)
            except Exception:
                log_exception("connect screen signal")

    @safe_slot
    def _on_screen_topology_changed(self, *args):
        self._connect_each_screen()
        self._schedule_reanchor()

    @safe_slot
    def _schedule_reanchor(self, *args):
        self._screen_debounce.start()

    @safe_slot
    def _reanchor_now(self):
        self._update_anchor()
        self._collapse_timer.stop()
        self._hover_timer.stop()
        self.anim.stop()
        self.radius_anim.stop()
        self._clear_alert_peek(reset_geometry=False)
        self._codex_peek_active = False
        self._codex_peek_text = ""
        self._codex_peek_w = CODEX_PEEK_W
        self._codex_peek_timer.stop()
        if self.retracted and not self.expanded:
            self._sliver_docked = True
            self._radius = float(RADIUS_COLLAPSED)
            self.setGeometry(self._retracted_rect())
            self.collapsed_label.hide()
        else:
            self._sliver_docked = False
            self._radius = float(RADIUS_EXPANDED)
            self.setGeometry(self._window_rect(self.EXPANDED_W, self.expanded_height()))
            self._layout_panel()
        self._update_mask()
        self.update()

    def _screen_top_y(self):
        s = self._resolve_screen()
        return s.availableGeometry().y() if s is not None else 0

    def _retracted_rect(self):
        """QQ 式贴边收起的目标窗口矩形：主体向上移出屏幕顶端，只在屏幕顶边露出 EDGE_PEEK_PX 高细条。"""
        m = self.SHADOW_M
        win_w = self.COLLAPSED_W + 2 * m
        win_h = self.COLLAPSED_H + 2 * m
        s = self._resolve_screen()
        if s is not None:
            ag = s.availableGeometry()
            cx = min(max(self.center_x, ag.x() + win_w // 2), ag.right() - win_w // 2)
            ag_top = ag.y()
        else:
            cx, ag_top = self.center_x, 0
        # 窗口内主体底边位于 m + COLLAPSED_H，让它落在屏幕顶边往下 EDGE_PEEK_PX 处
        ty = ag_top + EDGE_PEEK_PX - (m + self.COLLAPSED_H)
        return QRect(cx - win_w // 2, ty, win_w, win_h)

    def _sliver_hot_rect(self):
        """细条全局热区（位置基于收起目标矩形计算，不随滑动窗口位置漂移）。"""
        m = self.SHADOW_M
        r = self._retracted_rect()
        return QRect(r.x() + m, self._screen_top_y(), self.COLLAPSED_W, EDGE_HOVER_ZONE_PX)

    def _sliver_visible_rect(self):
        """当前露出的 6px 细条全局矩形（含 3px 向下容差，用于悬停到期确认光标仍在此）。"""
        m = self.SHADOW_M
        r = self._retracted_rect()
        return QRect(r.x() + m, self._screen_top_y(), self.COLLAPSED_W, EDGE_PEEK_PX + 3)

    def _window_rect(self, body_w, body_h):
        """胶囊主体尺寸 -> 含投影透明边距的窗口矩形。"""
        m = self.SHADOW_M
        return self._clamped_rect(body_w + 2 * m, body_h + 2 * m)

    def _layout_panel(self):
        m = self.SHADOW_M
        self.panel.setGeometry(m, m, max(0, self.width() - 2 * m), max(0, self.height() - 2 * m))
        lay = self.panel.layout()
        if lay is not None:
            lay.invalidate()
            lay.setGeometry(self.panel.contentsRect())

    def _clamped_rect(self, w, h):
        s = self._resolve_screen()
        if s is not None:
            ag = s.availableGeometry()
            w = min(w, ag.width())
            cx = min(max(self.center_x, ag.x() + w // 2), ag.right() - w // 2)
            ty = min(max(self.top_y, ag.y()), max(ag.y(), ag.bottom() - h))
            return QRect(cx - w // 2, ty, w, h)
        return QRect(self.center_x - w // 2, self.top_y, w, h)

    def eggs_content_height(self):
        n = len(self.store.data["eggs"])
        if n == 0:
            return 44
        return n * 64 + (n - 1) * 6

    def _max_list_height(self):
        s = self._resolve_screen()
        limit = 380
        if s is not None:
            limit = min(380, max(140, int(s.availableGeometry().height() * 0.65)))
        return limit

    def expanded_height(self):
        lay = self.panel.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
            return max(160, lay.sizeHint().height())
        return 320

    def _sync_height(self, animate=True):
        list_h = min(self.eggs_content_height(), self._max_list_height())
        self.scroll.setFixedHeight(list_h)
        if self.expanded:
            h = self.expanded_height()
            target = self._window_rect(self.EXPANDED_W, h)
            if self.anim.state() == QAbstractAnimation.State.Running:
                # 正在纯位移滑动：不中途改窗口尺寸，只同步滑动终点 Y；尺寸在收尾时对齐
                self.anim.setEndValue(target.topLeft())
                return
            if self.geometry() != target:
                # 高度变化直接落位（toast/撤销条显隐不跑高度形变动画，避免面板内容被挤压抖动）
                self.setGeometry(target)
            self._layout_panel()
            self._update_mask()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.expanded:
            self._layout_panel()
        self._update_mask()

    def _on_anim_finished(self):
        """纯位移滑动收尾：展开对齐最终尺寸；收起则停靠到顶端 6px 细条并收紧掩膜。"""
        try:
            if ((getattr(self, "_alert_peek_active", False) or getattr(self, "_codex_peek_active", False))
                    and not self.expanded):
                # 灵动岛提醒胶囊滑出到位：保持胶囊形态，不落回细条
                self._update_mask()
                self.update()
            elif self.expanded and not self.retracted:
                target = self._window_rect(self.EXPANDED_W, self.expanded_height())
                if self.geometry() != target:
                    self.setGeometry(target)
                self._layout_panel()
                self._update_mask()
                self.update()
            elif self.retracted and not self.expanded:
                self._dock_sliver()
        except Exception:
            log_exception("anim finished")

    def _dock_sliver(self):
        """收起收尾落位：窗口切回细条矩形，启用精确 6px 细条掩膜。"""
        if self.expanded or not self.retracted:
            return
        self.anim.stop()
        self._sliver_docked = True
        self._radius = float(RADIUS_COLLAPSED)
        self.panel.hide()
        self.collapsed_label.hide()
        self.setGeometry(self._retracted_rect())
        self._update_mask()
        self.update()

    def _update_mask(self):
        """透明区域不挡点击：把窗口可命中区域限制在「主体+投影/光晕」的圆角矩形内。
        贴边细条停靠时掩膜严格等于露出的 6px 细条；纯位移滑动中窗口尺寸不变，掩膜一次设定全程有效。"""
        try:
            w, h = self.width(), self.height()
            m = float(self.SHADOW_M)
            if w < 8 or h < 8:
                return
            region = QRegion()
            if self._sliver_docked and not self.expanded:
                path = QPainterPath()
                path.addRoundedRect(
                    QRectF(m, m + self.COLLAPSED_H - EDGE_PEEK_PX, float(self.COLLAPSED_W), float(EDGE_PEEK_PX)),
                    4.0, 4.0)
                region = QRegion(path.toFillPolygon().toPolygon())
                if self.mask() == region:
                    return
                self.setMask(region)
                return
            body = QRectF(m, m, float(w) - 2 * m, float(h) - 2 * m)
            if body.width() < 1.0 or body.height() < 1.0:
                return
            radius = max(0.0, min(float(self._radius), body.height() / 2.0))
            grow = SHADOW_LAYERS * SHADOW_STEP  # 投影/光晕最大外扩
            rect = body.adjusted(-grow, -grow, grow, grow).intersected(
                QRectF(0.0, 0.0, float(w), float(h)))
            if rect.width() < 1.0 or rect.height() < 1.0:
                return
            path = QPainterPath()
            path.addRoundedRect(rect, radius + grow, radius + grow)
            region = QRegion(path.toFillPolygon().toPolygon())
            if self.mask() != region:
                self.setMask(region)
        except Exception:
            log_exception("update mask")

    def animate_to(self, w, h, easing=None, duration=None, target_rect=None):
        """兼容保留的即时尺寸落位（弹出/收起已改用纯 pos 平移，不再做几何形变或 clearMask）。"""
        self.anim.stop()
        target = target_rect if target_rect is not None else self._window_rect(w, h)
        self.setGeometry(target)
        if self.expanded:
            self._layout_panel()
        self._update_mask()

    def _animate_radius(self, target, easing, duration):
        """圆角与宽高同步过渡。"""
        try:
            self.radius_anim.stop()
            self.radius_anim.setEasingCurve(easing)
            self.radius_anim.setDuration(int(duration))
            self.radius_anim.setStartValue(float(self._radius))
            self.radius_anim.setEndValue(float(target))
            self.radius_anim.start()
        except Exception:
            log_exception("radius animation")
            self._radius = float(target)
            self.update()

    def _stop_panel_entrance(self, token=None):
        if token is not None and getattr(self, "_panel_token", None) is not token:
            return
        for name in ("_panel_op_anim", "_panel_pos_anim"):
            a = getattr(self, name, None)
            if a is not None:
                try:
                    a.stop()
                except Exception:
                    pass
                try:
                    a.deleteLater()
                except Exception:
                    pass
                setattr(self, name, None)
        try:
            if self._panel_effect is not None or self.panel.graphicsEffect() is not None:
                self.panel.setGraphicsEffect(None)
        except RuntimeError as e:
            if not _is_gone(e):
                log_exception("panel entrance cleanup")
        except Exception:
            log_exception("panel entrance cleanup")
        self._panel_effect = None
        if self._panel_base_pos is not None:
            try:
                self.panel.move(self._panel_base_pos)
            except RuntimeError as e:
                if not _is_gone(e):
                    log_exception("panel pos restore")
            except Exception:
                log_exception("panel pos restore")
            self._panel_base_pos = None

    def _play_panel_entrance(self):
        """内容淡入 + 轻微上移；动画结束即摘掉透明度效果，避免长期重绘开销。"""
        token = object()
        try:
            self._stop_panel_entrance()
            self._panel_token = token
            base = self.panel.pos()
            self._panel_base_pos = QPoint(base)
            eff = QGraphicsOpacityEffect(self.panel)
            eff.setOpacity(0.0)
            self.panel.setGraphicsEffect(eff)
            self._panel_effect = eff
            op = QPropertyAnimation(eff, b"opacity", self)
            op.setDuration(240)
            op.setEasingCurve(QEasingCurve.Type.OutCubic)
            op.setStartValue(0.0)
            op.setEndValue(1.0)
            pos = QPropertyAnimation(self.panel, b"pos", self)
            pos.setDuration(260)
            pos.setEasingCurve(QEasingCurve.Type.OutQuint)
            pos.setStartValue(QPoint(base.x(), base.y() + 10))
            pos.setEndValue(QPoint(base))
            self._panel_op_anim = op
            self._panel_pos_anim = pos
            op.finished.connect(lambda: self._stop_panel_entrance(token))
            QTimer.singleShot(460, lambda: self._stop_panel_entrance(token))
            op.start()
            pos.start()
        except Exception:
            log_exception("panel entrance")
            self._stop_panel_entrance()

    def _play_row_entrance(self):
        """蛋卡片依次错落入场（只对前 MAX_STAGGER_ROWS 行做动画，超出部分直接显示）。"""
        for i, w in enumerate(list(self.egg_widgets)[:MAX_STAGGER_ROWS]):
            try:
                w.reset_entrance()
                w.play_entrance(i * ROW_STAGGER_MS)
            except Exception:
                log_exception("row stagger")

    def _play_pulse_scale(self):
        """提醒时的一次缩放脉冲（轻微震动提示感）：走绘制层缩放，不改窗口几何、不抢展开/收起动画。"""
        try:
            anim = self._pulse_anim
            if anim is None:
                return
            m = float(self.SHADOW_M)
            bw = max(1.0, float(self.width()) - 2 * m)
            peak = 1.0 + PULSE_GROW_PX / bw  # 固定像素增量，不超出投影边距，避免被掩膜裁切
            anim.stop()
            anim.setDuration(300)
            anim.setEasingCurve(QEasingCurve.Type.OutQuad)
            anim.setKeyValues([(0.0, 1.0), (0.4, peak), (1.0, 1.0)])
            anim.start()
        except Exception:
            log_exception("pulse scale")

    @safe_slot
    def expand(self):
        if self.expanded and not self.retracted and self.anim.state() != QAbstractAnimation.State.Running:
            return
        self._collapse_timer.stop()
        self._hover_timer.stop()
        self._clear_alert_peek(reset_geometry=False)
        self._clear_codex_peek()
        self.expanded = True
        self.retracted = False
        self._sync_codex_blink_state()
        self._sliver_docked = False
        self._sync_pulse_timer()
        self._stop_panel_entrance()
        self.radius_anim.stop()
        self.collapsed_label.hide()

        list_h = min(self.eggs_content_height(), self._max_list_height())
        self.scroll.setFixedHeight(list_h)
        target = self._window_rect(self.EXPANDED_W, self.expanded_height())
        tw, th = target.width(), target.height()
        # 已在展开滑动途中（尺寸已是最终值）：保持当前位置不跳变，直接重定向平滑滑到终点
        same_size = (self.width() == tw and self.height() == th and not self.panel.isHidden())
        if same_size:
            start_pos = self.geometry().topLeft()
        else:
            self.panel.hide()
            self.anim.stop()
            # 从屏幕顶端内侧滑出：窗口整体置于屏幕顶边之上（底边仅留 2px 透明投影），内容零裁切零重排
            ag_top = self._screen_top_y()
            start_pos = QPoint(target.x(), ag_top + 2 - th)
            self._radius = float(RADIUS_EXPANDED)
            self.setGeometry(start_pos.x(), start_pos.y(), tw, th)
            self._layout_panel()
        self.panel.show()
        self._update_mask()  # 纯位移滑动全程使用同一套展开掩膜，不 clearMask，透明区始终穿透
        self.update()

        self.anim.stop()
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.setDuration(EXPAND_SLIDE_MS)
        self.anim.setStartValue(start_pos)
        self.anim.setEndValue(target.topLeft())
        self.anim.start()

    @safe_slot
    def collapse(self):
        if not self.expanded and self.retracted and self._sliver_docked:
            return
        self._collapse_timer.stop()
        self._hover_timer.stop()
        self.expanded = False
        self.retracted = True
        self._sliver_docked = False
        self._stop_panel_entrance()
        self.radius_anim.stop()
        self.panel.hide()
        self.refresh_collapsed()
        self.collapsed_label.hide()
        self._sync_pulse_timer()

        # 面板已隐藏，以干净圆角胶囊形态纯上滑出屏幕顶边，到位后停靠为细条
        cur = self.geometry()
        start_pos = QPoint(cur.x(), min(cur.y(), self._window_rect(self.EXPANDED_W, self.expanded_height()).y()))
        ag_top = self._screen_top_y()
        end_pos = QPoint(cur.x(), ag_top + 2 - cur.height())
        self._update_mask()
        self.update()

        self.anim.stop()
        self.anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self.anim.setDuration(COLLAPSE_SLIDE_MS)
        self.anim.setStartValue(start_pos)
        self.anim.setEndValue(end_pos)
        self.anim.start()
        # 兜底停靠：即使动画异常未发 finished，也保证最终一定停在细条状态
        QTimer.singleShot(COLLAPSE_SLIDE_MS + 220, self._dock_sliver_guard)
        self._sync_codex_blink_state()

    @safe_slot
    def _dock_sliver_guard(self):
        if self.retracted and not self.expanded and not self._sliver_docked:
            self._dock_sliver()

    def refresh_collapsed(self):
        pending = self.store.pending_count()
        total = len(self.store.data["eggs"])
        if self.visual_alert and pending > 0 and self._alert_phase:
            text = f"✨ 可领 {pending}/{total} · 点我"
        elif total == 0:
            text = "🥚 拖快捷方式建蛋"
        elif pending > 0:
            text = f"🥚 待领 {pending}/{total}"
        elif self.store.all_claimed():
            # 只有全部都是「已领」才说已领完
            text = f"🐣 已领完 · 连{self.store.display_streak()}天"
        else:
            # 含「无蛋」但已无待领/重试：诚实显示今日无待领
            text = f"今日无待领 · 连{self.store.display_streak()}天"
        m = self.SHADOW_M
        if getattr(self, "_alert_peek_active", False) and self.visual_alert:
            # 到期/定时提醒电子屏显示中：不要被常规刷新覆盖成 168px 收起文案
            self._apply_alert_peek_label()
        elif getattr(self, "_codex_peek_active", False):
            # 提醒胶囊显示中：别让定时刷新把提醒文字/宽度覆盖掉
            self._apply_codex_peek_label(
                self._codex_core.data.get("cache") or {},
                text=getattr(self, "_codex_peek_text", "") or None,
                width=getattr(self, "_codex_peek_w", None))
        else:
            self.collapsed_label.setText(text)
            self.collapsed_label.setStyleSheet(
                f"color:{TEXT_PRIMARY};font-size:13px;font-weight:600;background:transparent;")
            self.collapsed_label.setGeometry(m, m, self.COLLAPSED_W, self.COLLAPSED_H)
        streak = self.store.display_streak()
        rt = self.store.data.get('remind_time', '09:00')
        pending_color = ACCENT_CYAN if pending > 0 else TEXT_PRIMARY
        # 标题区信息层级：日期/待领数/打卡/提醒 分色分级（内容与原来完全一致）
        self.subtitle.setText(
            f"<span style='color:{TEXT_SECONDARY}'>{today_str()}</span>"
            f"<span style='color:{TEXT_TERTIARY}'> · </span>"
            f"<span style='color:{TEXT_SECONDARY}'>待领 </span>"
            f"<span style='color:{pending_color};font-weight:600'>{pending}/{total}</span>"
            f"<span style='color:{TEXT_TERTIARY}'> · </span>"
            f"<span style='color:{TEXT_SECONDARY}'>连续打卡 </span>"
            f"<span style='color:{ACCENT_GOLD};font-weight:600'>{streak}</span>"
            f"<span style='color:{TEXT_SECONDARY}'> 天 · 提醒 </span>"
            f"<span style='color:{TEXT_PRIMARY};font-weight:600'>{rt}</span>")
        self._sync_pulse_timer()
        self.update()

    # ---------- 视觉闪烁提醒（不依赖声音） ----------
    def start_visual_alert(self, reason=""):
        self.visual_alert = True
        self.alert_reason = str(reason or "有待领福利")
        self._alert_phase = True
        self._alert_sweep = 0.0
        if not self.alert_timer.isActive():
            self.alert_timer.start()
        if not self._alert_glow_timer.isActive():
            self._alert_glow_timer.start()
        self._render_alert_frame()
        # 收起态：从 6px 细条滑出「灵动岛」电子屏胶囊，明确显示提醒原因与待领数量
        if not self.expanded and not self._is_ui_busy():
            self._start_alert_peek()
        # 提醒时给一次缩放脉冲（已停靠在 6px 细条时不做缩放，保持贴边细线稳定）
        if not (self._sliver_docked and not self.expanded):
            self._play_pulse_scale()

    def _alert_peek_text(self):
        """电子屏胶囊文案：原因 + 待领数量 + 操作提示，让收起态也能一眼看懂。"""
        pending = self.store.pending_count()
        reason = self.alert_reason or "有待领福利"
        main = f"还有 {pending} 项待领取" if pending > 0 else "有待领福利"
        return (
            f"<span style='color:{ACCENT_GOLD};font-size:15px;font-weight:800'>{reason}</span>"
            "<span style='color:#636366'>  ·  </span>"
            f"<span style='color:#ffffff;font-size:16px;font-weight:800'>{main}</span>"
            "<span style='color:#636366'>  ·  </span>"
            f"<span style='color:{ACCENT_CYAN};font-size:14px;font-weight:700'>点我展开</span>"
        )

    def _apply_alert_peek_label(self):
        m = self.SHADOW_M
        self.collapsed_label.setStyleSheet(
            "color:#ffffff;font-size:15px;font-weight:600;background:transparent;")
        self.collapsed_label.setGeometry(m, m, ALERT_PEEK_W, ALERT_PEEK_H)
        self.collapsed_label.setText(self._alert_peek_text())
        if self.collapsed_label.isHidden():
            self.collapsed_label.show()

    def _start_alert_peek(self):
        """收起到 6px 细条时，以加高加宽的灵动岛电子屏显示提醒文字，停留后自动收回。"""
        if self.expanded or self._is_ui_busy():
            return
        if getattr(self, "_codex_peek_active", False):
            self._clear_codex_peek()
        first = not getattr(self, "_alert_peek_active", False)
        self._alert_peek_active = True
        self._sliver_docked = False
        self._hover_timer.stop()
        self._collapse_timer.stop()
        self._radius = float(ALERT_PEEK_H) / 2.0
        self._apply_alert_peek_label()
        target = self._window_rect(ALERT_PEEK_W, ALERT_PEEK_H)
        cur = self.geometry()
        if first:
            self.anim.stop()
            # 从屏幕顶端内侧整体滑出，避免高度从 40→56 时在顶边先露出半截文字
            start_pos = QPoint(target.x(), self._screen_top_y() + 2 - target.height())
            self.setGeometry(start_pos.x(), start_pos.y(), target.width(), target.height())
            self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self.anim.setDuration(EXPAND_SLIDE_MS)
            self.anim.setStartValue(start_pos)
            self.anim.setEndValue(target.topLeft())
            self.anim.start()
        elif self.geometry() != target:
            self.setGeometry(target)
        self._update_mask()
        self.update()
        self._alert_peek_timer.start(ALERT_PEEK_DURATION_MS)
        self._sync_codex_blink_state()
        log(f"alert peek shown: pending={self.store.pending_count()}")

    def _clear_alert_peek(self, reset_geometry=False):
        was_active = getattr(self, "_alert_peek_active", False)
        self._alert_peek_active = False
        timer = getattr(self, "_alert_peek_timer", None)
        if timer is not None:
            timer.stop()
        if was_active and reset_geometry and not self.expanded:
            self.collapsed_label.hide()
            self._sliver_docked = True
            self._radius = float(RADIUS_COLLAPSED)
            self.setGeometry(self._retracted_rect())
            self._update_mask()
            self.update()

    def _end_alert_peek(self):
        if not getattr(self, "_alert_peek_active", False):
            return
        self._alert_peek_active = False
        self._alert_peek_timer.stop()
        self.expanded = False
        self.retracted = True
        self._sliver_docked = False
        self.collapse()
        self._sync_codex_blink_state()

    @safe_slot
    def _on_alert_peek_timeout(self):
        if not getattr(self, "_alert_peek_active", False):
            return
        if not self.visual_alert or self.expanded:
            self._clear_alert_peek(reset_geometry=not self.expanded)
            self.refresh_collapsed()
            return
        if self._is_ui_busy() or self.geometry().contains(QCursor.pos()):
            self._alert_peek_timer.start(ALERT_PEEK_EXTEND_MS)
            return
        self._end_alert_peek()

    @safe_slot
    def _tick_alert_glow(self):
        """提醒边框柔化：只推进颜色过渡相位并重绘，不动提醒状态机。"""
        if not self.visual_alert:
            self._alert_glow_timer.stop()
            return
        self._alert_wave = (self._alert_wave + ALERT_GLOW_INTERVAL_MS / float(ALERT_WAVE_PERIOD_MS)) % 1.0
        self._alert_sweep = (self._alert_sweep + ALERT_GLOW_INTERVAL_MS / 2600.0) % 1.0
        self.update()

    def stop_visual_alert(self):
        was_active = self.visual_alert or self.alert_timer.isActive()
        was_peek = getattr(self, "_alert_peek_active", False)
        self.visual_alert = False
        self.alert_reason = ""
        self._alert_phase = False
        self.alert_timer.stop()
        self._alert_glow_timer.stop()
        self._alert_wave = 0.0
        self._alert_sweep = 0.0
        if was_peek:
            self._clear_alert_peek(reset_geometry=not self.expanded)
        self._apply_row_alert_style()
        if self.tray_icon is not None and self.tray_available:
            try:
                self.tray_icon.setIcon(self._icon_normal)
                self.tray_icon.setToolTip("赛博鸡蛋 · 每日领取提醒")
            except Exception:
                log_exception("tray reset icon")
        if was_active:
            self.refresh_collapsed()
        else:
            self.update()

    @safe_slot
    def tick_alert(self):
        if not self.visual_alert:
            self.alert_timer.stop()
            return
        if self.store.pending_count() <= 0:
            self.stop_visual_alert()
            return
        self._alert_phase = not self._alert_phase
        self._render_alert_frame()

    def _render_alert_frame(self):
        self._apply_row_alert_style()
        self.refresh_collapsed()
        if self.tray_icon is not None and self.tray_available:
            try:
                self.tray_icon.setIcon(self._icon_alert if self._alert_phase else self._icon_normal)
                self.tray_icon.setToolTip(f"🔔 {self.alert_reason}（点击展开处理）")
            except Exception:
                log_exception("tray alert icon")

    def _apply_row_alert_style(self):
        highlight = self.visual_alert and self._alert_phase
        for w in list(self.egg_widgets):
            egg = w.egg
            want = ROW_ALERT_STYLE if (egg is not None and egg.get("state") in ("pending", "failed")
                                       and highlight) else ROW_NORMAL_STYLE
            # 样式未变就不重复 setStyleSheet（提醒闪烁期间每 650ms 一次，避免整列重绘）
            if getattr(w, "_applied_row_style", None) != want:
                w.setStyleSheet(want)
                w._applied_row_style = want

    # ---------- 系统托盘（不可用时优雅降级） ----------
    def _make_alert_icon(self, base_icon):
        try:
            pix = base_icon.pixmap(64, 64) if base_icon is not None and not base_icon.isNull() else QPixmap(64, 64)
            if pix.isNull():
                pix = QPixmap(64, 64)
                pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QBrush(QColor(255, 107, 107)))
            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.drawEllipse(38, 4, 22, 22)
            p.end()
            return QIcon(pix)
        except Exception:
            return base_icon

    def _build_tray_menu(self):
        m = make_menu(self)
        self.act_tray_expand = QAction("展开灵动岛", m)
        self.act_tray_expand.triggered.connect(self.expand_from_tray)
        m.addAction(self.act_tray_expand)

        self.act_tray_sound = QAction("提示音（取消勾选即静音）", m)
        self.act_tray_sound.setCheckable(True)
        self.act_tray_sound.setChecked(bool(self.store.data.get("sound", True)))
        self.act_tray_sound.toggled.connect(self._on_sound_toggled)
        m.addAction(self.act_tray_sound)

        self.act_tray_remind = QAction("设置提醒时间", m)
        self.act_tray_remind.triggered.connect(self.set_remind)
        m.addAction(self.act_tray_remind)

        self.act_tray_codex = QAction("查看 Codex 重置雷达", m)
        self.act_tray_codex.triggered.connect(self._open_codex_from_tray)
        m.addAction(self.act_tray_codex)

        m.addSeparator()
        self.act_tray_quit = QAction("退出", m)
        self.act_tray_quit.triggered.connect(self.quit_app)
        m.addAction(self.act_tray_quit)
        return m

    def _setup_tray(self):
        ico = os.path.join(APP_DIR, "cyber-egg.ico")
        logo = os.path.join(APP_DIR, "logo.png")
        if os.path.exists(ico):
            self._icon_normal = QIcon(ico)
        elif os.path.exists(logo):
            self._icon_normal = QIcon(logo)
        else:
            self._icon_normal = QIcon()
        self._icon_alert = self._make_alert_icon(self._icon_normal)
        self.tray_menu = self._build_tray_menu()
        try:
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray_icon = QSystemTrayIcon(self._icon_normal, self)
                self.tray_icon.setToolTip("赛博鸡蛋 · 每日领取提醒")
                self.tray_icon.setContextMenu(self.tray_menu)
                self.tray_icon.activated.connect(self._on_tray_activated)
                self.tray_icon.show()
                self.tray_available = True
                log("tray icon created")
            else:
                log("system tray unavailable; running without tray icon", logging.WARNING)
        except Exception:
            log_exception("tray setup failed")
            self.tray_icon = None
            self.tray_available = False

    @safe_slot
    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.expand_from_tray()

    @safe_slot
    def expand_from_tray(self):
        self.stop_visual_alert()
        self.show()
        self.raise_()
        self.activateWindow()
        self.expand()

    @safe_slot
    def _on_sound_toggled(self, checked):
        self.set_sound_enabled(bool(checked))

    def set_sound_enabled(self, enabled):
        enabled = bool(enabled)
        if not self.store.set_sound(enabled):
            self.show_toast(self.store.last_save_error or "保存失败", is_error=True)
            return
        if hasattr(self, "act_tray_sound"):
            self.act_tray_sound.blockSignals(True)
            self.act_tray_sound.setChecked(enabled)
            self.act_tray_sound.blockSignals(False)
        self.btn_sound.setText("🔊 声音" if enabled else "🔇 静音")
        self.btn_sound.setStyleSheet(_SOUND_ON_STYLE if enabled else _SOUND_OFF_STYLE)

    @safe_slot
    def toggle_sound(self):
        self.set_sound_enabled(not bool(self.store.data.get("sound", True)))

    @safe_slot
    def set_expiry_visual_enabled(self, enabled):
        if not self.store.set_expiry_visual_alert(bool(enabled)):
            self.show_toast(self.store.last_save_error or "保存失败", is_error=True)
            return
        if not enabled and self.visual_alert and self.alert_reason != "定时提醒":
            self.stop_visual_alert()

    @safe_slot
    def quit_app(self):
        """所有「退出」入口统一走这里：先停动画/定时器/托盘，再优雅退出事件循环。"""
        self.cleanup()
        QApplication.quit()

    @safe_slot
    def closeEvent(self, e):
        # 外部 taskkill 不带 /F 发送 WM_CLOSE 时也走优雅退出，避免强杀 COM/RPC 报错
        self.quit_app()
        e.accept()

    def cleanup(self):
        if self._cleaned_up:
            return
        self._cleaned_up = True
        bridge = getattr(self, "_wb_bridge", None)
        if bridge is not None:
            try:
                bridge.stop()
            except Exception:
                pass
        for name in ("anim", "radius_anim", "_pulse_anim", "_panel_op_anim", "_panel_pos_anim",
                     "pulse_timer", "clock_timer", "alert_timer", "_alert_glow_timer", "_alert_peek_timer",
                     "_toast_timer", "_undo_timer", "_screen_debounce", "_codex_poll_timer", "_codex_blink_timer",
                     "_codex_peek_timer", "_open_state_timer", "_external_retry_timer"):
            obj = getattr(self, name, None)
            if obj is not None:
                try:
                    obj.stop()
                except Exception:
                    pass
        self.visual_alert = False
        self._alert_peek_active = False
        if hasattr(self, "_codex_fetcher"):
            try:
                self._codex_fetcher.abort_all()
            except Exception:
                pass
        if self.tray_icon is not None:
            try:
                self.tray_icon.hide()
            except Exception:
                pass

    def refresh_egg_rows(self):
        """原地刷新行文本/样式，不销毁控件；菜单、按钮焦点、滚动位置都不会被打断。"""
        for w in list(self.egg_widgets):
            w.refresh()
        self.refresh_collapsed()

    def rebuild_eggs(self):
        """仅在增、删、撤销等结构变化时重建行控件。结构变更期间禁止外部定时器触发本函数。"""
        while self.egg_layout.count():
            item = self.egg_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.egg_widgets = []
        eggs = self.store.data["eggs"]
        if not eggs:
            empty = QLabel("还没有蛋：把桌面快捷方式拖进来，或点「＋ 网址蛋」")
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f"color:{TEXT_SECONDARY};font-size:13px;background:transparent;")
            empty.setMinimumHeight(40)
            self.egg_layout.addWidget(empty)
        for egg in eggs:
            w = EggWidget(egg["id"], self)
            self.egg_widgets.append(w)
            self.egg_layout.addWidget(w)
        self.egg_layout.addStretch(1)
        list_h = min(self.eggs_content_height(), self._max_list_height())
        self.scroll.setFixedHeight(list_h)
        # 重建后立刻按当前提醒态补齐行样式（否则要等下一个闪烁帧）
        self._apply_row_alert_style()
        self.refresh_collapsed()
        if self.expanded:
            self._sync_height()

    @safe_slot
    def _on_favicon_done(self, key, ok):
        for w in list(self.egg_widgets):
            w.on_favicon_done(key)

    # ---------- 非模态提示与模态输入守卫 ----------
    @contextmanager
    def ui_busy_ctx(self):
        self._ui_busy += 1
        try:
            yield self
        finally:
            self._ui_busy = max(0, self._ui_busy - 1)
            if self._ui_busy == 0 and self.expanded and hasattr(self, "_collapse_timer"):
                self._collapse_timer.start()

    def _is_ui_busy(self):
        return (self._ui_busy > 0
                or QApplication.activeModalWidget() is not None
                or QApplication.activePopupWidget() is not None)

    def _new_input_dialog(self, title, label, default_text):
        dlg = QInputDialog(self, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
                           | Qt.WindowType.WindowCloseButtonHint)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setWindowTitle(title)
        dlg.setLabelText(label)
        dlg.setTextValue(default_text)
        dlg.setMinimumWidth(340)
        return dlg

    def prompt_text(self, title, label, default_text=""):
        try:
            dlg = self._new_input_dialog(title, label, default_text)
            with self.ui_busy_ctx():
                ok = dlg.exec() == QDialog.DialogCode.Accepted
                text = dlg.textValue()
            dlg.deleteLater()
            return text, ok
        except Exception:
            log_exception("prompt_text")
            return "", False

    def _new_time_dialog(self, title, default_hhmm):
        """时间选择弹窗：小时/分钟 ▲▼ 步进 + 常用时间快捷按钮，全程无需手动输入。"""
        dlg = QDialog(self, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
                      | Qt.WindowType.WindowCloseButtonHint)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setWindowTitle(title)
        dlg.setFixedWidth(400)
        dlg.setStyleSheet(
            f"QDialog{{background:{BODY_BG};}}"
            f"QLabel{{color:{TEXT_SECONDARY};background:transparent;}}"
            f"QLabel#clockNum{{background:{CARD_BG};color:{TEXT_PRIMARY};border:2px solid {ACCENT_CYAN};"
            f"border-radius:14px;font-size:32px;font-weight:600;padding:6px 0;}}"
            f"QLabel#colon{{color:{ACCENT_CYAN};font-size:32px;font-weight:600;background:transparent;}}"
            f"QPushButton#step{{background:{CARD_BG};color:{ACCENT_CYAN};border:1px solid rgba(46,230,200,0.35);"
            "border-radius:10px;padding:5px 0;font-size:14px;font-weight:700;}"
            "QPushButton#step:hover{background:#1f3330;}"
            f"QPushButton#chip{{background:{CARD_BG};color:{TEXT_PRIMARY};border:1px solid rgba(255,255,255,0.14);"
            "border-radius:15px;padding:7px 6px;font-size:13px;font-weight:600;}"
            f"QPushButton#chip:hover{{border-color:{ACCENT_CYAN};color:{ACCENT_CYAN};}}"
            f"QPushButton#chipActive{{background:{ACCENT_CYAN};color:#000000;border:none;"
            "border-radius:15px;padding:7px 6px;font-size:13px;font-weight:600;}"
            f"QPushButton#okBtn{{background:{ACCENT_CYAN};color:#000000;border:none;"
            "border-radius:16px;padding:9px 28px;font-size:14px;font-weight:600;}"
            f"QPushButton#cancelBtn{{background:{CARD_BG};color:{TEXT_PRIMARY};"
            "border:1px solid rgba(255,255,255,0.14);border-radius:16px;padding:9px 24px;font-size:14px;}")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 18, 22, 20)
        lay.setSpacing(14)

        hint = QLabel("点 ▲▼ 微调或直接选常用时间（无需手动输入）：")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setStyleSheet(f"color:{TEXT_SECONDARY};font-size:12px;background:transparent;")
        lay.addWidget(hint)

        norm = parse_hhmm(default_hhmm) or "09:00"
        hh0, mm0 = int(norm[:2]), int(norm[3:])
        state_hm = {"h": hh0, "m": mm0}

        center_row = QHBoxLayout()
        center_row.setSpacing(8)
        center_row.addStretch(1)

        def make_step_col(unit_label, key, lo, hi, step, wrap_min, wrap_max):
            col = QVBoxLayout()
            col.setSpacing(5)
            cap = QLabel(unit_label)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setStyleSheet(f"color:{TEXT_SECONDARY};font-size:12px;background:transparent;")
            up = QPushButton("▲", dlg)
            up.setObjectName("step")
            up.setFixedSize(84, 34)
            up.setCursor(Qt.CursorShape.PointingHandCursor)
            num = QLabel("00")
            num.setObjectName("clockNum")
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setFixedSize(84, 66)
            dn = QPushButton("▼", dlg)
            dn.setObjectName("step")
            dn.setFixedSize(84, 34)
            dn.setCursor(Qt.CursorShape.PointingHandCursor)

            def apply_delta(delta):
                v = (state_hm[key] + delta) % (wrap_max - wrap_min + 1) + wrap_min
                state_hm[key] = v
                sync_view()

            up.clicked.connect(make_lambda_safe(lambda: apply_delta(step)))
            dn.clicked.connect(make_lambda_safe(lambda: apply_delta(-step)))
            col.addWidget(cap)
            col.addWidget(up, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(num, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(dn, 0, Qt.AlignmentFlag.AlignCenter)
            center_row.addLayout(col)
            return num

        def make_lambda_safe(fn):
            @safe_slot
            def _run(*_):
                fn()
            return _run

        h_lbl = make_step_col("小时", "h", 0, 23, 1, 0, 23)
        colon = QLabel(":")
        colon.setObjectName("colon")
        colon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        colon.setFixedWidth(14)
        m_lbl = make_step_col("分钟", "m", 0, 59, 5, 0, 59)
        center_row.insertWidget(2, colon)
        center_row.addStretch(1)
        lay.addLayout(center_row)
        lay.addLayout(center_row)

        chips_grid = QGridLayout()
        chips_grid.setSpacing(8)
        chip_btns = []
        presets = ["06:30", "08:00", "09:00", "12:00", "18:00", "20:00", "21:00", "22:00"]

        def get_hhmm():
            return f"{state_hm['h']:02d}:{state_hm['m']:02d}"

        def set_hhmm(val):
            t = parse_hhmm(val)
            if not t:
                return
            state_hm["h"], state_hm["m"] = int(t[:2]), int(t[3:])
            sync_view()

        def sync_view():
            cur = get_hhmm()
            h_lbl.setText(f"{state_hm['h']:02d}")
            m_lbl.setText(f"{state_hm['m']:02d}")
            for btn, val in zip(chip_btns, presets):
                btn.setObjectName("chipActive" if val == cur else "chip")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        def make_chip_handler(val):
            @safe_slot
            def _on_chip():
                set_hhmm(val)
            return _on_chip

        for idx, val in enumerate(presets):
            b = QPushButton(val, dlg)
            b.setObjectName("chip")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(make_chip_handler(val))
            chips_grid.addWidget(b, idx // 4, idx % 4)
            chip_btns.append(b)
        sync_view()
        lay.addLayout(chips_grid)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        cancel_btn = QPushButton("取消", dlg)
        cancel_btn.setObjectName("cancelBtn")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(dlg.reject)
        ok_btn = QPushButton("确定", dlg)
        ok_btn.setObjectName("okBtn")
        ok_btn.setDefault(True)
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(dlg.accept)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        lay.addLayout(btns)
        dlg.get_hhmm = get_hhmm
        dlg.set_hhmm = set_hhmm
        dlg.chip_buttons = chip_btns
        dlg.presets = presets
        dlg.step_buttons = [b for b in dlg.findChildren(QPushButton) if b.objectName() == "step"]
        return dlg

    def prompt_time(self, title, label, default_hhmm):
        """选择时间（不再手输 HH:MM）：确定返回 'HH:MM'，取消返回 None。签名保持不变。"""
        try:
            dlg = self._new_time_dialog(title, parse_hhmm(default_hhmm) or "09:00")
            try:
                with self.ui_busy_ctx():
                    ok = dlg.exec() == QDialog.DialogCode.Accepted
                    t = dlg.get_hhmm() if ok else None
            finally:
                dlg.deleteLater()
            return parse_hhmm(t) if (ok and t) else None
        except Exception:
            log_exception("prompt_time")
            return None

    def prompt_egg_fields(self, title, name="", target="", account=""):
        """单个表单编辑 名称 / 目标 / 账号备注（可选），统一模态守卫与置顶。"""
        dlg = None
        try:
            dlg = QDialog(self, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
                          | Qt.WindowType.WindowCloseButtonHint)
            dlg.setWindowModality(Qt.WindowModality.WindowModal)
            dlg.setWindowTitle(title)
            dlg.setMinimumWidth(380)
            form = QFormLayout(dlg)
            name_edit = QLineEdit(dlg)
            name_edit.setText(name)
            target_edit = QLineEdit(dlg)
            target_edit.setText(target)
            account_edit = QLineEdit(dlg)
            account_edit.setText(account)
            account_edit.setPlaceholderText("可选：多账号备注，如 大号 / 小号")
            form.addRow("名称：", name_edit)
            form.addRow("网址或路径：", target_edit)
            form.addRow("账号备注：", account_edit)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, parent=dlg)
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            form.addRow(buttons)
            with self.ui_busy_ctx():
                ok = dlg.exec() == QDialog.DialogCode.Accepted
                vals = (name_edit.text(), target_edit.text(), account_edit.text(), ok)
            dlg.deleteLater()
            return vals
        except Exception:
            log_exception("prompt_egg_fields")
            if dlg is not None:
                dlg.deleteLater()
            return "", "", "", False

    @safe_slot
    def show_toast(self, text, is_error=False):
        self.toast_label.setText(str(text))
        color = ACCENT_RED if is_error else ACCENT_GOLD
        self.toast_label.setStyleSheet(
            f"color:{color};font-size:12px;background:rgba(255,255,255,0.06);"
            f"border-radius:10px;padding:6px 10px;")
        self.toast_label.show()
        self._toast_timer.start(5000)
        self._sync_height()

    @safe_slot
    def _expire_toast(self):
        self.toast_label.hide()
        self._sync_height()

    # ---------- 交互 ----------
    @safe_slot
    def enterEvent(self, _):
        # 鼠标回来立刻取消待收起计时；展开需悬停意图（停留 EDGE_HOVER_DELAY_MS），路过顶端不弹
        self._collapse_timer.stop()
        if not self.expanded:
            self._hover_timer.start()

    @safe_slot
    def leaveEvent(self, _):
        # 还没停够时间就走开：取消本次悬停展开，杜绝「碰一下就弹、刚弹又收」
        self._hover_timer.stop()
        self._schedule_collapse_check()

    def _schedule_collapse_check(self):
        if self.expanded and hasattr(self, "_collapse_timer"):
            self._collapse_timer.start()

    @safe_slot
    def _on_sliver_hover_timeout(self):
        if self.expanded:
            return
        pos = QCursor.pos()
        # 确认光标此刻仍停留在细条内才展开
        if self._sliver_visible_rect().contains(pos):
            self.expand()

    @safe_slot
    def _maybe_collapse(self):
        if self.expanded and not self._is_ui_busy():
            pos = QCursor.pos()
            if (not self.geometry().contains(pos)
                    and not self._sliver_hot_rect().contains(pos)):
                self.collapse()

    @safe_slot
    def mousePressEvent(self, e):
        # 点击灵动岛即确认已看到视觉提醒，停止闪烁；左键从当前胶囊位置直接展开，避免先闪回细条
        if e.button() == Qt.MouseButton.LeftButton and not self.expanded:
            self._hover_timer.stop()
            self._collapse_timer.stop()
            self.expand()
            self.stop_visual_alert()
        else:
            self.stop_visual_alert()
            if e.button() == Qt.MouseButton.RightButton and not self.expanded:
                # 右键菜单优先：取消悬停展开计时，避免菜单下面又弹出面板
                self._hover_timer.stop()
                self._collapse_timer.stop()
                if getattr(self, "_codex_peek_active", False):
                    self._end_codex_peek()
                self._show_island_menu(e.globalPosition().toPoint())
        super().mousePressEvent(e)

    def _build_island_menu(self):
        m = make_menu(self)
        m.addAction("展开", self.expand)
        m.addAction("设置提醒时间", self.set_remind)
        snd = QAction("提示音（取消勾选即静音）", m)
        snd.setCheckable(True)
        snd.setChecked(bool(self.store.data.get("sound", True)))
        snd.toggled.connect(self._on_sound_toggled)
        m.addAction(snd)
        vis = QAction("到期视觉闪烁提醒", m)
        vis.setCheckable(True)
        vis.setChecked(bool(self.store.data.get("expiry_visual_alert", True)))
        vis.toggled.connect(self.set_expiry_visual_enabled)
        m.addAction(vis)
        fav = QAction("联网获取网址图标（HTTPS favicon）", m)
        fav.setCheckable(True)
        fav.setChecked(bool(self.store.data.get("fetch_favicon", True)))
        fav.toggled.connect(self._toggle_favicon)
        m.addAction(fav)

        sub = m.addMenu("Codex 重置雷达")
        sub.setStyleSheet(MENU_STYLE)
        act_c_on = sub.addAction("启用 Codex 重置追踪")
        act_c_on.setCheckable(True)
        act_c_on.setChecked(bool(self._codex_core.data.get("enabled", True)))
        act_c_on.toggled.connect(self._on_codex_enabled_toggled)
        act_c_notify = sub.addAction("重置消息提醒（即时 + 预告前10/5小时）")
        act_c_notify.setCheckable(True)
        act_c_notify.setChecked(bool(self._codex_core.data.get("notify_new", True)))
        act_c_notify.toggled.connect(self._on_codex_notify_toggled)
        sub.addSeparator()
        sub.addAction("立即刷新", self.refresh_codex_manual)
        sub.addAction("查看详情与原推", self.show_codex_details)
        if self._codex_core.data.get("unread"):
            sub.addAction("清除新重置标记", self.mark_codex_read)

        if self.store.protect_corrupt:
            reset_act = QAction("备份损坏文件并重新初始化存档…", m)
            reset_act.triggered.connect(self._confirm_reset_corrupt)
            m.addAction(reset_act)
        screens = QApplication.screens()
        if len(screens) > 1:
            m.addSeparator()
            cur_name = self._resolve_screen().name() if self._resolve_screen() else ""
            for s in screens:
                label = f"放在屏幕：{s.name()}" + ("（当前）" if s.name() == cur_name else "")
                act = QAction(label, m)
                act.triggered.connect(lambda _, name=s.name(): self._choose_screen(name))
                m.addAction(act)
        m.addSeparator()
        quit_act = QAction("退出", m)
        quit_act.triggered.connect(self.quit_app)
        m.addAction(quit_act)
        return m

    def _show_island_menu(self, global_pos):
        m = self._build_island_menu()
        with self.ui_busy_ctx():
            m.exec(global_pos)
        m.deleteLater()

    @safe_slot
    def _toggle_favicon(self, checked):
        if not self.store.set_fetch_favicon(checked):
            self.show_toast(self.store.last_save_error or "设置保存失败", is_error=True)
            return
        if checked:
            for w in self.egg_widgets:
                w.reload_icon()
        self.refresh_collapsed()

    @safe_slot
    def _choose_screen(self, screen_name):
        if self.store.set_screen_name(screen_name):
            self._update_anchor()
            self._reanchor_now()

    @safe_slot
    def _confirm_reset_corrupt(self):
        t = self.prompt_text("重新初始化存档",
                             "此操作会用空存档覆盖 data.json（原损坏文件已备份保留）。输入 YES 确认：", "")
        if t is not None and t.strip() == "YES":
            if self.store.reset_corrupt_and_init():
                self.rebuild_eggs()
                self.show_toast("已重新初始化 data.json（原损坏文件已保留 .corrupt 备份）")
            else:
                self.show_toast(self.store.last_save_error or "初始化失败", is_error=True)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            if not self.expanded:
                self.expand()

    @safe_slot
    def dropEvent(self, e):
        specs = []
        invalid_paths = 0
        for url in e.mimeData().urls():
            path = url.toLocalFile()
            if path:
                if not os.path.exists(path):
                    invalid_paths += 1
                    continue
                path = os.path.abspath(path)
                base = os.path.basename(path)
                name = os.path.splitext(base)[0]
                icon_source = ""
                if path.lower().endswith(".lnk"):
                    info = inspect_lnk(path)
                    if info and info.get("target"):
                        icon_source = info["target"]
                specs.append({"name": name, "target": path, "icon_source": icon_source})
            else:
                # 浏览器地址栏拖入：非本地文件 URL，读取 http/https 字符串
                raw_url = (url.toString() or "").strip()
                norm_url = None
                if raw_url.lower().startswith(("http://", "https://")):
                    norm_url, _ = normalize_user_url(raw_url)
                if norm_url:
                    specs.append({"name": default_name_for_url(norm_url), "target": norm_url})
                else:
                    invalid_paths += 1
        # 兜底：部分浏览器拖拽只提供纯文本 URL
        if not specs and e.mimeData().hasText():
            for token in e.mimeData().text().split():
                if token.lower().startswith(("http://", "https://")):
                    norm_url, _ = normalize_user_url(token.strip())
                    if norm_url:
                        specs.append({"name": default_name_for_url(norm_url), "target": norm_url})
        added, skipped = self.store.add_eggs(specs)
        if added:
            self.rebuild_eggs()
            if not self.expanded:
                self.expand()
            else:
                self._sync_height()
        msg_parts = []
        if added:
            msg_parts.append(f"已添加 {len(added)} 枚蛋")
        if skipped or invalid_paths:
            msg_parts.append(f"跳过 {skipped + invalid_paths} 个（重复或目标无效）")
        if msg_parts:
            self.show_toast(" · ".join(msg_parts), is_error=not bool(added))
        e.acceptProposedAction()

    @safe_slot
    def add_url_egg(self):
        # 先输网址 -> 规范化 -> 自动推导默认名称供确认/修改
        url_raw, ok = self.prompt_text("新建网址蛋", "先输入网址（如 https://… 或 example.com）：")
        if not ok:
            return
        url, err = normalize_user_url(url_raw)
        if not url:
            self.show_toast(err or "网址格式不正确", is_error=True)
            return
        default_name = default_name_for_url(url)
        name, ok = self.prompt_text("确认名称", "确认或修改名称（可直接回车使用默认名）：", default_name)
        if not ok:
            return
        final_name = name.strip() or default_name
        added, skipped = self.store.add_eggs([{"name": final_name, "target": url}])
        if added:
            self.rebuild_eggs()
            if not self.expanded:
                self.expand()
            self.show_toast(f"已添加网址蛋「{final_name[:20]}」")
        else:
            msg = "该网址已在列表中（重复跳过）" if skipped else (self.store.last_save_error or "添加失败（保存未成功）")
            self.show_toast(msg, is_error=True)

    @safe_slot
    def edit_egg(self, egg_id):
        egg = self.store.get_egg(egg_id)
        if egg is None:
            self.show_toast("这枚蛋已被删除", is_error=True)
            return
        name, target, account, ok = self.prompt_egg_fields(
            "重命名 / 编辑", egg.get("name", ""), egg.get("target", ""), egg.get("account", ""))
        if not ok:
            return
        target_new = (target or "").strip()
        if target_new.lower().startswith(("http://", "https://")):
            norm_url, err = normalize_user_url(target_new)
            if not norm_url:
                self.show_toast(err or "网址格式不正确", is_error=True)
                return
            target_new = norm_url
        ok, err = self.store.edit_egg(egg_id, name, target_new, account)
        if not ok:
            self.show_toast(err or "编辑保存失败", is_error=True)
            return
        # 目标变更时刷新该行图标缓存显示
        for w in self.egg_widgets:
            if w.egg_id == egg_id:
                w.reload_icon()
        self.refresh_egg_rows()
        self.show_toast("已保存修改")

    @safe_slot
    def set_egg_state(self, egg_id, key):
        ok, err = self.store.set_egg_state(egg_id, key)
        if not ok:
            self.show_toast(err or "状态保存失败", is_error=True)
        else:
            # 用户已处理/确认状态，停止视觉闪烁
            self.stop_visual_alert()
        self.refresh_egg_rows()

    @safe_slot
    def undo_egg_claim(self, egg_id):
        ok, err = self.store.undo_claim(egg_id)
        if not ok:
            self.show_toast(err or "撤销失败", is_error=True)
        else:
            self.stop_visual_alert()
        self.refresh_egg_rows()

    @safe_slot
    def delete_egg(self, egg_or_id):
        egg_id = egg_or_id.get("id") if isinstance(egg_or_id, dict) else egg_or_id
        res = self.store.delete_egg_by_id(egg_id)
        if res is None:
            self.show_toast("删除未保存成功或该蛋已不存在", is_error=True)
            return
        idx, egg_snapshot = res
        self._deleted = (idx, egg_snapshot)
        self.undo_label.setText(f"已删除「{egg_snapshot['name']}」（8秒内可撤销）")
        self.undo_row.show()
        self._undo_timer.start(8000)
        self.rebuild_eggs()
        if self.expanded:
            self._sync_height()

    @safe_slot
    def undo_delete(self):
        if not self._deleted:
            return
        idx, egg_snapshot = self._deleted
        self._deleted = None
        self._undo_timer.stop()
        self.undo_row.hide()
        if self.store.restore_egg(egg_snapshot, idx):
            self.rebuild_eggs()
            if self.expanded:
                self._sync_height()
        else:
            self.show_toast(self.store.last_save_error or "撤销恢复失败", is_error=True)

    @safe_slot
    def _expire_undo(self):
        self._deleted = None
        self.undo_row.hide()
        if self.expanded:
            self._sync_height()

    @safe_slot
    def set_remind(self):
        cur = self.store.data.get("remind_time", "09:00")
        t = self.prompt_time("每日提醒", "提醒时间 HH:MM（到点灵动岛闪烁提醒）：", cur)
        if not t:
            return
        ok, err = self.store.set_remind(t)
        if not ok:
            self.show_toast(err or "提醒时间保存失败", is_error=True)
        else:
            self.show_toast(f"每日提醒已设为 {t}（到点闪烁提醒，当天 30 分钟内有效）")
        self.refresh_collapsed()

    # ---------- 应用「打开 / 关闭」一键切换 ----------
    def _load_open_sessions(self):
        """读取 open_sessions.json 并清掉已退出/已不存在的记录（重启后仍在运行的应用依旧显示关闭）。"""
        data = {}
        try:
            if os.path.exists(OPEN_SESSION_FILE):
                with open(OPEN_SESSION_FILE, encoding="utf-8") as f:
                    raw = json.load(f)
                apps = raw.get("apps") if isinstance(raw, dict) else None
                if isinstance(apps, dict):
                    running = None
                    for egg_id, rec in apps.items():
                        if not isinstance(rec, dict):
                            continue
                        exe = str(rec.get("exe") or "")
                        egg = self.store.get_egg(egg_id)
                        if egg is None or not exe:
                            continue
                        if resolve_app_exe(egg.get("target")) != exe:
                            continue
                        if running is None:
                            running = set(_win_list_process_exes().values())
                        if exe in running:
                            data[egg_id] = {
                                "exe": exe, "name": str(rec.get("name") or egg.get("name") or ""),
                                "launched_at": str(rec.get("launched_at") or ""),
                                "_launched_mono": time.monotonic(), "closing": False,
                            }
        except Exception:
            log_exception("load open_sessions")
        return data

    def _save_open_sessions(self):
        try:
            apps = {}
            for egg_id, rec in self._open_apps.items():
                apps[egg_id] = {"exe": rec.get("exe", ""), "name": rec.get("name", ""),
                                "launched_at": rec.get("launched_at", "")}
            atomic_write_json(OPEN_SESSION_FILE, {"version": 1, "apps": apps})
            return True
        except Exception:
            log_exception("save open_sessions")
            return False

    def app_button_mode(self, egg_id):
        """蛋行按钮状态：open / opening（打开中）/ close（应用运行中）/ closing（关闭中）。"""
        rec = getattr(self, "_open_apps", {}).get(egg_id)
        if rec:
            if rec.get("closing"):
                return "closing"
            if rec.get("opening"):
                return "opening"
            return "close"
        if getattr(self, "_opening_eggs", {}).get(egg_id):
            return "opening"
        return "open"

    @safe_slot
    def toggle_egg_app(self, egg_id):
        egg = self.store.get_egg(egg_id)
        if egg is None:
            return
        mode = self.app_button_mode(egg_id)
        if mode in ("closing", "opening"):
            return
        if mode == "close":
            self._close_launched_app(egg_id)
        else:
            self._launch_egg_app(egg_id)

    def _launch_egg_app(self, egg_id):
        egg = self.store.get_egg(egg_id)
        if egg is None or self._cleaned_up:
            return
        ok, err = open_target(egg["target"])
        if not ok:
            self.show_toast(err or "打不开目标", is_error=True)
            return
        exe = resolve_app_exe(egg["target"])
        if not exe:
            # 网址 / 脚本 / 宿主程序：不跟踪进程，仅短暂显示「打开中」再恢复「打开」
            self._opening_eggs[egg_id] = time.monotonic() + OPENING_TRANSIENT_SEC
            self._ensure_open_state_timer(force_fast=True)
            self.refresh_egg_rows()
            return
        self._open_apps[egg_id] = {
            "exe": exe, "name": egg.get("name", "") or "",
            "launched_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "_launched_mono": time.monotonic(), "opening": True, "closing": False,
        }
        self._save_open_sessions()
        log(f"app launching: {os.path.basename(exe)} (egg={egg_id})")
        self._ensure_open_state_timer(force_fast=True)
        self.refresh_egg_rows()

    def _close_launched_app(self, egg_id):
        rec = self._open_apps.get(egg_id)
        if not rec:
            return
        exe = rec.get("exe") or ""
        exes = _win_list_process_exes()
        pids = [pid for pid, p in exes.items() if p == exe]
        if not pids:
            self._open_apps.pop(egg_id, None)
            self._save_open_sessions()
            self._ensure_open_state_timer()
            self.refresh_egg_rows()
            return
        rec["closing"] = True
        rec["_close_deadline"] = time.monotonic() + OPEN_CLOSE_GRACE_SEC
        rec["_force_tries"] = 0
        sent = post_close_to_pids(pids)
        log(f"app close requested: {os.path.basename(exe)} pids={len(pids)} windows={sent}")
        self._ensure_open_state_timer(force_fast=True)
        self.refresh_egg_rows()

    def _ensure_open_state_timer(self, force_fast=False):
        timer = getattr(self, "_open_state_timer", None)
        if timer is None:
            return
        busy_transient = bool(getattr(self, "_opening_eggs", {}))
        if not self._open_apps and not busy_transient:
            timer.stop()
            return
        fast = any(r.get("closing") or r.get("opening") for r in self._open_apps.values())
        timer.setInterval(OPEN_STATE_CLOSING_POLL_MS if (fast or force_fast) else OPEN_STATE_POLL_MS)
        if not timer.isActive():
            timer.start()

    @safe_slot
    def _tick_open_state(self):
        timer = getattr(self, "_open_state_timer", None)
        if timer is None or not hasattr(self, "_open_apps"):
            return
        if not self._open_apps and not getattr(self, "_opening_eggs", {}):
            timer.stop()
            return
        try:
            exes = _win_list_process_exes()
            running = {}
            for pid, p in exes.items():
                running.setdefault(p, []).append(pid)
            now = time.monotonic()
            changed = False
            for egg_id in list(self._open_apps):
                rec = self._open_apps[egg_id]
                exe = rec.get("exe") or ""
                egg = self.store.get_egg(egg_id)
                if egg is None or resolve_app_exe(egg.get("target")) != exe:
                    self._open_apps.pop(egg_id, None)
                    changed = True
                    continue
                pids = running.get(exe, [])
                if rec.get("opening") and not rec.get("closing"):
                    if pids:
                        rec["opening"] = False
                        rec["_seen_running"] = True
                        changed = True
                        log(f"app opened: {os.path.basename(exe)} (egg={egg_id})")
                    elif now - rec.get("_launched_mono", now) > OPEN_LAUNCH_GRACE_SEC:
                        self._open_apps.pop(egg_id, None)
                        changed = True
                        log(f"app open timeout: {os.path.basename(exe)} (egg={egg_id})")
                    continue
                if rec.get("closing"):
                    name = rec.get("name") or egg.get("name") or ""
                    if not pids:
                        self._open_apps.pop(egg_id, None)
                        changed = True
                        log(f"app closed: {os.path.basename(exe)} (egg={egg_id})")
                        if self.expanded:
                            self.show_toast(f"已关闭 {name}")
                        continue
                    if now >= rec.get("_close_deadline", 0.0):
                        if visible_window_pids(pids):
                            # 还有可见窗口（多为保存确认弹窗）：不强杀，交还给用户处理
                            rec["closing"] = False
                            changed = True
                            if self.expanded:
                                self.show_toast(f"{name} 还有确认弹窗，未强关，请处理后再试")
                            log(f"app close pending (visible window): {os.path.basename(exe)}")
                            continue
                        if rec.get("_force_tries", 0) >= 2:
                            rec["closing"] = False
                            changed = True
                            if self.expanded:
                                self.show_toast(f"关闭 {name} 失败，请稍后重试", is_error=True)
                            continue
                        killed = terminate_pids(pids)
                        rec["_force_tries"] = rec.get("_force_tries", 0) + 1
                        rec["_close_deadline"] = now + 1.2
                        log(f"app force terminate: {os.path.basename(exe)} killed={killed}")
                else:
                    if pids:
                        rec["_seen_running"] = True
                    elif rec.get("_seen_running") or now - rec.get("_launched_mono", now) > OPEN_LAUNCH_GRACE_SEC:
                        # 见过进程在跑后又消失（用户自己关掉）或打开后进程没起来：恢复「打开」
                        self._open_apps.pop(egg_id, None)
                        changed = True
            for tid in list(getattr(self, "_opening_eggs", {})):
                if now >= self._opening_eggs.get(tid, 0.0):
                    self._opening_eggs.pop(tid, None)
                    changed = True
            if changed:
                self._save_open_sessions()
            self._ensure_open_state_timer()
            if changed:
                self.refresh_egg_rows()
        except Exception:
            log_exception("tick open state")

    # ---------- 外部通知桥（任务工作台等可选接入，独立于 Codex/蛋逻辑） ----------
    def _init_workbench_bridge(self):
        if wb_bridge_mod is None:
            return
        try:
            if os.path.abspath(self.store.data_file) != os.path.abspath(DATA_FILE):
                return  # 临时/测试数据实例不连外部服务
            cfg = wb_bridge_mod.load_bridge_config(BRIDGE_CONFIG_FILE)
            if not cfg.get("enabled"):
                return
            self._wb_bridge = wb_bridge_mod.WorkbenchBridge(cfg, WORKBENCH_STATE_FILE, self)
            self._wb_bridge.events_ready.connect(self._on_workbench_events)
            self._wb_bridge.status.connect(self._on_workbench_status)
            self._wb_bridge.start()
            wb = cfg.get("workbench") or {}
            log(f"workbench bridge started url={wb.get('url')} interval={wb.get('interval_sec')}s states={wb.get('states')}")
        except Exception:
            self._wb_bridge = None
            log_exception("init workbench bridge")

    def _on_workbench_status(self, ok, msg):
        if ok:
            log(f"workbench bridge ok {msg}")
        else:
            log(f"workbench bridge unavailable: {msg}", logging.WARNING)

    def _on_workbench_events(self, events):
        if not isinstance(events, list) or not events:
            return
        log(f"workbench events detected: {len(events)}")
        for evt in events:
            if isinstance(evt, dict):
                self._external_pending.append(evt)
        self._flush_external_alerts()

    def _flush_external_alerts(self):
        """把外部桥事件排队显示为现有灵动岛胶囊；不打断展开面板/其他胶囊，等空闲后再弹。"""
        if self._cleaned_up or not self._external_pending:
            self._external_retry_timer.stop()
            return
        if (self.expanded or self._is_ui_busy()
                or getattr(self, "_alert_peek_active", False)
                or getattr(self, "_codex_peek_active", False)):
            if not self._external_retry_timer.isActive():
                self._external_retry_timer.start()
            return
        evt = self._external_pending.pop(0)
        text = str(evt.get("capsule_text") or "📋 有新提醒 · 点我查看")
        width = max(120, min(600, _safe_int(evt.get("capsule_width"), EXTERNAL_PEEK_W)))
        self._notify_island_capsule(
            {}, text, width,
            str(evt.get("tray_title") or "CyberEgg 提醒"),
            str(evt.get("tray_body") or text),
            str(evt.get("toast_text") or text),
            "external-" + str(evt.get("source") or "bridge"))
        if self._external_pending:
            self._external_retry_timer.start()
        else:
            self._external_retry_timer.stop()

    # ---------- Codex 全员重置追踪交互 ----------
    @safe_slot
    def _codex_initial_fetch(self):
        if not self._cleaned_up and self._codex_core.data.get("enabled", True):
            self.refresh_codex(manual=False)

    @safe_slot
    def _on_codex_poll_timeout(self):
        if not self._cleaned_up and self._codex_core.data.get("enabled", True):
            self.refresh_codex(manual=False)

    @safe_slot
    def refresh_codex_manual(self):
        self.refresh_codex(manual=True)

    def refresh_codex(self, manual=False):
        if self._cleaned_up:
            return
        if not self._codex_core.data.get("enabled", True):
            if manual:
                self.show_toast("Codex 重置追踪已关闭，可在右键菜单重新开启", is_error=True)
            return
        if self._codex_fetcher.busy or self._codex_loading:
            if manual:
                self.show_toast("Codex 状态正在同步中，请稍候…")
            return
        if manual:
            now_m = time.monotonic()
            elapsed = now_m - self._codex_last_manual_ts
            if elapsed < CODEX_MANUAL_COOLDOWN_SEC:
                remain = int(math.ceil(CODEX_MANUAL_COOLDOWN_SEC - elapsed))
                self.show_toast(f"刷新太频繁，请 {remain} 秒后再试")
                return
            self._codex_last_manual_ts = now_m
        self._codex_loading = True
        self._codex_error = ""
        started = self._codex_fetcher.start()
        if not started:
            self._codex_loading = False
        self._sync_codex_card()

    @safe_slot
    def _on_codex_fetch_done(self, ok, payload, err_msg):
        self._codex_loading = False
        if ok and isinstance(payload, dict):
            is_new, accepted = self._codex_core.apply_status(payload)
            self._codex_error = ""
            events = {"scheduled_new": False, "watch_new": False, "countdowns": []}
            if accepted:
                events = self._codex_core.apply_messages(
                    payload,
                    include_countdown=(not self._is_ui_busy()
                                       and not getattr(self, "_alert_peek_active", False)))
            log(f"codex status ok provider={payload.get('provider')} new={is_new} accepted={accepted}")
            if accepted and self._codex_core.data.get("notify_new", True):
                # 同一轮有多种消息时只弹最紧急的一条，避免多个灵动岛胶囊互相覆盖
                if is_new:
                    self._notify_codex_new_reset(payload)
                elif events.get("scheduled_new"):
                    self._notify_codex_scheduled(payload)
                elif events.get("countdowns"):
                    self._notify_codex_countdown(payload, events["countdowns"][0])
                elif events.get("watch_new"):
                    self._notify_codex_watch(payload)
        else:
            self._codex_error = str(err_msg or "网络请求失败")
            log(f"codex status failed: {self._codex_error}", logging.WARNING)
        self._sync_codex_card()
        self.update()

    def _notify_island_capsule(self, status, text, width, tray_title, tray_body, toast_text, kind):
        """统一弹出灵动岛胶囊提醒 + 托盘气泡 + 提示音；已展开时改为面板 toast，不叠胶囊。"""
        self._sync_codex_blink_state()
        try:
            self.play_beep()
        except Exception:
            log_exception("codex play beep")
        if self.tray_icon is not None and self.tray_available:
            try:
                self.tray_icon.showMessage(tray_title, tray_body, self.tray_icon.icon(), 10000)
            except Exception:
                log_exception("codex tray message")
        if self.expanded:
            self.show_toast(toast_text)
        elif not self._is_ui_busy():
            self._start_codex_peek(status, text=text, width=width)
        log(f"island reminder notified: {kind}")

    def _notify_codex_scheduled(self, status):
        st = status or {}
        when_txt = _fmt_local(st.get("sched_for"))
        type_txt = codex_type_label(st.get("sched_type") or st.get("reset_type"))
        text = f"⏰ Codex 预告 {when_txt} {type_txt} · 点我查看"
        self._notify_island_capsule(
            st, text, CODEX_SCHED_PEEK_W, "Codex 重置预告",
            f"预告 {when_txt}（本机时间）进行{type_txt}，点灵动岛查看（{st.get('source_name')}）",
            f"Codex 有新的重置预告：{when_txt} · {type_txt}，详情见顶部卡片", "scheduled")

    def _notify_codex_watch(self, status):
        st = status or {}
        lvl_cn = "较强" if st.get("watch_level") == "strong" else "一般"
        text = "👀 Codex 重置风声 · 点我查看"
        self._notify_island_capsule(
            st, text, CODEX_PEEK_W, "Codex 重置风声",
            f"{lvl_cn}观察信号（非官方承诺），点灵动岛查看（{st.get('source_name')}）",
            f"Codex 出现{lvl_cn}重置风声，详情见顶部卡片", "watch")

    def _notify_codex_countdown(self, status, item):
        st = status or {}
        item = item or {}
        sched_for = item.get("sched_for") or st.get("sched_for")
        when_txt = _fmt_local(sched_for)
        hours = max(1, _safe_int(item.get("hours"), 1))
        text = f"⏰ 距 Codex 预告重置约 {hours} 小时 · 点我查看"
        self._notify_island_capsule(
            st, text, CODEX_SCHED_PEEK_W, "Codex 重置预告倒计时",
            f"预告 {when_txt}（本机时间）重置，还有约 {hours} 小时，点灵动岛查看",
            f"距 Codex 预告重置约 {hours} 小时（{when_txt}）", f"countdown-{item.get('milestone', '')}")

    @safe_slot
    def _check_codex_countdowns(self):
        """每 20 秒时钟检查一次 T-10h / T-5h：应用睡醒错过节点时也只补当前有效的一条。"""
        if not self._codex_core.data.get("enabled", True):
            return
        if not self._codex_core.data.get("notify_new", True):
            return
        if self._is_ui_busy() or getattr(self, "_alert_peek_active", False):
            return
        events = self._codex_core.check_schedule_countdown()
        if events:
            st = self._codex_core.data.get("cache") or {}
            self._notify_codex_countdown(st, events[0])

    def _notify_codex_new_reset(self, status):
        """新重置提醒：顶部「灵动岛」胶囊提示条 + 细条青金亮线 + 托盘气泡 + 提示音；绝不展开整块面板。"""
        self._sync_codex_blink_state()
        try:
            self.play_beep()
        except Exception:
            log_exception("codex play beep")
        if self.tray_icon is not None and self.tray_available:
            try:
                self.tray_icon.showMessage(
                    "Codex 全员额度已重置",
                    f"{codex_type_label(status.get('reset_type'))}已公布，点击灵动岛胶囊查看（{status.get('source_name')}）",
                    self.tray_icon.icon(), 10000)
            except Exception:
                log_exception("codex tray message")
        if self.expanded:
            self.show_toast("Codex 刚宣布新一轮重置！详情见顶部卡片，点「知道了」消除提醒")
        elif not self._is_ui_busy():
            self._start_codex_peek(status)
        log("codex new reset notified")

    def _apply_codex_peek_label(self, st, text=None, width=None):
        st = st or {}
        if text is None:
            type_txt = codex_type_label(st.get("reset_type")) if st else "额度重置"
            text = f"⚡ Codex {type_txt} · 点我查看"
        w = max(120, int(width or CODEX_PEEK_W))
        self._codex_peek_text = text
        self._codex_peek_w = w
        m = self.SHADOW_M
        self.collapsed_label.setGeometry(m, m, w, self.COLLAPSED_H)
        self.collapsed_label.setStyleSheet(
            f"color:{ACCENT_GOLD};font-size:13px;font-weight:700;background:transparent;")
        self.collapsed_label.setText(text)
        if self.collapsed_label.isHidden():
            self.collapsed_label.show()

    def _start_codex_peek(self, status, text=None, width=None):
        """以「灵动岛」顶部胶囊提示条提醒：不展开面板，停留数秒后自动收回细条。"""
        if self.expanded or self._is_ui_busy() or getattr(self, "_alert_peek_active", False):
            return
        w = max(120, int(width or CODEX_PEEK_W))
        first = not self._codex_peek_active
        self._codex_peek_active = True
        self._sliver_docked = False
        self._hover_timer.stop()
        self._collapse_timer.stop()
        self._radius = float(RADIUS_COLLAPSED)
        self._apply_codex_peek_label(status, text=text, width=w)
        target = self._window_rect(w, self.COLLAPSED_H)
        cur = self.geometry()
        if first:
            self.anim.stop()
            # 宽度先切到胶囊宽（此刻只有 6px 露在屏内），再平滑下滑到胶囊位置
            self.setGeometry(target.x(), cur.y(), target.width(), target.height())
            if self.geometry().topLeft() != target.topLeft():
                self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                self.anim.setDuration(EXPAND_SLIDE_MS)
                self.anim.setStartValue(self.geometry().topLeft())
                self.anim.setEndValue(target.topLeft())
                self.anim.start()
        elif self.geometry() != target:
            self.setGeometry(target)
        self._update_mask()
        self.update()
        self._codex_peek_timer.start(CODEX_PEEK_DURATION_MS)
        self._sync_codex_blink_state()
        log("codex peek shown")

    def _clear_codex_peek(self):
        self._codex_peek_active = False
        self._codex_peek_text = ""
        self._codex_peek_w = CODEX_PEEK_W
        timer = getattr(self, "_codex_peek_timer", None)
        if timer is not None:
            timer.stop()
        if not self.expanded:
            self.collapsed_label.hide()

    def _end_codex_peek(self):
        if not self._codex_peek_active:
            return
        self._codex_peek_active = False
        self._codex_peek_timer.stop()
        self._codex_peek_text = ""
        self._codex_peek_w = CODEX_PEEK_W
        self.expanded = False
        self.retracted = True
        self.collapse()

    @safe_slot
    def _on_codex_peek_timeout(self):
        if not self._codex_peek_active:
            return
        if self.expanded:
            self._clear_codex_peek()
            return
        if self._is_ui_busy() or self.geometry().contains(QCursor.pos()):
            self._codex_peek_timer.start(CODEX_PEEK_EXTEND_MS)
            return
        self._end_codex_peek()

    def _sync_codex_blink_state(self):
        timer = getattr(self, "_codex_blink_timer", None)
        if timer is None or not hasattr(self, "_codex_core"):
            return
        need = (bool(self._codex_core.data.get("unread")) and self.retracted and not self.expanded
                and not getattr(self, "_codex_peek_active", False)
                and not getattr(self, "_alert_peek_active", False))
        if need and not timer.isActive():
            self._codex_blink_phase = True
            timer.start()
        elif not need and timer.isActive():
            timer.stop()
            self._codex_blink_phase = False

    @safe_slot
    def _tick_codex_blink(self):
        if not (self._codex_core.data.get("unread") and self.retracted and not self.expanded
                and not getattr(self, "_alert_peek_active", False)):
            self._sync_codex_blink_state()
            self.update()
            return
        self._codex_blink_phase = not self._codex_blink_phase
        self.update()

    @staticmethod
    def _set_label_if_changed(lbl, text):
        if lbl.text() != text:
            lbl.setText(text)

    @staticmethod
    def _set_qss_if_changed(w, qss):
        if getattr(w, "_applied_codex_qss", None) != qss:
            w.setStyleSheet(qss)
            w._applied_codex_qss = qss

    @safe_slot
    def _sync_codex_card(self):
        if not hasattr(self, "_codex_core") or self._codex_card is None:
            return
        enabled = bool(self._codex_core.data.get("enabled", True))
        if self._codex_card.isHidden() == enabled:
            self._codex_card.setVisible(enabled)
            if self.expanded:
                self._sync_height()
        bar = getattr(self, "_codex_alert_bar", None)
        unread = enabled and bool(self._codex_core.data.get("unread"))
        if bar is not None:
            if bar.isHidden() == unread:
                bar.setVisible(unread)
                if self.expanded:
                    self._sync_height()
            if unread:
                cache = self._codex_core.data.get("cache") or {}
                type_txt = codex_type_label(cache.get("reset_type")) if cache else "额度重置"
                if cache and cache.get("usable_until") and type_txt == "储存重置":
                    alert_txt = f"Codex 有新储存重置！请在 {_fmt_local(cache.get('usable_until'))} 前使用"
                elif cache and cache.get("latest_at"):
                    alert_txt = f"Codex 有新重置！{_fmt_local(cache.get('latest_at'))} · {type_txt}"
                else:
                    alert_txt = "Codex 有新重置！"
                self._set_label_if_changed(self.codex_alert_label, alert_txt)
                self.codex_alert_label.setToolTip(alert_txt + "\n点「知道了」或点下方卡片查看详情后消除提醒")
        if not enabled:
            self._sync_codex_blink_state()
            return

        v = build_codex_view(
            self._codex_core.data.get("cache"), None,
            unread=bool(self._codex_core.data.get("unread")),
            loading=bool(self._codex_loading),
            error=self._codex_error,
            last_ok_at=self._codex_core.data.get("last_ok_at"))
        self._set_label_if_changed(self.codex_badge, v["badge_text"])
        b_style = _CODEX_BADGE_STYLE_MAP.get(v["badge_kind"], _CODEX_BADGE_STYLE_MAP["normal"])
        self._set_qss_if_changed(self.codex_badge, b_style + "border-radius:8px;padding:1px 6px;font-size:10px;background-clip:padding;")
        self._set_label_if_changed(self.codex_l1, v["line1"])
        self._set_label_if_changed(self.codex_stats, v["stats_text"])
        self._set_label_if_changed(self.codex_l3, v["line3"])
        l3_color = ACCENT_GOLD if v["l3_tone"] == "signal" else (ACCENT_RED if v["l3_tone"] == "error" else TEXT_SECONDARY)
        self._set_qss_if_changed(self.codex_l3, f"color:{l3_color};font-size:11px;background:transparent;")
        border_col = "rgba(46,230,200,0.55)" if self._codex_core.data.get("unread") else "rgba(46,230,200,0.18)"
        c_style = f"QFrame#codexCard{{background:{CARD_BG};border:1px solid {border_col};border-radius:14px;}}"
        if getattr(self._codex_card, "_applied_codex_qss", None) != c_style:
            self._codex_card.setStyleSheet(c_style)
            self._codex_card._applied_codex_qss = c_style
        tt = v["tooltip"] + "\n点击卡片或「详情」查看原推并消除新重置标记；右键可开关追踪。"
        if self.codex_l1.toolTip() != tt:
            for w in (self._codex_card, self.codex_badge, self.codex_l1, self.codex_stats, self.codex_l3):
                w.setToolTip(tt)
        self.codex_refresh_btn.setEnabled(not self._codex_loading)
        self._sync_codex_blink_state()

    @safe_slot
    def mark_codex_read(self):
        self._codex_core.mark_read()
        self._sync_codex_card()
        self.update()

    @safe_slot
    def _on_codex_card_clicked(self):
        if self._codex_core.data.get("unread"):
            self.mark_codex_read()
        self.show_codex_details()

    @safe_slot
    def _open_codex_from_tray(self):
        self.expand_from_tray()
        self.refresh_codex(manual=True)

    @safe_slot
    def _on_codex_enabled_toggled(self, checked):
        ok = self._codex_core.set_enabled(checked)
        if not ok:
            self.show_toast("Codex 设置保存失败", is_error=True)
        if checked:
            self._sync_codex_card()
            if self.expanded:
                self._sync_height()
            self.refresh_codex(manual=False)
            self._codex_poll_timer.start()
        else:
            if getattr(self, "_codex_peek_active", False):
                self._end_codex_peek()
            self._sync_codex_card()
            self._codex_poll_timer.stop()
            self.update()
            if self.expanded:
                self._sync_height()

    @safe_slot
    def _on_codex_notify_toggled(self, checked):
        if not self._codex_core.set_notify_new(checked):
            self.show_toast("Codex 设置保存失败", is_error=True)
        if not checked and getattr(self, "_codex_peek_active", False):
            self._end_codex_peek()
        self._sync_codex_card()
        self.update()

    @safe_slot
    def show_codex_details(self):
        self.mark_codex_read()
        st = self._codex_core.data.get("cache")
        dlg = QDialog(self, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
                      | Qt.WindowType.WindowCloseButtonHint)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setWindowTitle("Codex 重置详情")
        dlg.setMinimumWidth(440)
        dlg.setStyleSheet(
            f"QDialog{{background:{BODY_BG};}}"
            f"QLabel{{color:{TEXT_SECONDARY};background:transparent;font-size:12px;}}"
            f"QLabel#head{{color:{TEXT_PRIMARY};font-size:15px;font-weight:600;}}"
            f"QFrame#box{{background:{CARD_BG};border:1px solid rgba(255,255,255,0.08);border-radius:12px;}}"
            f"QPushButton{{background:{CARD_BG};color:{TEXT_PRIMARY};border:1px solid rgba(255,255,255,0.14);"
            "border-radius:14px;padding:8px 14px;font-size:12px;font-weight:600;}"
            f"QPushButton:hover{{border-color:{ACCENT_CYAN};color:{ACCENT_CYAN};}}"
            "QPushButton:disabled{color:#636366;border-color:rgba(255,255,255,0.08);}"
            f"QPushButton#primaryBtn{{background:{ACCENT_CYAN};color:#000000;border:none;}}")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(10)
        head = QLabel("Codex 全员重置追踪详情")
        head.setObjectName("head")
        lay.addWidget(head)

        box = QFrame(dlg)
        box.setObjectName("box")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(6)
        if st:
            info = QLabel(
                f"最近重置（本地时间）：{_fmt_local(st.get('latest_at'))}  ·  {codex_type_label(st.get('reset_type'))}\n"
                f"历史统计：累计 {st.get('total', 0)} 次  ·  平均间隔 {st.get('avg_days', 0.0):.1f} 天\n"
                + (f"{st.get('forecast_days', 7)} 天概率参考：{int(round(st['forecast_claim']*100))}%（历史频率模型估算，非官方承诺）\n"
                   if st.get("forecast_claim") is not None else "")
                + (f"储存重置有效期至（本地）：{_fmt_local(st.get('usable_until'))}（需手动使用）\n"
                   if st.get("usable_until") else "")
            )
            info.setTextFormat(Qt.TextFormat.PlainText)
            bl.addWidget(info)
            if st.get("sched_for"):
                s = QLabel(f"定时预告：{_fmt_local(st.get('sched_for'))} · 状态 {st.get('sched_status') or 'pending'}\n{st.get('sched_text')}")
                s.setWordWrap(True)
                bl.addWidget(s)
            if st.get("watch_level"):
                w = QLabel(f"观察风声（{st.get('watch_level')}）：{st.get('watch_text')}")
                w.setWordWrap(True)
                bl.addWidget(w)
            if st.get("text"):
                txt = QLabel(f"最新相关原文：{st.get('text')}")
                txt.setWordWrap(True)
                txt.setStyleSheet(f"color:{TEXT_PRIMARY};font-size:12px;background:transparent;")
                bl.addWidget(txt)
        else:
            info = QLabel("还没有成功拉到追踪站数据（" + (self._codex_error or "尚未同步") + "）。\n可点击下方「来源网站」直接查看网页。")
            info.setWordWrap(True)
            bl.addWidget(info)
        lay.addWidget(box)

        attr_url = st.get("source_home") if st else CODEX_SOURCES[0]["home"]
        attr_name = st.get("source_name") if st else "GPT Resets"
        attr_lbl = QLabel(f"数据来源：{attr_name}（CC BY 4.0 公开数据 · 免 Key 接口，点击「来源网站」支持原站）")
        attr_lbl.setWordWrap(True)
        lay.addWidget(attr_lbl)
        tip = QLabel("说明：本功能追踪 OpenAI 给全体用户额外重置额度的活动；个人账号 5 小时/每周窗口重置时间因人而异，请在 Codex 内 /status 查看。")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        tweet_url = ""
        if st:
            tweet_url = st.get("tweet_url") or st.get("sched_url") or st.get("watch_url") or ""
        b_tweet = QPushButton("查看原推 / 详情")
        b_tweet.setEnabled(bool(tweet_url))
        b_tweet.setCursor(Qt.CursorShape.PointingHandCursor)
        b_site = QPushButton("来源网站")
        b_site.setObjectName("primaryBtn")
        b_site.setCursor(Qt.CursorShape.PointingHandCursor)
        b_close = QPushButton("关闭")
        b_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btns.addWidget(b_tweet)
        btns.addWidget(b_site)
        btns.addStretch(1)
        btns.addWidget(b_close)
        lay.addLayout(btns)

        def open_and_close(url):
            ok, msg = open_target(url)
            if not ok:
                log(f"open codex link failed: {msg}", logging.WARNING)
            dlg.accept()

        b_tweet.clicked.connect(lambda: open_and_close(tweet_url))
        b_site.clicked.connect(lambda: open_and_close(attr_url))
        b_close.clicked.connect(dlg.accept)
        with self.ui_busy_ctx():
            dlg.exec()
        dlg.deleteLater()

    # ---------- 时钟 ----------
    def play_beep(self):
        if not self.store.data.get("sound", True) or sys.platform != "win32":
            return
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            log_exception("play beep")

    @safe_slot
    def tick_clock(self):
        expired = self.store.apply_expiry()
        if expired and self.store.data.get("expiry_visual_alert", True):
            # 到期不擅自响铃，只触发灵动岛视觉闪烁提醒
            self.start_visual_alert("有福利到期可领")
            log(f"expiry visual alert started: {expired}")

        now = datetime.datetime.now()
        t = today_str()
        rt = parse_hhmm(self.store.data.get("remind_time", "09:00")) or "09:00"
        hh, mm = (int(x) for x in rt.split(":"))
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        already_reminded = (self.store.data.get("last_reminded_date") == t
                            or self._reminded_session_date == t)
        catchup_end = target + datetime.timedelta(minutes=REMIND_CATCHUP_MINUTES)
        if (target <= now <= catchup_end and not already_reminded
                and self.store.pending_count() > 0 and not self._is_ui_busy()):
            # 先记内存防重复提醒，再持久化日期；视觉闪烁为主，声音受「提示音」开关控制
            self._reminded_session_date = t
            self.store.mark_reminded()
            self.start_visual_alert("每日领取提醒")
            self.play_beep()
            log("remind visual alert started")

        # Codex 预告倒计时（T-10h / T-5h）：每 20 秒检查，按持久化节点只提醒一次
        self._check_codex_countdowns()

        # 到期只改状态文本：原地刷新即可，绝不因定时器销毁行控件或菜单
        if not self._is_ui_busy():
            self.refresh_egg_rows()
        else:
            self.refresh_collapsed()


# ---------------- 单实例、崩溃日志与入口 ----------------

_MUTEX_HANDLE = None
_FAULT_FP = None


def acquire_single_instance():
    """Windows 命名互斥体防多开：进程无论正常退出还是硬崩溃，内核都会释放句柄。"""
    global _MUTEX_HANDLE
    if sys.platform != "win32":
        return True
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        handle = k32.CreateMutexW(None, 0, MUTEX_NAME)
        err = ctypes.get_last_error()
        if not handle:
            log(f"CreateMutexW failed err={err}", logging.WARNING)
            return True  # 锁创建失败不阻塞用户使用
        _MUTEX_HANDLE = handle
        if err == ERROR_ALREADY_EXISTS:
            return False
        return True
    except Exception:
        log_exception("acquire_single_instance")
        return True


def _install_crash_logging():
    global _FAULT_FP
    def excepthook(exc_type, exc, tb):
        try:
            _LOGGER.critical("unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        except Exception:
            pass

    def thread_hook(args):
        try:
            _LOGGER.critical("unhandled thread exception in %s:\n%s", args.thread,
                             "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass

    sys.excepthook = excepthook
    threading.excepthook = thread_hook
    try:
        if not faulthandler.is_enabled():
            _FAULT_FP = open(FAULT_LOG_FILE, "ab", buffering=0)
            _FAULT_FP.write(f"\n--- faulthandler started {datetime.datetime.now().isoformat()} ---\n".encode("utf-8"))
            faulthandler.enable(file=_FAULT_FP)
    except Exception as e:
        log(f"faulthandler init failed: {e}", logging.WARNING)


def main():
    _install_crash_logging()
    app = QApplication(sys.argv)
    app.setApplicationName("CyberEgg")
    app.setStyleSheet(MENU_STYLE)
    app.setQuitOnLastWindowClosed(False)
    # 全局字体：微软雅黑 / 苹方回退 + 统一字距（仅样式）
    apply_app_font(app)

    if not acquire_single_instance():
        log("another CyberEgg instance is running; new process exits")
        return 0

    try:
        island = Island()
        island.show()
        log("main loop")
        code = app.exec()
        island.cleanup()
        return code
    except SystemExit:
        raise
    except Exception:
        log_exception("fatal error in main")
        return 1


if __name__ == "__main__":
    sys.exit(main())
