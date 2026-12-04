"""4.6.6(CELL-191) QnA 사후 검증기(`qna/verifier.py`) 단위 테스트 및 메타 테스트(`test_harness_has_teeth`)."""
from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
import time

import pytest

from contracts import ApprovalStatus, BoundSlot, SlotDirection, SlotFavorability
from qna.schemas import (
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FindingCategory,
    LedgerFact,
    Provenance,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    RefusalCode,
    ResponseType,
    VerificationErrorCode,
)
from qna import verifier as verifier_mod
from qna.verifier import (
    _has_unbound_numeral,
    build_fact_only_fallback,
    find_unbound_numerals,
    has_unbound_numeral,
    verify_and_render_answer,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[2]


def _make_fact(
    fact_id: str,
    formatted: str,
    *,
    org_id: str = "ORG_01",
    org_name: str = "1사업부",
    account_code: str = "5200",
    account_name: str = "판촉비",
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
    amount: int | None = 3_000_000,
    rate: Decimal | None = Decimal("0.1500"),
    unit: str = "억원",
) -> LedgerFact:
    slot = BoundSlot(
        slot_id=fact_id,
        formatted=formatted,
        amount_krw_thousand=amount,
        rate_decimal=rate,
        unit=unit,
        numeric_direction=SlotDirection.UP,
        business_favorability=SlotFavorability.UNFAVORABLE,
        semantic_hint=f"{org_name} {account_name} 갭",
    )
    prov = Provenance(
        org_id=org_id,
        org_name=org_name,
        account_code=account_code,
        account_name=account_name,
        year_month="2026-09",
        version_id="v2.1",
        approval_status=approval_status,
        source_row_id=f"ROW-{fact_id}",
    )
    return LedgerFact(fact_id=fact_id, slot=slot, provenance=prov)


def _make_fixture() -> tuple[FactLedger, EvidenceStore, QnAAnswerDraft]:
    ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", amount=3_000_000, unit="억원"),
            _make_fact("F_0002", "+15.0%", amount=None, rate=Decimal("0.1500"), unit="%"),
        )
    )
    store = EvidenceStore(
        documents=(
            EvidenceDocument(
                ref_alias="REF-01",
                doc_id="DOC-202609-001",
                org_id="ORG_01",
                org_name="1사업부",
                account_code="5200",
                account_name="판촉비",
                year_month="2026-09",
                version_id="v2.1",
                approval_status=ApprovalStatus.APPROVED,
                sentences=(
                    "신규 프로모션 집행으로 판촉비 30억원이 증가했습니다.",
                    "차월에는 정상 수준으로 복귀할 예정입니다.",
                ),
            ),
            EvidenceDocument(
                ref_alias="REF-02",
                doc_id="DB-PNL-202609-001",
                org_id="ORG_01",
                org_name="1사업부",
                account_code="5200",
                account_name="판촉비",
                year_month="2026-09",
                version_id="v2.1",
                approval_status=ApprovalStatus.APPROVED,
                sentences=(),
            ),
        )
    )
    draft = QnAAnswerDraft(
        evidence_notes=("1사업부 2026년 9월 판촉비 변동 확인",),
        summary_template="2026년 9월 1사업부 판촉비는 계획 대비 ⟨F_0001⟩(⟨F_0002⟩) 변동했습니다.",
        base_version_id="v2.1",
        findings=(
            QnAFindingDraft(
                category=FindingCategory.VARIANCE_DRIVER,
                template="K-IFRS 16·3PL 영향 없이 프로모션 집행으로 ⟨F_0001⟩ 변동(상위 1위, v2.1 기준).",
                citation_refs=("REF-01", "REF-02"),
            ),
        ),
        citations=(
            QnACitationSelection(ref_alias="REF-01", sentence_idx=0),
            QnACitationSelection(ref_alias="REF-02", sentence_idx=None),
        ),
    )
    return ledger, store, draft


