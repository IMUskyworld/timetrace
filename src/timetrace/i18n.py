"""界面语言（i18n）：默认中文，支持英文，零依赖、不联网。

语言选择优先级：`--lang zh|en` > 环境变量 `TIMETRACE_LANG` > `config.json` 的
`"language"` > 内置默认 `zh`。

实现上以**中文原文**作为翻译键：中文模式下 `tr()` 原样返回，所以默认输出与加双语前
逐字节一致；英文模式下查表替换，表里没有的键原样回落。所有参数都用命名占位符
（`{name}`），避免语序变化时位置参数对不上。没有参数的键不调用 `str.format`，
这样文案里的 `{"code.exe": 20}` 之类花括号不会被误当成占位符。
"""

from __future__ import annotations

DEFAULT_LANGUAGE = "zh"
LANG_ENV = "TIMETRACE_LANG"
SUPPORTED_LANGUAGES = ("zh", "en")

_ALIASES = {
    "zh": "zh",
    "zh-cn": "zh",
    "zh_cn": "zh",
    "cn": "zh",
    "chinese": "zh",
    "en": "en",
    "en-us": "en",
    "en_us": "en",
    "english": "en",
}

_language = DEFAULT_LANGUAGE


def normalize_language(raw: object) -> str:
    """把用户输入的语言名归一成 `zh` / `en`；不认识返回空串（由调用方决定怎么报错）。"""
    if raw is None:
        return ""
    return _ALIASES.get(str(raw).strip().lower(), "")


def get_language() -> str:
    return _language


def set_language(language: str) -> str:
    """设置当前进程的界面语言。只接受 zh / en（或它们常见别名）。"""
    value = normalize_language(language)
    if not value:
        raise ValueError(f"unsupported language: {language!r}")
    global _language
    _language = value
    return value


