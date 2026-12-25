"""中英双语界面：默认中文逐字不变，英文模式覆盖 CLI / 配置 / 报告 / 桌面 / 托盘。"""

from __future__ import annotations

import ast
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

from builders import at, sample
from timetrace.cli import _effective_config, build_parser, launcher_lines, main
from timetrace.config import Config, from_dict, from_env
from timetrace.desktop import control_texts, initial_language, save_language_preference
from timetrace.domain import KIND_GAP, KIND_IDLE, KIND_LOCKED, KIND_PAUSED, Pause, Range
from timetrace.domain import bucket_labels as domain_bucket_labels
from timetrace.errors import EXIT_OK, EXIT_RUNTIME, EXIT_USAGE, LockBusy, StoreError, UsageError
from timetrace.html_template import render_html
from timetrace.i18n import EN, get_language, normalize_language, set_language, tr
from timetrace.paths import Paths
from timetrace.report import (
    AppRow,
    ReportData,
    TitleRow,
    _notes,
    build_report,
    render_console,
    render_json,
)
from timetrace.sampler import RunSummary
from timetrace.segment import build_segments
from timetrace.store import InstanceLock, LockHolder, Store
from timetrace.timeutil import describe_range, parse_range
from timetrace.tray import MENU_LABELS, menu_labels, platform_supported, tray_tip

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "timetrace"
CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")


def _no_cjk(name: str, text: str) -> None:
    found = sorted(set(CJK.findall(text)))
    assert not found, f"{name} 里漏了未翻译的中文：{found}"


# ------------------------------------------------------------------ 基础翻译


def test_默认中文且语言归一():
    assert get_language() == "zh"
    assert normalize_language("EN") == "en"
    assert normalize_language("zh-CN") == "zh"
    assert normalize_language("fr") == ""
    assert tr("今天") == "今天"
    assert tr("采样间隔不能小于 {minimum} 秒", minimum="1") == "采样间隔不能小于 1 秒"


def test_切到英文后_tr_查表替换():
    set_language("en")
    assert get_language() == "en"
    assert tr("今天") == "today"
    assert "Sampling interval" in tr("采样间隔不能小于 {minimum} 秒", minimum="1")
    assert tr('形如 {"code.exe": 20}') == 'e.g. {"code.exe": 20}'
    with pytest.raises(ValueError):
        set_language("fr")


def test_翻译表覆盖源码里所有静态键且译文不含中文():
    missing: list[str] = []
    for path in sorted(SRC.glob("*.py")):
        if path.name == "i18n.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in {"tr", "t"}:
                continue
            if (
                node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and node.args[0].value not in EN
            ):
                missing.append(f"{path.name}:{node.lineno} {node.args[0].value!r}")
    assert not missing, "英文翻译表缺键：" + "；".join(missing)
    bad_values = [key for key, value in EN.items() if CJK.search(value)]
    assert not bad_values, f"英文译文里混进了中文：{bad_values}"
    assert "可用取值：today | yesterday | week | month | all | YYYY-MM-DD | YYYY-MM-DD..YYYY-MM-DD" in EN


# ------------------------------------------------------------------ 错误 / 配置


def test_错误字符串在英文下用半角括号():
    set_language("en")
    assert str(UsageError("bad", hint="try this")) == "bad (try this)"
    assert str(UsageError("bad")) == "bad"


def test_config_language_解析与校验(tmp_path: Path):
    config, warnings = from_dict({"language": "EN", "interval": 7}, source="test")
    assert config.language == "en"
    assert config.interval == 7.0
    assert warnings == []
    config.validate()
    assert config.to_dict()["language"] == "en"
    again, _ = from_dict(config.to_dict(), source="roundtrip")
    assert again.language == "en"

    set_language("en")
    with pytest.raises(UsageError, match="language must be zh or en"):
        from_dict({"language": "fr"}, source="test")
    with pytest.raises(UsageError, match="must be a string"):
        from_dict({"language": 1}, source="test")
    with pytest.raises(UsageError, match="language must be zh or en"):
        Config(language="fr").validate()
    with pytest.raises(UsageError, match="Sampling interval"):
        Config(language="en", interval=0.1).validate()
    # Config 自带 en 时，即使进程当前是中文，校验错误也按它自己的语言报
    set_language("zh")
    with pytest.raises(UsageError, match="Sampling interval"):
        Config(language="en", interval=0.1).validate()
    with pytest.raises(UsageError, match="采样间隔"):
        Config(language="zh", interval=0.1).validate()


