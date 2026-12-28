import os, sys, json, time, copy, datetime, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import cyber_egg as m
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
from PyQt6.QtCore import QTimer

app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)
QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: False)

work = os.path.join(tempfile.gettempdir(), "cyberegg_test_codex")
import shutil
if os.path.exists(work):
    shutil.rmtree(work)
os.makedirs(work)
m.CODEX_TRACK_FILE = os.path.join(work, "codex_tracker.json")

results = []
def chk(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail if not cond or detail else ''}")

# 1) 样例解析（来自实测真实响应）
g_real = {
    "meta": {"generated_at": "2026-12-25T11:54:08Z"},
    "data": {
        "latest_reset": {"id": "unannounced-codex-20261219T220000Z", "reset_type": "full", "scope": "all",
                         "announced_at": "2026-12-19T22:00:00.000Z", "usable_until": None,
                         "text": "Back to 100%. What will you do this weekend?", "announced": True,
                         "source": {"type": "x_post", "url": "https://x.com/thsottiaux/status/2134413765903069224"}},
        "unannounced_reset": None, "active_watch": None, "scheduled_reset": None,
        "forecast": {"claim": 0.7732, "days": 7},
        "checked_at": "2026-12-25T11:53:12Z",
        "stats": {"total": 83, "avg_interval_days": 5.6, "days_since_last": 6},
    },
}
c_real = {
    "meta": {"generated_at": "2026-12-25T11:53:09Z"},
    "data": {
        "latest_reset": {"id": "2134413765903069224", "reset_type": "regular",
                         "announced_at": "2026-12-19T22:21:11.000Z",
                         "text": "Back to 100%. What will you do this weekend? https://t.co/gjEoQM5ZWq",
                         "source": {"type": "x_post", "author": "thsottiaux", "url": "https://x.com/thsottiaux/status/2134413765903069224"}},
        "scheduled_reset": None, "active_watch": None,
        "stats": {"total": 78, "days_since_last": 5.6, "avg_interval_days": 6.0},
    },
}
gs = m.parse_codex_status("gpt-resets", g_real)
cs = m.parse_codex_status("codex-resets", c_real)
g_placeholder = copy.deepcopy(g_real)
g_placeholder["data"]["latest_reset"]["id"] = "landed-codex-20261226T000500Z"
g_placeholder["data"]["latest_reset"]["announced_at"] = "2026-12-26T00:05:00Z"
g_placeholder["data"]["latest_reset"]["source"]["url"] = "https://x.com/thsottiaux/status/2130000000000000000"
gs_ph = m.parse_codex_status("gpt-resets", g_placeholder)
chk("主备源解析字段正确", gs["forecast_claim"] > 0.77 and gs["total"] == 83 and cs["reset_type"] == "regular")
chk("主备源同一重置 event_key 一致", gs["event_key"] == cs["event_key"] == "tw:2134413765903069224", f"{gs['event_key']} vs {cs['event_key']}")
chk("主源挂旧推文占位时优先选推文更新的来源",
    m.codex_tweet_dt(gs) == m.codex_tweet_dt(cs) and m.codex_tweet_dt(gs_ph) < m.codex_tweet_dt(cs)
    and m.choose_codex_status([gs, cs])["provider"] == "gpt-resets"
    and m.choose_codex_status([gs_ph, cs])["provider"] == "codex-resets",
    f"gs_tweet={m.codex_tweet_dt(gs)} ph_tweet={m.codex_tweet_dt(gs_ph)} chosen={m.choose_codex_status([gs_ph, cs])['provider']}")
chk("t.co 链接清洗", "t.co" not in cs["text"] and cs["text"].startswith("Back to 100%"))

for bad in (None, {}, {"data": []}, {"data": {"latest_reset": {"announced_at": "bad"}}}):
    raised = False
    try:
        m.parse_codex_status("gpt-resets", bad)
    except ValueError:
        raised = True
chk("异常结构抛 ValueError 触发备用源", raised)

