"""전사 월간 리포트 R 조립기(안 2 확정 구조) 단위 테스트 — OPENAI_API_KEY 없이 100% Mock 통과."""
from __future__ import annotations

import json
import logging
import time
from decimal import Decimal

import pytest
from openai import OpenAIError

from contracts import (
    CellKey,
    ClusterGroup,
    ClusterScope,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    SheetType,
    SlotDirection,
    SlotFavorability,
    TaggingResult,
    ValueType,
)
from data_adapter import LocalJsonSource
from gap_ranker_contrib import (
    calendar_meta,
    contribution,
    eok_matches,
    recommended_baseline,
    three_tier_gap,
    to_eok,
    top_n_gaps,
    trend_comparison,
)
from llm_client import LLMClient
from reason_tagger_cluster import cluster_reasons
from report_r_builder import (
    BASELINE_REASONS,
    RAW_NUMBER,
    build_report_r,
    classify_gap_direction,
    verify_qualitative_bullets,
)

MONTH = "2026-10"


@pytest.fixture
def pnl() -> list[MonthlyPnl]:
    return LocalJsonSource().monthly_pnl()


@pytest.fixture
def explanations() -> list[ExplanationDoc]:
    return LocalJsonSource().explanations()


def _make_tagging(doc: ExplanationDoc) -> TaggingResult:
    if "#추석프로모션" in doc.metadata.tags:
        return TaggingResult(
            doc_id=doc.doc_id,
            evidence_quote=doc.text,
            normalized_cause="추석 연계 판촉 집행 정산",
            primary_tag=ReasonTag.PROMOTION_MKT,
            impact_nature=ImpactNature.ONE_OFF,
            needs_followup=False,
        )
    if "#납품이연" in doc.metadata.tags:
        return TaggingResult(
            doc_id=doc.doc_id,
            evidence_quote=doc.text,
            normalized_cause="대형 거래처 납품 일정 익월 이연",
            primary_tag=ReasonTag.TIMING_DEFER,
            impact_nature=ImpactNature.TIMING,
            needs_followup=False,
        )
    return TaggingResult(
        doc_id=doc.doc_id,
        evidence_quote=doc.text,
        normalized_cause=f"{doc.metadata.org_id} 개별 영업 요인",
        primary_tag=ReasonTag.SALES_PERFORMANCE
        if doc.metadata.sheet_type is SheetType.REVENUE
        else ReasonTag.OVERHEAD_ADMIN,
        impact_nature=ImpactNature.RECURRING,
        needs_followup=False,
    )


def _sample_taggings_and_clusters(docs: list[ExplanationDoc]):
    taggings = [_make_tagging(doc) for doc in docs]
    dim = len(docs) + 1
    embeddings = [
        [1.0] + [0.0] * (dim - 1)
        if "#추석프로모션" in doc.metadata.tags
        else [1.0 if j == i + 1 else 0.0 for j in range(dim)]
        for i, doc in enumerate(docs)
    ]
    clusters = cluster_reasons(docs, taggings, embeddings, distance_threshold=0.2)
    return taggings, clusters


@pytest.mark.parametrize(
    ("gap", "is_opex", "expected_dir", "expected_fav"),
    [
        (500_000, False, SlotDirection.UP, SlotFavorability.FAVORABLE),
        (-500_000, False, SlotDirection.DOWN, SlotFavorability.UNFAVORABLE),
        (0, False, SlotDirection.FLAT, SlotFavorability.NEUTRAL),
        (500_000, True, SlotDirection.UP, SlotFavorability.UNFAVORABLE),
        (-500_000, True, SlotDirection.DOWN, SlotFavorability.FAVORABLE),
        (0, True, SlotDirection.FLAT, SlotFavorability.NEUTRAL),
    ],
)
def test_classify_gap_direction_single_rule(gap, is_opex, expected_dir, expected_fav) -> None:
    assert classify_gap_direction(gap, is_opex=is_opex) == (expected_dir, expected_fav)


