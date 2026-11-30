"""P2 F5 마스킹 금액 구조 라벨링 및 1:1·부호 충돌 검증 모듈 (담당 B · FR-M6-14 · CELL-207).

LLM은 원문 숫자를 전혀 보지 않고 `DOC_nn:AMT_nn` 자리표시자가 치환된 문장만 받아
방향(`INCREASE`/`DECREASE`/`NEUTRAL`), 소계·중복 여부, 부모 참조, 변동 성격, 회수월만 판정한다.
금액 바인딩·1:1 전단사·부모 순환·부호-방향 충돌 차단은 100% Python 결정론으로 수행한다.
"""
from __future__ import annotations

import hashlib
from typing import Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator

from contracts import AmountDirection, ImpactNature, MentionedAmountItem, SheetType, YearMonth
from llm_client import LLMBudgetExceeded, LLMClient
from reconcile.masking import MaskedAmountSlot, MaskingResult

SYSTEM_PROMPT = """당신은 한국어 재무 실적 소명 문장의 금액 자리표시자(`DOC_nn:AMT_nn`) 구조를 판정하는 분석기입니다.

규칙:
1. 숫자를 추측하거나 생성하지 말고, 입력에 주어진 모든 `DOC_nn:AMT_nn` 자리표시자를 정확히 1회씩만 반환합니다.
2. `direction`은 손익 유불리가 아니라 해당 계정 수치의 증감 방향입니다.
   - 비용 절감·이연·환입·미집행으로 계정 금액이 줄어들면 `DECREASE`입니다.
   - 매출 증가·비용 초과 집행으로 계정 금액이 늘어나면 `INCREASE`입니다.
   - 연간 예산·기준 모수 등 변동액이 아닌 비교 기준치는 `NEUTRAL`이며 `is_duplicate_or_subtotal=true`입니다.
3. 자리표시자 바깥의 명시 부호(`-`, `−`, `△`, `▲`는 감소, `+`는 증가)를 반드시 존중합니다.
4. 상위 소계·재진술 판별:
   - 선행 총괄 + 괄호 내역(예: `총 DOC_01:AMT_01 초과(A DOC_02:AMT_02, B DOC_03:AMT_03)`): 상위 항목은 `is_duplicate_or_subtotal=true`, 하위 내역은 `parent_placeholder_id`에 상위 ID를 지정합니다.
   - 후행 합계(예: `A DOC_01:AMT_01, B DOC_02:AMT_02 합계 DOC_03:AMT_03`): 합계 항목은 `is_duplicate_or_subtotal=true`, 하위 내역은 합계 ID를 부모로 지정합니다.
   - 독립 병렬 열거는 모두 `is_duplicate_or_subtotal=false`, `parent_placeholder_id=null`입니다.
5. Evidence-First: 각 항목의 `structural_cue`에 `masked_text`에서 근거가 되는 30자 이내 원문 구절을 먼저 인용합니다.
6. 동어반복·추상 사유만 있으면 `impact_nature`는 `판단불가`로 둡니다.
7. 회수/역분개 예정 연월이 명시된 경우에만 `expected_reversal_month`를 `YYYY-MM` 형식으로 채우고, 없으면 `null`로 둡니다."""

