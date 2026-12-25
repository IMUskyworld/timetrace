"""Visible control window opened from the tray icon, plus pure language helpers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from timetrace.i18n import LANG_ENV, get_language, normalize_language, set_language, tr
from timetrace.paths import Paths
from timetrace.store import InstanceLock


def control_texts(language: str | None = None) -> dict[str, str]:
    """控制面板的全部界面文案（纯函数，不依赖 tkinter，方便无桌面环境测试）。"""
    lang = normalize_language(language) if language else get_language()
    if not lang:
        lang = "zh"
    return {
        "window_title": tr("timetrace 控制面板", lang=lang),
        "recording": tr("正在记录", lang=lang),
        "pause": tr("暂停", lang=lang),
        "resume": tr("恢复", lang=lang),
        "report": tr("今日报告", lang=lang),
        "stop": tr("停止记录", lang=lang),
        "stopping": tr("正在保存并停止记录…", lang=lang),
        "stopped": tr("已停止", lang=lang),
        "failed": tr("操作失败", lang=lang),
        "report_failed": tr("报告生成失败", lang=lang),
        "switch": "English" if lang == "zh" else "中文",
    }


def initial_language(home: Path, explicit: str | None = None) -> str:
    """控制面板启动时决定语言：--lang > TIMETRACE_LANG > config.json > 默认 zh。"""
    if explicit:
        lang = normalize_language(explicit)
        if lang:
            return lang
    env = os.environ.get(LANG_ENV)
    if env is not None and env.strip():
        lang = normalize_language(env)
        if lang:
            return lang
    config_path = home / "config.json"
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "zh"
    if isinstance(raw, dict):
        lang = normalize_language(raw.get("language"))
        if lang:
            return lang
    return "zh"


def save_language_preference(config_path: Path, language: str) -> str:
    """用户显式点语言切换时才调用：只改 `language` 键，保留其它配置，原子写回。

    配置文件损坏或顶层不是对象时拒绝覆盖（抛 ValueError），由调用方展示错误；
    写临时文件再 `os.replace`，避免写到一半留下残缺的 config.json。
    """
    lang = normalize_language(language)
    if not lang:
        raise ValueError(f"unsupported language: {language!r}")
    data: dict[str, object] = {}
    if config_path.exists():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as cause:
            raise ValueError(tr("config.json 解析失败，语言设置未改动：{error}", error=cause)) from cause
        if not isinstance(raw, dict):
            raise ValueError(tr("config.json 的顶层不是对象，语言设置未改动"))
        data = dict(raw)
    data["language"] = lang
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = config_path.with_name(config_path.name + ".tmp")
    try:
        temp_path.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(temp_path, config_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return lang


def main(argv: list[str] | None = None) -> None:
    import argparse
    import tkinter as tk
    from tkinter import messagebox, ttk

    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True)
    parser.add_argument("--lang", choices=("zh", "en"), default=None)
    args = parser.parse_args(argv)
    paths = Paths.resolve(args.home).ensure()
    lock = InstanceLock(paths.lock)
    language = initial_language(paths.home, args.lang)
    set_language(language)
    texts = control_texts(language)

    root = tk.Tk()
    root.title(texts["window_title"])
    root.geometry("380x250")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=20)
    frame.pack(fill="both", expand=True)

    state = tk.StringVar(value=texts["recording"])
    state_key: list[str | None] = ["recording"]
    pause_text = tk.StringVar(value=texts["pause"])
    resume_text = tk.StringVar(value=texts["resume"])
    report_text = tk.StringVar(value=texts["report"])
    stop_text = tk.StringVar(value=texts["stop"])
    switch_text = tk.StringVar(value=texts["switch"])

    ttk.Label(frame, text="timetrace", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(frame, textvariable=state).pack(anchor="w", pady=(8, 14))

    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        if getattr(sys, "frozen", False):
            command = [
                sys.executable,
                "--worker",
                *args,
                "--home",
                str(paths.home),
                "--lang",
                language,
            ]
        else:
            command = [
                sys.executable,
                "-m",
                "timetrace",
                *args,
                "--home",
                str(paths.home),
                "--lang",
                language,
            ]
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def action(name: str) -> None:
        result = cli(name)
        if result.returncode:
            messagebox.showerror(
                "timetrace", result.stderr or result.stdout or control_texts(language)["failed"], parent=root
            )
        else:
            state_key[0] = None
            state.set((result.stdout or "").strip().splitlines()[0])

    buttons = ttk.Frame(frame)
    buttons.pack(anchor="w")
    ttk.Button(buttons, textvariable=pause_text, command=lambda: action("pause")).pack(
        side="left", padx=(0, 6)
    )
    ttk.Button(buttons, textvariable=resume_text, command=lambda: action("resume")).pack(
        side="left", padx=(0, 6)
    )

    def report() -> None:
        result = cli("report", "--range", "today", "--html")
        if result.returncode:
            messagebox.showerror(
                control_texts(language)["report_failed"], result.stderr or result.stdout, parent=root
            )
        else:
            os.startfile(str(paths.report))

    ttk.Button(buttons, textvariable=report_text, command=report).pack(side="left", padx=(0, 6))

    def set_state(key: str) -> None:
        state_key[0] = key
        state.set(control_texts(language)[key])

    def stop() -> None:
        paths.stop_request.write_text("stop\n", encoding="ascii")
        set_state("stopping")
        root.after(300, wait_for_stop)

    def wait_for_stop() -> None:
        if lock.is_running():
            root.after(300, wait_for_stop)
        else:
            set_state("stopped")

    ttk.Button(buttons, textvariable=stop_text, command=stop).pack(side="left")
    ttk.Label(frame, text=str(Path(paths.home)), foreground="#666").pack(anchor="w", pady=(14, 0))

    def apply_language(new_language: str) -> None:
        nonlocal language
        language = set_language(new_language)
        updated = control_texts(language)
        root.title(updated["window_title"])
        pause_text.set(updated["pause"])
        resume_text.set(updated["resume"])
        report_text.set(updated["report"])
        stop_text.set(updated["stop"])
        switch_text.set(updated["switch"])
        if state_key[0] is not None:
            state.set(updated[state_key[0]])
        elif not state.get():
            state.set(updated["recording"])

    def toggle_language() -> None:
        target = "en" if language == "zh" else "zh"
        try:
            save_language_preference(paths.config, target)
        except (OSError, ValueError) as cause:
            messagebox.showerror(
                control_texts(language)["window_title"],
                tr("无法写入 config.json：{cause}", lang=language, cause=cause),
                parent=root,
            )
        apply_language(target)

    ttk.Button(frame, textvariable=switch_text, command=toggle_language).pack(anchor="w", pady=(12, 0))
    root.mainloop()
