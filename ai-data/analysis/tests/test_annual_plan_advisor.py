"""F8 (CELL-208, WBS 4.16.1·4.16.2) 연간 반복 원인 정리 & 내년 계획 제언 단위 테스트 (100% Mock)."""
from __future__ import annotations

import json
import re
from decimal import Decimal

import pytest

from annual_plan import generate_next_year_plan_advice
from annual_plan.advisor import mask_numbers
from annual_plan.models import AnnualPlanAdviceReport, _PlanAdviceDraft, _PlanAdviceDraftItem
from annual_plan.report import verify_advice_against_db
from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    SheetType,
    TaggingResult,
    gap_rate_of,
)
from data_adapter import LocalJsonSource
from llm_client import LLMClient


def _load_pnl() -> list[MonthlyPnl]:
    return LocalJsonSource().monthly_pnl()


def _make_doc_and_tag(
    *,
    doc_id: str,
    org_id: str,
    org_name: str,
    account_code: str,
    sheet_type: SheetType,
    year_month: str,
    gap_amount: int,
    primary_tag: ReasonTag,
    impact_nature: ImpactNature,
    cause: str,
    quote: str,
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
) -> tuple[ExplanationDoc, TaggingResult]:
    doc = ExplanationDoc(
        doc_id=doc_id,
        text=quote,
        metadata=ExplanationMeta(
            org_id=org_id,
            org_name=org_name,
            account_code=account_code,
            sheet_type=sheet_type,
            year_month=year_month,
            gap_amount=gap_amount,
            tags=[primary_tag.value],
            approval_status=approval_status,
        ),
    )
    tag = TaggingResult(
        doc_id=doc_id,
        evidence_quote=quote,
        normalized_cause=cause,
        primary_tag=primary_tag,
        secondary_tags=(),
        impact_nature=impact_nature,
        needs_followup=False,
        followup_reason=None,
    )
    return doc, tag


