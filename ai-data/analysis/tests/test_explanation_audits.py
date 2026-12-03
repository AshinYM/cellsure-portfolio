"""회차(월) 단위 소명 검증(R') 응답 생성(`explanation_audits.py`) 단위·통합 테스트 (100% Mock)."""
from __future__ import annotations

import ast
import logging
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

import explanation_audit_inputs
import explanation_audits
from audit import nature_auditor
from contracts import (
    ApprovalStatus,
    AuditAlertCode,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    ReconciliationStatus,
    SheetType,
    ValueType,
    gap_rate_of,
)
from explanation_audits import (
    ExplanationAuditItem,
    ExplanationAuditReport,
    build_explanation_audits,
)
from llm_client import LLMBudgetExceeded, LLMClient

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
YM = "2026-10"


def _make_pnl(
    *,
    org_id: str,
    org_name: str,
    account_code: str,
    account_name: str,
    sheet_type: SheetType = SheetType.OPEX,
    year_month: str = YM,
    base_amount: int = 100_000,
    curr_amount: int = 120_000,
) -> MonthlyPnl:
    gap = curr_amount - base_amount
    return MonthlyPnl(
        fiscal_year=int(year_month[:4]),
        month=int(year_month[5:]),
        year_month=year_month,
        value_type=ValueType.ACTUAL,
        org_id=org_id,
        org_name=org_name,
        sheet_type=sheet_type,
        account_code=account_code,
        account_name=account_name,
        base_amount=base_amount,
        curr_amount=curr_amount,
        gap_amount=gap,
        gap_rate=gap_rate_of(base_amount, gap),
    )


def _make_doc(
    *,
    doc_id: str,
    text: str,
    org_id: str,
    org_name: str,
    account_code: str,
    sheet_type: SheetType = SheetType.OPEX,
    year_month: str = YM,
    gap_amount: int = 20_000,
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
            tags=list(tags or []),
            approval_status=approval_status,
        ),
    )


