"""P2 R' 빌더(`report_r_prime_builder.py`) · R' 계약(`contracts.py`) · 패키지 경계 단위/통합 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
import inspect
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, get_args, get_type_hints

import pytest
from pydantic import BaseModel, ValidationError

import audit
from audit import schemas as audit_schemas
import contracts
from contracts import (
    AmountDirection,
    AmountUnit,
    ApprovalStatus,
    AuditAlert,
    AuditAlertCode,
    AuditHistoryRef,
    AuditSeverity,
    AuditSummary,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MentionedAmountItem,
    MonthlyPnl,
    ReasonTag,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportRPrime,
    SheetType,
    TaggingResult,
    ValueType,
    gap_rate_of,
)
from gates import ReversalGateDecision
from llm_client import LLMBudgetExceeded, LLMClient
from qna.orchestrator import TOOL_ARG_SPECS
from qna.schemas import QnARequestContext, ToolStatus
from qna.tools import build_qna_tools
import reconcile
from reconcile import LabelingProtocolError
import report_r_prime_builder
from report_r_prime_builder import build_report_r_prime
from vector_store import ReasonVectorStore, UnapprovedReason

ANALYSIS_DIR = Path(__file__).resolve().parents[1]


def _collect_top_level_imports(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    return imported


def _make_reconciliation_summary() -> ReconciliationSummary:
    return ReconciliationSummary(
        target_gap=100_000,
        explained_sum=100_000,
        unexplained_gap=0,
        coverage_rate=Decimal("1.0000"),
        status=ReconciliationStatus.MATCHED,
    )


def _make_audit_summary(
    decision: ReversalGateDecision = ReversalGateDecision.NOT_APPLICABLE,
) -> AuditSummary:
    return AuditSummary(
        claimed_nature=ImpactNature.ONE_OFF,
        audited_nature=ImpactNature.ONE_OFF,
        is_reclassified_to_structural=False,
        reversal_gate_decision=decision,
    )


# ---------- 1. 패키지 경계 규칙 (AGENTS.md 4장 3번) ----------


def test_reconcile_and_audit_do_not_import_each_other() -> None:
    """AGENTS.md 4장 3번: reconcile/과 audit/는 서로 절대 import하지 않는다."""
    reconcile_files = sorted((ANALYSIS_DIR / "reconcile").glob("*.py"))
    audit_files = sorted((ANALYSIS_DIR / "audit").glob("*.py"))
    assert reconcile_files, "reconcile/ 패키지에 .py 파일이 있어야 합니다"
    assert audit_files, "audit/ 패키지에 .py 파일이 있어야 합니다"

    for py_file in reconcile_files:
        imports = _collect_top_level_imports(py_file)
        assert "audit" not in imports, f"{py_file.name}에서 금지된 audit import 발견: {imports}"

    for py_file in audit_files:
        imports = _collect_top_level_imports(py_file)
        assert "reconcile" not in imports, f"{py_file.name}에서 금지된 reconcile import 발견: {imports}"


def test_contracts_has_no_higher_layer_analysis_imports() -> None:
    """contracts.py는 상위 분석 패키지(reconcile·audit·qna·vector_store 등)를 import하지 않는다."""
    imports = _collect_top_level_imports(ANALYSIS_DIR / "contracts.py")
    forbidden = {
        "reconcile",
        "audit",
        "qna",
        "annual_plan",
        "vector_store",
        "llm_client",
        "report_r_builder",
        "report_r_prime_builder",
    }
    assert imports.isdisjoint(forbidden), f"contracts.py에 금지된 상위 모듈 import 포함: {imports & forbidden}"


def test_audit_schemas_reexports_single_contract_types() -> None:
    """감사 공용 타입 4종은 contracts.py 단일 정의이며 audit/schemas.py는 동일 클래스를 재노출한다."""
    assert audit_schemas.AuditAlertCode is contracts.AuditAlertCode
    assert audit_schemas.AuditSeverity is contracts.AuditSeverity
    assert audit_schemas.AuditHistoryRef is contracts.AuditHistoryRef
    assert audit_schemas.AuditAlert is contracts.AuditAlert
    assert audit_schemas.ReversalGateDecision is ReversalGateDecision


def test_masking_imports_promoted_top_level_amount_parser() -> None:
    """#451 승격 이후 masking.py는 reconcile.amount_parser 대신 최상위 amount_parser를 직접 import한다."""
    tree = ast.parse((ANALYSIS_DIR / "reconcile" / "masking.py").read_text(encoding="utf-8"))
    from_modules = [
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    ]
    assert "amount_parser" in from_modules
    assert "reconcile.amount_parser" not in from_modules


# ---------- 2. R' 빌더 껍데기 시그니처 · QnA 도구 연동 계약 ----------


def test_build_report_r_prime_matches_qna_tool_spec_and_vector_store_args() -> None:
    """build_report_r_prime 시그니처가 orchestrator 도구 스펙 및 vector_store 승인 인자와 일치한다."""
    assert report_r_prime_builder.__all__ == ["build_report_r_prime"]

    sig = inspect.signature(build_report_r_prime)
    params = sig.parameters
    hints = get_type_hints(build_report_r_prime)

    # qna/orchestrator.py TOOL_ARG_SPECS["reconcile_explanation_and_classify"] 호환 확인
    tool_spec = TOOL_ARG_SPECS["reconcile_explanation_and_classify"]
    for req_arg in tool_spec["required"]:  # type: ignore[attr-defined]
        assert req_arg in params, f"필수 도구 인자 누락: {req_arg}"
        assert params[req_arg].default is inspect.Parameter.empty
    for opt_arg in tool_spec["optional"]:  # type: ignore[attr-defined]
        assert opt_arg in params, f"선택 도구 인자 누락: {opt_arg}"
        assert params[opt_arg].default is None

    # vector_store.py:32 동일 이름·기본값·허용 값 확인
    assert params["include_unapproved"].default is False
    assert hints["include_unapproved"] is bool
    assert params["unapproved_reason"].default == "NONE"
    assert set(get_args(hints["unapproved_reason"])) == set(get_args(UnapprovedReason))
    assert set(get_args(hints["unapproved_reason"])) == {
        "NONE",
        "VERSION_COMPARISON",
        "EXPLANATION_VERIFICATION",
    }

    # 조직 권한 필터 인자 미포함(qna/tools.py·auth_filter.py 선행 Fail-Closed 검증 확정)
    assert "org_ids" not in params
    assert "allowed_org_ids" not in params

    # 논리 결함 탐지 선택 인자 3종 (기본값 enable_logic_defects=True, defect_llm_client=None, defect_model=None)
    assert params["enable_logic_defects"].default is True
    assert hints["enable_logic_defects"] is bool
    assert params["defect_llm_client"].default is None
    assert params["defect_model"].default is None

    # 반환 타입 계약
    assert hints["return"] is ReportRPrime


# ---------- 3. contracts.py R' 계약 모델 검증 ----------


