"""P1 리포트 R 정합성 시험 (담당 A): 손으로 계산해 고정한 숫자와 방향·유불리를 리포트 출력과 대조한다.

담당 B의 `test_report_r_builder.py`는 기대값을 A의 계산 함수(`to_eok`, `three_tier_gap`)로 다시 만들어 비교한다.
이 시험은 그 함수를 쓰지 않고, 합성 데이터에서 손으로 계산한 값(리터럴)만 쓴다. 그래서 계산 함수나 표시 형식
(부호·단위·반올림)이 틀리면 여기서 잡힌다. LLM은 쓰지 않는다(`llm_client=None` → ③ 정성 해설은 Python 템플릿).

- 1부: 기본 합성 데이터(`mock_data/`) 2026-10의 헤드라인·① GAP 요약·② 추세 비교.
- 2부: 평가셋(`mock_data/p1_eval/`)의 정답표를 "완벽한 태깅·군집 결과"로 넣고 ③ 표 숫자(태그별 건수·갭 합계, 지속성 분포, 공통 이슈).
  정답 군집을 입력으로 주므로 조직 확산 판정(`cluster_reasons`)은 이 시험의 대상이 아니다. 정답 군집의 숫자가 ③ 표로 그대로 옮겨지는지만 본다.
- 3부: 같은 셀에 소명이 둘 이상일 때 갭을 한 번만 세는 규칙(평가셋은 소명 20건이 모두 다른 셀이라 따로 직접 구성한다).
"""
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from contracts import (
    BaselineChoice, CellKey, ClusterGroup, ClusterScope, ExplanationDoc, ExplanationMeta, ImpactNature, MonthlyPnl,
    ReasonTag, SheetType, SlotDirection, SlotFavorability, TaggingResult,
)
from data_adapter import LocalJsonSource
from report_r_builder import build_report_r

MONTH = "2026-10"
EVAL_DIR = Path(__file__).resolve().parents[1] / "mock_data" / "p1_eval"


def lines_of(report):
    return report.markdown.splitlines()


@pytest.fixture(scope="module")
def report():
    # 소명·태깅·군집 없이 ①②만 확인한다. 실제로 쓰는 값은 월별 손익뿐이다.
    return build_report_r(LocalJsonSource().monthly_pnl(), [], [], [], MONTH, None)


# ---------- 1부: 헤드라인 · ① GAP 요약 ----------
def test_헤드라인은_영업이익_갭_금액과_방향_유불리를_함께_적는다(report):
    assert report.executive_headline == "2026-10 전사 영업이익은 계획 대비 -14.00억원(감소, 불리)입니다."


def test_3단_손익_불릿은_갭_방향_유불리_증감률을_손계산_값으로_적는다(report):
    assert report.section1_gap_summary.narrative_bullets == (
        "매출액은 계획 대비 -1.90억원(감소, 불리, 증감률 -1.98%)입니다.",
        "영업비용(OpEx)은 계획 대비 +12.10억원(증가, 불리, 증감률 +17.63%)입니다.",
        "영업이익은 계획 대비 -14.00억원(감소, 불리, 증감률 -51.17%)입니다.",
    )


def test_3단_손익_표는_계획_현재_갭_증감률이_손계산_값과_같다(report):
    # 매출 계획 192+480+288=960, 현재 207+440+294=941 → 갭 -19 (천원 ×10,000), 비용·영업이익도 같은 방식으로 합산
    rows = lines_of(report)
    assert "| 매출액 | 96.00억원 | 94.10억원 | -1.90억원 | -1.98% |" in rows
    assert "| 영업비용(OpEx) | 68.64억원 | 80.74억원 | +12.10억원 | +17.63% |" in rows
    assert "| 영업이익 | 27.36억원 | 13.36억원 | -14.00억원 | -51.17% |" in rows