def test_end_to_end_report_r_deterministic_sec1_sec2_and_qualitative_sec3(pnl, explanations) -> None:
    taggings, clusters = _sample_taggings_and_clusters(explanations)
    captured_prompts: list[str] = []

    def _mock_sec3(prompt: str, response_model, system_prompt: str | None):
        captured_prompts.append(prompt)
        return response_model.model_validate({
            "section3_bullets": [
                "추석 연계 판촉 집행 정산이 복수 본부 공통 원인으로 확인됐습니다.",
                "일부 납품 일정 이연과 개별 영업 요인이 국소 이슈로 나타났습니다.",
            ],
        })

    client = LLMClient(use_mock=True, mock_structured=_mock_sec3)
    report = build_report_r(pnl, explanations, taggings, clusters, MONTH, client)

    assert report.verification_passed is True
    assert report.used_fallback is False
    assert client.usage_summary().calls == 1
    assert "KPI" not in report.markdown
    assert "매출 총이익" not in report.markdown

    # LLM 프롬프트에는 실제 금액·숫자 필드가 전혀 포함되지 않아야 한다
    payload = json.loads(captured_prompts[0])
    assert "slots" not in payload
    for issue in payload["common_issues"] + payload["local_issues"]:
        assert set(issue) == {"title", "common_cause", "primary_tag", "impact_nature", "org_names"}

    # ①·②·헤드라인 수치가 A의 계산 결과(to_eok)와 100% 일치
    totals = three_tier_gap(pnl, MONTH)
    assert f"{to_eok(totals.operating_profit_gap):+,.2f}억원" in report.executive_headline
    assert eok_matches(totals.revenue_gap, to_eok(totals.revenue_gap))
    assert f"{to_eok(totals.revenue_gap):+,.2f}억원" in report.section1_gap_summary.narrative_bullets[0]
    assert f"{to_eok(totals.opex_gap):+,.2f}억원" in report.section1_gap_summary.narrative_bullets[1]
    assert f"{to_eok(totals.operating_profit_gap):+,.2f}억원" in report.section1_gap_summary.narrative_bullets[2]

    # ② 추천 기준 사유가 BASELINE_REASONS 1:1 고정 문장과 일치
    cal = calendar_meta(MONTH)
    top = top_n_gaps(pnl, MONTH, 5)
    trend = trend_comparison(pnl, top[0].org_id, top[0].account_code, MONTH)
    baseline = recommended_baseline(trend, cal)
    assert BASELINE_REASONS[baseline.reason_code] in report.section2_trend_baseline.narrative_bullets[1]
    assert len(report.section1_gap_summary.contrib_by_org_account) == len(contribution(pnl, MONTH).by_org_account)
    assert any(c.scope is ClusterScope.ENTERPRISE_COMMON for c in report.section3_reason_insights.common_clusters)


def test_zero_baseline_renders_na_and_opex_polarity_in_headline() -> None:
    rows = [
        MonthlyPnl(
            fiscal_year=2026, month=10, year_month=MONTH, value_type=ValueType.ACTUAL,
            org_id="ORG_A", org_name="영업본부", sheet_type=SheetType.REVENUE,
            account_code="REV_01", account_name="매출",
            base_amount=0, curr_amount=100_000, gap_amount=100_000, gap_rate=None,
        ),
        MonthlyPnl(
            fiscal_year=2026, month=10, year_month=MONTH, value_type=ValueType.ACTUAL,
            org_id="ORG_A", org_name="영업본부", sheet_type=SheetType.OPEX,
            account_code="OPEX_01", account_name="판촉비",
            base_amount=0, curr_amount=300_000, gap_amount=300_000, gap_rate=None,
        ),
    ]
    report = build_report_r(rows, [], [], [], MONTH, llm_client=None)

    assert report.used_fallback is True
    assert report.slots["REV_RATE"].formatted == "해당 없음"
    assert report.slots["OPEX_GAP"].business_favorability is SlotFavorability.UNFAVORABLE
    assert "(증가, 불리, 증감률 해당 없음)" in report.section1_gap_summary.narrative_bullets[1]
    assert "(감소, 불리)" in report.executive_headline
    assert "해당 없음" in report.markdown