def test_report_r_prime_valid_construction_and_immutability() -> None:
    assert "placeholder_guard_passed" not in ReportRPrime.model_fields

    report = ReportRPrime(
        doc_id="DOC_202610_01",
        org_id="ORG_MKT",
        org_name="마케팅본부",
        account_code="OPEX_02",
        account_name="광고선전비",
        sheet_type=SheetType.OPEX,
        year_month="2026-10",
        approval_status=ApprovalStatus.UNAPPROVED,
        status_label="[미승인]",
        reconciliation=_make_reconciliation_summary(),
        audit=_make_audit_summary(),
        detected_defects=("원인불명_추상표현",),
        followup_questions=("[구체화 요청] 추상 표현의 구체적 이벤트명을 보완해 주세요.",),
        markdown="### 소명 검증 요약\n- 상태: MATCHED",
    )
    assert report.approval_status is ApprovalStatus.UNAPPROVED
    assert report.status_label == "[미승인]"

    with pytest.raises(ValidationError):
        report.doc_id = "MUTATED"  # type: ignore[misc]

    with pytest.raises(ValidationError):
        ReportRPrime(
            doc_id="DOC_1",
            org_id="ORG_1",
            org_name="본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-10",
            approval_status=ApprovalStatus.APPROVED,
            reconciliation=_make_reconciliation_summary(),
            audit=_make_audit_summary(),
            markdown="ok",
            unexpected_field="forbid",  # type: ignore[call-arg]
        )


@pytest.mark.parametrize("decision", list(ReversalGateDecision))
def test_audit_summary_accepts_all_five_reversal_gate_decisions(
    decision: ReversalGateDecision,
) -> None:
    """AuditSummary.reversal_gate_decision은 gates.ReversalGateDecision 5개 값을 모두 수용한다."""
    summary = _make_audit_summary(decision=decision)
    assert summary.reversal_gate_decision is decision


def test_audit_summary_requires_reversal_gate_decision_and_rejects_unknown() -> None:
    """reversal_gate_decision은 필수이며 미정의 문자열은 거부한다."""
    with pytest.raises(ValidationError):
        AuditSummary(  # type: ignore[call-arg]
            claimed_nature=ImpactNature.ONE_OFF,
            audited_nature=ImpactNature.ONE_OFF,
            is_reclassified_to_structural=False,
        )

    with pytest.raises(ValidationError):
        AuditSummary(
            claimed_nature=ImpactNature.ONE_OFF,
            audited_nature=ImpactNature.ONE_OFF,
            is_reclassified_to_structural=False,
            reversal_gate_decision="NOT_REVERSAL",  # type: ignore[arg-type]
        )


def test_audit_summary_validators() -> None:
    hist_ref = AuditHistoryRef(
        doc_id="DOC_202608_01",
        year_month="2026-08",
        gap_amount=50_000,
        similarity=Decimal("0.7500"),
        text="과거 일회성 집행",
    )
    chronic_alert = AuditAlert(
        code=AuditAlertCode.CHRONIC_ONE_OFF,
        severity=AuditSeverity.HIGH,
        message="유사 일회성 소명이 반복되었습니다.",
        matched_history=(hist_ref,),
    )
    valid = AuditSummary(
        claimed_nature=ImpactNature.ONE_OFF,
        audited_nature=ImpactNature.RECURRING,
        is_reclassified_to_structural=True,
        alert_codes=(AuditAlertCode.CHRONIC_ONE_OFF,),
        alerts=(chronic_alert,),
        reversal_gate_decision=ReversalGateDecision.NOT_APPLICABLE,
        evidence_doc_ids=("DOC_202608_01",),
    )
    assert valid.is_reclassified_to_structural is True

    # PHANTOM_REVERSAL 경고에 근거 이력이 있으면 거부
    with pytest.raises(ValidationError):
        AuditAlert(
            code=AuditAlertCode.PHANTOM_REVERSAL,
            severity=AuditSeverity.MEDIUM,
            message="반대 방향 갭 없음",
            matched_history=(hist_ref,),
        )

    # alert_codes가 alerts와 불일치하면 거부
    with pytest.raises(ValidationError):
        AuditSummary(
            claimed_nature=ImpactNature.ONE_OFF,
            audited_nature=ImpactNature.RECURRING,
            is_reclassified_to_structural=True,
            alert_codes=(),
            alerts=(chronic_alert,),
            reversal_gate_decision=ReversalGateDecision.NOT_APPLICABLE,
        )

    # PHANTOM_REVERSAL 단독 발동 시 구조적 재분류 거부
    phantom_alert = AuditAlert(
        code=AuditAlertCode.PHANTOM_REVERSAL,
        severity=AuditSeverity.MEDIUM,
        message="반대 방향 갭 없음",
    )
    with pytest.raises(ValidationError):
        AuditSummary(
            claimed_nature=ImpactNature.TIMING,
            audited_nature=ImpactNature.RECURRING,
            is_reclassified_to_structural=True,
            alert_codes=(AuditAlertCode.PHANTOM_REVERSAL,),
            alerts=(phantom_alert,),
            reversal_gate_decision=ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP,
        )


def test_report_r_prime_approval_status_fail_closed_and_label_consistency() -> None:
    """approval_status는 필수(Fail-Closed)이며 status_label은 승인 상태와 정확히 일치해야 한다."""
    base: dict[str, object] = {
        "doc_id": "DOC_202610_01",
        "org_id": "ORG_MKT",
        "org_name": "마케팅본부",
        "account_code": "OPEX_02",
        "sheet_type": SheetType.OPEX,
        "year_month": "2026-10",
        "reconciliation": _make_reconciliation_summary(),
        "audit": _make_audit_summary(),
        "markdown": "정상 요약",
    }

    # approval_status 누락 시 거부(기본값 APPROVED 금지)
    with pytest.raises(ValidationError):
        ReportRPrime(**base)  # type: ignore[arg-type]

    # 정상 조합 3종 통과
    for status, label in (
        (ApprovalStatus.APPROVED, ""),
        (ApprovalStatus.UNAPPROVED, "[미승인]"),
        (ApprovalStatus.REJECTED, "[반려]"),
    ):
        report = ReportRPrime(**base, approval_status=status, status_label=label)  # type: ignore[arg-type]
        assert report.approval_status is status
        assert report.status_label == label

    # 불일치 조합 거부
    for status, bad_label in (
        (ApprovalStatus.APPROVED, "[미승인]"),
        (ApprovalStatus.UNAPPROVED, ""),
        (ApprovalStatus.UNAPPROVED, "[반려]"),
        (ApprovalStatus.REJECTED, ""),
        (ApprovalStatus.REJECTED, "[미승인]"),
    ):
        with pytest.raises(ValidationError, match="status_label"):
            ReportRPrime(**base, approval_status=status, status_label=bad_label)  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["markdown", "followup_questions"])