def pnl_row(sheet, code, base, curr, rate):
    return MonthlyPnl(
        fiscal_year=2026, month=10, year_month=MONTH, value_type="ACTUAL", org_id="ORG_X", org_name="시험본부",
        sheet_type=sheet, account_code=code, account_name=code, base_amount=base, curr_amount=curr,
        gap_amount=curr - base, gap_rate=Decimal(rate),
    )


def test_억원_표시는_반올림이고_버림이_아니다():
    # 합성 데이터의 금액은 모두 1,000천원 단위라 반올림을 가려내지 못한다. 반올림이 갈리는 금액으로 따로 확인한다.
    # 매출 갭 +234,567천원=2.34567억 → +2.35억, 비용 갭 +500천원=0.005억 → +0.01억(반은 올림), 영업이익 갭 +234,067천원 → +2.34억
    rows = [pnl_row("REVENUE", "R1", 10_000_000, 10_234_567, "0.0235"), pnl_row("OPEX", "O1", 5_000_000, 5_000_500, "0.0001")]
    got = build_report_r(rows, [], [], [], MONTH, None)
    lines = lines_of(got)
    assert "| 매출액 | 100.00억원 | 102.35억원 | +2.35억원 | +2.35% |" in lines
    assert "| 영업비용(OpEx) | 50.00억원 | 50.01억원 | +0.01억원 | +0.01% |" in lines
    assert "| 영업이익 | 50.00억원 | 52.34억원 | +2.34억원 | +4.68% |" in lines
    assert got.executive_headline == "2026-10 전사 영업이익은 계획 대비 +2.34억원(증가, 유리)입니다."


def test_음수_억원도_반올림하고_영업비용_감소는_유리로_적는다():
    # 매출 갭 -234,567천원=-2.34567억 → -2.35억, 비용 갭 -500천원=-0.005억 → -0.01억(반은 0에서 먼 쪽).
    # 비용 현재 4,999,500천원=49.995억은 50.00억으로 올라가서 계획과 같은 숫자로 보이지만 갭은 -0.01억이다(각각 따로 반올림).
    # 영업이익 갭 = -234,567 - (-500) = -234,067천원 → -2.34억, 영업이익 현재 4,765,933천원 → 47.66억.
    rows = [pnl_row("REVENUE", "R1", 10_000_000, 9_765_433, "-0.0235"), pnl_row("OPEX", "O1", 5_000_000, 4_999_500, "-0.0001")]
    got = build_report_r(rows, [], [], [], MONTH, None)
    lines = lines_of(got)
    assert "| 매출액 | 100.00억원 | 97.65억원 | -2.35억원 | -2.35% |" in lines
    assert "| 영업비용(OpEx) | 50.00억원 | 50.00억원 | -0.01억원 | -0.01% |" in lines
    assert "| 영업이익 | 50.00억원 | 47.66억원 | -2.34억원 | -4.68% |" in lines
    assert got.executive_headline == "2026-10 전사 영업이익은 계획 대비 -2.34억원(감소, 불리)입니다."
    assert got.section1_gap_summary.narrative_bullets[1] == "영업비용(OpEx)은 계획 대비 -0.01억원(감소, 유리, 증감률 -0.01%)입니다."
    opex = got.slots["OPEX_GAP"]
    assert (opex.numeric_direction, opex.business_favorability) == (SlotDirection.DOWN, SlotFavorability.FAVORABLE)


def test_영업이익_갭은_매출_갭에서_영업비용_갭을_뺀_값이다(report):
    slots = report.slots
    assert slots["REV_GAP"].amount_krw_thousand == -190_000
    assert slots["OPEX_GAP"].amount_krw_thousand == 1_210_000
    assert slots["OP_GAP"].amount_krw_thousand == -190_000 - 1_210_000 == -1_400_000
    assert slots["OP_GAP"].formatted == "-14.00억원"


