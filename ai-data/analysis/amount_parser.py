"""공용 금액·비율 표현 파서 (담당 A, P2 F5 · 4.6.6 QnA 공용 · CELL-207).

공용 범위(`AGENTS.md` 4장 3번, A·B 11/29 합의): 금액·비율 표현 → 숫자 변환(`extract_amounts`,
`extract_percent_mentions`)만 이 모듈에 둔다. 마스킹·유출 검사 정규식(`annual_plan/advisor.py`·
`qna/verifier.py`·`qna/orchestrator.py`·`report_r_builder.py`)은 목적(재현율 우선)이 달라 통합하지 않는다.

정규식과 `Decimal`만 쓰는 결정론 파서다. LLM은 금액 표현을 찾지도, 숫자를 만들지도 않는다.
금액은 천원 정수(`int`)로만 내보내고(`AGENTS.md` 3장), 증가·감소 방향은 여기서 정하지 않는다.
문장 앞에 붙은 부호(+, -, −, △, ▲)만 `explicit_sign`으로 따로 알려 준다.

읽는 금액 표기: 조·억·만 단위('1조 5천억', '32억', '5000만원'), 천·백·십 묶음('3천5백만원', '600백만원'),
쉼표·소수('1,200,000원', '1.8억'), 억 뒤 천·백 생략('1억 5천' = 1억 5천만원), 범위('18~22억', '18억~22억'),
공백(스페이스·NBSP 1~2칸)을 낀 '원'('5억 원', '1억 5천 원', 조사 결합 포함).
비율 보조 추출: `extract_percent_mentions`로 `%`, `％`, `%p`, `%pt`, `%포인트`, `％포인트`, `bp`(`bps`), `퍼센트`, `퍼센트포인트`와 범위(`10~15%`, `20~30bp`)를
`Decimal`로 별도 추출한다(`bp`/`bps`는 `1bp = 0.01%p`로 환산해 `is_point=True`로 표시하며, `extract_amounts`의 반환과 합산에는 관여하지 않는다).
한계: 한글 숫자('오억')는 읽지 않으며, 줄바꿈·3칸 이상 공백을 넘긴 '원'과 공백 뒤 '원가'·'원인'·'원천징수'·'원재료'·'원본'·'원래'·'원칙'·'원장'처럼
'원'으로 시작하는 명사는 통화 단위로 보지 않는다. 공백을 낀 '원인데'도 '원인' 명사와 구별할 수 없어 통화 단위로 보지 않는다.

단위를 알 수 없는 표기('3천', '5000만')는 금액 값을 비우고 `unit_ambiguous`로 표시한다.
추측으로 합산하지 않고 보완 질문으로 돌리기 위해서다. '3만 명'처럼 건수 뒤에 오면 금액이 아니라고 본다.
"""
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

__all__ = [
    "ExtractedAmount",
    "ExtractedPercent",
    "extract_amounts",
    "extract_percent_mentions",
]

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_NUM_RE = re.compile(_NUM)
_START_RE = re.compile(r"(?<![0-9A-Za-z._])(?<!\d,)\d")     # 쉼표 숫자 '1,200'의 뒷부분에서는 시작하지 않는다
_RANGE_SEP_RE = re.compile(r"\s*[~∼〜]\s*")
_RANGE_HEAD_RE = re.compile(rf"({_NUM})\s*[~∼〜]\s*(?=\d)")
_APPROX_PREFIX_RE = re.compile(r"(?<![가-힣])(?:약|대략)$")
_APPROX_SUFFIX_RE = re.compile(r"\s*(?:가량|안팎|내외|정도|쯤)")
_COUNTER_RE = re.compile(r"\s*(?:명|건|개|회|대|곳|부|점|층|배|세|분|초|일|주|월|년|시)")
_WON_SPACE_RE = re.compile(r"[ \u00a0]{1,2}원")            # 줄바꿈 없이 스페이스·NBSP 1~2칸 뒤 '원'만 허용(0칸은 직접 처리)
# 공백 낀 '원'은 받침(ㄴ) 뒤 허용 조사·접미사(연결 조사 1회 결합 포함) 긍정 허용목록으로 '원가'·'원인'·'원천징수' 등 명사 오탐을 차단한다.
_WON_AFTER_RE = re.compile(
    r"(?![가-힣])|"
    r"(?:에서|에게|으로|으로써|으로서|까지|부터|보다|만큼|처럼|마저|조차|밖에|"
    r"이나|이며|이고|이다|이라|이란|이라고|이라는|이라면|이던|이었던|이었|이었다|입니다|이에요|예요|"
    r"가량|정도|내외|안팎|짜리|이상|이하|초과|미만|이내|씩이나|대로|대에|대의|대를|대가|"
    r"[이은을의에도만과씩쯤대선])(?:는|도|만|라도|이라도)?(?![가-힣])"
)
_PERCENT_UNIT_RE = re.compile(
    r"[ \u00a0]?(?:"
    r"(?P<point>[%％](?:[pP][tT]?(?![A-Za-z])|[ \u00a0]?포인트)|퍼센트[ \u00a0]?포인트)"
    r"|(?P<bp>[bB][pP][sS]?(?![A-Za-z]))"
    r"|(?P<pct>[%％]|퍼센트))"
)
_BP_TO_PERCENT_POINT = Decimal("0.01")