def test_report_r_prime_blocks_placeholder_leak(field: str) -> None:
    """FR-M6-14 / DoD 5: 사용자 출력(markdown·followup_questions)에 DOC_nn:AMT_nn 노출을 차단한다."""
    kwargs: dict[str, object] = {
        "doc_id": "DOC_202610_01",
        "org_id": "ORG_MKT",
        "org_name": "마케팅본부",
        "account_code": "OPEX_02",
        "sheet_type": SheetType.OPEX,
        "year_month": "2026-10",
        "approval_status": ApprovalStatus.APPROVED,
        "reconciliation": _make_reconciliation_summary(),
        "audit": _make_audit_summary(),
        "markdown": "정상 요약",
        "followup_questions": ("정상 보완 질문",),
    }
    if field == "markdown":
        kwargs["markdown"] = "검증 중 DOC_01:AMT_02 항목에서 충돌이 발생했습니다."
    else:
        kwargs["followup_questions"] = ("DOC_01:AMT_01의 부호를 확인해 주세요.",)

    with pytest.raises(ValidationError, match="DOC_nn:AMT_nn"):
        ReportRPrime(**kwargs)  # type: ignore[arg-type]


# ---------- 4. build_report_r_prime 본 구현 오프라인 Mock 테스트 ----------

_FORBIDDEN_TERMS_RE = re.compile(r"\bKPI(?:s)?\b|매출\s*총이익", re.IGNORECASE | re.ASCII)
_PLACEHOLDER_LEAK_RE = re.compile(r"DOC_\d{2,}:AMT_\d{2,}")


def _make_pnl_row(
    *,
    org_id: str = "ORG_MKT",
    org_name: str = "마케팅본부",
    account_code: str = "OPEX_02",
    account_name: str = "광고선전비",
    sheet_type: SheetType = SheetType.OPEX,
    year_month: str = "2026-10",
    base_amount: int = 10_000_000,
    gap_amount: int = 3_000_000,
) -> MonthlyPnl:
    fy, m = map(int, year_month.split("-"))
    curr_amount = base_amount + gap_amount
    return MonthlyPnl(
        fiscal_year=fy,
        month=m,
        year_month=year_month,
        value_type=ValueType.ACTUAL,
        org_id=org_id,
        org_name=org_name,
        sheet_type=sheet_type,
        account_code=account_code,
        account_name=account_name,
        base_amount=base_amount,
        curr_amount=curr_amount,
        gap_amount=gap_amount,
        gap_rate=gap_rate_of(base_amount, gap_amount),
    )


def _make_doc(
    doc_id: str,
    text: str,
    *,
    org_id: str = "ORG_MKT",
    org_name: str = "마케팅본부",
    account_code: str = "OPEX_02",
    sheet_type: SheetType = SheetType.OPEX,
    year_month: str = "2026-10",
    gap_amount: int = 3_000_000,
    tags: list[str] | None = None,
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
) -> ExplanationDoc:
    return ExplanationDoc(
        doc_id=doc_id,
        text=text,
        metadata=ExplanationMeta(
            org_id=org_id,
            org_name=org_name,
            account_code=account_code,
            sheet_type=sheet_type,
            year_month=year_month,
            gap_amount=gap_amount,
            tags=tags if tags is not None else ["#일회성"],
            approval_status=approval_status,
        ),
    )


def _make_mock_llm(responses: list[dict[str, Any]], *, max_calls: int = 10) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=max_calls)


def _single_slot_response(
    *,
    direction: str = "INCREASE",
    impact_nature: str = "일회성",
    expected_reversal_month: str | None = None,
) -> dict[str, Any]:
    return {
        "items": [
            {
                "placeholder_id": "DOC_01:AMT_01",
                "structural_cue": "DOC_01:AMT_01",
                "direction": direction,
                "is_duplicate_or_subtotal": False,
                "parent_placeholder_id": None,
                "impact_nature": impact_nature,
                "expected_reversal_month": expected_reversal_month,
            },
        ],
    }


def _defect_judgment_response(
    *,
    is_tautology: bool = False,
    is_vague_cause: bool = False,
    evidence_quote: str = "신규 캠페인 론칭 행사 집행으로",
    reasoning: str = "구체적 운영 원인이 명시되어 정상입니다.",
) -> dict[str, Any]:
    return {
        "evidence_quote": evidence_quote,
        "is_tautology": is_tautology,
        "is_vague_cause": is_vague_cause,
        "reasoning": reasoning,
    }


def test_build_report_r_prime_happy_path_approved_f5_and_f6_integrated() -> None:
    """정상 APPROVED 소명: F5 금액 정합성 + F6 감사 + 마크다운·FR-M6-14 고지 조립 검증."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=3_000_000)]
    target_doc = _make_doc(
        "DOC_202610_01",
        "신규 캠페인 론칭 행사 집행으로 광고선전비가 30억 증가했습니다.",
        year_month="2026-10",
        gap_amount=3_000_000,
        tags=["#일회성"],
    )
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_judgment_response(),
    ])

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=llm,
        explanations=[target_doc],
    )

    assert report.doc_id == "DOC_202610_01"
    assert report.account_name == "광고선전비"
    assert report.approval_status is ApprovalStatus.APPROVED
    assert report.status_label == ""
    assert report.reconciliation.status is ReconciliationStatus.MATCHED
    assert report.reconciliation.target_gap == 3_000_000
    assert report.reconciliation.explained_sum == 3_000_000
    assert report.reconciliation.unexplained_gap == 0
    assert report.reconciliation.coverage_rate == Decimal("1.0000")
    assert report.audit.claimed_nature is ImpactNature.ONE_OFF
    assert report.audit.audited_nature is ImpactNature.ONE_OFF
    assert report.audit.is_reclassified_to_structural is False
    assert report.audit.alert_codes == ()
    assert len(report.mentioned_items) == 1
    assert llm.usage_summary().calls == 2

    # 마크다운 결정론적 포맷·FR-M6-14 고지·금지 용어·자리표시자 무노출 확인
    assert "+30.00억원" in report.markdown
    assert "100.0%" in report.markdown
    assert "MATCHED" in report.markdown
    assert "FR-M6-14" in report.markdown
    assert "자동으로 결정하지 않습니다" in report.markdown
    assert not _FORBIDDEN_TERMS_RE.search(report.markdown)
    assert not _PLACEHOLDER_LEAK_RE.search(report.markdown)


@pytest.mark.parametrize(
    ("status", "expected_label", "reason"),
    [
        (ApprovalStatus.UNAPPROVED, "[미승인]", "EXPLANATION_VERIFICATION"),
        (ApprovalStatus.REJECTED, "[반려]", "VERSION_COMPARISON"),
    ],
)
def test_build_report_r_prime_unapproved_policy_and_status_labels(
    status: ApprovalStatus,
    expected_label: str,
    reason: UnapprovedReason,
) -> None:
    """include_unapproved=False 차단 / 유효 사유 허용 + 라벨 부착 / 사유 누락 ValueError."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=2_000_000)]
    doc = _make_doc(
        "DOC_UNAPP_01",
        "프로모션 집행으로 20억 증가했습니다.",
        year_month="2026-10",
        gap_amount=2_000_000,
        approval_status=status,
    )

    # 1) include_unapproved=False → 비승인 소명 차단(LookupError)
    with pytest.raises(LookupError):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            explanations=[doc],
            include_unapproved=False,
        )

    # 2) include_unapproved=True + unapproved_reason="NONE" → ValueError
    with pytest.raises(ValueError, match="허용된 사유"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            explanations=[doc],
            include_unapproved=True,
            unapproved_reason="NONE",
        )

    # 3) include_unapproved=True + 유효 사유 → 허용 및 status_label 정확 부착
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_judgment_response(),
    ])
    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=llm,
        explanations=[doc],
        include_unapproved=True,
        unapproved_reason=reason,
    )
    assert report.approval_status is status
    assert report.status_label == expected_label
    assert report.markdown.startswith(f"## {expected_label} 소명 검증 통합 리포트 R'")


