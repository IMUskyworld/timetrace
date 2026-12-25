"""单文件 HTML 报告（内联 CSS + 手写 SVG，零外部资源）。

单独一个模块的原因：模板里的长行天然会超过 110 列，把 E501 的豁免限制在这一个文件里，
比在 report.py 里到处加 noqa 更干净（见 pyproject.toml 的 per-file-ignores）。

窗口标题是任意外部输入，所以每个插值都过 `html.escape` —— 与 learntree 同一套纪律。
"""

from __future__ import annotations

import hashlib
from html import escape

from timetrace.domain import KIND_APP, KIND_GAP, KIND_IDLE, KIND_LOCKED, KIND_PAUSED
from timetrace.i18n import normalize_language, tr
from timetrace.report import (
    CALENDAR_HEATMAP_MIN_DAYS,
    DAILY_HTML_CHART_MAX_DAYS,
    DAILY_HTML_TABLE_MAX_DAYS,
    STRETCH_HTML_MAX,
    TITLES_HTML_MAX,
    AppRow,
    DailyRow,
    ReportData,
    daily_label,
)
from timetrace.timeutil import format_duration, format_local, format_percent

HTML_TOP_APPS = 8
HTML_OTHER_COLOR = "#9aa4b0"
# 每日趋势里"非应用"的桶各给一个固定色：一眼看出这天到底是空闲多还是根本没记录。
DAILY_COLORS = {
    KIND_APP: "#2f6fd0",
    KIND_IDLE: "#c3cad2",
    KIND_LOCKED: "#7a7f2f",
    KIND_PAUSED: "#c9762a",
    KIND_GAP: "#c0463c",
}
DAILY_LEGEND = (
    (KIND_APP, "应用"),
    (KIND_IDLE, "空闲"),
    (KIND_GAP, "未记录"),
    (KIND_LOCKED, "锁屏"),
    (KIND_PAUSED, "暂停"),
)
DAILY_STACK_ORDER = (KIND_APP, KIND_IDLE, KIND_LOCKED, KIND_PAUSED, KIND_GAP)
MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


PALETTE = (
    "#2f6fd0",
    "#2f8f5b",
    "#c9762a",
    "#8a5cc4",
    "#c0463c",
    "#1f8a99",
    "#7a7f2f",
    "#b0508a",
)


def app_color(exe: str) -> str:
    """按进程名稳定取色：同一份数据每次渲染颜色一致，不同进程尽量分开。"""
    digest = hashlib.sha1(exe.encode("utf-8")).digest()
    return PALETTE[digest[0] % len(PALETTE)]


def _lang_of(language: str) -> str:
    return normalize_language(language) or "zh"


def _month_label(month: int, lang: str) -> str:
    if lang == "en":
        return MONTHS_EN[(month - 1) % 12]
    return f"{month}月"


