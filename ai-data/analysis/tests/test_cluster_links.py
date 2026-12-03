"""원인 묶음 → 조직·계정 연결 금액(이익 영향) 검사."""
import json

from contracts import ExplanationDoc, ExplanationMeta, ImpactNature, ReasonTag, TaggingResult
from llm_client import LLMClient
from reason_tagger_cluster import cluster_reasons, run_tagging_and_clustering


def doc(doc_id, org_id, account_code, sheet_type, gap_amount):
    return ExplanationDoc(
        doc_id=doc_id, text="신규 단말 출시 경쟁으로 판매수수료가 늘었습니다.",
        metadata=ExplanationMeta(
            org_id=org_id, org_name=org_id, account_code=account_code, sheet_type=sheet_type,
            year_month="2026-10", gap_amount=gap_amount, tags=[],
        ),
    )


def tagging(doc_id, tag=ReasonTag.PROMOTION_MKT):
    nature = ImpactNature.TIMING if tag is ReasonTag.TIMING_DEFER else ImpactNature.ONE_OFF
    return TaggingResult(
        doc_id=doc_id, evidence_quote="", normalized_cause="신규 단말 출시 경쟁으로 판매비가 늘었습니다",
        primary_tag=tag, impact_nature=nature, needs_followup=False,
    )


def test_매출은_실적_빼기_계획_비용은_계획_빼기_실적으로_부호대로_더한다():
    docs = [doc("a", "ORG_MNO", "REV_02", "REVENUE", 18_000_000), doc("b", "ORG_MNO", "OPEX_01", "OPEX", 16_500_000)]

    group, = cluster_reasons(docs, [tagging("a"), tagging("b")], [[1, 0], [1, 0]])

    assert group.profit_impact == 1_500_000
    assert [(link.account_code, link.profit_impact, link.doc_ids) for link in group.links] == [
        ("OPEX_01", -16_500_000, ("b",)), ("REV_02", 18_000_000, ("a",)),
    ]
    assert group.total_abs_gap == 34_500_000  # 기존 리포트 R 값은 그대로


def test_한_묶음_안의_같은_칸_소명은_칸_금액을_한_번만_센다():
    docs = [doc("a", "ORG_MKT", "OPEX_02", "OPEX", 28_000_000), doc("b", "ORG_MKT", "OPEX_02", "OPEX", 28_000_000)]

    group, = cluster_reasons(docs, [tagging("a"), tagging("b")], [[1, 0], [1, 0]])

    assert group.profit_impact == -28_000_000
    assert [link.doc_ids for link in group.links] == [("a", "b")]


def test_여러_묶음이_같은_칸을_쓰면_칸_금액을_나누고_합계는_보존한다():
    docs = [doc("a", "ORG_MNO", "REV_01", "REVENUE", 9_000_001), doc("b", "ORG_MNO", "REV_01", "REVENUE", 9_000_001)]

    groups = cluster_reasons(docs, [tagging("a"), tagging("b", ReasonTag.SEASONAL_CALENDAR)], [[1, 0], [0, 1]])

    assert sorted(group.profit_impact for group in groups) == [4_500_000, 4_500_001]
    assert sum(group.profit_impact for group in groups) == 9_000_001


def test_원인_합계_조직_합계_계정_합계가_칸_차이_합계와_같다():
    docs = [
        doc("a", "ORG_MKT", "OPEX_02", "OPEX", 28_000_000),
        doc("b", "ORG_MNO", "REV_02", "REVENUE", 18_000_000),
        doc("c", "ORG_NW", "OPEX_04", "OPEX", 7_200_000),
        doc("d", "ORG_B2B", "OPEX_04", "OPEX", 2_400_000),
        doc("e", "ORG_MNO", "REV_01", "REVENUE", 9_000_000),
        doc("f", "ORG_MNO", "REV_01", "REVENUE", 9_000_000),
    ]
    tags = [tagging("a"), tagging("b"), tagging("c", ReasonTag.PLAN_ASSUMPTION),
            tagging("d", ReasonTag.PLAN_ASSUMPTION), tagging("e"), tagging("f", ReasonTag.SEASONAL_CALENDAR)]
    vectors = [[1, 0, 0], [1, 0, 0], [0, 1, 0], [0, 1, 0], [1, 0, 0], [0, 0, 1]]

    groups = cluster_reasons(docs, tags, vectors)

    links = [link for group in groups for link in group.links]
    by_org, by_account = {}, {}
    for link in links:
        by_org[link.org_id] = by_org.get(link.org_id, 0) + link.profit_impact
        by_account[link.account_code] = by_account.get(link.account_code, 0) + link.profit_impact
    expected = -28_000_000 + 18_000_000 - 7_200_000 - 2_400_000 + 9_000_000
    assert sum(group.profit_impact for group in groups) == expected
    assert sum(by_org.values()) == sum(by_account.values()) == expected


