"""4.6.6(CELL-191) QnA 권한·승인 필터(`qna/auth_filter.py`) 및 5종 도구(`qna/tools.py`) 계층 A 오프라인 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
import json
from pathlib import Path
from typing import Any

import pytest

from contracts import (
    ApprovalStatus,
    AuditAlert,
    AuditAlertCode,
    AuditSeverity,
    AuditSummary,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportRPrime,
    SheetType,
    SlotDirection,
    SlotFavorability,
    TaggingResult,
    ValueType,
    gap_rate_of,
)
from data_adapter import LocalJsonSource
from gates import ReversalGateDecision
from llm_client import LLMBudgetExceeded, LLMClient
from qna import AuthDecision, authorize_tool_access, build_qna_tools
from qna.auth_filter import (
    build_chroma_where_filter,
    filter_authorized_explanations,
    filter_authorized_pnl,
    is_record_permitted,
    most_conservative_status,
    to_yyyymm_int,
    validate_org_scope,
    validate_unapproved_policy,
)
from qna.orchestrator import AgentTurnDecision, TOOL_ARG_SPECS, _MASKED_TOKEN_RE, _is_safely_masked, run_qna_orchestrator
from qna.schemas import (
    FindingCategory,
    MaskedEvidenceItem,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    QnARequestContext,
    RefusalCode,
    ResponseType,
    ToolStatus,
)
from qna.tools import RPrimeBuilder, mask_evidence_sentence, split_sentences
from qna.verifier import _has_unbound_numeral
from vector_store import ReasonVectorStore

ANALYSIS_DIR = Path(__file__).resolve().parents[2]


def _make_pnl(
    *,
    org_id: str = "ORG_01",
    org_name: str = "1사업부",
    account_code: str = "5200",
    account_name: str = "판촉비",
    sheet_type: SheetType = SheetType.OPEX,
    year_month: str = "2026-09",
    base_amount: int = 10_000_000,
    curr_amount: int = 13_000_000,
    value_type: ValueType = ValueType.ACTUAL,
) -> MonthlyPnl:
    year, month = int(year_month[:4]), int(year_month[5:])
    gap_amount = curr_amount - base_amount
    return MonthlyPnl(
        fiscal_year=year,
        month=month,
        year_month=year_month,
        value_type=value_type,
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


def _make_explanation(
    doc_id: str = "DOC-202609-001",
    *,
    org_id: str = "ORG_01",
    org_name: str = "1사업부",
    account_code: str = "5200",
    sheet_type: SheetType = SheetType.OPEX,
    year_month: str = "2026-09",
    gap_amount: int = 3_000_000,
    text: str = "신규 프로모션 집행으로 판촉비 30억원이 증가했습니다. 차월에는 정상 수준으로 복귀 예정입니다.",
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
            tags=tags if tags is not None else ["#프로모션"],
            approval_status=approval_status,
        ),
    )


def _make_tagging(doc: ExplanationDoc) -> TaggingResult:
    return TaggingResult(
        doc_id=doc.doc_id,
        evidence_quote=doc.text[:40],
        normalized_cause="프로모션 집행 확대",
        primary_tag=ReasonTag.PROMOTION_MKT,
        impact_nature=ImpactNature.ONE_OFF,
        needs_followup=False,
    )


def _base_ctx(
    *,
    query: str = "2026년 9월 1사업부 판촉비 변동 원인을 알려줘",
    allowed_org_ids: frozenset[str] = frozenset({"ORG_01", "ORG_02"}),
    requested_org_ids: tuple[str, ...] = ("ORG_01",),
    requested_year_months: tuple[str, ...] = ("2026-09",),
    base_version_id: str = "v2.1",
    can_view_unapproved: bool = False,
    include_unapproved: bool = False,
    include_unapproved_reason: Any = None,
) -> QnARequestContext:
    return QnARequestContext(
        user_query=query,
        allowed_org_ids=allowed_org_ids,
        base_version_id=base_version_id,
        requested_org_ids=requested_org_ids,
        requested_year_months=requested_year_months,
        can_view_unapproved=can_view_unapproved,
        include_unapproved=include_unapproved,
        include_unapproved_reason=include_unapproved_reason,
    )


def _make_report_r_prime(
    *,
    doc_id: str = "DOC-202609-001",
    org_id: str = "ORG_01",
    org_name: str = "1사업부",
    account_code: str = "5200",
    account_name: str = "판촉비",
    year_month: str = "2026-09",
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
) -> ReportRPrime:
    label = {
        ApprovalStatus.APPROVED: "",
        ApprovalStatus.UNAPPROVED: "[미승인]",
        ApprovalStatus.REJECTED: "[반려]",
    }[approval_status]
    return ReportRPrime(
        doc_id=doc_id,
        org_id=org_id,
        org_name=org_name,
        account_code=account_code,
        account_name=account_name,
        sheet_type=SheetType.OPEX,
        year_month=year_month,
        approval_status=approval_status,
        status_label=label,
        reconciliation=ReconciliationSummary(
            target_gap=3_000_000,
            explained_sum=2_500_000,
            unexplained_gap=500_000,
            coverage_rate=Decimal("0.8333"),
            status=ReconciliationStatus.UNDER_EXPLAINED,
            followup_questions=("미소명 잔액 5.00억원에 대한 추가 원인을 확인해 주세요.",),
        ),
        audit=AuditSummary(
            claimed_nature=ImpactNature.ONE_OFF,
            audited_nature=ImpactNature.RECURRING,
            is_reclassified_to_structural=True,
            alert_codes=(AuditAlertCode.CHRONIC_ONE_OFF,),
            alerts=(
                AuditAlert(
                    code=AuditAlertCode.CHRONIC_ONE_OFF,
                    severity=AuditSeverity.HIGH,
                    message="직전 6개월 내 유사 일회성 소명이 3회 반복되어 구조적 경상으로 재분류했습니다.",
                ),
            ),
            reversal_gate_decision=ReversalGateDecision.NOT_APPLICABLE,
            evidence_doc_ids=("DOC-202607-001",),
        ),
        followup_questions=("미소명 잔액 5.00억원에 대한 추가 원인을 확인해 주세요.",),
        markdown="## 소명 검증 요약\n미소명 잔액 5.00억원 확인.",
    )


# =====================================================================
# 1. 정적 AST · 패키지 경계 · 코드 규칙 가드
# =====================================================================


@pytest.mark.parametrize(
    ("rel_path", "forbidden_imports"),
    [
        ("qna/auth_filter.py", {"reconcile", "audit", "openai", "llm_client"}),
        ("qna/evidence_masking.py", {"reconcile", "audit", "openai", "llm_client"}),
        ("qna/tool_common.py", {"reconcile", "audit", "openai"}),
        ("qna/tier2_tools.py", {"reconcile", "audit", "openai"}),
        ("qna/tools.py", {"reconcile", "audit", "openai"}),
    ],
)
def test_static_ast_boundaries_no_while_no_float_and_short_functions(
    rel_path: str,
    forbidden_imports: set[str],
) -> None:
    """담당 A QnA 모듈 5종은 800줄 미만·함수 50줄 미만·경계 위반/while/float 0건이다."""
    source = (ANALYSIS_DIR / rel_path).read_text(encoding="utf-8")
    total_lines = len(source.splitlines())
    assert total_lines < 800, f"{rel_path}가 {total_lines}줄입니다(800줄 미만 필요)"
    tree = ast.parse(source)

    imported: set[str] = set()
    for node in ast.walk(tree):
        assert not isinstance(node, ast.While), f"{rel_path}: while 루프 사용 금지"
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert node.end_lineno is not None
            lines = node.end_lineno - node.lineno + 1
            assert lines < 50, f"{rel_path}:{node.name} 함수가 {lines}줄입니다(50줄 미만 필요)"
        elif isinstance(node, ast.Constant) and isinstance(node.value, float):
            pytest.fail(f"{rel_path}:{node.lineno}에 float 리터럴({node.value!r})이 존재합니다")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float":
            pytest.fail(f"{rel_path}:{node.lineno}에 float() 호출이 존재합니다")
        elif isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    assert imported.isdisjoint(forbidden_imports), f"{rel_path} 금지 import 발견: {imported & forbidden_imports}"


# =====================================================================
# 2. auth_filter Fail-Closed 단위 테스트
# =====================================================================


def test_validate_org_scope_fail_closed_and_dedup() -> None:
    empty_allowed = _base_ctx(allowed_org_ids=frozenset())
    assert validate_org_scope(["ORG_01"], empty_allowed).status is ToolStatus.PERMISSION_DENIED

    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01", "ORG_02"}))
    assert validate_org_scope([], ctx).status is ToolStatus.PERMISSION_DENIED
    assert validate_org_scope(None, ctx).status is ToolStatus.PERMISSION_DENIED
    assert validate_org_scope("ORG_01", ctx).status is ToolStatus.PERMISSION_DENIED  # type: ignore[arg-type]
    assert validate_org_scope([""], ctx).status is ToolStatus.PERMISSION_DENIED

    denied_single = validate_org_scope(["ORG_99"], ctx)
    assert denied_single.allowed is False
    assert denied_single.status is ToolStatus.PERMISSION_DENIED
    assert denied_single.message is not None
    assert "ORG_99" not in denied_single.message

    denied_partial = validate_org_scope(["ORG_01", "ORG_99"], ctx)
    assert denied_partial.allowed is False
    assert denied_partial.status is ToolStatus.PERMISSION_DENIED

    ok = validate_org_scope(["ORG_02", "ORG_01", "ORG_02"], ctx)
    assert ok.allowed is True
    assert ok.status is ToolStatus.OK
    assert ok.org_ids == ("ORG_02", "ORG_01")


def test_validate_unapproved_policy_fail_closed() -> None:
    # include_unapproved=False이면 사유가 설정돼 있어도 NONE 반환
    ctx_off = _base_ctx(
        can_view_unapproved=True,
        include_unapproved=False,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    res_off = validate_unapproved_policy(ctx_off)
    assert res_off.allowed is True
    assert res_off.unapproved_reason == "NONE"

    # 권한 없이 include_unapproved=True → 거부
    ctx_no_perm = _base_ctx(
        can_view_unapproved=False,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    res_no_perm = validate_unapproved_policy(ctx_no_perm)
    assert res_no_perm.allowed is False
    assert res_no_perm.status is ToolStatus.UNAPPROVED_ACCESS_DENIED

    # 권한은 있으나 사유 누락 → 거부
    ctx_no_reason = _base_ctx(
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason=None,
    )
    res_no_reason = validate_unapproved_policy(ctx_no_reason)
    assert res_no_reason.allowed is False
    assert res_no_reason.status is ToolStatus.UNAPPROVED_ACCESS_DENIED

    # 권한 + 허용 사유 2종 → 통과
    for reason in ("VERSION_COMPARISON", "EXPLANATION_VERIFICATION"):
        ctx_ok = _base_ctx(
            can_view_unapproved=True,
            include_unapproved=True,
            include_unapproved_reason=reason,
        )
        res_ok = validate_unapproved_policy(ctx_ok)
        assert res_ok.allowed is True
        assert res_ok.unapproved_reason == reason


def test_authorize_tool_access_and_record_filters() -> None:
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    decision = authorize_tool_access(["ORG_01"], ctx)
    assert isinstance(decision, AuthDecision)
    assert decision.allowed is True
    assert decision.org_ids == ("ORG_01",)
    assert decision.unapproved_reason == "NONE"

    assert is_record_permitted("ORG_01", ApprovalStatus.APPROVED, ctx) is True
    assert is_record_permitted("ORG_01", ApprovalStatus.UNAPPROVED, ctx) is False
    assert is_record_permitted("ORG_99", ApprovalStatus.APPROVED, ctx) is False

    # include_unapproved=True여도 can_view_unapproved=False면 defense-in-depth 차단
    bad_ctx = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=False,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    assert is_record_permitted("ORG_01", ApprovalStatus.UNAPPROVED, bad_ctx) is False
    assert authorize_tool_access(["ORG_01"], bad_ctx).status is ToolStatus.UNAPPROVED_ACCESS_DENIED

    docs = [
        _make_explanation("D1", org_id="ORG_01", approval_status=ApprovalStatus.APPROVED),
        _make_explanation("D2", org_id="ORG_01", approval_status=ApprovalStatus.UNAPPROVED),
        _make_explanation("D3", org_id="ORG_02", approval_status=ApprovalStatus.APPROVED),
    ]
    assert [d.doc_id for d in filter_authorized_explanations(docs, ctx)] == ["D1"]

    pnl_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200"),
        _make_pnl(org_id="ORG_01", account_code="5300"),
        _make_pnl(org_id="ORG_02", account_code="5200"),
    ]
    # 기본 default_approval_status는 Fail-Closed(UNAPPROVED)이므로 행 맵에 APPROVED가 있어도 버전 기본 UNAPPROVED를 덮어쓸 수 없다
    assert filter_authorized_pnl(pnl_rows, ctx) == []

    status_map = {
        ("ORG_01", "5200", "2026-09"): ApprovalStatus.APPROVED,
        ("ORG_01", "5300", "2026-09"): ApprovalStatus.UNAPPROVED,
    }
    assert filter_authorized_pnl(pnl_rows, ctx, approval_status_by_row=status_map) == []
    filtered_pnl = filter_authorized_pnl(
        pnl_rows, ctx, approval_status_by_row=status_map, default_approval_status=ApprovalStatus.APPROVED,
    )
    assert [(r.org_id, r.account_code) for r in filtered_pnl] == [("ORG_01", "5200")]


def test_build_chroma_where_filter_positive_whitelist_only() -> None:
    where = build_chroma_where_filter(
        ["ORG_02", "ORG_01"],
        year_month_from="2026-07",
        year_month_to="2026-09",
        account_codes=["5200", "4100"],
    )
    assert where == {
        "$and": [
            {"org_id": {"$in": ["ORG_01", "ORG_02"]}},
            {"yyyymm_int": {"$gte": 202607}},
            {"yyyymm_int": {"$lte": 202609}},
            {"account_code": {"$in": ["4100", "5200"]}},
        ]
    }

    where_no_accounts = build_chroma_where_filter(
        ["ORG_01", "ORG_01"],
        year_month_from="2026-07",
        year_month_to="2026-09",
    )
    assert where_no_accounts == {
        "$and": [
            {"org_id": {"$in": ["ORG_01"]}},
            {"yyyymm_int": {"$gte": 202607}},
            {"yyyymm_int": {"$lte": 202609}},
        ]
    }
    serialized = json.dumps(where)
    assert "$ne" not in serialized
    assert "$nin" not in serialized

    with pytest.raises(ValueError, match="시작 연월"):
        build_chroma_where_filter(["ORG_01"], year_month_from="2026-10", year_month_to="2026-09")
    with pytest.raises(ValueError, match="비어 있을 수 없습니다"):
        build_chroma_where_filter([], year_month_from="2026-07", year_month_to="2026-09")
    with pytest.raises(ValueError, match="연월"):
        to_yyyymm_int("2026-13")


# =====================================================================
# 3. 마스킹 안전성 & 문장 분리 테스트
# =====================================================================


@pytest.mark.parametrize(
    "raw_sentence",
    [
        "2025-07 K-IFRS 1115 B2B 3PL 매출이 12억 3,400만원(-5.2%) 변동하고 350,000천원 2.5배 및 123 발생.",
        "전년 대비 두 배 늘고 절반 수준으로 감소하며 삼억원 추가 집행했습니다.",
        "3건당 1억 원 증가하고 신규 20명 채용으로 2개월간 영향.",
        "전월 대비 5200 차이가 발생했다.",
        "REF-5200억원 및 -12.5%p, 25bp, 약 18~22억 내외 조정.",
        "△1,234,567원 반영 후 10~15% 상승, 500프로 초과.",
        "2026년 9월 15일 기준 Q3 1사업부 500회계 이슈 확인.",
    ],
)
def test_mask_evidence_sentence_always_passes_orchestrator_guard(raw_sentence: str) -> None:
    masked_text = mask_evidence_sentence(raw_sentence)
    item = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=(masked_text,),
    )
    assert _is_safely_masked(item) is True, f"마스킹 검증 실패: {masked_text!r}"
    assert "[AMT_01]" in masked_text


def test_mask_preserves_safe_domain_tokens_and_splits_sentences_cleanly() -> None:
    raw = "2025-07 K-IFRS 1115 B2B 3PL 기준 12억 3,400만원(-5.2%) 증가."
    masked = mask_evidence_sentence(raw)
    for safe_tok in ("2025-07", "K-IFRS 1115", "B2B", "3PL"):
        assert safe_tok in masked
    assert "12억" not in masked
    assert "3,400" not in masked
    assert "5.2%" not in masked

    sentences = split_sentences("\n\n매출 12.5억원 증가(v2.1 기준). 차월 정상화 예정.\n\n추가 검토 필요!\n")
    assert sentences == ("매출 12.5억원 증가(v2.1 기준).", "차월 정상화 예정.", "추가 검토 필요!")
    assert split_sentences("   \n  ") == ()

    # defense-in-depth fallback 마스킹 패스 직접 검증
    from qna.evidence_masking import _fallback_mask_leaks

    fb = _fallback_mask_leaks("기존 [AMT_01] 이후 잔여 30억원 및 123 발생", 2)
    assert "[AMT_01]" in fb and "[AMT_02]" in fb and "30억원" not in fb and "123" not in fb


# =====================================================================
# 4. 5종 도구 단위 테스트 (Happy / NO_DATA / PERMISSION / UNAPPROVED / ERROR)
# =====================================================================


def test_build_qna_tools_registers_exact_orchestrator_tool_specs() -> None:
    tools = build_qna_tools(monthly_pnl=(), explanations=())
    assert set(tools.keys()) == set(TOOL_ARG_SPECS.keys())


def test_get_pnl_version_data_happy_no_data_tampering_and_versions(tmp_path: Path) -> None:
    rows_v1 = [
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", base_amount=10_000_000, curr_amount=13_000_000),
        _make_pnl(org_id="ORG_01", account_code="4100", account_name="매출액", sheet_type=SheetType.REVENUE, base_amount=0, curr_amount=5_000_000),
        _make_pnl(org_id="ORG_02", org_name="2사업부", account_code="5200", account_name="판촉비", base_amount=2_000_000, curr_amount=1_500_000),
    ]
    rows_v2 = [
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", base_amount=10_000_000, curr_amount=14_000_000),
    ]
    tools = build_qna_tools(
        monthly_pnl=rows_v1,
        version_pnl_map={"v2.1": rows_v1, "v2.2-draft": rows_v2},
        version_approval_statuses={"v2.1": ApprovalStatus.APPROVED, "v2.2-draft": ApprovalStatus.UNAPPROVED},
    )
    handler = tools["get_pnl_version_data"]

    # 1. Happy path + LLM 보안 인자 위변조 시도 무시 검증
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    res = handler(
        {
            "org_ids": ["ORG_01"],
            "year_month": "2026-09",
            "account_codes": ["5200"],
            "sheet_type": "OPEX",
            "allowed_org_ids": ["ORG_99"],
            "include_unapproved": True,
            "can_view_unapproved": True,
        },
        ctx,
    )
    assert res.status is ToolStatus.OK
    assert len(res.facts) == 4  # curr, base, gap, gap_rate
    gap_facts = [f for f in res.facts if f.slot.amount_krw_thousand == 3_000_000]
    assert len(gap_facts) == 1
    assert gap_facts[0].slot.numeric_direction is SlotDirection.UP
    assert gap_facts[0].slot.business_favorability is SlotFavorability.UNFAVORABLE
    assert len(res.evidence_docs) == 1
    assert len(res.masked_evidence) == 1
    assert _is_safely_masked(res.masked_evidence[0]) is True

    # 2. 기준값 0 행 → gap_rate 생략(3건: curr, base, gap)
    res_zero = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["4100"]}, ctx)
    assert res_zero.status is ToolStatus.OK
    assert len(res_zero.facts) == 3

    # 3. NO_DATA_FOUND
    res_empty = handler({"org_ids": ["ORG_01"], "year_month": "2026-01"}, ctx)
    assert res_empty.status is ToolStatus.NO_DATA_FOUND

    # 4. 미승인 버전: include_unapproved=False → NO_DATA_FOUND, 권한+사유 있으면 OK + UNAPPROVED
    res_unapp_blocked = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v2.2-draft"}, ctx)
    assert res_unapp_blocked.status is ToolStatus.NO_DATA_FOUND

    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    res_unapp_ok = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v2.2-draft"}, ctx_unapp)
    assert res_unapp_ok.status is ToolStatus.OK
    assert all(f.provenance.approval_status is ApprovalStatus.UNAPPROVED for f in res_unapp_ok.facts)

    # 5. 권한 위반 & 잘못된 인자
    assert handler({"org_ids": ["ORG_02"], "year_month": "2026-09"}, ctx).status is ToolStatus.PERMISSION_DENIED
    assert handler({"org_ids": ["ORG_01"], "year_month": "2026-13"}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "sheet_type": "BAD"}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": "5200"}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR

    # 6. LocalJsonSource 로드 경로
    (tmp_path / "monthly_pnl.json").write_text(
        json.dumps([rows_v1[0].model_dump(mode="json")]), encoding="utf-8"
    )
    (tmp_path / "explanations.json").write_text("[]", encoding="utf-8")
    ds_tools = build_qna_tools(data_source=LocalJsonSource(tmp_path))
    ds_res = ds_tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx)
    assert ds_res.status is ToolStatus.OK


def test_calc_top_n_variance_happy_filtering_and_errors() -> None:
    rows = [
        _make_pnl(org_id="ORG_01", account_code="4100", account_name="매출액", sheet_type=SheetType.REVENUE, base_amount=50_000_000, curr_amount=45_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", sheet_type=SheetType.OPEX, base_amount=10_000_000, curr_amount=13_000_000),
        _make_pnl(org_id="ORG_01", account_code="5300", account_name="광고비", sheet_type=SheetType.OPEX, base_amount=4_000_000, curr_amount=4_500_000),
        _make_pnl(org_id="ORG_01", account_code="5400", account_name="임차료", sheet_type=SheetType.OPEX, base_amount=2_000_000, curr_amount=2_000_000),
    ]
    tools = build_qna_tools(monthly_pnl=rows)
    handler = tools["calc_top_n_variance"]
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))

    res = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "top_n": 2}, ctx)
    assert res.status is ToolStatus.OK
    # 상위 2개(매출 -50억, 판촉비 +30억) + 영업이익 3단 요약(-85억: 매출 -50억 - 영업비용 +35억)
    amounts = [f.slot.amount_krw_thousand for f in res.facts if f.slot.amount_krw_thousand is not None]
    assert amounts[:2] == [-5_000_000, 3_000_000]
    assert -8_500_000 in amounts
    assert len(res.evidence_docs) == 2

    # 시트 필터(OPEX) 시 3단 영업이익 합산 제외
    res_opex = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "sheet_type": "OPEX", "top_n": 1}, ctx)
    assert res_opex.status is ToolStatus.OK
    assert all(f.provenance.account_code == "5200" for f in res_opex.facts)

    # 갭이 모두 0인 경우 NO_DATA_FOUND
    zero_tools = build_qna_tools(monthly_pnl=[rows[-1]])
    assert zero_tools["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx).status is ToolStatus.NO_DATA_FOUND

    # 권한 거부 & 잘못된 top_n
    assert handler({"org_ids": ["ORG_99"], "year_month": "2026-09"}, ctx).status is ToolStatus.PERMISSION_DENIED
    assert handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "top_n": 0}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "top_n": True}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR


def test_analyze_trend_and_baseline_yoy_qoq_window_and_calendar() -> None:
    months_curr = [
        ("2025-09", 10_000_000),
        ("2026-04", 10_000_000),
        ("2026-05", 10_000_000),
        ("2026-06", 10_000_000),
        ("2026-07", 12_000_000),
        ("2026-08", 12_000_000),
        ("2026-09", 13_000_000),
    ]
    rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month=ym, base_amount=10_000_000, curr_amount=curr)
        for ym, curr in months_curr
    ]
    tools = build_qna_tools(monthly_pnl=rows)
    handler = tools["analyze_trend_and_baseline"]
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))

    res = handler(
        {"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["5200"], "window_months": 3},
        ctx,
    )
    assert res.status is ToolStatus.OK
    amounts = [f.slot.amount_krw_thousand for f in res.facts if f.slot.amount_krw_thousand is not None]
    assert 13_000_000 in amounts  # 당월 실적
    assert 37_000_000 in amounts  # 3개월(07~09) 합산 실적
    assert 3_000_000 in amounts   # YoY 변동(+30억)
    assert 7_000_000 in amounts   # QoQ 변동(370억 - 300억 = +70억)
    rates = [f.slot.rate_decimal for f in res.facts if f.slot.rate_decimal is not None]
    assert Decimal("0.3000") in rates
    assert res.message is not None and "추천 비교 기준" in res.message

    assert handler({"org_ids": ["ORG_01"], "year_month": "2024-01"}, ctx).status is ToolStatus.NO_DATA_FOUND
    assert handler({"org_ids": ["ORG_99"], "year_month": "2026-09"}, ctx).status is ToolStatus.PERMISSION_DENIED
    assert handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "window_months": 0}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR


def test_search_explanations_in_memory_and_real_vector_store(tmp_path: Path) -> None:
    doc_app = _make_explanation(
        "DOC-APP-1",
        org_id="ORG_01",
        account_code="5200",
        year_month="2026-09",
        text="신규 프로모션 집행으로 판촉비 30억원이 증가했습니다. 2026-09 K-IFRS 1115 영향 없음.",
        approval_status=ApprovalStatus.APPROVED,
    )
    doc_unapp = _make_explanation(
        "DOC-UNAPP-1",
        org_id="ORG_01",
        account_code="5200",
        year_month="2026-09",
        text="가결산 초안 기준 프로모션 15억원 추가 반영 예정입니다.",
        approval_status=ApprovalStatus.UNAPPROVED,
    )
    doc_other_org = _make_explanation(
        "DOC-ORG2-1",
        org_id="ORG_02",
        org_name="2사업부",
        account_code="5200",
        year_month="2026-09",
        text="타 조직 프로모션 50억원 집행.",
        approval_status=ApprovalStatus.APPROVED,
    )
    pnl = [_make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비")]

    # A. 인메모리 fallback 경로
    mem_tools = build_qna_tools(monthly_pnl=pnl, explanations=[doc_app, doc_unapp, doc_other_org])
    search_mem = mem_tools["search_explanations_and_issues"]
    ctx_app = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))

    res_mem = search_mem(
        {
            "query_text": "프로모션 판촉비",
            "org_ids": ["ORG_01"],
            "year_month_from": "2026-07",
            "year_month_to": "2026-09",
            "account_codes": ["5200"],
            "top_k": 5,
        },
        ctx_app,
    )
    assert res_mem.status is ToolStatus.OK
    assert [d.doc_id for d in res_mem.evidence_docs] == ["DOC-APP-1"]
    assert res_mem.evidence_docs[0].account_name == "판촉비"
    assert len(res_mem.masked_evidence) == 1
    assert _is_safely_masked(res_mem.masked_evidence[0]) is True
    assert all("30억원" not in s for s in res_mem.masked_evidence[0].masked_sentences)

    # 미승인 허용 컨텍스트에서는 UNAPPROVED도 함께 조회
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="EXPLANATION_VERIFICATION",
    )
    res_mem_unapp = search_mem(
        {
            "query_text": "프로모션",
            "org_ids": ["ORG_01"],
            "year_month_from": "2026-07",
            "year_month_to": "2026-09",
        },
        ctx_unapp,
    )
    assert {d.doc_id for d in res_mem_unapp.evidence_docs} == {"DOC-APP-1", "DOC-UNAPP-1"}

    # B. 실제 ReasonVectorStore 연동 (ChromaDB + Mock LLMClient embed_texts)
    store = ReasonVectorStore(persist_dir=tmp_path)
    llm = LLMClient(use_mock=True)
    docs_all = [doc_app, doc_unapp, doc_other_org]
    embeddings = llm.embed_texts([d.text for d in docs_all])
    store.upsert(docs_all, [_make_tagging(d) for d in docs_all], embeddings)

    vs_tools = build_qna_tools(monthly_pnl=pnl, vector_store=store, llm_client=llm)
    search_vs = vs_tools["search_explanations_and_issues"]

    res_vs_app = search_vs(
        {
            "query_text": "프로모션 판촉비",
            "org_ids": ["ORG_01"],
            "year_month_from": "2026-07",
            "year_month_to": "2026-09",
            "account_codes": ["5200"],
            "top_k": 5,
        },
        ctx_app,
    )
    assert res_vs_app.status is ToolStatus.OK
    assert [d.doc_id for d in res_vs_app.evidence_docs] == ["DOC-APP-1"]
    assert _is_safely_masked(res_vs_app.masked_evidence[0]) is True

    res_vs_unapp = search_vs(
        {
            "query_text": "프로모션",
            "org_ids": ["ORG_01"],
            "year_month_from": "2026-07",
            "year_month_to": "2026-09",
            "top_k": 5,
        },
        ctx_unapp,
    )
    assert {d.doc_id for d in res_vs_unapp.evidence_docs} == {"DOC-APP-1", "DOC-UNAPP-1"}

    # C. vector_store 있으나 llm_client=None인 경우 get_by_month_range 경로
    vs_nollm = build_qna_tools(monthly_pnl=pnl, vector_store=store)
    res_nollm = vs_nollm["search_explanations_and_issues"](
        {
            "query_text": "프로모션",
            "org_ids": ["ORG_01"],
            "year_month_from": "2026-07",
            "year_month_to": "2026-09",
        },
        ctx_app,
    )
    assert res_nollm.status is ToolStatus.OK
    assert [d.doc_id for d in res_nollm.evidence_docs] == ["DOC-APP-1"]

    # D. 빈 저장소, 잘못된 인자, 권한 위반
    empty_store = ReasonVectorStore(persist_dir=tmp_path / "empty")
    empty_tools = build_qna_tools(vector_store=empty_store, llm_client=llm)
    assert empty_tools["search_explanations_and_issues"](
        {"query_text": "프로모션", "org_ids": ["ORG_01"], "year_month_from": "2026-07", "year_month_to": "2026-09"},
        ctx_app,
    ).status is ToolStatus.NO_DATA_FOUND

    assert search_mem(
        {"query_text": "", "org_ids": ["ORG_01"], "year_month_from": "2026-07", "year_month_to": "2026-09"},
        ctx_app,
    ).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert search_mem(
        {"query_text": "프로모션", "org_ids": ["ORG_01"], "year_month_from": "2026-10", "year_month_to": "2026-09"},
        ctx_app,
    ).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert search_mem(
        {"query_text": "프로모션", "org_ids": ["ORG_02"], "year_month_from": "2026-07", "year_month_to": "2026-09"},
        ctx_app,
    ).status is ToolStatus.PERMISSION_DENIED


def test_reconcile_explanation_and_classify_window_forwarding_and_errors() -> None:
    pnl_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month=ym)
        for ym in ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10")
    ] + [
        _make_pnl(org_id="ORG_01", account_code="4100", year_month="2026-09", sheet_type=SheetType.REVENUE),
        _make_pnl(org_id="ORG_02", org_name="2사업부", account_code="5200", year_month="2026-09"),
    ]
    explanations = [
        _make_explanation("DOC-202609-001", org_id="ORG_01", account_code="5200", year_month="2026-09"),
        _make_explanation("DOC-ORG2-001", org_id="ORG_02", org_name="2사업부", account_code="5200", year_month="2026-09"),
    ]
    captured: list[dict[str, Any]] = []

    def fake_builder(**kwargs: Any) -> ReportRPrime:
        captured.append(kwargs)
        return _make_report_r_prime(
            approval_status=ApprovalStatus.UNAPPROVED if kwargs["include_unapproved"] else ApprovalStatus.APPROVED
        )

    tools = build_qna_tools(
        monthly_pnl=pnl_rows,
        explanations=explanations,
        llm_client=LLMClient(use_mock=True),
        r_prime_builder=fake_builder,
    )
    reconcile_tool = tools["reconcile_explanation_and_classify"]

    # 1. 권한 위반 시 builder 호출 0회
    ctx_denied = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    res_denied = reconcile_tool({"org_id": "ORG_02", "account_code": "5200", "year_month": "2026-09"}, ctx_denied)
    assert res_denied.status is ToolStatus.PERMISSION_DENIED
    assert len(captured) == 0

    # 2. Happy path: t-3 ~ t 정확히 4개월(06~09)만 전달 + 타 조직 소명 제외 + R' Fact/Evidence 변환
    ctx_ok = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="EXPLANATION_VERIFICATION",
    )
    res_ok = reconcile_tool(
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-001"},
        ctx_ok,
    )
    assert res_ok.status is ToolStatus.OK
    assert len(captured) == 1
    assert [r.year_month for r in captured[0]["monthly_pnl"]] == ["2026-06", "2026-07", "2026-08", "2026-09"]
    assert [d.doc_id for d in captured[0]["explanations"]] == ["DOC-202609-001"]
    assert captured[0]["include_unapproved"] is True
    assert captured[0]["unapproved_reason"] == "EXPLANATION_VERIFICATION"

    amounts = [f.slot.amount_krw_thousand for f in res_ok.facts if f.slot.amount_krw_thousand is not None]
    assert amounts == [3_000_000, 2_500_000, 500_000]
    rates = [f.slot.rate_decimal for f in res_ok.facts if f.slot.rate_decimal is not None]
    assert rates == [Decimal("0.8333")]
    assert len(res_ok.evidence_docs) == 1
    assert _is_safely_masked(res_ok.masked_evidence[0]) is True

    # 3. NotImplementedError 발생 빌더 → TOOL_TIMEOUT_OR_ERROR (R_PRIME_NOT_IMPLEMENTED)
    def stub_builder(**kwargs: Any) -> ReportRPrime:
        raise NotImplementedError("stub")

    stub_tools = build_qna_tools(
        monthly_pnl=pnl_rows,
        explanations=explanations,
        llm_client=LLMClient(use_mock=True),
        r_prime_builder=stub_builder,
    )
    res_stub = stub_tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"},
        ctx_denied,
    )
    assert res_stub.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert res_stub.error_code == "R_PRIME_NOT_IMPLEMENTED"

    # 4. LookupError → NO_DATA_FOUND, RuntimeError → TOOL_TIMEOUT_OR_ERROR
    def missing_builder(**kwargs: Any) -> ReportRPrime:
        raise LookupError("not found")

    def crashing_builder(**kwargs: Any) -> ReportRPrime:
        raise RuntimeError("boom")

    assert build_qna_tools(monthly_pnl=pnl_rows, r_prime_builder=missing_builder)[
        "reconcile_explanation_and_classify"
    ]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx_denied).status is ToolStatus.NO_DATA_FOUND

    assert build_qna_tools(monthly_pnl=pnl_rows, r_prime_builder=crashing_builder)[
        "reconcile_explanation_and_classify"
    ]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx_denied).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR

    # 5. Defense-in-depth: builder가 타 조직 또는 비허용 미승인 R'를 반환해도 차단
    def foreign_builder(**kwargs: Any) -> ReportRPrime:
        return _make_report_r_prime(org_id="ORG_99", org_name="9사업부")

    assert build_qna_tools(monthly_pnl=pnl_rows, r_prime_builder=foreign_builder)[
        "reconcile_explanation_and_classify"
    ]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx_denied).status is ToolStatus.PERMISSION_DENIED

    def leaky_unapp_builder(**kwargs: Any) -> ReportRPrime:
        return _make_report_r_prime(approval_status=ApprovalStatus.UNAPPROVED)

    assert build_qna_tools(monthly_pnl=pnl_rows, r_prime_builder=leaky_unapp_builder)[
        "reconcile_explanation_and_classify"
    ]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx_denied).status is ToolStatus.UNAPPROVED_ACCESS_DENIED


# =====================================================================
# 5. 멀티턴 ID 비충돌 & 오케스트레이터 E2E 통합 테스트
# =====================================================================


def test_multi_turn_calls_never_collide_fact_ids_or_ref_aliases() -> None:
    rows = [_make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09")]
    docs = [
        _make_explanation("DOC-1", org_id="ORG_01", account_code="5200", year_month="2026-09", text="첫 번째 프로모션 10억원."),
        _make_explanation("DOC-2", org_id="ORG_01", account_code="5200", year_month="2026-08", text="두 번째 프로모션 20억원."),
    ]
    tools = build_qna_tools(monthly_pnl=rows, explanations=docs)
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))

    r1 = tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx)
    r2 = tools["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx)
    r3 = tools["search_explanations_and_issues"](
        {"query_text": "첫 번째", "org_ids": ["ORG_01"], "year_month_from": "2026-09", "year_month_to": "2026-09"},
        ctx,
    )
    r4 = tools["search_explanations_and_issues"](
        {"query_text": "두 번째", "org_ids": ["ORG_01"], "year_month_from": "2026-08", "year_month_to": "2026-08"},
        ctx,
    )

    all_fact_ids = [f.fact_id for r in (r1, r2, r3, r4) for f in r.facts]
    all_refs = [d.ref_alias for r in (r1, r2, r3, r4) for d in r.evidence_docs]
    assert len(all_fact_ids) == len(set(all_fact_ids))
    assert len(all_refs) == len(set(all_refs))


def test_e2e_orchestrator_with_real_tools_answer_unapproved_and_permission_refuse() -> None:
    rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", base_amount=10_000_000, curr_amount=13_000_000),
    ]
    raw_secret = "신규 프로모션 집행으로 판촉비 30억원이 증가했습니다."
    docs = [_make_explanation("DOC-202609-001", org_id="ORG_01", account_code="5200", text=raw_secret)]

    # 1. 표준 E2E: Tier-1(calc_top_n_variance) → Tier-2(search_explanations_and_issues) → ANSWER
    tools = build_qna_tools(monthly_pnl=rows, explanations=docs)
    prompts: list[str] = []
    idx = {"i": 0}

    def _mock_flow(prompt: str, response_model: type[Any], system_prompt: str | None) -> Any:
        prompts.append(prompt)
        step = idx["i"]
        idx["i"] += 1
        if step == 0:
            return AgentTurnDecision(
                action="CALL_TOOL",
                tool_name="calc_top_n_variance",
                tool_args_json='{"org_ids": ["ORG_01"], "year_month": "2026-09", "top_n": 3}',
            )
        if step == 1:
            return AgentTurnDecision(
                action="CALL_TOOL",
                tool_name="search_explanations_and_issues",
                tool_args_json='{"query_text": "프로모션", "org_ids": ["ORG_01"], "year_month_from": "2026-09", "year_month_to": "2026-09"}',
            )
        # 프롬프트의 [FACTS]/[MASKED_EVIDENCE]에서 실제 할당된 placeholder/ref_alias를 사용
        return AgentTurnDecision(
            action="FINAL_ANSWER",
            answer_draft=QnAAnswerDraft(
                evidence_notes=("1사업부 2026년 9월 판촉비 상위 갭 및 소명 확인",),
                summary_template="2026년 9월 1사업부 판촉비는 계획 대비 ⟨F_0001⟩ 변동했습니다.",
                base_version_id="v2.1",
                findings=(
                    QnAFindingDraft(
                        category=FindingCategory.VARIANCE_DRIVER,
                        template="프로모션 집행으로 판촉비가 ⟨F_0001⟩ 변동했습니다.",
                        citation_refs=("REF-02",),
                    ),
                ),
                citations=(QnACitationSelection(ref_alias="REF-02", sentence_idx=0),),
            ),
        )

    llm = LLMClient(use_mock=True, mock_structured=_mock_flow)
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    run_res = run_qna_orchestrator(ctx, llm, tools)
    assert run_res.response.response_type is ResponseType.ANSWER
    assert run_res.used_fallback is False
    assert run_res.verification_retries == 0
    assert run_res.response.answer is not None
    assert "+30.00억원" in run_res.response.answer.summary
    assert run_res.response.answer.citations[0].excerpt == raw_secret
    assert all("30억원" not in p for p in prompts)

    # 2. 미승인 포함 E2E: reconcile_explanation_and_classify → [미승인] 라벨 검증
    unapp_tools = build_qna_tools(
        monthly_pnl=rows,
        explanations=[
            _make_explanation(
                "DOC-UNAPP-1",
                org_id="ORG_01",
                account_code="5200",
                text="가결산 판촉비 25억원 반영.",
                approval_status=ApprovalStatus.UNAPPROVED,
            )
        ],
        r_prime_builder=lambda **kw: _make_report_r_prime(
            doc_id="DOC-UNAPP-1", approval_status=ApprovalStatus.UNAPPROVED
        ),
    )
    unapp_idx = {"i": 0}

    def _mock_unapp(prompt: str, response_model: type[Any], system_prompt: str | None) -> Any:
        step = unapp_idx["i"]
        unapp_idx["i"] += 1
        if step == 0:
            return AgentTurnDecision(
                action="CALL_TOOL",
                tool_name="get_pnl_version_data",
                tool_args_json='{"org_ids": ["ORG_01"], "year_month": "2026-09"}',
            )
        if step == 1:
            return AgentTurnDecision(
                action="CALL_TOOL",
                tool_name="reconcile_explanation_and_classify",
                tool_args_json='{"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-UNAPP-1"}',
            )
        return AgentTurnDecision(
            action="FINAL_ANSWER",
            answer_draft=QnAAnswerDraft(
                summary_template="[미승인] 1사업부 판촉비 소명 검증 결과 미소명 잔액은 ⟨F_0007⟩입니다.",
                base_version_id="v2.1",
                findings=(
                    QnAFindingDraft(
                        category=FindingCategory.RECONCILIATION,
                        template="[미승인] 소명 인정 합계는 ⟨F_0006⟩이며 미소명 잔액은 ⟨F_0007⟩입니다.",
                        citation_refs=("REF-02",),
                    ),
                ),
                citations=(QnACitationSelection(ref_alias="REF-02", sentence_idx=0),),
            ),
        )

    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="EXPLANATION_VERIFICATION",
    )
    res_unapp = run_qna_orchestrator(ctx_unapp, LLMClient(use_mock=True, mock_structured=_mock_unapp), unapp_tools)
    assert res_unapp.response.response_type is ResponseType.ANSWER
    assert res_unapp.used_fallback is False
    assert res_unapp.response.answer is not None
    assert "[미승인]" in res_unapp.response.answer.summary
    assert res_unapp.response.answer.citations[0].status_label == "[미승인]"
    assert res_unapp.response.answer.citations[0].excerpt.startswith("[미승인] ")

    # 3. 권한 위반 E2E: LLM이 tool_args_json으로 타 조직(ORG_02) 요청 → 즉시 PERMISSION_DENIED REFUSE
    deny_tools = build_qna_tools(monthly_pnl=rows, explanations=docs)
    deny_llm = LLMClient(
        use_mock=True,
        mock_structured=lambda p, m, s: AgentTurnDecision(
            action="CALL_TOOL",
            tool_name="get_pnl_version_data",
            tool_args_json='{"org_ids": ["ORG_02"], "year_month": "2026-09"}',
        ),
    )
    res_deny = run_qna_orchestrator(ctx, deny_llm, deny_tools)
    assert res_deny.response.response_type is ResponseType.REFUSE
    assert res_deny.response.refusal is not None
    assert res_deny.response.refusal.refusal_code is RefusalCode.PERMISSION_DENIED


def test_edge_branches_across_all_five_tools() -> None:
    """각 도구의 경계 분기(0갭·0기준·다조직·미지정 버전·벡터 예외·인자 오류·markdown fallback)를 검증한다."""
    flat_row = _make_pnl(org_id="ORG_01", account_code="5400", account_name="임차료", base_amount=2_000_000, curr_amount=2_000_000)
    zero_base_row = _make_pnl(org_id="ORG_02", org_name="2사업부", account_code="4100", account_name="매출액", sheet_type=SheetType.REVENUE, base_amount=0, curr_amount=5_000_000)
    prior_only_row = _make_pnl(org_id="ORG_01", account_code="5300", account_name="광고비", year_month="2026-08", base_amount=1_000_000, curr_amount=1_200_000)
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01", "ORG_02"}))

    tools = build_qna_tools(monthly_pnl=[flat_row, zero_base_row, prior_only_row])

    # 1. get_pnl_version_data: 0갭(FLAT/NEUTRAL), 없는 버전, 잘못된 sheet_type/account_codes/version_id
    r_flat = tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["5400"]}, ctx)
    assert r_flat.status is ToolStatus.OK
    assert any(f.slot.numeric_direction is SlotDirection.FLAT and f.slot.business_favorability is SlotFavorability.NEUTRAL for f in r_flat.facts)
    assert tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v9.9"}, ctx).status is ToolStatus.NO_DATA_FOUND
    assert tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "sheet_type": 123}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": []}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": [123]}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert tools["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": ""}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR

    # 2. calc_top_n_variance: 다조직 요청 시 기준값 0 행(gap_rate=None) 처리 및 단일 조직 전용 OP_TOTAL 미발급
    r_multi = tools["calc_top_n_variance"]({"org_ids": ["ORG_01", "ORG_02"], "year_month": "2026-09"}, ctx)
    assert r_multi.status is ToolStatus.OK
    assert all(f.provenance.account_code != "OP_TOTAL" for f in r_multi.facts)
    r_single_op = tools["calc_top_n_variance"]({"org_ids": ["ORG_02"], "year_month": "2026-09"}, ctx)
    op_facts = [f for f in r_single_op.facts if f.provenance.account_code == "OP_TOTAL"]
    assert len(op_facts) == 1 and op_facts[0].provenance.org_id == "ORG_02"

    # 3. analyze_trend_and_baseline: 당월 존재 2개 페어만 반환(전월만 있는 5300 제외) + YoY/QoQ None
    r_trend = tools["analyze_trend_and_baseline"]({"org_ids": ["ORG_01", "ORG_02"], "year_month": "2026-09", "window_months": 3}, ctx)
    assert r_trend.status is ToolStatus.OK
    assert len(r_trend.evidence_docs) == 2
    assert {d.account_code for d in r_trend.evidence_docs} == {"5400", "4100"}

    # 4. search_explanations_and_issues: vector_store 예외 → TOOL_TIMEOUT_OR_ERROR
    class _BrokenStore:
        def count(self) -> int:
            raise RuntimeError("chroma offline")

    broken_tools = build_qna_tools(vector_store=_BrokenStore())  # type: ignore[arg-type]
    r_err = broken_tools["search_explanations_and_issues"](
        {"query_text": "프로모션", "org_ids": ["ORG_01"], "year_month_from": "2026-07", "year_month_to": "2026-09"},
        ctx,
    )
    assert r_err.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert r_err.error_code == "SEARCH_EXECUTION_ERROR"

    # 5. reconcile_explanation_and_classify: 잘못된 인자 + coverage_rate=None + markdown fallback
    report_no_cov = _make_report_r_prime(doc_id="DOC-MARKDOWN-ONLY").model_copy(
        update={
            "reconciliation": ReconciliationSummary(
                target_gap=0,
                explained_sum=0,
                unexplained_gap=0,
                coverage_rate=None,
                status=ReconciliationStatus.NO_AMOUNT_MENTIONED,
            )
        }
    )
    rec_tools = build_qna_tools(monthly_pnl=[flat_row], r_prime_builder=lambda **kw: report_no_cov)
    assert rec_tools["reconcile_explanation_and_classify"]({"org_id": "ORG_01", "account_code": "", "year_month": "2026-09"}, ctx).status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    r_md = rec_tools["reconcile_explanation_and_classify"]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx)
    assert r_md.status is ToolStatus.OK
    assert len(r_md.facts) == 3  # coverage_rate=None 제외
    assert any("미소명 잔액" in s for s in r_md.evidence_docs[0].sentences)
    assert _is_safely_masked(r_md.masked_evidence[0]) is True


def test_three_tier_op_fact_uses_conservative_aggregate_approval_status() -> None:
    """혼합 승인 상태(APPROVED 최대 갭 + UNAPPROVED/REJECTED 보조 행)에서 영업이익 합산 Fact가 보수적 상태를 따른다."""
    rev_app = _make_pnl(
        org_id="ORG_01", account_code="4100", account_name="매출액",
        sheet_type=SheetType.REVENUE, base_amount=10_000_000, curr_amount=15_000_000,
    )
    opex_unapp = _make_pnl(
        org_id="ORG_01", account_code="5200", account_name="판촉비",
        sheet_type=SheetType.OPEX, base_amount=2_000_000, curr_amount=3_000_000,
    )
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )

    # 최대 갭 행(4100)이 APPROVED여도 5200이 UNAPPROVED면 영업이익 합산 Fact는 UNAPPROVED
    tools_unapp = build_qna_tools(
        monthly_pnl=[rev_app, opex_unapp],
        pnl_approval_statuses={("ORG_01", "5200", "2026-09"): ApprovalStatus.UNAPPROVED},
    )
    res_unapp = tools_unapp["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx_unapp)
    op_fact_unapp = next(f for f in res_unapp.facts if f.provenance.account_code == "OP_TOTAL")
    assert op_fact_unapp.provenance.approval_status is ApprovalStatus.UNAPPROVED

    # REJECTED가 포함되면 영업이익 합산 Fact는 REJECTED(가장 보수적)
    tools_rej = build_qna_tools(
        monthly_pnl=[rev_app, opex_unapp],
        pnl_approval_statuses={("ORG_01", "5200", "2026-09"): ApprovalStatus.REJECTED},
    )
    res_rej = tools_rej["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx_unapp)
    op_fact_rej = next(f for f in res_rej.facts if f.provenance.account_code == "OP_TOTAL")
    assert op_fact_rej.provenance.approval_status is ApprovalStatus.REJECTED


def test_vector_store_nollm_filters_account_codes_before_top_k_slice(tmp_path: Path) -> None:
    """llm_client=None 경로에서 account_codes 필터가 top_k 슬라이스 전에 적용돼 누락이 없다."""
    doc_other = _make_explanation(
        "DOC-OTHER-1", org_id="ORG_01", account_code="5300", year_month="2026-09",
        text="프로모션 프로모션 광고비 20억원 집행.",
    )
    doc_target = _make_explanation(
        "DOC-TARGET-1", org_id="ORG_01", account_code="5200", year_month="2026-09",
        text="판촉비 10억원 증가.",
    )
    store = ReasonVectorStore(persist_dir=tmp_path)
    llm = LLMClient(use_mock=True)
    docs = [doc_other, doc_target]
    store.upsert(docs, [_make_tagging(d) for d in docs], llm.embed_texts([d.text for d in docs]))

    tools = build_qna_tools(vector_store=store)
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    res = tools["search_explanations_and_issues"](
        {
            "query_text": "프로모션",
            "org_ids": ["ORG_01"],
            "year_month_from": "2026-09",
            "year_month_to": "2026-09",
            "account_codes": ["5200"],
            "top_k": 1,
        },
        ctx,
    )
    assert res.status is ToolStatus.OK
    assert [d.doc_id for d in res.evidence_docs] == ["DOC-TARGET-1"]


# =====================================================================
# 6. Claude 리뷰 보완 — Fail-Closed 버전·보안 변이 9종·R' 대조·마스킹 패스 분리
# =====================================================================


def test_non_base_version_without_status_map_is_fail_closed_across_all_tier1_tools() -> None:
    """필수 1: 상태 맵 없는 비기준 버전은 승인본 전용 ctx에서 차단되고 미승인 허용 시 UNAPPROVED로 표기된다."""
    base_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09", base_amount=10_000_000, curr_amount=13_000_000),
    ]
    draft_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09", base_amount=10_000_000, curr_amount=15_000_000),
    ]
    tools = build_qna_tools(
        monthly_pnl=base_rows,
        version_pnl_map={"v2.1": base_rows, "v3.0-draft": draft_rows},
    )
    ctx_approved_only = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}), base_version_id="v2.1")
    ctx_unapp_allowed = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )

    for tool_name in ("get_pnl_version_data", "calc_top_n_variance", "analyze_trend_and_baseline"):
        handler = tools[tool_name]
        # 비기준 버전 + 상태 맵 없음 + 승인본 전용 → 차단(NO_DATA_FOUND)
        res_blocked = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v3.0-draft"}, ctx_approved_only)
        assert res_blocked.status is ToolStatus.NO_DATA_FOUND, f"{tool_name} 비기준 버전 우회 발생"

        # 비기준 버전 + 미승인 허용 컨텍스트 → OK + 모든 provenance UNAPPROVED
        res_unapp = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v3.0-draft"}, ctx_unapp_allowed)
        assert res_unapp.status is ToolStatus.OK, f"{tool_name} 미승인 허용 실패"
        assert res_unapp.facts
        assert all(f.provenance.approval_status is ApprovalStatus.UNAPPROVED for f in res_unapp.facts)
        assert all(d.approval_status is ApprovalStatus.UNAPPROVED for d in res_unapp.evidence_docs)

        # 기준 버전(v2.1)은 상태 맵 없이도 APPROVED
        res_base = handler({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v2.1"}, ctx_approved_only)
        assert res_base.status is ToolStatus.OK
        assert all(f.provenance.approval_status is ApprovalStatus.APPROVED for f in res_base.facts)


def test_security_defense_in_depth_fake_vector_store_and_tier1_org_scope() -> None:
    """필수 3: 가짜 벡터스토어 오염 레코드 5종 차단(llm 있음/없음), Tier-1 조직 스코프, is_record_permitted 사유 단독 검증."""
    contaminated = [
        {
            "id": "DOC-GOOD",
            "document": "정상 승인 판촉비 10억원 증가.",
            "metadata": {"org_id": "ORG_01", "org_name": "1사업부", "account_code": "5200", "year_month": "2026-08", "approval_status": "APPROVED"},
        },
        {
            "id": "DOC-BAD-ORG",
            "document": "타 조직 판촉비 10억원 증가.",
            "metadata": {"org_id": "ORG_02", "org_name": "2사업부", "account_code": "5200", "year_month": "2026-08", "approval_status": "APPROVED"},
        },
        {
            "id": "DOC-BAD-UNAPP",
            "document": "미승인 판촉비 10억원 증가.",
            "metadata": {"org_id": "ORG_01", "org_name": "1사업부", "account_code": "5200", "year_month": "2026-08", "approval_status": "UNAPPROVED"},
        },
        {
            "id": "DOC-BAD-MONTH",
            "document": "기간 밖 판촉비 10억원 증가.",
            "metadata": {"org_id": "ORG_01", "org_name": "1사업부", "account_code": "5200", "year_month": "2026-06", "approval_status": "APPROVED"},
        },
        {
            "id": "DOC-BAD-ACCOUNT",
            "document": "타 계정 광고비 10억원 증가.",
            "metadata": {"org_id": "ORG_01", "org_name": "1사업부", "account_code": "5300", "year_month": "2026-08", "approval_status": "APPROVED"},
        },
        {
            "id": "DOC-MISSING-STATUS",
            "document": "승인 상태 메타 누락 판촉비 10억원 증가.",
            "metadata": {"org_id": "ORG_01", "org_name": "1사업부", "account_code": "5200", "year_month": "2026-08"},
        },
    ]

    class _LeakyFakeVectorStore:
        def count(self) -> int:
            return len(contaminated)

        def query_similar(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
            return list(contaminated)

        def get_by_month_range(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
            return list(contaminated)

    ctx_both_allowed = _base_ctx(allowed_org_ids=frozenset({"ORG_01", "ORG_02"}))
    query_args = {
        "query_text": "판촉비",
        "org_ids": ["ORG_01"],
        "year_month_from": "2026-07",
        "year_month_to": "2026-09",
        "account_codes": ["5200"],
        "top_k": 10,
    }

    # A. llm_client 있음 (query_similar 경로) & llm_client 없음 (get_by_month_range 경로)
    for client in (LLMClient(use_mock=True), None):
        tools = build_qna_tools(vector_store=_LeakyFakeVectorStore(), llm_client=client)  # type: ignore[arg-type]
        res = tools["search_explanations_and_issues"](query_args, ctx_both_allowed)
        assert res.status is ToolStatus.OK
        assert [d.doc_id for d in res.evidence_docs] == ["DOC-GOOD"]

    # B. 미승인 허용 컨텍스트에서는 approval_status 누락 레코드가 UNAPPROVED로 취급돼 표기됨
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01", "ORG_02"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="EXPLANATION_VERIFICATION",
    )
    tools_unapp = build_qna_tools(vector_store=_LeakyFakeVectorStore(), llm_client=LLMClient(use_mock=True))  # type: ignore[arg-type]
    res_unapp = tools_unapp["search_explanations_and_issues"](query_args, ctx_unapp)
    by_id = {d.doc_id: d for d in res_unapp.evidence_docs}
    assert set(by_id.keys()) == {"DOC-GOOD", "DOC-BAD-UNAPP", "DOC-MISSING-STATUS"}
    assert by_id["DOC-MISSING-STATUS"].approval_status is ApprovalStatus.UNAPPROVED

    # C. allowed={ORG_01, ORG_02}, 요청 org_ids=["ORG_01"] → Tier-1 3종 모두 ORG_01 행만 반환
    pnl_two_orgs = [
        _make_pnl(org_id="ORG_01", org_name="1사업부", account_code="5200", year_month="2026-09"),
        _make_pnl(org_id="ORG_02", org_name="2사업부", account_code="5200", year_month="2026-09", curr_amount=20_000_000),
    ]
    t1_tools = build_qna_tools(monthly_pnl=pnl_two_orgs)
    for t1_name in ("get_pnl_version_data", "calc_top_n_variance", "analyze_trend_and_baseline"):
        t1_res = t1_tools[t1_name]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx_both_allowed)
        assert t1_res.status is ToolStatus.OK
        assert {f.provenance.org_id for f in t1_res.facts} == {"ORG_01"}
        assert {d.org_id for d in t1_res.evidence_docs} == {"ORG_01"}

    # D. is_record_permitted: include_unapproved=True & can_view=True & reason=None → 미승인 False (사유 검사 단독 검증)
    no_reason_ctx = QnARequestContext.model_construct(
        user_query="q",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason=None,
    )
    assert is_record_permitted("ORG_01", ApprovalStatus.UNAPPROVED, no_reason_ctx) is False
    assert is_record_permitted("ORG_01", ApprovalStatus.REJECTED, no_reason_ctx) is False
    assert is_record_permitted("ORG_01", ApprovalStatus.APPROVED, no_reason_ctx) is True


def test_reconcile_r_prime_result_metadata_mismatch_blocked() -> None:
    """선택 4: R' 반환값의 org_id·account_code·year_month·doc_id 불일치를 모두 차단한다."""
    pnl = [_make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09")]
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01", "ORG_02"}))

    mismatch_cases = [
        (
            {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"},
            _make_report_r_prime(org_id="ORG_02", org_name="2사업부"),
        ),
        (
            {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"},
            _make_report_r_prime(account_code="4100", account_name="매출액"),
        ),
        (
            {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"},
            _make_report_r_prime(year_month="2026-08"),
        ),
        (
            {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": "DOC-202609-001"},
            _make_report_r_prime(doc_id="DOC-OTHER-999"),
        ),
    ]
    for req_args, mismatched_report in mismatch_cases:
        tools = build_qna_tools(monthly_pnl=pnl, r_prime_builder=lambda _r=mismatched_report, **kw: _r)
        res = tools["reconcile_explanation_and_classify"](req_args, ctx)
        assert res.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
        assert res.error_code == "R_PRIME_RESULT_MISMATCH"


def test_comma_quantity_masking_and_independent_masking_passes() -> None:
    """선택 5 & 7: 천 단위 쉼표 수량 깨짐 방지 및 1차/사후 마스킹 패스 각각 독립 누출 0건 검증."""
    from qna.evidence_masking import _collect_initial_mask_spans, _fallback_mask_leaks, _replace_spans

    # 선택 5: "1,200개"·"1,200건"이 "[AMT_01],200개"처럼 깨지지 않고 단일 토큰으로 마스킹되며 금액도 정상 마스킹
    for qty_sent in ("신규 물량 1,200개 및 거래 1,200건이 증가했습니다.", "금액 1,200억과 1,200,000원이 반영되었습니다."):
        masked = mask_evidence_sentence(qty_sent)
        assert ",200개" not in masked
        assert ",200건" not in masked
        assert "1,200" not in masked
        assert _has_unbound_numeral(masked, _MASKED_TOKEN_RE) is False

    # 선택 7: 1차 패스 단독 & 사후 패스 단독 각각 누출 0건 검증
    probes = (
        "2025-07 K-IFRS 1115 B2B 3PL 매출이 12억 3,400만원(-5.2%) 및 1,200건, 350,000천원, 2.5배, 123 발생.",
        "전년 대비 두 배 늘고 절반 수준 감소하며 삼억원 추가 집행, △1,234,567원 반영.",
    )
    for sent in probes:
        pass1_only = _replace_spans(sent, _collect_initial_mask_spans(sent), start_index=1)
        assert _has_unbound_numeral(pass1_only, _MASKED_TOKEN_RE) is False, f"1차 패스 누출: {pass1_only!r}"

        pass2_only = _fallback_mask_leaks(sent, next_seq=1)
        assert _has_unbound_numeral(pass2_only, _MASKED_TOKEN_RE) is False, f"사후 패스 누출: {pass2_only!r}"

    assert RPrimeBuilder is not None


def test_row_approval_map_cannot_override_unapproved_version_status() -> None:
    """2차 필수: 행 단위 승인 맵이 버전 기본 승인 상태(UNAPPROVED/REJECTED)를 덮어쓸 수 없다."""
    assert most_conservative_status() is ApprovalStatus.UNAPPROVED
    assert most_conservative_status(ApprovalStatus.APPROVED, ApprovalStatus.APPROVED) is ApprovalStatus.APPROVED
    assert most_conservative_status(ApprovalStatus.UNAPPROVED, ApprovalStatus.APPROVED) is ApprovalStatus.UNAPPROVED
    assert most_conservative_status(ApprovalStatus.REJECTED, ApprovalStatus.UNAPPROVED, ApprovalStatus.APPROVED) is ApprovalStatus.REJECTED

    base_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09", base_amount=10_000_000, curr_amount=13_000_000),
        _make_pnl(org_id="ORG_01", account_code="5300", account_name="광고비", year_month="2026-09", base_amount=2_000_000, curr_amount=4_000_000),
    ]
    draft_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09", base_amount=10_000_000, curr_amount=16_000_000),
    ]
    ctx_approved = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}), base_version_id="v2.1")
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )

    # A. 초안 UNAPPROVED 명시 + 행 APPROVED → 승인본 전용 NO_DATA_FOUND, 미승인 허용 시 OK & provenance UNAPPROVED
    tools_explicit = build_qna_tools(
        monthly_pnl=base_rows,
        version_pnl_map={"v2.1": base_rows, "v3.0-draft": draft_rows},
        version_approval_statuses={"v3.0-draft": ApprovalStatus.UNAPPROVED},
        pnl_approval_statuses={
            ("ORG_01", "5200", "2026-09"): ApprovalStatus.APPROVED,
            ("ORG_01", "5300", "2026-09"): ApprovalStatus.UNAPPROVED,
        },
    )
    # B. 초안 미등록(상태 맵 없음) + 행 APPROVED → 승인본 전용 NO_DATA_FOUND, 미승인 허용 시 OK & provenance UNAPPROVED
    tools_unregistered = build_qna_tools(
        monthly_pnl=base_rows,
        version_pnl_map={"v2.1": base_rows, "v3.0-draft": draft_rows},
        pnl_approval_statuses={("ORG_01", "5200", "2026-09"): ApprovalStatus.APPROVED},
    )

    for tool_name in ("get_pnl_version_data", "calc_top_n_variance", "analyze_trend_and_baseline"):
        # 1) 초안 UNAPPROVED 명시 + 행 APPROVED
        r_exp_blocked = tools_explicit[tool_name]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v3.0-draft"}, ctx_approved)
        assert r_exp_blocked.status is ToolStatus.NO_DATA_FOUND, f"{tool_name}: 초안 UNAPPROVED 우회"
        r_exp_unapp = tools_explicit[tool_name]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v3.0-draft"}, ctx_unapp)
        assert r_exp_unapp.status is ToolStatus.OK
        assert r_exp_unapp.facts and all(f.provenance.approval_status is ApprovalStatus.UNAPPROVED for f in r_exp_unapp.facts)
        assert all(d.approval_status is ApprovalStatus.UNAPPROVED for d in r_exp_unapp.evidence_docs)

        # 2) 초안 미등록 + 행 APPROVED
        r_unreg_blocked = tools_unregistered[tool_name]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v3.0-draft"}, ctx_approved)
        assert r_unreg_blocked.status is ToolStatus.NO_DATA_FOUND, f"{tool_name}: 미등록 초안 우회"
        r_unreg_unapp = tools_unregistered[tool_name]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v3.0-draft"}, ctx_unapp)
        assert r_unreg_unapp.status is ToolStatus.OK
        assert r_unreg_unapp.facts and all(f.provenance.approval_status is ApprovalStatus.UNAPPROVED for f in r_unreg_unapp.facts)

        # 3) 기준 버전(v2.1) + 행 5300 UNAPPROVED → 5300 제외, 5200만 APPROVED 반환(기존 동작 유지)
        r_base = tools_explicit[tool_name]({"org_ids": ["ORG_01"], "year_month": "2026-09", "version_id": "v2.1"}, ctx_approved)
        assert r_base.status is ToolStatus.OK
        assert {d.account_code for d in r_base.evidence_docs} == {"5200"}
        assert all(f.provenance.approval_status is ApprovalStatus.APPROVED for f in r_base.facts)


