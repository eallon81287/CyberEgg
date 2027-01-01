# -*- coding: utf-8 -*-
"""运行全部测试：QT_QPA_PLATFORM=offscreen，逐个脚本执行；默认不触网。

用法（在仓库根目录）：
    python tests/run_all.py
联网用例（Codex 公开接口）可选开启：
    set CYBEREGG_NET_TESTS=1 && python tests/run_all.py
"""
import os
import subprocess
import sys
import tempfile

# 兼容英文 Windows 控制台（如 GitHub Actions cp1252）：统一按 UTF-8 输出
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = [
    "test_open_close.py",
    "test_codex_feature.py",
    "test_smooth.py",
    "test_core_ui.py",
    "test_workbench_bridge.py",
]

env = os.environ.copy()
env["QT_QPA_PLATFORM"] = "offscreen"
env["PYTHONUTF8"] = "1"
env["PYTHONIOENCODING"] = "utf-8"
env.setdefault("TEMP", tempfile.gettempdir())
env.setdefault("TMP", tempfile.gettempdir())

failed = []
for name in SCRIPTS:
    print(f"\n===== {name} =====", flush=True)
    code = subprocess.run([sys.executable, os.path.join(TESTS, name)], cwd=ROOT, env=env).returncode
    if code != 0:
        failed.append(name)

print("\n===== SUMMARY =====")
for name in SCRIPTS:
    print(f"{'FAIL' if name in failed else 'PASS'}  {name}")
sys.exit(1 if failed else 0)