def _slot_response(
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


def _defect_response(*, is_tautology: bool = False, is_vague_cause: bool = False) -> dict[str, Any]:
    return {
        "evidence_quote": "구체적 운영 사유",
        "is_tautology": is_tautology,
        "is_vague_cause": is_vague_cause,
        "reasoning": "검토 완료",
    }


def _make_mock_llm(
    structured_responses: list[dict[str, Any]] | None = None,
    *,
    embed_fn: Any | None = None,
    max_calls: int = 20,
) -> LLMClient:
    queue = list(structured_responses or [])

    def _structured(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(
        use_mock=True,
        mock_structured=_structured,
        mock_embedder=embed_fn,
        max_calls=max_calls,
    )


# ---------- 1. 패키지 경계 규칙 (AGENTS.md 4장 3번) ----------


def test_package_boundary_no_direct_reconcile_audit_openai_imports() -> None:
    source = (ANALYSIS_DIR / "explanation_audits.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & {"reconcile", "audit", "openai", "chromadb"})


def test_반복_일회성_대조_상수는_F6_감사_상수와_같다() -> None:
    # explanation_audits는 패키지 경계(audit/ import 금지) 때문에 값을 복제해 쓴다. 한쪽만 바뀌면 임베딩 대상이 어긋난다.
    assert explanation_audits._CHRONIC_LOOKBACK_MONTHS == nature_auditor.CHRONIC_ONE_OFF_WINDOW_MONTHS
    assert explanation_audits._CHRONIC_MIN_HISTORY_HITS == nature_auditor.CHRONIC_ONE_OFF_MIN_HISTORY_HITS
    assert explanation_audits._ONE_OFF_TAG == nature_auditor.ONE_OFF_TAG


def test_입력_로더의_이력_조회_개월은_F6_조회_창을_모두_덮는다() -> None:
    windows = (
        nature_auditor.CHRONIC_ONE_OFF_WINDOW_MONTHS,
        nature_auditor.ZOMBIE_TIMING_WINDOW_MONTHS,
        nature_auditor.PHANTOM_REVERSAL_WINDOW_MONTHS,
    )

    assert explanation_audit_inputs._HISTORY_LOOKBACK_MONTHS >= max(windows)


# ---------- 2. 정상 회차 일괄 검증 ----------


def test_build_explanation_audits_multi_docs_sorted_and_json_object() -> None:
    pnl = [
        _make_pnl(
            org_id="ORG_MKT", org_name="마케팅본부",
            account_code="OPEX_02", account_name="마케팅비",
            base_amount=200_000, curr_amount=250_000,  # gap = +50,000
        ),
        _make_pnl(
            org_id="ORG_MNO", org_name="MNO사업부",
            account_code="REV_01", account_name="무선서비스매출",
            sheet_type=SheetType.REVENUE,
            base_amount=800_000, curr_amount=900_000,  # gap = +100,000
        ),
    ]
    docs = [
        _make_doc(
            doc_id="DOC_MKT_01",
            text="신규 단말 프로모션 지원금 3천만원이 추가 집행되었습니다.",
            org_id="ORG_MKT", org_name="마케팅본부", account_code="OPEX_02",
            gap_amount=1,  # 소명 메타 갭이 틀려도 정합성은 손익표 칸 차이(+50,000) 기준이어야 함
        ),
        _make_doc(
            doc_id="DOC_MNO_01",
            text="5G 요금제 가입 증가로 매출이 1억원 늘었습니다.",
            org_id="ORG_MNO", org_name="MNO사업부", account_code="REV_01",
            sheet_type=SheetType.REVENUE, gap_amount=100_000,
        ),
        # 다른 달 소명은 대상에서 제외
        _make_doc(
            doc_id="DOC_OLD_01",
            text="전월 행사비 1천만원 집행.",
            org_id="ORG_MKT", org_name="마케팅본부", account_code="OPEX_02",
            year_month="2026-09", gap_amount=10_000,
        ),
    ]
    llm = _make_mock_llm([
        _slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_response(),
        _slot_response(direction="INCREASE", impact_nature="구조적_경상"),
        _defect_response(),
    ])

    result = build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=False)

    assert result.year_month == YM
    assert result.total_count == 2
    assert result.defect_count == 0
    assert result.reclassified_count == 0
    # 갭 절대액 큰 순서: MNO(+100,000) -> MKT(+50,000)
    assert [item.report.doc_id for item in result.items] == ["DOC_MNO_01", "DOC_MKT_01"]
    assert result.items[0].source_text == "5G 요금제 가입 증가로 매출이 1억원 늘었습니다."
    assert result.items[0].report.reconciliation.status is ReconciliationStatus.MATCHED
    assert result.items[1].report.reconciliation.status is ReconciliationStatus.UNDER_EXPLAINED
    assert result.items[1].report.reconciliation.target_gap == 50_000
    assert result.status_counts[ReconciliationStatus.MATCHED] == 1
    assert result.status_counts[ReconciliationStatus.UNDER_EXPLAINED] == 1
    assert sum(result.status_counts.values()) == 2

    dumped = result.model_dump(mode="json")
    assert isinstance(dumped, dict)
    assert dumped["total_count"] == 2
    assert len(dumped["items"]) == 2


def test_multiple_docs_for_same_cell_each_audited() -> None:
    pnl = [
        _make_pnl(
            org_id="ORG_MNO", org_name="MNO사업부",
            account_code="REV_01", account_name="무선서비스매출",
            sheet_type=SheetType.REVENUE, base_amount=100_000, curr_amount=200_000,
        ),
    ]
    docs = [
        _make_doc(
            doc_id="DOC_A", text="요금제 상향 가입으로 매출이 6천만원 늘었습니다.",
            org_id="ORG_MNO", org_name="MNO사업부", account_code="REV_01",
            sheet_type=SheetType.REVENUE, gap_amount=100_000,
        ),
        _make_doc(
            doc_id="DOC_B", text="해외 로밍 수요 증가로 매출이 4천만원 늘었습니다.",
            org_id="ORG_MNO", org_name="MNO사업부", account_code="REV_01",
            sheet_type=SheetType.REVENUE, gap_amount=100_000,
        ),
    ]
    llm = _make_mock_llm([
        _slot_response(direction="INCREASE", impact_nature="구조적_경상"),
        _defect_response(),
        _slot_response(direction="INCREASE", impact_nature="일회성"),
        _defect_response(),
    ])
    result = build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=False)
    assert [item.report.doc_id for item in result.items] == ["DOC_A", "DOC_B"]


# ---------- 3. 승인본 · 미승인 · 반려 정책 (Fail-Closed) ----------


def test_approval_policy_filters_and_fail_closed() -> None:
    pnl = [
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  base_amount=100_000, curr_amount=150_000),
    ]
    docs = [
        _make_doc(doc_id="DOC_APP", text="설비 교체로 5천만원 증가.", org_id="ORG_A", org_name="조직A",
                  account_code="OPEX_01", gap_amount=50_000, approval_status=ApprovalStatus.APPROVED),
        _make_doc(doc_id="DOC_UNAPP", text="긴급 보수로 5천만원 증가.", org_id="ORG_A", org_name="조직A",
                  account_code="OPEX_01", gap_amount=50_000, approval_status=ApprovalStatus.UNAPPROVED),
        _make_doc(doc_id="DOC_REJ", text="반려 소명 5천만원 증가.", org_id="ORG_A", org_name="조직A",
                  account_code="OPEX_01", gap_amount=50_000, approval_status=ApprovalStatus.REJECTED),
    ]

    # 1) include_unapproved=True 인데 reason 누락 -> Fail-Closed ValueError
    with pytest.raises(ValueError, match="허용된 사유"):
        build_explanation_audits(pnl, docs, _make_mock_llm(), year_month=YM, include_unapproved=True)

    # 2) 기본(include_unapproved=False) -> APPROVED 1건만
    llm_approved = _make_mock_llm([_slot_response(), _defect_response()])
    res_approved = build_explanation_audits(pnl, docs, llm_approved, year_month=YM, use_embeddings=False)
    assert [i.report.doc_id for i in res_approved.items] == ["DOC_APP"]

    # 3) include_unapproved=True, exclude_rejected=True(기본) -> APPROVED + UNAPPROVED (REJECTED 제외)
    llm_unapp = _make_mock_llm([_slot_response(), _defect_response(), _slot_response(), _defect_response()])
    res_unapp = build_explanation_audits(
        pnl, docs, llm_unapp, year_month=YM,
        include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION", use_embeddings=False,
    )
    assert [i.report.doc_id for i in res_unapp.items] == ["DOC_APP", "DOC_UNAPP"]
    assert res_unapp.items[1].report.status_label == "[미승인]"

    # 4) exclude_rejected=False -> REJECTED 포함
    llm_all = _make_mock_llm([_slot_response(), _defect_response()] * 3)
    res_all = build_explanation_audits(
        pnl, docs, llm_all, year_month=YM,
        include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION",
        exclude_rejected=False, use_embeddings=False,
    )
    assert [i.report.doc_id for i in res_all.items] == ["DOC_APP", "DOC_REJ", "DOC_UNAPP"]
    assert res_all.items[1].report.status_label == "[반려]"