# 2) Core 状态机
core_path = os.path.join(work, "unit_core.json")
core = m.CodexTrackerCore(core_path)
is_new, acc = core.apply_status(gs)
chk("首次启动只建基线不报警", is_new is False and acc is True and core.data["unread"] is False and os.path.exists(core_path))
# 切备用源（21分钟差）不报警
is_new2, acc2 = core.apply_status(cs)
chk("切备用源同事件不误报", is_new2 is False and core.data["unread"] is False)
# 不同来源用不同推文/落地占位 ID，但落地时间在 45 分钟窗内：同一重置不重复提醒、不覆盖最新缓存
alias_near = copy.deepcopy(cs)
alias_near["event_key"] = "tw:2130000000000000000"
alias_near["latest_at"] = "2026-12-19T22:05:00Z"
is_new_alias, acc_alias = core.apply_status(alias_near)
chk("不同源不同 ID 但同一时间窗不重复提醒",
    is_new_alias is False and acc_alias is True and core.data["unread"] is False
    and core.data["cache"]["event_key"] == cs["event_key"],
    f"new={is_new_alias} acc={acc_alias} cache={core.data['cache']['event_key']}")
# 新重置（新推文 ID + 时间更晚）
g_new = copy.deepcopy(g_real)
g_new["data"]["latest_reset"]["id"] = "9999999999999999999"
g_new["data"]["latest_reset"]["announced_at"] = "2026-12-26T02:00:00Z"
g_new["data"]["latest_reset"]["source"]["url"] = "https://x.com/thsottiaux/status/9999999999999999999"
ns = m.parse_codex_status("gpt-resets", g_new)
is_new3, _ = core.apply_status(ns)
chk("新重置触发 is_new 且 unread=True 并落盘", is_new3 is True and core.data["unread"] is True and m.CodexTrackerCore(core_path).data["unread"] is True)
# 迟到旧响应忽略
is_new_stale, acc_stale = core.apply_status(cs)
chk("迟到的旧缓存响应被拒绝", acc_stale is False and core.data["cache"]["event_key"] == ns["event_key"])
# mark_read 持久化
core.mark_read()
chk("标已读持久化", core.data["unread"] is False and m.CodexTrackerCore(core_path).data["unread"] is False)
# notify_new 关闭时不置 unread
core.set_notify_new(False)
g_new2 = copy.deepcopy(g_new)
g_new2["data"]["latest_reset"]["id"] = "8888888888888888888"
g_new2["data"]["latest_reset"]["announced_at"] = "2026-12-27T02:00:00Z"
g_new2["data"]["latest_reset"]["source"]["url"] = "https://x.com/thsottiaux/status/8888888888888888888"
ns2 = m.parse_codex_status("gpt-resets", g_new2)
is_new4, _ = core.apply_status(ns2)
chk("关闭提醒时不产生未读标记", core.data["unread"] is False)

# view 优先级测试
sched_st = copy.deepcopy(gs)
sched_st["sched_for"] = "2026-12-26T01:00:00Z"
v = m.build_codex_view(sched_st, None, unread=False)
chk("预告优先级高于普通状态", v["badge_kind"] == "sched" and "预告：" in v["line3"], f"{v['badge_kind']} {v['line3']}")
bank_st = copy.deepcopy(gs)
bank_st["reset_type"] = "banked"; bank_st["usable_until"] = "2026-12-31T08:00:00Z"
vb = m.build_codex_view(bank_st, None)
chk("储存重置显示有效期", "有效至" in vb["line1"], vb["line1"])

# 2b) 预告/风声消息解析：保留推文 ID 与观测时间
raw_msgs = copy.deepcopy(g_real)
raw_msgs["data"]["scheduled_reset"] = {
    "scheduled_for": "2026-12-29T21:00:00Z", "reset_type": "full", "status": "pending",
    "observed_at": "2026-12-28T11:00:00Z", "tweet_id": "1234567890123456789",
    "tweet_url": "https://x.com/thsottiaux/status/1234567890123456789",
    "author": "thsottiaux", "text": "Lands by 4pm PST today",
}
raw_msgs["data"]["active_watch"] = {
    "level": "elevated", "reset_type": "full", "expires_at": "2026-12-29T00:00:00Z",
    "observed_at": "2026-12-28T10:00:00Z", "tweet_id": "1234567890123450000",
    "tweet_url": "https://x.com/thsottiaux/status/1234567890123450000",
    "author": "thsottiaux", "text": "Something is being prepared",
}
parsed_msgs = m.parse_codex_status("gpt-resets", raw_msgs)
chk("预告/风声消息解析保留推文ID与观测时间",
    parsed_msgs["sched_id"] == "1234567890123456789"
    and parsed_msgs["sched_observed_at"] == "2026-12-28T11:00:00Z"
    and parsed_msgs["watch_id"] == "1234567890123450000"
    and parsed_msgs["watch_observed_at"] == "2026-12-28T10:00:00Z",
    f"sched={parsed_msgs['sched_id']} watch={parsed_msgs['watch_id']}")