def test_상위_5개_갭_표는_갭_절댓값_순서와_숫자가_손계산_값과_같다(report):
    expected = [
        "| 마케팅본부 | 판매촉진비 | 9.60억원 | 14.60억원 | +5.00억원 | +52.08% |",
        "| 영업본부 | 제품매출 | 48.00억원 | 44.00억원 | -4.00억원 | -8.33% |",
        "| 영업본부 | 광고선전비 | 2.88억원 | 4.98억원 | +2.10억원 | +72.92% |",
        "| 마케팅본부 | 광고선전비 | 5.76억원 | 7.56억원 | +1.80억원 | +31.25% |",
        "| 마케팅본부 | 제품매출 | 19.20억원 | 20.70억원 | +1.50억원 | +7.81% |",
    ]
    rows = lines_of(report)
    start = rows.index(expected[0])
    assert rows[start:start + 5] == expected


def test_상위_갭의_방향과_유불리는_매출은_증가가_유리_비용은_증가가_불리다(report):
    s = report.slots
    cases = {
        "REV_GAP": (SlotDirection.DOWN, SlotFavorability.UNFAVORABLE),      # 매출 -1.90억
        "OPEX_GAP": (SlotDirection.UP, SlotFavorability.UNFAVORABLE),       # 비용 +12.10억
        "OP_GAP": (SlotDirection.DOWN, SlotFavorability.UNFAVORABLE),       # 영업이익 -14.00억
        "TOP1_GAP": (SlotDirection.UP, SlotFavorability.UNFAVORABLE),       # 판매촉진비 +5.00억
        "TOP2_GAP": (SlotDirection.DOWN, SlotFavorability.UNFAVORABLE),     # 제품매출 -4.00억
        "TOP5_GAP": (SlotDirection.UP, SlotFavorability.FAVORABLE),         # 제품매출 +1.50억
    }
    for slot_id, expected in cases.items():
        assert (s[slot_id].numeric_direction, s[slot_id].business_favorability) == expected, slot_id


def test_기여도_표는_건수_비중과_절대_갭_비중이_손계산_값과_같다(report):
    # 갭이 있는 10개 셀의 절대 갭 합 1,820,000천원. 500,000/1,820,000=27.5%, 400,000=22.0%, 210,000=11.5%
    rows = lines_of(report)
    assert "| ORG_MKT × OPEX_01 | 1건 | 10.0% | 5.00억원 | 27.5% |" in rows
    assert "| ORG_SALES × REV_01 | 1건 | 10.0% | 4.00억원 | 22.0% |" in rows
    assert "| ORG_SALES × OPEX_02 | 1건 | 10.0% | 2.10억원 | 11.5% |" in rows
    assert sum(bool(re.match(r"^\| ORG_\w+ × (OPEX|REV)_\d+ \|", line)) for line in rows) == 10


# ---------- 1부: ② 추세 비교 ----------
def test_추세_표는_영업일수_전년비_추천_기준이_손계산_값과_같다(report):
    rows = lines_of(report)
    for row in (
        "| 추세 비교 대상 | 마케팅본부 × 판매촉진비 |",
        "| 전년 동월비 (YoY) | +52.08% |",
        "| 전분기비 (QoQ) | 해당 없음 |",
        "| 당월 영업일수 | 20일 |",
        "| 전년 동월 영업일수 | 18일 |",
        "| 영업일수 차이 | +2일 |",
    ):
        assert row in rows
    holidays_row = next(line for line in rows if line.startswith("| 당월 공휴일 |"))
    assert "개천절" in holidays_row and "한글날" in holidays_row


def test_영업일수_차이가_2일이라_추천_기준은_인접_월_합산이다(report):
    trend = report.section2_trend_baseline
    assert trend.recommended_baseline is BaselineChoice.MULTI_MONTH_SUM
    assert trend.baseline_reason_code == "CALENDAR_OR_HOLIDAY_SHIFT"
    assert (trend.business_days, trend.prev_year_business_days, trend.business_days_diff) == (20, 18, 2)
    assert trend.yoy_rate == Decimal("0.5208") and trend.qoq_rate is None