# ---------- 4. 배치 임베딩 (Chroma 미사용 · 1회 배치) ----------


def test_batch_embeddings_called_once_and_triggers_chronic_one_off() -> None:
    pnl = [
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  base_amount=100_000, curr_amount=150_000),
    ]
    docs = [
        _make_doc(doc_id="DOC_CURR", text="감속기 긴급 교체로 5천만원 증가.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-10", gap_amount=50_000, tags=["#일회성"]),
        _make_doc(doc_id="DOC_H1", text="감속기 노후 부품 교체로 4천만원 증가.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-08", gap_amount=40_000, tags=["#일회성"]),
        _make_doc(doc_id="DOC_H2", text="컨베이어 감속기 긴급 보수로 3천만원 증가.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-06", gap_amount=30_000, tags=["#일회성"]),
    ]

    embed_calls: list[list[str]] = []

    def _mock_embed(texts: list[str]) -> list[list[float]]:
        embed_calls.append(list(texts))
        return [[1.0, 0.0, 0.0] for _ in texts]

    llm = _make_mock_llm([_slot_response(impact_nature="일회성"), _defect_response()], embed_fn=_mock_embed)
    result = build_explanation_audits(pnl, docs, llm, year_month="2026-10", use_embeddings=True)

    assert len(embed_calls) == 1
    assert len(embed_calls[0]) == 3  # 당월 1 + 이력 2를 1회 배치로 호출
    assert result.reclassified_count == 1
    assert result.defect_count == 1
    assert AuditAlertCode.CHRONIC_ONE_OFF in result.items[0].report.audit.alert_codes
    assert result.items[0].report.audit.audited_nature is ImpactNature.RECURRING


