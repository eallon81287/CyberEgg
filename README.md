<p align="center">
  <b>简体中文</b> · <a href="README.en.md">English</a>
</p>

<p align="center">
  <img src="docs/banner.svg" alt="CyberEgg · 赛博鸡蛋灵动岛" width="100%">
</p>

<p align="center">
  <img alt="license: MIT" src="docs/badges/license.svg">
  <img alt="python: 3.10+" src="docs/badges/python.svg">
  <img alt="platform: Windows 10 / 11" src="docs/badges/platform.svg">
  <img alt="tests: 129 passed" src="docs/badges/tests.svg">
  <img alt="PRs: welcome" src="docs/badges/prs.svg">
</p>

<p align="center">
  <strong>Windows 顶部贴边灵动岛</strong> · 每日福利 / 免费额度领取提醒与登记工具<br>
  不调用任何平台业务接口 · 不自动领取 · 无账号 · 无遥测 · 数据全部留在本机
</p>

<p align="center">
  <a href="#快速开始"><b>快速开始</b></a> ·
  <a href="#功能特性"><b>功能特性</b></a> ·
  <a href="#界面预览"><b>界面预览</b></a> ·
  <a href="#codex-全员重置雷达"><b>Codex 重置雷达</b></a> ·
  <a href="#运行测试"><b>运行测试</b></a> ·
  <a href="#参与贡献"><b>参与贡献</b></a>
</p>

---

## 这是什么

**CyberEgg（赛博鸡蛋灵动岛）** 是一个纯本地的 Windows 桌面小工具，把「每天要领的福利 / 免费额度」收进屏幕顶端的一枚灵动岛胶囊里：直接把应用 `.exe`、快捷方式或网址拖进来即可识别建蛋，点一下登记已领、到期用灵动岛弹出提醒，还能一键打开 / 关闭对应应用。

它不绑定任何平台，也不替你做任何「自动领取」——所有状态由你手动确认，数据只存在你自己的电脑上。

## 功能特性

| 能力 | 说明 |
|---|---|
| **拖拽识别建蛋** | 直接把应用 `.exe`、`.lnk` 快捷方式或网址拖进灵动岛即可自动识别：读取应用名、系统图标或域名；也支持手输网址，支持重命名、账号备注与去重。 |
| **一键领取 / 撤销** | 待领 / 已领 / 无蛋 / 重试四状态；同一周期防重复计数，撤销精确回退领取次数与时间。 |
| **每蛋独立周期** | 24 小时滚动（默认）或每日固定 `HH:MM` 统一重置，到期自动回到待领。 |
| **QQ 式贴边灵动岛** | 闲置只露屏幕顶边 6px 细条；悬停约 110ms 或点击展开，移开约 500ms 自动收回；多显示器自适应。 |
| **提醒不打扰** | 到期或每日定时提醒时，灵动岛从顶边弹出电子屏胶囊显示「每日领取提醒 · 还有 N 项待领取 · 点我展开」，约 15 秒后收回细条（悬停续时）；提示音可三处同步静音；不展开完整面板。 |
| **打开 / 一键关闭** | 应用行内按钮「打开中 → 关闭 → 关闭中」；先发 `WM_CLOSE` 优雅退出，有可见确认弹窗时绝不强杀。 |
| **Codex 重置雷达** | 免 Key 公开接口追踪 OpenAI 全员额外重置；新重置、定时预告、风声消息都会第一时间弹出灵动岛金边胶囊（含托盘气泡 + 提示音）；有明确时间的预告还会在前 10 小时、前 5 小时各再提醒一次，不展开整个面板。 |
| **外部通知桥（可选）** | 复制 `bridge.example.json` 为 `bridge.json` 并用 `"enabled": true` 开启：每 3 秒只读轮询工作台 `http://127.0.0.1:8765/api/status`，新任务或待验收状态变化弹出灵动岛胶囊；首次只建基线不刷屏，不改工作台任何数据、不写死本机路径。 |
| **本地 & 可恢复** | 数据全部明文存本机；原子写入 + 自动备份 + 损坏防覆盖保护；无账号、无遥测、不调用平台业务接口。 |