def _sample_multi_month_dataset() -> tuple[list[MonthlyPnl], list[ExplanationDoc], list[TaggingResult]]:
    pnl = _load_pnl()
    pnl_map = {(r.org_id, r.account_code, r.year_month): r for r in pnl}

    records: list[tuple[ExplanationDoc, TaggingResult]] = [
        # 그룹 1: ORG_MKT / OPEX_01 / PROMOTION_MKT — 3개월 반복 (2026-07, 08, 09), APPROVED
        _make_doc_and_tag(
            doc_id="DOC_MKT_07",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-07",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-07")].gap_amount,
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.RECURRING,
            cause="하계 신규 가입 프로모션 상시 집행 확대",
            quote="하계 신규 가입 프로모션 상시 집행 확대에 따른 판촉비 초과",
        ),
        _make_doc_and_tag(
            doc_id="DOC_MKT_08",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-08",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-08")].gap_amount,
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.RECURRING,
            cause="온라인 채널 경상 프로모션 집행 지속",
            quote="온라인 채널 경상 프로모션 집행 지속으로 비용 초과",
        ),
        _make_doc_and_tag(
            doc_id="DOC_MKT_09",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-09",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-09")].gap_amount,
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.RECURRING,
            cause="가을 시즌 고객 유지 프로모션 연장 집행",
            quote="가을 시즌 고객 유지 프로모션 연장 집행으로 판촉비 증가",
        ),
        # 그룹 2: ORG_OPS / OPEX_03 / HEADCOUNT_LABOR — 2개월 반복 (2026-08, 2026-10), APPROVED
        _make_doc_and_tag(
            doc_id="DOC_OPS_08",
            org_id="ORG_OPS",
            org_name="운영본부",
            account_code="OPEX_03",
            sheet_type=SheetType.OPEX,
            year_month="2026-08",
            gap_amount=pnl_map[("ORG_OPS", "OPEX_03", "2026-08")].gap_amount,
            primary_tag=ReasonTag.HEADCOUNT_LABOR,
            impact_nature=ImpactNature.RECURRING,
            cause="운영 인력 충원에 따른 경상 인건비 상승",
            quote="운영 인력 충원에 따른 경상 인건비 상승 지속",
        ),
        _make_doc_and_tag(
            doc_id="DOC_OPS_10",
            org_id="ORG_OPS",
            org_name="운영본부",
            account_code="OPEX_03",
            sheet_type=SheetType.OPEX,
            year_month="2026-10",
            gap_amount=pnl_map[("ORG_OPS", "OPEX_03", "2026-10")].gap_amount,
            primary_tag=ReasonTag.HEADCOUNT_LABOR,
            impact_nature=ImpactNature.RECURRING,
            cause="신규 교대조 편성으로 인건비 초과 반복",
            quote="신규 교대조 편성으로 인건비 초과 반복 발생",
        ),
        # 윈도우 밖(13개월 전, 2025-10) 문서 → 2026-10 기준 12개월 윈도우에서 제외되어야 함
        _make_doc_and_tag(
            doc_id="DOC_OLD_10",
            org_id="ORG_SALES",
            org_name="영업본부",
            account_code="REV_01",
            sheet_type=SheetType.REVENUE,
            year_month="2025-10",
            gap_amount=pnl_map[("ORG_SALES", "REV_01", "2025-10")].gap_amount,
            primary_tag=ReasonTag.SALES_PERFORMANCE,
            impact_nature=ImpactNature.TIMING,
            cause="전년 10월 납품 일정 지연",
            quote="전년 시월 납품 일정 지연",
        ),
        # 단월(1개월) 발생 문서 → min_repeat_months=2 기준 제외되어야 함
        _make_doc_and_tag(
            doc_id="DOC_SALES_09",
            org_id="ORG_SALES",
            org_name="영업본부",
            account_code="REV_01",
            sheet_type=SheetType.REVENUE,
            year_month="2026-09",
            gap_amount=pnl_map[("ORG_SALES", "REV_01", "2026-09")].gap_amount,
            primary_tag=ReasonTag.SALES_PERFORMANCE,
            impact_nature=ImpactNature.TIMING,
            cause="단월 검수 이연",
            quote="단월 검수 일정 이연으로 매출 인식 순연",
        ),
        # 미승인/반려 문서 2건 (ORG_SALES / OPEX_02 / TIMING_DEFER) → 기본 제외, include_unapproved=True일 때 포함
        _make_doc_and_tag(
            doc_id="DOC_UNAPP_08",
            org_id="ORG_SALES",
            org_name="영업본부",
            account_code="OPEX_02",
            sheet_type=SheetType.OPEX,
            year_month="2026-08",
            gap_amount=pnl_map[("ORG_SALES", "OPEX_02", "2026-08")].gap_amount,
            primary_tag=ReasonTag.TIMING_DEFER,
            impact_nature=ImpactNature.TIMING,
            cause="광고 정산 일정 이연",
            quote="광고 대행사 정산 일정 이연으로 집행 시점 변동",
            approval_status=ApprovalStatus.UNAPPROVED,
        ),
        _make_doc_and_tag(
            doc_id="DOC_REJ_09",
            org_id="ORG_SALES",
            org_name="영업본부",
            account_code="OPEX_02",
            sheet_type=SheetType.OPEX,
            year_month="2026-09",
            gap_amount=pnl_map[("ORG_SALES", "OPEX_02", "2026-09")].gap_amount,
            primary_tag=ReasonTag.TIMING_DEFER,
            impact_nature=ImpactNature.TIMING,
            cause="광고 검수 지연에 따른 이월",
            quote="광고 검수 지연에 따른 비용 이월",
            approval_status=ApprovalStatus.REJECTED,
        ),
    ]
    docs = [d for d, _ in records]
    tags = [t for _, t in records]
    return pnl, docs, tags


