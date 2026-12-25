"""报告层：console / HTML / JSON 三种输出，全部从同一份 ReportData 渲染。

三条纪律：
1. **数字同源**：三种渲染吃同一个对象，测试断言关键数字逐项一致（§20-5）；
2. **自包含**：HTML 零外部资源（无 CDN、无字体、无图片），标题一律转义（§20-6）；
3. **自报可信度**：覆盖率、最大采样间隔、丢弃采样数印在报告头部 —— 账本先说自己有多可信。
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from itertools import pairwise

from timetrace.config import Config
from timetrace.domain import (
    KIND_APP,
    KIND_GAP,
    KIND_IDLE,
    KIND_LOCKED,
    KIND_PAUSED,
    Range,
    Segment,
    Segments,
    bucket_labels,
)
from timetrace.i18n import DEFAULT_LANGUAGE, get_language, normalize_language, tr
from timetrace.segment import app_runs, app_totals, focus_blocks, switch_count
from timetrace.timeutil import (
    epoch_to_iso,
    format_clock,
    format_duration,
    format_local,
    format_percent,
    local_date,
    local_day_bounds,
    local_hour_bounds,
    split_by_local_day,
    split_by_local_hour,
)

CONSOLE_BAR_WIDTH = 22
SPECIAL_KINDS = (KIND_IDLE, KIND_LOCKED, KIND_PAUSED, KIND_GAP)
# 长区间（month/all）的 console 只列最近这么多天：终端不是表格软件，别刷屏。
DAILY_CONSOLE_MAX_DAYS = 31
DAILY_HTML_TABLE_MAX_DAYS = 92
DAILY_HTML_CHART_MAX_DAYS = 62
TITLES_CONSOLE_MAX = 15
STRETCH_CONSOLE_MAX = 15
STRETCH_HTML_MAX = 40
# 日历热力图：超过这个天数就用日历代替逐日堆叠柱 —— 一个月 31 根柱子不如 5 行日历好读，
# 而 2~14 天时"这天应用/空闲/未记录各占多少"更值得看，所以保留堆叠柱。
CALENDAR_HEATMAP_MIN_DAYS = 15
TITLES_HTML_MAX = 60
WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
WEEKDAY_LABELS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _report_language(language: str | None) -> str:
    if language:
        normalized = normalize_language(language)
        if normalized:
            return normalized
    return get_language() or DEFAULT_LANGUAGE


def daily_label(row: DailyRow, language: str | None = None) -> str:
    """`10-06周一`：月-日 + 星期，比 ISO 短，比只有月-日 多一点上下文。"""
    if _report_language(language) == "en":
        return f"{row.day.strftime('%m-%d')} {WEEKDAY_LABELS_EN[row.day.weekday()]}"
    return f"{row.day.strftime('%m-%d')}{WEEKDAY_LABELS[row.day.weekday()]}"


# ------------------------------------------------------------------ 数据结构


@dataclass(slots=True)
class AppRow:
    exe: str
    seconds: float
    share: float
    excluded: bool = False
    label: str = ""
    language: str = "zh"

    def display(self) -> str:
        return self.label or self.exe or tr("（无窗口）", lang=self.language)


@dataclass(slots=True)
class BlockRow:
    exe: str
    start: float
    end: float
    seconds: float

    def window(self) -> str:
        return f"{format_clock(self.start)}–{format_clock(self.end)}"


@dataclass(slots=True)
class HourRow:
    hour: int
    seconds: float
    by_app: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class StretchRow:
    """一段"没离开"的连续时间（中间可以换应用，只要人没走）。

    与专注块是两回事：专注块要求**同一个应用**不切换；这里只关心人在不在。
    超过阈值就报一条 —— 只报事实，不评价。
    """

    start: float
    end: float
    seconds: float
    exes: tuple[str, ...]  # 这一段里出现过的应用，按首次出现顺序

    def window(self) -> str:
        return f"{format_clock(self.start)}–{format_clock(self.end)}"


@dataclass(slots=True)
class TitleRow:
    """一个 (进程, 窗口标题) 组合的时长。按秒算，跟报告其它列同一个口径。"""

    exe: str
    title: str
    seconds: float
    share: float  # 占区间总长
    language: str = "zh"

    @property
    def display(self) -> str:
        if self.title:
            return f"{self.exe}  {self.title}"
        return f"{self.exe}  {tr('（无标题）', lang=self.language)}"


@dataclass(slots=True)
class GoalRow:
    # 一个目标的进度。只报数，不打分 —— 超了也没奖励，差了也不批评。
    exe: str
    target_seconds: float
    actual_seconds: float

    @property
    def progress(self) -> float:
        return (self.actual_seconds / self.target_seconds) if self.target_seconds else 0.0

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.target_seconds - self.actual_seconds)

    @property
    def over_seconds(self) -> float:
        return max(0.0, self.actual_seconds - self.target_seconds)


@dataclass(slots=True)
class CalendarCell:
    """日历热力图的一格：一天，按**应用时长**着色。

    只用应用时长当色阶 —— 空闲和未记录是"没在用"，把它们也涂深会让
    休眠一整天看起来像忙了一整天。逐日明细表里五个桶都还在。
    """

    day: date
    app_seconds: float
    has_samples: bool  # 当天有没有采样（没有 = 真的一点记录都没有）


@dataclass(slots=True)
class DailyRow:
    """一天的账。`span` 是日历上的应有长度，`covered` 是真的被采样覆盖的部分。"""

    day: date
    span: float
    covered: float = 0.0
    totals: dict[str, float] = field(default_factory=dict)
    by_app: dict[str, float] = field(default_factory=dict)
    switches: int = 0
    # 不进排名的应用单独汇总（目前只有被排除的段）：用于「头号应用」，
    # 而 by_app 仍是当天全部应用时间（时间照常入账，守恒不变）。
    ranked_by_app: dict[str, float] | None = None

    @property
    def coverage(self) -> float:
        """按 §10 只算被采样的部分；「未记录」是 gap，不算覆盖。"""
        return ((self.covered - self.totals.get(KIND_GAP, 0.0)) / self.span) if self.span else 0.0

    @property
    def app_seconds(self) -> float:
        return self.totals.get(KIND_APP, 0.0)

    @property
    def kind_seconds(self) -> dict[str, float]:
        """所有出现过的桶（应用 + 专用桶），报告里逐日列出，不漏任何一秒。"""
        out = {KIND_APP: self.app_seconds}
        for kind in SPECIAL_KINDS:
            out[kind] = self.totals.get(kind, 0.0)
        return out

    @property
    def top_app(self) -> tuple[str, float] | None:
        source = self.ranked_by_app if self.ranked_by_app is not None else self.by_app
        if not source:
            return None
        name, seconds = max(source.items(), key=lambda item: (item[1], item[0]))
        return (name, seconds) if seconds > 0 else None


@dataclass(slots=True)
class ReportData:
    generated_at: float
    range_label: str
    range_start: float
    range_end: float
    range_seconds: float
    totals: dict[str, float]
    coverage: float
    covered_seconds: float
    apps: list[AppRow]
    focus: list[BlockRow]
    hourly: list[HourRow]
    switches: int
    quality: dict[str, float]
    notes: list[str] = field(default_factory=list)
    interval: float = 5.0
    focus_min: float = 10.0
    # 放最后并给默认值：这两个是后加的字段，别让它们破坏既有的位置构造调用。
    daily: list[DailyRow] = field(default_factory=list)
    goals: list[GoalRow] = field(default_factory=list)
    stretch_minutes: float = 0.0
    # 只有 --titles 才填：标题可能有几千条，默认塞进 JSON 会把报告撑爆。
    titles: list[TitleRow] = field(default_factory=list)
    # 只有配了 max_stretch_minutes 才非空 —— 规则不配就不出现。
    stretches: list[StretchRow] = field(default_factory=list)
    calendar: list[CalendarCell] = field(default_factory=list)
    # 这份报告用哪种界面语言渲染（zh / en）；三态输出都读它。
    language: str = "zh"

    @property
    def top_app(self) -> AppRow | None:
        ranked = [row for row in self.apps if not row.excluded]
        return ranked[0] if ranked else None

    def to_dict(self) -> dict[str, object]:
        """JSON 是公开接口，所以字段名显式写出来，别用 asdict 顺带把内部名字漏出去。"""
        return {
            "generated_at": epoch_to_iso(self.generated_at),
            "range": {
                "label": self.range_label,
                "start": epoch_to_iso(self.range_start),
                "end": epoch_to_iso(self.range_end),
                "seconds": round(self.range_seconds, 3),
            },
            "coverage": round(self.coverage, 6),
            "covered_seconds": round(self.covered_seconds, 3),
            "totals": {kind: round(seconds, 3) for kind, seconds in self.totals.items()},
            "apps": [
                {
                    "exe": row.exe,
                    "label": row.label,
                    "display": row.display(),
                    "seconds": round(row.seconds, 3),
                    "share": round(row.share, 6),
                    "excluded": row.excluded,
                }
                for row in self.apps
            ],
            "focus_blocks": [
                {
                    "exe": block.exe,
                    "start": epoch_to_iso(block.start),
                    "end": epoch_to_iso(block.end),
                    "seconds": round(block.seconds, 3),
                }
                for block in self.focus
            ],
            "hourly": [
                {
                    "hour": row.hour,
                    "seconds": round(row.seconds, 3),
                    "by_app": {name: round(seconds, 3) for name, seconds in row.by_app.items()},
                }
                for row in self.hourly
            ],
            "daily": [
                {
                    "day": row.day.isoformat(),
                    "span": round(row.span, 3),
                    "covered": round(row.covered, 3),
                    "coverage": round(row.coverage, 6),
                    "totals": {kind: round(seconds, 3) for kind, seconds in row.kind_seconds.items()},
                    "apps": [
                        {"exe": exe, "seconds": round(seconds, 3)}
                        for exe, seconds in sorted(row.by_app.items(), key=lambda item: (-item[1], item[0]))
                    ],
                    "switches": row.switches,
                }
                for row in self.daily
            ],
            "goals": [
                {
                    "exe": row.exe,
                    "target_seconds": round(row.target_seconds, 3),
                    "actual_seconds": round(row.actual_seconds, 3),
                    "progress": round(row.progress, 6),
                    "remaining_seconds": round(row.remaining_seconds, 3),
                    "over_seconds": round(row.over_seconds, 3),
                }
                for row in self.goals
            ],
            "titles": [
                {
                    "exe": row.exe,
                    "title": row.title,
                    "seconds": round(row.seconds, 3),
                    "share": round(row.share, 6),
                }
                for row in self.titles
            ],
            "calendar": [
                {
                    "day": cell.day.isoformat(),
                    "app_seconds": round(cell.app_seconds, 3),
                    "has_samples": cell.has_samples,
                }
                for cell in self.calendar
            ],
            "stretches": [
                {
                    "start": epoch_to_iso(row.start),
                    "end": epoch_to_iso(row.end),
                    "seconds": round(row.seconds, 3),
                    "apps": list(row.exes),
                }
                for row in self.stretches
            ],
            "switches": self.switches,
            "quality": {key: round(value, 3) for key, value in self.quality.items()},
            "notes": list(self.notes),
            "interval": self.interval,
            "focus_min": self.focus_min,
        }


# ------------------------------------------------------------------ 构造


def clip_segments(segments: list[Segment], start: float, end: float) -> list[Segment]:
    """把段裁到报告区间；完全在区间外的直接丢掉。"""
    out = []
    for segment in segments:
        if segment.start >= start and segment.end <= end:
            # 整段都在区间内：直接复用。dataclasses.replace 每次都要重建对象，
            # 51.8 万段各来一次就是秒级开销 —— 这是 30 天报告最热的一条路径。
            out.append(segment)
            continue
        left, right = max(segment.start, start), min(segment.end, end)
        if right <= left:
            continue
        out.append(replace(segment, start=left, end=right))
    return out


def fill_uncovered_as_gap(segments: list[Segment], start: float, end: float) -> list[Segment]:
    """把区间内"没有任何段"的时间补成 gap —— 账本守恒的最后一块拼图。

    §10 写得很清楚：早于首条采样、晚于末条采样的时间计入 `未记录`。少了这一步，
    `report --range month` 只跑了三天时，剩下 27 天会凭空消失 —— 所有桶加起来不到
    区间总长，"每一项加起来必须等于区间总长"这句承诺就成了空话。
    """
    if end <= start:
        return segments
    ordered = sorted(segments, key=lambda item: item.start)
    filled: list[Segment] = []
    cursor = start
    for segment in ordered:
        left, right = max(segment.start, start), min(segment.end, end)
        if right <= left:
            continue
        if left > cursor + 1e-9:
            filled.append(Segment(start=cursor, end=left, kind=KIND_GAP))
        if abs(left - segment.start) < 1e-9 and abs(right - segment.end) < 1e-9:
            filled.append(segment)  # 没被裁剪，复用即可（同 clip_segments）
        else:
            filled.append(replace(segment, start=left, end=right))
        cursor = max(cursor, right)
    if cursor < end - 1e-9:
        filled.append(Segment(start=cursor, end=end, kind=KIND_GAP))
    return filled


def resolve_bounds(rng: Range, segments: Segments, *, now: float) -> tuple[float, float]:
    """开区间（`all` 或 `..B`）的边界只能靠数据解决：起点取第一条采样。"""
    if rng.start is not None:
        start = rng.start
    elif segments.first_ts is not None:
        start = segments.first_ts
    else:
        start = now
    if rng.end is not None:
        end = rng.end
    elif segments.segments:
        # 末条采样通过 `interval` 覆盖到段尾：开区间的终点要算上这段，
        # 否则 `--range all` 会丢掉最后一个采样间隔（以前用 last_ts + 1.0）。
        end = segments.segments[-1].end
    elif segments.last_ts is not None:
        end = segments.last_ts + 1.0
    else:
        end = now
    if end <= start:
        end = start
    return start, end


def build_report(
    segments: Segments,
    *,
    rng: Range,
    config: Config,
    now: float,
    generated_at: float | None = None,
    include_titles: bool = False,
) -> ReportData:
    start, end = resolve_bounds(rng, segments, now=now)
    lang = _report_language(config.language)
    clipped = clip_segments(segments.segments, start, end)
    # 先补洞再统计：区间里没被任何段覆盖的时间必须落进「未记录」，否则账本不守恒。
    accounted = fill_uncovered_as_gap(clipped, start, end)
    span = max(0.0, end - start)
    # app_runs 是最贵的一趟线性扫描（把连续同应用的段串起来），focus_blocks /
    # switch_count / 每日切换数都要用它 —— 算一次往下传，别每处各扫一遍。
    runs = app_runs(accounted)

    totals: dict[str, float] = {KIND_APP: 0.0}
    for kind in SPECIAL_KINDS:
        totals[kind] = 0.0
    for segment in accounted:
        totals[segment.kind] = totals.get(segment.kind, 0.0) + segment.duration
    # 覆盖率按 §10：只算真的被采样到的部分（应用 + 空闲 + 锁屏 + 暂停）。
    # 「未记录」是 gap，它恰恰证明那段**没有**被覆盖，把它算进分子会让休眠一整天的
    # 报告显示 100% 覆盖 —— 那正是这个工具最不该犯的谎。
    covered = sum(seconds for kind, seconds in totals.items() if kind != KIND_GAP)

    per_app = app_totals(accounted)
    # 排除标记是按**段**打上的（--exclude 按进程名、tracker 自己按 PID）。
    # 同一个 exe 可能既有被排除的段（tracker 的 python.exe）又有正常段（用户自己的
    # python.exe）—— 以前只要任一被排除段就整列标 excluded，用户的时间跟着被移出排名。
    included_app: dict[str, float] = {}
    excluded_app: dict[str, float] = {}
    for segment in accounted:
        if segment.kind != KIND_APP:
            continue
        bucket = excluded_app if segment.excluded else included_app
        bucket[segment.exe] = bucket.get(segment.exe, 0.0) + segment.duration
    # 占比一律以"区间总长"为分母：应用行与专用桶（空闲/未记录/锁屏/暂停）口径一致，
    # 所有行加起来正好等于 100%（账本守恒），而覆盖率只数其中"真的记到了"的那部分。
    apps = [
        AppRow(
            exe=exe,
            seconds=seconds,
            share=(seconds / span) if span else 0.0,
            excluded=False,
            language=lang,
        )
        for exe, seconds in included_app.items()
    ]
    apps += [
        AppRow(
            exe=exe,
            seconds=seconds,
            share=(seconds / span) if span else 0.0,
            excluded=True,
            language=lang,
        )
        for exe, seconds in excluded_app.items()
    ]
    apps.sort(key=lambda row: (-row.seconds, row.exe, row.excluded))
    for kind, label in bucket_labels(lang).items():
        seconds = totals.get(kind, 0.0)
        if seconds <= 0:
            continue
        share = (seconds / span) if span else 0.0
        apps.append(
            AppRow(
                exe=kind,
                seconds=seconds,
                share=share,
                label=label,
                excluded=True,
                language=lang,
            )
        )

    blocks = [
        BlockRow(exe=block.exe, start=block.start, end=block.end, seconds=block.duration)
        for block in focus_blocks(accounted, focus_min=config.focus_min, runs=runs)
    ]
    blocks.sort(key=lambda row: -row.seconds)

    hourly = _hourly(accounted)
    goals = _goals(per_app, config)
    titles = _titles(accounted, span, language=lang) if include_titles else []
    stretches = _stretches(accounted, config)
    daily = _daily(accounted, start, end, runs=runs)
    calendar = _calendar(daily)

    quality = {
        "sample_count": float(segments.sample_count),
        "max_interval": segments.max_interval,
        "median_interval": segments.median_interval,
        "discarded": float(segments.discarded),
        "errors": float(segments.error_count),
    }
    notes = _notes(span, covered, quality, config, language=lang)

    return ReportData(
        generated_at=generated_at if generated_at is not None else now,
        range_label=rng.label,
        range_start=start,
        range_end=end,
        range_seconds=span,
        totals=totals,
        coverage=(covered / span) if span else 0.0,
        covered_seconds=covered,
        apps=apps,
        focus=blocks,
        hourly=hourly,
        daily=daily,
        goals=goals,
        stretch_minutes=config.max_stretch_minutes,
        titles=titles,
        stretches=stretches,
        calendar=calendar,
        switches=switch_count(accounted, runs=runs),
        quality=quality,
        notes=notes,
        interval=config.interval,
        focus_min=config.focus_min,
        language=lang,
    )


def _hourly(segments: list[Segment]) -> list[HourRow]:
    buckets: dict[int, dict[str, float]] = {hour: {} for hour in range(24)}
    # 段是按时间排好的，所以上一段所在的小时大概率就是这一段的 ——
    # 缓存住边界就不用每段都去查一次 localtime（51.8 万段时这是笔真开销）。
    cache_start = cache_end = -1.0
    cache_hour = 0
    for segment in segments:
        if segment.kind != KIND_APP:
            continue
        begin, finish = segment.start, segment.end
        if cache_start <= begin and finish <= cache_end:
            bucket = buckets[cache_hour]
            bucket[segment.exe] = bucket.get(segment.exe, 0.0) + (finish - begin)
            continue
        for hour, seconds in split_by_local_hour(begin, finish):
            bucket = buckets.setdefault(hour, {})
            bucket[segment.exe] = bucket.get(segment.exe, 0.0) + seconds
        cache_start, cache_end, cache_hour = local_hour_bounds(finish - 1e-6)
    return [
        HourRow(hour=hour, seconds=sum(buckets[hour].values()), by_app=buckets[hour]) for hour in range(24)
    ]


def _calendar(daily: list[DailyRow]) -> list[CalendarCell]:
    """把逐日明细压成热力图要用的一格一天。

    `has_samples` 不能用 `covered > 0` 判 —— 报告会把区间里没段的时间补成 gap，
    于是每天都"有覆盖"，休眠一整天的格子就永远分不出来了。这里只认
    **非 gap 的桶**：当天只要有一个真采样产生的段，就算有记录。
    """
    return [
        CalendarCell(
            day=row.day,
            app_seconds=row.app_seconds,
            has_samples=(row.covered - row.totals.get(KIND_GAP, 0.0)) > 0,
        )
        for row in daily
    ]


def _stretches(segments: list[Segment], config: Config) -> list[StretchRow]:
    """找出所有"连续没离开"且超过阈值的时段。

    「没离开」= kind 是 app。空闲、锁屏、暂停、未记录都算离开了 —— 换应用不算。
    没配 `max_stretch_minutes`（<=0）就直接返回，绝不替用户决定什么算太久。
    """
    threshold = config.max_stretch_minutes * 60.0
    if threshold <= 0:
        return []
    rows: list[StretchRow] = []
    # 用「当前这一段」的三元组来推进，避免 start/end 一个有值一个 None 的中间态。
    current: tuple[float, float, list[str]] | None = None

    def flush() -> None:
        nonlocal current
        if current is not None:
            rows.append(_stretch_row(current[0], current[1], current[2]))
            current = None

    for segment in segments:
        if segment.kind != KIND_APP:
            flush()
            continue
        if current is None:
            current = (segment.start, segment.end, [])
        elif abs(segment.start - current[1]) > 1e-9:
            # 中间有空洞（不连续）：上一段到此为止
            flush()
            current = (segment.start, segment.end, [])
        else:
            current = (current[0], segment.end, current[2])
        if segment.exe and segment.exe not in current[2]:
            current[2].append(segment.exe)
    flush()
    long_enough = [row for row in rows if row.seconds >= threshold]
    # 报最长的在前；同长度按开始时间，保证同一份数据每次顺序一致。
    long_enough.sort(key=lambda row: (-row.seconds, row.start))
    return long_enough


def _stretch_row(start: float, end: float, exes: list[str]) -> StretchRow:
    return StretchRow(start=start, end=end, seconds=max(0.0, end - start), exes=tuple(exes))


def _titles(segments: list[Segment], span: float, *, language: str = "zh") -> list[TitleRow]:
    """按 (exe, title) 聚合应用时长。

    这条以前只在 console 里有，而且是**数采样条数** —— 跟报告其它列（秒）不是一个口径，
    JSON/HTML 里干脆没有，"三种输出数字同源"就成了半句话。现在统一按时长算、三态共用。
    """
    buckets: dict[tuple[str, str], float] = {}
    for segment in segments:
        if segment.kind != KIND_APP:
            continue
        key = (segment.exe, segment.title)
        buckets[key] = buckets.get(key, 0.0) + segment.duration
    rows = [
        TitleRow(
            exe=exe,
            title=title,
            seconds=seconds,
            share=(seconds / span) if span else 0.0,
            language=language,
        )
        for (exe, title), seconds in buckets.items()
    ]
    rows.sort(key=lambda row: (-row.seconds, row.exe, row.title))
    return rows


def _goals(per_app: dict[str, float], config: Config) -> list[GoalRow]:
    # 把配置里的目标对着这一区间的实际应用时长比一比。
    # 只有配了 goals 才有这一节 —— 没配就不出现，绝不替用户发明目标。
    rows = [
        GoalRow(exe=exe, target_seconds=hours * 3600.0, actual_seconds=per_app.get(exe, 0.0))
        for exe, hours in config.goals
    ]
    # 排序：进度高的在前，同为 0 时按进程名 —— 同一份数据每次顺序一致。
    rows.sort(key=lambda row: (-row.progress, row.exe))
    return rows


def _daily(
    segments: list[Segment],
    start: float,
    end: float,
    *,
    runs: list[Segment] | None = None,
) -> list[DailyRow]:
    """逐日分账：每个桶、每个应用、每次切换都落到它真正发生的那一天。

    跨午夜的段按本地自然日切开（`split_by_local_day`），所以"23:50 挂到 00:10"会一半记在
    昨天、一半记在今天 —— 与每小时直方图同一套口径。
    """
    rows: dict[date, DailyRow] = {
        day: DailyRow(day=day, span=span, ranked_by_app={}) for day, span in split_by_local_day(start, end)
    }
    # 同 _hourly：缓存"当前这一天"的边界，绝大多数段整段落在里面，一次比较就够。
    cache_start = cache_end = -1.0
    cache_day: date | None = None

    def book(day: date, seconds: float, segment: Segment) -> None:
        row = rows.get(day)
        if row is None:
            # 段落在区间内但日历桶没建出来（理论上只有 0 长度区间），补上而不是丢账。
            row = rows.setdefault(day, DailyRow(day=day, span=0.0, ranked_by_app={}))
        row.covered += seconds
        row.totals[segment.kind] = row.totals.get(segment.kind, 0.0) + seconds
        if segment.kind == KIND_APP and segment.exe:
            row.by_app[segment.exe] = row.by_app.get(segment.exe, 0.0) + seconds
            if not segment.excluded:
                if row.ranked_by_app is None:
                    row.ranked_by_app = {}
                row.ranked_by_app[segment.exe] = row.ranked_by_app.get(segment.exe, 0.0) + seconds

    for segment in segments:
        # 跨午夜的段必须真的切开：23:50→00:05 的 15 分钟里，前 10 分钟属于昨天。
        begin, finish = segment.start, segment.end
        if cache_day is not None and cache_start <= begin and finish <= cache_end:
            book(cache_day, finish - begin, segment)
            continue
        for day, seconds in split_by_local_day(begin, finish):
            book(day, seconds, segment)
        cache_start, cache_end, cache_day = local_day_bounds(finish - 1e-6)
    # 切换次数与 `switch_count` 同一口径：按"应用运行段"（app_runs）算，
    # 中间隔着断档也算一次切换 —— 否则逐日之和会和报告头部的总数对不上。
    effective = app_runs(segments) if runs is None else runs
    for previous, current in pairwise(effective):
        if previous.exe == current.exe:
            continue
        row = rows.get(local_date(current.start))
        if row is not None:
            row.switches += 1
    return [rows[day] for day in sorted(rows)]


def _notes(
    span: float,
    covered: float,
    quality: dict[str, float],
    config: Config,
    *,
    language: str | None = None,
) -> list[str]:
    def t(source: str, **kwargs: object) -> str:
        return tr(source, lang=language, **kwargs)

    notes: list[str] = []
    if span <= 0:
        notes.append(t("这个区间是空的（没有可报告的时间）"))
        return notes
    if covered <= 0:
        notes.append(t("区间内没有任何采样：timetrace 可能没在跑（试 `timetrace track` 或检查 autostart）"))
        return notes
    coverage = covered / span
    if coverage < 0.5:
        notes.append(
            t(
                "覆盖率只有 {coverage}：区间内大部分时间没有记录，先确认 tracker 一直在跑，再相信下面的数字",
                coverage=format_percent(coverage),
            )
        )
    if quality["max_interval"] > config.gap_limit:
        over = format_duration(config.gap_limit)
        notes.append(
            t(
                "最大采样间隔 {interval}（超过 {over} 算断档）：这段被记成「未记录」，没有摊给任何应用",
                interval=format_duration(quality["max_interval"]),
                over=over,
            )
        )
    if quality["errors"] > 0:
        notes.append(t("有 {count} 条采样出错（拿不到前台窗口），已单独计数", count=int(quality["errors"])))
    if quality["discarded"] > 0:
        notes.append(t("丢弃了 {count} 条时间倒退的异常采样（NTP 校时？）", count=int(quality["discarded"])))
    return notes


# ------------------------------------------------------------------ console


def display_width(text: str) -> int:
    """终端里的显示宽度：CJK 与全角符号占两列，其它占一列。"""
    return sum(2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in text)


def pad(text: str, width: int, *, align: str = "left") -> str:
    filling = max(0, width - display_width(text))
    if align == "right":
        return " " * filling + text
    return text + " " * filling


def render_console(data: ReportData) -> str:
    lang = _report_language(data.language)

    def t(source: str, **kwargs: object) -> str:
        return tr(source, lang=lang, **kwargs)

    lines: list[str] = []
    header = t(
        "timetrace · {label}  覆盖率 {coverage}  最大采样间隔 {interval}  切换 {switches} 次",
        label=data.range_label,
        coverage=format_percent(data.coverage),
        interval=format_duration(data.quality["max_interval"]),
        switches=data.switches,
    )
    lines.append(header)
    lines.append(
        t(
            "区间 {start} → {end}",
            start=format_local(data.range_start),
            end=format_local(data.range_end),
        )
    )
    lines.append("")

    width = max([display_width(row.display()) for row in data.apps] + [18])
    header_cells = f"{pad(t('时长'), 9, align='right')}  {pad(t('占区间'), 8, align='right')}"
    lines.append(f"  {pad(t('应用'), width)}  {header_cells}  {t('最长专注块')}")
    longest: dict[str, BlockRow] = {}
    for block in data.focus:
        longest.setdefault(block.exe, block)
    excluded_rows = [row for row in data.apps if row.label == "" and row.excluded]
    for row in data.apps:
        if row.excluded and row.label == "":
            continue  # 被排除的进程不进排名表，稍后单独列（§9.8）
        block = longest.get(row.exe)
        block_text = (
            t("{duration}（{window}）", duration=format_duration(block.seconds), window=block.window())
            if block
            else "—"
        )
        lines.append(
            f"  {pad(row.display(), width)}  {pad(format_duration(row.seconds), 9, align='right')}"
            f"  {pad(format_percent(row.share), 8, align='right')}  {block_text}"
        )

    if excluded_rows:
        lines.append("")
        lines.append(t("  被排除的进程（--exclude / tracker 自己，不计入上面的排名）"))
        for row in excluded_rows:
            lines.append(
                f"  {pad(row.display(), width)}  {pad(format_duration(row.seconds), 9, align='right')}"
                f"  {pad(format_percent(row.share), 8, align='right')}"
            )

    if data.stretches:
        lines.append("")
        threshold = format_duration(data.stretch_minutes * 60)
        lines.append(
            t(
                "  提醒（连续没离开 ≥ {threshold}，共 {count} 段）",
                threshold=threshold,
                count=len(data.stretches),
            )
        )
        for row in data.stretches[:STRETCH_CONSOLE_MAX]:
            joined = " + ".join(row.exes) or "—"
            lines.append(
                f"  {pad(row.window(), 14)}  {pad(format_duration(row.seconds), 9, align='right')}  {joined}"
            )
        hidden = len(data.stretches) - STRETCH_CONSOLE_MAX
        if hidden > 0:
            lines.append(t("  …… 还有 {count} 段，用 --json 看完整列表", count=hidden))
        lines.append(t("  （只报事实：工具不知道这段时间你是在干活还是在发呆）"))

    if data.titles:
        lines.append("")
        lines.append(t("  按窗口标题"))
        for row in data.titles[:TITLES_CONSOLE_MAX]:
            lines.append(
                f"  {pad(format_duration(row.seconds), 9, align='right')}  "
                f"{pad(format_percent(row.share), 7, align='right')}  {row.display[:88]}"
            )
        hidden = len(data.titles) - TITLES_CONSOLE_MAX
        if hidden > 0:
            lines.append(t("  …… 还有 {count} 个标题，用 --html 或 --json 看完整列表", count=hidden))

    if data.goals:
        lines.append("")
        lines.append(t("  目标对比（区间：{label}）", label=data.range_label))
        for row in data.goals:
            if row.over_seconds > 0:
                state = t("超出 {duration}", duration=format_duration(row.over_seconds))
            elif row.remaining_seconds > 0:
                state = t("还差 {duration}", duration=format_duration(row.remaining_seconds))
            else:
                state = t("刚好达成")
            lines.append(
                t(
                    "  {exe}  目标 {target}  实际 {actual}  进度 {progress}  {state}",
                    exe=pad(row.exe, 18),
                    target=pad(format_duration(row.target_seconds), 9, align="right"),
                    actual=pad(format_duration(row.actual_seconds), 9, align="right"),
                    progress=pad(format_percent(row.progress), 7, align="right"),
                    state=state,
                )
            )
        lines.append(t("  （只报进度，不打分：工具不知道这些时间用得好不好）"))

    if len(data.daily) > 1:
        lines.append("")
        hidden = len(data.daily) - DAILY_CONSOLE_MAX_DAYS
        suffix = (
            t(
                "（只列最近 {max_days} 天，共 {total} 天）",
                max_days=DAILY_CONSOLE_MAX_DAYS,
                total=len(data.daily),
            )
            if hidden > 0
            else ""
        )
        lines.append(t("  每日明细{suffix}", suffix=suffix))
        lines.append(
            "  "
            + "  ".join(
                [
                    pad(t("日期"), 9),
                    pad(t("应用"), 8, align="right"),
                    pad(t("空闲"), 8, align="right"),
                    pad(t("未记录"), 8, align="right"),
                    pad(t("锁屏"), 7, align="right"),
                    pad(t("暂停"), 7, align="right"),
                    pad(t("覆盖率"), 8, align="right"),
                    t("头号应用"),
                ]
            )
        )
        for row in data.daily[-DAILY_CONSOLE_MAX_DAYS:]:
            top = row.top_app
            top_text = f"{top[0]} {format_duration(top[1])}" if top else "—"
            kinds = row.kind_seconds
            lines.append(
                f"  {pad(daily_label(row, lang), 9)}"
                f"  {pad(format_duration(row.app_seconds), 8, align='right')}"
                f"  {pad(format_duration(kinds[KIND_IDLE]), 8, align='right')}"
                f"  {pad(format_duration(kinds[KIND_GAP]), 8, align='right')}"
                f"  {pad(format_duration(kinds[KIND_LOCKED]), 7, align='right')}"
                f"  {pad(format_duration(kinds[KIND_PAUSED]), 7, align='right')}"
                f"  {pad(format_percent(row.coverage), 8, align='right')}  {top_text}"
            )

    lines.append("")
    lines.append(t("  每小时在用什么"))
    peak = max((row.seconds for row in data.hourly), default=0.0)
    for row in data.hourly:
        if row.seconds <= 0:
            continue
        filled = round(row.seconds / peak * CONSOLE_BAR_WIDTH) if peak else 0
        names = sorted(row.by_app.items(), key=lambda item: -item[1])[:3]
        summary = " + ".join(name for name, _ in names if name)
        lines.append(f"  {row.hour:02d} {'█' * max(1, filled)} {summary}")

    if data.notes:
        lines.append("")
        for note in data.notes:
            lines.append(f"  ! {note}")

    lines.append("")
    lines.append(
        t(
            "  采样 {samples} 条（中位间隔 {median}、异常 {errors}、丢弃 {discarded}）",
            samples=int(data.quality["sample_count"]),
            median=format_duration(data.quality["median_interval"]),
            errors=int(data.quality["errors"]),
            discarded=int(data.quality["discarded"]),
        )
    )
    return "\n".join(lines)


# ------------------------------------------------------------------ JSON


def render_json(data: ReportData) -> str:
    return json.dumps(data.to_dict(), ensure_ascii=False, indent=2)