# 2c) 预告/风声消息状态机 + T-10h/T-5h
t0 = datetime.datetime(2026, 12, 28, 0, 0, tzinfo=datetime.timezone.utc)
def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
def _sched_msgs(tid, target_dt, status="pending", text="Lands by 4pm PST", observed="2026-12-28T00:00:00Z"):
    st = copy.deepcopy(gs)
    st.update({
        "sched_for": _iso(target_dt) if isinstance(target_dt, datetime.datetime) else target_dt,
        "sched_id": tid, "sched_url": f"https://x.com/thsottiaux/status/{tid}",
        "sched_observed_at": observed, "sched_status": status,
        "sched_type": "full", "sched_text": text,
    })
    return st
def _no_sched_msgs():
    st = copy.deepcopy(gs)
    st.update({"sched_for": None, "sched_id": "", "sched_url": "", "sched_observed_at": None,
               "sched_status": "", "sched_type": "", "sched_text": ""})
    return st
def _watch_msgs(tid, text="Something is being prepared", level="elevated"):
    st = copy.deepcopy(gs)
    st.update({
        "watch_level": level, "watch_id": tid,
        "watch_url": f"https://x.com/thsottiaux/status/{tid}",
        "watch_observed_at": "2026-12-28T00:00:00Z",
        "watch_expires_at": "2026-12-28T12:00:00Z", "watch_text": text,
    })
    return st

msg_core_path = os.path.join(work, "messages_core.json")
msgs = m.CodexTrackerCore(msg_core_path)
st_far = _sched_msgs("1111111111111111111", t0 + datetime.timedelta(hours=20))
ev = msgs.apply_messages(st_far, now_utc=t0)
chk("首次见到预告只建基线不即时提醒、20h 外不倒计时",
    ev["scheduled_new"] is False and ev["countdowns"] == []
    and msgs.data["sched_key"].startswith("sched:tw:1111111111111111111")
    and msgs.data["sched_for"] == st_far["sched_for"],
    f"ev={ev} key={msgs.data['sched_key']}")
ev10 = msgs.apply_messages(st_far, now_utc=t0 + datetime.timedelta(hours=10))
chk("预告前10小时触发倒计时(约10小时)",
    len(ev10["countdowns"]) == 1 and ev10["countdowns"][0]["milestone"] == "10h"
    and ev10["countdowns"][0]["hours"] == 10,
    f"ev={ev10}")
ev10_dup = msgs.apply_messages(st_far, now_utc=t0 + datetime.timedelta(hours=10, minutes=1))
chk("同一10小时节点不重复提醒", ev10_dup["countdowns"] == [], f"ev={ev10_dup}")
msgs_reloaded = m.CodexTrackerCore(msg_core_path)
chk("10小时节点已落盘，重启后不重复",
    "10h" in msgs_reloaded.data["sched_reminded"]
    and msgs_reloaded.check_schedule_countdown(now_utc=t0 + datetime.timedelta(hours=10, minutes=2)) == [])
ev5 = msgs.apply_messages(st_far, now_utc=t0 + datetime.timedelta(hours=15))
chk("预告前5小时触发倒计时(约5小时)",
    len(ev5["countdowns"]) == 1 and ev5["countdowns"][0]["milestone"] == "5h"
    and ev5["countdowns"][0]["hours"] == 5,
    f"ev={ev5}")
