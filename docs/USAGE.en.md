# CyberEgg Usage Guide

> [简体中文](USAGE.md) · **English** · Back to [README](../README.en.md) · Licensed under [MIT](../LICENSE)

> Note: The in-app interface is currently in Simplified Chinese; UI labels quoted below are kept in Chinese with their meaning explained in English.

## Autostart and Deployment

Run the bundled script instead of copying commands by hand:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy.ps1
```

What `deploy.ps1` does:

- If an existing scheduled task already points to the same script and interpreter, it reuses and starts it instead of re-registering (avoids Access Denied when a non-elevated terminal overwrites the registration);
- If registering a new scheduled task on a fresh machine is denied, run PowerShell as Administrator once;
- Picks a `pythonw.exe` that **really has PyQt6 and pywin32 installed** (ignores other interpreters on PATH);
- Keeps a single logon scheduled task `CyberEggIsland` (with re-entry protection) and one desktop shortcut `CyberEgg.lnk` for manual launch;
- Cleans up legacy duplicate startup-folder shortcuts pointing to `cyber_egg.py`;
- **Stops old instances gracefully first**: sends `taskkill /PID` without `/F` (WM_CLOSE); the app handles `WM_CLOSE` via `QApplication.quit()` (stops timers/animations, hides tray); only force-kills after a 3-second grace period. The script stays pure ASCII for Windows PowerShell 5.1 compatibility.

The app also uses a Windows named mutex for single-instance protection: launching via the scheduled task, desktop shortcut, or command line will make duplicate instances exit automatically, preventing overlapping windows or concurrent writes to `data.json`.

## Capsule and Expand/Collapse

- **QQ-style edge sliver**: after startup the capsule slides above the screen top edge, leaving only a 6px sliver centered at the top (with a cyan bottom line) that never covers windows below.
- **Expand**: hover the sliver for about 110ms or left-click it to expand the full panel (380px wide); while the cursor stays inside the panel it never collapses; moving away for about 500ms collapses back to the sliver (paused while menus/input dialogs are open).
- **Alert state**: with pending/retry eggs, the sliver's bottom edge and collapsed capsule breathe cyan. On expiry or the daily reminder time, a taller Dynamic Island LED-style capsule slides out from the top edge showing "提醒原因 · 还有 N 项待领取 · 点我展开" for about 15 seconds (hover extends it), then retracts to the 6px sliver while the flash continues; clicking it expands the panel and stops the alert. When already expanded, pending/retry rows highlight instead of stacking a top capsule.
- **Codex new reset**: when detected, the panel is not expanded; instead a gold-bordered capsule slides down from the sliver — "⚡ Codex 全员重置 · 点我查看" — for about 9 seconds (hover extends it); clicking it expands the panel.
- **Right-click menu**: expand, set reminder time, sound toggle, expiry visual flash toggle, online favicon toggle, Codex Reset Radar submenu, monitor selection (multi-monitor only), quit.
- **Multi-monitor**: defaults to the primary display's top edge; automatically repositions when monitors are plugged/unplugged, the primary display changes, resolution/DPI changes, or remote desktop topology changes; the chosen screen is saved in `screen_name`.

## Creating and Editing Eggs

- **Drop an app `.exe` straight onto the capsule**: drag an app executable from Explorer/Desktop into the island and it is recognized automatically — the file name becomes the egg name, the system shell icon is used, and "Open / one-click close" works for it afterwards.
- **Drop a `.lnk` shortcut onto the capsule**: keeps the original `.lnk` path for launching (arguments, working directory, and UWP properties are handled natively by Windows); the resolved exe path stored in `icon_source` is only used to fetch icons.
- **Drop a URL from the browser address bar**: accepts non-local http/https URLs (validated via `url.toString()`), and plain-text URL drops; the default name is derived from the domain.
- **Type a URL egg**: clicking "＋ 网址蛋" **asks for the URL first** (auto-prepends `https://`, trims spaces, rejects empty hosts/bad ports/embedded credentials), then proposes a default name from the domain for confirmation or editing (Enter accepts the default).
- **Rename / edit**: right-click any egg (including its claim button) → "重命名 / 编辑…" to edit name, target URL/path, and optional account note (`account`) in one form. Duplicate "target + account" pairs are rejected; bare domains without scheme get `https://` automatically.

## Main Button and Four States