def test_verifier_module_boundaries_and_function_length() -> None:
    """qna/verifier.py는 모든 함수가 50줄 미만이고, reconcile·audit·openai를 import하지 않는다."""
    source = (ANALYSIS_DIR / "qna" / "verifier.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            assert node.end_lineno is not None
            lines = node.end_lineno - node.lineno + 1
            assert lines < 50, f"{node.name} 함수가 {lines}줄입니다(50줄 미만 필요)"

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint({"reconcile", "audit", "openai", "llm_client"})


def test_verify_and_render_happy_path_with_server_bound_excerpt() -> None:
    """Placeholder 치환, ref_alias→doc_id 매핑, 서버 원문 발췌(숫자 포함)가 모두 통과한다."""
    ledger, store, draft = _make_fixture()
    res = verify_and_render_answer(draft, ledger, store, allowed_org_ids={"ORG_01"})

    assert res.passed is True
    assert res.violations == ()
    assert res.used_fact_ids == ("F_0001", "F_0002")
    assert res.rendered_answer is not None
    assert "+30.00억원" in res.rendered_answer.summary
    assert "+15.0%" in res.rendered_answer.summary
    assert res.rendered_answer.findings[0].citation_ids == ("DOC-202609-001", "DB-PNL-202609-001")
    # 서버 바인딩 발췌에 원문 숫자("30억원")가 있어도 UNBOUND_NUMERAL에 걸리지 않는다
    assert res.rendered_answer.citations[0].excerpt == "신규 프로모션 집행으로 판촉비 30억원이 증가했습니다."
    assert res.rendered_answer.citations[0].status_label is None
    assert res.rendered_answer.citations[1].excerpt == ""


def test_unapproved_and_rejected_with_valid_reason_and_labels() -> None:
    """미승인·반려 조회 허용 + 사유 + 라벨 충족 시 통과하고 발췌에 라벨을 자동 부착한다."""
    ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+10.00억원", amount=1_000_000, approval_status=ApprovalStatus.UNAPPROVED),
            _make_fact("F_0002", "-5.00억원", amount=-500_000, approval_status=ApprovalStatus.REJECTED),
        )
    )
    store = EvidenceStore(
        documents=(
            EvidenceDocument(
                ref_alias="REF-01",
                doc_id="DOC-UNAPP-1",
                org_id="ORG_01",
                org_name="1사업부",
                account_code="5200",
                account_name="판촉비",
                year_month="2026-09",
                version_id="v2.1-draft",
                approval_status=ApprovalStatus.UNAPPROVED,
                sentences=("가결산 기준 10억원 증가 추정.",),
            ),
            EvidenceDocument(
                ref_alias="REF-02",
                doc_id="DOC-REJ-1",
                org_id="ORG_01",
                org_name="1사업부",
                account_code="5200",
                account_name="판촉비",
                year_month="2026-09",
                version_id="v2.0-rej",
                approval_status=ApprovalStatus.REJECTED,
                sentences=("반려된 초안 5억원 조정.",),
            ),
        )
    )
    draft = QnAAnswerDraft(
        summary_template="[미승인] 초안 기준 ⟨F_0001⟩, [반려] 버전 기준 ⟨F_0002⟩입니다.",
        base_version_id="v2.1-draft",
        findings=(
            QnAFindingDraft(
                category=FindingCategory.RECONCILIATION,
                template="[미승인] ⟨F_0001⟩과 [반려] ⟨F_0002⟩ 차이를 확인했습니다.",
                citation_refs=("REF-01", "REF-02"),
            ),
        ),
        citations=(
            QnACitationSelection(ref_alias="REF-01", sentence_idx=0),
            QnACitationSelection(ref_alias="REF-02", sentence_idx=0),
        ),
    )

    res = verify_and_render_answer(
        draft,
        ledger,
        store,
        allowed_org_ids={"ORG_01"},
        include_unapproved=True,
        include_unapproved_reason="버전 비교 요청",
    )
    assert res.passed is True
    assert res.rendered_answer is not None
    assert res.rendered_answer.citations[0].excerpt == "[미승인] 가결산 기준 10억원 증가 추정."
    assert res.rendered_answer.citations[0].status_label == "[미승인]"
    assert res.rendered_answer.citations[1].excerpt == "[반려] 반려된 초안 5억원 조정."
    assert res.rendered_answer.citations[1].status_label == "[반려]"