def test_임베딩_없이_태그_벡터로_묶고_임베딩_API를_부르지_않는다():
    docs = [doc("a", "ORG_MKT", "OPEX_02", "OPEX", 28_000_000), doc("b", "ORG_CS", "OPEX_06", "OPEX", 3_500_000),
            doc("c", "ORG_NW", "OPEX_03", "OPEX", 9_800_000)]
    results = {"a": tagging("a"), "b": tagging("b"), "c": tagging("c", ReasonTag.TIMING_DEFER)}
    temp_to_orig = {f"DOC_{index:02d}": d.doc_id for index, d in enumerate(docs, start=1)}

    def tag_batch(prompt, model, system_prompt):
        return {"items": [results[temp_to_orig[item["doc_id"]]].model_copy(update={"doc_id": item["doc_id"]})
                          for item in json.loads(prompt)]}

    def embed_batch(texts):
        raise AssertionError("임베딩 API를 부르면 안 됩니다")

    client = LLMClient(use_mock=True, mock_structured=tag_batch, mock_embedder=embed_batch)

    _, groups = run_tagging_and_clustering(docs, client, use_embeddings=False)

    assert sorted(group.doc_ids for group in groups) == [("a", "b"), ("c",)]
    assert client.usage_summary().calls == 1


def _shared_cell_groups(order):
    docs = {"a": doc("a", "ORG_MNO", "REV_01", "REVENUE", -9_000_001), "b": doc("b", "ORG_MNO", "REV_01", "REVENUE", -9_000_001)}
    tags = {"a": tagging("a"), "b": tagging("b", ReasonTag.SEASONAL_CALENDAR)}
    vectors = {"a": [1, 0], "b": [0, 1]}
    groups = cluster_reasons([docs[k] for k in order], [tags[k] for k in order], [vectors[k] for k in order])
    return {group.doc_ids: group.profit_impact for group in groups}


def test_음수_공유_칸은_대표_doc_id가_앞선_묶음이_큰_몫을_받고_입력_순서와_무관하다():
    assert _shared_cell_groups("ab") == _shared_cell_groups("ba") == {("a",): -4_500_001, ("b",): -4_500_000}


def test_태그_벡터를_쓸_때는_평균_중심화를_끈다(monkeypatch):
    import reason_tagger_cluster as module
    seen = {}

    def fake_cluster(docs, taggings, embeddings, **kwargs):
        seen.update(kwargs)
        return []

    monkeypatch.setattr(module, "cluster_reasons", fake_cluster)
    monkeypatch.setattr(module, "tag_explanations", lambda docs, client, **_: [tagging("a")])

    module.run_tagging_and_clustering([doc("a", "ORG_MKT", "OPEX_02", "OPEX", 1)], LLMClient(use_mock=True),
                                      use_embeddings=False, mean_center=True, distance_threshold=None)

    assert seen["mean_center"] is False


def test_연결_계약은_빈_소명_목록과_같은_칸_중복과_합계_불일치를_거부한다():
    import pytest
    from pydantic import ValidationError
    from contracts import ClusterLink

    base = dict(org_id="ORG_A", org_name="A", account_code="OPEX_01", sheet_type="OPEX", year_month="2026-10")
    with pytest.raises(ValidationError):
        ClusterLink(**base, profit_impact=-1, doc_ids=())
    group, = cluster_reasons([doc("a", "ORG_A", "OPEX_01", "OPEX", 1)], [tagging("a")], [[1, 0]])
    link = group.links[0]
    with pytest.raises(ValidationError):
        group.model_validate({**group.model_dump(), "links": [link.model_dump(), link.model_dump()], "profit_impact": -2})
    with pytest.raises(ValidationError):
        group.model_validate({**group.model_dump(), "profit_impact": 5})
