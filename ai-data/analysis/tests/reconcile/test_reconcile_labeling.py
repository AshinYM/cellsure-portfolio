"""P2 F5 금액 구조 라벨링·1:1·부호 충돌 검증(`reconcile/labeling.py`) 오프라인 단위 테스트."""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

from contracts import AmountDirection, ImpactNature, SheetType
from llm_client import LLMBudgetExceeded, LLMClient
from reconcile.labeling import (
    LabelingProtocolError,
    SignDirectionConflictError,
    label_masked_amounts,
    prompt_and_fewshot_sha256,
)
from reconcile.masking import mask_explanation_amounts

ANALYSIS_ROOT = Path(__file__).resolve().parents[2]


def _make_mock_client(
    payload: dict[str, Any] | Exception,
    captured: list[tuple[str, str | None]] | None = None,
    *,
    max_calls: int = 20,
) -> LLMClient:
    def _handler(prompt: str, response_model: type[Any], system_prompt: str | None) -> Any:
        if captured is not None:
            captured.append((prompt, system_prompt))
        if isinstance(payload, Exception):
            raise payload
        return response_model.model_validate(payload)

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=max_calls)


def test_zero_slots_skips_llm_call_completely() -> None:
    masked = mask_explanation_amounts("금액 기재 없이 정성 사유만 작성됨. 계획 대비 10% 상승.")
    client = _make_mock_client(RuntimeError("호출되면 안 됩니다"))

    items = label_masked_amounts(masked, client)

    assert items == ()
    assert client.usage_summary().calls == 0


def test_llm_input_never_contains_raw_monetary_numbers() -> None:
    masked = mask_explanation_amounts("해외 행사 15억 집행, 예비비 3천 및 소액 1,234원, 비율 12.5% 반영.")
    captured: list[tuple[str, str | None]] = []
    client = _make_mock_client(
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "해외 행사 DOC_01:AMT_01 집행",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "impact_nature": "일회성",
                }
            ]
        },
        captured=captured,
    )

    items = label_masked_amounts(masked, client, account_name="판촉비", sheet_type=SheetType.OPEX)

    assert len(items) == 1
    assert client.usage_summary().calls == 1
    user_prompt, _ = captured[0]
    for forbidden in ("15억", "1500000", "3천", "1,234", "12.5%"):
        assert forbidden not in user_prompt


def test_happy_path_single_and_negative_range_binding() -> None:
    masked = mask_explanation_amounts("수주 증가 +12억, 검수 지연으로 약 18~22억 매출 이연(2026-10 회수).")
    client = _make_mock_client(
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "수주 증가 +DOC_01:AMT_01",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "impact_nature": "구조적_경상",
                    "expected_reversal_month": "   ",
                },
                {
                    "placeholder_id": "DOC_01:AMT_02",
                    "structural_cue": "약 DOC_01:AMT_02 매출 이연",
                    "direction": "DECREASE",
                    "is_duplicate_or_subtotal": False,
                    "impact_nature": "시점차_이연",
                    "expected_reversal_month": "2026-10",
                },
            ]
        }
    )

    items = label_masked_amounts(masked, client)

    assert len(items) == 2
    assert items[0].normalized_krw_thousand == 1_200_000
    assert items[0].normalized_min_krw_thousand is None
    assert items[0].expected_reversal_month is None
    assert items[1].normalized_krw_thousand is None
    assert items[1].normalized_min_krw_thousand == -2_200_000
    assert items[1].normalized_max_krw_thousand == -1_800_000
    assert items[1].is_approximate is True
    assert items[1].expected_reversal_month == "2026-10"
    assert items[1].impact_nature is ImpactNature.TIMING


def test_envelope_refusal_incomplete_and_runtime_error_raise_protocol_error() -> None:
    masked = mask_explanation_amounts("매출 5억 증가.")

    with pytest.raises(LabelingProtocolError) as exc_refusal:
        label_masked_amounts(masked, _make_mock_client({"refusal": "정책 거절", "items": []}))
    assert exc_refusal.value.code == "ENVELOPE_REFUSAL"

    with pytest.raises(LabelingProtocolError) as exc_incomplete:
        label_masked_amounts(masked, _make_mock_client({"incomplete": True, "items": []}))
    assert exc_incomplete.value.code == "ENVELOPE_INCOMPLETE"

    with pytest.raises(LabelingProtocolError) as exc_runtime:
        label_masked_amounts(masked, _make_mock_client(RuntimeError("LLM 안전 거부 발생: policy")))
    assert exc_runtime.value.code == "ENVELOPE_ERROR"


def test_invalid_reversal_month_format_raises_protocol_error() -> None:
    masked = mask_explanation_amounts("매출 5억 이연.")
    client = _make_mock_client(
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "매출 DOC_01:AMT_01 이연",
                    "direction": "DECREASE",
                    "is_duplicate_or_subtotal": False,
                    "impact_nature": "시점차_이연",
                    "expected_reversal_month": "다음 달",
                }
            ]
        }
    )

    with pytest.raises(LabelingProtocolError) as exc_info:
        label_masked_amounts(masked, client)
    assert exc_info.value.code == "ENVELOPE_ERROR"