def test_fact_only_fallback_filters_and_fails_closed() -> None:
    """Fallback은 권한·승인 필터를 적용해 원장 수치만 반환하고, 0건이면 REFUSE(VERIFICATION_BLOCKED)."""
    ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", amount=3_000_000, org_id="ORG_01", approval_status=ApprovalStatus.APPROVED),
            _make_fact("F_0002", "+10.00억원", amount=1_000_000, org_id="ORG_01", approval_status=ApprovalStatus.UNAPPROVED),
            _make_fact("F_0003", "+99.00억원", amount=9_900_000, org_id="ORG_99", org_name="9사업부", approval_status=ApprovalStatus.APPROVED),
        )
    )
    store = EvidenceStore(
        documents=(
            EvidenceDocument(
                ref_alias="REF-01",
                doc_id="DOC-001",
                org_id="ORG_01",
                org_name="1사업부",
                account_code="5200",
                account_name="판촉비",
                year_month="2026-09",
                version_id="v2.1",
                approval_status=ApprovalStatus.APPROVED,
                sentences=("승인 소명 30억원.",),
            ),
        )
    )

    fb = build_fact_only_fallback(
        ledger,
        store,
        base_version_id="v2.1",
        include_unapproved=False,
        allowed_org_ids={"ORG_01"},
    )
    assert fb.response_type is ResponseType.ANSWER
    assert fb.answer is not None
    assert fb.answer.is_fact_only_fallback is True
    assert len(fb.answer.findings) == 1
    assert "+30.00억원" in fb.answer.findings[0].text
    assert "+10.00억원" not in fb.answer.findings[0].text
    assert "+99.00억원" not in fb.answer.findings[0].text
    assert fb.answer.citations[0].sentence_idx is None
    assert fb.answer.citations[0].excerpt == ""

    blocked = build_fact_only_fallback(
        ledger,
        store,
        base_version_id="v2.1",
        include_unapproved=False,
        allowed_org_ids={"ORG_NONE"},
    )
    assert blocked.response_type is ResponseType.REFUSE
    assert blocked.refusal is not None
    assert blocked.refusal.refusal_code is RefusalCode.VERIFICATION_BLOCKED


# =====================================================================
# 메타 테스트: test_harness_has_teeth (고의 결함 주입 시 반드시 차단 검증)
# =====================================================================


@pytest.mark.parametrize(
    ("mutated_summary", "expected_code"),
    [
        ("1사업부 판촉비가 30억 증가했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 영업이익은 1234.5억원 감소했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비가 하위 30% 감소했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비가 상위 500억원 규모입니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비가 추가로 5200억원 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200 원 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200 만원 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200 조 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200 배 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200원증가 발생했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200 원증가 발생했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비 5200원/월 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 REF-5200억원 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 손실 -5200억원 발생했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비,5200억원 변동했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비가 두 배 증가했습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비가 절반 수준으로 줄었습니다.", VerificationErrorCode.UNBOUND_NUMERAL),
        ("1사업부 판촉비는 ⟨F_9999⟩ 변동했습니다.", VerificationErrorCode.LEDGER_MISMATCH),
        ("1사업부 판촉비는 ⟨F_0001 변동했습니다.", VerificationErrorCode.RENDER_INTEGRITY),
        ("1사업부 판촉비는 ⟨BAD⟩ 변동했습니다.", VerificationErrorCode.RENDER_INTEGRITY),
        ("1사업부 판촉비는 [[REV_GAP]] 변동했습니다.", VerificationErrorCode.RENDER_INTEGRITY),
        ("1사업부 주요 KPI 판촉비는 ⟨F_0001⟩입니다.", VerificationErrorCode.RENDER_INTEGRITY),
        ("1사업부 매출 총이익 변동은 ⟨F_0001⟩입니다.", VerificationErrorCode.RENDER_INTEGRITY),
    ],
)
def test_harness_has_teeth_template_defects(
    mutated_summary: str,
    expected_code: VerificationErrorCode,
) -> None:
    ledger, store, draft = _make_fixture()
    bad_draft = draft.model_copy(update={"summary_template": mutated_summary})
    res = verify_and_render_answer(bad_draft, ledger, store, allowed_org_ids={"ORG_01"})
    assert res.passed is False
    assert any(v.code is expected_code for v in res.violations)


