"""계획 진단 공용 임계 상수·판정 함수 (담당 B, CELL-208).

F8(`annual_plan/diagnostics.py`)과 P3(`plan_review/`)가 함께 쓰는 2단(AMBER/RED) 임계와 판정만 둔다.
값은 `docs/research/04_p3_plan_challenge_whatif.md` §1.2 표 기준이며, 지표 계산은 각 패키지가 따로 한다.
패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 다른 분석 모듈을 import하지 않는다.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

AlertLevel = Literal["NONE", "AMBER", "RED"]

HOCKEY_AMBER_PP = Decimal("3.0")
HOCKEY_RED_PP = Decimal("5.0")
DEC_FLUSH_AMBER = Decimal("1.20")
DEC_FLUSH_RED = Decimal("1.30")
JAN_CLIFF_AMBER = Decimal("0.88")
JAN_CLIFF_RED = Decimal("0.82")


def alert_level(value: Decimal, red: Decimal, amber: Decimal, *, higher_is_worse: bool) -> AlertLevel:
    """임계 이상(이하)이면 해당 단계. 경계값은 포함한다(`>=`·`<=`)."""
    if higher_is_worse:
        return "RED" if value >= red else "AMBER" if value >= amber else "NONE"
    return "RED" if value <= red else "AMBER" if value <= amber else "NONE"
