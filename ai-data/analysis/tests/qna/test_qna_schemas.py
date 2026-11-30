"""4.6.6(CELL-191) QnA 공동 경계 스키마(`qna/schemas.py`) 단위 테스트."""
from __future__ import annotations

from decimal import Decimal

from pydantic import ValidationError
import pytest

from contracts import ApprovalStatus, BoundSlot, SlotDirection, SlotFavorability
from qna.schemas import (
    AnswerPayload,
    ClarificationPayload,
    ClarificationSlot,
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FinalQnAResponse,
    LedgerFact,
    MaskedEvidenceItem,
    Provenance,
    RefusalCode,
    RefusalPayload,
    ResponseType,
    VerificationErrorCode,
    VerificationResult,
    VerificationViolation,
    format_fact_placeholder,
)


def _sample_slot(slot_id: str = "REV_GAP", formatted: str = "-12.50억원") -> BoundSlot:
    return BoundSlot(
        slot_id=slot_id,
        formatted=formatted,
        amount_krw_thousand=-1_250_000,
        rate_decimal=Decimal("-0.0850"),
        unit="억원",
        numeric_direction=SlotDirection.DOWN,
        business_favorability=SlotFavorability.UNFAVORABLE,
        semantic_hint="매출 갭",
    )


def _sample_provenance(
    org_id: str = "ORG_01",
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
) -> Provenance:
    return Provenance(
        org_id=org_id,
        org_name="1사업부",
        account_code="4100",
        account_name="매출액",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=approval_status,
        source_row_id="ROW-101",
    )


def test_format_fact_placeholder_valid_and_invalid() -> None:
    assert format_fact_placeholder("F_0001") == "⟨F_0001⟩"
    assert format_fact_placeholder("F_REV_GAP") == "⟨F_REV_GAP⟩"

    with pytest.raises(ValueError):
        format_fact_placeholder("REV_GAP")
    with pytest.raises(ValueError):
        format_fact_placeholder("F_1")


def test_fact_ledger_unique_ids_and_lookup() -> None:
    fact = LedgerFact(fact_id="F_0001", slot=_sample_slot(), provenance=_sample_provenance())
    ledger = FactLedger(facts=(fact,))
    assert ledger.get("F_0001") == fact
    assert ledger.get("F_9999") is None
    assert ledger.fact_ids() == frozenset({"F_0001"})

    with pytest.raises(ValidationError):
        FactLedger(facts=(fact, fact))


def test_evidence_store_unique_keys_and_no_raw_text_in_repr() -> None:
    secret_sentence = "대외비 합성 소명 원문 30억원 집행 내역입니다."
    doc1 = EvidenceDocument(
        ref_alias="REF-01",
        doc_id="DOC-REAL-001",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        sentences=(secret_sentence,),
    )
    store = EvidenceStore(documents=(doc1,))

    assert store.get_by_ref("REF-01") == doc1
    assert store.get_by_doc_id("DOC-REAL-001") == doc1
    assert doc1.get_sentence(0) == secret_sentence
    assert doc1.get_sentence(1) is None

    # 원문 저장소는 repr·str·f-string 어디에도 원문을 남기지 않아야 한다
    assert secret_sentence not in repr(doc1)
    assert secret_sentence not in str(doc1)
    assert secret_sentence not in f"{doc1}"
    assert secret_sentence not in repr(store)
    assert secret_sentence not in str(store)
    assert secret_sentence not in f"{store}"

    masked_item = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=("신규 프로모션 집행으로 [AMT_01] 증가했습니다.",),
    )
    assert masked_item.ref_alias == "REF-01"

    dup_ref = doc1.model_copy(update={"doc_id": "DOC-REAL-002"})
    with pytest.raises(ValidationError):
        EvidenceStore(documents=(doc1, dup_ref))

    dup_doc = doc1.model_copy(update={"ref_alias": "REF-02"})
    with pytest.raises(ValidationError):
        EvidenceStore(documents=(doc1, dup_doc))


def test_approval_status_is_required_fail_closed() -> None:
    """Provenance와 EvidenceDocument는 approval_status 누락 시 APPROVED로 열리지 않고 거부한다."""
    with pytest.raises(ValidationError):
        Provenance(  # type: ignore[call-arg]
            org_id="ORG_01",
            org_name="1사업부",
            account_code="4100",
            account_name="매출액",
            year_month="2026-09",
            version_id="v2.1",
        )
    with pytest.raises(ValidationError):
        EvidenceDocument(  # type: ignore[call-arg]
            ref_alias="REF-01",
            doc_id="DOC-001",
            org_id="ORG_01",
            org_name="1사업부",
            account_code="5200",
            account_name="판촉비",
            year_month="2026-09",
            version_id="v2.1",
        )


def test_final_qna_response_single_branch_validation() -> None:
    clarify = FinalQnAResponse(
        response_type=ResponseType.CLARIFY,
        clarification=ClarificationPayload(
            missing_slots=(ClarificationSlot.YEAR_MONTH,),
            question="조회하실 기준 연월을 알려 주세요.",
            suggested_options=("2026-09", "2026-10"),
        ),
    )
    assert clarify.response_type is ResponseType.CLARIFY

    refuse = FinalQnAResponse(
        response_type=ResponseType.REFUSE,
        refusal=RefusalPayload(
            refusal_code=RefusalCode.PERMISSION_DENIED,
            message="조회 권한이 없는 조직입니다.",
        ),
    )
    assert refuse.response_type is ResponseType.REFUSE

    # ANSWER 타입에 payload 누락 또는 중복 설정 시 거부
    with pytest.raises(ValidationError):
        FinalQnAResponse(response_type=ResponseType.ANSWER)
    with pytest.raises(ValidationError):
        FinalQnAResponse(
            response_type=ResponseType.REFUSE,
            refusal=refuse.refusal,
            clarification=clarify.clarification,
        )


def test_verification_result_consistency() -> None:
    ans = AnswerPayload(
        summary="요약",
        base_version_id="v2.1",
        included_statuses=(ApprovalStatus.APPROVED,),
        findings=(),
        citations=(),
    )
    ok = VerificationResult(passed=True, rendered_answer=ans, used_fact_ids=("F_0001",))
    assert ok.passed is True

    with pytest.raises(ValidationError):
        VerificationResult(passed=True)
    with pytest.raises(ValidationError):
        VerificationResult(passed=False)
    with pytest.raises(ValidationError):
        VerificationResult(
            passed=True,
            rendered_answer=ans,
            violations=(
                VerificationViolation(
                    code=VerificationErrorCode.POLICY,
                    field="summary",
                    detail="error",
                ),
            ),
        )