def test_use_embeddings_false_skips_embedding_and_adds_manual_followup() -> None:
    pnl = [
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  base_amount=100_000, curr_amount=150_000),
    ]
    docs = [
        _make_doc(doc_id="DOC_CURR", text="감속기 긴급 교체로 5천만원 증가.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-10", gap_amount=50_000, tags=["#일회성"]),
        _make_doc(doc_id="DOC_H1", text="감속기 보수 4천만원.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-08", gap_amount=40_000, tags=["#일회성"]),
        _make_doc(doc_id="DOC_H2", text="감속기 교체 3천만원.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-06", gap_amount=30_000, tags=["#일회성"]),
    ]

    def _fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("use_embeddings=False에서는 임베딩을 호출하면 안 됩니다")

    llm = _make_mock_llm([_slot_response(impact_nature="일회성"), _defect_response()], embed_fn=_fail_embed)
    result = build_explanation_audits(pnl, docs, llm, year_month="2026-10", use_embeddings=False)

    assert result.reclassified_count == 0
    assert any("임베딩 미제공" in q for q in result.items[0].report.followup_questions)


def test_no_chronic_history_skips_unnecessary_embedding_call() -> None:
    pnl = [
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  base_amount=100_000, curr_amount=150_000),
    ]
    docs = [
        _make_doc(doc_id="DOC_CURR", text="설비 교체로 5천만원 증가.",
                  org_id="ORG_A", org_name="조직A", account_code="OPEX_01",
                  year_month="2026-10", gap_amount=50_000, tags=["#일회성"]),
    ]

    def _fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("직전 6개월 #일회성 이력이 2건 미만이면 임베딩을 호출하지 않아야 합니다")

    llm = _make_mock_llm([_slot_response(impact_nature="일회성"), _defect_response()], embed_fn=_fail_embed)
    result = build_explanation_audits(pnl, docs, llm, year_month="2026-10", use_embeddings=True)
    assert result.total_count == 1


# ---------- 5. 빈 회차 · 입력 검증 · 모델 불변식 ----------


def test_empty_target_docs_makes_zero_llm_calls() -> None:
    pnl = [_make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비")]
    llm = _make_mock_llm([])  # 호출 시 AssertionError
    result = build_explanation_audits(pnl, [], llm, year_month=YM)
    assert result.total_count == 0
    assert result.defect_count == 0
    assert result.reclassified_count == 0
    assert result.items == ()
    assert all(v == 0 for v in result.status_counts.values())


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        ({"year_month": "2026-13"}, ValueError),
        ({"year_month": YM, "include_unapproved": "yes"}, TypeError),
        ({"year_month": YM, "exclude_rejected": 1}, TypeError),
        ({"year_month": YM, "use_embeddings": 0}, TypeError),
        ({"year_month": YM, "enable_logic_defects": "no"}, TypeError),
        ({"year_month": YM, "defect_model": 123}, TypeError),
        ({"year_month": YM, "confirm_over_threshold": "yes"}, TypeError),
    ],
)
def test_invalid_options_rejected_even_when_empty(kwargs: dict[str, Any], exc_type: type[Exception]) -> None:
    with pytest.raises(exc_type):
        build_explanation_audits([], [], _make_mock_llm(), **kwargs)


