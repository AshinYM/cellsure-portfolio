"""입출력 계약 모델 (담당 A 초안 — 공동 합의 파일이라 담당 B와 맞춘 뒤 확정한다).

규칙(README·AGENTS.md 3장):
- 금액은 천원(KRW_THOUSAND) 정수 전용이다. 소수·문자열 금액은 거부한다. 억원은 이 모델에 없다.
- 증감률은 `float`이 아니라 `Decimal`이다.
- 갭 금액 = 현재값 − 기준값(부호 유지), 증감률 = 갭 금액 ÷ |기준값|, 기준값 0이면 증감률은 없다(갭 정의서 GD-13).

초안 가정(합의 전): 값 종류는 BE OpenAPI·정답표 코드에 맞춰 필드 `value_type`(PLAN/ACTUAL/ESTIMATE)로 둔다(11/25 B와 합의, 플레이북의 `version_kind`·FORECAST에서 변경).
시트 구분은 `REVENUE`/`OPEX` 두 가지로 두었으며, 증감률은 소수 넷째 자리 반올림이다.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

RATE_QUANT = Decimal("0.0001")
YEAR_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

YearMonth = Annotated[str, Field(pattern=YEAR_MONTH_PATTERN)]
Month = Annotated[int, Field(strict=True, ge=1, le=12)]
FiscalYear = Annotated[int, Field(strict=True, ge=2000, le=2100)]
NonEmpty = Annotated[str, Field(min_length=1)]


class ValueType(str, Enum):
    ACTUAL = "ACTUAL"
    PLAN = "PLAN"
    ESTIMATE = "ESTIMATE"


class SheetType(str, Enum):
    REVENUE = "REVENUE"
    OPEX = "OPEX"


def gap_rate_of(base_amount: int, gap_amount: int) -> Decimal | None:
    """증감률(갭 ÷ |기준값|, 소수 넷째 자리 반올림). 기준값이 0이면 정의되지 않으므로 None."""
    if base_amount == 0:
        return None
    return (Decimal(gap_amount) / Decimal(abs(base_amount))).quantize(RATE_QUANT, rounding=ROUND_HALF_UP)


class MonthlyPnl(BaseModel):
    """월별 손익·갭 한 줄 (조직 × 계정 × 연월)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fiscal_year: FiscalYear
    month: Month
    year_month: YearMonth
    value_type: ValueType
    org_id: NonEmpty
    org_name: NonEmpty
    sheet_type: SheetType
    account_code: NonEmpty
    account_name: NonEmpty
    base_amount: StrictInt
    curr_amount: StrictInt
    gap_amount: StrictInt
    gap_rate: Decimal | None

    @model_validator(mode="after")
    def _check_consistency(self) -> "MonthlyPnl":
        if self.year_month != f"{self.fiscal_year}-{self.month:02d}":
            raise ValueError(f"year_month({self.year_month})가 fiscal_year·month와 다릅니다")
        expected_gap = self.curr_amount - self.base_amount
        if self.gap_amount != expected_gap:
            raise ValueError(f"gap_amount({self.gap_amount})가 curr_amount − base_amount({expected_gap})와 다릅니다")
        expected_rate = gap_rate_of(self.base_amount, self.gap_amount)
        if self.gap_rate != expected_rate:
            raise ValueError(f"gap_rate({self.gap_rate})가 계산값({expected_rate})과 다릅니다")
        return self


class ExplanationMeta(BaseModel):
    """소명 문서의 벡터 DB 메타데이터 7개 필드."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    sheet_type: SheetType
    year_month: YearMonth
    gap_amount: StrictInt
    tags: list[str]

    @field_validator("tags")
    @classmethod
    def _tags_start_with_hash(cls, tags: list[str]) -> list[str]:
        bad = [t for t in tags if not (t.startswith("#") and len(t) > 1)]
        if bad:
            raise ValueError(f"태그는 '#'로 시작해야 합니다: {bad}")
        return tags


class ExplanationDoc(BaseModel):
    """현업 소명 한 건 (짧은 자연어 텍스트 + 메타데이터)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    text: NonEmpty
    metadata: ExplanationMeta