def test_calc_top_n_variance_omits_op_total_when_org_month_has_filtered_unapproved_row() -> None:
    """PR #486 B 리뷰 ①: 동일 조직·월 원본 행 중 미승인 행이 필터링되면 왜곡된 OP_TOTAL을 발급하지 않는다."""
    rev_app = _make_pnl(
        org_id="ORG_01", account_code="4100", account_name="매출액",
        sheet_type=SheetType.REVENUE, base_amount=10_000_000, curr_amount=12_000_000,
    )  # +20억
    opex_unapp = _make_pnl(
        org_id="ORG_01", account_code="5200", account_name="판촉비",
        sheet_type=SheetType.OPEX, base_amount=5_000_000, curr_amount=8_000_000,
    )  # +30억 (실제 영업이익 갭 = -10억)
    other_org_unapp = _make_pnl(
        org_id="ORG_02", org_name="2사업부", account_code="5200", account_name="판촉비",
        sheet_type=SheetType.OPEX, base_amount=1_000_000, curr_amount=2_000_000,
    )
    tools = build_qna_tools(
        monthly_pnl=[rev_app, opex_unapp, other_org_unapp],
        pnl_approval_statuses={
            ("ORG_01", "5200", "2026-09"): ApprovalStatus.UNAPPROVED,
            ("ORG_02", "5200", "2026-09"): ApprovalStatus.UNAPPROVED,
        },
    )

    # 승인본 전용 ctx: 판촉비(UNAPPROVED)가 빠졌으므로 +20억(APPROVED)으로 왜곡된 OP_TOTAL 미발급
    ctx_approved = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    res_app = tools["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx_approved)
    assert res_app.status is ToolStatus.OK
    assert all(f.provenance.account_code != "OP_TOTAL" for f in res_app.facts)
    assert any(f.provenance.account_code == "4100" for f in res_app.facts)

    # 미승인 허용 ctx: 원본 2행 모두 포함되므로 실제 영업이익 갭(-10억, UNAPPROVED) 정상 발급
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    res_unapp = tools["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx_unapp)
    assert res_unapp.status is ToolStatus.OK
    op_facts = [f for f in res_unapp.facts if f.provenance.account_code == "OP_TOTAL"]
    assert len(op_facts) == 1
    assert op_facts[0].slot.amount_krw_thousand == -1_000_000
    assert op_facts[0].provenance.approval_status is ApprovalStatus.UNAPPROVED


def test_analyze_trend_window_completeness_and_no_future_anchor() -> None:
    """PR #486 B 리뷰 ②: 창 내 모든 달이 있을 때만 합산 Fact를 발급하고, 기준 행은 창 안에서만 고른다."""
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))

    # 1. 창(07·08·09) 3개월 모두 존재 (+ 미래 11월 행 혼재) → 3개월 합산 Fact 발급, 기준 행 09월
    full_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-07", curr_amount=10_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-08", curr_amount=12_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09", curr_amount=15_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-11", curr_amount=99_000_000),
    ]
    res_full = build_qna_tools(monthly_pnl=full_rows)["analyze_trend_and_baseline"](
        {"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["5200"], "window_months": 3},
        ctx,
    )
    assert res_full.status is ToolStatus.OK
    sum_facts_full = [f for f in res_full.facts if "최근 3개월 합산 실적" in f.slot.semantic_hint]
    assert len(sum_facts_full) == 1
    assert sum_facts_full[0].slot.amount_krw_thousand == 37_000_000
    assert res_full.evidence_docs[0].year_month == "2026-09"

    # 2. 창 내 당월(09월) 빠지고 07·08월 + 미래 11월만 존재 → NO_DATA_FOUND (사실·근거 문서 없음)
    partial_rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-07", curr_amount=10_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-08", curr_amount=12_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-11", curr_amount=99_000_000),
    ]
    res_partial = build_qna_tools(monthly_pnl=partial_rows)["analyze_trend_and_baseline"](
        {"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["5200"], "window_months": 3},
        ctx,
    )
    assert res_partial.status is ToolStatus.NO_DATA_FOUND
    assert res_partial.facts == ()
    assert res_partial.evidence_docs == ()

    # 3. 계정 A(5200)는 당월(09월) 존재, 계정 B(5300)는 과거 달(08월)만 존재 → A 결과만 반환, B 제외
    mixed_accounts = [
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", year_month="2026-09", curr_amount=15_000_000),
        _make_pnl(org_id="ORG_01", account_code="5300", account_name="광고비", year_month="2026-08", curr_amount=8_000_000),
    ]
    res_mixed = build_qna_tools(monthly_pnl=mixed_accounts)["analyze_trend_and_baseline"](
        {"org_ids": ["ORG_01"], "year_month": "2026-09", "window_months": 3},
        ctx,
    )
    assert res_mixed.status is ToolStatus.OK
    assert {d.account_code for d in res_mixed.evidence_docs} == {"5200"}
    assert all(f.provenance.account_code == "5200" for f in res_mixed.facts)


def test_calc_top_n_variance_adjacent_month_unapproved_does_not_block_op_total() -> None:
    """PR #486 선택 1: 인접 달(08월)에 미승인·승인 행이 섞여 있어도 당월(09월)이 모두 승인되면 OP_TOTAL을 정상 발급한다."""
    rows = [
        _make_pnl(org_id="ORG_01", account_code="4100", account_name="매출액", sheet_type=SheetType.REVENUE, year_month="2026-09", base_amount=10_000_000, curr_amount=12_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", sheet_type=SheetType.OPEX, year_month="2026-09", base_amount=5_000_000, curr_amount=6_000_000),
        _make_pnl(org_id="ORG_01", account_code="4100", account_name="매출액", sheet_type=SheetType.REVENUE, year_month="2026-08", base_amount=10_000_000, curr_amount=11_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", account_name="판촉비", sheet_type=SheetType.OPEX, year_month="2026-08", base_amount=5_000_000, curr_amount=5_500_000),
    ]
    tools = build_qna_tools(
        monthly_pnl=rows,
        pnl_approval_statuses={("ORG_01", "5200", "2026-08"): ApprovalStatus.UNAPPROVED},
    )
    ctx_approved = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    res = tools["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09"}, ctx_approved)
    assert res.status is ToolStatus.OK
    op_facts = [f for f in res.facts if f.provenance.account_code == "OP_TOTAL"]
    assert len(op_facts) == 1
    assert op_facts[0].slot.amount_krw_thousand == 1_000_000  # 매출 +20억 - 판촉비 +10억 = +10억
    assert op_facts[0].provenance.approval_status is ApprovalStatus.APPROVED


def test_analyze_trend_mixed_approval_window_uses_conservative_provenance() -> None:
    """PR #486 선택 2: 07·09 승인 + 08 미승인일 때 미승인 허용 시 UNAPPROVED, 승인본 전용 시 창 불완전으로 합산 미발급."""
    rows = [
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-07", curr_amount=10_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-08", curr_amount=12_000_000),
        _make_pnl(org_id="ORG_01", account_code="5200", year_month="2026-09", curr_amount=15_000_000),
    ]
    tools = build_qna_tools(
        monthly_pnl=rows,
        pnl_approval_statuses={("ORG_01", "5200", "2026-08"): ApprovalStatus.UNAPPROVED},
    )
    req = {"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["5200"], "window_months": 3}

    # 1. 미승인 열람 허용 ctx → 합산 사실과 근거 문서 모두 UNAPPROVED 표기
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01"}),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    res_unapp = tools["analyze_trend_and_baseline"](req, ctx_unapp)
    assert res_unapp.status is ToolStatus.OK
    sum_facts = [f for f in res_unapp.facts if "최근 3개월 합산 실적" in f.slot.semantic_hint]
    assert len(sum_facts) == 1
    assert sum_facts[0].slot.amount_krw_thousand == 37_000_000
    assert all(f.provenance.approval_status is ApprovalStatus.UNAPPROVED for f in res_unapp.facts)
    assert all(d.approval_status is ApprovalStatus.UNAPPROVED for d in res_unapp.evidence_docs)

    # 2. 승인본 전용 ctx → 08월이 필터되어 창 불완전 → 합산 사실 없음, 당월(09월)만 APPROVED
    ctx_approved = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))
    res_app = tools["analyze_trend_and_baseline"](req, ctx_approved)
    assert res_app.status is ToolStatus.OK
    assert all("최근 3개월 합산 실적" not in f.slot.semantic_hint for f in res_app.facts)
    assert all(f.provenance.approval_status is ApprovalStatus.APPROVED for f in res_app.facts)