def test_harness_has_teeth_citation_and_policy_defects() -> None:
    ledger, store, draft = _make_fixture()

    # 1. EvidenceStore에 없는 ref_alias
    bad_ref = draft.model_copy(
        update={"citations": (QnACitationSelection(ref_alias="REF-99", sentence_idx=0),)}
    )
    res_ref = verify_and_render_answer(bad_ref, ledger, store, allowed_org_ids={"ORG_01"})
    assert res_ref.passed is False
    assert any(v.code is VerificationErrorCode.CITATION_GAP for v in res_ref.violations)

    # 2. 문장 인덱스 범위 초과
    bad_idx = draft.model_copy(
        update={"citations": (QnACitationSelection(ref_alias="REF-01", sentence_idx=5),)}
    )
    res_idx = verify_and_render_answer(bad_idx, ledger, store, allowed_org_ids={"ORG_01"})
    assert res_idx.passed is False
    assert any(v.code is VerificationErrorCode.CITATION_GAP for v in res_idx.violations)

    # 3. Finding 인용 누락
    no_cite = draft.model_copy(
        update={
            "findings": (
                QnAFindingDraft(
                    category=FindingCategory.VARIANCE_DRIVER,
                    template="프로모션 집행으로 ⟨F_0001⟩ 변동.",
                    citation_refs=(),
                ),
            )
        }
    )
    res_no_cite = verify_and_render_answer(no_cite, ledger, store, allowed_org_ids={"ORG_01"})
    assert res_no_cite.passed is False
    assert any(v.code is VerificationErrorCode.CITATION_GAP for v in res_no_cite.violations)

    # 4. 허용되지 않은 조직 Fact/Citation 참조
    res_org = verify_and_render_answer(draft, ledger, store, allowed_org_ids={"ORG_99"})
    assert res_org.passed is False
    assert any(v.code is VerificationErrorCode.POLICY for v in res_org.violations)

    # 5. include_unapproved=True인데 사유 누락
    res_reason = verify_and_render_answer(draft, ledger, store, allowed_org_ids={"ORG_01"}, include_unapproved=True)
    assert res_reason.passed is False
    assert any(v.code is VerificationErrorCode.POLICY for v in res_reason.violations)

    # 6. include_unapproved=False인데 미승인 Fact 사용 + 라벨 누락
    unapp_ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", approval_status=ApprovalStatus.UNAPPROVED),
            _make_fact("F_0002", "+15.0%", amount=None, rate=Decimal("0.1500"), unit="%"),
        )
    )
    res_unapp = verify_and_render_answer(draft, unapp_ledger, store, allowed_org_ids={"ORG_01"}, include_unapproved=False)
    assert res_unapp.passed is False
    assert any(v.code is VerificationErrorCode.POLICY for v in res_unapp.violations)

    # 7. include_unapproved=True + 사유 있으나 본문에 [미승인] 라벨 누락
    res_no_label = verify_and_render_answer(
        draft,
        unapp_ledger,
        store,
        allowed_org_ids={"ORG_01"},
        include_unapproved=True,
        include_unapproved_reason="버전 비교",
    )
    assert res_no_label.passed is False
    assert any(v.code is VerificationErrorCode.POLICY for v in res_no_label.violations)

    # 8. LLM이 임의 base_version_id("777")로 본문 숫자 우회 시도 → UNBOUND_NUMERAL + LEDGER_MISMATCH
    spoof_ver = draft.model_copy(
        update={"base_version_id": "777", "summary_template": "1사업부 손실 777억원 발생했습니다."}
    )
    res_spoof = verify_and_render_answer(spoof_ver, ledger, store, allowed_org_ids={"ORG_01"})
    assert res_spoof.passed is False
    codes = {v.code for v in res_spoof.violations}
    assert VerificationErrorCode.UNBOUND_NUMERAL in codes
    assert VerificationErrorCode.LEDGER_MISMATCH in codes

    # 9. 원장에 없는 base_version_id("v9.9") → LEDGER_MISMATCH
    wrong_ver = draft.model_copy(update={"base_version_id": "v9.9"})
    res_wrong_ver = verify_and_render_answer(wrong_ver, ledger, store, allowed_org_ids={"ORG_01"})
    assert res_wrong_ver.passed is False
    assert any(v.code is VerificationErrorCode.LEDGER_MISMATCH for v in res_wrong_ver.violations)

    # 10. allowed_org_ids 누락 또는 단일 문자열 전달 시 거부(Fail-Closed)
    with pytest.raises(TypeError):
        verify_and_render_answer(draft, ledger, store)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        build_fact_only_fallback(ledger, store, base_version_id="v2.1")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        verify_and_render_answer(draft, ledger, store, allowed_org_ids="ORG_01")
    with pytest.raises(TypeError):
        build_fact_only_fallback(ledger, store, base_version_id="v2.1", allowed_org_ids="ORG_01")