ev5_dup = msgs.apply_messages(st_far, now_utc=t0 + datetime.timedelta(hours=16))
chk("5小时节点不重复，已过节点也不补发",
    ev5_dup["countdowns"] == [] and msgs.data["sched_reminded"] == ["10h", "5h"],
    f"ev={ev5_dup} reminded={msgs.data['sched_reminded']}")

# 错过 10h 节点（应用休眠/离线）后在 5h 窗口只补发一条当前有效的 5h 提醒
miss_core_path = os.path.join(work, "messages_miss.json")
miss_core = m.CodexTrackerCore(miss_core_path)
miss_core.apply_messages(st_far, now_utc=t0, include_countdown=False)  # 先建基线
miss_ev = miss_core.check_schedule_countdown(now_utc=t0 + datetime.timedelta(hours=16))
chk("错过10h节点后只补当前5h窗口的一条提醒",
    len(miss_ev) == 1 and miss_ev[0]["milestone"] == "5h"
    and miss_ev[0]["hours"] == 4,
    f"ev={miss_ev}")

# 首轮没有任何预告/风声，之后第一条预告到达也要即时提醒，且不在到达同刻重复倒计时
new_core_path = os.path.join(work, "messages_new.json")
new_core = m.CodexTrackerCore(new_core_path)
new_core.apply_messages(_no_sched_msgs(), now_utc=t0)
t1 = t0 + datetime.timedelta(hours=1)
st_new_msg = _sched_msgs("2222222222222222222", t1 + datetime.timedelta(hours=8))
ev_new = new_core.apply_messages(st_new_msg, now_utc=t1)
chk("首轮无消息后新到预告即时提醒；到达时已过10h不叠加倒计时",
    ev_new["scheduled_new"] is True and ev_new["countdowns"] == []
    and new_core.data["sched_reminded"] == ["10h"],
    f"ev={ev_new} reminded={new_core.data['sched_reminded']}")
ev_new_5 = new_core.apply_messages(st_new_msg, now_utc=t1 + datetime.timedelta(hours=3))
chk("新预告随后仍会在前5小时提醒",
    len(ev_new_5["countdowns"]) == 1 and ev_new_5["countdowns"][0]["milestone"] == "5h",
    f"ev={ev_new_5}")
# 到达时已进入 5h 内：即时消息已告知准确时间，不再同刻追加 5h 倒计时
st_late = _sched_msgs("2333333333333333333", t1 + datetime.timedelta(hours=4))
ev_late = new_core.apply_messages(st_late, now_utc=t1)
late_later = new_core.apply_messages(st_late, now_utc=t1 + datetime.timedelta(hours=1))
chk("距重置不足5h的新预告只发即时提醒，不重复倒计时",
    ev_late["scheduled_new"] is True and ev_late["countdowns"] == []
    and late_later["countdowns"] == [],
    f"ev={ev_late} later={late_later}")

# 同一条消息改口改时间：按新时间重排节点
shift_path = os.path.join(work, "messages_shift.json")
shift_core = m.CodexTrackerCore(shift_path)
t2 = t0 + datetime.timedelta(days=1)
shift_core.apply_messages(_sched_msgs("3333333333333333333", t2 + datetime.timedelta(hours=20)), now_utc=t2)
st_shifted = _sched_msgs("3333333333333333333", t2 + datetime.timedelta(hours=21))
ev_shift = shift_core.apply_messages(st_shifted, now_utc=t2 + datetime.timedelta(minutes=30))
chk("同一条预告改时间后重排倒计时节点",
    ev_shift["scheduled_new"] is False and ev_shift["countdowns"] == []
    and shift_core.data["sched_reminded"] == []
    and shift_core.data["sched_for"] == st_shifted["sched_for"],
    f"ev={ev_shift} reminded={shift_core.data['sched_reminded']}")
ev_shift10 = shift_core.apply_messages(st_shifted, now_utc=t2 + datetime.timedelta(hours=11))
chk("改时间后新的10小时节点会再次提醒",
    len(ev_shift10["countdowns"]) == 1 and ev_shift10["countdowns"][0]["milestone"] == "10h",
    f"ev={ev_shift10}")

