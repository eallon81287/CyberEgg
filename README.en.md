<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>
</p>

<p align="center">
  <img src="docs/banner.en.svg" alt="CyberEgg · Dynamic Island for Windows" width="100%">
</p>

<p align="center">
  <img alt="license: MIT" src="docs/badges/license.svg">
  <img alt="python: 3.10+" src="docs/badges/python.svg">
  <img alt="platform: Windows 10 / 11" src="docs/badges/platform.svg">
  <img alt="tests: 129 passed" src="docs/badges/tests.svg">
  <img alt="PRs: welcome" src="docs/badges/prs.svg">
</p>

<p align="center">
  <strong>Top-edge Dynamic Island for Windows</strong> · Daily perks / free-quota check-in tracker &amp; reminder<br>
  No platform business APIs · No auto-claiming · No account · No telemetry · All data stays local
</p>

<p align="center">
  <a href="#quick-start"><b>Quick Start</b></a> ·
  <a href="#features"><b>Features</b></a> ·
  <a href="#screenshots"><b>Screenshots</b></a> ·
  <a href="#codex-global-reset-radar"><b>Codex Reset Radar</b></a> ·
  <a href="#tests"><b>Tests</b></a> ·
  <a href="#contributing"><b>Contributing</b></a>
</p>

---

## What is CyberEgg?

**CyberEgg** is a local-only Windows desktop widget that tucks your "daily perks / free quotas" into a Dynamic Island at the top edge of your screen: drag an app `.exe`, shortcut, or URL straight in and it is recognized automatically — click once to mark it claimed, get a Dynamic Island pop-up reminder when a cycle resets, and open or close the corresponding app with one click.

It is not tied to any platform and never claims anything on your behalf — every state is confirmed by you, and all data stays on your own computer.

> Note: The in-app interface is currently in Simplified Chinese. Documentation is available in both [简体中文](README.md) and English.

## Features

| Capability | Description |
|---|---|
| **Drag-and-drop recognition** | Drop an app `.exe`, a `.lnk` shortcut, or a URL straight onto the island and it is recognized automatically — app name, system icon, or domain; typing a URL also works, plus rename, account note, and duplicate checks. |
| **One-click claim / undo** | Four states: pending / claimed / no-egg / retry; one count per reset cycle, and undo precisely rolls back count and timestamps. |
| **Per-egg reset cycles** | Rolling 24 hours (default) or a daily fixed `HH:MM` boundary; each egg returns to pending when its cycle ends. |
| **QQ-style edge sliver island** | Idle state shows only a 6px sliver at the top edge; hover ~110ms or click to expand, move away ~500ms to collapse; multi-monitor aware. |
| **Non-intrusive reminders** | On expiry or the daily reminder time, a Dynamic Island LED-style capsule pops out with "每日领取提醒 · 还有 N 项待领取 · 点我展开", then retracts to the sliver after ~15s (hover extends); sound can be muted from three synced points; the full panel is never forced open. |
| **Open / one-click close** | Inline button cycles "Opening → Close → Closing"; sends `WM_CLOSE` first and never force-kills when a visible confirmation dialog exists. |
| **Codex Reset Radar** | Keyless public APIs track OpenAI's global Codex quota resets; new resets, scheduled announcements, and watch chatter each pop a gold-bordered island capsule immediately (plus tray balloon + sound). Scheduled resets with an exact time also get T-10h and T-5h countdown capsules — never expanding the full panel. |
| **External notification bridge (optional)** | Copy `bridge.example.json` to `bridge.json` and set `"enabled": true`: every 3s it read-only polls the workbench at `http://127.0.0.1:8765/api/status` and pops the island capsule on new tasks or review-ready changes; first run only builds a baseline, never edits workbench data, and has no hardcoded local paths. |
| **Local & recoverable** | Plain-text local storage with atomic writes, automatic backup, and corruption protection; no account, no telemetry, no platform APIs. |

## Screenshots

<p align="center">
  <img src="docs/screenshots/panel.png" width="340" alt="Main panel: Opening / Closing / Open">
  &nbsp;&nbsp;&nbsp;
  <img src="docs/screenshots/codex-alert.png" width="340" alt="Codex new reset alert panel">
</p>
<p align="center"><sub><b>Main panel</b> (Opening / Closing / Open) &nbsp;·&nbsp; <b>Codex new reset alert</b></sub></p>

<p align="center">
  <img src="docs/screenshots/codex-peek-capsule.png" width="300" alt="Dynamic Island capsule notification">
  &nbsp;&nbsp;&nbsp;
  <img src="docs/screenshots/codex-detail.png" width="380" alt="Codex reset details dialog">
</p>
<p align="center"><sub><b>Island capsule notification</b> (without expanding the panel) &nbsp;·&nbsp; <b>Reset details dialog</b></sub></p>

> All screenshots use synthetic sample data and do not represent any real user's app list.

## Quick Start