def test_duplicate_pnl_cell_or_doc_id_or_missing_pnl_raises() -> None:
    row = _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비")
    doc = _make_doc(doc_id="DOC_1", text="5천만원 증가.", org_id="ORG_A", org_name="조직A", account_code="OPEX_01")

    with pytest.raises(ValueError, match="같은 칸"):
        build_explanation_audits([row, row], [doc], _make_mock_llm(), year_month=YM)

    with pytest.raises(ValueError, match="중복된 doc_id"):
        build_explanation_audits([row], [doc, doc], _make_mock_llm(), year_month=YM)

    with pytest.raises(ValueError, match="손익표에 없는 칸"):
        build_explanation_audits([], [doc], _make_mock_llm(), year_month=YM)


def test_report_model_invariants_reject_mismatched_counts() -> None:
    with pytest.raises(ValidationError):
        ExplanationAuditReport(
            year_month=YM,
            total_count=1,
            defect_count=0,
            reclassified_count=0,
            status_counts={s: 0 for s in ReconciliationStatus},
            included_statuses=(ApprovalStatus.APPROVED,),
            items=(),
        )


# ---------- 6. LLM 호출 예산 사전 점검 (첫 호출 전에 중단) ----------


def _distinct_cell_inputs(count: int) -> tuple[list[MonthlyPnl], list[ExplanationDoc]]:
    pnl = [
        _make_pnl(org_id=f"ORG_{i}", org_name=f"조직{i}", account_code="OPEX_01", account_name="수선비",
                  base_amount=100_000, curr_amount=150_000)
        for i in range(count)
    ]
    docs = [
        _make_doc(doc_id=f"DOC_{i}", text="설비 교체로 5천만원 증가.", org_id=f"ORG_{i}", org_name=f"조직{i}",
                  account_code="OPEX_01", gap_amount=50_000)
        for i in range(count)
    ]
    return pnl, docs


def _chronic_one_off_inputs() -> tuple[list[MonthlyPnl], list[ExplanationDoc]]:
    """당월 소명 1건 + 직전 6개월 승인 `#일회성` 이력 2건(임베딩 1회가 필요한 구성)."""
    pnl = [_make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                     base_amount=100_000, curr_amount=150_000)]
    docs = [
        _make_doc(doc_id="DOC_CURR", text="감속기 긴급 교체로 5천만원 증가.", org_id="ORG_A", org_name="조직A",
                  account_code="OPEX_01", tags=["#일회성"]),
        _make_doc(doc_id="DOC_H1", text="감속기 노후 부품 교체.", org_id="ORG_A", org_name="조직A",
                  account_code="OPEX_01", year_month="2026-08", tags=["#일회성"]),
        _make_doc(doc_id="DOC_H2", text="컨베이어 감속기 보수.", org_id="ORG_A", org_name="조직A",
                  account_code="OPEX_01", year_month="2026-06", tags=["#일회성"]),
    ]
    return pnl, docs


def test_preflight_rejects_before_any_llm_call_when_budget_is_short() -> None:
    pnl, docs = _distinct_cell_inputs(3)
    llm = _make_mock_llm([], max_calls=5)  # 예상 호출: 라벨링 3 + 결함 3 = 6 > 5

    with pytest.raises(LLMBudgetExceeded):
        build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=False)

    assert llm.usage_summary().calls == 0


def test_preflight_allows_exactly_the_expected_call_count() -> None:
    pnl, docs = _distinct_cell_inputs(2)
    llm = _make_mock_llm([_slot_response(), _defect_response()] * 2, max_calls=4)

    result = build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=False)

    assert result.total_count == 2
    assert llm.usage_summary().calls == 4


def test_preflight_counts_the_batch_embedding_call() -> None:
    pnl, docs = _chronic_one_off_inputs()

    def _fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("예산 부족이면 임베딩도 호출하면 안 됩니다")

    llm = _make_mock_llm([], embed_fn=_fail_embed, max_calls=2)  # 라벨링 1 + 결함 1 + 임베딩 1 = 3 > 2

    with pytest.raises(LLMBudgetExceeded):
        build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=True)

    assert llm.usage_summary().calls == 0


def test_preflight_checks_the_defect_client_budget_separately() -> None:
    pnl, docs = _distinct_cell_inputs(2)
    llm = _make_mock_llm([])
    defect_llm = _make_mock_llm([], max_calls=1)  # 결함 판정 예상 2 > 1

    with pytest.raises(LLMBudgetExceeded):
        build_explanation_audits(
            pnl, docs, llm, year_month=YM, use_embeddings=False, defect_llm_client=defect_llm,
        )

    assert llm.usage_summary().calls == 0
    assert defect_llm.usage_summary().calls == 0