def test_12month_window_aggregation_and_decimal_accuracy():
    pnl, docs, tags = _sample_multi_month_dataset()
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=None,
    )

    # 12개월 윈도우: 2025-11 ~ 2026-10 (2025-10 제외)
    assert len(report.window_months) == 12
    assert report.start_month == "2025-11"
    assert report.end_month == "2026-10"
    assert "2025-10" not in report.window_months

    # 정렬 순서: 3개월 반복(ORG_MKT)이 2개월 반복(ORG_OPS)보다 먼저
    assert [c.group_key for c in report.recurring_causes] == [
        "ORG_MKT|OPEX_01|PROMOTION_MKT",
        "ORG_OPS|OPEX_03|HEADCOUNT_LABOR",
    ]

    # ORG_MKT / OPEX_01 12개월 합계 천원 StrictInt + Decimal 괴리율 직접 검산
    mkt_12m = [
        r for r in pnl
        if r.org_id == "ORG_MKT" and r.account_code == "OPEX_01" and r.year_month in set(report.window_months)
    ]
    assert len(mkt_12m) == 12
    mkt_trend = next(t for t in report.account_trends if t.org_id == "ORG_MKT" and t.account_code == "OPEX_01")
    expected_base = sum(r.base_amount for r in mkt_12m)
    expected_curr = sum(r.curr_amount for r in mkt_12m)
    expected_gap = sum(r.gap_amount for r in mkt_12m)
    assert mkt_trend.annual_base_amount == expected_base
    assert mkt_trend.annual_curr_amount == expected_curr
    assert mkt_trend.annual_gap_amount == expected_gap
    assert isinstance(mkt_trend.annual_gap_rate, Decimal)
    assert mkt_trend.annual_gap_rate == gap_rate_of(expected_base, expected_gap)

    # DB 수치 대조 검산 통과 및 폴백 상태 확인 (llm_client=None -> 안전 템플릿)
    assert report.db_verification_passed is True
    assert report.db_verification_errors == ()
    assert report.used_fallback is True
    assert all(item.auto_plan_modified is False for item in report.advice_items)


def test_approval_filter_default_vs_include_unapproved():
    pnl, docs, tags = _sample_multi_month_dataset()

    default_report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", include_unapproved=False, llm_client=None,
    )
    keys_default = {c.group_key for c in default_report.recurring_causes}
    assert "ORG_SALES|OPEX_02|TIMING_DEFER" not in keys_default

    all_report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", include_unapproved=True, llm_client=None,
    )
    keys_all = {c.group_key for c in all_report.recurring_causes}
    assert "ORG_SALES|OPEX_02|TIMING_DEFER" in keys_all


def test_min_repeat_months_and_top_n_limit():
    pnl, docs, tags = _sample_multi_month_dataset()

    report_top1 = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", top_n=1, min_repeat_months=2, llm_client=None,
    )
    assert len(report_top1.recurring_causes) == 1
    assert report_top1.recurring_causes[0].repeat_month_count == 3

    report_min3 = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", top_n=5, min_repeat_months=3, llm_client=None,
    )
    assert [c.group_key for c in report_min3.recurring_causes] == ["ORG_MKT|OPEX_01|PROMOTION_MKT"]


def test_llm_happy_path_citation_binding_and_no_numeric_payload():
    pnl, docs, tags = _sample_multi_month_dataset()
    captured_prompts: list[str] = []

    def mock_handler(prompt: str, response_model: type[_PlanAdviceDraft], system_prompt: str | None) -> _PlanAdviceDraft:
        captured_prompts.append(prompt)
        data = json.loads(prompt)
        # 페이로드에 금액/비율 등 숫자가 들어가지 않았는지 검증 (식별자 group_key·ref_id 제외)
        for item in data["recurring_causes"]:
            assert "cumulative_gap_amount" not in item
            assert "repeat_month_count" not in item
            assert not re.search(r"\d", item["gap_pattern"])

        return _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="반복되는 경상 비용 요인이 확인되므로 차년도 기준선과 집행 가정을 현업과 재검토할 필요가 있습니다.",
                    citation_ids=[item["allowed_citations"][0]["ref_id"]],
                )
                for item in data["recurring_causes"]
            ]
        )

    client = LLMClient(use_mock=True, mock_structured=mock_handler)
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=client,
    )

    assert len(captured_prompts) == 1
    assert client.usage_summary().calls == 1
    assert report.used_fallback is False
    assert report.db_verification_passed is True
    assert len(report.advice_items) == 2
    for item in report.advice_items:
        assert item.auto_plan_modified is False
        assert item.rendered_advice.endswith(f"[{', '.join(item.citation_ids)}]")
    assert "DB 수치 대조 검산: **통과**" in report.markdown
    assert "차년도 계획값은 자동 수정하지 않습니다" in report.markdown


