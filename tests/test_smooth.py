import os, sys, json, time, importlib.util, tempfile
sys.dont_write_bytecode = True
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
from PyQt6.QtGui import QCursor, QMouseEvent
from PyQt6.QtCore import Qt, QPoint, QPointF, QEvent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
mod_path = os.path.join(ROOT, "cyber_egg.py")
work = os.path.join(tempfile.gettempdir(), "cyberegg_test_smooth")
spec = importlib.util.spec_from_file_location("ce_sm", mod_path)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: False)
app = QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
mod.apply_app_font(app)

os.makedirs(work, exist_ok=True)
d = mod.default_data(); d["fetch_favicon"] = False
d["eggs"] = [mod.make_egg("示例应用A", "https://a.example.com"), mod.make_egg("示例应用B", "https://b.example.com")]
p = os.path.join(work, "data.json"); b = os.path.join(work, "b.json")
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
isl = mod.Island(store=mod.Store(data_file=p, backup_file=b))

ok = True
def chk(name, cond, extra=""):
    global ok
    if not cond: ok = False
    print(f"[{'OK ' if cond else 'BAD'}] {name} {extra}", flush=True)

def pump(ms):
    end = time.time() + ms / 1000.0
    while time.time() < end:
        app.processEvents()
        time.sleep(0.008)

cursor_xy = [QPoint(30, 600)]
QCursor.pos = staticmethod(lambda: cursor_xy[0])
m = isl.SHADOW_M
pump(50)

# 1. 路过细条（停留 50ms < 110ms 就走开）不弹
sr = isl._sliver_visible_rect()
cursor_xy[0] = QPoint(sr.center().x(), 2)
isl.enterEvent(None)
pump(50)
cursor_xy[0] = QPoint(40, 700)
isl.leaveEvent(None)
pump(260)
chk("快速路过细条 50ms 不触发弹出", (not isl.expanded) and isl._sliver_docked and not isl._hover_timer.isActive())

# 2. 停留超 110ms 才自动展开，且全程纯位移（尺寸恒定、无 QGraphicsEffect）
cursor_xy[0] = QPoint(sr.center().x(), 2)
isl.enterEvent(None)
pump(70)
chk("悬停 70ms（未到阈值）尚未展开", not isl.expanded)
pump(80)
chk("悬停超 110ms 后自动展开（语义立即生效）", isl.expanded and not isl.retracted)
chk("展开期间不挂 panel/行透明度特效（无软件合成卡顿）",
    isl.panel.graphicsEffect() is None and all(w.graphicsEffect() is None for w in isl.egg_widgets))
sizes = set()
end = time.time() + 0.38
while time.time() < end:
    app.processEvents(); sizes.add((isl.width(), isl.height())); time.sleep(0.01)
chk("滑动全程窗口尺寸恒定（不形变、不重排）", len(sizes) == 1, f"sizes={sizes}")
chk("展开动画正常收尾停在目标矩形", isl.geometry() == isl._window_rect(isl.EXPANDED_W, isl.expanded_height()))

# 3. 光标留在顶端细条附近：即使多次 leaveEvent 也不会被旧定时器收起
cursor_xy[0] = QPoint(sr.center().x(), 2)
for _ in range(6):
    isl.leaveEvent(None)
    pump(20)
pump(560)
chk("光标仍在顶端热区：多次 leaveEvent 不触发收起（无定时器堆积）", isl.expanded is True)

# 4. 光标真正移走后才收起，并在滑出屏幕后停靠细条
cursor_xy[0] = QPoint(50, 700)
isl.leaveEvent(None)
pump(260)
chk("移开未满 500ms 仍保持展开", isl.expanded is True)
pump(300)
chk("移开超过 500ms 开始收起（expanded 已归 False）", (not isl.expanded) and isl.retracted)
pump(380)
chk("收起动画结束精确停靠 6px 细条", isl._sliver_docked and isl.geometry() == isl._retracted_rect() and isl.mask().boundingRect().height() <= mod.EDGE_PEEK_PX)

# 5. 快速反复进出/打断 10 次：最终状态干净，不残留定时器/特效/半展开状态
for i in range(10):
    isl.expand()
    pump(65)
    isl.collapse()
    pump(55)
pump(600)
chk("10 次快速打断后稳定停靠细条", (not isl.expanded) and isl.retracted and isl._sliver_docked and isl.geometry() == isl._retracted_rect())
chk("打断后无残留动画/特效/计时器", isl.anim.state() != mod.QAbstractAnimation.State.Running and isl.panel.graphicsEffect() is None and not isl._hover_timer.isActive() and not isl._collapse_timer.isActive(), f"anim={isl.anim.state()}")

# 6. 左键点击细条立即展开（不等 110ms）
ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(20, 2), QPointF(20, 2), QPointF(sr.center().x(), 2),
                 Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
isl.mousePressEvent(ev)
chk("左键点击细条零延迟立即展开", isl.expanded is True)
pump(400)
# ui_busy_ctx 结束复用单一定时器且光标在窗口内不收起
isl._layout_panel()
pos_in = isl.geometry().center()
cursor_xy[0] = pos_in
with isl.ui_busy_ctx():
    pass
chk("ui_busy_ctx 结束使用复用 _collapse_timer", isl._collapse_timer.isActive() and not isl._collapse_timer.isSingleShot() == False)
pump(620)
chk("光标仍在窗口内时 busy 结束定时器不误收起", isl.expanded is True)
isl._collapse_timer.stop()
isl.cleanup()
print("RESULT:", "ALL OK" if ok else "FAILED", flush=True)