def test_tier2_tools_propagate_llm_budget_exceeded() -> None:
    """검색 임베딩·R' 빌더의 LLMBudgetExceeded는 일반 오류로 바뀌지 않고 그대로 전파된다."""
    ctx = _base_ctx(allowed_org_ids=frozenset({"ORG_01"}))

    class _CountingStore:
        def count(self) -> int:
            return 1

    class _BudgetEmbedClient:
        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            raise LLMBudgetExceeded("embed cap")

    search_tools = build_qna_tools(vector_store=_CountingStore(), llm_client=_BudgetEmbedClient())  # type: ignore[arg-type]
    with pytest.raises(LLMBudgetExceeded):
        search_tools["search_explanations_and_issues"](
            {"query_text": "프로모션", "org_ids": ["ORG_01"], "year_month_from": "2026-07", "year_month_to": "2026-09"},
            ctx,
        )

    def budget_builder(**kwargs: Any) -> ReportRPrime:
        raise LLMBudgetExceeded("builder cap")

    rec_tools = build_qna_tools(
        monthly_pnl=[_make_pnl(org_id="ORG_01", account_code="5200")],
        explanations=[_make_explanation()],
        r_prime_builder=budget_builder,
    )
    with pytest.raises(LLMBudgetExceeded):
        rec_tools["reconcile_explanation_and_classify"]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx)

    # 대조군: 일반 예외는 기존대로 오류 결과로 변환된다(회귀 방지)
    def broken_builder(**kwargs: Any) -> ReportRPrime:
        raise RuntimeError("boom")

    err_tools = build_qna_tools(
        monthly_pnl=[_make_pnl(org_id="ORG_01", account_code="5200")],
        explanations=[_make_explanation()],
        r_prime_builder=broken_builder,
    )
    res = err_tools["reconcile_explanation_and_classify"]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, ctx)
    assert res.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR and res.error_code == "R_PRIME_EXECUTION_ERROR"