def render_html(data: ReportData) -> str:
    lang = _lang_of(data.language)

    def t(source: str, **kwargs: object) -> str:
        return tr(source, lang=lang, **kwargs)

    rows = [row for row in data.apps if row.label == ""]
    ranked = [row for row in rows if not row.excluded]
    specials = [row for row in data.apps if row.label]
    headline = ranked[:HTML_TOP_APPS]
    peak = max((row.seconds for row in data.apps), default=0.0) or 1.0

    bars = []
    for row in headline + specials:
        width = max(1.0, row.seconds / peak * 100.0)
        color = app_color(row.exe) if not row.label else HTML_OTHER_COLOR
        bars.append(
            f'<div class="bar-row">'
            f'<span class="bar-name" title="{escape(row.display())}">{escape(row.display())}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{width:.2f}%;background:{color}"></span></span>'
            f'<span class="bar-value">{escape(format_duration(row.seconds))}'
            f'<span class="bar-share">{escape(format_percent(row.share))}</span></span>'
            f"</div>"
        )

    hourly = _hourly_chart(data, headline)
    daily_section = _daily_section(data)
    goals_section = _goals_section(data)
    titles_section = _titles_section(data)
    excluded_section = _excluded_section(data)
    stretches_section = _stretches_section(data)
    blocks = "\n".join(
        f"<li><b>{escape(block.exe)}</b> {escape(format_duration(block.seconds))}"
        f'<span class="muted">{escape(t("（{window}）", window=block.window()))}</span></li>'
        for block in data.focus[:12]
    )
    notes = "\n".join(f"<li>{escape(note)}</li>" for note in data.notes)
    lang_tag = "en" if lang == "en" else "zh-CN"

    return f"""<!doctype html>
<html lang="{lang_tag}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>timetrace · {escape(data.range_label)}</title>
<style>
:root {{
  --bg:#f6f7f9; --panel:#fff; --ink:#1c2126; --ink2:#5b6672; --ink3:#8a949f;
  --line:#dfe3e8; --line2:#c3cad2; --track:#eceff3;
}}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg:#14181d; --panel:#1b2026; --ink:#e7ebef; --ink2:#a9b4c0; --ink3:#7d8794;
           --line:#2c333b; --line2:#3c454f; --track:#242b33; }}
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink);
  font:14px/1.55 ui-sans-serif,"Segoe UI","PingFang SC","Microsoft YaHei",system-ui,sans-serif; }}
.wrap {{ max-width:56rem; margin:0 auto; padding:2rem 1.25rem 4rem; }}
h1 {{ font-size:1.35rem; margin:0 0 .25rem; }}
h2 {{ font-size:1rem; margin:1.8rem 0 .6rem; }}
.sub {{ color:var(--ink2); margin:0 0 1.25rem; }}
.cards {{ display:flex; flex-wrap:wrap; gap:.75rem; }}
.card {{ background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:.7rem .9rem; min-width:9rem; flex:1 1 9rem; }}
.card .k {{ color:var(--ink3); font-size:.78rem; }}
.card .v {{ font-size:1.05rem; font-variant-numeric:tabular-nums; }}
.bar-row {{ display:grid; grid-template-columns:12rem 1fr 7.5rem; gap:.6rem; align-items:center;
  margin:.22rem 0; }}
.bar-name {{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.bar-track {{ background:var(--track); border-radius:6px; height:.85rem; overflow:hidden; }}
.bar-fill {{ display:block; height:100%; border-radius:6px; }}
.bar-value {{ text-align:right; font-variant-numeric:tabular-nums; }}
.bar-share {{ color:var(--ink3); margin-left:.4rem; font-size:.8rem; }}
svg {{ width:100%; height:auto; background:var(--panel); border:1px solid var(--line); border-radius:10px; }}
svg.calendar {{ width:auto; max-width:100%; }}
ul {{ padding-left:1.1rem; }}
.muted {{ color:var(--ink3); }}
.quality {{ color:var(--ink2); font-size:.85rem; }}
.daily-table {{ width:100%; border-collapse:collapse; margin-top:.6rem; font-variant-numeric:tabular-nums; }}
.daily-table th, .daily-table td {{ text-align:right; padding:.32rem .45rem; border-bottom:1px solid var(--line); }}
.daily-table th:first-child, .daily-table td:first-child,
.daily-table th:last-child, .daily-table td:last-child {{ text-align:left; }}
.daily-table th {{ color:var(--ink3); font-weight:500; font-size:.8rem; }}
.daily-table caption {{ text-align:left; color:var(--ink3); font-size:.8rem; padding-bottom:.35rem; }}
.daily-mini {{ display:inline-block; width:3.6rem; height:.55rem; border-radius:4px; overflow:hidden;
  background:var(--track); vertical-align:middle; margin-right:.45rem; }}
.daily-mini > span {{ display:block; height:100%; }}
.legend {{ color:var(--ink3); font-size:.8rem; margin:.4rem 0 0; }}
.legend i {{ display:inline-block; width:.6rem; height:.6rem; border-radius:2px; margin:0 .25rem 0 .8rem;
  vertical-align:baseline; }}
.goal-track {{ position:relative; display:block; background:var(--track); border-radius:6px;
  height:.85rem; overflow:hidden; }}
.goal-target {{ position:absolute; inset:0 auto 0 0; display:block; border-right:2px solid var(--ink3); }}
.goal-fill {{ position:absolute; inset:0 auto 0 0; display:block; background:#2f6fd0; opacity:.75; }}
footer {{ margin-top:2.5rem; color:var(--ink3); font-size:.8rem; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>timetrace · {escape(data.range_label)}</h1>
  <p class="sub">{escape(format_local(data.range_start))} → {escape(format_local(data.range_end))}
     · {escape(t("生成于 {when}", when=format_local(data.generated_at)))}</p>

  <div class="cards">
    <div class="card"><div class="k">{escape(t("覆盖率"))}</div><div class="v">{escape(format_percent(data.coverage))}</div></div>
    <div class="card"><div class="k">{escape(t("应用时间"))}</div><div class="v">{escape(format_duration(data.totals.get(KIND_APP, 0.0)))}</div></div>
    <div class="card"><div class="k">{escape(t("空闲"))}</div><div class="v">{escape(format_duration(data.totals.get(KIND_IDLE, 0.0)))}</div></div>
    <div class="card"><div class="k">{escape(t("未记录"))}</div><div class="v">{escape(format_duration(data.totals.get(KIND_GAP, 0.0)))}</div></div>
    <div class="card"><div class="k">{escape(t("切换次数"))}</div><div class="v">{data.switches}</div></div>
  </div>

  <h2>{escape(t("应用排行"))}</h2>
  {chr(10).join(bars) or f'<p class="muted">{escape(t("这个区间里没有应用时间。"))}</p>'}

  {f"<h2>{escape(t('目标对比'))}</h2>{goals_section}" if goals_section else ""}

  {f"<h2>{escape(t('连续没离开'))}</h2>{stretches_section}" if stretches_section else ""}

  {f"<h2>{escape(t('被排除的进程'))}</h2>{excluded_section}" if excluded_section else ""}

  {f"<h2>{escape(t('按窗口标题'))}</h2>{titles_section}" if titles_section else ""}

  {f"<h2>{escape(t('每日趋势'))}</h2>{daily_section}" if daily_section else ""}

  <h2>{escape(t("每小时在用什么"))}</h2>
  {hourly}

  <h2>{escape(t("专注块（≥ {duration} 不切换）", duration=format_duration(data.focus_min * 60)))}</h2>
  {f"<ul>{blocks}</ul>" if blocks else f'<p class="muted">{escape(t("没有达到阈值的专注块。"))}</p>'}

  <h2>{escape(t("账本可信度"))}</h2>
  <p class="quality">
    {escape(t("采样 {samples} 条 ·", samples=int(data.quality["sample_count"])))}
    {escape(t("中位间隔 {median} ·", median=format_duration(data.quality["median_interval"])))}
    {escape(t("最大间隔 {interval} ·", interval=format_duration(data.quality["max_interval"])))}
    {escape(t("异常采样 {errors} 条 ·", errors=int(data.quality["errors"])))}
    {escape(t("丢弃 {discarded} 条", discarded=int(data.quality["discarded"])))}
  </p>
  {f"<ul>{notes}</ul>" if notes else ""}

  <footer>{escape(t("由 timetrace 生成。数据从未离开这台机器：没有网络请求、没有账号、没有遥测。"))}</footer>
</div>
</body>
</html>
"""