# 预告取消/落地后清空有效时间，不再在 10h/5h 节点提醒
cancel_path = os.path.join(work, "messages_cancel.json")
cancel_core = m.CodexTrackerCore(cancel_path)
cancel_core.apply_messages(st_far, now_utc=t0, include_countdown=False)
ev_cancel = cancel_core.apply_messages(_no_sched_msgs(), now_utc=t0 + datetime.timedelta(hours=1))
chk("预告取消后清空有效时间且不再提醒",
    ev_cancel["countdowns"] == [] and cancel_core.data["sched_for"] == ""
    and cancel_core.check_schedule_countdown(now_utc=t0 + datetime.timedelta(hours=10)) == [],
    f"ev={ev_cancel} sched_for={cancel_core.data['sched_for']!r}")

# 风声消息即时提醒 + 去重 + 落盘
watch_core_path = os.path.join(work, "messages_watch.json")
watch_core = m.CodexTrackerCore(watch_core_path)
w1 = _watch_msgs("4444444444444444444")
w2 = _watch_msgs("4555555555555555555", text="More hints are coming", level="strong")
ev_w0 = watch_core.apply_messages(_no_sched_msgs(), now_utc=t0)
ev_w1 = watch_core.apply_messages(w1, now_utc=t0 + datetime.timedelta(minutes=5))
ev_w2 = watch_core.apply_messages(w2, now_utc=t0 + datetime.timedelta(minutes=10))
ev_w2_dup = watch_core.apply_messages(w2, now_utc=t0 + datetime.timedelta(minutes=15))
chk("首轮后新到风声即时提醒且同一风声不重复",
    ev_w0["watch_new"] is False and ev_w1["watch_new"] is True
    and ev_w2["watch_new"] is True and ev_w2_dup["watch_new"] is False,
    f"w0={ev_w0} w1={ev_w1} w2={ev_w2} dup={ev_w2_dup}")
watch_reloaded = m.CodexTrackerCore(watch_core_path)
chk("风声去重键落盘，重启不重复提醒",
    watch_reloaded.data["watch_key"].endswith("4555555555555555555")
    and watch_reloaded.apply_messages(w2, now_utc=t0 + datetime.timedelta(minutes=20))["watch_new"] is False)

# 3) Island UI 与数据隔离测试
data_file = os.path.join(work, "data.json")
seed = m.default_data()
seed["fetch_favicon"] = False
seed["eggs"] = [m.make_egg("示例应用A", "https://a.example.com")]
with open(data_file, "w", encoding="utf-8") as f:
    json.dump(seed, f, ensure_ascii=False, indent=2)
with open(data_file, "rb") as f:
    data_bytes_before = f.read()
store = m.Store(data_file=data_file, backup_file=os.path.join(work, "data.json.bak"))

