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