@pytest.mark.parametrize(
    "normal_summary",
    [
        "v2.1 원장 기준 1사업부 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "REF-01 원문에 따르면 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "Q3 원인 분석 결과 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "Q4 배송 물량 영향으로 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "v2.1 조정 계획 기준 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "Q3 프로모션 영향으로 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "K-IFRS 16 원칙상 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        "5200 원가 계정 판촉비는 ⟨F_0001⟩ 변동했습니다.",
    ],
)
def test_normal_identifier_sentences_pass(normal_summary: str) -> None:
    """버전·인용 별칭·분기·회계기준·계정코드 뒤에 일반 어휘가 오는 정상 문장은 오차단하지 않는다."""
    ledger, store, draft = _make_fixture()
    ok_draft = draft.model_copy(update={"summary_template": normal_summary})
    res = verify_and_render_answer(ok_draft, ledger, store, allowed_org_ids={"ORG_01"})
    assert res.passed is True


def test_long_digit_input_no_catastrophic_backtracking() -> None:
    """단위 없는 긴 숫자열(2만 자)에서도 정규식 백트래킹 지연이 발생하지 않아야 한다."""
    ledger, store, draft = _make_fixture()
    long_draft = draft.model_copy(update={"summary_template": "1" * 20_000})
    started = time.perf_counter()
    res = verify_and_render_answer(long_draft, ledger, store, allowed_org_ids={"ORG_01"})
    elapsed = time.perf_counter() - started

    assert res.passed is False
    assert any(v.code is VerificationErrorCode.UNBOUND_NUMERAL for v in res.violations)
    assert elapsed < 1.0, f"긴 숫자열 검증 시간 초과: {elapsed:.3f}s"


def test_isolated_permission_and_approval_mutations() -> None:
    """타 조직 Fact/Citation 단독 차단 및 승인 정책·본문 라벨 변이를 각각 독립 검증한다."""
    ledger, store, draft = _make_fixture()

    # 1. Citation은 허용 조직(ORG_01), Fact만 타 조직(ORG_99) → POLICY 차단
    foreign_fact_ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", org_id="ORG_99", org_name="9사업부"),
            _make_fact("F_0002", "+15.0%", org_id="ORG_01", amount=None, rate=Decimal("0.1500"), unit="%"),
        )
    )
    res_f = verify_and_render_answer(draft, foreign_fact_ledger, store, allowed_org_ids={"ORG_01"})
    assert res_f.passed is False
    assert any(v.code is VerificationErrorCode.POLICY and "F_0001" in v.detail for v in res_f.violations)

    # 2. Fact는 허용 조직(ORG_01), Citation만 타 조직(ORG_99) → POLICY 차단
    foreign_store = EvidenceStore(
        documents=(
            store.documents[0].model_copy(update={"org_id": "ORG_99", "org_name": "9사업부"}),
            store.documents[1],
        )
    )
    res_c = verify_and_render_answer(draft, ledger, foreign_store, allowed_org_ids={"ORG_01"})
    assert res_c.passed is False
    assert any(v.code is VerificationErrorCode.POLICY and "REF-01" in v.detail for v in res_c.violations)

    # 3. include_unapproved=False이면 본문에 [미승인] 라벨이 있어도 미승인 Fact·인용 모두 차단
    labeled_draft = draft.model_copy(
        update={
            "summary_template": "[미승인] 1사업부 판촉비는 ⟨F_0001⟩(⟨F_0002⟩) 변동했습니다.",
            "findings": (
                QnAFindingDraft(
                    category=FindingCategory.VARIANCE_DRIVER,
                    template="[미승인] 프로모션 집행으로 ⟨F_0001⟩ 변동.",
                    citation_refs=("REF-01",),
                ),
            ),
            "citations": (QnACitationSelection(ref_alias="REF-01", sentence_idx=0),),
        }
    )
    unapp_ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", approval_status=ApprovalStatus.UNAPPROVED),
            _make_fact("F_0002", "+15.0%", amount=None, rate=Decimal("0.1500"), unit="%"),
        )
    )
    unapp_store = EvidenceStore(
        documents=(
            store.documents[0].model_copy(update={"approval_status": ApprovalStatus.UNAPPROVED}),
            store.documents[1],
        )
    )
    res_disallowed_fact = verify_and_render_answer(
        labeled_draft, unapp_ledger, store, allowed_org_ids={"ORG_01"}, include_unapproved=False
    )
    assert res_disallowed_fact.passed is False
    assert any(v.code is VerificationErrorCode.POLICY for v in res_disallowed_fact.violations)

    res_disallowed_cite = verify_and_render_answer(
        labeled_draft, ledger, unapp_store, allowed_org_ids={"ORG_01"}, include_unapproved=False
    )
    assert res_disallowed_cite.passed is False
    assert any(v.code is VerificationErrorCode.POLICY for v in res_disallowed_cite.violations)

    # 4. include_unapproved=True + 사유 있음에서 미승인 Citation만 포함(Fact는 APPROVED)인데 본문 라벨 누락 → POLICY 차단
    res_missing_body_label = verify_and_render_answer(
        draft,
        ledger,
        unapp_store,
        allowed_org_ids={"ORG_01"},
        include_unapproved=True,
        include_unapproved_reason="버전 비교",
    )
    assert res_missing_body_label.passed is False
    assert any(v.code is VerificationErrorCode.POLICY and v.field == "included_statuses" for v in res_missing_body_label.violations)