island = m.Island(store=store)
try:
    chk("卡片默认可见且固定高度 86px", not island._codex_card.isHidden() and island._codex_card.height() == 86, f"hidden={island._codex_card.isHidden()} h={island._codex_card.height()}")
    # 菜单构建验证
    menu = island._build_island_menu()
    submenus = [a for a in menu.actions() if a.menu() is not None and a.text() == "Codex 重置雷达"]
    chk("右键菜单含 Codex 子菜单与开关项", len(submenus) == 1 and len(submenus[0].menu().actions()) >= 5,
        f"submenus={len(submenus)} acts={len(submenus[0].menu().actions()) if submenus else 0}")
    menu.deleteLater()

    # 基线用 ns（2026-12-27 那条，core 测试里的较晚时间）作为初始模拟，避免与真实线上冲突
    base_ns = gs
    island._on_codex_fetch_done(True, base_ns, "")
    chk("UI 首次基线无未读、文案含最近时间", island._codex_core.data["unread"] is False and "最近：" in island.codex_l1.text() and "%" in island.codex_stats.text(),
        f"l1={island.codex_l1.text()} stats={island.codex_stats.text()}")

    # 模拟新重置到达（细条停靠状态）
    g_live_new = copy.deepcopy(g_new)
    g_live_new["data"]["latest_reset"]["id"] = "7777777777777777777"
    g_live_new["data"]["latest_reset"]["announced_at"] = (datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    g_live_new["data"]["latest_reset"]["source"]["url"] = "https://x.com/thsottiaux/status/7777777777777777777"
    st_new_live = m.parse_codex_status("gpt-resets", g_live_new)
    island._on_codex_fetch_done(True, st_new_live, "")
    target_w = m.CODEX_PEEK_W + 2 * island.SHADOW_M
    chk("新重置时以灵动岛胶囊提醒（不展开面板）",
        island._codex_core.data["unread"] is True and island._codex_peek_active is True
        and island.expanded is False and island.panel.isHidden() is True
        and island.width() == target_w and not island.collapsed_label.isHidden()
        and "Codex" in island.collapsed_label.text() and "点我查看" in island.collapsed_label.text(),
        f"peek={island._codex_peek_active} exp={island.expanded} w={island.width()} txt={island.collapsed_label.text()}")
    chk("胶囊提醒期间细条闪烁暂停、提醒条已呈未读态",
        not island._codex_blink_timer.isActive() and not island._codex_alert_bar.isHidden()
        and "新重置" in island.codex_alert_label.text(),
        f"blink={island._codex_blink_timer.isActive()} barHidden={island._codex_alert_bar.isHidden()} txt={island.codex_alert_label.text()}")
    chk("胶囊提醒自动收回计时已启动", island._codex_peek_timer.isActive())
    for _ in range(42):
        app.processEvents()
        time.sleep(0.01)
    peek_target = island._window_rect(m.CODEX_PEEK_W, island.COLLAPSED_H)
    chk("胶囊滑出到位并停在顶端（未落回细条）",
        island.geometry().topLeft() == peek_target.topLeft() and island._codex_peek_active is True
        and island._sliver_docked is False, f"pos={island.geometry().topLeft()} target={peek_target.topLeft()}")

    # 同一事件重复拉取不重复提醒
    island._on_codex_fetch_done(True, st_new_live, "")
    chk("同一重置不重复触发胶囊提醒", island._codex_peek_active is True and island.expanded is False)

    # 光标停在胶囊上：到点续时，不硬收
    class _FakeCurInside:
        @staticmethod
        def pos():
            return island.geometry().center()
    orig_cursor = m.QCursor
    m.QCursor = _FakeCurInside
    try:
        island._on_codex_peek_timeout()
    finally:
        m.QCursor = orig_cursor
    chk("光标停在胶囊上时续时不收起", island._codex_peek_active is True and island._codex_peek_timer.isActive())

    # 光标离开：到点自动收回细条并恢复青金闪烁
    class _FakeCurOutside:
        @staticmethod
        def pos():
            return m.QPoint(3, 3)
    m.QCursor = _FakeCurOutside
    try:
        island._on_codex_peek_timeout()
    finally:
        m.QCursor = orig_cursor
    for _ in range(40):
        app.processEvents()
        time.sleep(0.01)
    chk("胶囊到点自动收回细条，未读仍保留并恢复闪烁",
        island._codex_peek_active is False and island._sliver_docked is True
        and island.geometry() == island._retracted_rect() and island.collapsed_label.isHidden()
        and island._codex_core.data["unread"] is True and island._codex_blink_timer.isActive(),
        f"peek={island._codex_peek_active} docked={island._sliver_docked} unread={island._codex_core.data['unread']} blink={island._codex_blink_timer.isActive()}")

    # 视觉提醒在 pending=0 时的 tick_alert 不影响 codex 未读
    island.tick_alert()
    chk("codex 未读不受蛋 pending_count 影响", island._codex_core.data["unread"] is True)

    # 展开面板：不自动吞掉未读，需点「知道了」或看详情确认
    island.expand()
    for _ in range(35):
        app.processEvents()
        time.sleep(0.01)
    chk("展开面板后未读与提醒条保留（需明确确认）",
        island.expanded is True and island._codex_core.data["unread"] is True
        and not island._codex_alert_bar.isHidden() and not island._codex_blink_timer.isActive())
    island.mark_codex_read()
    chk("点知道了/确认后消除未读并隐藏提醒条",
        island._codex_core.data["unread"] is False and island._codex_alert_bar.isHidden()
        and m.CodexTrackerCore(island._codex_core.path).data["unread"] is False)

    # 已展开时来新重置：只出 toast + 提醒条，不再弹胶囊
    g_live_new2 = copy.deepcopy(g_live_new)
    g_live_new2["data"]["latest_reset"]["id"] = "6666666666666666666"
    g_live_new2["data"]["latest_reset"]["announced_at"] = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    g_live_new2["data"]["latest_reset"]["source"]["url"] = "https://x.com/thsottiaux/status/6666666666666666666"
    st_new_live2 = m.parse_codex_status("gpt-resets", g_live_new2)
    island._on_codex_fetch_done(True, st_new_live2, "")
    chk("已展开时来新重置：提醒条亮起、不叠胶囊",
        island._codex_core.data["unread"] is True and island._codex_peek_active is False
        and not island._codex_alert_bar.isHidden())
    island.mark_codex_read()

    # 手动刷新冷却防连刷：拦截 fetcher.start
    island.collapse()
    island._codex_loading = False
    island._codex_last_manual_ts = 0.0
    orig_start = island._codex_fetcher.start
    cnt = {"n": 0}
    def fake_start():
        cnt["n"] += 1
        return True
    island._codex_fetcher.start = fake_start
    try:
        island.refresh_codex(manual=True)
        island.refresh_codex(manual=True)
        chk("手动刷新 20 秒冷却防连刷生效", cnt["n"] == 1, f"calls={cnt['n']}")
        island._codex_loading = True  # 模拟在飞期间
        island._codex_last_manual_ts = 0.0
        island.refresh_codex(manual=True)
        chk("加载中禁止叠加请求", cnt["n"] == 1, f"calls={cnt['n']}")
    finally:
        island._codex_fetcher.start = orig_start
        island._codex_loading = False

    # 开关持久化与卡片显隐
    island._on_codex_enabled_toggled(False)
    chk("关闭追踪隐藏卡片且停止轮询", island._codex_card.isHidden() and not island._codex_poll_timer.isActive())
    island._on_codex_enabled_toggled(True)
    chk("开启追踪恢复卡片并启动轮询", not island._codex_card.isHidden() and island._codex_poll_timer.isActive())
    island._codex_loading = False  # 上面开启触发了真实 fetch，先不干扰，测试结尾会 cleanup

    with open(data_file, "rb") as f:
        data_bytes_after = f.read()
    chk("data.json 字节级完全未变（蛋数据零污染）", data_bytes_before == data_bytes_after)
finally:
    island.cleanup()
    island.close()
    island.deleteLater()
    app.processEvents()

# 3b) 预告/风声/倒计时灵动岛胶囊 UI
orig_codex_track = m.CODEX_TRACK_FILE
m.CODEX_TRACK_FILE = os.path.join(work, "codex_tracker_ui_msgs.json")
data_file2 = os.path.join(work, "data_msgs.json")
seed2 = m.default_data()
seed2["fetch_favicon"] = False
with open(data_file2, "w", encoding="utf-8") as f:
    json.dump(seed2, f, ensure_ascii=False, indent=2)
store2 = m.Store(data_file=data_file2, backup_file=os.path.join(work, "data_msgs.json.bak"))
island2 = m.Island(store=store2)
try:
    island2._on_codex_fetch_done(True, gs, "")
    chk("消息轮次首轮基线不弹胶囊",
        island2._codex_peek_active is False and island2._codex_core.data["messages_initialized"] is True)
    now_u = datetime.datetime.now(datetime.timezone.utc)
    when_str = (now_u + datetime.timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
    st_ui_sched = copy.deepcopy(gs)
    st_ui_sched.update({
        "sched_for": when_str, "sched_id": "5555555555555555555",
        "sched_url": "https://x.com/thsottiaux/status/5555555555555555555",
        "sched_observed_at": now_u.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sched_status": "pending", "sched_type": "full", "sched_text": "Lands by 4pm PST",
    })
    island2._on_codex_fetch_done(True, st_ui_sched, "")
    sched_txt = island2.collapsed_label.text()
    chk("新预告到达立即弹出灵动岛胶囊并显示准确本地时间",
        island2._codex_peek_active is True and island2.expanded is False
        and island2.width() == m.CODEX_SCHED_PEEK_W + 2 * island2.SHADOW_M
        and "Codex 预告" in sched_txt and m._fmt_local(when_str) in sched_txt
        and "点我查看" in sched_txt,
        f"active={island2._codex_peek_active} w={island2.width()} txt={sched_txt}")

    # 模拟时钟推进到预告前约 5 小时：tick_clock 应弹倒计时胶囊，且同一节点只响一次
    island2._codex_core.data["sched_for"] = (now_u + datetime.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    beeps = {"n": 0}
    orig_beep = island2.play_beep
    island2.play_beep = lambda: beeps.__setitem__("n", beeps["n"] + 1)
    island2.store.data["remind_time"] = (datetime.datetime.now() + datetime.timedelta(hours=2)).strftime("%H:%M")
    try:
        island2.tick_clock()
        txt5 = island2.collapsed_label.text()
        chk("tick_clock 在预告前5小时弹倒计时胶囊并提醒一次",
            beeps["n"] == 1 and island2._codex_peek_active is True
            and "约 5 小时" in txt5 and "点我查看" in txt5
            and island2.width() == m.CODEX_SCHED_PEEK_W + 2 * island2.SHADOW_M
            and "5h" in island2._codex_core.data["sched_reminded"],
            f"beeps={beeps['n']} txt={txt5} reminded={island2._codex_core.data['sched_reminded']}")
        island2.tick_clock()
        chk("同一5小时节点再次 tick_clock 不重复提醒", beeps["n"] == 1, f"beeps={beeps['n']}")
    finally:
        island2.play_beep = orig_beep

    # 新风声消息：即时弹胶囊（复用当前胶囊，不展开面板）
    st_ui_watch = copy.deepcopy(gs)
    st_ui_watch.update({
        "watch_level": "elevated", "watch_id": "5666666666666666666",
        "watch_url": "https://x.com/thsottiaux/status/5666666666666666666",
        "watch_observed_at": now_u.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "watch_expires_at": (now_u + datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "watch_text": "Something is being prepared",
    })
    island2._on_codex_fetch_done(True, st_ui_watch, "")
    watch_txt = island2.collapsed_label.text()
    chk("新风声消息即时弹灵动岛胶囊",
        island2._codex_peek_active is True and "风声" in watch_txt and "点我查看" in watch_txt
        and island2.width() == m.CODEX_PEEK_W + 2 * island2.SHADOW_M,
        f"active={island2._codex_peek_active} w={island2.width()} txt={watch_txt}")
    chk("预告与风声去重键已落盘",
        m.CodexTrackerCore(m.CODEX_TRACK_FILE).data["sched_key"].endswith("5555555555555555555")
        and m.CodexTrackerCore(m.CODEX_TRACK_FILE).data["watch_key"].endswith("5666666666666666666"))
finally:
    island2.cleanup()
    island2.close()
    island2.deleteLater()
    app.processEvents()
    m.CODEX_TRACK_FILE = orig_codex_track

# 4) 真实 QNAM 拉取（独立 fetcher，不动上面 UI 的缓存；联网用例默认跳过，设 CYBEREGG_NET_TESTS=1 开启）
if os.environ.get("CYBEREGG_NET_TESTS") == "1":
    fetch_res = {}
    f = m.CodexStatusFetcher()
    f.done.connect(lambda ok, p, e: fetch_res.update(ok=ok, p=p, e=e))
    f.start()
    t0 = time.time()
    while not fetch_res and time.time() - t0 < 90:
        app.processEvents()
        time.sleep(0.05)
    f.abort_all()
    chk("真实 QNAM 拉取主/备源成功", fetch_res.get("ok") is True,
        f"dt={time.time()-t0:.1f}s err={fetch_res.get('e')} latest={(fetch_res.get('p') or {}).get('latest_at')}")
else:
    chk("真实 QNAM 拉取主/备源成功（默认跳过，设 CYBEREGG_NET_TESTS=1 开启）", True)

fails = [r for r in results if not r[1]]
print(f"\nTOTAL={len(results)} PASS={len(results)-len(fails)} FAIL={len(fails)}")
sys.exit(1 if fails else 0)