- **The inline main button is action-oriented, not a four-state turntable**:
  - When pending `pending` / retry `failed` / no-egg `none`, the button shows "**领取**" (Claim); clicking sets it to `claimed`;
  - When claimed `claimed`, the button shows "**已领**" (Claimed, gold); clicking **undoes this claim** back to `pending`, precisely rolling back the `claim_count` and claim time just added;
  - **Duplicate-count guard**: only one `claim_count` increment per claim cycle; repeated undo/re-claim or right-click state edits within the same cycle never inflate the count. A new cycle is required to count again (legacy claimed counts from older versions are not retroactively reduced).
- **Right-click direct four-state selection** remains available: "待领 / 已领 / 无蛋 / 重试" for manual correction; "无蛋" and "重试" never appear in the main button cycle.
- **State semantics (legend shown in the panel)**:
  - `pending`: waiting to claim, counted as pending;
  - `claimed`: claimed today, not counted as pending;
  - `none`: **no reward today / nothing to claim**, not counted as pending and triggers no reminder; clicking "领取" on the button can still register a claim later;
  - `failed`: **failed to claim, follow up later**, still counted as pending and included in reminders.
- **Collapsed capsule copy**:
  - With `pending`/`failed`: shows `🥚 待领 n/total`;
  - With none pending and all eggs `claimed`: shows `🐣 已领完 · 连X天` (all done · N-day streak);
  - With none pending but some "no-egg": honestly shows `今日无待领 · 连X天` (nothing pending today · N-day streak) instead of calling it all done.
- **Lighter subtitle**: the subtitle only shows the current state meaning or "claimed + time remaining for next claim"; last claim time, full reset rules, and total count go into the hover tooltip to avoid ellipsis truncation.

## Reset Cycles

- `24小时滚动` (24h rolling, default): `claimed` resets to `pending` after 24 hours from `last_claimed_at`; `none`/`failed` reset to `pending` at the next midnight.
- `每日 HH:MM 固定周期` (daily fixed time): every state uses the daily `HH:MM` boundary; resets happen at the next boundary after the state change. For example, with an `08:00` cycle, claiming at 07:59 resets at 08:00 when that cycle ends; claiming at 09:00 resets at 08:00 the next day. Custom times are strictly validated in `00:00~23:59`.
- When a cycle expires back to `pending`, the previous cycle's duplicate-count guard is cleared. Changing the reset mode also applies and persists immediately if it expires right away.

## Visual Flash Reminders and Sound

- **Visual alert styles**: on expiry or the daily reminder time, a taller Dynamic Island capsule first slides out from the top edge with gold/white/cyan text ("reason · N items to claim · click to expand"), a breathing cyan/gold border and a scan highlight; after about 15 seconds it retracts to the 6px sliver (hover extends by 3s; clicking expands and stops the alert). The sliver bottom line and collapsed copy keep breathing cyan/gold, pending/retry rows flash their background when expanded, and the tray icon flashes a red dot badge if available.
- **Stopping the flash**: click the island itself, expand from the tray, or change/handle a state inline to stop it immediately (it also stops once all pending items are handled).
- **Expiry auto-beep is off by default**: returning to pending at an unscheduled expiry no longer calls `play_beep` unexpectedly; only the visual flash runs. Toggle "到期视觉闪烁提醒" (expiry visual flash) in the capsule right-click menu (on by default).
- **Daily `remind_time` reminder**: when due, the Dynamic Island LED-style capsule pops out with "每日领取提醒 · 还有 N 项待领取 · 点我展开", then retracts to the sliver and keeps flashing visually (still never forces the full panel open); if the machine wakes or restarts within 30 minutes after the time, the reminder catches up once, otherwise skipped; `last_reminded_date` is persisted so it fires only once per day; if a dialog/menu is open, it is deferred until closed.
- **Sound (mute) switch**: three synced controls — panel "🔊 声音 / 🔇 静音" button, capsule right-click menu, tray menu. When enabled, the daily reminder plays a system sound; when disabled everything is silent while **visual flashing still works**.

## System Tray and Graceful Exit

- If the system supports a tray (`QSystemTrayIcon.isSystemTrayAvailable()` is True), a tray icon is created from `cyber-egg.ico` with menu items: **expand island, sound (uncheck to mute), set reminder time, quit**; single/double-clicking the tray icon also expands the island.
- On headless or tray-less systems it degrades gracefully: logs a WARNING without a stack trace and keeps running normally.
- Capsule menu "退出", tray "退出", and external `WM_CLOSE` (e.g., `taskkill` without `/F`) all go through `QApplication.quit()`, stopping animations and all flash/clock/breathing timers and hiding the tray icon.