@pytest.mark.parametrize(
    "bad_builder",
    [
        # 1) 아라비아 숫자/금액 유출
        lambda data: _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="차년도 예산을 10% 상향 조정해 반영할 필요가 있습니다.",
                    citation_ids=[item["allowed_citations"][0]["ref_id"]],
                )
                for item in data["recurring_causes"]
            ]
        ),
        # 2) 존재하지 않는 각주 ID 인용
        lambda data: _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="차년도 기준선과 원가 가정을 현업과 재검토할 필요가 있습니다.",
                    citation_ids=["REF-99"],
                )
                for item in data["recurring_causes"]
            ]
        ),
        # 3) group_key 1:1 불일치 (누락)
        lambda data: _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=data["recurring_causes"][0]["group_key"],
                    advice_text="차년도 기준선과 원가 가정을 현업과 재검토할 필요가 있습니다.",
                    citation_ids=[data["recurring_causes"][0]["allowed_citations"][0]["ref_id"]],
                )
            ]
        ),
        # 4) 금지 용어(KPI / 매출 총이익) 포함
        lambda data: _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="차년도 KPI 목표와 매출 총이익 기준을 재점검할 필요가 있습니다.",
                    citation_ids=[item["allowed_citations"][0]["ref_id"]],
                )
                for item in data["recurring_causes"]
            ]
        ),
        # 5) 계획값 자동 수정 표현 포함
        lambda data: _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="반복 원인을 반영해 계획값 자동 수정을 진행할 필요가 있습니다.",
                    citation_ids=[item["allowed_citations"][0]["ref_id"]],
                )
                for item in data["recurring_causes"]
            ]
        ),
        # 6) advice_text 본문 안에 [REF-01] 직접 기입
        lambda data: _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="근거 [REF-01]에 따라 차년도 기준선을 재검토할 필요가 있습니다.",
                    citation_ids=[item["allowed_citations"][0]["ref_id"]],
                )
                for item in data["recurring_causes"]
            ]
        ),
    ],
)
def test_validation_failure_retries_twice_then_falls_back(bad_builder):
    pnl, docs, tags = _sample_multi_month_dataset()

    def mock_handler(prompt: str, response_model: type[_PlanAdviceDraft], system_prompt: str | None) -> _PlanAdviceDraft:
        json_part = prompt.split("\n이전 초안 검증 오류:", 1)[0]
        return bad_builder(json.loads(json_part))

    client = LLMClient(use_mock=True, mock_structured=mock_handler)
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=client, max_retries=2,
    )

    # 최초 1회 + 재시도 2회 = 총 3회 호출 후 안전 템플릿 폴백
    assert client.usage_summary().calls == 3
    assert report.used_fallback is True
    assert len(report.advice_items) == 2
    assert all(item.auto_plan_modified is False for item in report.advice_items)


def test_validation_recovers_on_second_attempt():
    pnl, docs, tags = _sample_multi_month_dataset()
    attempts = {"count": 0}

    def mock_handler(prompt: str, response_model: type[_PlanAdviceDraft], system_prompt: str | None) -> _PlanAdviceDraft:
        attempts["count"] += 1
        data = json.loads(prompt.split("\n이전 초안 검증 오류:", 1)[0])
        if attempts["count"] == 1:
            # 1차 실패: 숫자 유출
            return _PlanAdviceDraft(
                items=[
                    _PlanAdviceDraftItem(
                        group_key=item["group_key"],
                        advice_text="예산을 2배로 확대 검토해야 합니다.",
                        citation_ids=[item["allowed_citations"][0]["ref_id"]],
                    )
                    for item in data["recurring_causes"]
                ]
            )
        # 2차 성공
        return _PlanAdviceDraft(
            items=[
                _PlanAdviceDraftItem(
                    group_key=item["group_key"],
                    advice_text="반복되는 비용 구조를 반영해 차년도 기준선 가정을 현업과 협의할 필요가 있습니다.",
                    citation_ids=[item["allowed_citations"][0]["ref_id"]],
                )
                for item in data["recurring_causes"]
            ]
        )

    client = LLMClient(use_mock=True, mock_structured=mock_handler)
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=client, max_retries=2,
    )

    assert client.usage_summary().calls == 2
    assert report.used_fallback is False


