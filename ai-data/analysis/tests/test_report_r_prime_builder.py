"""P2 R' 빌더 껍데기(`report_r_prime_builder.py`) · R' 계약(`contracts.py`) · 패키지 경계 단위 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
import inspect
from pathlib import Path
from typing import get_args, get_type_hints

import pytest
from pydantic import ValidationError

from audit import schemas as audit_schemas
import contracts
from contracts import (
    ApprovalStatus,
    AuditAlert,
    AuditAlertCode,
    AuditHistoryRef,
    AuditSeverity,
    AuditSummary,
    ImpactNature,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportRPrime,
    SheetType,
)
from gates import ReversalGateDecision
from llm_client import LLMClient
from qna.orchestrator import TOOL_ARG_SPECS
import report_r_prime_builder
from report_r_prime_builder import build_report_r_prime
from vector_store import UnapprovedReason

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

    # 반환 타입 계약
    assert hints["return"] is ReportRPrime


def test_build_report_r_prime_stub_raises_not_implemented() -> None:
    """껍데기 PR 단계에서 호출 시 NotImplementedError를 명시적으로 발생시킨다."""
    dummy_llm = LLMClient()
    with pytest.raises(NotImplementedError):
        build_report_r_prime(
            org_id="ORG_MKT",
            account_code="OPEX_02",
            year_month="2026-10",
            monthly_pnl=(),
            llm_client=dummy_llm,
        )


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