def test_preflight_skips_defect_calls_when_logic_defects_disabled() -> None:
    pnl, docs = _distinct_cell_inputs(3)
    llm = _make_mock_llm([_slot_response()] * 3, max_calls=3)

    result = build_explanation_audits(
        pnl, docs, llm, year_month=YM, use_embeddings=False, enable_logic_defects=False,
    )

    assert result.total_count == 3
    assert llm.usage_summary().calls == 3


@pytest.mark.parametrize("confirm", [False, True])
def test_preflight_passes_confirm_over_threshold_to_dry_run(
    monkeypatch: pytest.MonkeyPatch, confirm: bool,
) -> None:
    pnl, docs = _distinct_cell_inputs(2)
    llm = _make_mock_llm([_slot_response(), _defect_response()] * 2)
    recorded: list[tuple[int, int, bool]] = []
    original = llm.check_dry_run

    def _spy(input_count: int, expected_calls: int, *, confirm_over_threshold: bool = False) -> dict[str, Any]:
        recorded.append((input_count, expected_calls, confirm_over_threshold))
        return original(input_count, expected_calls, confirm_over_threshold=confirm_over_threshold)

    monkeypatch.setattr(llm, "check_dry_run", _spy)

    build_explanation_audits(
        pnl, docs, llm, year_month=YM, use_embeddings=False, confirm_over_threshold=confirm,
    )

    assert recorded == [(2, 4, confirm)]


def test_real_client_over_confirm_threshold_is_rejected_by_default() -> None:
    pnl, docs = _distinct_cell_inputs(6)  # 예상 12회 > 사전 확인 기준 10회
    real_client = LLMClient(use_mock=False, max_calls=20)  # 사전 점검에서 멈추므로 API 호출·키 불필요

    with pytest.raises(LLMBudgetExceeded, match="사전 확인"):
        build_explanation_audits(pnl, docs, real_client, year_month=YM, use_embeddings=False)


# ---------- 7. 적용된 승인 정책 응답 (빈 회차와 '대상 없음' 구분) ----------


def test_included_statuses_echo_the_applied_policy_even_for_empty_month() -> None:
    pnl = [_make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비")]
    llm = _make_mock_llm([])

    default = build_explanation_audits(pnl, [], llm, year_month=YM)
    reviewing = build_explanation_audits(
        pnl, [], llm, year_month=YM, include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION",
    )
    with_rejected = build_explanation_audits(
        pnl, [], llm, year_month=YM, include_unapproved=True, unapproved_reason="VERSION_COMPARISON",
        exclude_rejected=False,
    )

    assert default.included_statuses == (ApprovalStatus.APPROVED,)
    assert reviewing.included_statuses == (ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED)
    assert with_rejected.included_statuses == (
        ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED, ApprovalStatus.REJECTED,
    )
    assert default.model_dump(mode="json")["included_statuses"] == ["APPROVED"]


def test_report_rejects_item_status_outside_included_statuses() -> None:
    pnl, docs = _distinct_cell_inputs(1)
    llm = _make_mock_llm([_slot_response(), _defect_response()])
    dumped = build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=False).model_dump(mode="json")

    outside = {**dumped, "included_statuses": ["UNAPPROVED"]}
    with pytest.raises(ValidationError, match="included_statuses"):
        ExplanationAuditReport.model_validate(outside)

    empty = {**dumped, "included_statuses": []}
    with pytest.raises(ValidationError, match="included_statuses"):
        ExplanationAuditReport.model_validate(empty)


# ---------- 8. 임베딩 장애는 월 전체 실패가 아니라 '수동 확인'으로 낮춰 진행 ----------


def _raise_connection_error(texts: list[str]) -> list[list[float]]:
    raise ConnectionError("404 /v1/embeddings")