def _hourly_chart(data: ReportData, headline: list[AppRow]) -> str:
    lang = _lang_of(data.language)

    def t(source: str, **kwargs: object) -> str:
        return tr(source, lang=lang, **kwargs)

    order = [row.exe for row in headline]
    shown = order[:5]
    width, height = 720, 180
    left, bottom = 34, 26
    plot_w = width - left - 8
    plot_h = height - bottom - 10
    slot = plot_w / 24
    peak = max((row.seconds for row in data.hourly), default=0.0) or 1.0

    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(t("每小时应用时间"))}">',
        f'<line x1="{left}" y1="{height - bottom}" x2="{width - 8}" y2="{height - bottom}" stroke="#c3cad2"/>',
    ]
    for row in data.hourly:
        if row.seconds <= 0:
            continue
        x = left + row.hour * slot + 2
        bar_w = max(3.0, slot - 4)
        cursor = height - bottom
        for name, seconds in sorted(row.by_app.items(), key=lambda item: -item[1]):
            chunk = seconds / peak * plot_h
            if chunk <= 0:
                continue
            cursor -= chunk
            color = app_color(name) if name in shown else HTML_OTHER_COLOR
            parts.append(
                f'<rect x="{x:.1f}" y="{cursor:.1f}" width="{bar_w:.1f}" height="{chunk:.1f}" '
                f'fill="{color}"><title>{escape(name)} {escape(format_duration(seconds))}</title></rect>'
            )
    for hour in range(0, 24, 3):
        text_x = left + hour * slot + slot / 2
        parts.append(
            f'<text x="{text_x:.1f}" y="{height - bottom + 14}" font-size="10" text-anchor="middle" '
            f'fill="#8a949f">{hour:02d}</text>'
        )
    peak_label = escape(t("峰值 {peak}／小时", peak=format_duration(peak)))
    parts.append(f'<text x="{left}" y="12" font-size="10" fill="#8a949f">{peak_label}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _stretches_section(data: ReportData) -> str:
    """连续没离开的时段。按长度排，超阈值的才列 —— 只报事实，不判断好坏。"""
    if not data.stretches:
        return ""
    lang = _lang_of(data.language)
    rows = data.stretches[:STRETCH_HTML_MAX]
    peak = max((row.seconds for row in rows), default=0.0) or 1.0
    body: list[str] = []
    for row in rows:
        width = max(1.0, row.seconds / peak * 100.0)
        apps = escape(" + ".join(row.exes) or "—")
        body.append(
            f'<div class="bar-row">'
            f'<span class="bar-name" title="{apps}">{escape(row.window())}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{width:.2f}%;'
            f'background:#c9762a"></span></span>'
            f'<span class="bar-value">{escape(format_duration(row.seconds))}'
            f'<span class="bar-share">{apps}</span></span>'
            f"</div>"
        )
    hidden = len(data.stretches) - len(rows)
    more = (
        f'<p class="legend">{escape(tr("还有 {count} 段未列出（--json 可看完整列表）。", lang=lang, count=hidden))}</p>'
        if hidden > 0
        else ""
    )
    note = f'<p class="legend">{escape(tr("阈值 {threshold}；只报事实 —— 工具不知道这段时间你是在干活还是在发呆。", lang=lang, threshold=format_duration(data.stretch_minutes * 60)))}</p>'
    return "\n".join(body) + more + note


def _excluded_section(data: ReportData) -> str:
    """§9.8：--exclude 与 tracker 自己的进程要**单独列出来**，而不是从报告里悄悄抹掉。

    它们的时间照常入账（否则守恒律就破了），只是不参与"前 N 名"的排名。
    """
    lang = _lang_of(data.language)
    rows = [row for row in data.apps if row.label == "" and row.excluded]
    if not rows:
        return ""
    peak = max((row.seconds for row in rows), default=0.0) or 1.0
    body: list[str] = []
    for row in rows:
        width = max(1.0, row.seconds / peak * 100.0)
        body.append(
            f'<div class="bar-row">'
            f'<span class="bar-name" title="{escape(row.display())}">{escape(row.display())}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{width:.2f}%;'
            f'background:{HTML_OTHER_COLOR}"></span></span>'
            f'<span class="bar-value">{escape(format_duration(row.seconds))}'
            f'<span class="bar-share">{escape(format_percent(row.share))}</span></span>'
            f"</div>"
        )
    note = f'<p class="legend">{escape(tr("这些进程被 --exclude 或 tracker 自己排除，时间照记但不参与排名。", lang=lang))}</p>'
    return "\n".join(body) + note


def _titles_section(data: ReportData) -> str:
    """窗口标题细分。与 console/JSON 同一份数据，按时长排，长标题截断但整串留在 title 属性里。"""
    lang = _lang_of(data.language)
    if not data.titles:
        return f'<p class="muted">{escape(tr("这个区间没有记录到窗口标题。", lang=lang))}</p>'
    rows = data.titles[:TITLES_HTML_MAX]
    peak = max((row.seconds for row in rows), default=0.0) or 1.0
    body: list[str] = []
    for row in rows:
        width = max(1.0, row.seconds / peak * 100.0)
        body.append(
            f'<div class="bar-row">'
            f'<span class="bar-name" title="{escape(row.display)}">{escape(row.display[:70])}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{width:.2f}%;'
            f'background:{app_color(row.exe)}"></span></span>'
            f'<span class="bar-value">{escape(format_duration(row.seconds))}'
            f'<span class="bar-share">{escape(format_percent(row.share))}</span></span>'
            f"</div>"
        )
    hidden = len(data.titles) - len(rows)
    more = (
        f'<p class="legend">{escape(tr("还有 {count} 个标题未列出（--json 可看完整列表）。", lang=lang, count=hidden))}</p>'
        if hidden > 0
        else ""
    )
    return "\n".join(body) + more


def _goals_section(data: ReportData) -> str:
    """目标进度条。超了就往右溢出并标"超出"，但不给颜色奖励、不给对错判断。"""
    if not data.goals:
        return ""
    lang = _lang_of(data.language)
    peak = max((row.target_seconds for row in data.goals), default=0.0) or 1.0
    rows: list[str] = []
    for row in data.goals:
        target_w = row.target_seconds / peak * 100.0
        actual_w = row.actual_seconds / peak * 100.0
        state = (
            escape(tr("超出 {duration}", lang=lang, duration=format_duration(row.over_seconds)))
            if row.over_seconds > 0
            else (
                escape(tr("还差 {duration}", lang=lang, duration=format_duration(row.remaining_seconds)))
                if row.remaining_seconds > 0
                else escape(tr("刚好达成", lang=lang))
            )
        )
        rows.append(
            f'<div class="bar-row">'
            f'<span class="bar-name" title="{escape(row.exe)}">{escape(row.exe)}</span>'
            f'<span class="goal-track">'
            f'<span class="goal-target" style="width:{target_w:.2f}%"></span>'
            f'<span class="goal-fill" style="width:{actual_w:.2f}%"></span>'
            f"</span>"
            f'<span class="bar-value">{escape(format_duration(row.actual_seconds))}'
            f'<span class="bar-share">{escape(tr("目标 {duration}", lang=lang, duration=format_duration(row.target_seconds)))}'
            f" · {escape(format_percent(row.progress))} · {state}</span></span>"
            f"</div>"
        )
    note = (
        f'<p class="legend">{escape(tr("目标来自 config.json 的 goals；只报进度，不打分。", lang=lang))}</p>'
    )
    return "\n".join(rows) + note


CALENDAR_LEVELS = ("#e6edf3", "#b9d0ea", "#7fa8dd", "#4a83d0", "#2f6fd0")


def _calendar_chart(data: ReportData) -> str:
    """日历热力图：按周对齐的一格一天，超过两周的区间用它代替逐日堆叠柱。

    格子按**应用时长**着色 —— 空闲和未记录不涂深，否则休眠一整天会看起来像忙了一整天。
    每格的 `<title>` 里给绝对数值，颜色只负责"哪天多哪天少"。
    """
    lang = _lang_of(data.language)
    cells = data.calendar
    if len(cells) <= 1:
        return ""

    peak = max((cell.app_seconds for cell in cells), default=0.0) or 1.0
    by_day = {cell.day: cell for cell in cells}
    first, last = cells[0].day, cells[-1].day
    # 列按"包含该天的那一周"对齐：第一列从本周一起，最后一列到该天所在的周末。
    import datetime as _dt

    grid_start = first - _dt.timedelta(days=first.weekday())
    grid_end = last + _dt.timedelta(days=6 - last.weekday())
    weeks = ((grid_end - grid_start).days // 7) + 1

    # 格子大小随周数自适应：周数少就画大一点，周数多就缩回来，上限 32px。
    # 不自适应的话，4 周的日历只有 100px 宽，在 800px 的版面里像粒芝麻。
    cell = max(13, min(32, 520 // max(1, weeks) - 2))
    step = cell + 2
    left, top = 34, 18
    width = left + weeks * step + 8
    height = top + 7 * step + 6

    parts = [
        # width/height 写死在标签上 + CSS 里 .calendar 不拉伸：
        # 全局 `svg{width:100%}` 会把这张小图撑满整栏，格子和月份标签会被放大 8 倍。
        f'<svg class="calendar" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{escape(tr("按周排列的每日应用时长热力图", lang=lang))}">',
    ]
    for row, label in ((0, "一"), (2, "三"), (4, "五")):
        parts.append(
            f'<text x="{left - 8}" y="{top + row * step + cell - 3}" font-size="9" '
            f'text-anchor="end" fill="#8a949f">{escape(tr(label, lang=lang))}</text>'
        )

    shown_months: set[tuple[int, int]] = set()
    for offset in range((grid_end - grid_start).days + 1):
        day = grid_start + _dt.timedelta(days=offset)
        if day < first or day > last:
            continue
        week = (day - grid_start).days // 7
        row = day.weekday()
        x = left + week * step
        y = top + row * step
        cell_data = by_day.get(day)
        if cell_data is None:
            continue
        if not cell_data.has_samples:
            fill, level = "#f0f2f5", tr("无记录", lang=lang)
        elif cell_data.app_seconds <= 0:
            fill, level = CALENDAR_LEVELS[0], "0"
        else:
            ratio = cell_data.app_seconds / peak
            index = min(len(CALENDAR_LEVELS) - 1, max(1, int(ratio * len(CALENDAR_LEVELS))))
            fill = CALENDAR_LEVELS[index]
            level = format_duration(cell_data.app_seconds)
        parts.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{fill}">'
            f"<title>{escape(tr('{date} · 应用 {level}', lang=lang, date=day.isoformat(), level=level))}</title></rect>"
        )
        key = (day.year, day.month)
        if row == 0 and key not in shown_months:
            shown_months.add(key)
            parts.append(
                f'<text x="{x}" y="{top - 5}" font-size="9" fill="#8a949f">{_month_label(day.month, lang)}</text>'
            )

    parts.append("</svg>")
    legend = (
        '<p class="legend">'
        f"{escape(tr('日历按周排列，颜色深浅 = 当天应用时长（灰色 = 当天完全没有采样；浅蓝 = 有采样但没用到任何应用）。空闲与未记录不在色阶里 —— 逐日明细表五个桶都还在。', lang=lang))}</p>"
    )
    return "\n".join(parts) + legend


def _daily_section(data: ReportData) -> str:
    """每日趋势：堆叠柱 + （足够长时）日历热力图 + 逐日明细表。单日区间不占版面。

    两张图不互相替代：堆叠柱说清"这天应用/空闲/未记录各占多少"，日历按周对齐、
    负责"哪天忙哪天空白"这个模式。少了任何一张都有一半问题答不上来。
    """
    if len(data.daily) <= 1:
        return ""
    lang = _lang_of(data.language)
    parts: list[str] = []
    if len(data.daily) <= DAILY_HTML_CHART_MAX_DAYS:
        parts.append(_daily_chart(data.daily, lang))
    if len(data.daily) > CALENDAR_HEATMAP_MIN_DAYS:
        parts.append(_calendar_chart(data))
    parts.append(_daily_table(data.daily, lang))
    legend = "".join(
        f'<i style="background:{DAILY_COLORS[kind]}"></i>{escape(tr(label, lang=lang))}'
        for kind, label in DAILY_LEGEND
    )
    parts.append(f'<p class="legend">{legend}</p>')
    return "\n".join(parts)


def _daily_chart(rows: list[DailyRow], lang: str = "zh") -> str:
    """每根柱子是一天，从下往上按 应用 → 空闲 → 锁屏 → 暂停 → 未记录 堆叠。

    高度按"当天被记录到的总时长"归一，所以休眠一整天的那天会明显矮一截 ——
    这正是想要的效果：图自己会说"这天没数据"。
    """
    width, height = 720, 180
    left, bottom = 34, 26
    plot_w = width - left - 8
    plot_h = height - bottom - 10
    slot = plot_w / len(rows)
    peak = max((row.covered for row in rows), default=0.0) or 1.0

    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(tr("每日应用时间堆叠图", lang=lang))}">',
        f'<line x1="{left}" y1="{height - bottom}" x2="{width - 8}" y2="{height - bottom}" stroke="#c3cad2"/>',
    ]
    bar_w = max(3.0, slot - 3.0)
    label_every = max(1, round(len(rows) / 8))
    for index, row in enumerate(rows):
        x = left + index * slot + 1.5
        cursor = height - bottom
        for kind in DAILY_STACK_ORDER:
            seconds = row.kind_seconds.get(kind, 0.0)
            if seconds <= 0:
                continue
            chunk = seconds / peak * plot_h
            cursor -= chunk
            kind_text = kind if lang == "zh" else tr(_KIND_LABELS[kind], lang=lang)
            parts.append(
                f'<rect x="{x:.1f}" y="{cursor:.1f}" width="{bar_w:.1f}" height="{chunk:.1f}" '
                f'fill="{DAILY_COLORS[kind]}"><title>{escape(daily_label(row, lang))} '
                f"{escape(kind_text)} {escape(format_duration(seconds))}</title></rect>"
            )
        if index % label_every == 0 or index == len(rows) - 1:
            parts.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{height - bottom + 14}" font-size="10" '
                f'text-anchor="middle" fill="#8a949f">{escape(row.day.strftime("%m-%d"))}</text>'
            )
    parts.append(
        f'<text x="{left}" y="12" font-size="10" fill="#8a949f">{escape(tr("峰值 {peak}／天", lang=lang, peak=format_duration(peak)))}</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


_KIND_LABELS = {
    KIND_APP: "应用",
    KIND_IDLE: "空闲",
    KIND_GAP: "未记录",
    KIND_LOCKED: "锁屏",
    KIND_PAUSED: "暂停",
}


def _daily_table(rows: list[DailyRow], lang: str = "zh") -> str:
    shown = rows[-DAILY_HTML_TABLE_MAX_DAYS:]
    hidden = len(rows) - len(shown)
    head = (
        f"<tr><th>{escape(tr('日期', lang=lang))}</th><th>{escape(tr('应用', lang=lang))}</th>"
        f"<th>{escape(tr('空闲', lang=lang))}</th><th>{escape(tr('未记录', lang=lang))}</th>"
        f"<th>{escape(tr('锁屏', lang=lang))}</th><th>{escape(tr('暂停', lang=lang))}</th>"
        f"<th>{escape(tr('覆盖率', lang=lang))}</th><th>{escape(tr('头号应用', lang=lang))}</th></tr>"
    )
    body: list[str] = []
    peak_app = max((row.app_seconds for row in shown), default=0.0) or 1.0
    for row in shown:
        top = row.top_app
        top_text = f"{top[0]} {format_duration(top[1])}" if top else "—"
        mini_width = max(1.0, row.app_seconds / peak_app * 100.0)
        kinds = row.kind_seconds
        body.append(
            f"<tr><td>{escape(daily_label(row, lang))}</td>"
            f'<td><span class="daily-mini"><span style="width:{mini_width:.1f}%;'
            f'background:{DAILY_COLORS[KIND_APP]}"></span></span>{escape(format_duration(row.app_seconds))}</td>'
            f"<td>{escape(format_duration(kinds[KIND_IDLE]))}</td>"
            f"<td>{escape(format_duration(kinds[KIND_GAP]))}</td>"
            f"<td>{escape(format_duration(kinds[KIND_LOCKED]))}</td>"
            f"<td>{escape(format_duration(kinds[KIND_PAUSED]))}</td>"
            f"<td>{escape(format_percent(row.coverage))}</td>"
            f"<td>{escape(top_text)}</td></tr>"
        )
    caption = (
        tr("只列最近 {shown} 天，共 {total} 天", lang=lang, shown=len(shown), total=len(rows))
        if hidden > 0
        else tr("{total} 天", lang=lang, total=len(rows))
    )
    return f'<table class="daily-table"><caption class="muted">{escape(caption)}</caption>{head}{"".join(body)}</table>'