# ---------- 인자 오류 메시지 구체화·없는 계정 코드 검증 (LLM 자가 교정용) ----------


def _arg_error_tools() -> dict[str, Any]:
    pnl = [
        _make_pnl(account_code="4100", account_name="매출액", sheet_type=SheetType.REVENUE),
        _make_pnl(account_code="5200", account_name="판촉비"),
    ]
    return build_qna_tools(monthly_pnl=pnl, explanations=[_make_explanation()])


def _assert_invalid_args(res: Any) -> str:
    assert res.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR
    assert res.error_code == "INVALID_ARGUMENTS"
    assert res.message is not None
    return res.message


@pytest.mark.parametrize(
    ("tool_name", "args"),
    [
        ("get_pnl_version_data", {"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["판촉비"]}),
        ("analyze_trend_and_baseline", {"org_ids": ["ORG_01"], "year_month": "2026-09", "account_codes": ["판촉비"]}),
    ],
)
def test_없는_계정_코드는_데이터_없음_상태로_허용_코드_목록과_중단_안내를_반환한다(tool_name: str, args: dict[str, Any]) -> None:
    # 상태는 NO_DATA_FOUND로 유지해야 오케스트레이터가 단계 소진 시 "데이터 없음"으로 거절한다(#535 리뷰)
    res = _arg_error_tools()[tool_name](args, _base_ctx())
    assert res.status is ToolStatus.NO_DATA_FOUND
    assert res.error_code == "INVALID_ARGUMENTS"
    assert res.message is not None
    assert "판촉비" in res.message
    assert "4100(매출액)" in res.message and "5200(판촉비)" in res.message
    assert "다른 코드로 바꾸지 말고 조회를 멈추세요" in res.message
    assert "13000000" not in res.message and "10000000" not in res.message


def test_데이터에_있는_계정_코드가_해당_월에_없으면_데이터_없음을_유지한다() -> None:
    res = _arg_error_tools()["get_pnl_version_data"](
        {"org_ids": ["ORG_01"], "year_month": "2026-01", "account_codes": ["5200"]}, _base_ctx()
    )
    assert res.status is ToolStatus.NO_DATA_FOUND


def test_year_month를_배열로_주면_단일_문자열_형식을_안내한다() -> None:
    message = _assert_invalid_args(
        _arg_error_tools()["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": ["2026-09"]}, _base_ctx())
    )
    assert message.startswith("year_month")
    assert "YYYY-MM" in message and "배열" in message


def test_허용되지_않은_sheet_type은_허용값을_안내한다() -> None:
    message = _assert_invalid_args(
        _arg_error_tools()["get_pnl_version_data"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "sheet_type": "판관비"}, _base_ctx())
    )
    assert message.startswith("sheet_type")
    assert "REVENUE" in message and "OPEX" in message


