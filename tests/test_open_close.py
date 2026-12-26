# -*- coding: utf-8 -*-
"""CyberEgg 应用「打开中→关闭」一键切换测试（offscreen，不动生产数据）。"""
import os, sys, time, json, shutil, subprocess, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import cyber_egg as m
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)
QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: False)

work = os.path.join(tempfile.gettempdir(), "cyberegg_test_open_close")
if os.path.exists(work):
    shutil.rmtree(work)
os.makedirs(work)
m.OPEN_SESSION_FILE = os.path.join(work, "open_sessions.json")
m.CODEX_TRACK_FILE = os.path.join(work, "codex_tracker.json")

results = []
def chk(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail if not cond or detail else ''}")

# ---------- 1) 目标解析 ----------
app_exe = r"C:\Program Files\ExampleApp\ExampleApp.exe"
lnk_exe = r"C:\Windows\System32\notepad.exe"
app_norm = os.path.normcase(os.path.abspath(app_exe))
lnk_path = os.path.join(work, "示例应用B.lnk")
try:
    import pythoncom, win32com.client
    pythoncom.CoInitialize()
    sc = win32com.client.Dispatch("WScript.Shell").CreateShortcut(lnk_path)
    sc.TargetPath = lnk_exe
    sc.Save()
except Exception:
    lnk_path = ""
# 某些 CI/受限环境无法通过 WScript.Shell 创建 .lnk：退回普通 exe，保证流程用例照跑
egg_b_target = lnk_path if lnk_path and os.path.exists(lnk_path) else r"C:\Windows\System32\mspaint.exe"

chk("exe 目标解析为规范路径", m.resolve_app_exe(app_exe) == app_norm)
chk("网址目标不提供关闭", m.resolve_app_exe("https://u.example.com") is None)
host_pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
chk("宿主脚本程序不提供关闭", m.resolve_app_exe(host_pythonw) is None
    and m.resolve_app_exe(r"C:\Windows\System32\cmd.exe") is None)
chk("普通文件不提供关闭", m.resolve_app_exe(r"C:\Windows\win.ini") is None)
if lnk_path and os.path.exists(lnk_path):
    exp_lnk = os.path.normcase(os.path.abspath(lnk_exe))
    chk("lnk 目标解析到真实 exe", m.resolve_app_exe(lnk_path) == exp_lnk, str(m.resolve_app_exe(lnk_path)))
else:
    chk("lnk 目标解析到真实 exe（创建临时快捷方式失败，跳过）", True)