def test_zero_recurring_causes_calls_llm_zero_times():
    pnl, docs, tags = _sample_multi_month_dataset()

    def should_not_be_called(*args, **kwargs):
        raise AssertionError("반복 원인이 0건이면 LLM을 호출하면 안 됩니다")

    client = LLMClient(use_mock=True, mock_structured=should_not_be_called)
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", min_repeat_months=6, llm_client=client,
    )

    assert client.usage_summary().calls == 0
    assert report.recurring_causes == ()
    assert report.advice_items == ()
    assert report.used_fallback is False
    assert report.db_verification_passed is True


def test_verify_advice_against_db_detects_tampering():
    pnl, docs, tags = _sample_multi_month_dataset()
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=None,
    )
    ok, errs = verify_advice_against_db(report, pnl)
    assert ok is True
    assert errs == ()

    # 추이 합계와 반복 원인 누적 갭을 각각 1천원 변조
    tampered_trend = report.account_trends[0].model_copy(
        update={"annual_gap_amount": report.account_trends[0].annual_gap_amount + 1}
    )
    tampered_cause = report.recurring_causes[0].model_copy(
        update={"cumulative_gap_amount": report.recurring_causes[0].cumulative_gap_amount + 1}
    )
    tampered_report: AnnualPlanAdviceReport = report.model_copy(
        update={
            "account_trends": (tampered_trend, *report.account_trends[1:]),
            "recurring_causes": (tampered_cause, *report.recurring_causes[1:]),
        }
    )
    ok_after, errs_after = verify_advice_against_db(tampered_report, pnl)
    assert ok_after is False
    assert any(e.startswith("TREND_GAP_MISMATCH:") for e in errs_after)
    assert any(e.startswith("CAUSE_GAP_MISMATCH:") for e in errs_after)


def test_invalid_arguments_raise_value_error():
    pnl, docs, tags = _sample_multi_month_dataset()
    with pytest.raises(ValueError):
        generate_next_year_plan_advice(pnl, docs, tags, end_month="2026-10", top_n=0)
    with pytest.raises(ValueError):
        generate_next_year_plan_advice(pnl, docs, tags, end_month="2026-10", min_repeat_months=0)
    with pytest.raises(ValueError):
        generate_next_year_plan_advice(pnl, docs, tags, end_month="2026-13")


def test_normalized_baseline_separates_one_off_and_timing():
    pnl = _load_pnl()
    pnl_map = {(r.org_id, r.account_code, r.year_month): r for r in pnl}
    records = [
        _make_doc_and_tag(
            doc_id="DOC_NORM_07",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-07",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-07")].gap_amount,
            primary_tag=ReasonTag.ONE_OFF_ACCOUNTING,
            impact_nature=ImpactNature.ONE_OFF,
            cause="일회성 정산 비용 반영",
            quote="일회성 정산 비용 반영으로 판촉비 증가",
        ),
        _make_doc_and_tag(
            doc_id="DOC_NORM_08",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-08",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-08")].gap_amount,
            primary_tag=ReasonTag.ONE_OFF_ACCOUNTING,
            impact_nature=ImpactNature.ONE_OFF,
            cause="일회성 정산 추가 반영",
            quote="일회성 정산 추가 반영으로 판촉비 초과",
        ),
        _make_doc_and_tag(
            doc_id="DOC_NORM_09",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-09",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-09")].gap_amount,
            primary_tag=ReasonTag.TIMING_DEFER,
            impact_nature=ImpactNature.TIMING,
            cause="분기 정산 시점 이연",
            quote="분기 정산 시점 이연으로 비용 이동",
        ),
    ]
    docs = [d for d, _ in records]
    tags = [t for _, t in records]

    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=None,
    )
    trend = report.account_trends[0]
    expected_one_off = (
        pnl_map[("ORG_MKT", "OPEX_01", "2026-07")].gap_amount
        + pnl_map[("ORG_MKT", "OPEX_01", "2026-08")].gap_amount
    )
    expected_timing = pnl_map[("ORG_MKT", "OPEX_01", "2026-09")].gap_amount
    assert trend.one_off_gap_amount == expected_one_off
    assert trend.timing_gap_amount == expected_timing
    assert trend.normalized_curr_amount == trend.annual_curr_amount - expected_one_off - expected_timing
    assert trend.normalized_gap_amount == trend.normalized_curr_amount - trend.annual_base_amount
    assert report.db_verification_passed is True