def test_section3_retry_recovers_from_raw_number_leak(pnl, explanations) -> None:
    taggings, clusters = _sample_taggings_and_clusters(explanations)
    calls = {"n": 0}

    def _mock(prompt: str, response_model, system_prompt: str | None):
        calls["n"] += 1
        if calls["n"] == 1:
            return response_model.model_validate({"section3_bullets": ["추석 판촉비 7.5억원이 집중됐습니다."]})
        assert "RAW_NUMBER_LEAK" in prompt
        return response_model.model_validate({"section3_bullets": ["추석 연계 판촉 집행이 공통 원인으로 나타났습니다."]})

    client = LLMClient(use_mock=True, mock_structured=_mock)
    report = build_report_r(pnl, explanations, taggings, clusters, MONTH, client, max_narrative_retries=2)

    assert calls["n"] == 2
    assert report.used_fallback is False
    assert report.verification_passed is True
    assert "7.5억원" not in report.markdown


@pytest.mark.parametrize(
    ("failure", "expected_codes"),
    [
        ("validation", ["RAW_NUMBER_LEAK", "RAW_NUMBER_LEAK"]),
        ("budget", ["RAW_NUMBER_LEAK", "LLMBudgetExceeded"]),
        ("api", ["OpenAIError"]),
    ],
)
def test_section3_fallback_logs_only_error_codes(pnl, explanations, caplog, failure, expected_codes) -> None:
    taggings, clusters = _sample_taggings_and_clusters(explanations)
    prompts: list[str] = []
    secret_response = "응답 원문 표식 99억원"

    def _mock(prompt: str, response_model, system_prompt: str | None):
        prompts.append(prompt)
        if failure == "api":
            raise OpenAIError(secret_response)
        return response_model.model_validate({"section3_bullets": [secret_response]})

    client = LLMClient(use_mock=True, max_calls=1 if failure == "budget" else 20, mock_structured=_mock)
    with caplog.at_level(logging.WARNING, logger="report_r_builder"):
        report = build_report_r(pnl, explanations, taggings, clusters, MONTH, client, max_narrative_retries=1)

    assert report.used_fallback is True
    assert report.verification_passed is True
    assert caplog.messages == expected_codes
    assert all(prompt not in caplog.text for prompt in prompts)
    assert secret_response not in caplog.text


def test_tag_aggregates_deduplicate_same_cell_key_and_filter_month(pnl) -> None:
    doc1 = ExplanationDoc(
        doc_id="DOC_A", text="추석 프로모션 정산",
        metadata=ExplanationMeta(
            org_id="ORG_MKT", org_name="마케팅본부", account_code="OPEX_01",
            sheet_type=SheetType.OPEX, year_month=MONTH, gap_amount=500_000, tags=[],
        ),
    )
    doc2 = ExplanationDoc(
        doc_id="DOC_B", text="동일 셀 보조 소명",
        metadata=ExplanationMeta(
            org_id="ORG_MKT", org_name="마케팅본부", account_code="OPEX_01",
            sheet_type=SheetType.OPEX, year_month=MONTH, gap_amount=500_000, tags=[],
        ),
    )
    other_month = ExplanationDoc(
        doc_id="DOC_SEP", text="전월 소명",
        metadata=ExplanationMeta(
            org_id="ORG_MKT", org_name="마케팅본부", account_code="OPEX_01",
            sheet_type=SheetType.OPEX, year_month="2026-09", gap_amount=300_000, tags=[],
        ),
    )
    taggings = [
        TaggingResult(
            doc_id="DOC_A", evidence_quote="추석", normalized_cause="추석 판촉 정산",
            primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        ),
        TaggingResult(
            doc_id="DOC_B", evidence_quote="보조", normalized_cause="추석 판촉 정산",
            primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        ),
        TaggingResult(
            doc_id="DOC_SEP", evidence_quote="전월", normalized_cause="전월 요인",
            primary_tag=ReasonTag.OVERHEAD_ADMIN, impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        ),
    ]
    report = build_report_r(pnl, [doc1, doc2, other_month], taggings, [], MONTH, llm_client=None)
    assert len(report.section3_reason_insights.tag_aggregates) == 1
    agg = report.section3_reason_insights.tag_aggregates[0]
    assert agg.tag is ReasonTag.PROMOTION_MKT
    assert agg.doc_count == 2
    assert agg.total_abs_gap == 500_000