_GROUP_SCALE = {"조": Decimal(10) ** 12, "억": Decimal(10) ** 8, "만": Decimal(10) ** 4}
_GROUP_LEVEL = {"조": 4, "억": 3, "만": 2}
_LEVEL_BELOW = {4: "억", 3: "만"}          # '1억 5천'의 '5천'은 한 단계 아래(만) 단위로 읽는다
_INNER_SCALE = {"천": Decimal(1000), "백": Decimal(100), "십": Decimal(10)}
_SIGNS: dict[str, Literal[1, -1]] = {"+": 1, "-": -1, "−": -1, "△": -1, "▲": -1}
_WON_PER_THOUSAND = Decimal(1000)


class ExtractedAmount(BaseModel):
    """소명 본문에서 찾은 금액 표현 하나. 위치는 원문 `text[start:end] == raw_text`와 맞는다."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    raw_text: str = Field(min_length=1)
    start: StrictInt = Field(ge=0)
    end: StrictInt = Field(gt=0)
    krw_thousand_min: StrictInt | None = Field(default=None, ge=0)
    krw_thousand_max: StrictInt | None = Field(default=None, ge=0)
    is_range: bool
    explicit_sign: Literal[1, -1] | None
    is_approximate: bool
    resolution_krw_thousand: StrictInt = Field(ge=1)    # 마지막 표시 자리의 크기(천원). 근사 허용 구간 계산용
    is_rounded: bool                                    # 천원 미만을 반올림했는지
    unit_ambiguous: bool

    @model_validator(mode="after")
    def _check_consistency(self) -> "ExtractedAmount":
        bounds = (self.krw_thousand_min, self.krw_thousand_max)
        if self.unit_ambiguous != (None in bounds):
            raise ValueError("단위가 모호할 때만 금액 값이 비어야 합니다")
        if None not in bounds and self.krw_thousand_min > self.krw_thousand_max:
            raise ValueError("최소 금액이 최대 금액보다 클 수 없습니다")
        if self.end - self.start != len(self.raw_text):
            raise ValueError("start·end가 raw_text 길이와 다릅니다")
        return self


@dataclass(frozen=True)
class _Inner:
    total: Decimal
    step: Decimal
    used_inner: bool
    terms: int
    unit_factor: Decimal
    end: int


@dataclass(frozen=True)
class _Part:
    value: Decimal                  # 원
    step: Decimal                   # 원, 마지막 표시 자리의 크기
    level: int
    end: int
    has_won: bool = False
    ambiguous: bool = False
    explicit_group: bool = False
    unit_factor: Decimal = Decimal(1)
    single_term: bool = False


@dataclass(frozen=True)
class _Expr:
    end: int
    value: Decimal | None
    step: Decimal
    parts: tuple[_Part, ...]

    @property
    def ambiguous(self) -> bool:
        return self.value is None


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    low: Decimal | None
    high: Decimal | None
    step: Decimal
    is_range: bool

    @property
    def ambiguous(self) -> bool:
        return self.low is None


def _decimals(token: str) -> int:
    return len(token.split(".")[1]) if "." in token else 0


def _read_inner(text: str, pos: int) -> _Inner | None:
    """'3천5백', '600', '1.5'처럼 천·백·십 단위가 붙을 수 있는 숫자 묶음을 읽는다."""
    total, step, used_inner, terms, factor, cursor = Decimal(0), Decimal(1), False, 0, Decimal(1), pos
    while (match := _NUM_RE.match(text, cursor)) is not None:
        number = Decimal(match.group().replace(",", ""))
        term_step = Decimal(1).scaleb(-_decimals(match.group()))
        unit = text[match.end():match.end() + 1]
        terms += 1
        if unit in _INNER_SCALE:
            total, step, factor = total + number * _INNER_SCALE[unit], term_step * _INNER_SCALE[unit], _INNER_SCALE[unit]
            used_inner, cursor = True, match.end() + 1
            continue
        total, step, factor, cursor = total + number, term_step, Decimal(1), match.end()
        break
    return None if terms == 0 else _Inner(total, step, used_inner, terms, factor, cursor)


def _won_end(text: str, pos: int) -> int | None:
    if text.startswith("원", pos):
        return pos + 1
    match = _WON_SPACE_RE.match(text, pos)
    if match is None:
        return None
    end = match.end()
    return end if _WON_AFTER_RE.match(text, end) is not None else None


def _read_part(text: str, pos: int, prev_level: int | None) -> _Part | None:
    inner = _read_inner(text, pos)
    if inner is None:
        return None
    group = text[inner.end:inner.end + 1]
    if group in _GROUP_SCALE:
        level, scale = _GROUP_LEVEL[group], _GROUP_SCALE[group]
        if prev_level is not None and level >= prev_level:
            return None
        won = _won_end(text, inner.end + 1)
        return _Part(inner.total * scale, inner.step * scale, level, won or inner.end + 1, has_won=won is not None,
                     explicit_group=True, unit_factor=inner.unit_factor * scale, single_term=inner.terms == 1)
    won = _won_end(text, inner.end)
    if won is not None:
        return _Part(inner.total, inner.step, 1, won, has_won=True, unit_factor=inner.unit_factor,
                     single_term=inner.terms == 1)
    if not inner.used_inner:
        return None
    if prev_level is None:
        return _Part(inner.total, inner.step, 1, inner.end, ambiguous=True)
    below = _LEVEL_BELOW.get(prev_level)
    if below is None:
        return None
    scale = _GROUP_SCALE[below]
    return _Part(inner.total * scale, inner.step * scale, _GROUP_LEVEL[below], inner.end)


def _read_expression(text: str, start: int) -> _Expr | None:
    """'1억 5천', '32억', '5천원'처럼 이어진 금액 표현 하나를 읽는다. 금액이 아니면 None."""
    parts: list[_Part] = []
    prev_level, pos = None, start
    while (part := _read_part(text, pos, prev_level)) is not None:
        parts.append(part)
        if part.has_won or part.ambiguous:
            break
        prev_level, cursor = part.level, part.end
        while text[cursor:cursor + 1] == " ":
            cursor += 1
        if not text[cursor:cursor + 1].isdigit():
            break
        pos = cursor
    if not parts:
        return None
    end = parts[-1].end
    strong = any(p.has_won or (p.explicit_group and p.level >= 3) for p in parts)
    if not strong and _COUNTER_RE.match(text, end):
        return None
    ambiguous = not strong or any(p.ambiguous for p in parts)
    value = None if ambiguous else sum((p.value for p in parts), Decimal(0))
    return _Expr(end, value, parts[-1].step, tuple(parts))


def _extend_with_range(text: str, start: int, expr: _Expr) -> _Span:
    single = _Span(start, expr.end, expr.value, expr.value, expr.step, False)
    sep = None if expr.ambiguous else _RANGE_SEP_RE.match(text, expr.end)
    upper = None if sep is None else _read_expression(text, sep.end())
    if upper is None or upper.ambiguous:
        return single
    return _Span(start, upper.end, min(expr.value, upper.value), max(expr.value, upper.value),
                 max(expr.step, upper.step), True)


def _read_inherited_range(text: str, start: int) -> _Span | None:
    """'18~22억'처럼 아래쪽 값에 단위가 없고 위쪽 값의 단위를 물려받는 범위를 읽는다."""
    head = _RANGE_HEAD_RE.match(text, start)
    if head is None:
        return None
    upper = _read_expression(text, head.end())
    if upper is None or upper.ambiguous or len(upper.parts) != 1 or not upper.parts[0].single_term:
        return None
    factor = upper.parts[0].unit_factor
    lower_value = Decimal(head.group(1).replace(",", "")) * factor
    lower_step = Decimal(1).scaleb(-_decimals(head.group(1))) * factor
    return _Span(start, upper.end, min(lower_value, upper.value), max(lower_value, upper.value),
                 max(lower_step, upper.step), True)


def _read_span(text: str, start: int) -> _Span | None:
    expr = _read_expression(text, start)
    return _read_inherited_range(text, start) if expr is None else _extend_with_range(text, start, expr)


def _explicit_sign(text: str, start: int) -> Literal[1, -1] | None:
    if start == 0 or text[start - 1] not in _SIGNS:
        return None
    if start >= 2 and text[start - 2].isalnum():       # 'A-15억'의 연결 기호는 부호가 아니다
        return None
    return _SIGNS[text[start - 1]]


def _has_approx_marker(text: str, start: int, end: int) -> bool:
    before = text[:start].rstrip()
    if before and before[-1] in _SIGNS:
        before = before[:-1].rstrip()
    return bool(_APPROX_PREFIX_RE.search(before[-8:])) or bool(_APPROX_SUFFIX_RE.match(text, end))


def _to_thousand(won: Decimal) -> tuple[int, bool]:
    exact = won / _WON_PER_THOUSAND
    rounded = exact.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return int(rounded), exact != rounded


def _to_amount(text: str, span: _Span) -> ExtractedAmount:
    common = {
        "raw_text": text[span.start:span.end], "start": span.start, "end": span.end,
        "explicit_sign": _explicit_sign(text, span.start),
        "is_approximate": span.is_range or _has_approx_marker(text, span.start, span.end),
    }
    if span.ambiguous:
        return ExtractedAmount(**common, krw_thousand_min=None, krw_thousand_max=None, is_range=False,
                               resolution_krw_thousand=1, is_rounded=False, unit_ambiguous=True)
    low, low_rounded = _to_thousand(span.low)
    high, high_rounded = _to_thousand(span.high)
    resolution = max(1, int((span.step / _WON_PER_THOUSAND).to_integral_value(rounding=ROUND_CEILING)))
    return ExtractedAmount(**common, krw_thousand_min=low, krw_thousand_max=high, is_range=span.is_range,
                           resolution_krw_thousand=resolution, is_rounded=low_rounded or high_rounded,
                           unit_ambiguous=False)


def extract_amounts(text: str) -> tuple[ExtractedAmount, ...]:
    """소명 본문에서 금액 표현을 앞에서부터 찾아 위치와 함께 돌려준다. 서로 겹치지 않고 위치순이다."""
    found: list[ExtractedAmount] = []
    pos = 0
    while (match := _START_RE.search(text, pos)) is not None:
        span = _read_span(text, match.start())
        if span is None:
            pos = _NUM_RE.match(text, match.start()).end()
            continue
        found.append(_to_amount(text, span))
        pos = span.end
    return tuple(found)


# ---------- 비율(%) 보조 추출 (금액 합산 미관여, masking.py span 연동용) ----------


class ExtractedPercent(BaseModel):
    """소명 본문에서 찾은 비율(%) 표현 하나. 위치는 원문 `text[start:end] == raw_text`와 맞는다."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    raw_text: str = Field(min_length=1)
    start: StrictInt = Field(ge=0)
    end: StrictInt = Field(gt=0)
    percent_min: Decimal = Field(ge=Decimal(0))
    percent_max: Decimal = Field(ge=Decimal(0))
    is_range: bool
    is_point: bool                                      # %p · 퍼센트포인트처럼 증감 폭이면 True
    explicit_sign: Literal[1, -1] | None
    is_approximate: bool

    @field_validator("percent_min", "percent_max", mode="before")
    @classmethod
    def _reject_float_percent(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("비율 값은 Decimal만 허용합니다(float 금지)")
        return value

    @model_validator(mode="after")
    def _check_percent_consistency(self) -> "ExtractedPercent":
        if not (self.percent_min.is_finite() and self.percent_max.is_finite()):
            raise ValueError("비율 값은 유한한 Decimal이어야 합니다")
        if self.percent_min > self.percent_max:
            raise ValueError("최소 비율이 최대 비율보다 클 수 없습니다")
        if not self.is_range and self.percent_min != self.percent_max:
            raise ValueError("단일 비율은 최소·최대 값이 같아야 합니다")
        if self.end - self.start != len(self.raw_text):
            raise ValueError("start·end가 raw_text 길이와 다릅니다")
        return self


@dataclass(frozen=True)
class _PercentToken:
    end: int
    value: Decimal
    unit_kind: Literal["pct", "point", "bp"]
    scale: Decimal

    @property
    def is_point(self) -> bool:
        return self.unit_kind in ("point", "bp")


@dataclass(frozen=True)
class _PercentSpan:
    start: int
    end: int
    low: Decimal
    high: Decimal
    is_range: bool
    is_point: bool


def _read_percent_single(text: str, start: int) -> _PercentToken | None:
    num = _NUM_RE.match(text, start)
    if num is None:
        return None
    unit = _PERCENT_UNIT_RE.match(text, num.end())
    if unit is None:
        return None
    if unit.group("bp") is not None:
        unit_kind: Literal["pct", "point", "bp"] = "bp"
        scale = _BP_TO_PERCENT_POINT
    elif unit.group("point") is not None:
        unit_kind, scale = "point", Decimal(1)
    else:
        unit_kind, scale = "pct", Decimal(1)
    value = Decimal(num.group().replace(",", "")) * scale
    return _PercentToken(unit.end(), value, unit_kind, scale)


def _read_percent_span(text: str, start: int) -> _PercentSpan | None:
    first = _read_percent_single(text, start)
    if first is not None:
        sep = _RANGE_SEP_RE.match(text, first.end)
        second = None if sep is None else _read_percent_single(text, sep.end())
        if second is not None and second.unit_kind == first.unit_kind:
            return _PercentSpan(
                start, second.end, min(first.value, second.value), max(first.value, second.value),
                True, first.is_point,
            )
        return _PercentSpan(start, first.end, first.value, first.value, False, first.is_point)
    head = _RANGE_HEAD_RE.match(text, start)
    if head is None:
        return None
    upper = _read_percent_single(text, head.end())
    if upper is None:
        return None
    lower = Decimal(head.group(1).replace(",", "")) * upper.scale
    return _PercentSpan(start, upper.end, min(lower, upper.value), max(lower, upper.value), True, upper.is_point)


def _to_percent(text: str, span: _PercentSpan) -> ExtractedPercent:
    return ExtractedPercent(
        raw_text=text[span.start:span.end],
        start=span.start,
        end=span.end,
        percent_min=span.low,
        percent_max=span.high,
        is_range=span.is_range,
        is_point=span.is_point,
        explicit_sign=_explicit_sign(text, span.start),
        is_approximate=span.is_range or _has_approx_marker(text, span.start, span.end),
    )


def extract_percent_mentions(text: str) -> tuple[ExtractedPercent, ...]:
    """소명 본문에서 비율(%) 표현을 앞에서부터 찾아 위치와 함께 돌려준다. 서로 겹치지 않고 위치순이다."""
    found: list[ExtractedPercent] = []
    pos = 0
    while (match := _START_RE.search(text, pos)) is not None:
        span = _read_percent_span(text, match.start())
        if span is None:
            pos = _NUM_RE.match(text, match.start()).end()
            continue
        found.append(_to_percent(text, span))
        pos = span.end
    return tuple(found)