# =====================================================================
# Half-ULP 표기값 역파싱 대조 & 공개 심볼 호환 테스트 (4.6.6 PR 3)
# =====================================================================


def test_public_has_unbound_numeral_and_legacy_alias() -> None:
    """has_unbound_numeral 공개 심볼과 _has_unbound_numeral 하위 호환 별칭이 동일 객체를 가리킨다."""
    assert "has_unbound_numeral" in verifier_mod.__all__
    assert has_unbound_numeral is _has_unbound_numeral
    assert has_unbound_numeral("판촉비 30억원 증가", None) is True
    assert has_unbound_numeral("판촉비 ⟨F_0001⟩ 증가", None) is False


@pytest.mark.parametrize(
    ("formatted", "amount", "rate", "unit"),
    [
        # 금액 Half-ULP 경계 통과 (소수 둘째 자리 억원 → ±500천원)
        ("+12.35억원", 1_234_500, None, "억원"),
        ("+12.35억원", 1_235_500, None, "억원"),
        ("-12.35억원", -1_234_500, None, "억원"),
        ("-0.00억원", -200, None, "억원"),
        ("0.00억원", 0, None, "억원"),
        ("3,000,000천원", 3_000_000, None, "천원"),
        # 비율 Half-ULP 경계 통과 (소수 둘째 자리 % → ±0.005%, 첫째 자리 % → ±0.05%)
        ("+15.21%", None, Decimal("0.15205"), "%"),
        ("+15.20%", None, Decimal("0.15195"), "%"),
        ("15.1%", None, Decimal("0.1505"), "%"),
        ("-1.25%p", None, Decimal("-0.0125"), "%p"),
        ("+25bp", None, Decimal("0.0025"), "bp"),
        ("+26bp", None, Decimal("0.00255"), "bp"),
        # 건수/일수 Fact (금액·비율 원본 없음)
        ("21일", None, None, "일"),
    ],
)
def test_half_ulp_valid_boundaries_pass(
    formatted: str,
    amount: int | None,
    rate: Decimal | None,
    unit: str,
) -> None:
    """표기 소수 자릿수 기준 Half-ULP 이내 금액·비율과 건수 Fact는 검증을 통과한다."""
    _, store, draft = _make_fixture()
    ledger = FactLedger(
        facts=(
            _make_fact("F_0001", formatted, amount=amount, rate=rate, unit=unit),
            _make_fact("F_0002", "+15.0%", amount=None, rate=Decimal("0.1500"), unit="%"),
        )
    )
    res = verify_and_render_answer(draft, ledger, store, allowed_org_ids={"ORG_01"})
    assert res.passed is True


@pytest.mark.parametrize(
    ("formatted", "amount", "rate", "unit"),
    [
        # 금액 반올림 오차 초과 (±501천원 > ±500천원)
        ("+12.35억원", 1_234_499, None, "억원"),
        ("+12.35억원", 1_235_501, None, "억원"),
        # 금액 단위 오차·범위 표기·부호 불일치
        ("+30.00만원", 3_000_000, None, "억원"),
        ("-30.00억원", 3_000_000, None, "억원"),
        ("-0.00억원", 200, None, "억원"),
        ("+0.00억원", -200, None, "억원"),
        ("30.00억원", -3_000_000, None, "억원"),
        ("+30.00%", 3_000_000, None, "억원"),
        ("18~22억원", 2_000_000, None, "억원"),
        # 비율 반올림 오차 초과·부호 불일치·단위 유형(% vs %p) 불일치
        ("+15.21%", None, Decimal("0.15204"), "%"),
        ("+15.00%", None, Decimal("-0.1500"), "%"),
        ("-15.00%", None, Decimal("0.1500"), "%"),
        ("+15.00%p", None, Decimal("0.1500"), "%"),
        ("+15.00%", None, Decimal("0.1500"), "%p"),
        ("+15.00억원", None, Decimal("0.1500"), "%"),
        ("+26bp", None, Decimal("0.00254"), "bp"),
        ("+26bp", None, Decimal("0.0025"), "bp"),
    ],
)
def test_half_ulp_mismatches_return_ledger_mismatch(
    formatted: str,
    amount: int | None,
    rate: Decimal | None,
    unit: str,
) -> None:
    """단위 오차·Half-ULP 초과·부호 불일치·유형 불일치 Fact는 LEDGER_MISMATCH로 차단한다."""
    _, store, draft = _make_fixture()
    ledger = FactLedger(
        facts=(
            _make_fact("F_0001", formatted, amount=amount, rate=rate, unit=unit),
            _make_fact("F_0002", "+15.0%", amount=None, rate=Decimal("0.1500"), unit="%"),
        )
    )
    res = verify_and_render_answer(draft, ledger, store, allowed_org_ids={"ORG_01"})
    assert res.passed is False
    assert any(v.code is VerificationErrorCode.LEDGER_MISMATCH and v.field == "fact_ledger.F_0001" for v in res.violations)


