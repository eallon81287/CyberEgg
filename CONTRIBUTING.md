# 贡献指南

感谢你愿意改进 CyberEgg！请先花一分钟读下面几条约定。

## 开发环境

- 系统：Windows 10 / 11（程序依赖 Windows 原生 API 与系统托盘）
- Python：3.10+
- 安装依赖：`python -m pip install -r requirements.txt`

## 本地运行与测试

```powershell
# 前台运行（能看到日志输出）
python cyber_egg.py

# 跑全部离屏测试（默认不联网）
python tests/run_all.py

# 可选：开启 Codex 公开接口联网用例
$env:CYBEREGG_NET_TESTS="1"; python tests/run_all.py
```

测试使用 `QT_QPA_PLATFORM=offscreen`，所有存档、日志都写在系统临时目录，不会碰你本机的 `data.json`。

## 提交改动

1. 从 `main` 拉分支，改动尽量聚焦单一问题；
2. 不要提交 `data.json`、`codex_tracker.json`、`open_sessions.json`、日志、`icons/` 等本机运行数据（`.gitignore` 已忽略）；
3. 不要提交任何个人路径（`C:\Users\你的用户名\...`）、账号备注、真实 App 列表或论文/推文截图里的个人信息；
4. 行为有变化时同步更新 `README.md`，重要功能在 `CHANGELOG.md` 记录；
5. 提交前跑一遍 `python tests/run_all.py`，确保全部 `PASS`；
6. 涉及界面的改动请贴一张真实字体截图（不要用 offscreen 字体判断排版）。

## 代码风格

- 保持单文件可直接运行：核心逻辑仍放在 `cyber_egg.py`，除非有明确拆分方案否则不轻易拆模块；
- 槽函数统一走 `safe_slot`，不要给 `Island` 覆写 `nativeEvent`（PyQt 下会崩溃）；
- 不引入遥测、不上传用户数据、不新增需要账号/Key 的接口；
- 新增网络请求必须有 HTTPS、超时、体积上限，且不泄漏查询参数；
- `deploy.ps1` 与 `set_icon.ps1` 保持纯 ASCII（兼容 Windows PowerShell 5.1）。

## 提交信息

用一句话说明「改了什么 + 为什么」，例如：`fix: 防止细条收起时重复触发弹出`。

## 问题反馈

- 普通 Bug / 功能建议：直接开 Issue，附系统版本、复现步骤、相关日志片段（记得打码个人路径）；
- 安全问题：不要公开开 Issue，请按 [SECURITY.md](SECURITY.md) 私下报告。