@pytest.mark.parametrize("sentence", [
    "오억원을 집행했습니다",
    "오억원은 이월됐습니다",
    "오억원으로 정산됐습니다",
    "오억원과 비슷한 규모입니다",
    "두 배나 늘었습니다",
    "두 배까지 확대됐습니다",
    "세 배였다고 보고됐습니다",
    "두 배입니다",
    "십억원대 규모입니다",
    "약오억원 집행",
    "총삼조원 규모",
    "수십억 원 규모입니다",
    "수백억 원대 비용",
    "수 배 확대됐습니다",
    "삼분의 일 수준입니다",
    "오조달러 규모",
    "15억원 집행",
])
def test_verify_qualitative_bullets_rejects_numbers(sentence: str) -> None:
    with pytest.raises(ValueError, match="RAW_NUMBER_LEAK"):
        verify_qualitative_bullets([sentence])


@pytest.mark.parametrize("sentence", [
    "전사 조직 전반에서 발생했습니다",
    "구조적 비용 요인이 확인됐습니다",
    "이 배경으로 비용 억제가 필요합니다",
    "이 프로모션 배분 조정이 반영됐습니다",
    "자금 조달 일정이 변동됐습니다",
])
def test_verify_qualitative_bullets_allows_safe_words(sentence: str) -> None:
    assert verify_qualitative_bullets([sentence]) == [sentence]


@pytest.mark.parametrize("sentence", ["", "KPI 개선", "매출 총이익 변동", "[[OP_GAP]] 언급"])
def test_verify_qualitative_bullets_rejects_forbidden_and_slots(sentence: str) -> None:
    with pytest.raises(ValueError):
        verify_qualitative_bullets([sentence])


def _local_clusters(explanations: list[ExplanationDoc], count: int) -> list[ClusterGroup]:
    """갭이 큰 순서로 고유한 제목을 가진 국소 이슈 `count`건(한글 번호로 구분해 숫자 검증에 걸리지 않게 한다)."""
    names = "가나다라마바사아자차"
    return [
        ClusterGroup(
            cluster_id=f"LOCAL_{index}", scope=ClusterScope.LOCAL_ISSUE, title=f"국소 원인 {names[index]}",
            common_cause=f"국소 원인 {names[index]}", primary_tag=ReasonTag.OVERHEAD_ADMIN,
            impact_nature=ImpactNature.ONE_OFF, org_ids=("ORG_MKT",), org_names=("마케팅본부",),
            doc_ids=(explanations[0].doc_id,),
            cell_keys=(CellKey(org_id="ORG_MKT", account_code="OPEX_01", year_month=MONTH),),
            total_abs_gap=1_000_000 - index * 10_000, max_org_gap_share=Decimal("1.0000"),
        )
        for index in range(count)
    ]


def _local_issue_block(markdown: str) -> list[str]:
    block = markdown.partition("**주요 국소 이슈**")[2].partition("**보완 필요 소명**")[0]
    return [line for line in block.splitlines() if line.startswith("- ")]