## Streak Rules (no free streaks from marking everything "no-egg")

- A day counts toward the streak only when **both** hold: (1) there are no pending/retry eggs (`pending_count == 0`); (2) at least one real claim was made today (an un-undone `last_claimed_at` falls on today).
- **Marking everything "no-egg" only counts as "nothing pending today" and never increases the streak.**
- Undoing a claim so that no real claim remains today, or adding a pending egg so the day no longer qualifies, rolls back today's increment and `last_all_done` (precisely restored via `streak_prev_value` / `streak_prev_done`).
- After a broken streak the UI immediately shows 0 days; the next qualifying day starts again from 1.

## Open / One-click Close

- "打开" (Open) only manages local apps (`.exe`, or `.lnk` pointing to an `.exe`); URL eggs, scripts, and host programs such as python/cmd always show "打开" and are never closed.
- After clicking "打开", the row button first shows cyan "打开中" (Opening) and ignores repeated clicks; once the app process is detected it turns into red-outlined "关闭" (Close); if no process appears within 4 seconds it falls back to "打开". URL eggs briefly show "打开中" for about 1 second and revert. Clicking "关闭" sends `WM_CLOSE` first (button shows "关闭中" / Closing, ignoring repeats) — if a visible window still exists after 3 seconds (usually a save confirmation dialog), it is never force-killed and falls back to "关闭" for you to handle; only leftover processes without visible windows are force-terminated.
- When the app exits on its own the button returns to "打开"; only apps launched through this button are tracked, stored separately in `open_sessions.json` (survives island restarts) and never written into `data.json`.

## Icons and Missing Targets

- Local icons use the system shell icon plus memory/disk cache; URL icons are fetched asynchronously (HTTPS only, 5s timeout, 512KB cap, no downgrade redirects, failures cached for 24 hours) without blocking the UI.
- If an app is uninstalled or its path disappears, clicking "打开" shows a bottom toast and marks "目标缺失" (target missing) in the subtitle. Deleting an egg or removing its reference cleans up orphan icon cache automatically.

## Codex Global Reset Radar

