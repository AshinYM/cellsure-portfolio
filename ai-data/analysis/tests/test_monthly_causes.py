"""월간 변동 원인 화면 응답(원인 → 조직 → 계정) 검사. 합성 통신사 데이터, LLM은 목."""
import json

import pytest

from contracts import (
    ApprovalStatus, ExplanationDoc, ExplanationMeta, ImpactNature, MonthlyPnl, ReasonTag, TaggingResult, gap_rate_of,
)
from llm_client import LLMClient
from monthly_causes import build_monthly_causes

YM = "2026-10"
ORGS = {"ORG_MNO": "MNO사업부", "ORG_MKT": "마케팅본부", "ORG_NW": "네트워크본부",
        "ORG_B2B": "B2B·엔터프라이즈사업부", "ORG_CS": "고객서비스본부", "ORG_MGT": "경영지원"}
ACCOUNTS = {"REV_01": ("무선 서비스매출", "REVENUE"), "REV_02": ("단말 판매수익", "REVENUE"),
            "REV_03": ("유선·B2B매출", "REVENUE"), "OPEX_01": ("단말 구입원가", "OPEX"),
            "OPEX_02": ("마케팅비·판매수수료", "OPEX"), "OPEX_03": ("망 감가상각비", "OPEX"),
            "OPEX_04": ("전력비", "OPEX"), "OPEX_06": ("외주·용역비", "OPEX"), "OPEX_07": ("인건비", "OPEX")}
# (조직, 계정, 계획, 실적) 백만원
CELLS = [
    ("ORG_MNO", "REV_01", 850_000, 859_000), ("ORG_MNO", "REV_02", 95_000, 113_000),
    ("ORG_MNO", "OPEX_01", 88_000, 104_500), ("ORG_B2B", "REV_03", 210_000, 221_400),
    ("ORG_MKT", "OPEX_02", 245_000, 273_000), ("ORG_NW", "OPEX_03", 230_000, 239_800),
    ("ORG_NW", "OPEX_04", 38_000, 45_200), ("ORG_B2B", "OPEX_04", 14_000, 16_400),
    ("ORG_B2B", "OPEX_06", 58_000, 60_900), ("ORG_CS", "OPEX_06", 41_000, 44_500),
    ("ORG_MGT", "OPEX_07", 62_000, 62_000),
]
# (doc 접미사, 조직, 계정, 사건, 표준 태그)
DOCS = [
    ("01", "ORG_MKT", "OPEX_02", "단말경쟁", ReasonTag.PROMOTION_MKT),
    ("02", "ORG_MNO", "REV_02", "단말경쟁", ReasonTag.SALES_PERFORMANCE),
    ("03", "ORG_MNO", "OPEX_01", "단말경쟁", ReasonTag.SALES_PERFORMANCE),
    ("04", "ORG_CS", "OPEX_06", "단말경쟁", ReasonTag.OUTSOURCING_FEE),
    ("05", "ORG_MNO", "REV_01", "단말경쟁", ReasonTag.SALES_PERFORMANCE),
    ("06", "ORG_NW", "OPEX_03", "기지국조기준공", ReasonTag.TIMING_DEFER),
    ("07", "ORG_NW", "OPEX_04", "전력비인상", ReasonTag.PLAN_ASSUMPTION),
    ("08", "ORG_B2B", "OPEX_04", "전력비인상", ReasonTag.PLAN_ASSUMPTION),
    ("09", "ORG_B2B", "REV_03", "DC수주", ReasonTag.SALES_PERFORMANCE),
    ("10", "ORG_B2B", "OPEX_06", "DC수주", ReasonTag.OUTSOURCING_FEE),
    ("11", "ORG_MNO", "REV_01", "로밍수요", ReasonTag.SEASONAL_CALENDAR),
]
EVENTS = sorted({event for *_, event, _ in DOCS})
K = 1000


def pnl():
    rows = []
    for org, account, plan, actual in CELLS:
        name, sheet = ACCOUNTS[account]
        rows.append(MonthlyPnl(
            fiscal_year=2026, month=10, year_month=YM, value_type="ACTUAL", org_id=org, org_name=ORGS[org],
            sheet_type=sheet, account_code=account, account_name=name,
            base_amount=plan * K, curr_amount=actual * K, gap_amount=(actual - plan) * K,
            gap_rate=gap_rate_of(plan * K, (actual - plan) * K),
        ))
    return rows