def test_인자_오류는_틀린_인자_하나만_지목한다() -> None:
    tools = _arg_error_tools()
    ctx = _base_ctx()
    top_n = _assert_invalid_args(tools["calc_top_n_variance"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "top_n": 0}, ctx))
    window = _assert_invalid_args(tools["analyze_trend_and_baseline"]({"org_ids": ["ORG_01"], "year_month": "2026-09", "window_months": "3"}, ctx))
    query = _assert_invalid_args(
        tools["search_explanations_and_issues"]({"query_text": " ", "org_ids": ["ORG_01"], "year_month_from": "2026-09", "year_month_to": "2026-09"}, ctx)
    )
    doc = _assert_invalid_args(tools["reconcile_explanation_and_classify"]({"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09", "doc_id": ""}, ctx))
    assert top_n.startswith("top_n") and "year_month" not in top_n
    assert window.startswith("window_months")
    assert query.startswith("query_text")
    assert doc.startswith("doc_id")


def test_권한_없는_조직은_계정_코드_검증보다_먼저_차단한다() -> None:
    res = _arg_error_tools()["get_pnl_version_data"](
        {"org_ids": ["ORG_99"], "year_month": "2026-09", "account_codes": ["판촉비"]}, _base_ctx()
    )
    assert res.status is ToolStatus.PERMISSION_DENIED