@pytest.mark.parametrize("has_approved_row", [True, False])
def test_build_report_r_prime_unapproved_target_uses_own_gap_not_approved_pnl(has_approved_row: bool) -> None:
    """검토 대기(UNAPPROVED) 소명은 승인본 MonthlyPnl 갭이 아니라 소명 자체 갭과 비교한다(첫 제출이면 승인 행 없음)."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=2_000_000)] if has_approved_row else []
    doc = _make_doc(
        "DOC_PENDING_01",
        "신규 캠페인 론칭 행사 집행으로 광고선전비가 30억 증가했습니다.",
        year_month="2026-10",
        gap_amount=3_000_000,
        approval_status=ApprovalStatus.UNAPPROVED,
    )
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_judgment_response(),
    ])

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=llm,
        explanations=[doc],
        include_unapproved=True,
        unapproved_reason="EXPLANATION_VERIFICATION",
    )

    assert report.reconciliation.target_gap == 3_000_000
    assert report.reconciliation.status is ReconciliationStatus.MATCHED
    assert report.account_name == ("광고선전비" if has_approved_row else "OPEX_02")
    assert report.sheet_type is SheetType.OPEX


def test_build_report_r_prime_passes_only_approved_history_to_f6_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """과거 이력에 UNAPPROVED·REJECTED가 섞여 있어도 F6 감사에는 APPROVED만 전달된다."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=1_000_000)]
    target_doc = _make_doc(
        "DOC_CURR",
        "전시회 참가비 10억 일회성 증가했습니다.",
        year_month="2026-10",
        gap_amount=1_000_000,
        approval_status=ApprovalStatus.UNAPPROVED,
    )
    hist_approved = _make_doc(
        "DOC_H_APP",
        "전시회 참가비 8억 일회성 증가.",
        year_month="2026-08",
        gap_amount=800_000,
        approval_status=ApprovalStatus.APPROVED,
    )
    hist_unapproved = _make_doc(
        "DOC_H_UNAPP",
        "전시회 참가비 9억 일회성 증가.",
        year_month="2026-07",
        gap_amount=900_000,
        approval_status=ApprovalStatus.UNAPPROVED,
    )
    hist_rejected = _make_doc(
        "DOC_H_REJ",
        "전시회 참가비 7억 일회성 증가.",
        year_month="2026-06",
        gap_amount=700_000,
        approval_status=ApprovalStatus.REJECTED,
    )

    captured_history: list[tuple[ExplanationDoc, ...]] = []
    real_audit = report_r_prime_builder.audit_explanation

    def _spy_audit(*args: Any, **kwargs: Any) -> Any:
        captured_history.append(tuple(kwargs.get("history_docs", ())))
        return real_audit(*args, **kwargs)

    monkeypatch.setattr(report_r_prime_builder, "audit_explanation", _spy_audit)

    emb = [1.0, 0.0, 0.0]
    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            _defect_judgment_response(),
        ]),
        doc_id="DOC_CURR",
        explanations=[target_doc, hist_approved, hist_unapproved, hist_rejected],
        include_unapproved=True,
        unapproved_reason="EXPLANATION_VERIFICATION",
        query_embedding=emb,
        history_embeddings={"DOC_H_APP": emb, "DOC_H_UNAPP": emb, "DOC_H_REJ": emb},
    )

    assert len(captured_history) == 1
    assert [d.doc_id for d in captured_history[0]] == ["DOC_H_APP"]
    assert all(d.metadata.approval_status is ApprovalStatus.APPROVED for d in captured_history[0])
    # APPROVED 이력이 1건뿐이므로 CHRONIC_ONE_OFF(2건 이상) 미발동
    assert report.audit.alert_codes == ()
    assert report.audit.is_reclassified_to_structural is False


def test_build_report_r_prime_triggers_chronic_one_off_with_two_approved_histories() -> None:
    """동일 사건 APPROVED 이력이 2건 이상이면 CHRONIC_ONE_OFF 발동 + 구조적_경상 재분류."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=1_000_000)]
    target_doc = _make_doc(
        "DOC_CURR",
        "전시회 참가비 10억 증가했습니다.",
        year_month="2026-10",
        gap_amount=1_000_000,
        tags=["#일회성"],
    )
    h1 = _make_doc("DOC_H1", "전시회 참가비 9억 증가.", year_month="2026-08", gap_amount=900_000, tags=["#일회성"])
    h2 = _make_doc("DOC_H2", "전시회 참가비 8억 증가.", year_month="2026-06", gap_amount=800_000, tags=["#일회성"])
    emb = [1.0, 0.0, 0.0]

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            _defect_judgment_response(),
        ]),
        explanations=[target_doc, h1, h2],
        query_embedding=emb,
        history_embeddings={"DOC_H1": emb, "DOC_H2": emb},
    )

    assert report.audit.alert_codes == (AuditAlertCode.CHRONIC_ONE_OFF,)
    assert report.audit.audited_nature is ImpactNature.RECURRING
    assert report.audit.is_reclassified_to_structural is True
    assert set(report.audit.evidence_doc_ids) == {"DOC_H1", "DOC_H2"}
    assert "CHRONIC_ONE_OFF" in report.detected_defects
    assert any("반복 일회성 점검" in q for q in report.followup_questions)
    assert "구조적_경상 재분류" in report.markdown


def test_build_report_r_prime_phantom_reversal_and_placeholder_sanitization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PHANTOM_REVERSAL 단독 불변식 준수 + 자리표시자(DOC_nn:AMT_nn) 무노출 보장."""
    pnl_rows = [
        _make_pnl_row(year_month="2026-08", gap_amount=500_000),
        _make_pnl_row(year_month="2026-09", gap_amount=600_000),
        _make_pnl_row(year_month="2026-10", gap_amount=1_000_000),
    ]
    doc = _make_doc(
        "DOC_REV_01",
        "전월 추정치 정산 역분개 영향으로 10억 증가했습니다.",
        year_month="2026-10",
        gap_amount=1_000_000,
        tags=["#시점차_이연"],
    )
    real_reconcile = report_r_prime_builder.reconcile_explanation

    def _reconcile_with_leaky_question(*args: Any, **kwargs: Any) -> Any:
        items, summary = real_reconcile(*args, **kwargs)
        patched = summary.model_copy(
            update={"followup_questions": ("DOC_01:AMT_01 항목의 근거를 보완해 주세요.",)},
        )
        return items, patched

    monkeypatch.setattr(report_r_prime_builder, "reconcile_explanation", _reconcile_with_leaky_question)

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="시점차_이연"),
            _defect_judgment_response(),
        ]),
        explanations=[doc],
    )

    assert report.audit.alert_codes == (AuditAlertCode.PHANTOM_REVERSAL,)
    assert report.audit.is_reclassified_to_structural is False
    assert report.audit.evidence_doc_ids == ()
    assert "PHANTOM_REVERSAL" in report.detected_defects
    assert not _PLACEHOLDER_LEAK_RE.search(report.markdown)
    assert all(not _PLACEHOLDER_LEAK_RE.search(q) for q in report.followup_questions)