## 界面预览

<p align="center">
  <img src="docs/screenshots/panel.png" width="340" alt="主面板：打开中 / 关闭中 / 打开">
  &nbsp;&nbsp;&nbsp;
  <img src="docs/screenshots/codex-alert.png" width="340" alt="Codex 新重置提醒面板">
</p>
<p align="center"><sub><b>主面板</b>（打开中 / 关闭中 / 打开） &nbsp;·&nbsp; <b>Codex 新重置提醒</b></sub></p>

<p align="center">
  <img src="docs/screenshots/codex-peek-capsule.png" width="300" alt="灵动岛胶囊提示条">
  &nbsp;&nbsp;&nbsp;
  <img src="docs/screenshots/codex-detail.png" width="380" alt="Codex 重置详情弹窗">
</p>
<p align="center"><sub><b>灵动岛胶囊提示条</b>（不展开面板） &nbsp;·&nbsp; <b>重置详情弹窗</b></sub></p>

> 以上截图均为合成示例数据，不代表任何真实用户的应用清单。

## 快速开始

### 环境要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11（依赖 Win32 API 与系统托盘，不支持 macOS / Linux） |
| Python | 3.10 及以上 |
| 依赖 | `PyQt6>=6.6`、`pywin32>=306`（见 [`requirements.txt`](requirements.txt)） |

### 三步启动

```powershell
git clone https://github.com/eallon81287/CyberEgg.git CyberEgg
cd CyberEgg
python -m pip install -r requirements.txt
python cyber_egg.py
```

首次启动会在本目录自动创建 `data.json`；程序默认收起为屏幕顶端 6px 细条，鼠标悬停或点击细条即可展开。想无控制台运行可改用 `pythonw cyber_egg.py`。

### 开机自启（可选）