### Requirements

| Item | Requirement |
|---|---|
| OS | Windows 10 / 11 (uses Win32 APIs and the system tray; macOS / Linux are not supported) |
| Python | 3.10 or newer |
| Dependencies | `PyQt6>=6.6`, `pywin32>=306` (see [`requirements.txt`](requirements.txt)) |

### Three steps

```powershell
git clone https://github.com/eallon81287/CyberEgg.git CyberEgg
cd CyberEgg
python -m pip install -r requirements.txt
python cyber_egg.py
```

On first launch a local `data.json` is created automatically; the app idles as a 6px sliver at the top edge of the screen — hover or click it to expand. Use `pythonw cyber_egg.py` to run without a console window.

### Autostart (optional)

Use the bundled script to register a logon scheduled task and create a desktop shortcut (the script locates its own directory, so it works from any path):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy.ps1
```

> The script picks a `pythonw.exe` that really has the dependencies, gracefully stops old instances, and keeps a single scheduled task `CyberEggIsland`. If first-time registration is denied, run PowerShell as Administrator. See [Autostart and Deployment](docs/USAGE.en.md#autostart-and-deployment).

## Codex Global Reset Radar

Tracks **OpenAI's extra quota resets for all Codex users** (full resets, banked resets, partial resets) and shows historical average intervals plus a 7-day reference probability.

- **Sources**: every poll checks both [GPT Resets](https://gpt-resets.com/) (CC BY 4.0, richer fields) and [Codex Resets](https://codex-resets.com/) in parallel, preferring the source whose linked tweet is newer so one stale site cannot delay or hide a reset; both are keyless, deduplicated by tweet ID plus a 45-minute alias window so source switches never double-alert.
- **Polling**: background async fetch every 5 minutes without blocking animations; the panel's "Refresh" button syncs manually (20s cooldown).
- **The first launch only records a baseline**, so old resets never trigger alerts. When a new reset is detected:
  - A gold-bordered capsule slides out from the 6px sliver — "⚡ Codex 全员重置 · 点我查看" — for about 9 seconds (hovering extends it, clicking it expands the panel);
  - The sliver's bottom line breathes between cyan and gold, with a tray balloon and a sound (controlled by the mute switch);
  - Clicking the capsule, or "知道了" / details in the panel's top alert bar, clears the unread state; otherwise the sliver keeps blinking.
- **Instant message alerts**: scheduled-reset announcements (`scheduled_reset`) and watch chatter (`active_watch`) also pop the Dynamic Island capsule + tray balloon + sound on the next poll. A scheduled capsule shows the exact reset time in local time; a watch capsule reads "👀 Codex 重置风声 · 点我查看". The very first poll only establishes the message baseline, so later messages are never missed.
- **T-10h and T-5h reminders**: when a scheduled reset has an exact time, countdown capsules fire again about 10 hours and 5 hours before it (e.g. "⏰ 距 Codex 预告重置约 10 小时 · 点我查看"). Delivered milestones persist in `codex_tracker.json`, so polling or restarts never repeat them.
  - If the app was asleep/offline and missed the 10h mark, only the currently valid 5h reminder is sent in the 5h window (no burst of stale milestones). If a new announcement arrives with under 10h/5h remaining, its instant capsule already states the exact time and does not immediately repeat a countdown.
  - If the same announcement later changes its time, milestones are rescheduled; a cancelled, landed, or expired schedule stops countdown alerts automatically.
- **Controls**: right-click the island → "Codex 重置雷达" to disable tracking or message alerts ("重置消息提醒（即时 + 预告前10/5小时）"), refresh now, or open the original tweet. State lives in `codex_tracker.json`, never in `data.json`.

> Full fields, time semantics, and limitations: [docs/USAGE.en.md](docs/USAGE.en.md#codex-global-reset-radar).

## Data and Privacy

- **Local only**: no account, no telemetry, no uploads; `data.json`, `codex_tracker.json`, `open_sessions.json`, `icons/`, and logs all live in the app directory and are excluded by [`.gitignore`](.gitignore).
- **The only two kinds of HTTPS requests**:
  - When "fetch favicons online" is enabled, one `/favicon.ico` request to the egg's domain (HTTPS, 5s timeout, 512KB cap, no downgrade redirects, 24h failure cache);
  - When Codex Reset Radar is enabled, the public status JSON endpoints of `gpt-resets.com` / `codex-resets.com`.
- **No sensitive leakage**: URL query strings stay in local `data.json`; logs strip query/fragment when recording URLs; URLs with embedded credentials are rejected.
- **Crash-safe storage**: writes go through a temp file + `fsync` + atomic replace, keeping `data.json.bak`; corrupt primary files are archived and restored from backup, and double corruption enters overwrite-protection mode.

> Full schema details and recovery rules: [docs/USAGE.en.md](docs/USAGE.en.md#data-and-privacy).

## Tests

All tests run offscreen (`QT_QPA_PLATFORM=offscreen`), writing fixtures and logs to the system temp directory so your local `data.json` is never touched. CI runs the same suite on Windows with Python 3.10 and 3.12.

```powershell
python tests/run_all.py

