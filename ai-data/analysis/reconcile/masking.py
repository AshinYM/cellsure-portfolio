"""P2 F5 소명 금액 마스킹 및 비율 분리 모듈 (담당 B · FR-M6-14 · CELL-207).

`reconcile.amount_parser`의 결정론적 추출 결과(`extract_amounts`, `extract_percent_mentions`)를 받아:
1. 외화 표현(`3억 달러`, `USD 50만` 등)은 `UNSUPPORTED_CURRENCY`로 거절하고 가린다.
2. 유효 원화 금액 표현을 `DOC_nn:AMT_nn` 자리표시자로 치환한다(명시 부호는 바깥 보존, 범위는 1개 묶음).
3. 단위 미상(`unit_ambiguous`)·비정수 천원(`is_rounded`) 항목은 `unit_rejections`에 기록하고 가린다.
4. 비율 표현(`%`, `%p`, `bp`, `퍼센트` 등)은 `percent_refs`로 분리하고 `[PERCENT_REF]`로 가린다.
5. 원문에서 날짜·건수·영문 식별자(`5G`, `B2B` 등)를 제외한 잔존 숫자는 모두 가린다.
   단위 붙음(`5 억`)·쉼표 그룹(`1,200,000`)·5자리 이상 숫자만 `UNPARSED_NUMBER`로 거절하되,
   수량 단위 앞 숫자(`3만 명`, `12345번` 등)와 비금액성 숫자(`10/15`, `Top 10` 등)는 `[NUMBER]`로만 가린다.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from contracts import AmountDirection, AmountUnit, NonEmpty, PercentReferenceItem, PlaceholderId
from reconcile.amount_parser import (
    ExtractedAmount,
    ExtractedPercent,
    extract_amounts,
    extract_percent_mentions,
)

EXCLUDED_AMOUNT_TOKEN = "[EXCLUDED_AMOUNT]"
PERCENT_REF_TOKEN = "[PERCENT_REF]"
NUMBER_TOKEN = "[NUMBER]"

_SP = r"[ \u00a0]{0,2}"
_NUM = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_RANGE_SEP_RE = re.compile(r"[ \u00a0]{0,2}[~∼〜][ \u00a0]{0,2}")
_DECREASE_CUES = ("감소", "하락", "축소", "절감", "하회", "줄", "미달")
_INCREASE_CUES = ("증가", "상승", "확대", "초과", "상회", "늘", "급증")

# 05 리서치 §1 기준 외화 거절 패턴 (통화 뒤 한글·영문이 붙으면 오탐 방지, 공백 0~2칸·숫자 선두 제한)
_FOREIGN_CURR_RE = re.compile(
    rf"(?:(?:USD|EUR|JPY|CNY|GBP|US\$|\$|€|¥|£){_SP}{_NUM}(?:{_SP}[KMBkmb]|(?:조|억|천만|백만|만|천))?"
    rf"|(?<![\d,.]){_NUM}(?:{_SP}[~∼〜～]{_SP}{_NUM})?{_SP}(?:조|억|천만|백만|만|천)?{_SP}"
    rf"(?:달러|불|센트|엔|유로|위안|파운드|USD|EUR|JPY|CNY|GBP)(?![가-힣A-Za-z]))"
)

# 05 리서치 §1 기준 비금액 숫자(날짜·분기·규정·건수) 허용 패턴 (1글자 수량 단위는 붙어 쓸 때만 허용)
_PARTICLE_OR_BOUNDARY = (
    r"(?=$|[\s,.;:!?()（）\[\]{}/·~∼〜～\-]"
    r"|(?:은|는|이|가|을|를|에|에서|에게|의|로|으로|와|과|도|만|부터|까지|간|중|내|치|별|대비|기준|이상|이하|미만|전후|가량|정도|내외)"
    r"(?:$|[\s,.;:!?()（）\[\]{}/·]))"
)
_SINGLE_CHAR_UNITS = r"(?:년|월|주|일|차|건|명|인|개|곳|팀|위|배|호|층|대|톤|평|회|종|좌|석)"
_MULTI_CHAR_UNITS = (
    r"(?:년(?:도|말|초|차)|개월|월(?:말|초|분|차)|주(?:간|차)|일(?:자|차)|시간|분기(?:말)?|반기(?:말)?"
    r"|차(?:수|분)|건수|명분|인(?:원|분)|개(?:사|소|점|국|처|팀|본부|법인)|부서|본부|법인|지점|점포|매장"
    r"|호(?:기|선)|kg|g|mg|L|mL|m|km|㎡|kW|MW|kWh|MWh|회차|단계|등급|박스|팔레트|TEU|FEU|EA|ea|pcs|SET|set)"
)
_NON_MONETARY_RE = re.compile(
    r"(?:"
    r"(?:(?:19|20)\d{2}[-./](?:1[0-2]|0?[1-9])(?:[-./](?:3[01]|[12]\d|0?[1-9]))?(?:일|월)?)"
    rf"(?!{_SP}(?:조|억|천만|백만|십만|만|천|원|%))"
    r"|(?:'\d{2}[-./](?:1[0-2]|0?[1-9])(?:[-./](?:3[01]|[12]\d|0?[1-9]))?(?:월|일)?)"
    r"|(?:\b(?:1[0-2]|0?[1-9])[./](?:3[01]|[12]\d|0?[1-9])일|\b\d{2}[./](?:1[0-2]|0?[1-9])월)"
    r"|(?:\b(?:FY\d{2,4}|[1-4]Q(?:\d{2,4})?|Q[1-4](?:\d{2,4})?|[12]H(?:\d{2,4})?)\b|'\d{2}년(?:도|말|초)?)"
    rf"|(?:K-IFRS{_SP}제?\d+호?|IFRS{_SP}\d+|제{_SP}\d+{_SP}(?:공장|사업부|본부|차|호|조|항|기|단계)|No\.?{_SP}\d+|#\d+|(?:Ver\.?|v){_SP}\d+(?:\.\d+)?)"
    rf"|(?:(?:[△▲▽\-−–+]{_SP})?(?<![\d,.]){_NUM}(?:{_SP}[~∼〜～\-]{_SP}{_NUM})?"
    rf"(?:{_SP}{_MULTI_CHAR_UNITS}|{_SINGLE_CHAR_UNITS}){_PARTICLE_OR_BOUNDARY}))"
)
_ALNUM_IDENT_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]+\d+[A-Za-z0-9._-]*|\d+[A-Za-z][A-Za-z0-9._-]*)")
_RESIDUAL_NUM_RE = re.compile(rf"(?<![\d,.])(?P<num>{_NUM})(?P<unit>{_SP}(?:조|억|천만|백만|십만|만|천|원))?")
_BIG_NUM_RE = re.compile(r"(?<![\d,.])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{5,}(?:\.\d+)?)")
_COUNTER_UNITS = r"(?:명(?:분)?|건(?:수)?|개|회(?:차)?|대|곳|부|점|층|배|세|분|초|일|주|월|년|시|번|호|장|권|차)"
_COUNTER_AFTER_SPACED_RE = re.compile(rf"^{_SP}{_COUNTER_UNITS}{_PARTICLE_OR_BOUNDARY}")
_COUNTER_AFTER_ATTACHED_RE = re.compile(rf"^{_COUNTER_UNITS}{_PARTICLE_OR_BOUNDARY}")


class MaskedAmountSlot(BaseModel):
    """LLM 라벨링 대상 유효 금액 1건의 메타데이터 (천원 정수, 원문 숫자 비노출)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    placeholder_id: PlaceholderId
    raw_text: NonEmpty
    start: StrictInt = Field(ge=0)
    end: StrictInt = Field(gt=0)
    amount_str: NonEmpty
    amount_min_str: NonEmpty | None = None
    amount_max_str: NonEmpty | None = None
    unit: AmountUnit
    krw_thousand_min: StrictInt = Field(ge=0)
    krw_thousand_max: StrictInt = Field(ge=0)
    is_range: bool
    explicit_sign: Literal[1, -1] | None = None
    is_approximate: bool = False
    resolution_krw_thousand: StrictInt = Field(ge=1)

    @model_validator(mode="after")
    def _check_slot_consistency(self) -> "MaskedAmountSlot":
        if self.krw_thousand_min > self.krw_thousand_max:
            raise ValueError("krw_thousand_min이 krw_thousand_max보다 클 수 없습니다")
        if self.is_range and (self.amount_min_str is None or self.amount_max_str is None):
            raise ValueError("범위 슬롯은 amount_min_str·amount_max_str가 필요합니다")
        if not self.is_range and (self.amount_min_str is not None or self.amount_max_str is not None):
            raise ValueError("단일 슬롯에는 amount_min_str·amount_max_str를 넣을 수 없습니다")
        return self