# ---------- 2부: 평가셋 정답표를 넣고 ③ 표 숫자 대조 ----------
def oracle_tagging(doc, row):
    follow = row["expected_needs_followup"]
    return TaggingResult(
        doc_id=doc.doc_id, evidence_quote=doc.text, normalized_cause="정답표 기준 원인 요약",
        primary_tag=ReasonTag[row["expected_primary_tag"]], impact_nature=ImpactNature[row["expected_impact_nature"]],
        needs_followup=follow, followup_reason="근거 부족" if follow else None,
    )


def oracle_cluster(group, org_names):
    return ClusterGroup(
        cluster_id=group["cluster_group"], scope=ClusterScope(group["scope"]), title=group["title"],
        common_cause=group["title"], primary_tag=ReasonTag[group["primary_tag"]],
        impact_nature=ImpactNature[group["impact_nature"]], org_ids=tuple(group["org_ids"]),
        org_names=tuple(org_names[org] for org in group["org_ids"]), doc_ids=tuple(group["doc_ids"]),
        cell_keys=tuple(CellKey(**key) for key in group["cell_keys"]),
        total_abs_gap=group["total_abs_gap"], max_org_gap_share=Decimal(group["max_org_gap_share"]),
    )


@pytest.fixture(scope="module")
def eval_report():
    source = LocalJsonSource(EVAL_DIR)
    docs = source.explanations()
    expected = {row["doc_id"]: row for row in json.loads((EVAL_DIR / "expected.json").read_text(encoding="utf-8"))}
    groups = json.loads((EVAL_DIR / "expected_groups.json").read_text(encoding="utf-8"))
    org_names = {d.metadata.org_id: d.metadata.org_name for d in docs}
    taggings = [oracle_tagging(d, expected[d.doc_id]) for d in docs]
    clusters = [oracle_cluster(g, org_names) for g in groups]
    return build_report_r(source.monthly_pnl(), docs, taggings, clusters, MONTH, None)


def test_태그별_소명_건수와_갭_합계는_손계산_값과_같다(eval_report):
    # 갭 합계는 소명 문서별 절댓값 합(천원). 평가셋은 소명 20건이 모두 다른 셀이라 같은 셀 중복 제거는 여기서 시험되지 않는다(3부).
    # 예) 인건비 60,000+85,000+40,000=185,000, IT 300,000+125,000+75,000+45,000=545,000
    got = {row.tag: (row.doc_count, row.total_abs_gap) for row in eval_report.section3_reason_insights.tag_aggregates}
    assert got == {
        ReasonTag.SALES_PERFORMANCE: (1, 150_000),
        ReasonTag.PROMOTION_MKT: (3, 750_000),
        ReasonTag.HEADCOUNT_LABOR: (3, 185_000),
        ReasonTag.OUTSOURCING_FEE: (2, 500_000),
        ReasonTag.IT_INFRA_COST: (4, 545_000),
        ReasonTag.OVERHEAD_ADMIN: (3, 78_000),
        ReasonTag.TIMING_DEFER: (1, 400_000),
        ReasonTag.ONE_OFF_ACCOUNTING: (1, 120_000),
        ReasonTag.OTHER: (2, 53_000),
    }
    assert sum(count for count, _ in got.values()) == 20
    assert sum(amount for _, amount in got.values()) == 2_781_000


def test_재무_영향_지속성_분포는_정답표_건수와_같다(eval_report):
    shown = {
        slot.semantic_hint: slot.formatted for slot_id, slot in eval_report.slots.items() if slot_id.startswith("IMPACT")
    }
    assert shown == {
        "구조적_경상 소명 건수": "9건", "시점차_이연 소명 건수": "5건", "일회성 소명 건수": "4건", "판단불가 소명 건수": "2건",
    }


