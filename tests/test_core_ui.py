# -*- coding: utf-8 -*-
"""Offscreen isolated regression tests for CyberEgg (never touches real data.json/log/process)."""
import os
import sys
import copy
import json
import datetime
import importlib.util
import traceback
import shutil
import tempfile
import time

sys.dont_write_bytecode = True
os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 复制被测源码到临时隔离目录再导入，日志/图标/存档全部写在临时目录，不污染仓库
BASE = os.path.join(tempfile.gettempdir(), "cyberegg_test_core_ui")
if os.path.exists(BASE):
    shutil.rmtree(BASE)
os.makedirs(BASE, exist_ok=True)
shutil.copy2(os.path.join(ROOT, "cyber_egg.py"), os.path.join(BASE, "cyber_egg.py"))

from PyQt6.QtWidgets import QApplication, QLabel, QSystemTrayIcon
from PyQt6.QtCore import QUrl, QMimeData, QPointF, QEvent, Qt
from PyQt6.QtGui import QMouseEvent

spec = importlib.util.spec_from_file_location("cyber_egg_iso", os.path.join(BASE, "cyber_egg.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

app = QApplication.instance() or QApplication([])
app.setQuitOnLastWindowClosed(False)

CASE_ROOT = os.path.join(BASE, "cases")
os.makedirs(CASE_ROOT, exist_ok=True)
_case_idx = 0
created_islands = []


def make_store(eggs=None, **root):
    global _case_idx
    _case_idx += 1
    cdir = os.path.join(CASE_ROOT, f"case_{_case_idx}")
    os.makedirs(cdir, exist_ok=True)
    d = mod.default_data()
    d["fetch_favicon"] = False  # offline tests: never request favicons
    d["eggs"] = eggs or []
    d.update(root)
    p = os.path.join(cdir, "data.json")
    b = os.path.join(cdir, "data.json.bak")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    return mod.Store(data_file=p, backup_file=b)


def make_island(eggs=None, **root):
    store = make_store(eggs=eggs, **root)
    isl = mod.Island(store=store)
    created_islands.append(isl)
    return isl


def action_by_text(menu, text):
    for a in menu.actions():
        if a.text() == text:
            return a
    raise AssertionError(f"Action not found: {text}; menu={[a.text() for a in menu.actions()]}")


class FakeDropEvent:
    def __init__(self, urls=None, text=""):
        self._mime = QMimeData()
        if urls:
            self._mime.setUrls(urls)
        if text:
            self._mime.setText(text)
        self.accepted = False

    def mimeData(self):
        return self._mime

    def acceptProposedAction(self):
        self.accepted = True


results = []


def run_case(name, fn):
    try:
        fn()
        results.append((name, True, ""))
        print(f"[PASS] {name}", flush=True)
    except Exception as e:
        results.append((name, False, f"{e}\n{traceback.format_exc()}"))
        print(f"[FAIL] {name}: {e}\n{traceback.format_exc()}", flush=True)


# T0: 旧版存档迁移保留 3 蛋与 claim_count；全无蛋文案诚实
def t0():
    legacy_raw = {
        "version": 1,
        "eggs": [
            {"id": "aaa111", "name": "示例应用1", "target": "https://a.example.com",
             "state": "none", "claim_count": 5, "last_claimed_at": "2026-01-01T09:00:00"},
            {"id": "bbb222", "name": "示例应用2", "target": "https://b.example.com",
             "state": "none", "claim_count": 2, "last_claimed_at": "2026-01-01T09:05:00"},
            {"id": "ccc333", "name": "示例应用3", "target": "https://c.example.com",
             "state": "none", "claim_count": 1, "last_claimed_at": "2026-01-01T09:10:00"},
        ],
        "remind_time": "09:00",
        "fetch_favicon": False,  # 离线用例：旧存档迁移不触发 favicon 联网
    }
    store = make_store()
    with open(store.data_file, "w", encoding="utf-8") as f:
        json.dump(legacy_raw, f, ensure_ascii=False, indent=2)
    store = mod.Store(data_file=store.data_file, backup_file=store.backup_file)
    isl = mod.Island(store=store)
    created_islands.append(isl)
    orig = legacy_raw["eggs"]
    assert len(isl.store.data["eggs"]) == len(orig) == 3
    for o, n in zip(orig, isl.store.data["eggs"]):
        assert n["id"] == o["id"] and n["name"] == o["name"]
        assert n["claim_count"] == o["claim_count"], (n["claim_count"], o["claim_count"])
        assert n["state"] == o["state"] == "none"
        assert n["last_claimed_at"] == o["last_claimed_at"]
    isl.refresh_collapsed()
    txt = isl.collapsed_label.text()
    assert "已领完" not in txt and "今日无待领" in txt, txt
    labels = [l.text() for l in isl.panel.findChildren(QLabel)]
    assert any("无蛋" in s and "重试" in s and "不计待领" in s for s in labels), labels
    assert store.data["expiry_visual_alert"] is True


# T1: One-click claim + undo via real button.click(); no count inflation across cycles
def t1():
    isl = make_island([mod.make_egg("E1", "https://e1.example.com")])
    w = isl.egg_widgets[0]
    eid = w.egg_id
    assert w.state_btn.text() == "领取"
    w.state_btn.click()
    e = isl.store.get_egg(eid)
    assert e["state"] == "claimed" and e["claim_count"] == 1, e
    first_at = e["last_claimed_at"]
    assert w.state_btn.text() == "已领"
    # Undo rolls back this cycle's count and time
    w.state_btn.click()
    e = isl.store.get_egg(eid)
    assert e["state"] == "pending" and e["claim_count"] == 0, e
    assert e["last_claimed_at"] is None
    assert w.state_btn.text() == "领取"
    # Re-claim repeatedly within same cycle: never exceeds 1
    for _ in range(4):
        w.state_btn.click()
        assert isl.store.get_egg(eid)["claim_count"] == 1
        w.state_btn.click()
        assert isl.store.get_egg(eid)["claim_count"] == 0
    w.state_btn.click()
    assert isl.store.get_egg(eid)["claim_count"] == 1
    assert first_at is not None
    # Simulate expiry -> next cycle can count again once
    e = isl.store.get_egg(eid)
    e["last_claimed_at"] = (datetime.datetime.now() - datetime.timedelta(hours=25)).isoformat(timespec="seconds")
    exp = isl.store.apply_expiry()
    assert exp and e["state"] == "pending"
    w.state_btn.click()
    assert isl.store.get_egg(eid)["claim_count"] == 2


# T2: Right-click four-state direct set via real QAction.trigger(); failed/none counting & legend
def t2():
    isl = make_island([mod.make_egg("A", "https://a.example.com"), mod.make_egg("B", "https://b.example.com")])
    w0, w1 = isl.egg_widgets[0], isl.egg_widgets[1]
    m0 = w0._build_menu()
    action_by_text(m0, "登记为「无蛋」").trigger()
    assert isl.store.get_egg(w0.egg_id)["state"] == "none"
    assert isl.store.pending_count() == 1
    m1 = w1._build_menu()
    action_by_text(m1, "登记为「无蛋」").trigger()
    assert isl.store.pending_count() == 0
    isl.refresh_collapsed()
    txt = isl.collapsed_label.text()
    assert "已领完" not in txt and "今日无待领" in txt, txt
    assert isl.store.display_streak() == 0 and isl.store.data["last_all_done"] is None
    # failed counts into pending_count and reminder
    action_by_text(w1._build_menu(), "登记为「重试」").trigger()
    assert isl.store.get_egg(w1.egg_id)["state"] == "failed"
    assert isl.store.pending_count() == 1
    isl.refresh_collapsed()
    assert "待领 1/2" in isl.collapsed_label.text()
    # direct set to pending via trigger
    action_by_text(w1._build_menu(), "登记为「待领」").trigger()
    assert isl.store.get_egg(w1.egg_id)["state"] == "pending"


# T3: Streak requires a real claim today; all-none does not earn streak; undo revokes unearned streak
def t3():
    isl = make_island([mod.make_egg("A", "https://a.example.com"), mod.make_egg("B", "https://b.example.com")])
    w0, w1 = isl.egg_widgets
    action_by_text(w0._build_menu(), "登记为「无蛋」").trigger()
    action_by_text(w1._build_menu(), "登记为「无蛋」").trigger()
    assert isl.store.display_streak() == 0 and isl.store.data["streak"] == 0
    # claim one for real -> all_done (no pending) and has_claim_today -> streak 1
    w0.state_btn.click()
    assert isl.store.display_streak() == 1 and isl.store.data["last_all_done"] == mod.today_str()
    isl.refresh_collapsed()
    assert "已领完" not in isl.collapsed_label.text()  # contains none egg
    # undo the only claim today -> no claim today & pending exists -> streak rolled back
    w0.state_btn.click()
    assert isl.store.get_egg(w0.egg_id)["state"] == "pending"
    assert isl.store.display_streak() == 0 and isl.store.data["last_all_done"] is None


# T4: Expiry visual alert (no beep) + visual toggle off + click to stop alert
def t4():
    old_ts = (datetime.datetime.now() - datetime.timedelta(hours=25)).isoformat(timespec="seconds")
    egg = mod.make_egg("R", "https://r.example.com")
    isl = make_island([egg], remind_time="00:00", last_reminded_date=mod.today_str())
    # Set expiry AFTER Store startup (Store.__init__ already applies initial expiry on load)
    e0 = isl.store.get_egg(isl.egg_widgets[0].egg_id)
    e0["state"] = "claimed"
    e0["last_claimed_at"] = old_ts
    e0["claim_count"] = 1
    beeps = []
    isl.play_beep = lambda: beeps.append(1)
    isl.tick_clock()
    assert isl.store.get_egg(isl.egg_widgets[0].egg_id)["state"] == "pending"
    assert beeps == [], f"expiry should not beep, got {beeps}"
    assert isl.visual_alert is True and isl.alert_timer.isActive() is True
    assert "可领" in isl.collapsed_label.text()
    # 收起态不再只闪 6px 细条：弹出「灵动岛」电子屏胶囊并显示具体文字
    assert isl._alert_peek_active is True and isl._alert_peek_timer.isActive() is True
    assert not isl.collapsed_label.isHidden()
    assert "到期" in isl.collapsed_label.text() and "待领取" in isl.collapsed_label.text()
    assert "点我展开" in isl.collapsed_label.text()
    peek_target = isl._window_rect(mod.ALERT_PEEK_W, mod.ALERT_PEEK_H)
    for _ in range(35):
        app.processEvents()
        time.sleep(0.01)
    assert isl.geometry() == peek_target, f"alert capsule not docked: {isl.geometry()} vs {peek_target}"
    assert isl._sliver_docked is False and isl._alert_peek_active is True
    ph = isl._alert_phase
    isl.tick_alert()
    assert isl._alert_phase == (not ph) and isl.visual_alert is True
    # Real left-click event on capsule stops flashing
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(10, 10), QPointF(10, 10), QPointF(10, 10),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    isl.mousePressEvent(ev)
    assert isl.visual_alert is False and not isl.alert_timer.isActive()
    assert isl.expanded is True

    # Expiry visual switch toggled off via island menu real trigger
    m = isl._build_island_menu()
    act_vis = action_by_text(m, "到期视觉闪烁提醒")
    assert act_vis.isChecked() is True
    act_vis.trigger()  # toggles -> False
    assert isl.store.data["expiry_visual_alert"] is False
    e = isl.store.get_egg(isl.egg_widgets[0].egg_id)
    e["state"] = "claimed"
    e["last_claimed_at"] = (datetime.datetime.now() - datetime.timedelta(hours=30)).isoformat(timespec="seconds")
    isl.store.save()
    isl.stop_visual_alert()
    isl.tick_clock()
    assert isl.visual_alert is False and beeps == []


# T5: Scheduled daily reminder visual-primary, sound toggle respected by real play_beep + mute UI
def t5():
    import winsound
    orig_beep = winsound.MessageBeep
    beep_calls = []
    winsound.MessageBeep = lambda *a, **k: beep_calls.append(a)
    try:
        now_hm = datetime.datetime.now().strftime("%H:%M")
        isl = make_island([mod.make_egg("S", "https://s.example.com")], remind_time=now_hm)
        assert isl.btn_sound.text() == "🔊 声音"
        isl.tick_clock()
        assert isl.visual_alert is True and isl.alert_timer.isActive() is True
        assert len(beep_calls) == 1, beep_calls
        assert isl.store.data["last_reminded_date"] == mod.today_str()
        # 每日定时提醒同样弹出灵动岛电子屏文字胶囊，到点收回到 6px 细条但保持视觉提醒
        assert isl._alert_peek_active is True
        assert "每日领取提醒" in isl.collapsed_label.text()
        assert "待领取" in isl.collapsed_label.text() and "点我展开" in isl.collapsed_label.text()
        for _ in range(35):
            app.processEvents()
            time.sleep(0.01)
        assert isl.geometry() == isl._window_rect(mod.ALERT_PEEK_W, mod.ALERT_PEEK_H)
        isl._end_alert_peek()
        for _ in range(35):
            app.processEvents()
            time.sleep(0.01)
        assert isl._alert_peek_active is False and isl.visual_alert is True
        assert isl.geometry() == isl._retracted_rect()
        isl.tick_clock()  # same day must not repeat
        assert len(beep_calls) == 1
        isl.stop_visual_alert()
        # Mute via panel button real .click()
        isl.btn_sound.click()
        assert isl.store.data["sound"] is False and isl.btn_sound.text() == "🔇 静音"
        assert isl.act_tray_sound.isChecked() is False
        # While muted, scheduled reminder still flashes visually without sound
        isl.store.data["last_reminded_date"] = None
        isl._reminded_session_date = None
        isl.store.save()
        isl.tick_clock()
        assert isl.visual_alert is True and len(beep_calls) == 1
        # Re-enable sound via tray menu QAction.trigger()
        isl.act_tray_sound.trigger()
        assert isl.store.data["sound"] is True and isl.btn_sound.text() == "🔊 声音"
        assert isl.act_tray_sound.isChecked() is True
        # Processing via main button click stops flash
        isl.egg_widgets[0].state_btn.click()
        assert isl.visual_alert is False and not isl.alert_timer.isActive()
    finally:
        winsound.MessageBeep = orig_beep


# T6: Tray menu logic, graceful degradation offscreen, island menu buttons/actions, graceful quit
def t6():
    print("  t6: start", flush=True)
    isl = make_island([mod.make_egg("T", "https://t.example.com")])
    isl.favicon_fetcher.request_favicon = lambda key: None  # keep test offline even when toggling favicon switch
    print("  t6: island made", flush=True)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        assert isl.tray_icon is None and isl.tray_available is False
    texts = [a.text() for a in isl.tray_menu.actions()]
    for need in ("展开灵动岛", "提示音（取消勾选即静音）", "设置提醒时间", "退出"):
        assert need in texts, (need, texts)
    isl.act_tray_expand.trigger()
    print("  t6: tray expand done", flush=True)
    assert isl.expanded is True
    orig_pt = isl.prompt_time
    isl.prompt_time = lambda title, label, default_hhmm: "10:30"
    isl.act_tray_remind.trigger()
    isl.prompt_time = orig_pt
    print("  t6: tray remind done", flush=True)
    assert isl.store.data["remind_time"] == "10:30"

    im = isl._build_island_menu()
    action_by_text(im, "展开").trigger()
    isl.prompt_time = lambda title, label, default_hhmm: "10:30"
    action_by_text(im, "设置提醒时间").trigger()
    isl.prompt_time = orig_pt
    print("  t6: menu expand/remind done", flush=True)
    fav_act = action_by_text(im, "联网获取网址图标（HTTPS favicon）")
    before_fav = isl.store.data["fetch_favicon"]
    fav_act.trigger()
    assert isl.store.data["fetch_favicon"] == (not before_fav)
    print("  t6: favicon toggle done", flush=True)
    im.close()
    im.deleteLater()
    print("  t6: menu obj cleaned", flush=True)

    isl.prompt_time = lambda title, label, default_hhmm: "10:30"
    isl.btn_remind.click()
    isl.prompt_time = orig_pt
    print("  t6: btn_remind click done", flush=True)
    orig_open = mod.open_target
    opened = []
    mod.open_target = lambda t: (opened.append(t) or (True, ""))
    try:
        for w in list(isl.egg_widgets):
            for b in w.findChildren(type(isl.btn_remind)):
                if b.text() == "打开":
                    b.click()
    finally:
        mod.open_target = orig_open
    assert opened == ["https://t.example.com"], opened
    isl.btn_collapse.click()
    print("  t6: collapse click done", flush=True)
    assert isl.expanded is False

    isl.act_tray_quit.trigger()
    print("  t6: tray quit triggered", flush=True)
    assert isl._cleaned_up is True
    assert not isl.clock_timer.isActive() and not isl.pulse_timer.isActive() and not isl.alert_timer.isActive()

    isl2 = make_island([mod.make_egg("U", "https://u.example.com")])
    im2 = isl2._build_island_menu()
    action_by_text(im2, "退出").trigger()
    assert isl2._cleaned_up is True and not isl2.clock_timer.isActive()
    im2.deleteLater()
    print("  t6: all done", flush=True)


# T7: Browser URL drop, URL-first creation with default name, edit dialog & dedup via QAction trigger
def t7():
    isl = make_island([])
    ev = FakeDropEvent(urls=[QUrl("https://benefit.example.com/free?a=1")])
    isl.dropEvent(ev)
    assert ev.accepted is True
    eggs = isl.store.data["eggs"]
    assert len(eggs) == 1 and eggs[0]["target"] == "https://benefit.example.com/free?a=1"
    assert eggs[0]["name"] == "benefit.example.com"

    # Mixed local invalid + URL drag
    ev2 = FakeDropEvent(urls=[QUrl.fromLocalFile(os.path.join(BASE, "not_exist_xyz.lnk")), QUrl("https://second.example.org")])
    isl.dropEvent(ev2)
    assert len(isl.store.data["eggs"]) == 2

    # URL button click: prompts URL first then name with derived default
    calls = []

    def fake_prompt(title, label, default_text=""):
        calls.append((title, label, default_text))
        if len(calls) == 1:
            assert "网址" in label and default_text == ""
            return "www.Third.example/path", True
        assert default_text == "third.example", default_text
        return "", True  # empty confirm -> keep default name

    orig_prompt = isl.prompt_text
    isl.prompt_text = fake_prompt
    try:
        isl.btn_add_url.click()
    finally:
        isl.prompt_text = orig_prompt
    assert len(calls) == 2
    eggs = isl.store.data["eggs"]
    assert len(eggs) == 3 and eggs[-1]["name"] == "third.example" and eggs[-1]["target"] == "https://www.third.example/path", eggs[-1]

    # Edit via right-click menu action trigger
    first_id = eggs[0]["id"]
    target_w = next(w for w in isl.egg_widgets if w.egg_id == first_id)
    orig_fields = isl.prompt_egg_fields
    isl.prompt_egg_fields = lambda title, name="", target="", account="": ("改名蛋", "new.example.net/home", "大号", True)
    try:
        action_by_text(target_w._build_menu(), "重命名 / 编辑…").trigger()
    finally:
        isl.prompt_egg_fields = orig_fields
    edited = isl.store.get_egg(first_id)
    assert edited["name"] == "改名蛋" and edited["target"] == "https://new.example.net/home" and edited["account"] == "大号", edited
    target_w.refresh()
    assert "（大号）" in target_w.name_label.toolTip()

    # Duplicate target edit rejected without modifying
    ok, err = isl.store.edit_egg(first_id, "重复", "https://second.example.org", "")
    assert not ok and "重复" in err
    # prompt_egg_fields real dialog construction (non-modal check, no exec hang): verify attrs via factory
    # ui_busy_ctx / WindowStaysOnTop flags verified on _new_input_dialog
    dlg = isl._new_input_dialog("t", "l", "d")
    assert dlg.parent() is isl and bool(dlg.windowFlags() & mod.Qt.WindowType.WindowStaysOnTopHint)
    assert isl._ui_busy == 0
    dlg.deleteLater()


# T8: All-none from prior claim shows honest text and failed remains in reminders; row refresh in place
def t8():
    egg = mod.make_egg("Keep", "https://keep.example.com")
    egg["state"] = "none"
    egg["claim_count"] = 4
    egg["last_claimed_at"] = mod.now_iso()
    isl = make_island([egg])
    isl.refresh_collapsed()
    assert "已领完" not in isl.collapsed_label.text() and "今日无待领" in isl.collapsed_label.text()
    assert isl.store.get_egg(egg["id"])["claim_count"] == 4
    w_before = isl.egg_widgets[0]
    isl.tick_clock()
    isl.refresh_egg_rows()
    assert isl.egg_widgets[0] is w_before  # in-place refresh, no rebuild


for name, fn in [
    ("T0 迁移保留真实3蛋与计数+无蛋文案", t0),
    ("T1 一键领取/撤销不刷计数(真实click)", t1),
    ("T2 右键四态直选(真实trigger)与状态计数口径", t2),
    ("T3 连击防刷与撤销回退", t3),
    ("T4 到期视觉闪烁默认不响铃与开关与点击停止", t4),
    ("T5 定时提醒视觉为主+静音开关控制真实beep", t5),
    ("T6 托盘菜单/降级/回归按钮触发/优雅退出", t6),
    ("T7 URL拖入/先URL建蛋默认名/编辑入口", t7),
    ("T8 原地刷新与无蛋文案一致性", t8),
]:
    run_case(name, fn)

# Cleanup test windows/timers without touching real app
for isl in list(created_islands):
    try:
        isl.cleanup()
        isl.hide()
        isl.deleteLater()
    except Exception:
        pass
app.processEvents()

# Flush isolated logger and assert zero slot failures / zero errors
for h in mod._LOGGER.handlers:
    try:
        h.flush()
    except Exception:
        pass
with open(mod.LOG_FILE, encoding="utf-8") as f:
    log_text = f.read()

slot_fail = "slot " in log_text and " failed" in log_text
has_error = "[ERROR]" in log_text
real_data_unchanged_check = True

print("\n==== ISOLATED LOG SUMMARY ====")
print(f"log_file={mod.LOG_FILE} bytes={len(log_text)} slot_failed={slot_fail} has_ERROR={has_error}")
if has_error:
    for line in log_text.splitlines():
        if "[ERROR]" in line:
            print("ERROR_LINE:", line)

passed = sum(1 for _, ok, _ in results if ok)
total = len(results)
print(f"\nSUMMARY: {passed}/{total} passed; slot_failed={slot_fail}; has_error={has_error}")
if passed != total or slot_fail or has_error:
    for name, ok, msg in results:
        if not ok:
            print(f"--- FAIL DETAIL {name} ---\n{msg}")
    sys.exit(1)
sys.exit(0)