推荐用自带脚本注册登录计划任务并创建桌面快捷方式（脚本自定位目录，移动到任意路径都可用）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy.ps1
```

> 脚本会自动挑选装了依赖的 `pythonw.exe`、优雅停止旧实例、保留唯一计划任务 `CyberEggIsland`；首次注册若权限不足，请用管理员身份运行 PowerShell。详见 [部署说明](docs/USAGE.md#开机自启与部署)。

## Codex 全员重置雷达

追踪 **OpenAI 面向全体用户额外重置 Codex 额度** 的活动（满血重置 / 储存重置 / 部分重置），并展示追踪站统计的历史平均间隔与 7 天参考概率。

- **数据源**：每轮同时核对 [GPT Resets](https://gpt-resets.com/)（CC BY 4.0，字段更全）与 [Codex Resets](https://codex-resets.com/)；优先采用所引用推文发布时间更新的来源，避免单站未更新导致漏报或延迟。均免 Key，同一重置按推文 ID + 45 分钟时间窗去重，切源不重复提醒。
- **轮询**：默认每 5 分钟后台异步拉取，不阻塞界面动画；面板「刷新」可手动同步（20 秒防连点冷却）。
- **首次启动只建基线**，不拿旧重置发提醒；检测到新重置时：
  - 灵动岛从 6px 细条滑出金边胶囊提示条「⚡ Codex 全员重置 · 点我查看」，约 9 秒自动收回（鼠标悬停会续时），点它才展开面板；
  - 细条底边青金呼吸闪烁 + 托盘气泡 + 提示音（受静音开关约束）；
  - 面板顶部提醒条点「知道了」或查看详情后消除未读，未确认前细条持续闪烁。
- **消息即时提醒**：预告消息（`scheduled_reset`）和风声消息（`active_watch`）同样在发现的下一轮立即弹出灵动岛胶囊 + 托盘气泡 + 提示音；预告胶囊会直接显示准确重置时间（本机时区），风声胶囊显示「👀 Codex 重置风声 · 点我查看」。首次运行只建消息基线，之后的新消息不会漏报。
- **预告前 10 小时 / 前 5 小时再提醒**：当预告带有明确重置时间时，会在该时间到来前约 10 小时、前 5 小时分别再弹一次倒计时胶囊（如「⏰ 距 Codex 预告重置约 10 小时 · 点我查看」）；节点持久化在 `codex_tracker.json`，重启或重复轮询不会重复提醒。
  - 若应用休眠/离线下错过了前 10 小时节点，回到前 5 小时窗口时只补发一条当前有效的 5 小时提醒，不连发旧节点；若新预告发布时已不足 10 小时/5 小时，即时消息本身已告知准确时间，不再同刻重复提醒。
  - 同一条预告后续改了时间会按新时间重排节点；预告取消、已落地或过期后自动停止倒计时提醒。
- **开关**：右键灵动岛 →「Codex 重置雷达」可关闭追踪 /「重置消息提醒（即时 + 预告前10/5小时）」、立即刷新或查看原推链接。状态独立存于 `codex_tracker.json`，不写入 `data.json`。

> 详细字段、时间口径与限制见 [docs/USAGE.md](docs/USAGE.md#codex-全员重置雷达)。

## 数据与隐私

- **纯本地**：无账号、无遥测、不上传任何数据；`data.json`、`codex_tracker.json`、`open_sessions.json`、`icons/` 与日志全部保存在程序目录，并已被 [`.gitignore`](.gitignore) 排除。
- **仅有的两类 HTTPS 请求**：
  - 开启「联网获取网址图标」时，向蛋对应的域名请求一次 `/favicon.ico`（HTTPS、5 秒超时、512KB 上限、不跟随降级重定向、失败 24 小时内不重试）；
  - 开启「Codex 重置雷达」时，拉取 `gpt-resets.com` / `codex-resets.com` 的公开状态 JSON 接口。
- **不外发敏感参数**：URL 的 query 只存在本地 `data.json`，日志记录 URL 时自动去掉 query/fragment；拒绝内嵌账号密码的 URL。
- **防丢档**：写入走临时文件 + `fsync` 原子替换并维护 `data.json.bak`；主档损坏自动留档并从备份恢复，双损坏时进入防覆盖保护。

> 完整存档字段说明与恢复策略见 [docs/USAGE.md](docs/USAGE.md#数据与隐私)。

## 运行测试

测试全部在离屏模式（`QT_QPA_PLATFORM=offscreen`）运行，存档、日志写在系统临时目录，不会动本机 `data.json`；CI 在 Windows + Python 3.10 / 3.12 上执行同一套用例。

```powershell
python tests/run_all.py

