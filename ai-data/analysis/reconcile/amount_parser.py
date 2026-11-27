"""소명 본문 금액 파서 (담당 A, P2 F5 · FR-M6-14 · CELL-207).

정규식과 `Decimal`만 쓰는 결정론 파서다. LLM은 금액 표현을 찾지도, 숫자를 만들지도 않는다.
금액은 천원 정수(`int`)로만 내보내고(`AGENTS.md` 3장), 증가·감소 방향은 여기서 정하지 않는다.
문장 앞에 붙은 부호(+, -, −, △, ▲)만 `explicit_sign`으로 따로 알려 준다.

읽는 표기: 조·억·만 단위('1조 5천억', '32억', '5000만원'), 천·백·십 묶음('3천5백만원', '600백만원'),
쉼표·소수('1,200,000원', '1.8억'), 억 뒤 천·백 생략('1억 5천' = 1억 5천만원), 범위('18~22억', '18억~22억').
한계: 한글 숫자('오억')와 '5억 원'처럼 공백을 둔 '원'은 읽지 않는다. 비율(%)은 금액이 아니라 찾지 않는다.

단위를 알 수 없는 표기('3천', '5000만')는 금액 값을 비우고 `unit_ambiguous`로 표시한다.
추측으로 합산하지 않고 보완 질문으로 돌리기 위해서다. '3만 명'처럼 건수 뒤에 오면 금액이 아니라고 본다.
"""
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_NUM_RE = re.compile(_NUM)
_START_RE = re.compile(r"(?<![0-9A-Za-z._])(?<!\d,)\d")     # 쉼표 숫자 '1,200'의 뒷부분에서는 시작하지 않는다
_RANGE_SEP_RE = re.compile(r"\s*[~∼〜]\s*")
_RANGE_HEAD_RE = re.compile(rf"({_NUM})\s*[~∼〜]\s*(?=\d)")
_APPROX_PREFIX_RE = re.compile(r"(?<![가-힣])(?:약|대략)$")
_APPROX_SUFFIX_RE = re.compile(r"\s*(?:가량|안팎|내외|정도|쯤)")
_COUNTER_RE = re.compile(r"\s*(?:명|건|개|회|대|곳|부|점|층|배|세|분|초|일|주|월|년|시)")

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
    return pos + 1 if text.startswith("원", pos) else None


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