def test_국소_이슈가_다섯_건을_넘으면_상위_다섯_건과_나머지_건수만_마크다운에_싣는다(pnl, explanations) -> None:
    taggings = [_make_tagging(doc) for doc in explanations]
    clusters = _local_clusters(explanations, 7)

    report = build_report_r(pnl, explanations, taggings, clusters, MONTH, llm_client=None)

    bullets = _local_issue_block(report.markdown)
    assert len(bullets) == 6
    assert [name in " ".join(bullets[:5]) for name in "가나다라마"] == [True] * 5
    assert "국소 원인 바" not in report.markdown and "국소 원인 사" not in report.markdown
    assert bullets[5] == "- 외 2건 국소 이슈"
    assert report.slots["LOCAL_MORE_COUNT"].formatted == "2건"
    assert len(report.section3_reason_insights.local_clusters) == 7   # JSON 계약에는 전부 남는다


def test_국소_이슈가_정확히_여섯_건이면_나머지는_한_건이다(pnl, explanations) -> None:
    taggings = [_make_tagging(doc) for doc in explanations]

    report = build_report_r(pnl, explanations, taggings, _local_clusters(explanations, 6), MONTH, llm_client=None)

    assert _local_issue_block(report.markdown)[-1] == "- 외 1건 국소 이슈"


@pytest.mark.parametrize("count", [1, 5])
def test_국소_이슈가_다섯_건_이하이면_전부_싣고_나머지_줄과_슬롯을_만들지_않는다(pnl, explanations, count) -> None:
    taggings = [_make_tagging(doc) for doc in explanations]

    report = build_report_r(pnl, explanations, taggings, _local_clusters(explanations, count), MONTH, llm_client=None)

    bullets = _local_issue_block(report.markdown)
    assert len(bullets) == count and all("외 " not in line for line in bullets)
    assert "LOCAL_MORE_COUNT" not in report.slots


def test_cluster_title_preserves_allowed_month_and_masks_amounts(pnl, explanations) -> None:
    taggings, clusters = _sample_taggings_and_clusters(explanations)
    common = next(c for c in clusters if c.scope is ClusterScope.ENTERPRISE_COMMON)
    local = next(c for c in clusters if c.scope is ClusterScope.LOCAL_ISSUE)
    tweaked = [
        common.model_copy(update={"title": "10월 추석 프로모션 확대", "common_cause": "10월 추석 프로모션 확대"}),
        local.model_copy(update={"title": "판촉비 7.5억원 집행", "common_cause": "판촉비 7.5억원 집행"}),
    ]
    report = build_report_r(pnl, explanations, taggings, tweaked, MONTH, llm_client=None)

    assert report.section3_reason_insights.common_clusters[0].title == "10월 추석 프로모션 확대"
    assert report.section3_reason_insights.local_clusters[0].title == local.primary_tag.value


@pytest.mark.parametrize("payload", [" " * 50_000, "약" + " " * 50_000, "수" + " " * 50_000])
def test_raw_number_50k_spaces_no_catastrophic_backtracking(payload: str) -> None:
    """RAW_NUMBER 정규식은 공백 5만 자 입력에서도 백트래킹 지연 없이 50ms 이내에 종료된다."""
    started = time.perf_counter()
    matched = RAW_NUMBER.search(payload)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    assert matched is None
    assert elapsed_ms < 50.0, f"RAW_NUMBER 공백 5만 자 탐색 시간 초과: {elapsed_ms:.2f}ms"


@pytest.mark.parametrize("text", ["   십억원", "약   십억원", "수 백억", "약 수 십억원", "수십억원"])
def test_raw_number_preserves_korean_amount_detection(text: str) -> None:
    """백트래킹 개선 이후에도 기존 한글 금액·접두 표현 탐지 의미가 동일하게 유지된다."""
    assert RAW_NUMBER.search(text) is not None