# 可选：开启 Codex 公开接口的联网用例（默认跳过）
$env:CYBEREGG_NET_TESTS="1"; python tests/run_all.py
```

| 测试文件 | 覆盖范围 | 用例数 |
|---|---|---:|
| [`tests/test_core_ui.py`](tests/test_core_ui.py) | 存档旧版迁移、一键领取/撤销、右键四态、连击、提醒、托盘与退出、拖入/编辑 | 9 |
| [`tests/test_smooth.py`](tests/test_smooth.py) | 细条悬停阈值、展开/收起动画、10 次快速打断、防连弹定时器 | 15 |
| [`tests/test_codex_feature.py`](tests/test_codex_feature.py) | 主备源解析与选源、状态机去重、UI 隔离、胶囊提醒、未读确认、预告/风声即时提醒与 10h/5h 倒计时 | 56 |
| [`tests/test_open_close.py`](tests/test_open_close.py) | 目标解析、进程枚举、打开中/关闭/关闭中、超时兜底 | 34 |
| [`tests/test_workbench_bridge.py`](tests/test_workbench_bridge.py) | 外部通知桥配置、任务快照差异、事件合并、基线与持久化去重 | 15 |
| **合计** | | **129** |

## 目录结构

```text
CyberEgg/
├── cyber_egg.py          # 主程序（单文件，可直接运行）
├── workbench_bridge.py   # 可选外部通知桥（任务工作台 HTTP API 适配器）
├── bridge.example.json   # 外部通知桥配置示例（复制为 bridge.json 并开启）
├── deploy.ps1            # 开机自启 / 重启部署脚本（纯 ASCII）
├── set_icon.ps1          # 刷新桌面快捷方式图标
├── requirements.txt      # Python 依赖
├── cyber-egg.ico         # 程序 / 快捷方式图标
├── logo.png              # 界面 Logo
├── docs/
│   ├── banner.svg        # 中文 README 横幅
│   ├── banner.en.svg     # 英文 README 横幅
│   ├── badges/           # README 徽章（自托管 SVG）
│   ├── screenshots/      # 示例截图（合成数据）
│   ├── USAGE.md          # 完整使用手册（中文）
│   └── USAGE.en.md       # 完整使用手册（英文）
├── README.md             # 中文首页
├── README.en.md          # English homepage
├── tests/                # 离屏自动化测试
├── .github/workflows/    # GitHub Actions CI
├── LICENSE               # MIT
├── CONTRIBUTING.md
├── SECURITY.md
├── CHANGELOG.md
└──（运行时生成，已被 .gitignore 忽略）
    data.json / data.json.bak / codex_tracker.json / open_sessions.json / icons/ / *.log
```

## 参与贡献

欢迎 Issue、PR 与 Fork 改造：

- **发现问题 / 有新点子**：直接开 [Issue](https://github.com/eallon81287/CyberEgg/issues)，附系统版本与复现步骤（日志请打码个人路径）；
- **提交代码**：请先读 [CONTRIBUTING.md](CONTRIBUTING.md)，完成后跑一遍 `python tests/run_all.py`，确认 129 项全部通过；
- **安全问题**：请勿公开开 Issue，按 [SECURITY.md](SECURITY.md) 私密报告；
- **使用细节**：完整交互规则、部署说明与存档字段都在 [docs/USAGE.md](docs/USAGE.md)。

如果这个项目帮你少漏领一次福利，欢迎点个 **Star** 支持一下。

## 许可证

本项目基于 [MIT License](LICENSE) 开源，Copyright (c) 2026 Eallon Yang。`logo.png` 与 `cyber-egg.ico` 随项目以同一许可证提供。

## 致谢与数据来源

- **GPT Resets**（<https://gpt-resets.com/>，接口 `https://gpt-resets.com/api/v1/status`）：Codex 全员重置雷达的主数据源（字段更全）。其公开数据采用 [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/) 许可；本程序仅展示其接口返回的重置事件、统计与预测字段，未修改原始数据含义，界面显示时做了本地时间与中文字段格式化。
- **Codex Resets**（<https://codex-resets.com/>，接口 `https://codex-resets.com/api/v1/status`）：第二数据源，每轮与主源同时核对；当主源引用的推文较旧或暂不可达时优先采用其更新的事件。
- 感谢所有在 Issue / PR 中反馈问题与改进建议的贡献者。

## 免责声明

- 本项目是个人开源工具，**不是 OpenAI 官方产品**，与 OpenAI、GPT Resets、Codex Resets 及任何被登记的平台均无隶属、合作或背书关系；
- `Codex`、`OpenAI` 等名称与商标归其各自权利人所有；
- 本工具只做本地登记与提醒，不调用任何平台业务接口、不自动领取、不绕过任何平台限制；
- 重置追踪与「7 天参考概率」来自第三方公开数据，仅作参考，不构成任何承诺或保证。

---

<p align="center"><sub>Made with Python &amp; PyQt6 · Licensed under MIT</sub></p>