def test_build_report_r_prime_missing_pnl_or_explanation_raises_lookup_error() -> None:
    """당월 MonthlyPnl 또는 대상 ExplanationDoc 누락 시 LookupError 발생."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=1_000_000)]
    doc = _make_doc("DOC_01", "광고비 10억 증가.", year_month="2026-10", gap_amount=1_000_000)

    # 1) 당월 MonthlyPnl 누락
    with pytest.raises(LookupError, match="MonthlyPnl"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=[],
            llm_client=_make_mock_llm([]),
            explanations=[doc],
        )

    # 2) 대상 ExplanationDoc 누락
    with pytest.raises(LookupError, match="소명 문서"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            explanations=[],
        )

    # 3) doc_id 불일치
    with pytest.raises(LookupError, match="소명 문서"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            doc_id="DOC_OTHER",
            explanations=[doc],
        )


def test_build_report_r_prime_vector_store_path_and_approved_only_history(tmp_path: Path) -> None:
    """Chroma vector_store 경로: 당월 UNAPPROVED 허용 시에도 과거 이력은 APPROVED만 감사."""
    store = ReasonVectorStore(persist_dir=tmp_path / "chroma_r_prime")
    curr_doc = _make_doc(
        "DOC_VS_CURR",
        "행사 집행으로 광고비가 10억 증가했습니다.",
        year_month="2026-10",
        gap_amount=1_000_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.UNAPPROVED,
    )
    h_app_1 = _make_doc(
        "DOC_VS_H1",
        "행사 집행으로 광고비가 8억 증가.",
        year_month="2026-08",
        gap_amount=800_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.APPROVED,
    )
    h_unapp = _make_doc(
        "DOC_VS_H2_UNAPP",
        "행사 집행으로 광고비가 9억 증가.",
        year_month="2026-07",
        gap_amount=900_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.UNAPPROVED,
    )

    def _tag(doc_id: str) -> TaggingResult:
        return TaggingResult(
            doc_id=doc_id,
            evidence_quote="행사 집행",
            normalized_cause="행사 집행 광고비 증가",
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.ONE_OFF,
            needs_followup=False,
        )

    emb = [1.0, 0.0, 0.0]
    store.upsert([curr_doc, h_app_1, h_unapp], [_tag(curr_doc.doc_id), _tag(h_app_1.doc_id), _tag(h_unapp.doc_id)], [emb, emb, emb])

    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=1_000_000)]
    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            _defect_judgment_response(),
        ]),
        vector_store=store,
        include_unapproved=True,
        unapproved_reason="EXPLANATION_VERIFICATION",
    )

    assert report.doc_id == "DOC_VS_CURR"
    assert report.approval_status is ApprovalStatus.UNAPPROVED
    assert report.status_label == "[미승인]"
    # 과거 APPROVED는 1건(DOC_VS_H1)뿐이고 DOC_VS_H2_UNAPP는 제외 → CHRONIC_ONE_OFF 미발동
    assert report.audit.alert_codes == ()


def test_build_report_r_prime_propagates_labeling_and_budget_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LabelingProtocolError와 LLMBudgetExceeded는 삼키지 않고 호출자에게 전파한다."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=1_000_000)]
    doc = _make_doc("DOC_ERR", "광고비 10억 증가.", year_month="2026-10", gap_amount=1_000_000)

    def _raise_protocol(*args: Any, **kwargs: Any) -> Any:
        raise LabelingProtocolError("TEST_PROTOCOL", "protocol violation")

    monkeypatch.setattr(report_r_prime_builder, "reconcile_explanation", _raise_protocol)
    with pytest.raises(LabelingProtocolError):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            explanations=[doc],
        )

    def _raise_budget(*args: Any, **kwargs: Any) -> Any:
        raise LLMBudgetExceeded("budget exceeded")

    monkeypatch.setattr(report_r_prime_builder, "reconcile_explanation", _raise_budget)
    with pytest.raises(LLMBudgetExceeded):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            explanations=[doc],
        )


# ---------- 5. qna/tools.py _default_r_prime_builder 실연동 통합 테스트 ----------


def test_qna_reconcile_tool_integrates_with_default_r_prime_builder() -> None:
    """qna/tools.py의 reconcile_explanation_and_classify가 기본 빌더(_default_r_prime_builder)로 실연동된다."""
    pnl_rows = [
        _make_pnl_row(org_id="ORG_01", org_name="1사업부", account_code="5200", account_name="판촉비", year_month="2026-08", gap_amount=500_000),
        _make_pnl_row(org_id="ORG_01", org_name="1사업부", account_code="5200", account_name="판촉비", year_month="2026-09", gap_amount=3_000_000),
    ]
    explanations = [
        _make_doc(
            "DOC-202609-001",
            "신규 프로모션 집행으로 판촉비가 25억 증가했습니다.",
            org_id="ORG_01",
            org_name="1사업부",
            account_code="5200",
            year_month="2026-09",
            gap_amount=3_000_000,
            tags=["#일회성"],
            approval_status=ApprovalStatus.APPROVED,
        ),
    ]
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_judgment_response(),
    ])
    # r_prime_builder를 넘기지 않아 _default_r_prime_builder → build_report_r_prime 실호출
    tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=llm)
    ctx = QnARequestContext(
        user_query="1사업부 2026-09 판촉비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="VER-202609-FINAL",
    )

    result = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-001"},
        ctx,
    )
    assert result.status is ToolStatus.OK
    amounts = [f.slot.amount_krw_thousand for f in result.facts if f.slot.amount_krw_thousand is not None]
    assert amounts == [3_000_000, 2_500_000, 500_000]
    rates = [f.slot.rate_decimal for f in result.facts if f.slot.rate_decimal is not None]
    assert rates == [Decimal("0.8333")]
    assert len(result.evidence_docs) == 1
    assert result.evidence_docs[0].doc_id == "DOC-202609-001"
    assert "UNDER_EXPLAINED" in (result.message or "")

    # 대상 소명 미존재 시 LookupError → NO_DATA_FOUND 매핑 확인
    missing_res = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-08"},
        ctx,
    )
    assert missing_res.status is ToolStatus.NO_DATA_FOUND


# ---------- 6. AST 경계 · 함수 길이 · 파일 길이 검증 ----------


def test_report_r_prime_builder_ast_boundaries_and_size_limits() -> None:
    """파일 < 800줄, 모든 함수 < 50줄, reconcile/audit 내부 모듈·openai·float() 금지."""
    src_path = ANALYSIS_DIR / "report_r_prime_builder.py"
    source = src_path.read_text(encoding="utf-8")
    lines = source.splitlines()
    assert len(lines) < 800, f"report_r_prime_builder.py가 800줄 이상입니다: {len(lines)}줄"

    tree = ast.parse(source)
    reconcile_public = set(reconcile.__all__)
    audit_public = set(audit.__all__)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert node.end_lineno is not None
            fn_lines = node.end_lineno - node.lineno + 1
            assert fn_lines < 50, f"함수 {node.name}이 50줄 이상입니다: {fn_lines}줄"

        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                assert root != "openai", "openai 직접 import 금지"
                assert not alias.name.startswith("reconcile."), f"reconcile 내부 모듈 import 금지: {alias.name}"
                assert not alias.name.startswith("audit."), f"audit 내부 모듈 import 금지: {alias.name}"

        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            assert root != "openai", "openai 직접 import 금지"
            assert not node.module.startswith("reconcile."), f"reconcile 내부 모듈 import 금지: {node.module}"
            assert not node.module.startswith("audit."), f"audit 내부 모듈 import 금지: {node.module}"
            if node.module == "reconcile":
                for alias in node.names:
                    assert alias.name in reconcile_public, f"reconcile 비공개 심볼 import 금지: {alias.name}"
            if node.module == "audit":
                for alias in node.names:
                    assert alias.name in audit_public, f"audit 비공개 심볼 import 금지: {alias.name}"

        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "float", "float() 계산 호출 금지"


# ---------- 7. #494 리뷰 반영 회귀 테스트 (임베딩 보충 · 판단불가 완화 · 가중치/포맷) ----------


def test_qna_reconcile_chronic_one_off_chroma_supplements_query_embedding(tmp_path: Path) -> None:
    """#일회성 승인 이력 2건+ QnA 통합(Chroma 경로): 메모리 mem_doc + Chroma doc_id 정확 매칭 임베딩 보충."""
    store = ReasonVectorStore(persist_dir=tmp_path / "chroma_qna_supplement")
    curr_doc = _make_doc(
        "DOC-202609-CURR",
        "전시회 행사 집행으로 판촉비가 30억 증가했습니다.",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        year_month="2026-09",
        gap_amount=3_000_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.APPROVED,
    )
    h1 = _make_doc(
        "DOC-202607-H1",
        "전시회 행사 집행으로 판촉비가 12억 증가.",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        year_month="2026-07",
        gap_amount=1_200_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.APPROVED,
    )
    h2 = _make_doc(
        "DOC-202606-H2",
        "전시회 행사 집행으로 판촉비가 11억 증가.",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        year_month="2026-06",
        gap_amount=1_100_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.APPROVED,
    )

    def _tag(doc_id: str) -> TaggingResult:
        return TaggingResult(
            doc_id=doc_id,
            evidence_quote="전시회 행사 집행",
            normalized_cause="전시회 행사 판촉비 증가",
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.ONE_OFF,
            needs_followup=False,
        )

    emb = [1.0, 0.0, 0.0]
    store.upsert([curr_doc, h1, h2], [_tag(curr_doc.doc_id), _tag(h1.doc_id), _tag(h2.doc_id)], [emb, emb, emb])

    pnl_rows = [_make_pnl_row(org_id="ORG_01", org_name="1사업부", account_code="5200", account_name="판촉비", year_month="2026-09", gap_amount=3_000_000)]
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_judgment_response(),
    ])
    # QnA 경로: explanations + vector_store 동시 주입, query_embedding 미전달
    tools = build_qna_tools(
        monthly_pnl=pnl_rows,
        explanations=[curr_doc, h1, h2],
        vector_store=store,
        llm_client=llm,
    )
    ctx = QnARequestContext(
        user_query="1사업부 2026-09 판촉비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="VER-202609-FINAL",
    )

    res = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-CURR"},
        ctx,
    )
    assert res.status is ToolStatus.OK
    assert "구조적_경상" in (res.message or "")
    assert any("반복 일회성 점검" in s for s in res.evidence_docs[0].sentences)