# 05 리서치 §2 기준 6종 Few-shot (100% 신규 가상 합성 문장, 확인 세트 문장 미사용)
FEW_SHOT_BLOCK = """예시 1 (선행 상위 소계 + 괄호 내역):
입력: "총 DOC_01:AMT_01 증가(해외 전시회 DOC_02:AMT_02, 물류 운임 DOC_03:AMT_03)."
출력:
- DOC_01:AMT_01 | structural_cue="총 DOC_01:AMT_01 증가" | direction=INCREASE | is_duplicate_or_subtotal=true | parent=null | nature=일회성
- DOC_02:AMT_02 | structural_cue="해외 전시회 DOC_02:AMT_02" | direction=INCREASE | is_duplicate_or_subtotal=false | parent=DOC_01:AMT_01 | nature=일회성
- DOC_03:AMT_03 | structural_cue="물류 운임 DOC_03:AMT_03" | direction=INCREASE | is_duplicate_or_subtotal=false | parent=DOC_01:AMT_01 | nature=구조적_경상

예시 2 (비용 절감·이연 — 손익 유리여도 계정 DECREASE, 회수월 미기재):
입력: "장비 유지보수 일정 지연으로 DOC_01:AMT_01 집행 이연됨."
출력:
- DOC_01:AMT_01 | structural_cue="DOC_01:AMT_01 집행 이연됨" | direction=DECREASE | is_duplicate_or_subtotal=false | parent=null | nature=시점차_이연 | reversal=null

예시 3 (근사 범위 이연 + 회수월 명시):
입력: "신규 프로젝트 검수 지연으로 약 DOC_01:AMT_01 매출 이연, 2026-10 회수 예정."
출력:
- DOC_01:AMT_01 | structural_cue="약 DOC_01:AMT_01 매출 이연" | direction=DECREASE | is_duplicate_or_subtotal=false | parent=null | nature=시점차_이연 | reversal=2026-10

예시 4 (후행 합계 재진술 + 혼합 방향):
입력: "신규 고객 수주 +DOC_01:AMT_01, 구모델 단종 -DOC_02:AMT_02로 순증 DOC_03:AMT_03."
출력:
- DOC_01:AMT_01 | structural_cue="신규 고객 수주 +DOC_01:AMT_01" | direction=INCREASE | is_duplicate_or_subtotal=false | parent=DOC_03:AMT_03 | nature=구조적_경상
- DOC_02:AMT_02 | structural_cue="구모델 단종 -DOC_02:AMT_02" | direction=DECREASE | is_duplicate_or_subtotal=false | parent=DOC_03:AMT_03 | nature=구조적_경상
- DOC_03:AMT_03 | structural_cue="순증 DOC_03:AMT_03" | direction=INCREASE | is_duplicate_or_subtotal=true | parent=null | nature=구조적_경상

예시 5 (동어반복·추상 사유 → 판단불가):
입력: "당월 실적 변동에 따라 DOC_01:AMT_01 차이 발생."
출력:
- DOC_01:AMT_01 | structural_cue="DOC_01:AMT_01 차이 발생" | direction=NEUTRAL | is_duplicate_or_subtotal=false | parent=null | nature=판단불가

예시 6 (연간 예산 기준 모수 → NEUTRAL + 소계/중복 제외):
입력: "연간 판촉 예산 DOC_01:AMT_01 중 당월 캠페인 추가 집행 DOC_02:AMT_02."
출력:
- DOC_01:AMT_01 | structural_cue="연간 판촉 예산 DOC_01:AMT_01 중" | direction=NEUTRAL | is_duplicate_or_subtotal=true | parent=null | nature=판단불가
- DOC_02:AMT_02 | structural_cue="캠페인 추가 집행 DOC_02:AMT_02" | direction=INCREASE | is_duplicate_or_subtotal=false | parent=null | nature=일회성"""


class LabelingError(RuntimeError):
    """F5 금액 구조 라벨링 단계 오류 기본 예외."""


class SignDirectionConflictError(LabelingError):
    """원문 명시 부호와 LLM 판정 방향이 충돌할 때 발생."""

    def __init__(self, reasons: Sequence[str]) -> None:
        self.reasons: tuple[str, ...] = tuple(reasons)
        super().__init__("; ".join(self.reasons))