- Tracks **OpenAI's extra quota resets for all Codex users** (regular full resets, banked resets, partial resets) along with scheduled forecasts, official chatter, historical average intervals, and a 7-day reference probability.
- Data comes from keyless public JSON APIs: every poll checks both [GPT Resets](https://gpt-resets.com/api/v1/status) (CC BY 4.0, richer fields) and [Codex Resets](https://codex-resets.com/api/v1/status), preferring the source whose linked tweet is newer; deduplicated by tweet ID plus a 45-minute time window so different IDs for the same reset (e.g. a stale placeholder pointing at an old tweet) never double-alert.
- Polls both endpoints asynchronously in parallel every 5 minutes by default (no animation jank); the panel's "刷新" button syncs manually (20s cooldown).
- **The first launch records only the latest reset as baseline** and will not alert on old resets; when a new reset appears:
  - A top capsule slides down from the 6px sliver (about 9 seconds, mouse hover extends it, never expands the whole panel): gold border + "⚡ Codex 全员重置 · 点我查看"; clicking it expands the panel;
  - Meanwhile the sliver's bottom line breathes between cyan and gold, with one tray balloon and one sound (subject to the mute switch);
  - Clicking the capsule, or "知道了" (Got it) on the panel's top gold alert bar (or the card/details), clears the new-reset mark; until acknowledged the sliver keeps blinking cyan/gold.
- **Instant message alerts**: scheduled-reset announcements (`scheduled_reset`) and watch chatter (`active_watch`) also pop the Dynamic Island capsule + tray balloon + sound on the next poll (the panel is never forced open).
  - A scheduled capsule shows the exact reset time in local time: "⏰ Codex 预告 MM-DD HH:MM 全员重置 · 点我查看";
  - A watch capsule reads "👀 Codex 重置风声 · 点我查看";
  - The very first poll only establishes the message baseline; even the first-ever schedule or watch message after that alerts immediately. Repeated polls of the same tweet never re-alert.
- **T-10h and T-5h countdown reminders**: when a scheduled reset has an exact time, Dynamic Island countdown capsules fire about 10 hours and 5 hours before it (about 9 seconds, hover extends), plus tray balloon and sound:
  - e.g. "⏰ 距 Codex 预告重置约 10 小时 · 点我查看" / "⏰ 距 Codex 预告重置约 5 小时 · 点我查看"; if the panel is already expanded, a toast is shown instead (no stacked capsule);
  - Checked every 20 seconds; delivered milestones persist in `codex_tracker.json`, so polling or restarts never repeat them;
  - If the app was asleep/offline and missed the 10h mark, only the currently valid reminder is sent in the 5h window (hours rounded up from remaining time, e.g. "约 4 小时"), never a burst of stale milestones;
  - If a new schedule arrives with under 10h/5h left, its instant capsule already states the exact time and does not also fire a countdown at that moment;
  - If the same announcement changes its time, milestones are rescheduled; cancelled, landed, or expired schedules stop countdown alerts automatically;
  - Every alert (instant and countdown) is controlled by the right-click switch "重置消息提醒（即时 + 预告前10/5小时）" and the global mute switch.
- Right-click the island → "Codex 重置雷达" to disable tracking or message alerts, refresh now, or open details and the original tweet. The card also has its own right-click menu.
- Notes: card times use local system time; the "7-day probability" is a reference computed by the tracker from historical frequency, not an official promise. Personal 5-hour/weekly quota windows vary by account (check `/status` or the usage page in Codex) — this feature tracks official global extra resets. T-10h/T-5h alerts rely on the structured exact time in the tracker's `scheduled_reset.scheduled_for`.
- Separate state lives in `codex_tracker.json` (enabled flags, seen event key, unread flag, schedule/watch dedup keys, current schedule time and delivered 10h/5h milestones, latest cache) and is never written into `data.json`.

## Data and Privacy

All data is stored as plain text in the app directory:

> The open-source repository excludes every runtime file below via `.gitignore`; cloning never brings anyone's claim history, local paths, or logs.

- `data.json`: egg names, launch targets (`.lnk` or URL), icon source, account note `account`, state and claim times, `claim_count`, duplicate-count fields (`claim_counted_cycle` / `pre_claim_count` / `pre_claim_last_at`), reset mode, reminder & streak data, expiry visual toggle `expiry_visual_alert`, screen selection, and the last 2000 state transitions in `history`.
  - Older `data.json` files are migrated automatically with missing fields added, **fully preserving existing eggs, states, `claim_count`, and claim times** — never deleting eggs or zeroing counts.
  - URL query parameters stay only in local `data.json` and are never sent with favicon requests; logs strip query/fragment when recording URLs.
- `codex_tracker.json`: Codex Reset Radar flags, seen-event baseline, unread flag, schedule/watch message dedup keys, current schedule time and delivered 10h/5h milestones, and latest status cache (deleting it only resets the tracking baseline, never egg data).
- `open_sessions.json`: running apps launched via the "Open" button (egg id, exe path, used to show "Close"); entries are removed automatically when the app exits; deleting the file simply resets buttons to "Open" without affecting egg data.
- `data.json.bak`: the last known-good automatic backup. Every write goes to a temp file, `fsync`s, then atomically replaces the target, updating `.bak` first.
  - If the main file is corrupt and `.bak` is usable: the corrupt file is archived as `data.json.corrupt-<timestamp>` and restored from backup.
  - If both main and backup are unusable: **overwrite protection** kicks in — the UI still opens but refuses to overwrite the corrupt file; right-click the capsule to choose "备份损坏文件并重新初始化存档" (backup the corrupt file and reinitialize, requiring an explicit `YES` confirmation).
- `icons/`: PNG icon cache and a 24-hour favicon failure negative cache.
- `cyber_egg.log` (plus `.1`–`.3` rotated files, 1MB × 3), `cyber_egg_fault.log` (native crash stacks).
- Stability: every Qt slot is wrapped in `safe_slot` and trims extra signal arguments according to function signature (avoiding `TypeError` from `clicked(checked=False)` on zero-arg methods); countdowns only refresh text in place without destroying row widgets; degraded paths such as an unavailable tray never raise uncaught exceptions.

If you later put this directory into a cloud-sync folder, the local paths and claim schedule above will sync along with it — avoid syncing this directory if that matters to you.