def test_정답_군집의_공통_국소_구분과_갭_합계가_해설_표에_그대로_옮겨진다(eval_report):
    # 정답 군집(G1·G2 공통, G3 국소)을 입력으로 넣고 그대로 나오는지만 본다. 조직 확산 판정은 하지 않는다.
    insights = eval_report.section3_reason_insights
    assert [c.cluster_id for c in insights.common_clusters] == ["G1", "G2"]
    assert [c.cluster_id for c in insights.local_clusters] == ["G3"]
    s = eval_report.slots
    assert (s["COMMON1_GAP"].formatted, s["COMMON1_ORG_COUNT"].formatted) == ("7.50억원", "3개")
    assert (s["COMMON2_GAP"].formatted, s["COMMON2_ORG_COUNT"].formatted) == ("5.00억원", "3개")
    assert (s["LOCAL1_GAP"].formatted, s["LOCAL1_ORG_COUNT"].formatted) == ("5.00억원", "2개")


def test_보완_필요_소명은_근거_불충분_두_건이다(eval_report):
    assert eval_report.section3_reason_insights.followup_doc_ids == (
        "EXP_202610_ORG_DEV_OPEX_06", "EXP_202610_ORG_OPS_REV_01",
    )


# ---------- 3부: 같은 셀에 소명이 둘 이상일 때 ----------
def meta_doc(doc_id, org_id, account_code, gap_amount):
    return ExplanationDoc(
        doc_id=doc_id, text="시험용 소명입니다.",
        metadata=ExplanationMeta(
            org_id=org_id, org_name="시험본부", account_code=account_code, sheet_type=SheetType.OPEX,
            year_month=MONTH, gap_amount=gap_amount, tags=["#시험"],
        ),
    )


def plain_tagging(doc_id, tag, nature=ImpactNature.RECURRING):
    return TaggingResult(
        doc_id=doc_id, evidence_quote="시험용 소명입니다.", normalized_cause="시험 원인 요약",
        primary_tag=tag, impact_nature=nature, needs_followup=False,
    )


def tag_totals(docs, taggings):
    built = build_report_r(LocalJsonSource().monthly_pnl(), docs, taggings, [], MONTH, None)
    return {row.tag: (row.doc_count, row.total_abs_gap) for row in built.section3_reason_insights.tag_aggregates}


def test_같은_셀의_소명이_둘이면_건수는_둘_다_세고_갭은_절대값이_큰_소명의_태그에_한_번만_넣는다():
    # ORG_X×ACC_1 셀: 갭 +300,000(프로모션)과 +120,000(시점차) 두 소명 → 갭 300,000은 프로모션에 한 번만. 별도 셀 -50,000(프로모션)도 더한다.
    docs = [
        meta_doc("EXP_A", "ORG_X", "ACC_1", 300_000),
        meta_doc("EXP_B", "ORG_X", "ACC_1", 120_000),
        meta_doc("EXP_C", "ORG_X", "ACC_2", -50_000),
    ]
    taggings = [
        plain_tagging("EXP_A", ReasonTag.PROMOTION_MKT),
        plain_tagging("EXP_B", ReasonTag.TIMING_DEFER, ImpactNature.TIMING),
        plain_tagging("EXP_C", ReasonTag.PROMOTION_MKT),
    ]
    assert tag_totals(docs, taggings) == {
        ReasonTag.PROMOTION_MKT: (2, 350_000),
        ReasonTag.TIMING_DEFER: (1, 0),
    }


def test_같은_셀의_두_소명_갭_절대값이_같으면_문서_ID가_앞선_소명의_태그에_넣는다():
    # ORG_Y×ACC_1 셀: EXP_2는 +80,000(일반경비), EXP_1은 -80,000(인건비). 절대값이 같으므로 EXP_1의 인건비에 80,000을 한 번만 넣는다.
    docs = [meta_doc("EXP_2", "ORG_Y", "ACC_1", 80_000), meta_doc("EXP_1", "ORG_Y", "ACC_1", -80_000)]
    taggings = [plain_tagging("EXP_2", ReasonTag.OVERHEAD_ADMIN), plain_tagging("EXP_1", ReasonTag.HEADCOUNT_LABOR)]
    assert tag_totals(docs, taggings) == {
        ReasonTag.HEADCOUNT_LABOR: (1, 80_000),
        ReasonTag.OVERHEAD_ADMIN: (1, 0),
    }