# Optional: enable the live Codex API test (skipped by default)
$env:CYBEREGG_NET_TESTS="1"; python tests/run_all.py
```

| Test file | Coverage | Cases |
|---|---|---:|
| [`tests/test_core_ui.py`](tests/test_core_ui.py) | Legacy save migration, claim/undo, right-click states, streaks, reminders, tray & exit, drop/edit | 9 |
| [`tests/test_smooth.py`](tests/test_smooth.py) | Sliver hover threshold, expand/collapse animation, 10 rapid interrupts, timer reuse | 15 |
| [`tests/test_codex_feature.py`](tests/test_codex_feature.py) | Primary/backup parsing & source selection, state-machine dedup, UI isolation, capsule alert, unread confirmation, instant schedule/watch alerts, T-10h/T-5h countdowns | 56 |
| [`tests/test_open_close.py`](tests/test_open_close.py) | Target resolution, process enumeration, Opening/Close/Closing, timeout fallback | 34 |
| [`tests/test_workbench_bridge.py`](tests/test_workbench_bridge.py) | External bridge config, task snapshot diff, event batching, baseline & persisted dedup | 15 |
| **Total** | | **129** |

## Project Structure

```text
CyberEgg/
├── cyber_egg.py          # Main app (single file, runnable directly)
├── workbench_bridge.py   # Optional external notification bridge (workbench HTTP API adapter)
├── bridge.example.json   # External bridge config example (copy to bridge.json and enable)
├── deploy.ps1            # Autostart / restart deployment script (pure ASCII)
├── set_icon.ps1          # Refresh desktop shortcut icon
├── requirements.txt      # Python dependencies
├── cyber-egg.ico         # App / shortcut icon
├── logo.png              # UI logo
├── docs/
│   ├── banner.svg        # Chinese README banner
│   ├── banner.en.svg     # English README banner
│   ├── badges/           # Self-hosted README badges (SVG)
│   ├── screenshots/      # Sample screenshots (synthetic data)
│   ├── USAGE.md          # Full usage guide (Chinese)
│   └── USAGE.en.md       # Full usage guide (English)
├── README.md             # Chinese homepage
├── README.en.md          # English homepage
├── tests/                # Offscreen automated tests
├── .github/workflows/    # GitHub Actions CI
├── LICENSE               # MIT
├── CONTRIBUTING.md
├── SECURITY.md
├── CHANGELOG.md
└── (generated at runtime, ignored by .gitignore)
    data.json / data.json.bak / codex_tracker.json / open_sessions.json / icons/ / *.log
```

## Contributing

Issues, PRs, and forks are welcome:

- **Bugs / ideas**: open an [Issue](https://github.com/eallon81287/CyberEgg/issues) with your OS version and reproduction steps (redact personal paths in logs);
- **Code changes**: read [CONTRIBUTING.md](CONTRIBUTING.md) first, then run `python tests/run_all.py` and make sure all 129 cases pass;
- **Security issues**: do not open a public issue — report privately as described in [SECURITY.md](SECURITY.md);
- **Usage details**: see [docs/USAGE.en.md](docs/USAGE.en.md) for complete interaction rules, deployment notes, and storage schema.

If CyberEgg helps you miss one less daily perk, a **Star** is much appreciated.

## License

Released under the [MIT License](LICENSE), Copyright (c) 2026 Eallon Yang. `logo.png` and `cyber-egg.ico` are provided under the same license.

## Acknowledgements & Data Sources

- **GPT Resets** (<https://gpt-resets.com/>, API `https://gpt-resets.com/api/v1/status`): primary data source for the Codex Reset Radar (richer fields). Its public data is licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/); this app only displays reset events, stats, and forecast fields returned by the API, without altering their meaning, and formats timestamps/labels locally.
- **Codex Resets** (<https://codex-resets.com/>, API `https://codex-resets.com/api/v1/status`): second data source, checked in parallel on every poll; preferred when its linked tweet is newer than the primary's or when the primary is unreachable.
- Thanks to everyone who reports issues or suggests improvements via Issues / PRs.

## Disclaimer

- This is a personal open-source tool and **is not an official OpenAI product**; it is not affiliated with, endorsed by, or partnered with OpenAI, GPT Resets, Codex Resets, or any registered platform;
- `Codex`, `OpenAI`, and other names/trademarks belong to their respective owners;
- The tool only records and reminds locally; it does not call platform business APIs, auto-claim rewards, or bypass any platform limits;
- Reset tracking and the "7-day probability" come from third-party public data and are for reference only, with no warranty of any kind.

---

<p align="center"><sub>Made with Python &amp; PyQt6 · Licensed under MIT</sub></p>