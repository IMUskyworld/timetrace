"""pytest 全局配置：只放 fixture，构造器在 builders.py。"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def home_dir(tmp_path: Path) -> Path:
    """一个干净的"数据目录"，用它跑 store/lock 这类真实文件操作。"""
    target = tmp_path / "home"
    target.mkdir()
    return target


@pytest.fixture(autouse=True)
def _reset_interface_language(monkeypatch):
    """每个用例从中性状态开始：默认中文、不继承外部的 TIMETRACE_LANG。"""
    from timetrace.i18n import set_language

    monkeypatch.delenv("TIMETRACE_LANG", raising=False)
    set_language("zh")
    yield
    set_language("zh")