def test_qna_reconcile_chronic_one_off_memory_only_falls_back_to_unknown_and_keeps_phantom_reversal(
    tmp_path: Path,
) -> None:
    """#일회성 승인 이력 2건+ 메모리 전용(또는 Chroma 미색인) 경로: 판단불가 완화 + PHANTOM_REVERSAL 유지."""
    pnl_rows = [
        _make_pnl_row(org_id="ORG_01", org_name="1사업부", account_code="5200", account_name="판촉비", year_month="2026-07", gap_amount=500_000),
        _make_pnl_row(org_id="ORG_01", org_name="1사업부", account_code="5200", account_name="판촉비", year_month="2026-08", gap_amount=600_000),
        _make_pnl_row(org_id="ORG_01", org_name="1사업부", account_code="5200", account_name="판촉비", year_month="2026-09", gap_amount=3_000_000),
    ]
    curr_doc = _make_doc(
        "DOC-202609-MEM",
        "전월 추정치 정산 역분개 영향으로 판촉비가 30억 증가했습니다.",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        year_month="2026-09",
        gap_amount=3_000_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.APPROVED,
    )
    h1 = _make_doc("DOC-202607-H1", "행사비 10억 증가.", org_id="ORG_01", org_name="1사업부", account_code="5200", year_month="2026-07", gap_amount=1_000_000, tags=["#일회성"])
    h2 = _make_doc("DOC-202606-H2", "행사비 12억 증가.", org_id="ORG_01", org_name="1사업부", account_code="5200", year_month="2026-06", gap_amount=1_200_000, tags=["#일회성"])

    # 1) QnA 도구 통합 경로 (vector_store=None, query_embedding 미전달) → R_PRIME_EXECUTION_ERROR 대신 OK
    tools = build_qna_tools(
        monthly_pnl=pnl_rows,
        explanations=[curr_doc, h1, h2],
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            _defect_judgment_response(),
        ]),
    )
    ctx = QnARequestContext(
        user_query="1사업부 2026-09 판촉비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="VER-202609-FINAL",
    )
    res = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-MEM"},
        ctx,
    )
    assert res.status is ToolStatus.OK
    assert "판단불가" in (res.message or "")
    assert any("임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요)" in s for s in res.evidence_docs[0].sentences)

    # 2) 직접 호출: audited_nature=UNKNOWN + PHANTOM_REVERSAL·역분개 게이트 유지 확인
    report = build_report_r_prime(
        org_id="ORG_01",
        account_code="5200",
        year_month="2026-09",
        monthly_pnl=pnl_rows,
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            _defect_judgment_response(),
        ]),
        doc_id="DOC-202609-MEM",
        explanations=[curr_doc, h1, h2],
    )
    assert report.audit.claimed_nature is ImpactNature.ONE_OFF
    assert report.audit.audited_nature is ImpactNature.UNKNOWN
    assert report.audit.is_reclassified_to_structural is False
    assert report.audit.reversal_gate_decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert report.audit.alert_codes == (AuditAlertCode.PHANTOM_REVERSAL,)
    assert "임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요)" in report.markdown
    assert any("임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요)" in q for q in report.followup_questions)

    # 3) Chroma에 과거 이력만 색인되고 당월 신규/미승인 소명은 미색인인 경우도 동일하게 판단불가 처리
    store = ReasonVectorStore(persist_dir=tmp_path / "chroma_unindexed_curr")
    emb = [1.0, 0.0, 0.0]
    tags = [
        TaggingResult(
            doc_id=d.doc_id, evidence_quote="행사비", normalized_cause="행사비 증가",
            primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        )
        for d in (h1, h2)
    ]
    store.upsert([h1, h2], tags, [emb, emb])
    unindexed_curr = _make_doc(
        "DOC-202609-NEW",
        "신규 행사 집행으로 판촉비가 30억 증가했습니다.",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        year_month="2026-09",
        gap_amount=3_000_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.UNAPPROVED,
    )
    report_unindexed = build_report_r_prime(
        org_id="ORG_01",
        account_code="5200",
        year_month="2026-09",
        monthly_pnl=pnl_rows,
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            _defect_judgment_response(),
        ]),
        doc_id="DOC-202609-NEW",
        explanations=[unindexed_curr],
        vector_store=store,
        include_unapproved=True,
        unapproved_reason="EXPLANATION_VERIFICATION",
    )
    assert report_unindexed.audit.audited_nature is ImpactNature.UNKNOWN
    assert report_unindexed.audit.is_reclassified_to_structural is False
    assert "임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요)" in report_unindexed.markdown