# ---------- 2) 真实进程枚举/结束（用无害的 ping -t，无窗口） ----------
ping_exe = r"C:\Windows\System32\ping.exe"
CREATE_NO_WINDOW = 0x08000000
proc = subprocess.Popen([ping_exe, "-t", "127.0.0.1"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
try:
    time.sleep(0.5)
    exes = m._win_list_process_exes()
    ping_norm = os.path.normcase(os.path.abspath(ping_exe))
    chk("真实枚举能查到新进程 exe 路径", exes.get(proc.pid) == ping_norm, f"got={exes.get(proc.pid)} want={ping_norm}")
    chk("枚举包含本测试进程", any(p == os.path.normcase(os.path.abspath(sys.executable)) for p in exes.values()))
    post_ret = m.post_close_to_pids([proc.pid])
    chk("发 WM_CLOSE 接口可调用且不报错", isinstance(post_ret, int))
    chk("不强杀自身进程且测试进程仍存活", m.terminate_pids([os.getpid()]) == 0 and proc.poll() is None)
    killed = m.terminate_pids([proc.pid])
    time.sleep(0.3)
    chk("强制结束接口可关闭测试进程", killed >= 1 and proc.poll() is not None, f"killed={killed} poll={proc.poll()}")
finally:
    if proc.poll() is None:
        try:
            proc.kill()
        except Exception:
            pass

# ---------- 3) UI 流程（mock 进程表，不真的动用户应用） ----------
FAKE = {"pids": {}, "visible": set(), "post_calls": [], "term_calls": []}
def fake_exes():
    out = {}
    for exe, pids in FAKE["pids"].items():
        for p in pids:
            out[p] = exe
    return out
def fake_post(pids):
    FAKE["post_calls"].append(list(pids))
    return len(pids)
def fake_visible(pids):
    return set(FAKE["visible"]) & set(pids)
def fake_term(pids):
    FAKE["term_calls"].append(list(pids))
    n = 0
    for exe, ps in list(FAKE["pids"].items()):
        for p in list(ps):
            if p in pids:
                ps.remove(p)
                n += 1
    return n

m._win_list_process_exes = fake_exes
m.post_close_to_pids = fake_post
m.visible_window_pids = fake_visible
m.terminate_pids = fake_term
opened = []
m.open_target = lambda t: (opened.append(t) or (True, ""))

data_file = os.path.join(work, "data.json")
seed = m.default_data()
seed["fetch_favicon"] = False
seed["eggs"] = [
    m.make_egg("示例应用A", app_exe),
    m.make_egg("示例应用B", egg_b_target),
]
with open(data_file, "w", encoding="utf-8") as f:
    json.dump(seed, f, ensure_ascii=False, indent=2)
with open(data_file, "rb") as f:
    data_bytes_before = f.read()

def make_island(df, tag):
    store = m.Store(data_file=df, backup_file=df + ".bak")
    isl = m.Island(store=store)
    isl._codex_core.data["enabled"] = False  # 不触发联网，纯测按钮
    isl._codex_poll_timer.stop()
    return isl

def row_btn(isl, egg_id):
    for w in isl.egg_widgets:
        if w.egg_id == egg_id:
            return w.open_btn
    return None

def launch_until_close(isl, btn, btn_mode, egg_id, exe, pid):
    btn.click()
    app.processEvents()
    FAKE["pids"][exe] = [pid]
    isl._tick_open_state()

isl = make_island(data_file, "main")
isl2 = None
isl3 = None
try:
    egg_wb = next(e for e in isl.store.data["eggs"] if e["name"] == "示例应用A")
    wb_id = egg_wb["id"]
    egg_db = next(e for e in isl.store.data["eggs"] if e["name"] == "示例应用B")
    db_id = egg_db["id"]
    btn = row_btn(isl, wb_id)
    btn_db = row_btn(isl, db_id)
    exe_wb = m.resolve_app_exe(egg_wb["target"])
    exe_db = m.resolve_app_exe(egg_db["target"])
    chk("初始按钮均为「打开」", btn.text() == "打开" and btn_db.text() == "打开"
        and isl.app_button_mode(wb_id) == "open")

    # 点击打开 → 先「打开中」，不重复触发
    btn.click()
    app.processEvents()
    chk("点打开后先显示「打开中」青色样式", btn.text() == "打开中"
        and "46,230,200" in btn.styleSheet() and isl.app_button_mode(wb_id) == "opening")
    chk("打开中记录已建且轮询加速启动", wb_id in isl._open_apps
        and isl._open_apps[wb_id].get("opening") is True
        and isl._open_state_timer.isActive() and isl._open_state_timer.interval() == m.OPEN_STATE_CLOSING_POLL_MS)
    btn.click()
    app.processEvents()
    chk("打开中重复点击不会重复拉起", opened == [egg_wb["target"]], f"opened={opened}")
    saved = json.load(open(m.OPEN_SESSION_FILE, encoding="utf-8"))
    chk("open_sessions.json 独立落盘（不动 data.json）",
        saved.get("apps", {}).get(wb_id, {}).get("exe") == exe_wb)

    # 进程没起来：4 秒宽限后恢复「打开」
    isl._open_apps[wb_id]["_launched_mono"] = time.monotonic() - 10
    isl._tick_open_state()
    chk("打开中进程未出现（超宽限）自动恢复「打开」",
        wb_id not in isl._open_apps and btn.text() == "打开" and not isl._open_state_timer.isActive())

    # 重新打开，进程出现 → 打开中变「关闭」
    btn.click()
    app.processEvents()
    chk("重新点击再次进入打开中", btn.text() == "打开中" and isl.app_button_mode(wb_id) == "opening")
    FAKE["pids"][exe_wb] = [4242]
    isl._tick_open_state()
    chk("进程出现后「打开中」→「关闭」红色样式",
        btn.text() == "关闭" and "255,107,107" in btn.styleSheet()
        and isl.app_button_mode(wb_id) == "close" and isl._open_apps[wb_id].get("opening") is False)

    # 点关闭：发 WM_CLOSE，按钮「关闭中」，重复点击不重复发
    FAKE["post_calls"].clear()
    btn.click()
    app.processEvents()
    chk("点关闭→发 WM_CLOSE 且按钮显示「关闭中」",
        FAKE["post_calls"] == [[4242]] and btn.text() == "关闭中"
        and isl.app_button_mode(wb_id) == "closing")
    btn.click()
    app.processEvents()
    chk("关闭中重复点击不重复发请求", len(FAKE["post_calls"]) == 1)

    # 进程退出 → 恢复「打开」+ toast
    FAKE["pids"].pop(exe_wb, None)
    isl.expanded = True
    isl._tick_open_state()
    chk("应用退出后按钮恢复「打开」并提示已关闭",
        wb_id not in isl._open_apps and btn.text() == "打开"
        and "已关闭" in isl.toast_label.text())
    isl.expanded = False

    # 强制兜底：优雅关闭超时且无可见窗口 → terminate
    launch_until_close(isl, btn, "close", wb_id, exe_wb, 4343)
    FAKE["post_calls"].clear(); FAKE["term_calls"].clear()
    btn.click(); app.processEvents()
    chk("二次关闭走 WM_CLOSE", FAKE["post_calls"] == [[4343]] and btn.text() == "关闭中")
    isl._open_apps[wb_id]["_close_deadline"] = 0
    isl._tick_open_state()
    chk("优雅关闭超时且无可见窗口→强制结束兜底",
        FAKE["term_calls"] == [[4343]] and isl._open_apps.get(wb_id, {}).get("closing") is True)
    FAKE["pids"].pop(exe_wb, None)
    isl._tick_open_state()
    chk("强制结束后确认退出→恢复「打开」", wb_id not in isl._open_apps and btn.text() == "打开")

    # 安全分支：还有可见窗口（确认弹窗）→ 不强杀，退回「关闭」
    launch_until_close(isl, btn, "close", wb_id, exe_wb, 4444)
    FAKE["term_calls"].clear()
    btn.click(); app.processEvents()
    isl._open_apps[wb_id]["_close_deadline"] = 0
    FAKE["visible"] = {4444}
    isl._tick_open_state()
    chk("有可见确认窗口时绝不强杀，按钮退回「关闭」",
        FAKE["term_calls"] == [] and isl._open_apps.get(wb_id, {}).get("closing") is False
        and btn.text() == "关闭")
    FAKE["visible"] = set()
    FAKE["pids"].pop(exe_wb, None)
    isl._tick_open_state()
    chk("用户处理后应用退出→恢复「打开」", wb_id not in isl._open_apps and btn.text() == "打开")

    # 重启后仍能识别（open_sessions.json 持久化）
    launch_until_close(isl, btn, "close", wb_id, exe_wb, 5555)
    isl2 = make_island(data_file, "second")
    btn2 = row_btn(isl2, wb_id)
    chk("重启灵动岛后已打开应用仍显示「关闭」",
        wb_id in isl2._open_apps and btn2 is not None and btn2.text() == "关闭",
        f"apps={list(isl2._open_apps)} txt={btn2.text() if btn2 else None}")
    isl2.cleanup(); isl2.close(); isl2.deleteLater(); isl2 = None
    app.processEvents()

    # 示例应用B（.lnk 目标）也可进入关闭态
    btn_db.click(); app.processEvents()
    chk("快捷方式蛋点开后先显示「打开中」", db_id in isl._open_apps and btn_db.text() == "打开中")
    FAKE["pids"][exe_db] = [7777]
    isl._tick_open_state()
    chk("快捷方式蛋进程出现后变「关闭」", btn_db.text() == "关闭" and isl.app_button_mode(db_id) == "close")
    FAKE["pids"].pop(exe_db, None)
    isl._tick_open_state()
    chk("快捷方式蛋外部退出后恢复「打开」", btn_db.text() == "打开")

    # URL 蛋：短暂「打开中」→「打开」，不记录进程
    url_data = json.loads(data_bytes_before.decode("utf-8"))
    url_egg = m.make_egg("网址蛋", "https://u.example.com")
    url_data["eggs"] = [url_egg]
    url_df = os.path.join(work, "url_data.json")
    with open(url_df, "w", encoding="utf-8") as f:
        json.dump(url_data, f, ensure_ascii=False)
    isl3 = make_island(url_df, "url")
    btn_url = row_btn(isl3, url_egg["id"])
    opened.clear()
    btn_url.click(); app.processEvents()
    chk("网址蛋点击后短暂显示「打开中」",
        opened == ["https://u.example.com"] and btn_url.text() == "打开中"
        and isl3.app_button_mode(url_egg["id"]) == "opening" and not isl3._open_apps
        and url_egg["id"] in isl3._opening_eggs)
    btn_url.click(); app.processEvents()
    chk("网址蛋打开中不重复触发", len(opened) == 1)
    isl3._opening_eggs[url_egg["id"]] = 0
    isl3._tick_open_state()
    chk("网址蛋打开中到点自动恢复「打开」",
        btn_url.text() == "打开" and not isl3._opening_eggs and not isl3._open_state_timer.isActive())
    isl3.cleanup(); isl3.close(); isl3.deleteLater(); isl3 = None

    with open(data_file, "rb") as f:
        data_bytes_after = f.read()
    chk("data.json 字节级完全未变（不改蛋业务数据）", data_bytes_before == data_bytes_after)
finally:
    if isl2 is not None:
        try:
            isl2.cleanup(); isl2.close(); isl2.deleteLater()
        except Exception:
            pass
    if isl3 is not None:
        try:
            isl3.cleanup(); isl3.close(); isl3.deleteLater()
        except Exception:
            pass
    isl.cleanup(); isl.close(); isl.deleteLater()
    app.processEvents()

fails = [r for r in results if not r[1]]
print(f"\nTOTAL={len(results)} PASS={len(results)-len(fails)} FAIL={len(fails)}")
sys.exit(1 if fails else 0)