def test_sdk_finish_reason_exceptions_are_wrapped_in_protocol_error() -> None:
    class _FakeLengthFinishReasonError(Exception):
        pass

    class _FakeContentFilterFinishReasonError(Exception):
        pass

    masked = mask_explanation_amounts("매출 5억 증가.")

    with pytest.raises(LabelingProtocolError) as exc_len:
        label_masked_amounts(masked, _make_mock_client(_FakeLengthFinishReasonError("max_tokens")))
    assert exc_len.value.code == "ENVELOPE_ERROR"
    assert "_FakeLengthFinishReasonError" in exc_len.value.detail

    with pytest.raises(LabelingProtocolError) as exc_filter:
        label_masked_amounts(masked, _make_mock_client(_FakeContentFilterFinishReasonError("content_filter")))
    assert exc_filter.value.code == "ENVELOPE_ERROR"
    assert "_FakeContentFilterFinishReasonError" in exc_filter.value.detail


def test_budget_exceeded_propagates_without_wrapping() -> None:
    masked = mask_explanation_amounts("매출 5억 증가.")
    client = _make_mock_client({"items": []}, max_calls=0)

    with pytest.raises(LLMBudgetExceeded):
        label_masked_amounts(masked, client)


def _slot_item(pid: str, direction: str = "INCREASE") -> dict[str, Any]:
    return {
        "placeholder_id": pid,
        "structural_cue": f"항목 {pid}",
        "direction": direction,
        "is_duplicate_or_subtotal": False,
    }


def test_bijection_rejects_duplicate_placeholder() -> None:
    masked = mask_explanation_amounts("A 3억, B 4억 증가.")
    dup_client = _make_mock_client({"items": [_slot_item("DOC_01:AMT_01"), _slot_item("DOC_01:AMT_01")]})

    with pytest.raises(LabelingProtocolError) as exc_dup:
        label_masked_amounts(masked, dup_client)
    assert exc_dup.value.code == "REJECT_DUPLICATE_PLACEHOLDER"


def test_bijection_rejects_missing_and_hallucinated_placeholders() -> None:
    masked = mask_explanation_amounts("A 3억, B 4억 증가.")

    missing_client = _make_mock_client({"items": [_slot_item("DOC_01:AMT_01")]})
    with pytest.raises(LabelingProtocolError) as exc_miss:
        label_masked_amounts(masked, missing_client)
    assert exc_miss.value.code == "REJECT_PLACEHOLDER_MISMATCH"

    hallucinated_client = _make_mock_client({"items": [_slot_item("DOC_01:AMT_01"), _slot_item("DOC_01:AMT_99")]})
    with pytest.raises(LabelingProtocolError) as exc_hall:
        label_masked_amounts(masked, hallucinated_client)
    assert exc_hall.value.code == "REJECT_PLACEHOLDER_MISMATCH"


def test_parent_reference_invalid_and_cycles_blocked() -> None:
    masked = mask_explanation_amounts("A 3억, B 4억, C 7억.")

    invalid_parent = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "A", "direction": "INCREASE",
                 "is_duplicate_or_subtotal": False, "parent_placeholder_id": "DOC_01:AMT_99"},
                {"placeholder_id": "DOC_01:AMT_02", "structural_cue": "B", "direction": "INCREASE",
                 "is_duplicate_or_subtotal": False},
                {"placeholder_id": "DOC_01:AMT_03", "structural_cue": "C", "direction": "INCREASE",
                 "is_duplicate_or_subtotal": True},
            ]
        }
    )
    with pytest.raises(LabelingProtocolError) as exc_inv:
        label_masked_amounts(masked, invalid_parent)
    assert exc_inv.value.code == "REJECT_INVALID_PARENT_REF"

    cycle_client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "A", "direction": "INCREASE",
                 "is_duplicate_or_subtotal": False, "parent_placeholder_id": "DOC_01:AMT_02"},
                {"placeholder_id": "DOC_01:AMT_02", "structural_cue": "B", "direction": "INCREASE",
                 "is_duplicate_or_subtotal": False, "parent_placeholder_id": "DOC_01:AMT_03"},
                {"placeholder_id": "DOC_01:AMT_03", "structural_cue": "C", "direction": "INCREASE",
                 "is_duplicate_or_subtotal": False, "parent_placeholder_id": "DOC_01:AMT_01"},
            ]
        }
    )
    with pytest.raises(LabelingProtocolError) as exc_cyc:
        label_masked_amounts(masked, cycle_client)
    assert exc_cyc.value.code == "REJECT_CYCLIC_PARENT_REF"