def test_derive_claimed_nature_excludes_neutral_and_weights_range_midpoint() -> None:
    """_derive_claimed_nature는 NEUTRAL 비교 기준 금액을 제외하고 범위 항목의 정수 중간값을 가중치로 반영한다."""
    doc = _make_doc("DOC_N", "전년 100억 대비 약 18~22억 증가, 부대비 5억 증가.")
    neutral_ref = MentionedAmountItem(
        raw_text="100억",
        amount_str="100",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.NEUTRAL,
        is_duplicate_or_subtotal=False,
        normalized_krw_thousand=10_000_000,
        impact_nature=ImpactNature.RECURRING,
    )
    range_one_off = MentionedAmountItem(
        raw_text="약 18~22억",
        amount_str="18~22",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        normalized_krw_thousand=None,
        normalized_min_krw_thousand=1_800_000,
        normalized_max_krw_thousand=2_200_000,
        amount_min_str="18",
        amount_max_str="22",
        impact_nature=ImpactNature.ONE_OFF,
    )
    small_timing = MentionedAmountItem(
        raw_text="5억",
        amount_str="5",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        normalized_krw_thousand=500_000,
        impact_nature=ImpactNature.TIMING,
    )

    derived = report_r_prime_builder._derive_claimed_nature(
        None,
        (neutral_ref, range_one_off, small_timing),
        doc,
        None,
    )
    # NEUTRAL(100억, RECURRING) 제외, 범위 중간값 20억(ONE_OFF) > 5억(TIMING) → ONE_OFF
    assert derived is ImpactNature.ONE_OFF


def test_format_signed_eok_normalizes_negative_zero() -> None:
    """_format_signed_eok는 -100천원 등이 '-0.00억원'으로 출력되지 않도록 0.00억원으로 정규화한다."""
    assert report_r_prime_builder._format_signed_eok(-100) == "0.00억원"
    assert report_r_prime_builder._format_signed_eok(0) == "0.00억원"
    assert report_r_prime_builder._format_signed_eok(100_000) == "+1.00억원"
    assert report_r_prime_builder._format_signed_eok(-100_000) == "-1.00억원"


def test_build_report_r_prime_propagates_embedding_dimension_mismatch_error() -> None:
    """임베딩 차원 불일치 ValueError는 '임베딩 미제공'으로 삼키지 않고 Fail-Closed 전파한다."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=1_000_000)]
    target_doc = _make_doc("DOC_CURR", "전시회 참가비 10억 증가했습니다.", year_month="2026-10", gap_amount=1_000_000, tags=["#일회성"])
    h1 = _make_doc("DOC_H1", "전시회 참가비 8억 증가.", year_month="2026-08", gap_amount=800_000, tags=["#일회성"])
    h2 = _make_doc("DOC_H2", "전시회 참가비 7억 증가.", year_month="2026-07", gap_amount=700_000, tags=["#일회성"])

    with pytest.raises(ValueError, match="차원"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([
                _single_slot_response(direction="INCREASE", impact_nature="일회성"),
                _defect_judgment_response(),
            ]),
            explanations=[target_doc, h1, h2],
            query_embedding=[1.0, 0.0, 0.0],
            history_embeddings={"DOC_H1": [1.0, 0.0], "DOC_H2": [1.0, 0.0]},
        )


# ---------- 8. 논리 결함 탐지(enable_logic_defects) 기본 활성화 · 옵트아웃 · 전용 클라이언트 ----------


def test_build_report_r_prime_enables_logic_defects_by_default_and_surfaces_defects() -> None:
    """enable_logic_defects=True(기본값): 동어반복·원인불명·MISSING_RECOVERY_MONTH 반영 및 LLM 2회 호출."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=3_000_000)]
    target_doc = _make_doc(
        "DOC_DEFECT_01",
        "기타 내부 이슈로 광고선전비 증가가 확대되어 30억 이연되었습니다.",
        year_month="2026-10",
        gap_amount=3_000_000,
        tags=["#시점차_이연"],
    )
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="시점차_이연", expected_reversal_month=None),
        _defect_judgment_response(
            is_tautology=True,
            is_vague_cause=True,
            evidence_quote="기타 내부 이슈로 광고선전비 증가가 확대",
            reasoning="추상 표현과 증감 중복 재진술이 함께 존재합니다.",
        ),
    ])

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=llm,
        explanations=[target_doc],
    )

    assert llm.usage_summary().calls == 2
    assert "동어반복_단순재진술" in report.detected_defects
    assert "원인불명_추상표현" in report.detected_defects
    assert "MISSING_RECOVERY_MONTH" in report.detected_defects
    assert len(report.detected_defects) == len(set(report.detected_defects))
    assert len(report.followup_questions) == len(set(report.followup_questions))
    assert any("원인 보완" in q for q in report.followup_questions)
    assert any("구체화 요청" in q for q in report.followup_questions)
    assert any("이연 시점" in q for q in report.followup_questions)
    assert "동어반복_단순재진술" in report.markdown
    assert "원인불명_추상표현" in report.markdown
    assert "MISSING_RECOVERY_MONTH" in report.markdown
    assert not _PLACEHOLDER_LEAK_RE.search(report.markdown)
    assert all(not _PLACEHOLDER_LEAK_RE.search(q) for q in report.followup_questions)