def test_미승인_검증시_승인본_없는_조직은_pending_버전으로_자동_폴백한다() -> None:
    """include_unapproved=True에서 version_id 생략 시 승인본에 없는 조직은 -pending(UNAPPROVED)으로 폴백한다."""
    approved_rows = [_make_pnl(org_id="ORG_01", year_month="2026-10", account_code="4100", sheet_type=SheetType.REVENUE)]
    pending_rows = [
        _make_pnl(
            org_id="ORG_MKT",
            org_name="마케팅본부",
            year_month="2026-10",
            account_code="판매촉진비",
            account_name="판매촉진비",
            sheet_type=SheetType.OPEX,
            base_amount=10_000_000,
            curr_amount=13_200_000,
        )
    ]
    tools = build_qna_tools(
        monthly_pnl=approved_rows,
        version_pnl_map={
            "cycle-10-2026-10-approved": approved_rows,
            "cycle-10-2026-10-pending": pending_rows,
        },
        version_approval_statuses={
            "cycle-10-2026-10-approved": ApprovalStatus.APPROVED,
            "cycle-10-2026-10-pending": ApprovalStatus.UNAPPROVED,
        },
    )
    ctx_unapp = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01", "ORG_MKT"}),
        base_version_id="cycle-10-2026-10-approved",
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="EXPLANATION_VERIFICATION",
    )
    for tool_name in ("get_pnl_version_data", "calc_top_n_variance", "analyze_trend_and_baseline"):
        for extra_args in ({}, {"version_id": "cycle-10-2026-10-approved"}):
            res = tools[tool_name]({"org_ids": ["ORG_MKT"], "year_month": "2026-10", **extra_args}, ctx_unapp)
            assert res.status is ToolStatus.OK, (tool_name, extra_args)
            assert res.facts
            assert all(f.provenance.version_id == "cycle-10-2026-10-pending" for f in res.facts)
            assert all(f.provenance.approval_status is ApprovalStatus.UNAPPROVED for f in res.facts)

    # 기준 버전 외 미등록 버전을 명시한 경우에는 폴백하지 않는다
    for tool_name in ("get_pnl_version_data", "calc_top_n_variance", "analyze_trend_and_baseline"):
        res = tools[tool_name](
            {"org_ids": ["ORG_MKT"], "year_month": "2026-10", "version_id": "unknown-ver"}, ctx_unapp
        )
        assert res.status is ToolStatus.NO_DATA_FOUND, tool_name

    # include_unapproved=False이면 기준 버전을 명시해도 -pending으로 폴백하지 않는다(Fail-Closed)
    ctx_approved_only = _base_ctx(
        allowed_org_ids=frozenset({"ORG_01", "ORG_MKT"}),
        base_version_id="cycle-10-2026-10-approved",
        can_view_unapproved=True,
        include_unapproved=False,
    )
    for tool_name in ("get_pnl_version_data", "calc_top_n_variance", "analyze_trend_and_baseline"):
        for extra_args in ({}, {"version_id": "cycle-10-2026-10-approved"}):
            res = tools[tool_name]({"org_ids": ["ORG_MKT"], "year_month": "2026-10", **extra_args}, ctx_approved_only)
            assert res.status is ToolStatus.NO_DATA_FOUND, (tool_name, extra_args)
