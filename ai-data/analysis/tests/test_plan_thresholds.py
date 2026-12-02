"""계획 진단 공용 임계(`plan_thresholds.py`) 단위 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import pytest

from plan_thresholds import (
    DEC_FLUSH_AMBER,
    DEC_FLUSH_RED,
    HOCKEY_AMBER_PP,
    HOCKEY_RED_PP,
    JAN_CLIFF_AMBER,
    JAN_CLIFF_RED,
    alert_level,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("2.9", "NONE"), ("3.0", "AMBER"), ("4.9", "AMBER"), ("5.0", "RED")],
)
def test_높을수록_나쁜_지표는_경계값을_포함한다(value: str, expected: str) -> None:
    assert alert_level(Decimal(value), HOCKEY_RED_PP, HOCKEY_AMBER_PP, higher_is_worse=True) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0.89", "NONE"), ("0.88", "AMBER"), ("0.83", "AMBER"), ("0.82", "RED")],
)
def test_낮을수록_나쁜_지표는_경계값을_포함한다(value: str, expected: str) -> None:
    assert alert_level(Decimal(value), JAN_CLIFF_RED, JAN_CLIFF_AMBER, higher_is_worse=False) == expected


def test_임계값은_04_문서_1_2절과_같다() -> None:
    assert (HOCKEY_AMBER_PP, HOCKEY_RED_PP) == (Decimal("3.0"), Decimal("5.0"))
    assert (DEC_FLUSH_AMBER, DEC_FLUSH_RED) == (Decimal("1.20"), Decimal("1.30"))
    assert (JAN_CLIFF_AMBER, JAN_CLIFF_RED) == (Decimal("0.88"), Decimal("0.82"))


def test_표준_라이브러리만_import한다() -> None:
    tree = ast.parse((Path(__file__).resolve().parents[1] / "plan_thresholds.py").read_text(encoding="utf-8"))
    modules = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    modules |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert modules <= {"__future__", "decimal", "typing"}