def _bias_test_pnl(months_spec: list[tuple[str, int, int, int, int]]) -> list[MonthlyPnl]:
    return [
        MonthlyPnl(
            fiscal_year=fy,
            month=m,
            year_month=ym,
            value_type="ACTUAL",
            org_id="ORG_TEST",
            org_name="테스트본부",
            sheet_type=SheetType.OPEX,
            account_code="OPEX_99",
            account_name="외주용역비",
            base_amount=base,
            curr_amount=curr,
            gap_amount=curr - base,
            gap_rate=gap_rate_of(base, curr - base),
        )
        for ym, fy, m, base, curr in months_spec
    ]


def _bias_test_docs(months: tuple[str, str]) -> tuple[list[ExplanationDoc], list[TaggingResult]]:
    pairs = [
        _make_doc_and_tag(
            doc_id=f"D_BIAS_{ym}",
            org_id="ORG_TEST",
            org_name="테스트본부",
            account_code="OPEX_99",
            sheet_type=SheetType.OPEX,
            year_month=ym,
            gap_amount=500,
            primary_tag=ReasonTag.OUTSOURCING_FEE,
            impact_nature=ImpactNature.RECURRING,
            cause="연말 외주 검수 집중",
            quote="연말 외주 검수 집중으로 비용 초과",
        )
        for ym in months
    ]
    return [d for d, _ in pairs], [t for _, t in pairs]


# 2025-10 ~ 2026-12 합성 OPEX (계획 매월 1,000)
_BIAS_SPEC = [
    ("2025-10", 2025, 10, 1000, 1500),
    ("2025-11", 2025, 11, 1000, 1200),
    ("2025-12", 2025, 12, 1000, 2000),
    ("2026-01", 2026, 1, 1000, 700),
    *[(f"2026-{m:02d}", 2026, m, 1000, 1050) for m in range(2, 10)],
    ("2026-10", 2026, 10, 1000, 1500),
    ("2026-11", 2026, 11, 1000, 1200),
    ("2026-12", 2026, 12, 1000, 2000),
]


def test_bias_hockey_stick_dec_flush_and_jan_cliff_on_full_fiscal_year():
    # end_month=2026-12 → 창 2026-01~12(회계연도 전체)
    # - 11/12개월 계획 초과 → CHRONIC_OVER_PLAN
    # - Q4 실적 비중 4,700/13,800 = 34.06% vs 계획 25% → +9.1%p RED
    # - 12월 2,000 / 1~11월 평균 1,072.7 = 1.86 RED
    # - 2026-01 700 / 직전 회계연도 2025-10~12 평균 1,566.7 = 0.45 RED (직전 Q4는 창 밖 이력에서 찾음)
    docs, tags = _bias_test_docs(("2026-11", "2026-12"))
    report = generate_next_year_plan_advice(
        _bias_test_pnl(_BIAS_SPEC), docs, tags, end_month="2026-12", llm_client=None,
    )
    diag = report.account_trends[0].bias_diagnosis
    assert diag.bias_pattern == "CHRONIC_OVER_PLAN"
    assert diag.q4_share_delta_pp == Decimal("9.1")
    assert diag.hockey_stick_alert == "RED"
    assert diag.dec_flush_ratio == Decimal("1.86")
    assert diag.dec_flush_alert == "RED"
    assert diag.jan_cliff_ratio == Decimal("0.45")
    assert diag.jan_cliff_alert == "RED"
    assert all(not re.search(r"\d", flag) for flag in diag.qualitative_flags)
    assert "상습 비용 초과 패턴" in diag.qualitative_flags
    assert "연말 예산 집중 집행 경고" in diag.qualitative_flags