def test_fact_only_fallback_excludes_half_ulp_violating_facts() -> None:
    """build_fact_only_fallback은 Half-ULP 위반 Fact를 제외하고, 유효 Fact가 0건이면 VERIFICATION_BLOCKED로 거절한다."""
    _, store, _ = _make_fixture()
    mixed_ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", amount=3_000_000, unit="억원"),
            _make_fact("F_BAD", "+99.00억원", amount=3_000_000, unit="억원"),
        )
    )
    fb = build_fact_only_fallback(mixed_ledger, store, base_version_id="v2.1", allowed_org_ids={"ORG_01"})
    assert fb.response_type is ResponseType.ANSWER
    assert fb.answer is not None
    assert len(fb.answer.findings) == 1
    assert "+30.00억원" in fb.answer.findings[0].text
    assert "+99.00억원" not in fb.answer.findings[0].text

    bad_only_ledger = FactLedger(facts=(_make_fact("F_BAD", "+99.00억원", amount=3_000_000, unit="억원"),))
    blocked = build_fact_only_fallback(bad_only_ledger, store, base_version_id="v2.1", allowed_org_ids={"ORG_01"})
    assert blocked.response_type is ResponseType.REFUSE
    assert blocked.refusal is not None
    assert blocked.refusal.refusal_code is RefusalCode.VERIFICATION_BLOCKED


def test_find_unbound_numerals_preserves_whole_numbers_without_splitting() -> None:
    """감지된 숫자가 한 자리씩 쪼개지지 않고 온전한 덩어리로 반환된다."""
    assert find_unbound_numerals("15% 늘었다", None) == ("15%",)
    assert find_unbound_numerals("1,200억 증가", None) == ("1,200억",)

    mixed = find_unbound_numerals("12345 이고 7.25 와 1,200 그리고 88% 또한 2.5배 및 999", None)
    assert len(mixed[:5]) == 5
    assert set(mixed[:5]) == {"88%", "2.5배", "12345", "7.25", "1,200"}
    assert "999" in mixed


def test_n_months_exception_limits_digits_to_three() -> None:
    """N개월 기간 표현은 1~3자리까지만 허용하고 4자리 이상(1200개월)은 UNBOUND_NUMERAL로 차단한다."""
    for ok_period in ("3개월", "12개월", "120개월", "3 개월"):
        assert has_unbound_numeral(ok_period, None) is False, ok_period

    assert has_unbound_numeral("1200개월", None) is True

    ledger, store, _ = _make_fixture()
    bad_draft = QnAAnswerDraft(
        summary_template="최근 1200개월 추세는 ⟨F_0001⟩입니다.",
        base_version_id="v2.1",
    )
    res = verify_and_render_answer(bad_draft, ledger, store, allowed_org_ids={"ORG_01"})
    assert res.passed is False
    assert any(v.code is VerificationErrorCode.UNBOUND_NUMERAL for v in res.violations)


def test_answer_data_sources_list_only_used_facts_once_per_org_account_month() -> None:
    """정상 답은 답에 쓴 Fact 출처만 조직·계정·연월·승인 상태별 1건으로, fallback은 허용된 Fact 출처 전부를 담는다."""
    ledger, store, draft = _make_fixture()
    unused = _make_fact("F_0003", "+5.00억원", account_code="5300", account_name="물류비", amount=500_000)
    ledger = FactLedger(facts=(*ledger.facts, unused))

    result = verify_and_render_answer(draft, ledger, store, allowed_org_ids={"ORG_01"})
    fb = build_fact_only_fallback(ledger, store, base_version_id="v2.1", allowed_org_ids={"ORG_01"})

    assert result.passed is True and result.rendered_answer is not None
    assert [(s.account_code, s.year_month) for s in result.rendered_answer.data_sources] == [("5200", "2026-09")]
    assert fb.answer is not None
    assert [s.account_code for s in fb.answer.data_sources] == ["5200", "5300"]