class LabelingProtocolError(LabelingError):
    """LLM Envelope 거절·절단, 1:1 전단사 위반, 부모 참조/순환 오류 시 발생."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


class _LabeledSlotPayload(BaseModel):
    """LLM Structured Output 항목 1건 (Evidence-First 필드 순서)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    placeholder_id: str = Field(min_length=1)
    structural_cue: str
    direction: AmountDirection
    is_duplicate_or_subtotal: bool
    parent_placeholder_id: str | None = None
    impact_nature: ImpactNature = ImpactNature.UNKNOWN
    expected_reversal_month: YearMonth | None = None

    @field_validator("structural_cue", mode="before")
    @classmethod
    def _truncate_structural_cue(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()[:30]
        return value

    @field_validator("expected_reversal_month", mode="before")
    @classmethod
    def _normalize_blank_reversal_month(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value


class _LabelingEnvelope(BaseModel):
    """LLM Structured Output 응답 Envelope."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    refusal: str | None = None
    incomplete: bool = False
    items: tuple[_LabeledSlotPayload, ...] = ()


USER_PROMPT_TEMPLATE = (
    "{few_shot}\n\n"
    "---\n"
    "{context_header}"
    "마스킹된 소명 본문:\n{masked_text}\n\n"
    "라벨링 대상 자리표시자 목록 (정확히 1회씩 반환):\n{placeholder_lines}"
)


def prompt_and_fewshot_sha256() -> str:
    """라벨링 시스템 프롬프트 + Few-shot + 사용자 프롬프트 틀의 결정론적 SHA-256 해시를 반환한다."""
    payload = f"{SYSTEM_PROMPT}\n---\n{FEW_SHOT_BLOCK}\n---\n{USER_PROMPT_TEMPLATE}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _build_user_prompt(
    masking_result: MaskingResult,
    account_name: str | None,
    sheet_type: SheetType | None,
) -> str:
    placeholder_lines = "\n".join(f"- {slot.placeholder_id}" for slot in masking_result.slots)
    context_parts: list[str] = []
    if sheet_type is not None:
        context_parts.append(f"손익 구분: {sheet_type.value}")
    if account_name:
        context_parts.append(f"계정명: {account_name}")
    context_header = ("\n".join(context_parts) + "\n") if context_parts else ""
    return USER_PROMPT_TEMPLATE.format(
        few_shot=FEW_SHOT_BLOCK,
        context_header=context_header,
        masked_text=masking_result.masked_text,
        placeholder_lines=placeholder_lines,
    )


def _call_labeling_llm(
    user_prompt: str,
    llm_client: LLMClient,
) -> _LabelingEnvelope:
    try:
        envelope = llm_client.call_structured(
            user_prompt,
            _LabelingEnvelope,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.0,
        )
    except LLMBudgetExceeded:
        raise
    except Exception as exc:
        raise LabelingProtocolError("ENVELOPE_ERROR", f"{type(exc).__name__}: {exc}") from exc

    if envelope.refusal:
        raise LabelingProtocolError("ENVELOPE_REFUSAL", envelope.refusal)
    if envelope.incomplete:
        raise LabelingProtocolError("ENVELOPE_INCOMPLETE", "LLM 응답이 최대 토큰으로 절단되었습니다")
    return envelope


def _validate_bijection(
    expected_ids: tuple[str, ...],
    items: tuple[_LabeledSlotPayload, ...],
) -> dict[str, _LabeledSlotPayload]:
    returned_ids = [item.placeholder_id for item in items]
    if len(set(returned_ids)) != len(returned_ids):
        raise LabelingProtocolError("REJECT_DUPLICATE_PLACEHOLDER", f"중복 자리표시자: {returned_ids}")
    if set(returned_ids) != set(expected_ids):
        missing = sorted(set(expected_ids) - set(returned_ids))
        extra = sorted(set(returned_ids) - set(expected_ids))
        raise LabelingProtocolError(
            "REJECT_PLACEHOLDER_MISMATCH",
            f"1:1 불일치 (누락={missing}, 초과={extra})",
        )
    return {item.placeholder_id: item for item in items}


def _validate_parent_graph(
    by_id: dict[str, _LabeledSlotPayload],
) -> set[str]:
    parent_map: dict[str, str] = {}
    for pid, payload in by_id.items():
        parent_id = payload.parent_placeholder_id
        if parent_id is None:
            continue
        if parent_id == pid:
            raise LabelingProtocolError("REJECT_CYCLIC_PARENT_REF", f"자기 참조 순환: {pid}")
        if parent_id not in by_id:
            raise LabelingProtocolError("REJECT_INVALID_PARENT_REF", f"존재하지 않는 부모: {parent_id}")
        parent_map[pid] = parent_id

    max_hops = len(by_id) + 1
    for start_id in parent_map:
        visited = {start_id}
        curr = parent_map.get(start_id)
        for _ in range(max_hops):
            if curr is None:
                break
            if curr in visited:
                raise LabelingProtocolError("REJECT_CYCLIC_PARENT_REF", f"부모 순환 감지: {start_id} -> {curr}")
            visited.add(curr)
            curr = parent_map.get(curr)

    return set(parent_map.values())


def _check_sign_direction_conflicts(
    slots: tuple[MaskedAmountSlot, ...],
    by_id: dict[str, _LabeledSlotPayload],
) -> None:
    conflicts: list[str] = []
    for slot in slots:
        direction = by_id[slot.placeholder_id].direction
        if slot.explicit_sign == -1 and direction is AmountDirection.INCREASE:
            conflicts.append(
                f"REJECT_SIGN_DIRECTION_CONFLICT:{slot.placeholder_id}:explicit=-1,direction=INCREASE"
            )
        elif slot.explicit_sign == 1 and direction is AmountDirection.DECREASE:
            conflicts.append(
                f"REJECT_SIGN_DIRECTION_CONFLICT:{slot.placeholder_id}:explicit=+1,direction=DECREASE"
            )
    if conflicts:
        raise SignDirectionConflictError(conflicts)


def _effective_sign(slot: MaskedAmountSlot, direction: AmountDirection) -> int:
    if direction is AmountDirection.DECREASE:
        return -1
    if direction is AmountDirection.INCREASE:
        return 1
    return slot.explicit_sign if slot.explicit_sign is not None else 1


def _bind_mentioned_item(
    slot: MaskedAmountSlot,
    payload: _LabeledSlotPayload,
    promoted_parents: set[str],
) -> MentionedAmountItem:
    eff_sign = _effective_sign(slot, payload.direction)
    reversal = payload.expected_reversal_month.strip() if payload.expected_reversal_month else None
    is_subtotal = payload.is_duplicate_or_subtotal or (slot.placeholder_id in promoted_parents)

    if slot.is_range:
        bound_a = slot.krw_thousand_min * eff_sign
        bound_b = slot.krw_thousand_max * eff_sign
        norm_val: int | None = None
        norm_min: int | None = min(bound_a, bound_b)
        norm_max: int | None = max(bound_a, bound_b)
    else:
        norm_val = slot.krw_thousand_min * eff_sign
        norm_min = None
        norm_max = None

    return MentionedAmountItem(
        raw_text=slot.raw_text,
        amount_str=slot.amount_str,
        unit=slot.unit,
        direction=payload.direction,
        is_duplicate_or_subtotal=is_subtotal,
        normalized_krw_thousand=norm_val,
        is_approximate=slot.is_approximate,
        expected_reversal_month=reversal or None,
        normalized_min_krw_thousand=norm_min,
        normalized_max_krw_thousand=norm_max,
        impact_nature=payload.impact_nature,
        amount_min_str=slot.amount_min_str,
        amount_max_str=slot.amount_max_str,
        placeholder_id=slot.placeholder_id,
    )


def label_masked_amounts(
    masking_result: MaskingResult,
    llm_client: LLMClient,
    *,
    account_name: str | None = None,
    sheet_type: SheetType | None = None,
) -> tuple[MentionedAmountItem, ...]:
    """마스킹된 금액 슬롯을 LLM으로 구조 라벨링하고 Python 검증·바인딩 후 반환한다."""
    if not masking_result.slots:
        return ()

    user_prompt = _build_user_prompt(masking_result, account_name, sheet_type)
    envelope = _call_labeling_llm(user_prompt, llm_client)
    expected_ids = tuple(slot.placeholder_id for slot in masking_result.slots)
    by_id = _validate_bijection(expected_ids, envelope.items)
    promoted_parents = _validate_parent_graph(by_id)
    _check_sign_direction_conflicts(masking_result.slots, by_id)

    return tuple(
        _bind_mentioned_item(slot, by_id[slot.placeholder_id], promoted_parents)
        for slot in masking_result.slots
    )
