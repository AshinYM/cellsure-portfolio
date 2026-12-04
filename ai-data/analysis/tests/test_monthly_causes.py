"""월간 변동 원인 화면 응답(원인 → 조직 → 계정) 검사. 합성 통신사 데이터, LLM은 목."""
import json
from pathlib import Path

import pytest

from contracts import (
    ApprovalStatus, ExplanationDoc, ExplanationMeta, ImpactNature, MonthlyPnl, ReasonTag, SheetType, TaggingResult,
    gap_rate_of,
)
from eval_p1_models import sha256_text
from llm_client import LLMClient
from monthly_causes import build_monthly_causes
from reason_tagger_cluster import (
    ENV_MONTHLY_EVENT_HINT, MONTHLY_EVENT_HINT, TAGGING_SYSTEM_PROMPT, TITLED_TAGGING_SYSTEM_PROMPT, cluster_reasons,
    profit_impact_of, tag_explanations,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[1]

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


def test_원인_이름은_태깅_short_title을_우선_사용하고_요약은_원문을_유지한다():
    docs = explanations()[:2]

    def tag_batch(prompt, model, system_prompt):
        assert "short_title" in (system_prompt or "")
        items = []
        for item in json.loads(prompt):
            items.append({
                "doc_id": item["doc_id"],
                "evidence_quote": "근거",
                "normalized_cause": "신규 플래그십 단말 출시에 따른 보조금 및 판매수수료 동반 증가.",
                "short_title": "신규 단말 보조금 증가",
                "primary_tag": ReasonTag.PROMOTION_MKT.value,
                "impact_nature": ImpactNature.ONE_OFF.value,
                "needs_followup": False,
            })
        return {"items": items}

    client = LLMClient(use_mock=True, mock_structured=tag_batch)
    report = build_monthly_causes(pnl(), docs, client, year_month=YM, use_embeddings=False)

    assert len(report.causes) == 1
    assert report.causes[0].name == "신규 단말 보조금 증가"
    assert report.causes[0].summary == "신규 플래그십 단말 출시에 따른 보조금 및 판매수수료 동반 증가."
    assert client.usage_summary().calls == 1


def test_short_title이_비어있으면_긴_원인_문장을_카드용으로_짧게_줄인다():
    docs = explanations()[:1]
    long_cause = "계절적 요인과 폭염 장기화로 인한 전사 전력 단가 및 사용량 동반 급증."

    def tag_batch(prompt, model, system_prompt):
        item = json.loads(prompt)[0]
        return {"items": [TaggingResult(
            doc_id=item["doc_id"], evidence_quote="근거", normalized_cause=long_cause,
            primary_tag=ReasonTag.PLAN_ASSUMPTION, impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        )]}

    client = LLMClient(use_mock=True, mock_structured=tag_batch)
    report = build_monthly_causes(pnl(), docs, client, year_month=YM, use_embeddings=False)

    assert len(report.causes) == 1
    assert len(report.causes[0].name) <= 18
    assert report.causes[0].name.endswith("…")
    assert report.causes[0].summary == long_cause


# ---------- 월간 입구 밖 경로 보존(P1 사전등록 프롬프트 해시·기존 제목) ----------

LONG_CAUSE = "계절적 요인과 폭염 장기화로 인한 전사 전력 단가 및 사용량 동반 급증"


def _tagging(doc_id, cause=LONG_CAUSE):
    return TaggingResult(
        doc_id=doc_id, evidence_quote="근거", normalized_cause=cause,
        primary_tag=ReasonTag.PLAN_ASSUMPTION, impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
    )


def test_기존_태깅_경로는_사전등록_프롬프트와_스키마를_그대로_쓴다():
    docs = explanations()[:2]
    seen = {}

    def tag_batch(prompt, model, system_prompt):
        seen.update(system_prompt=system_prompt, fields=set(model.model_fields["items"].annotation.__args__[0].model_fields))
        return {"items": [_tagging(item["doc_id"]) for item in json.loads(prompt)]}

    tag_explanations(docs, LLMClient(use_mock=True, mock_structured=tag_batch))

    registered = json.loads((ANALYSIS_DIR / "mock_data/p1_eval/recorded_runs_v2.json").read_text(encoding="utf-8"))
    assert sha256_text(TAGGING_SYSTEM_PROMPT) == registered["pre_registration"]["prompts_sha256"]["TAGGING_SYSTEM_PROMPT"]
    assert seen["system_prompt"] == TAGGING_SYSTEM_PROMPT
    assert "short_title" not in seen["fields"]


@pytest.mark.parametrize("flag, expect_hint", [(None, True), ("off", False)])
def test_월간_태깅은_상위_사업_사건_지시를_붙이고_환경변수로_끌_수_있다(monkeypatch, flag, expect_hint):
    if flag is None:
        monkeypatch.delenv(ENV_MONTHLY_EVENT_HINT, raising=False)
    else:
        monkeypatch.setenv(ENV_MONTHLY_EVENT_HINT, flag)
    docs = explanations()[:2]
    seen = {}

    def tag_batch(prompt, model, system_prompt):
        seen["system_prompt"] = system_prompt
        return {"items": [{**_tagging(item["doc_id"]).model_dump(mode="json"), "short_title": "원인"}
                          for item in json.loads(prompt)]}

    build_monthly_causes(pnl(), docs, LLMClient(use_mock=True, mock_structured=tag_batch), year_month=YM,
                         use_embeddings=False)

    assert seen["system_prompt"].startswith(TITLED_TAGGING_SYSTEM_PROMPT)
    assert (MONTHLY_EVENT_HINT in seen["system_prompt"]) is expect_hint
    assert MONTHLY_EVENT_HINT not in TAGGING_SYSTEM_PROMPT


def test_짧은_제목을_받지_않은_기존_군집은_원인_문장_전체를_제목으로_쓴다():
    docs = explanations()[:1]

    group, = cluster_reasons(docs, [_tagging(docs[0].doc_id, LONG_CAUSE + ".")], [[1.0, 0.0]])

    assert group.title == LONG_CAUSE


@pytest.mark.parametrize("bad_title", [
    "마케팅본부 프로모션 확대",  # 조직명
    "프로모션 10% 확대", "전력비 5억원 증가", "단가 1,200원 상승",  # 비율·금액
    "2026년 단말 보조금", "3월 판촉비 증가", "1분기 수주 확대",  # 날짜·분기
    "5G 가입자 10% 증가", "10G 회선 증설", "1Q 수주 확대", "5G 단말 100대 판매",  # 도메인 용어가 있어도 수치가 남으면 막는다
])
def test_짧은_제목에_수치나_조직명이_있으면_쓰지_않고_원인_문장을_줄여_쓴다(bad_title):
    docs = explanations()[:1]  # EXP_01: 마케팅본부 소명

    group, = cluster_reasons(docs, [_tagging(docs[0].doc_id)], [[1.0, 0.0]], short_titles={docs[0].doc_id: bad_title})

    assert group.title != bad_title
    assert group.title.endswith("…") and len(group.title) <= 18


@pytest.mark.parametrize("domain_title", [
    "5G 기지국 전력비 증가", "B2B 솔루션 수주 확대", "B2C 프로모션 확대", "3G 망 유지보수 감소", "4G 가입자 이탈",
])
def test_짧은_제목의_5G_B2B_같은_도메인_용어는_숫자여도_그대로_쓴다(domain_title):
    docs = explanations()[:1]  # EXP_01: 마케팅본부 소명

    group, = cluster_reasons(docs, [_tagging(docs[0].doc_id)], [[1.0, 0.0]], short_titles={docs[0].doc_id: domain_title})

    assert group.title == domain_title


def test_제목은_요약에_뽑힌_원인을_쓴_소명의_짧은_제목에서_고른다():
    by_id = {doc.doc_id: doc for doc in explanations()}
    docs = [by_id["EXP_09"], by_id["EXP_07"], by_id["EXP_08"]]  # 갭이 큰 순
    taggings = [_tagging("EXP_09", "DC 수주 확대 원인"), _tagging("EXP_07", "전력비 인상 원인"),
                _tagging("EXP_08", "전력비 인상 원인")]
    titles = {"EXP_09": "수주 확대", "EXP_07": "전력비 상승", "EXP_08": "전력 단가"}

    group, = cluster_reasons(docs, taggings, [[1.0, 0.0]] * 3, short_titles=titles)

    assert group.common_cause == "전력비 인상 원인"
    assert group.title == "전력비 상승"


@pytest.mark.parametrize("sheet_type", [SheetType.REVENUE, SheetType.OPEX])
@pytest.mark.parametrize("amount", [-1_500, 0, 7, 20_000])
def test_이익_영향_부호는_매출은_그대로_비용은_반전한다(sheet_type, amount):
    expected = amount if sheet_type is SheetType.REVENUE else -amount

    assert profit_impact_of(sheet_type, amount) == expected
    assert profit_impact_of(sheet_type, profit_impact_of(sheet_type, amount)) == amount  # 자기 역변환


# ---------- 다중 행 계정: 행별 가상 코드(`#row:`)를 출력에서 한 계정으로 합친다 ----------

ROW_SEP = "#row:"
ROW_PLANS = {"a": (200_000, 250_000), "b": (100_000, 105_000), "c": (50_000, 40_000)}  # 천원: (계획, 실적)


def _row_cell(tag, plan, actual):
    gap = actual - plan
    return MonthlyPnl(
        fiscal_year=2026, month=10, year_month=YM, value_type="ACTUAL", org_id="ORG_MKT", org_name=ORGS["ORG_MKT"],
        sheet_type="OPEX", account_code=f"OPEX_02{ROW_SEP}{tag}", account_name="마케팅비·판매수수료",
        base_amount=plan, curr_amount=actual, gap_amount=gap, gap_rate=gap_rate_of(plan, gap),
    )


def _row_doc(tag, event):
    plan, actual = ROW_PLANS[tag]
    return ExplanationDoc(doc_id=f"EXP_ROW_{tag}", text=f"{event} 때문에 차이가 났습니다(행 {tag}).", metadata=ExplanationMeta(
        org_id="ORG_MKT", org_name=ORGS["ORG_MKT"], account_code=f"OPEX_02{ROW_SEP}{tag}", sheet_type="OPEX",
        year_month=YM, gap_amount=actual - plan, tags=[],
    ))


def _row_client(events):
    tags = {"단말경쟁": ReasonTag.PROMOTION_MKT, "대리점수수료": ReasonTag.OUTSOURCING_FEE}
    names = sorted(tags)

    def tag_batch(prompt, model, system_prompt):
        items = []
        for item in json.loads(prompt):
            event = next(e for e in events if e in item["text"])
            items.append(TaggingResult(doc_id=item["doc_id"], evidence_quote="", normalized_cause=f"{event} 원인",
                                       primary_tag=tags[event], impact_nature=ImpactNature.ONE_OFF, needs_followup=False))
        return {"items": items}

    def embed_batch(texts):
        return [[1.0 if f"{event} 원인" in text else 0.0 for event in names] for text in texts]

    return LLMClient(use_mock=True, mock_structured=tag_batch, mock_embedder=embed_batch)


def _row_report(doc_events, plans=ROW_PLANS):
    cells = [_row_cell(tag, *plan) for tag, plan in plans.items()]
    docs = [_row_doc(tag, event) for tag, event in doc_events]
    return build_monthly_causes(cells, docs, _row_client({event for _, event in doc_events}), year_month=YM)


def test_같은_원인_묶음의_여러_행은_한_계정_연결로_합치고_가상_코드를_감춘다():
    report = _row_report([("a", "단말경쟁"), ("c", "단말경쟁")])

    assert len(report.causes) == 1
    (link,) = report.causes[0].links
    assert (link.account_code, link.profit_impact, link.plan_change) == ("OPEX_02", -40_000, 40_000)
    assert (link.cell_base_amount, link.cell_curr_amount) == (250_000, 290_000)
    assert link.doc_ids == ("EXP_ROW_a", "EXP_ROW_c")
    assert [(a.id, a.profit_impact) for a in report.accounts] == [("OPEX_02", -40_000)]
    assert ROW_SEP not in report.model_dump_json()


def test_행별_소명이_다른_묶음이면_행_갭_그대로_귀속하고_균등_분배하지_않는다():
    report = _row_report([("a", "단말경쟁"), ("c", "대리점수수료")])

    assert sorted(c.profit_impact for c in report.causes) == [-50_000, 10_000]
    assert sum(c.profit_impact for c in report.causes) + sum(u.profit_impact for u in report.unexplained) == (
        report.operating_profit.profit_impact
    )


def test_일부_행만_소명이_있으면_나머지_행은_계정_하나의_소명_없음으로_합친다():
    report = _row_report([("a", "단말경쟁")])

    assert [c.profit_impact for c in report.causes] == [-50_000]
    assert [(u.account_code, u.profit_impact) for u in report.unexplained] == [("OPEX_02", 5_000)]
    assert report.operating_profit.profit_impact == -45_000


@pytest.mark.parametrize("events", [[("a", "단말경쟁"), ("b", "단말경쟁")], [("a", "단말경쟁"), ("b", "대리점수수료")]])
def test_행_갭이_서로_상쇄되어_계정_합계가_0이어도_합계_검증을_통과한다(events):
    report = _row_report(events, plans={"a": (100_000, 200_000), "b": (100_000, 0)})

    assert report.operating_profit.profit_impact == 0
    assert sum(c.profit_impact for c in report.causes) == 0
    assert report.unexplained == ()
    assert ROW_SEP not in report.model_dump_json()