def test_parent_node_is_auto_promoted_to_subtotal() -> None:
    masked = mask_explanation_amounts("총 7억 증가(A 3억, B 4억).")
    client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "총 DOC_01:AMT_01",
                 "direction": "INCREASE", "is_duplicate_or_subtotal": False},
                {"placeholder_id": "DOC_01:AMT_02", "structural_cue": "A DOC_01:AMT_02",
                 "direction": "INCREASE", "is_duplicate_or_subtotal": False,
                 "parent_placeholder_id": "DOC_01:AMT_01"},
                {"placeholder_id": "DOC_01:AMT_03", "structural_cue": "B DOC_01:AMT_03",
                 "direction": "INCREASE", "is_duplicate_or_subtotal": False,
                 "parent_placeholder_id": "DOC_01:AMT_01"},
            ]
        }
    )

    items = label_masked_amounts(masked, client)

    assert items[0].is_duplicate_or_subtotal is True
    assert items[1].is_duplicate_or_subtotal is False
    assert items[2].is_duplicate_or_subtotal is False


def test_sign_direction_conflict_blocks_both_directions() -> None:
    neg_masked = mask_explanation_amounts("반품 △15억 반영.")
    neg_conflict_client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "반품 △DOC_01:AMT_01",
                 "direction": "INCREASE", "is_duplicate_or_subtotal": False}
            ]
        }
    )
    with pytest.raises(SignDirectionConflictError) as exc_neg:
        label_masked_amounts(neg_masked, neg_conflict_client)
    assert len(exc_neg.value.reasons) == 1
    assert "explicit=-1,direction=INCREASE" in exc_neg.value.reasons[0]

    pos_masked = mask_explanation_amounts("수주 +15억 반영.")
    pos_conflict_client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "수주 +DOC_01:AMT_01",
                 "direction": "DECREASE", "is_duplicate_or_subtotal": False}
            ]
        }
    )
    with pytest.raises(SignDirectionConflictError) as exc_pos:
        label_masked_amounts(pos_masked, pos_conflict_client)
    assert len(exc_pos.value.reasons) == 1
    assert "explicit=+1,direction=DECREASE" in exc_pos.value.reasons[0]


def test_compatible_explicit_negative_sign_applies_sign_once() -> None:
    masked = mask_explanation_amounts("비용 절감 -8억 반영.")
    client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "비용 절감 -DOC_01:AMT_01",
                 "direction": "DECREASE", "is_duplicate_or_subtotal": False}
            ]
        }
    )

    items = label_masked_amounts(masked, client)

    assert len(items) == 1
    assert items[0].direction is AmountDirection.DECREASE
    assert items[0].normalized_krw_thousand == -800_000


def test_neutral_direction_respects_explicit_negative_sign_and_defaults_positive() -> None:
    neg_masked = mask_explanation_amounts("기준치 -10억 대비 변동.")
    neg_client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "기준치 -DOC_01:AMT_01",
                 "direction": "NEUTRAL", "is_duplicate_or_subtotal": True}
            ]
        }
    )
    neg_items = label_masked_amounts(neg_masked, neg_client)
    assert neg_items[0].direction is AmountDirection.NEUTRAL
    assert neg_items[0].normalized_krw_thousand == -1_000_000

    pos_masked = mask_explanation_amounts("연간 예산 10억 기준.")
    pos_client = _make_mock_client(
        {
            "items": [
                {"placeholder_id": "DOC_01:AMT_01", "structural_cue": "연간 예산 DOC_01:AMT_01",
                 "direction": "NEUTRAL", "is_duplicate_or_subtotal": True}
            ]
        }
    )
    pos_items = label_masked_amounts(pos_masked, pos_client)
    assert pos_items[0].direction is AmountDirection.NEUTRAL
    assert pos_items[0].normalized_krw_thousand == 1_000_000


def test_structural_cue_over_30_chars_is_truncated_without_schema_max_length() -> None:
    from reconcile.labeling import _LabeledSlotPayload

    schema = _LabeledSlotPayload.model_json_schema()
    assert "maxLength" not in schema["properties"]["structural_cue"]

    long_cue = "해외 전시회 참가 및 신규 파트너사 공동 프로모션 집행으로 인한 DOC_01:AMT_01 증가"
    assert len(long_cue) > 30
    masked = mask_explanation_amounts("해외 전시회 5억 증가.")
    client = _make_mock_client(
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": long_cue,
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                }
            ]
        }
    )
    items = label_masked_amounts(masked, client)
    assert len(items) == 1
    assert items[0].normalized_krw_thousand == 500_000


def test_prompt_and_fewshot_sha256_is_deterministic_hex() -> None:
    digest_1 = prompt_and_fewshot_sha256()
    digest_2 = prompt_and_fewshot_sha256()

    assert digest_1 == digest_2
    assert len(digest_1) == 64
    assert all(ch in "0123456789abcdef" for ch in digest_1)


def test_reconcile_modules_do_not_import_audit_package() -> None:
    for filename in ("masking.py", "labeling.py"):
        source = (ANALYSIS_ROOT / "reconcile" / filename).read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("audit"), f"{filename} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("audit"), f"{filename} imports {node.module}"