def explanations(skip=()):
    gaps = {(org, account): (actual - plan) * K for org, account, plan, actual in CELLS}
    return [
        ExplanationDoc(doc_id=f"EXP_{suffix}", text=text_of(suffix, event), metadata=ExplanationMeta(
            org_id=org, org_name=ORGS[org], account_code=account, sheet_type=ACCOUNTS[account][1],
            year_month=YM, gap_amount=gaps[(org, account)], tags=[],
        ))
        for suffix, org, account, event, _ in DOCS if suffix not in skip
    ]


def text_of(suffix, event):
    return f"{event} 때문에 차이가 났습니다({suffix})."


def mock_client(docs):
    by_text = {text_of(suffix, event): (event, tag) for suffix, _, _, event, tag in DOCS}

    def tag_batch(prompt, model, system_prompt):
        items = []
        for item in json.loads(prompt):
            event, tag = by_text[item["text"]]
            nature = ImpactNature.TIMING if tag is ReasonTag.TIMING_DEFER else ImpactNature.ONE_OFF
            items.append(TaggingResult(doc_id=item["doc_id"], evidence_quote="", normalized_cause=f"{event} 원인",
                                       primary_tag=tag, impact_nature=nature, needs_followup=False))
        return {"items": items}

    def embed_batch(texts):
        return [[1.0 if f"{event} 원인" in text else 0.0 for event in EVENTS] for text in texts]

    return LLMClient(use_mock=True, mock_structured=tag_batch, mock_embedder=embed_batch)


def test_원인_합계_조직_합계_계정_합계가_영업이익_차이와_같다():
    docs = explanations()

    report = build_monthly_causes(pnl(), docs, mock_client(docs), year_month=YM)

    assert report.operating_profit.profit_impact == -31_900 * K
    assert sum(c.profit_impact for c in report.causes) == -31_900 * K
    assert sum(o.profit_impact for o in report.orgs) == sum(a.profit_impact for a in report.accounts) == -31_900 * K
    assert report.unexplained == ()
    assert len(report.causes) == 5


def test_사건별로_묶고_원인마다_조직_계정_연결과_근거_소명을_준다():
    docs = explanations()

    report = build_monthly_causes(pnl(), docs, mock_client(docs), year_month=YM)

    power = next(c for c in report.causes if c.name == "전력비인상 원인")
    assert power.scope == "ENTERPRISE_COMMON"
    assert power.profit_impact == -9_600 * K
    assert [(l.org_name, l.account_name, l.profit_impact, l.plan_change) for l in power.links] == [
        ("B2B·엔터프라이즈사업부", "전력비", -2_400 * K, 2_400 * K),
        ("네트워크본부", "전력비", -7_200 * K, 7_200 * K),
    ]
    assert power.evidence_doc_ids == ("EXP_07", "EXP_08")


def test_소명_없는_칸의_차이는_소명_없음으로_따로_내보내_전체가_맞는다():
    docs = explanations(skip={"04"})

    report = build_monthly_causes(pnl(), docs, mock_client(docs), year_month=YM)

    assert [(u.org_id, u.account_code, u.profit_impact) for u in report.unexplained] == [("ORG_CS", "OPEX_06", -3_500 * K)]
    explained = sum(c.profit_impact for c in report.causes)
    assert explained + sum(u.profit_impact for u in report.unexplained) == report.operating_profit.profit_impact


def test_태그_묶음으로도_돌고_임베딩을_부르지_않는다():
    docs = explanations()
    client = mock_client(docs)

    report = build_monthly_causes(pnl(), docs, client, year_month=YM, use_embeddings=False)

    assert sum(c.profit_impact for c in report.causes) == -31_900 * K
    assert client.usage_summary().calls == 2  # 태깅 배치 2회, 임베딩 0회


def test_반려된_소명과_다른_달_소명은_빼고_손익표에_없는_칸의_소명은_거부한다():
    docs = explanations()
    rejected = docs[0].model_copy(update={"metadata": docs[0].metadata.model_copy(
        update={"approval_status": ApprovalStatus.REJECTED})})
    other_month = docs[1].model_copy(update={"metadata": docs[1].metadata.model_copy(update={"year_month": "2026-09"})})
    kept = [rejected, other_month, *docs[2:]]

    report = build_monthly_causes(pnl(), kept, mock_client(docs), year_month=YM)

    assert {u.account_code for u in report.unexplained} == {"OPEX_02", "REV_02"}

    stray = docs[2].model_copy(update={"metadata": docs[2].metadata.model_copy(update={"org_id": "ORG_X"})})
    with pytest.raises(ValueError, match="손익표"):
        build_monthly_causes(pnl(), [stray], mock_client(docs), year_month=YM)