# 中文原文 -> 英文翻译。占位符名字必须与中文模板一致。
EN: dict[str, str] = {
    # ------------------------------------------------------------ errors
    "{message}（{hint}）": "{message} ({hint})",
    # ------------------------------------------------------------ config
    "采样间隔不能小于 {minimum} 秒": "Sampling interval cannot be less than {minimum} seconds",
    "--interval 5 是常用值": "--interval 5 is a common value",
    "空闲阈值不能小于 {minimum} 秒": "Idle threshold cannot be less than {minimum} seconds",
    "阈值太小会把'停下来思考'也当成离开": "Too small a threshold counts 'stopping to think' as being away",
    "专注块最小长度必须是正数": "Minimum focus block length must be positive",
    "goals 里的进程名不能为空": "Process names in goals cannot be empty",
    '形如 {"code.exe": 20}': 'e.g. {"code.exe": 20}',
    "goals[{exe!r}] 必须是正数小时": "goals[{exe!r}] must be a positive number of hours",
    "写 20 表示这个区间想在该应用上花 20 小时": "Write 20 to target 20 hours on that app for the range",
    "max_stretch_minutes 不能是负数": "max_stretch_minutes cannot be negative",
    "写 90 表示连续 90 分钟没离开就提醒；0 关闭": (
        "Write 90 to remind after 90 minutes without a break; 0 disables it"
    ),
    "language 只能是 zh 或 en（收到 {value!r}）": "language must be zh or en (got {value!r})",
    '在 config.json 里写 "language": "en"，或用 --lang en / TIMETRACE_LANG=en': (
        'Set "language": "en" in config.json, or pass --lang en / TIMETRACE_LANG=en'
    ),
    "config.json 里的 language 应该是字符串（zh 或 en）": (
        "language in config.json must be a string (zh or en)"
    ),
    "config.json 里的 {key} 应该是数字，不是 true/false": (
        "{key} in config.json must be a number, not true/false"
    ),
    "config.json 里的 {key} 不是数字：{raw!r}": "{key} in config.json is not a number: {raw!r}",
    "config.json 里的 {key} 应该是数字": "{key} in config.json must be a number",
    'config.json 里的 {key} 应该是对象，形如 {{"code.exe": 20}}': (
        '{key} in config.json must be an object like {{"code.exe": 20}}'
    ),
    "{key} 里的进程名不能为空": "Process names in {key} cannot be empty",
    "{key}[{name!r}] 应该是数字（小时）": "{key}[{name!r}] must be a number (hours)",
    "{key}[{name!r}] 不是数字：{hours!r}": "{key}[{name!r}] is not a number: {hours!r}",
    "config.json 里的 {key} 应该是 true 或 false": "{key} in config.json must be true or false",
    "config.json 里的 {key} 应该是字符串数组（或单个字符串）": (
        "{key} in config.json must be an array of strings (or a single string)"
    ),
    "config.json 里不认识的键：{key}": "Unknown key in config.json: {key}",
    "${prefix}{key} 不是数字：{raw!r}": "${prefix}{key} is not a number: {raw!r}",
    "${prefix}{key} 应该是 true/false（或 1/0），收到 {raw!r}": (
        "${prefix}{key} must be true/false (or 1/0), got {raw!r}"
    ),
    "${env} 只能是 zh 或 en（收到 {value!r}）": "${env} must be zh or en (got {value!r})",
    "写成 zh 或 en": "Use zh or en",
    "读不了 {path}：{cause}": "Cannot read {path}: {cause}",
    "修好它，或删掉它用默认值": "Fix it, or delete it to use defaults",
    "{path} 的顶层必须是一个对象": "The top level of {path} must be an object",
    "内置默认": "built-in defaults",
    "环境变量": "environment",
    "命令行": "command line",
    "、": ", ",
    "存在": "exists",
    "还不存在": "does not exist yet",
    "不存在": "does not exist",
    "已去掉": "stripped",
    "包含在内": "included",
    "是": "yes",
    "否（--no-titles）": "no (--no-titles)",
    "无": "none",
    # ------------------------------------------------------------ timeutil
    "可用取值：today | yesterday | week | month | all | YYYY-MM-DD | YYYY-MM-DD..YYYY-MM-DD": (
        "Accepted values: today | yesterday | week | month | all | YYYY-MM-DD | YYYY-MM-DD..YYYY-MM-DD"
    ),
    "今天": "today",
    "昨天 {date}": "yesterday {date}",
    "本周": "this week",
    "本月": "this month",
    "全部": "all",
    "最早": "earliest",
    "现在": "now",
    "区间结束早于开始：{raw}": "Range end is earlier than start: {raw}",
    "看不懂的区间：{original}": "Unrecognized range: {original}",
    "{label}（{left} → {right}）": "{label} ({left} → {right})",
    # ------------------------------------------------------------ sampler
    "、写入失败 {count} 条": ", {count} write failures",
    "，因 {reason} 停止": ", stopped due to {reason}",
    (
        "写入 {samples} 条采样（异常 {errors}、暂停 {paused}{write_note}），"
        "单次采样 P-max {max_ms:.1f}ms，用时 {duration:.0f}s{stop_note}"
    ): (
        "Wrote {samples} samples (errors {errors}, paused {paused}{write_note}); "
        "P-max {max_ms:.1f}ms per sample, elapsed {duration:.0f}s{stop_note}"
    ),
    "写入失败（连续 {consecutive}/{maximum} 次）：{error}": (
        "Write failed ({consecutive}/{maximum} in a row): {error}"
    ),
    "采样失败：{note}": "Sampling failed: {note}",
    "（无窗口）": "(no window)",
    # ------------------------------------------------------------ winapi
    "前台窗口采样目前只支持 Windows（当前平台 {platform}）": (
        "Foreground window sampling currently supports Windows only (current platform {platform})"
    ),
    "macOS/Linux 后端在 M3（DEVELOPMENT.md §17）": (
        "macOS/Linux backend is planned for M3 (DEVELOPMENT.md §17)"
    ),
    # ------------------------------------------------------------ tray
    "打开今天报告": "Open today's report",
    "暂停记录": "Pause recording",
    "恢复记录": "Resume recording",
    "退出记录": "Quit recording",
    "托盘目前只支持 Windows（当前平台 {platform}）": (
        "The tray currently supports Windows only (current platform {platform})"
    ),
    "去掉 --tray 就能用": "Drop --tray to keep using the CLI",
    "{timeout:g}s 内托盘没就绪": "Tray was not ready within {timeout:g}s",
    "{what} 失败（GetLastError={code}）": "{what} failed (GetLastError={code})",
    "托盘线程没能在 5s 内退出（图标可能残留，下次 start 会重挂）": (
        "Tray thread did not exit within 5s (icon may linger; next start will re-attach)"
    ),
    "托盘点击事件 0x{lparam:04X}，打开控制窗口": "Tray click event 0x{lparam:04X}, opening control window",
    "托盘已挂上：{tip}": "Tray attached: {tip}",
    "控制窗口启动失败：{error}": "Failed to start control window: {error}",
    "托盘命令 {command} 失败：{error}": "Tray command {command} failed: {error}",
    "托盘已移除": "Tray removed",
    "托盘清理失败（图标可能残留）：{error}": "Tray cleanup failed (icon may linger): {error}",
    "timetrace · 正在记录（每 {interval:g}s）": "timetrace · recording (every {interval:g}s)",
    # ------------------------------------------------------------ store
    "打不开数据库 {path}：{cause}": "Cannot open database {path}: {cause}",
    "{path} 不像是 timetrace 的数据库（{cause}）": "{path} does not look like a timetrace database ({cause})",
    "文件没有被改动；换一个 --home，或先把它手工移走": (
        "The file was not modified; use another --home, or move it away manually"
    ),
    "初始化失败：{cause}": "Initialization failed: {cause}",
    "数据库版本 {version} 比这个 timetrace（{ours}）新": (
        "Database version {version} is newer than this timetrace ({ours})"
    ),
    "升级 timetrace 再打开；数据没有被改动": "Upgrade timetrace before opening; the data was not modified",
    "数据库版本 {version} 太旧，这个版本只认 {ours}": (
        "Database version {version} is too old; this version only supports {ours}"
    ),
    "先 export 再换数据目录；不做猜测式迁移": (
        "export first, then switch to another data directory; no guessing migrations"
    ),
    "清理旧字段失败：{cause}": "Failed to drop legacy column: {cause}",
    "这个 SQLite 不支持 DROP COLUMN；先 export 再换一个数据目录": (
        "This SQLite does not support DROP COLUMN; export first, then use another data directory"
    ),
    "数据库还没打开": "Database is not open yet",
    "先调用 open() / initialize()": "Call open() / initialize() first",
    "PID {pid}（启动于 {started_at}）": "PID {pid} (started at {started_at})",
    "已经有一个 timetrace 在记录了：{holder}": "Another timetrace is already recording: {holder}",
    "先停掉它；确实要接管就加 --force（两个实例同时跑会重复计数）": (
        "Stop it first; add --force to take over (two instances double-count)"
    ),
    "写不了锁文件 {path}：{cause}": "Cannot write lock file {path}: {cause}",
    # ------------------------------------------------------------ cli: parser
    "本机屏幕时间账本：本地优先、永不联网、只报账不打分。": (
        "Local screen-time ledger: local-first, never online, reports the ledger without scoring."
    ),
    "退出码：0 正常 · 1 运行时错误 · 2 用法错误 · 3 已有实例在跑 · 130 被中断": (
        "Exit codes: 0 OK · 1 runtime error · 2 usage error · 3 another instance is running · 130 interrupted"
    ),
    "命令": "command",
    "常驻采样（前台窗口 + 空闲时间）": "Long-running sampler (foreground window + idle time)",
    "暂停记录（开会/演示/隐私时刻）": "Pause recording (meetings/demos/private moments)",
    "现在在记吗、数据在哪、今天记了多少": "Is it recording, where the data is, how much was recorded today",
    "出报告（console / HTML / JSON）": "Generate reports (console / HTML / JSON)",
    "真删数据（DELETE + VACUUM）": "Permanently delete data (DELETE + VACUUM)",
    "导出采样（json / csv）": "Export samples (json / csv)",
    "开机自启（只写当前用户的启动目录）": "Start at login (writes only the current user's Startup folder)",
    "打印版本号（与 --version 同义）": "Print the version (same as --version)",
    "自检：能不能采样、DB 可写、锁、开销": "Self-check: sampling, DB writable, lock, overhead",
    "数据目录（默认 %%LOCALAPPDATA%%\\timetrace）": "Data directory (default %%LOCALAPPDATA%%\\timetrace)",
    "界面语言：zh（中文）或 en（English）": "Interface language: zh (Chinese) or en (English)",
    "采样间隔秒（默认 5）": "Sampling interval in seconds (default 5)",
    "空闲判定阈值秒（默认 300）": "Idle threshold in seconds (default 300)",
    "专注块最小分钟（默认 10）": "Minimum focus block length in minutes (default 10)",
    "不记录窗口标题，只记进程名": "Do not record window titles; record process names only",
    "不计入排名的进程，逗号分隔": "Processes excluded from ranking, comma-separated",
    "无视已有实例强行接管（会重复计数）": "Take over even if another instance is running (will double-count)",
    "只采一次就退出（自检用）": "Take one sample and exit (for self-check)",
    "采够 N 条就退出（验收用）": "Exit after N samples (for acceptance)",
    "不逐条打印采样": "Do not print every sample",
    "把出错与生命周期写进 <home>/logs/track.log（配置里 log:true 同效）": (
        "Write errors and lifecycle to <home>/logs/track.log (same as log:true in config)"
    ),
    "挂一个系统托盘图标（可选；起不来就继续用控制台记录，绝不影响采样）": (
        "Attach a system tray icon (optional; if it fails, "
        "keep recording on the console and never affect sampling)"
    ),
    "备注，会显示在报告里": "Note shown in reports",
    "写单文件 HTML 报告": "Write a single-file HTML report",
    "HTML 输出路径（默认 <home>/report.html）": "HTML output path (default <home>/report.html)",
    "stdout 只输出 JSON": "Output JSON only to stdout",
    "按窗口标题细分": "Break down by window title",
    "console 里最多列几个应用": "Maximum apps listed in console output",
    "覆盖录制时的空闲阈值": "Override the idle threshold used during recording",
    "覆盖专注块阈值（分钟）": "Override the focus block threshold (minutes)",
    "删这个区间": "Delete this range",
    "删掉全部": "Delete everything",
    "不确认直接删（脚本里用）": "Delete without confirmation (for scripts)",
    "输出文件（默认 stdout）": "Output file (default stdout)",
    "导出时去掉窗口标题": "Strip window titles from the export",
    "另存一份暂停区间 CSV（JSON 已内含，CSV 格式才需要）": (
        "Save pause intervals to a separate CSV (JSON already includes them; only needed for CSV)"
    ),
    "生成的启动脚本带上 --tray（开机就挂托盘图标）": (
        "Include --tray in the generated startup script (attach the tray at login)"
    ),
    "顺带体检某个区间的记录质量（如 today）": "Also check recording quality for a range (e.g. today)",
    # ------------------------------------------------------------ cli: main / common
    "用 `{program} --help` 看全部命令，`{program} report --range today` 看今天的账。": (
        "See all commands with `{program} --help`; see today's ledger with `{program} report --range today`."
    ),
    "已中断。": "Interrupted.",
    "还没有数据：{path} 不存在": "No data yet: {path} does not exist",
    "先跑 `timetrace track` 记录一点时间": "Run `timetrace track` to record some time first",
    "这个 MVP 只做 Windows：前台窗口信息来自 Win32": (
        "This MVP supports Windows only: foreground window data comes from Win32"
    ),
    "空闲（没有实例在跑）": "idle (no instance running)",
    "{holder}，{state}": "{holder}, {state}",
    "在跑": "running",
    "已退出（陈旧锁，下次启动会自动接管）": "exited (stale lock; the next start takes over automatically)",
    # ------------------------------------------------------------ cli: track
    "=== track 启动（pid {pid}）· {reason} ===": "=== track started (pid {pid}) · {reason} ===",
    "开始记录（每隔 {interval:g}s 一次，空闲阈值 {idle:g}s）": (
        "Recording started (every {interval:g}s, idle threshold {idle:g}s)"
    ),
    "数据目录 {home}；Ctrl+C 停止": "Data directory {home}; press Ctrl+C to stop",
    "日志     {path}": "Log      {path}",
    "托盘     已挂上（右键可暂停/看报告/退出）": (
        "Tray     attached (click/right-click to pause / view report / quit)"
    ),
    "=== track 结束 · {summary} ===": "=== track finished · {summary} ===",
    "!!! track 因写入失败停止 · {summary} ===": "!!! track stopped due to write failure · {summary} ===",
    "连续 {count} 次写入失败，已停止记录": "{count} consecutive write failures; recording stopped",
    "检查磁盘剩余空间与数据库是否被占用；之前写进去的数据没有被动过": (
        "Check free disk space and whether the database is locked; previously written data was not touched"
    ),
    "=== track 结束（Ctrl+C） ===": "=== track finished (Ctrl+C) ===",
    "\n已停止（Ctrl+C）：数据都在 {path}，随时 `{program} report` 看结果。": (
        "\nStopped (Ctrl+C): data is in {path}; run `{program} report` anytime to view it."
    ),
    # ------------------------------------------------------------ cli: tray callbacks
    "打开了报告 {target}": "Opened report {target}",
    "从托盘暂停": "Paused from tray",
    "已暂停（{since} 起）": "Paused (since {since})",
    "本来就没有在暂停": "Not paused",
    "已恢复（暂停 {since} 起）": "Resumed (paused since {since})",
    "收到托盘的退出指令，正在停止采样": "Tray quit requested; stopping sampling",
    "托盘没挂上：{cause}（继续用控制台记录）": "Tray not attached: {cause} (continuing on the console)",
    "! 托盘没挂上（{cause}），继续用控制台记录": "! Tray not attached ({cause}); continuing on the console",
    # ------------------------------------------------------------ cli: pause / resume
    "（{note}）": " ({note})",
    "已暂停记录{note}：从 {since} 起不再记录窗口。": (
        "Recording paused{note}: no windows will be recorded from {since}."
    ),
    "恢复：{program} resume": "Resume: {program} resume",
    "本来就没有在暂停。": "Not paused.",
    "已恢复记录（暂停区间 {start}–{end} 在报告里显示为「已暂停」）。": (
        "Recording resumed (the pause {start}–{end} shows as paused in reports)."
    ),
    # ------------------------------------------------------------ cli: status
    "数据目录 {home}（{state}）": "Data directory {home} ({state})",
    "锁       {state}": "Lock     {state}",
    "数据库   还没有。先跑 `timetrace track`。": "Database not created yet. Run `timetrace track` first.",
    "数据库   {path}": "Database {path}",
    "         采样 {samples} 条，{size} KB，schema v{version}": (
        "         {samples} samples, {size} KB, schema v{version}"
    ),
    "         范围 {first} → {last}": "         range {first} → {last}",
    "正在记录  从 {since} 起（本进程还没写过 last_stop）": (
        "Recording since {since} (this process has not written last_stop yet)"
    ),
    "正在记录（还没有写入开始时间）": "Recording (no start time written yet)",
    "上次记录  还没有记录过（从未运行 track，或只执行过 pause/resume）": (
        "Last run  never recorded (track never ran, or only pause/resume was used)"
    ),
    "上次记录  {since} 起，结束时间未知（进程没正常收尾）": (
        "Last run  started {since}, end time unknown (process did not shut down cleanly)"
    ),
    "上次记录  {since} → {stopped}": "Last run  {since} → {stopped}",
    "上次记录  {since} 起，没有结束时间（可能被杀掉过）": (
        "Last run  started {since}, no end time (may have been killed)"
    ),
    "暂停状态 {state}": "Paused   {state}",
    "正在暂停中": "paused",
    "未暂停": "not paused",
    # ------------------------------------------------------------ cli: report / purge / export
    "HTML 报告：{target}（单文件，可直接发给别人看）": (
        "HTML report: {target} (single file, ready to share)"
    ),
    "要说清删什么": "Say what to delete",
    "用 --all 或 --range today|2026-09-01..2026-09-10": "Use --all or --range today|2026-09-01..2026-09-10",
    "非交互环境下 purge 必须显式 --yes": "purge requires an explicit --yes in a non-interactive environment",
    "这是故意的：删数据不能靠默认值": "This is intentional: deleting data must not rely on a default",
    "将永久删除 {count} 条采样（{range}），没有备份。": (
        "About to permanently delete {count} samples ({range}); there is no backup."
    ),
    "确认请输入 yes：": "Type yes to confirm: ",
    "已取消，什么都没删。": "Cancelled; nothing was deleted.",
    "、{count} 段暂停": ", {count} pause intervals",
    "已删除 {samples} 条采样{pause_note}（VACUUM 完成，空间已归还）。": (
        "Deleted {samples} samples{pause_note} (VACUUM complete, space reclaimed)."
    ),
    "、暂停区间 {count} 段": ", {count} pause intervals",
    "已导出 {count} 行到 {path}（标题{titles}{pause_note}）": (
        "Exported {count} rows to {path} (titles {titles}{pause_note})"
    ),
    "已导出 {count} 段暂停区间到 {path}": "Exported {count} pause intervals to {path}",
    (
        "! CSV 里只有 {count} 段暂停的采样心跳（备注在 note 列），"
        "精确起止会随 purge 一起消失 —— 要完整保留请用 --pauses-out 或 --format json"
    ): (
        "! CSV only contains heartbeat samples for {count} pause intervals "
        "(notes in the note column); exact start/end will be lost with purge — "
        "use --pauses-out or --format json to keep them"
    ),
    # ------------------------------------------------------------ cli: autostart
    "autostart 目前只实现了 Windows": "autostart is currently implemented for Windows only",
    "Linux 可以自己写一个 systemd --user 单元": "On Linux you can write your own systemd --user unit",
    "rem 由 timetrace 生成：开机自动开始记录。删除本文件即可取消。": (
        "rem Generated by timetrace: start recording automatically at login. Delete this file to undo."
    ),
    "启动目录 {directory}": "Startup folder {directory}",
    "文件     {target}（{state}）": "File     {target} ({state})",
    "内容：": "Contents:",
    "上次自启 {launch}": "Last autostart {launch}",
    "还没有记录（要么没开机自启过，要么还没写日志）": (
        "no record yet (never started at login, or no log has been written yet)"
    ),
    "自启本来就没有配置。": "Autostart is not configured.",
    "已删除 {target}（下次开机不会再自动记录）。": (
        "Deleted {target} (it will not record automatically at next login)."
    ),
    "已启用开机自启：{target}": "Enabled autostart: {target}",
    "托盘     开机后会挂上一个图标（右键可暂停/看报告/退出）": (
        "Tray     an icon will attach at login (click/right-click to pause / view report / quit)"
    ),
    "启动日志 {path}（每次开机拉起都会追加一行，下次开机后用 --show 验证）": (
        "Startup log {path} (one line appended each launch; verify with --show after the next login)"
    ),
    "查看：autostart --show；取消：autostart --disable": (
        "Check: autostart --show; disable: autostart --disable"
    ),
    # ------------------------------------------------------------ cli: doctor
    "平台": "Platform",
    "Windows": "Windows",
    "前台窗口": "Foreground window",
    "（无标题）": "(no title)",
    "空闲秒数": "Idle seconds",
    "采样开销": "Sampling overhead",
    "平均 {per_ms:.2f}ms/次（目标 < 2ms，警戒线 5ms）": (
        "avg {per_ms:.2f}ms/sample (target < 2ms, warning line 5ms)"
    ),
    "采样间隔": "Sampling interval",
    "{value}s（来源：{sources}）": "{value}s (source: {sources})",
    "空闲阈值": "Idle threshold",
    "记录标题": "Record titles",
    "排除进程": "Excluded processes",
    "目标": "Goals",
    "未配置（报告里不出现目标区）": "not configured (no goal section in reports)",
    "规则提醒": "Stretch reminder",
    "连续没离开 ≥ {minutes} 分钟": "no break ≥ {minutes} minutes",
    "未配置（报告里不出现提醒区）": "not configured (no reminder section in reports)",
    "数据库": "Database",
    "{samples} 条 · {size} KB · {path}": "{samples} samples · {size} KB · {path}",
    "还没有：{path}": "not created yet: {path}",
    "实例锁": "Instance lock",
    "开机自启": "Autostart",
    "已配置（{target}）": "configured ({target})",
    "；上次拉起 {launch}": "; last launch {launch}",
    "；还没有拉起记录（重启一次即可验证）": "; no launch record yet (reboot once to verify)",
    "未配置（{target}）": "not configured ({target})",
    "{program} doctor · 数据目录 {home}": "{program} doctor · data directory {home}",
    "{ok} 项正常，{warned} 项需注意，{failed} 项失败": "{ok} checks OK, {warned} warnings, {failed} failed",
    "区间体检": "Range check",
    "还没有数据库，先跑 timetrace track": "No database yet; run timetrace track first",
    "区间内没有采样：tracker 那时可能没在跑": (
        "No samples in this range: the tracker may not have been running then"
    ),
    "{label}覆盖率": "{label} coverage",
    "{coverage}（{samples} 条采样）": "{coverage} ({samples} samples)",
    "{label}最大间隔": "{label} max interval",
    "{duration}（超过 {limit} 算断档）": "{duration} (over {limit} counts as a gap)",
    "{label}异常采样": "{label} abnormal samples",
    "{count} 条（拿不到窗口 {errors}、时间倒退 {discarded}）": (
        "{count} ({errors} no-window, {discarded} time-reversed)"
    ),
    # ------------------------------------------------------------ report: notes
    "这个区间是空的（没有可报告的时间）": "This range is empty (no time to report)",
    "区间内没有任何采样：timetrace 可能没在跑（试 `timetrace track` 或检查 autostart）": (
        "No samples in this range: timetrace may not have been running "
        "(try `timetrace track` or check autostart)"
    ),
    "覆盖率只有 {coverage}：区间内大部分时间没有记录，先确认 tracker 一直在跑，再相信下面的数字": (
        "Coverage is only {coverage}: most of this range has no record; "
        "confirm the tracker was running before trusting the numbers below"
    ),
    "最大采样间隔 {interval}（超过 {over} 算断档）：这段被记成「未记录」，没有摊给任何应用": (
        "Max sampling interval {interval} (over {over} counts as a gap): "
        "this stretch is recorded as not recorded and not assigned to any app"
    ),
    "有 {count} 条采样出错（拿不到前台窗口），已单独计数": (
        "{count} sampling errors (could not get the foreground window); counted separately"
    ),
    "丢弃了 {count} 条时间倒退的异常采样（NTP 校时？）": (
        "Discarded {count} abnormal samples with backward time (NTP adjustment?)"
    ),
    # ------------------------------------------------------------ report: console
    "timetrace · {label}  覆盖率 {coverage}  最大采样间隔 {interval}  切换 {switches} 次": (
        "timetrace · {label}  coverage {coverage}  max sampling interval {interval}  switches {switches}"
    ),
    "区间 {start} → {end}": "Range {start} → {end}",
    "应用": "App",
    "时长": "Time",
    "占区间": "Share",
    "最长专注块": "Longest focus block",
    "{duration}（{window}）": "{duration} ({window})",
    "（{window}）": " ({window})",
    "  被排除的进程（--exclude / tracker 自己，不计入上面的排名）": (
        "  Excluded processes (--exclude / the tracker itself; not counted in the ranking above)"
    ),
    "  提醒（连续没离开 ≥ {threshold}，共 {count} 段）": (
        "  Reminder (no break ≥ {threshold}, {count} stretches)"
    ),
    "  …… 还有 {count} 段，用 --json 看完整列表": (
        "  … {count} more stretches; use --json for the full list"
    ),
    "  （只报事实：工具不知道这段时间你是在干活还是在发呆）": (
        "  (Facts only: the tool does not know whether you were working or spacing out)"
    ),
    "  按窗口标题": "  By window title",
    "  …… 还有 {count} 个标题，用 --html 或 --json 看完整列表": (
        "  … {count} more titles; use --html or --json for the full list"
    ),
    "  目标对比（区间：{label}）": "  Goal comparison (range: {label})",
    "超出 {duration}": "over by {duration}",
    "还差 {duration}": "{duration} remaining",
    "刚好达成": "met exactly",
    "  {exe}  目标 {target}  实际 {actual}  进度 {progress}  {state}": (
        "  {exe}  target {target}  actual {actual}  progress {progress}  {state}"
    ),
    "  （只报进度，不打分：工具不知道这些时间用得好不好）": (
        "  (Progress only, no score: the tool does not know whether this time was well spent)"
    ),
    "（只列最近 {max_days} 天，共 {total} 天）": "(showing the last {max_days} of {total} days)",
    "  每日明细{suffix}": "  Daily detail{suffix}",
    "日期": "Date",
    "空闲": "Idle",
    "未记录": "Not recorded",
    "锁屏": "Locked",
    "暂停": "Pause",
    "覆盖率": "Coverage",
    "头号应用": "Top app",
    "  每小时在用什么": "  What was in use each hour",
    "  采样 {samples} 条（中位间隔 {median}、异常 {errors}、丢弃 {discarded}）": (
        "  {samples} samples (median interval {median}, errors {errors}, discarded {discarded})"
    ),
    # ------------------------------------------------------------ html template
    "生成于 {when}": "Generated at {when}",
    "应用时间": "App time",
    "切换次数": "Switches",
    "应用排行": "App ranking",
    "这个区间里没有应用时间。": "No app time in this range.",
    "目标对比": "Goal comparison",
    "连续没离开": "Stretches without a break",
    "被排除的进程": "Excluded processes",
    "按窗口标题": "By window title",
    "每日趋势": "Daily trend",
    "每小时在用什么": "What was in use each hour",
    "专注块（≥ {duration} 不切换）": "Focus blocks (≥ {duration} without switching)",
    "没有达到阈值的专注块。": "No focus block reached the threshold.",
    "账本可信度": "Ledger reliability",
    (
        "采样 {samples} 条 · 中位间隔 {median} · 最大间隔 {interval} · "
        "异常采样 {errors} 条 · 丢弃 {discarded} 条"
    ): (
        "Samples {samples} · median interval {median} · max interval {interval} · "
        "errors {errors} · discarded {discarded}"
    ),
    "采样 {samples} 条 ·": "Samples {samples} ·",
    "中位间隔 {median} ·": "median interval {median} ·",
    "最大间隔 {interval} ·": "max interval {interval} ·",
    "异常采样 {errors} 条 ·": "errors {errors} ·",
    "丢弃 {discarded} 条": "discarded {discarded}",
    "由 timetrace 生成。数据从未离开这台机器：没有网络请求、没有账号、没有遥测。": (
        "Generated by timetrace. Data never leaves this machine: "
        "no network requests, no accounts, no telemetry."
    ),
    "每小时应用时间": "App time per hour",
    "峰值 {peak}／小时": "Peak {peak}/hour",
    "峰值 {peak}／天": "Peak {peak}/day",
    "还有 {count} 段未列出（--json 可看完整列表）。": (
        "{count} more stretches not listed (use --json for the full list)."
    ),
    "阈值 {threshold}；只报事实 —— 工具不知道这段时间你是在干活还是在发呆。": (
        "Threshold {threshold}; facts only — "
        "the tool does not know whether this time was work or spacing out."
    ),
    "这些进程被 --exclude 或 tracker 自己排除，时间照记但不参与排名。": (
        "These processes are excluded by --exclude or by the tracker itself; "
        "their time is still recorded but not ranked."
    ),
    "这个区间没有记录到窗口标题。": "No window titles were recorded in this range.",
    "还有 {count} 个标题未列出（--json 可看完整列表）。": (
        "{count} more titles not listed (use --json for the full list)."
    ),
    "目标 {duration}": "target {duration}",
    "目标来自 config.json 的 goals；只报进度，不打分。": (
        "Targets come from goals in config.json; progress only, no score."
    ),
    "按周排列的每日应用时长热力图": "Weekly calendar heatmap of daily app time",
    "无记录": "no record",
    "{date} · 应用 {level}": "{date} · app {level}",
    (
        "日历按周排列，颜色深浅 = 当天应用时长（灰色 = 当天完全没有采样；浅蓝 = 有采样但没用到任何应用）。"
        "空闲与未记录不在色阶里 —— 逐日明细表五个桶都还在。"
    ): (
        "Calendar laid out by week; darker means more app time that day "
        "(grey = no samples at all that day; light blue = samples but no app time). "
        "Idle and not-recorded are not on the colour scale — all five buckets remain in the daily table."
    ),
    "每日应用时间堆叠图": "Daily stacked app-time chart",
    "只列最近 {shown} 天，共 {total} 天": "showing the last {shown} of {total} days",
    "{total} 天": "{total} days",
    "一": "Mon",
    "三": "Wed",
    "五": "Fri",
    # ------------------------------------------------------------ desktop
    "timetrace 控制面板": "timetrace Control Panel",
    "正在记录": "Recording",
    "恢复": "Resume",
    "今日报告": "Today's report",
    "停止记录": "Stop recording",
    "正在保存并停止记录…": "Saving and stopping recording…",
    "已停止": "Stopped",
    "操作失败": "Operation failed",
    "报告生成失败": "Report generation failed",
    "config.json 解析失败，语言设置未改动：{error}": (
        "Failed to parse config.json; language settings were not changed: {error}"
    ),
    "config.json 的顶层不是对象，语言设置未改动": (
        "The top level of config.json is not an object; language settings were not changed"
    ),
    "无法写入 config.json：{cause}": "Cannot write config.json: {cause}",
}


def tr(source: str, *, lang: str | None = None, **kwargs: object) -> str:
    """翻译一段界面文案；`lang` 省略时用当前语言。

    `kwargs` 为空时不调用 `format` —— 文案里可能自带花括号（例如 JSON 示例）。
    """
    language = normalize_language(lang) if lang else _language
    template = EN.get(source, source) if language == "en" else source
    if kwargs:
        return template.format(**kwargs)
    return template