# =====================================================================
# QA 수정: 승인본 답의 불필요한 라벨 차단 · 폴백 지표명 표시
# =====================================================================


@pytest.mark.parametrize("stray_label", ["[미승인]", "[반려]"])
def test_stray_status_label_on_approved_only_answer_is_blocked(stray_label: str) -> None:
    """승인본만 쓴 답에 해당 없는 상태 라벨이 있으면 POLICY(included_statuses) 위반이다."""
    ledger, store, draft = _make_fixture()
    stray = draft.model_copy(update={"summary_template": f"{draft.summary_template} {stray_label} 표기는 해당 없음."})

    res = verify_and_render_answer(stray, ledger, store, allowed_org_ids={"ORG_01"})

    assert res.passed is False
    assert any(v.code is VerificationErrorCode.POLICY and v.field == "included_statuses" and stray_label in v.detail for v in res.violations)


def test_rejected_label_blocked_when_only_unapproved_is_included() -> None:
    """미승인만 포함했는데 [반려]까지 표기하면 막고, [미승인]만 표기하면 통과한다."""
    ledger, store, draft = _make_fixture()
    unapp_ledger = FactLedger(
        facts=(
            _make_fact("F_0001", "+30.00억원", approval_status=ApprovalStatus.UNAPPROVED),
            _make_fact("F_0002", "+15.0%", amount=None, rate=Decimal("0.1500"), unit="%", approval_status=ApprovalStatus.UNAPPROVED),
        )
    )
    kwargs = {"allowed_org_ids": {"ORG_01"}, "include_unapproved": True, "include_unapproved_reason": "버전 비교"}
    finding = draft.findings[0].model_copy(update={"template": f"[미승인] {draft.findings[0].template}"})
    labeled = draft.model_copy(update={"summary_template": f"[미승인] {draft.summary_template}", "findings": (finding,)})
    over_labeled = labeled.model_copy(update={"summary_template": f"[미승인] [반려] {draft.summary_template}"})

    assert verify_and_render_answer(labeled, unapp_ledger, store, **kwargs).passed is True
    res = verify_and_render_answer(over_labeled, unapp_ledger, store, **kwargs)
    assert res.passed is False
    assert any(v.field == "included_statuses" and "[반려]" in v.detail for v in res.violations)


def test_fact_only_fallback_shows_metric_name_without_internal_codes() -> None:
    """폴백 줄은 지표명을 보여 주되 내부 코드([...])는 숨기고, 연월은 한 번만 붙이며, 미승인 라벨은 유지한다."""
    def fact(fact_id: str, hint: str, formatted: str, amount: int, status: ApprovalStatus = ApprovalStatus.APPROVED) -> LedgerFact:
        base = _make_fact(fact_id, formatted, amount=amount, approval_status=status)
        return base.model_copy(update={"slot": base.slot.model_copy(update={"semantic_hint": hint})})

    ledger = FactLedger(
        facts=(
            fact("F_0001", "1사업부 2026-09 판촉비(5200) 실적 [추천비교기준:YOY/R03]", "+30.00억원", 3_000_000),
            fact("F_0002", "1사업부 판촉비 대상 갭 [OK/ONE_OFF]", "+10.00억원", 1_000_000),
            fact("F_0003", "1사업부 판촉비 계획", "+20.00억원", 2_000_000, ApprovalStatus.UNAPPROVED),
        )
    )

    fb = build_fact_only_fallback(
        ledger, EvidenceStore(documents=()), base_version_id="v2.1", allowed_org_ids={"ORG_01"}, include_unapproved=True,
    )

    assert fb.answer is not None
    texts = [f.text for f in fb.answer.findings]
    assert not any("[추천" in t or "[OK" in t or "ONE_OFF" in t for t in texts)
    assert texts[0] == "1사업부 2026-09 판촉비(5200) 실적: +30.00억원"
    assert texts[1] == "1사업부 판촉비 대상 갭(2026-09): +10.00억원"
    assert texts[2] == "[미승인] 1사업부 판촉비 계획(2026-09): +20.00억원"