def test_build_report_r_prime_opt_out_logic_defects_calls_labeling_only() -> None:
    """enable_logic_defects=False 옵트아웃: 결함 판정 미호출(LLM 1회) 및 비-bool 인자 TypeError 검증."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=3_000_000)]
    target_doc = _make_doc(
        "DOC_OPTOUT_01",
        "기타 내부 이슈로 광고선전비가 30억 증가했습니다.",
        year_month="2026-10",
        gap_amount=3_000_000,
        tags=["#일회성"],
    )
    llm = _make_mock_llm([_single_slot_response(direction="INCREASE", impact_nature="일회성")])

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=llm,
        explanations=[target_doc],
        enable_logic_defects=False,
    )

    assert llm.usage_summary().calls == 1
    assert "동어반복_단순재진술" not in report.detected_defects
    assert "원인불명_추상표현" not in report.detected_defects

    with pytest.raises(TypeError, match="enable_logic_defects"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([]),
            explanations=[target_doc],
            enable_logic_defects="yes",  # type: ignore[arg-type]
        )

    # defect_model 타입 오류는 라벨링 LLM 호출 전에 Fail-Closed로 차단한다(호출 0회)
    unused_llm = _make_mock_llm([_single_slot_response(direction="INCREASE", impact_nature="일회성")])
    with pytest.raises(TypeError, match="defect_model"):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=pnl_rows,
            llm_client=unused_llm,
            explanations=[target_doc],
            defect_model=123,  # type: ignore[arg-type]
        )
    assert unused_llm.usage_summary().calls == 0


def test_build_report_r_prime_uses_separate_defect_llm_client_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """defect_llm_client·defect_model 전달 시 라벨링과 별도 클라이언트·모델로 논리 결함을 판정한다."""
    pnl_rows = [_make_pnl_row(year_month="2026-10", gap_amount=3_000_000)]
    target_doc = _make_doc(
        "DOC_SEP_CLIENT",
        "기타 내부 사정으로 광고선전비가 30억 증가했습니다.",
        year_month="2026-10",
        gap_amount=3_000_000,
        tags=["#일회성"],
    )
    labeling_llm = _make_mock_llm([_single_slot_response(direction="INCREASE", impact_nature="일회성")])
    defect_llm = _make_mock_llm([
        _defect_judgment_response(
            is_tautology=False,
            is_vague_cause=True,
            evidence_quote="기타 내부 사정으로",
            reasoning="구체적 이벤트 없이 추상 표현만 사용했습니다.",
        ),
    ])

    captured_models: list[str | None] = []
    real_call_structured = defect_llm.call_structured

    def _spy_defect_call(*args: Any, **kwargs: Any) -> Any:
        captured_models.append(kwargs.get("model"))
        return real_call_structured(*args, **kwargs)

    monkeypatch.setattr(defect_llm, "call_structured", _spy_defect_call)

    report = build_report_r_prime(
        org_id="ORG_MKT",
        account_code="OPEX_02",
        year_month="2026-10",
        monthly_pnl=pnl_rows,
        llm_client=labeling_llm,
        explanations=[target_doc],
        defect_llm_client=defect_llm,
        defect_model="gpt-4o-mini-custom",
    )

    assert labeling_llm.usage_summary().calls == 1
    assert defect_llm.usage_summary().calls == 1
    assert captured_models == ["gpt-4o-mini-custom"]
    assert "원인불명_추상표현" in report.detected_defects
    assert any("구체화 요청" in q for q in report.followup_questions)


def test_qna_reconcile_default_builder_surfaces_logic_defects_end_to_end() -> None:
    """qna/tools.py _default_r_prime_builder 실연동 시 논리 결함 탐지·보완 질문까지 끝까지 통과한다."""
    pnl_rows = [
        _make_pnl_row(
            org_id="ORG_01",
            org_name="1사업부",
            account_code="5200",
            account_name="판촉비",
            year_month="2026-09",
            gap_amount=3_000_000,
        ),
    ]
    explanations = [
        _make_doc(
            "DOC-202609-DEFECT",
            "기타 내부 이슈로 판촉비가 30억 증가했습니다.",
            org_id="ORG_01",
            org_name="1사업부",
            account_code="5200",
            year_month="2026-09",
            gap_amount=3_000_000,
            tags=["#일회성"],
            approval_status=ApprovalStatus.APPROVED,
        ),
    ]
    llm = _make_mock_llm([
        _single_slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_judgment_response(
            is_tautology=False,
            is_vague_cause=True,
            evidence_quote="기타 내부 이슈로",
            reasoning="구체적 운영 원인 없이 추상 표현만 기재했습니다.",
        ),
    ])
    tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=llm)
    ctx = QnARequestContext(
        user_query="1사업부 2026-09 판촉비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="VER-202609-FINAL",
    )

    result = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-DEFECT"},
        ctx,
    )

    assert result.status is ToolStatus.OK
    assert llm.usage_summary().calls == 2
    assert len(result.evidence_docs) == 1
    assert any("구체화 요청" in s for s in result.evidence_docs[0].sentences)
    assert all(not _PLACEHOLDER_LEAK_RE.search(s) for s in result.evidence_docs[0].sentences)


def test_build_report_r_prime_and_qna_fail_closed_on_logic_defect_errors() -> None:
    """결함 판정 형식 오류(ValueError)·호출 상한 초과(LLMBudgetExceeded) 시 Fail-Closed 전파 및 QnA 오류 매핑."""
    pnl_rows = [
        _make_pnl_row(
            org_id="ORG_01",
            org_name="1사업부",
            account_code="5200",
            account_name="판촉비",
            year_month="2026-09",
            gap_amount=3_000_000,
        ),
    ]
    doc = _make_doc(
        "DOC-202609-ERR",
        "신규 프로모션 집행으로 판촉비가 30억 증가했습니다.",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        year_month="2026-09",
        gap_amount=3_000_000,
        tags=["#일회성"],
        approval_status=ApprovalStatus.APPROVED,
    )

    # 1) 라벨링 정상 + 결함 판정 스키마 파싱 오류 → build_report_r_prime는 ValueError 전파
    with pytest.raises(ValueError):
        build_report_r_prime(
            org_id="ORG_01",
            account_code="5200",
            year_month="2026-09",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm([
                _single_slot_response(direction="INCREASE", impact_nature="일회성"),
                {"bad": 1},
            ]),
            explanations=[doc],
        )

    # 2) 동일 실패가 QnA reconcile_explanation_and_classify에서는 R_PRIME_EXECUTION_ERROR로 매핑
    qna_tools = build_qna_tools(
        monthly_pnl=pnl_rows,
        explanations=[doc],
        llm_client=_make_mock_llm([
            _single_slot_response(direction="INCREASE", impact_nature="일회성"),
            {"bad": 1},
        ]),
    )
    ctx = QnARequestContext(
        user_query="1사업부 2026-09 판촉비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="VER-202609-FINAL",
    )
    res = qna_tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-ERR"},
        ctx,
    )
    assert res.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert res.error_code == "R_PRIME_EXECUTION_ERROR"

    # 3) max_calls=1 클라이언트: 라벨링 1회 후 결함 판정에서 LLMBudgetExceeded 전파
    with pytest.raises(LLMBudgetExceeded):
        build_report_r_prime(
            org_id="ORG_01",
            account_code="5200",
            year_month="2026-09",
            monthly_pnl=pnl_rows,
            llm_client=_make_mock_llm(
                [_single_slot_response(direction="INCREASE", impact_nature="일회성")],
                max_calls=1,
            ),
            explanations=[doc],
        )


def test_r_prime_audit_annual_plan_import_without_chromadb() -> None:
    """chromadb가 없는 AX 이미지에서도 R'·F6·F8 모듈을 불러올 수 있다(#618 후속)."""
    code = (
        "import sys\n"
        "sys.modules['chromadb'] = None\n"
        "sys.modules['chromadb.config'] = None\n"
        "import report_r_prime_builder, audit, annual_plan.advisor, qna.tier2_tools\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