def test_rolling_window_does_not_mix_fiscal_years_in_seasonal_diagnosis():
    # end_month=2026-10 → 창 2025-11~2026-10: 1~12월이 다 있는 회계연도가 없으므로
    # 연말 쏠림·12월 집중 집행은 판단하지 않고(None), 1월 급감만 2026-01 vs 2025-10~12로 계산한다.
    docs, tags = _bias_test_docs(("2026-09", "2026-10"))
    spec = [s for s in _BIAS_SPEC if s[0] <= "2026-10"]
    report = generate_next_year_plan_advice(
        _bias_test_pnl(spec), docs, tags, end_month="2026-10", llm_client=None,
    )
    diag = report.account_trends[0].bias_diagnosis
    assert diag.q4_share_delta_pp is None
    assert diag.hockey_stick_alert == "NONE"
    assert diag.dec_flush_ratio is None
    assert diag.dec_flush_alert == "NONE"
    assert diag.jan_cliff_ratio == Decimal("0.45")
    assert diag.jan_cliff_alert == "RED"


def test_vector_store_semantic_clustering_splits_same_tag_distinct_causes(tmp_path):
    from vector_store import ReasonVectorStore

    pnl = _load_pnl()
    pnl_map = {(r.org_id, r.account_code, r.year_month): r for r in pnl}
    store = ReasonVectorStore(persist_dir=tmp_path / "chroma_f8")

    # 같은 조직·계정·같은 태그(#외주_용역수수료)지만 의미 벡터가 직교하는 2개 원인
    records = [
        _make_doc_and_tag(
            doc_id="VEC_SEC_07",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-07",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-07")].gap_amount,
            primary_tag=ReasonTag.OUTSOURCING_FEE,
            impact_nature=ImpactNature.RECURRING,
            cause="정보보안 취약점 점검 외주 계약",
            quote="정보보안 취약점 점검 외주 계약 비용 발생",
        ),
        _make_doc_and_tag(
            doc_id="VEC_SEC_08",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-08",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-08")].gap_amount,
            primary_tag=ReasonTag.OUTSOURCING_FEE,
            impact_nature=ImpactNature.RECURRING,
            cause="정보보안 모의해킹 점검 외주 연장",
            quote="정보보안 모의해킹 점검 외주 연장 비용 발생",
        ),
        _make_doc_and_tag(
            doc_id="VEC_APP_09",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-09",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-09")].gap_amount,
            primary_tag=ReasonTag.OUTSOURCING_FEE,
            impact_nature=ImpactNature.RECURRING,
            cause="모바일 앱 리뉴얼 개발 외주",
            quote="모바일 앱 리뉴얼 개발 외주 비용 발생",
        ),
        _make_doc_and_tag(
            doc_id="VEC_APP_10",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-10",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-10")].gap_amount,
            primary_tag=ReasonTag.OUTSOURCING_FEE,
            impact_nature=ImpactNature.RECURRING,
            cause="모바일 앱 UI 개편 개발 외주",
            quote="모바일 앱 UI 개편 개발 외주 비용 발생",
        ),
        # 미승인으로 저장된 보안 계열 소명: 기본 조회에서 빠지지 않으면 보안 군집 월에 2026-06이 끼어든다
        _make_doc_and_tag(
            doc_id="VEC_SEC_06_DRAFT",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month="2026-06",
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", "2026-06")].gap_amount,
            primary_tag=ReasonTag.OUTSOURCING_FEE,
            impact_nature=ImpactNature.RECURRING,
            cause="정보보안 방화벽 점검 외주 초안",
            quote="정보보안 방화벽 점검 외주 초안 비용 발생",
            approval_status=ApprovalStatus.UNAPPROVED,
        ),
    ]
    docs = [d for d, _ in records]
    tags = [t for _, t in records]
    # 보안 2건은 [1, 0, 0, 0] 축, 앱 개발 2건은 [0, 1, 0, 0] 축 (서로 직교 -> 코사인 거리 1.0)
    embeddings = [
        [1.0, 0.0, 0.0, 0.0],
        [0.98, 0.02, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.02, 0.98, 0.0, 0.0],
        [0.97, 0.03, 0.0, 0.0],
    ]
    store.upsert(docs, tags, embeddings)

    # 4.6.2: vector_store가 approval_status를 저장하므로 승인본은 기본 조회에 포함되고, 미승인으로 저장된 소명은 빠진다
    expected_months = {("2026-07", "2026-08"), ("2026-09", "2026-10")}
    report = generate_next_year_plan_advice(pnl, end_month="2026-10", vector_store=store, llm_client=None)
    assert all(c.approval_status is ApprovalStatus.APPROVED for c in report.citations)
    assert "[미승인]" not in report.markdown
    assert len(report.recurring_causes) == 2
    assert all(c.grouping_mode == "SEMANTIC_CLUSTER" for c in report.recurring_causes)
    assert {c.months for c in report.recurring_causes} == expected_months
    assert "의미 군집" in report.markdown
    assert report.db_verification_passed is True

    # F8의 include_unapproved는 Chroma 조회에 열람 사유를 넘기지 않으므로, 저장된 미승인 소명은 이 경로로 열리지 않는다(한계)
    opened = generate_next_year_plan_advice(
        pnl, end_month="2026-10", vector_store=store, include_unapproved=True, llm_client=None,
    )
    assert {c.months for c in opened.recurring_causes} == expected_months
    assert all(c.approval_status is ApprovalStatus.APPROVED for c in opened.citations)