class MaskingResult(BaseModel):
    """소명 본문 1건의 금액 마스킹·거절·비율 분리 결과."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    original_text: str
    masked_text: str
    slots: tuple[MaskedAmountSlot, ...] = ()
    unit_rejections: tuple[NonEmpty, ...] = ()
    percent_refs: tuple[PercentReferenceItem, ...] = ()


def _infer_unit(raw_text: str) -> AmountUnit:
    if "조" in raw_text:
        return AmountUnit.KRW_TRILLION
    if "억" in raw_text:
        return AmountUnit.KRW_100M
    if "백만" in raw_text:
        return AmountUnit.KRW_MILLION
    if "천만" in raw_text or "만" in raw_text or "천원" in raw_text:
        return AmountUnit.KRW_THOUSAND
    if "원" in raw_text:
        return AmountUnit.KRW_1
    return AmountUnit.UNKNOWN


def _split_range_strings(raw_text: str, is_range: bool) -> tuple[str | None, str | None]:
    if not is_range:
        return None, None
    parts = _RANGE_SEP_RE.split(raw_text, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    return raw_text, raw_text


def _build_slot(item: ExtractedAmount, placeholder_id: str) -> MaskedAmountSlot:
    if item.krw_thousand_min is None or item.krw_thousand_max is None:
        raise ValueError(f"금액 값이 비어 있는 항목은 슬롯으로 변환할 수 없습니다: {item.raw_text}")
    min_str, max_str = _split_range_strings(item.raw_text, item.is_range)
    return MaskedAmountSlot(
        placeholder_id=placeholder_id,
        raw_text=item.raw_text,
        start=item.start,
        end=item.end,
        amount_str=item.raw_text,
        amount_min_str=min_str,
        amount_max_str=max_str,
        unit=_infer_unit(item.raw_text),
        krw_thousand_min=item.krw_thousand_min,
        krw_thousand_max=item.krw_thousand_max,
        is_range=item.is_range,
        explicit_sign=item.explicit_sign,
        is_approximate=item.is_approximate,
        resolution_krw_thousand=item.resolution_krw_thousand,
    )


def _infer_percent_direction(
    text: str,
    end: int,
    explicit_sign: Literal[1, -1] | None,
) -> AmountDirection:
    if explicit_sign == -1:
        return AmountDirection.DECREASE
    if explicit_sign == 1:
        return AmountDirection.INCREASE
    window = text[end:end + 12]
    if any(cue in window for cue in _DECREASE_CUES):
        return AmountDirection.DECREASE
    if any(cue in window for cue in _INCREASE_CUES):
        return AmountDirection.INCREASE
    return AmountDirection.NEUTRAL


def _infer_percent_base(text: str, start: int) -> str | None:
    before = text[max(0, start - 15):start]
    if "계획" in before or "예산" in before:
        return "PLAN"
    if "전년" in before or "YoY" in before or "yoy" in before:
        return "PY"
    if "전월" in before or "MoM" in before or "mom" in before:
        return "PM"
    return None


def _is_occupied(start: int, end: int, bitmap: bytearray) -> bool:
    return 1 in bitmap[start:end]


def _mark_occupied(start: int, end: int, bitmap: bytearray) -> None:
    bitmap[start:end] = b"\x01" * (end - start)


def _extract_foreign_currency_matches(
    text: str,
    occupied: bytearray,
) -> tuple[list[tuple[int, int, str]], list[str]]:
    replacements: list[tuple[int, int, str]] = []
    rejections: list[str] = []
    for match in _FOREIGN_CURR_RE.finditer(text):
        start, end = match.start(), match.end()
        if _is_occupied(start, end, occupied):
            continue
        _mark_occupied(start, end, occupied)
        rejections.append(f"UNSUPPORTED_CURRENCY:{text[start:end]}")
        replacements.append((start, end, EXCLUDED_AMOUNT_TOKEN))
    return replacements, rejections


def _extract_amount_slots(
    text: str,
    doc_index: int,
    occupied: bytearray,
) -> tuple[list[MaskedAmountSlot], list[tuple[int, int, str]], list[str]]:
    slots: list[MaskedAmountSlot] = []
    replacements: list[tuple[int, int, str]] = []
    rejections: list[str] = []
    for item in extract_amounts(text):
        if _is_occupied(item.start, item.end, occupied):
            continue
        _mark_occupied(item.start, item.end, occupied)
        if item.unit_ambiguous:
            rejections.append(f"UNIT_AMBIGUOUS:{item.raw_text}")
            replacements.append((item.start, item.end, EXCLUDED_AMOUNT_TOKEN))
            continue
        if item.is_rounded:
            rejections.append(f"NON_INTEGER_KRW_THOUSAND:{item.raw_text}")
            replacements.append((item.start, item.end, EXCLUDED_AMOUNT_TOKEN))
            continue
        placeholder_id = f"DOC_{doc_index:02d}:AMT_{len(slots) + 1:02d}"
        slots.append(_build_slot(item, placeholder_id))
        replacements.append((item.start, item.end, placeholder_id))
    return slots, replacements, rejections


def _to_percent_ref(text: str, item: ExtractedPercent) -> PercentReferenceItem:
    return PercentReferenceItem(
        raw_text=item.raw_text,
        percent_str=item.raw_text,
        direction=_infer_percent_direction(text, item.end, item.explicit_sign),
        percent_base=_infer_percent_base(text, item.start),
    )


def _extract_percent_matches(
    text: str,
    occupied: bytearray,
) -> tuple[list[tuple[int, int, str]], list[PercentReferenceItem]]:
    replacements: list[tuple[int, int, str]] = []
    refs: list[PercentReferenceItem] = []
    for item in extract_percent_mentions(text):
        if _is_occupied(item.start, item.end, occupied):
            continue
        _mark_occupied(item.start, item.end, occupied)
        refs.append(_to_percent_ref(text, item))
        replacements.append((item.start, item.end, PERCENT_REF_TOKEN))
    return replacements, refs


def _is_monetary_like_residual(num_text: str, unit_text: str | None) -> bool:
    if unit_text:
        return True
    if "," in num_text:
        return True
    integer_part = num_text.split(".", 1)[0]
    return len(integer_part) >= 5


def _has_counter_suffix(text: str, end: int, unit_text: str | None) -> bool:
    stripped = unit_text.strip() if unit_text else None
    if stripped in ("만", "천"):
        return bool(_COUNTER_AFTER_SPACED_RE.match(text[end:end + 12]))
    if stripped is None:
        return bool(_COUNTER_AFTER_ATTACHED_RE.match(text[end:end + 10]))
    return False


def _mark_allowed_non_monetary(
    text: str,
    occupied: bytearray,
    allowed: bytearray,
) -> list[tuple[int, int, str]]:
    replacements: list[tuple[int, int, str]] = []
    for match in _NON_MONETARY_RE.finditer(text):
        start, end = match.start(), match.end()
        _mark_occupied(start, end, allowed)
        for big in _BIG_NUM_RE.finditer(text, start, end):
            b_start, b_end = big.start(), big.end()
            if _is_occupied(b_start, b_end, occupied):
                continue
            _mark_occupied(b_start, b_end, occupied)
            replacements.append((b_start, b_end, NUMBER_TOKEN))
    for match in _ALNUM_IDENT_RE.finditer(text):
        _mark_occupied(match.start(), match.end(), allowed)
    return replacements


def _extract_unparsed_number_matches(
    text: str,
    occupied: bytearray,
) -> tuple[list[tuple[int, int, str]], list[str]]:
    allowed = bytearray(occupied)
    replacements = _mark_allowed_non_monetary(text, occupied, allowed)
    rejections: list[str] = []
    for match in _RESIDUAL_NUM_RE.finditer(text):
        start, end = match.start(), match.end()
        if _is_occupied(start, end, allowed):
            continue
        _mark_occupied(start, end, occupied)
        _mark_occupied(start, end, allowed)
        unit_text = match.group("unit")
        if _has_counter_suffix(text, end, unit_text) or not _is_monetary_like_residual(
            match.group("num"), unit_text
        ):
            replacements.append((start, end, NUMBER_TOKEN))
        else:
            rejections.append(f"UNPARSED_NUMBER:{text[start:end]}")
            replacements.append((start, end, EXCLUDED_AMOUNT_TOKEN))
    return replacements, rejections


def _apply_replacements(text: str, replacements: list[tuple[int, int, str]]) -> str:
    if not replacements:
        return text
    ordered = sorted(replacements, key=lambda span: span[0])
    chunks: list[str] = []
    cursor = 0
    for start, end, token in ordered:
        chunks.append(text[cursor:start])
        chunks.append(token)
        cursor = end
    chunks.append(text[cursor:])
    return "".join(chunks)


def mask_explanation_amounts(text: str, *, doc_index: int = 1) -> MaskingResult:
    """소명 본문의 금액 표현을 `DOC_nn:AMT_nn`으로 마스킹하고 외화·거절·비율·잔존 숫자를 분리한다."""
    if doc_index < 1:
        raise ValueError("doc_index는 1 이상의 정수여야 합니다")
    occupied = bytearray(len(text))
    fx_repls, fx_rejs = _extract_foreign_currency_matches(text, occupied)
    slots, amt_repls, amt_rejs = _extract_amount_slots(text, doc_index, occupied)
    pct_repls, percent_refs = _extract_percent_matches(text, occupied)
    rem_repls, rem_rejs = _extract_unparsed_number_matches(text, occupied)

    replacements = fx_repls + amt_repls + pct_repls + rem_repls
    unit_rejections = fx_rejs + amt_rejs + rem_rejs
    return MaskingResult(
        original_text=text,
        masked_text=_apply_replacements(text, replacements),
        slots=tuple(slots),
        unit_rejections=tuple(unit_rejections),
        percent_refs=tuple(percent_refs),
    )