@pytest.mark.parametrize(
    "embed_fn",
    [
        _raise_connection_error,
        lambda texts: [[1.0, 0.0]],  # 요청 3건에 응답 1건
        lambda texts: [[1.0, 0.0, 0.0], [1.0, 0.0], [1.0, 0.0, 0.0]],  # 벡터 차원 불일치
        lambda texts: [[] for _ in texts],  # 빈 벡터
    ],
    ids=["호출 실패", "응답 개수 불일치", "차원 불일치", "빈 벡터"],
)
def test_embedding_failure_degrades_to_manual_check_instead_of_failing_the_month(
    embed_fn: Any, caplog: pytest.LogCaptureFixture,
) -> None:
    pnl, docs = _chronic_one_off_inputs()
    llm = _make_mock_llm([_slot_response(impact_nature="일회성"), _defect_response()], embed_fn=embed_fn)

    with caplog.at_level(logging.WARNING, logger="explanation_audits"):
        result = build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=True)

    assert result.total_count == 1
    assert result.reclassified_count == 0
    assert AuditAlertCode.CHRONIC_ONE_OFF not in result.items[0].report.audit.alert_codes
    assert any("임베딩 미제공" in q for q in result.items[0].report.followup_questions)
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert any("임베딩" in message for message in warnings)
    assert not any("감속기" in message for message in warnings)  # 소명 원문은 로그에 남기지 않는다


def test_embedding_budget_exceeded_is_not_swallowed() -> None:
    pnl, docs = _chronic_one_off_inputs()

    def _budget_exceeded(texts: list[str]) -> list[list[float]]:
        raise LLMBudgetExceeded("호출 상한 초과")

    llm = _make_mock_llm([_slot_response(impact_nature="일회성"), _defect_response()], embed_fn=_budget_exceeded)

    with pytest.raises(LLMBudgetExceeded):
        build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=True)


# ---------- 9. 손익표 중복 행은 월에 상관없이 LLM 호출 전에 거절 ----------


def test_duplicate_past_month_pnl_row_is_rejected_before_any_llm_call() -> None:
    pnl = [
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  base_amount=100_000, curr_amount=150_000),
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  year_month="2026-09"),
        _make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비",
                  year_month="2026-09"),
    ]
    docs = [_make_doc(doc_id="DOC_1", text="설비 교체로 5천만원 증가.", org_id="ORG_A", org_name="조직A",
                      account_code="OPEX_01")]
    llm = _make_mock_llm([])

    with pytest.raises(ValueError, match="같은 칸"):
        build_explanation_audits(pnl, docs, llm, year_month=YM, use_embeddings=False)

    assert llm.usage_summary().calls == 0


# ---------- 10. excluded_counts 입력 검증·정규화 ----------


def test_excluded_counts_normalized_and_invalid_rejected_before_llm_call() -> None:
    pnl = [_make_pnl(org_id="ORG_A", org_name="조직A", account_code="OPEX_01", account_name="수선비")]
    docs = [_make_doc(doc_id="DOC_1", text="설비 교체로 5천만원 증가.", org_id="ORG_A", org_name="조직A",
                      account_code="OPEX_01")]
    llm = _make_mock_llm([_slot_response(), _defect_response()])

    result = build_explanation_audits(
        pnl, docs, llm, year_month=YM, use_embeddings=False,
        excluded_counts={"REASON_WITHOUT_GAP": 1, "DUPLICATE_ACCOUNT_GAP": 2, "ZERO_SKIP": 0},
    )
    assert list(result.excluded_counts.items()) == [("DUPLICATE_ACCOUNT_GAP", 2), ("REASON_WITHOUT_GAP", 1)]

    llm_unused = _make_mock_llm([])
    with pytest.raises(ValueError):
        build_explanation_audits(pnl, docs, llm_unused, year_month=YM, excluded_counts={"BAD": -1})
    with pytest.raises(TypeError):
        build_explanation_audits(pnl, docs, llm_unused, year_month=YM, excluded_counts={"BAD": True})
    with pytest.raises(TypeError):
        build_explanation_audits(pnl, docs, llm_unused, year_month=YM, excluded_counts=["BAD"])  # type: ignore[arg-type]
    assert llm_unused.usage_summary().calls == 0