def test_next_year_calendar_summary_computed_deterministically():
    pnl, docs, tags = _sample_multi_month_dataset()
    report = generate_next_year_plan_advice(
        pnl, docs, tags, end_month="2026-10", llm_client=None,
    )
    cal = report.next_year_calendar
    assert cal.base_year == 2026
    assert cal.next_year == 2027
    assert cal.base_year_business_days > 200
    assert cal.next_year_business_days > 200
    assert cal.annual_business_days_diff == cal.next_year_business_days - cal.base_year_business_days
    assert "2027년 연간 영업일수" in cal.summary_note
    assert "## 3. 차년도 캘린더·영업일수 변동 참고" in report.markdown


def test_mask_numbers_hides_amounts_rates_and_months():
    assert mask_numbers("추석 프로모션 집행 대금이 10월에 정산되어 5억 증가했습니다.") == (
        "추석 프로모션 집행 대금이 [수치]에 정산되어 [수치] 증가했습니다."
    )
    assert not re.search(r"\d", mask_numbers("1억 5천만원 초과, 전년 대비 +3.5%p, △15억, 3개월간 지속"))


def test_llm_payload_masks_numbers_in_chroma_raw_text(tmp_path):
    from vector_store import ReasonVectorStore

    pnl = _load_pnl()
    pnl_map = {(r.org_id, r.account_code, r.year_month): r for r in pnl}
    store = ReasonVectorStore(persist_dir=tmp_path / "chroma_mask")
    pairs = [
        _make_doc_and_tag(
            doc_id=f"RAW_{ym}",
            org_id="ORG_MKT",
            org_name="마케팅본부",
            account_code="OPEX_01",
            sheet_type=SheetType.OPEX,
            year_month=ym,
            gap_amount=pnl_map[("ORG_MKT", "OPEX_01", ym)].gap_amount,
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.RECURRING,
            cause="프로모션 집행 확대",
            quote=f"추석 프로모션 집행 대금이 {ym[-2:]}월에 정산되어 5억 증가했습니다.",
        )
        for ym in ("2026-08", "2026-09")
    ]
    store.upsert([d for d, _ in pairs], [t for _, t in pairs], [[1.0, 0.0], [0.99, 0.01]])
    captured: list[str] = []

    def mock_handler(prompt, response_model, system_prompt):
        captured.append(prompt)
        data = json.loads(prompt)
        return _PlanAdviceDraft(items=[
            _PlanAdviceDraftItem(
                group_key=item["group_key"],
                advice_text="반복되는 판촉 집행 구조를 차년도 기준선에 반영할지 현업과 협의할 필요가 있습니다.",
                citation_ids=[item["allowed_citations"][0]["ref_id"]],
            )
            for item in data["recurring_causes"]
        ])

    client = LLMClient(use_mock=True, mock_structured=mock_handler)
    report = generate_next_year_plan_advice(
        pnl, end_month="2026-10", vector_store=store, include_unapproved=True, llm_client=client,
    )
    assert report.used_fallback is False
    cause = json.loads(captured[0])["recurring_causes"][0]
    texts = cause["cause_summaries"] + [c["summary"] for c in cause["allowed_citations"]]
    assert texts and all("[수치]" in t and not re.search(r"\d", t) for t in texts)
    # 각주 원문은 Python이 그대로 렌더링한다
    assert "5억 증가했습니다" in report.markdown