def test_config_环境变量_TIMETRACE_LANG():
    config, warnings = from_env(Config(), {"TIMETRACE_LANG": "en"})
    assert config.language == "en"
    assert config.sources == ("环境变量",)
    assert warnings == []
    base = Config(sources=("内置默认",))
    same, _ = from_env(base, {"TIMETRACE_LANG": "  "})
    assert same is base, "空环境变量应视作没设"
    set_language("en")
    with pytest.raises(UsageError, match="TIMETRACE_LANG must be zh or en"):
        from_env(Config(), {"TIMETRACE_LANG": "fr"})


def test_语言优先级_命令行高于环境变量高于配置(tmp_path: Path, monkeypatch, capsys):
    home = tmp_path / "h"
    home.mkdir()
    (home / "config.json").write_text('{"language": "en"}', encoding="utf-8")
    paths = Paths.resolve(home)

    # 只有配置文件说英文
    args = build_parser().parse_args(["status", "--home", str(home)])
    assert _effective_config(args, paths).language == "en"
    assert main(["status", "--home", str(home)]) == EXIT_OK
    assert "Data directory" in capsys.readouterr().out

    # 环境变量压过配置文件
    monkeypatch.setenv("TIMETRACE_LANG", "zh")
    args = build_parser().parse_args(["status", "--home", str(home)])
    assert _effective_config(args, paths).language == "zh"
    assert main(["status", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "数据目录" in out and "Data directory" not in out

    # 命令行压过环境变量
    args = build_parser().parse_args(["status", "--lang", "en", "--home", str(home)])
    config = _effective_config(args, paths)
    assert config.language == "en"
    assert config.sources[-1] == "命令行"
    assert main(["status", "--lang", "en", "--home", str(home)]) == EXIT_OK
    assert "Data directory" in capsys.readouterr().out


def test_没有配置时默认中文(tmp_path: Path, capsys):
    home = tmp_path / "h"
    assert main(["status", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "数据目录" in out and "（还不存在）" in out


def test_所有子命令都接受_lang():
    parser = build_parser()
    sub = next(action for action in parser._subparsers._group_actions)
    for name, command_parser in sub.choices.items():
        options = {option for action in command_parser._actions for option in action.option_strings}
        assert "--lang" in options, f"{name} 不接受 --lang"
    top_options = {option for action in parser._actions for option in action.option_strings}
    assert "--lang" in top_options
    # 顶层 --lang 放在子命令前后都生效
    before = parser.parse_args(["--lang", "en", "status"])
    after = parser.parse_args(["status", "--lang", "en"])
    assert getattr(before, "lang", None) == "en"
    assert getattr(after, "lang", None) == "en"


# ------------------------------------------------------------------ CLI 双语输出


def test_cli_英文_help(capsys):
    with pytest.raises(SystemExit) as caught:
        main(["--lang", "en", "--help"])
    assert caught.value.code == 0
    out = capsys.readouterr().out
    assert "Local screen-time ledger" in out
    assert "Interface language" in out
    assert "Long-running sampler" in out
    _no_cjk("help", out)

    with pytest.raises(SystemExit):
        main(["report", "--help", "--lang", "en"])
    sub_out = capsys.readouterr().out
    assert "Write a single-file HTML report" in sub_out
    _no_cjk("report help", sub_out)


def test_cli_英文错误与退出码(tmp_path: Path, capsys):
    home = str(tmp_path / "h")
    assert main(["purge", "--lang", "en", "--home", home]) == EXIT_USAGE
    err = capsys.readouterr().err
    assert "Say what to delete" in err
    assert "Use --all or --range" in err
    _no_cjk("purge error", err)

    assert main(["report", "--lang", "en", "--home", home]) == EXIT_RUNTIME
    err = capsys.readouterr().err
    assert "No data yet" in err
    assert "timetrace track" in err
    _no_cjk("report error", err.replace(str(tmp_path), ""))


def test_cli_英文_裸调用提示(tmp_path: Path, monkeypatch, capsys):
    home = tmp_path / "h"
    home.mkdir()
    monkeypatch.setenv("TIMETRACE_HOME", str(home))
    assert main(["--lang", "en"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Data directory" in out
    assert "See all commands with `timetrace --help`" in out


def test_cli_英文_pause_resume_status_export(tmp_path: Path, capsys):
    from timetrace.domain import Sample
    from timetrace.timeutil import now_epoch

    home = tmp_path / "h"
    paths = Paths.resolve(home).ensure()
    store = Store(paths.db).initialize()
    store.insert_sample(
        Sample(ts=now_epoch() - 60, pid=1, exe="code.exe", title="", idle_s=0.0, kind="active", note="")
    )
    store.close()

    assert main(["pause", "--note", "meeting", "--lang", "en", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Recording paused (meeting)" in out
    assert "Resume: timetrace resume" in out
    _no_cjk("pause", out)

    assert main(["resume", "--lang", "en", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Recording resumed" in out
    _no_cjk("resume", out)

    assert main(["resume", "--lang", "en", "--home", str(home)]) == EXIT_OK
    assert "Not paused." in capsys.readouterr().out

    assert main(["status", "--lang", "en", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    for marker in ("Data directory", "Database", "samples", "Paused   not paused", "coverage"):
        assert marker in out, f"status 英文输出缺 {marker!r}:\n{out}"
    _no_cjk("status", out.replace(str(home), ""))

    out_file = tmp_path / "export.json"
    assert (
        main(["export", "--format", "json", "--out", str(out_file), "--lang", "en", "--home", str(home)])
        == EXIT_OK
    )
    out = capsys.readouterr().out
    assert "Exported 1 rows" in out
    assert "titles included" in out
    assert "1 pause intervals" in out
    _no_cjk("export", out.replace(str(out_file), "").replace(str(home), ""))


def test_cli_英文_autostart(tmp_path: Path, monkeypatch, capsys):
    startup = tmp_path / "Startup"
    monkeypatch.setattr("timetrace.cli.startup_dir", lambda: startup)
    home = tmp_path / "h"
    assert main(["autostart", "--enable", "--tray", "--lang", "en", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Enabled autostart" in out
    assert "Startup log" in out
    assert "Tray     an icon will attach at login" in out
    ui_out = " ".join(line for line in out.splitlines() if "PYTHONPATH" not in line)
    _no_cjk("autostart enable", ui_out.replace(str(home), "").replace(str(startup), ""))

    content = (startup / "timetrace-track.cmd").read_text(encoding="utf-8")
    assert "rem Generated by timetrace" in content
    assert "--lang en" in content

    assert main(["autostart", "--show", "--lang", "en", "--home", str(home)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Startup folder" in out
    ui_out = " ".join(line for line in out.splitlines() if "PYTHONPATH" not in line)
    _no_cjk("autostart show", ui_out.replace(str(home), "").replace(str(startup), ""))

    assert main(["autostart", "--disable", "--lang", "en", "--home", str(home)]) == EXIT_OK
    assert "Deleted" in capsys.readouterr().out


def test_launcher_lines_英文注释且带上_lang(home_dir: Path):
    lines = launcher_lines(home_dir, language="en")
    joined = "\n".join(lines)
    assert "rem Generated by timetrace" in joined
    assert "--lang en" in joined
    assert "由 timetrace 生成" not in joined
    zh = "\n".join(launcher_lines(home_dir))
    assert "rem 由 timetrace 生成" in zh
    assert "--lang" not in zh, "中文默认脚本保持原样，不额外加 --lang"


# ------------------------------------------------------------------ timeutil / 报告


def test_timeutil_英文区间标签与报错():
    now = at("15:00")
    assert parse_range("today", now=now, language="en").label == "today"
    assert parse_range("yesterday", now=now, language="en").label.startswith("yesterday ")
    assert parse_range("week", now=now, language="en").label == "this week"
    assert parse_range("month", now=now, language="en").label == "this month"
    assert parse_range("all", now=now, language="en").label == "all"
    open_range = parse_range("..2026-09-10", now=now, language="en")
    assert open_range.label == "earliest → 2026-09-10"
    text = describe_range(parse_range("all", now=now, language="en"), language="en")
    assert text.startswith("all (earliest → now)")

    with pytest.raises(UsageError) as bad:
        parse_range("not-a-date", now=now, language="en")
    assert "Unrecognized range" in str(bad.value)
    assert "Accepted values" in (bad.value.hint or "")
    with pytest.raises(UsageError, match="Range end is earlier than start"):
        parse_range("2026-09-12..2026-09-10", now=now, language="en")

    set_language("en")
    assert parse_range("today", now=now).label == "today"


def _rich_report(*, language: str) -> ReportData:
    days = ("2026-09-21", "2026-09-22", "2026-09-23")
    samples = []
    for day in days:
        samples += [sample(at(f"09:{minute:02d}", day), "code.exe", title="main.py") for minute in range(120)]
        samples += [sample(at(f"11:{minute:02d}", day), "msedge.exe", title="") for minute in range(20)]
    config = Config(
        interval=60.0,
        idle_threshold=300.0,
        focus_min=10.0,
        goals=(("code.exe", 20.0),),
        max_stretch_minutes=90.0,
        exclude=("msedge.exe",),
        language=language,
    )
    segments = build_segments(
        samples,
        config=config,
        pauses=[Pause(at("10:00", days[0]), at("10:20", days[0]), note="meeting")],
        excluded=config.exclude,
    )
    rng = Range(at("00:00", days[0]), at("23:59", days[-1]), "three days" if language == "en" else "三天")
    return build_report(segments, rng=rng, config=config, now=at("23:59", days[-1]), include_titles=True)


def test_report_英文三态同源且无中文残留():
    data = _rich_report(language="en")
    assert data.language == "en"
    console = render_console(data)
    html = render_html(data)
    json_text = render_json(data)
    for name, text in (("console", console), ("html", html), ("json", json_text)):
        _no_cjk(f"英文报告 {name}", text)

    assert "timetrace · three days  coverage" in console
    assert "App" in console and "Longest focus block" in console
    assert "Excluded processes" in console
    assert "Goal comparison" in console and "progress" in console
    assert "Reminder (no break" in console
    assert "By window title" in console
    assert "Daily detail" in console
    assert "What was in use each hour" in console
    assert "samples (median interval" in console

    assert '<html lang="en">' in html
    assert '<html lang="zh-CN">' not in html
    assert "App ranking" in html
    assert "Goal comparison" in html
    assert "Stretches without a break" in html
    assert "Excluded processes" in html
    assert "By window title" in html
    assert "Daily trend" in html
    assert "Ledger reliability" in html
    assert "no network requests, no accounts, no telemetry" in html
    assert 'aria-label="Daily stacked app-time chart"' in html
    assert "应用排行" not in html

    payload = json.loads(json_text)
    assert payload["range"]["label"] == "three days"
    labels = {row["label"] for row in payload["apps"] if row["label"]}
    assert labels, "应至少有专用桶标签"
    assert labels <= {"(idle)", "(paused)", "(not recorded)", "(locked)"}
    assert any("Coverage is only" in note or "Max sampling interval" in note for note in payload["notes"])
    for note in payload["notes"]:
        _no_cjk("json note", note)


def test_report_默认中文保持原样():
    data = _rich_report(language="zh")
    html = render_html(data)
    console = render_console(data)
    assert '<html lang="zh-CN">' in html
    assert "应用排行" in html and "每日趋势" in html
    assert "（空闲）" in {row.label for row in data.apps} or "（未记录）" in {row.label for row in data.apps}
    assert "每日明细" in console and "目标对比" in console


def test_report_英文_notes_全分支():
    assert _notes(0, 0, {}, Config(language="en"), language="en") == [
        "This range is empty (no time to report)"
    ]
    assert _notes(100, 0, {}, Config(language="en"), language="en") == [
        "No samples in this range: timetrace may not have been running "
        "(try `timetrace track` or check autostart)"
    ]
    quality = {"max_interval": 999.0, "errors": 2.0, "discarded": 3.0}
    notes = _notes(1000.0, 100.0, quality, Config(language="en"), language="en")
    joined = " ".join(notes)
    assert "Coverage is only" in joined
    assert "Max sampling interval" in joined and "not recorded" in joined
    assert "2 sampling errors" in joined
    assert "Discarded 3 abnormal samples" in joined
    _no_cjk("notes", joined)
    # 默认中文不变
    zh = _notes(0, 0, {}, Config(), language="zh")
    assert zh == ["这个区间是空的（没有可报告的时间）"]


def test_report_英文空窗口与无标题():
    assert AppRow(exe="", seconds=1.0, share=0.1, language="en").display() == "(no window)"
    assert AppRow(exe="", seconds=1.0, share=0.1).display() == "（无窗口）"
    row = TitleRow(exe="code.exe", title="", seconds=1.0, share=0.1, language="en")
    assert row.display == "code.exe  (no title)"
    assert TitleRow(exe="code.exe", title="", seconds=1.0, share=0.1).display == "code.exe  （无标题）"


def test_report_英文日历热力图():
    base = dt.date.fromisoformat("2026-09-01")
    samples = []
    for offset in range(20):
        day = (base + dt.timedelta(days=offset)).isoformat()
        samples += [
            sample(at(f"09:{minute:02d}", day), "code.exe") for minute in range(30 + (offset % 4) * 30)
        ]
    config = Config(interval=60.0, idle_threshold=300.0, focus_min=10.0, language="en")
    segments = build_segments(samples, config=config)
    end = (base + dt.timedelta(days=19)).isoformat()
    data = build_report(
        segments,
        rng=Range(at("00:00", "2026-09-01"), at("23:59", end), "20 days"),
        config=config,
        now=at("23:59", end),
    )
    html = render_html(data)
    _no_cjk("calendar html", html)
    assert 'aria-label="Weekly calendar heatmap of daily app time"' in html
    assert "Calendar laid out by week" in html
    assert "2026-09-01 · app " in html
    assert "Mon" in html and "Wed" in html and "Fri" in html
    assert "Sep" in html, "英文日历月份名"


def test_domain_英文桶标签():
    labels = domain_bucket_labels("en")
    assert labels == {
        KIND_IDLE: "(idle)",
        KIND_PAUSED: "(paused)",
        KIND_GAP: "(not recorded)",
        KIND_LOCKED: "(locked)",
    }
    assert domain_bucket_labels() == domain_bucket_labels("zh")
    assert domain_bucket_labels("zh")[KIND_IDLE] == "（空闲）"


# ------------------------------------------------------------------ sampler / store / tray


def test_sampler_英文_summary():
    set_language("en")
    summary = RunSummary(
        started_at=0.0,
        stopped_at=12.3,
        samples=2,
        errors=1,
        paused=3,
        write_errors=1,
        stopped_by="write-error",
        max_sample_ms=0.5,
    )
    text = summary.describe()
    assert "Wrote 2 samples" in text
    assert "errors 1, paused 3, 1 write failures" in text
    assert "stopped due to write-error" in text
    assert "elapsed 12s" in text
    assert RunSummary(samples=1, stopped_at=5.0).describe().startswith("Wrote 1 samples")
    _no_cjk("summary", text)


def test_store_英文锁错误与描述(tmp_path: Path):
    set_language("en")
    holder = LockHolder(pid=42, started_at="2026-10-12T02:00:00.000Z", exe_path="C:/python.exe")
    assert holder.describe() == "PID 42 (started at 2026-10-12T02:00:00.000Z)"
    lock_path = tmp_path / "lock"
    lock_path.write_text(
        json.dumps({"pid": 42, "started_at": holder.started_at, "exe_path": "C:/python.exe"}),
        encoding="utf-8",
    )
    lock = InstanceLock(
        lock_path,
        pid_alive=lambda pid: True,
        exe_path_of=lambda pid: "C:/python.exe",
    )
    with pytest.raises(LockBusy) as caught:
        lock.acquire()
    assert caught.value.holder_pid == 42
    assert "Another timetrace is already recording: PID 42 (started at" in caught.value.message
    assert caught.value.hint and "--force" in caught.value.hint
    _no_cjk("lockbusy", str(caught.value))


def test_store_英文_IDLE_路径报错(tmp_path: Path):
    set_language("en")
    db = tmp_path / "timetrace.db"
    db.write_bytes(b"this is definitely not a sqlite database" * 10)
    with pytest.raises(StoreError) as caught:
        Store(db).open()
    assert caught.value.message
    _no_cjk("store error", str(caught.value).replace(str(tmp_path), ""))


def test_tray_英文菜单提示与平台原因(monkeypatch: pytest.MonkeyPatch):
    assert MENU_LABELS[1001] == "打开今天报告"
    assert menu_labels()[1001] == "打开今天报告"
    assert tray_tip(5) == "timetrace · 正在记录（每 5s）"

    set_language("en")
    labels = menu_labels()
    assert labels[1001] == "Open today's report"
    assert labels[1002] == "Pause recording"
    assert labels[1003] == "Resume recording"
    assert labels[1004] == "Quit recording"
    assert tray_tip(5) == "timetrace · recording (every 5s)"
    assert menu_labels("zh")[1001] == "打开今天报告"

    monkeypatch.setattr(sys, "platform", "linux")
    supported, reason = platform_supported()
    assert supported is False
    assert "supports Windows only" in reason
    _no_cjk("tray platform", reason)


# ------------------------------------------------------------------ desktop 纯函数


def test_desktop_控制面板文案():
    zh = control_texts("zh")
    assert zh["window_title"] == "timetrace 控制面板"
    assert zh["pause"] == "暂停" and zh["resume"] == "恢复"
    assert zh["report"] == "今日报告" and zh["stop"] == "停止记录"
    assert zh["switch"] == "English"

    en = control_texts("en")
    assert en["window_title"] == "timetrace Control Panel"
    assert en["recording"] == "Recording"
    assert en["pause"] == "Pause" and en["resume"] == "Resume"
    assert en["report"] == "Today's report" and en["stop"] == "Stop recording"
    assert en["stopping"] == "Saving and stopping recording…"
    assert en["stopped"] == "Stopped"
    assert en["failed"] == "Operation failed"
    assert en["report_failed"] == "Report generation failed"
    assert en["switch"] == "中文"
    for value in en.values():
        if value != "中文":
            assert not CJK.search(value), f"英文控制面板文案残留中文：{value!r}"

    set_language("en")
    assert control_texts()["window_title"] == "timetrace Control Panel"


def test_desktop_启动语言判定(tmp_path: Path, monkeypatch):
    home = tmp_path / "h"
    home.mkdir()
    assert initial_language(home) == "zh"
    (home / "config.json").write_text('{"language": "en"}', encoding="utf-8")
    assert initial_language(home) == "en"
    assert initial_language(home, "zh") == "zh"
    monkeypatch.setenv("TIMETRACE_LANG", "en")
    (home / "config.json").write_text('{"language": "zh"}', encoding="utf-8")
    assert initial_language(home) == "en", "环境变量压过配置"
    assert initial_language(home, "zh") == "zh", "显式 --lang 压过环境变量"


def test_desktop_保存语言偏好_保留其它键且原子(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"interval": 10, "goals": {"code.exe": 20}, "exclude": ["slack.exe"]}, indent=2),
        encoding="utf-8",
    )
    assert save_language_preference(config_path, "EN") == "en"
    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert data == {
        "interval": 10,
        "goals": {"code.exe": 20},
        "exclude": ["slack.exe"],
        "language": "en",
    }
    assert not list(tmp_path.glob("*.tmp")), "临时文件必须清理干净"
    assert "\r" not in config_path.read_text(encoding="utf-8")

    # 配置文件不存在：显式点击也能建出来
    fresh = tmp_path / "new" / "config.json"
    assert save_language_preference(fresh, "en") == "en"
    assert json.loads(fresh.read_text(encoding="utf-8")) == {"language": "en"}


def test_desktop_保存语言偏好_拒绝破坏坏配置(tmp_path: Path):
    set_language("en")
    config_path = tmp_path / "config.json"
    broken = "{ 这不是 json"
    config_path.write_text(broken, encoding="utf-8")
    with pytest.raises(ValueError, match=r"config\.json"):
        save_language_preference(config_path, "en")
    assert config_path.read_text(encoding="utf-8") == broken, "坏配置不能被覆盖"

    config_path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError, match="not an object"):
        save_language_preference(config_path, "en")
    assert config_path.read_text(encoding="utf-8") == "[1, 2, 3]"

    with pytest.raises(ValueError):
        save_language_preference(tmp_path / "x.json", "fr")
