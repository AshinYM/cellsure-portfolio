import json
from decimal import Decimal

import pytest

from contracts import CellKey, ClusterScope, ExplanationDoc, ExplanationMeta, ImpactNature, ReasonTag, TaggingResult
from data_adapter import LocalJsonSource
from llm_client import LLMClient
from reason_tagger_cluster import cluster_reasons, run_tagging_and_clustering, tag_explanations
from vector_store import ReasonVectorStore


def make_doc(doc_id, org_id, gap_amount):
    return ExplanationDoc(
        doc_id=doc_id,
        text="추석 프로모션 지원 비용을 정산했습니다.",
        metadata=ExplanationMeta(
            org_id=org_id, org_name=org_id, account_code="OPEX_01", sheet_type="OPEX",
            year_month="2026-10", gap_amount=gap_amount, tags=[],
        ),
    )


def make_tagging(doc_id, cause="추석 연계 프로모션 집행에 따른 지원 비용을 정산했습니다.",
                 tag=ReasonTag.PROMOTION_MKT, nature=ImpactNature.ONE_OFF):
    return TaggingResult(
        doc_id=doc_id, evidence_quote="", normalized_cause=cause, primary_tag=tag,
        impact_nature=nature, needs_followup=False,
    )


def test_합성_소명_열_건에서_전사_공통_이슈_한_그룹을_찾는다(tmp_path):
    docs = LocalJsonSource().explanations()
    common_docs = [doc for doc in docs if "#추석프로모션" in doc.metadata.tags]
    other_docs = [doc for doc in docs if doc not in common_docs]
    results = {doc.doc_id: make_tagging(doc.doc_id) for doc in common_docs}
    for doc, (tag, cause) in zip(other_docs, [
        (ReasonTag.SALES_PERFORMANCE, "신규 요금제 가입 고객이 늘면서 서비스 매출이 증가했습니다."),
        (ReasonTag.PROMOTION_MKT, "요금제 출시를 알리는 별도 광고 캠페인을 집행했습니다."),
        (ReasonTag.OVERHEAD_ADMIN, "사무 공간 이전에 따라 이삿짐 운반 비용이 발생했습니다."),
        (ReasonTag.TIMING_DEFER, "거래처 납품 일정이 다음 달로 밀리며 매출 인식이 늦어졌습니다."),
        (ReasonTag.HEADCOUNT_LABOR, "정기 성과급의 일부를 지급 예정 시점보다 먼저 지급했습니다."),
        (ReasonTag.SALES_PERFORMANCE, "고객사가 맡긴 위탁 운영 물량이 증가해 매출이 늘었습니다."),
        (ReasonTag.HEADCOUNT_LABOR, "신규 인력의 입사 시점이 앞당겨져 인건비가 증가했습니다."),
    ], strict=True):
        nature = ImpactNature.TIMING if tag is ReasonTag.TIMING_DEFER else ImpactNature.ONE_OFF
        results[doc.doc_id] = make_tagging(doc.doc_id, cause, tag, nature)

    temp_to_orig = {f"DOC_{index:02d}": doc.doc_id for index, doc in enumerate(docs, start=1)}

    def tag_batch(prompt, model, system_prompt):
        return {
            "items": [
                results[temp_to_orig[item["doc_id"]]].model_copy(update={"doc_id": item["doc_id"]})
                for item in reversed(json.loads(prompt))
            ]
        }

    def embed_batch(texts):
        assert len(texts) == 10
        cause_indices = {tag.normalized_cause: index for index, tag in enumerate(
            [results[common_docs[0].doc_id], *(results[doc.doc_id] for doc in other_docs)],
        )}
        return [[float(index == cause_indices[text]) for index in range(8)] for text in texts]

    client = LLMClient(use_mock=True, mock_structured=tag_batch, mock_embedder=embed_batch)
    store = ReasonVectorStore(persist_dir=tmp_path)

    taggings, groups = run_tagging_and_clustering(docs, client, vector_store=store)

    assert taggings == [results[doc.doc_id] for doc in docs]
    assert store.count() == 10
    assert client.usage_summary().calls == 2
    assert [group.cluster_id for group in groups] == [f"CL_{index:02d}" for index in range(1, 9)]
    common, *local = groups
    assert common.scope is ClusterScope.ENTERPRISE_COMMON
    assert set(common.org_ids) == {"ORG_MKT", "ORG_SALES", "ORG_OPS"}
    assert common.doc_ids == tuple(sorted(doc.doc_id for doc in common_docs))
    assert common.total_abs_gap == 750_000
    assert common.max_org_gap_share == Decimal("0.6667")
    assert all(group.scope is ClusterScope.LOCAL_ISSUE for group in local)
    assert {group.doc_ids[0] for group in local} == {doc.doc_id for doc in other_docs}
    assert [group.total_abs_gap for group in local] == sorted(
        (abs(doc.metadata.gap_amount) for doc in other_docs), reverse=True,
    )


@pytest.mark.parametrize(("first", "second", "share", "scope"), [
    (760_000, -240_000, "0.7600", ClusterScope.LOCAL_ISSUE),
    (750_000, -250_000, "0.7500", ClusterScope.ENTERPRISE_COMMON),
    (0, 0, "1.0000", ClusterScope.LOCAL_ISSUE),
])
def test_최대_조직_비중_75퍼센트_경계(first, second, share, scope):
    docs = [make_doc("a", "ORG_A", first), make_doc("b", "ORG_B", second)]

    group, = cluster_reasons(docs, [make_tagging("a"), make_tagging("b")], [[1, 0], [1, 0]])

    assert group.scope is scope
    assert group.max_org_gap_share == Decimal(share)


def test_같은_셀을_가리키는_소명_금액을_한_번만_합산한다():
    docs = [make_doc("a", "ORG_A", -400_000), make_doc("b", "ORG_A", -400_000)]

    group, = cluster_reasons(docs, [make_tagging("a"), make_tagging("b")], [[1, 0], [1, 0]])

    assert group.scope is ClusterScope.LOCAL_ISSUE
    assert group.doc_ids == ("a", "b")
    assert group.total_abs_gap == 400_000
    assert group.cell_keys == (CellKey(org_id="ORG_A", account_code="OPEX_01", year_month="2026-10"),)


def test_한_사업부에_속한_두_팀은_한_조직으로_본다():
    docs = [make_doc("a", "TEAM_1", 500_000), make_doc("b", "TEAM_2", 500_000)]

    group, = cluster_reasons(
        docs, [make_tagging("a"), make_tagging("b")], [[1, 0], [1, 0]],
        org_parent_map={"TEAM_1": "DIV_A", "TEAM_2": "DIV_A"},
    )

    assert group.org_ids == ("DIV_A",)
    assert group.scope is ClusterScope.LOCAL_ISSUE
    assert group.max_org_gap_share == Decimal("1.0000")
    assert len(group.cell_keys) == 2


@pytest.mark.parametrize("returned_ids", [("DOC_01",), ("DOC_01", "DOC_01"), ("DOC_01", "wrong"), ("a", "b")])
def test_태깅_배치_doc_id의_누락_중복_불일치를_거부한다(returned_ids):
    def tag_batch(prompt, model, system_prompt):
        return {"items": [make_tagging(doc_id) for doc_id in returned_ids]}

    client = LLMClient(use_mock=True, mock_structured=tag_batch)
    with pytest.raises(ValueError, match="doc_id"):
        tag_explanations([make_doc("a", "ORG_A", 10), make_doc("b", "ORG_B", 10)], client)


def test_태깅을_여러_배치로_나눠도_입력_순서를_유지한다():
    batches = []

    def tag_batch(prompt, model, system_prompt):
        ids = [item["doc_id"] for item in json.loads(prompt)]
        batches.append(ids)
        return {"items": [make_tagging(doc_id) for doc_id in reversed(ids)]}

    docs = [make_doc(doc_id, "ORG_A", 10) for doc_id in ("b", "a", "c")]
    client = LLMClient(use_mock=True, mock_structured=tag_batch)

    assert [tagging.doc_id for tagging in tag_explanations(docs, client, batch_size=2)] == ["b", "a", "c"]
    assert batches == [["DOC_01", "DOC_02"], ["DOC_03"]]


def test_태깅_프롬프트에_시트_구분만_넣고_계정_코드와_금액과_원본_doc_id는_넣지_않는다():
    prompts = []

    def tag_batch(prompt, model, system_prompt):
        prompts.append(prompt)
        return {"items": [make_tagging(item["doc_id"]) for item in json.loads(prompt)]}

    revenue = ExplanationDoc(
        doc_id="EXP_202610_ORG_SALES_REV_09", text="신규 요금제 가입이 늘었습니다.",
        metadata=ExplanationMeta(
            org_id="ORG_SALES", org_name="영업본부", account_code="REV_09", sheet_type="REVENUE",
            year_month="2026-10", gap_amount=987_654, tags=[],
        ),
    )
    docs = [make_doc("EXP_202610_ORG_A_OPEX_01", "ORG_A", -123_456), revenue]
    client = LLMClient(use_mock=True, mock_structured=tag_batch)

    taggings = tag_explanations(docs, client)

    prompt, = prompts
    items = {item["doc_id"]: item for item in json.loads(prompt)}
    assert set(items) == {"DOC_01", "DOC_02"}
    assert set(items["DOC_01"]) == {"doc_id", "text", "org_name", "sheet_type"}
    assert items["DOC_01"]["sheet_type"] == "OPEX"
    assert items["DOC_02"]["sheet_type"] == "REVENUE"
    assert [t.doc_id for t in taggings] == ["EXP_202610_ORG_A_OPEX_01", "EXP_202610_ORG_SALES_REV_09"]
    assert "EXP_202610_ORG_A_OPEX_01" not in prompt and "EXP_202610_ORG_SALES_REV_09" not in prompt
    assert "account_code" not in prompt and "OPEX_01" not in prompt and "REV_09" not in prompt
    assert "gap_amount" not in prompt
    assert "987654" not in prompt and "123456" not in prompt


def test_빈_입력은_임베딩과_태깅을_호출하지_않는다():
    client = LLMClient(use_mock=True)

    assert tag_explanations([], client) == []
    assert cluster_reasons([], [], []) == []
    assert run_tagging_and_clustering([], client) == ([], [])
    assert client.usage_summary().calls == 0


def test_단건은_단일_조직_이슈다():
    group, = cluster_reasons([make_doc("a", "ORG_A", -42)], [make_tagging("a")], [[0, 0]])

    assert group.scope is ClusterScope.LOCAL_ISSUE
    assert group.cluster_id == "CL_01"
    assert group.total_abs_gap == 42


def test_영벡터에_코사인_군집을_시도하지_않고_결과를_안정적으로_정렬한다():
    docs = [make_doc("b", "ORG_B", 10), make_doc("a", "ORG_A", 10)]

    groups = cluster_reasons(docs, [make_tagging("b"), make_tagging("a")], [[0, 0], [1, 0]])

    assert [group.doc_ids for group in groups] == [("a",), ("b",)]


def test_군집_대표는_빈도와_갭_절댓값_순으로_고른다():
    docs = [make_doc("a", "ORG_A", 100), make_doc("b", "ORG_B", 10), make_doc("c", "ORG_C", 11)]
    taggings = [
        make_tagging("a", "가장 큰 문서의 원인", ReasonTag.OVERHEAD_ADMIN),
        make_tagging("b", "갭이 작은 문서의 원인"),
        make_tagging("c", "갭이 조금 더 큰 문서의 원인"),
    ]

    group, = cluster_reasons(docs, taggings, [[1, 0], [1, 0], [1, 0]])

    assert group.primary_tag is ReasonTag.PROMOTION_MKT
    assert group.impact_nature is ImpactNature.ONE_OFF
    assert group.common_cause == "가장 큰 문서의 원인"


def test_군집_입력의_길이와_doc_id를_검증한다():
    doc = make_doc("a", "ORG_A", 10)

    with pytest.raises(ValueError, match="길이"):
        cluster_reasons([doc], [make_tagging("a")], [])
    with pytest.raises(ValueError, match="doc_id"):
        cluster_reasons([doc], [make_tagging("b")], [[1, 0]])


def test_OTHER_태그는_임베딩이_같아도_군집화에서_제외되어_단독_국소_이슈가_된다():
    docs = [make_doc("a", "ORG_A", 500_000), make_doc("b", "ORG_B", 500_000)]
    taggings = [
        TaggingResult(
            doc_id="a", evidence_quote="기타 사유", normalized_cause="분류 외 신종 원인",
            primary_tag=ReasonTag.OTHER, impact_nature=ImpactNature.UNKNOWN, needs_followup=False,
        ),
        TaggingResult(
            doc_id="b", evidence_quote="기타 사유", normalized_cause="분류 외 신종 원인",
            primary_tag=ReasonTag.OTHER, impact_nature=ImpactNature.UNKNOWN, needs_followup=False,
        ),
    ]
    groups = cluster_reasons(docs, taggings, [[1, 0], [1, 0]], distance_threshold=0.9)

    assert len(groups) == 2
    assert all(group.scope is ClusterScope.LOCAL_ISSUE for group in groups)
    assert [group.doc_ids for group in groups] == [("a",), ("b",)]


def test_needs_followup_문서는_태그가_같아도_군집화에서_제외되어_단독_국소_이슈가_된다():
    docs = [make_doc("a", "ORG_A", 500_000), make_doc("b", "ORG_B", 500_000)]
    taggings = [
        TaggingResult(
            doc_id="a", evidence_quote="확인 중", normalized_cause="원인 근거 부족",
            primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=ImpactNature.UNKNOWN,
            needs_followup=True, followup_reason="구체적 프로모션 내역 누락",
        ),
        TaggingResult(
            doc_id="b", evidence_quote="확인 중", normalized_cause="원인 근거 부족",
            primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=ImpactNature.UNKNOWN,
            needs_followup=True, followup_reason="구체적 프로모션 내역 누락",
        ),
    ]
    groups = cluster_reasons(docs, taggings, [[1, 0], [1, 0]], distance_threshold=0.9)

    assert len(groups) == 2
    assert all(group.scope is ClusterScope.LOCAL_ISSUE for group in groups)
    assert [group.doc_ids for group in groups] == [("a",), ("b",)]


def test_mean_center_false_옵션은_원공간_코사인_거리로_군집화한다():
    docs = [
        make_doc("a", "ORG_A", 300_000),
        make_doc("b", "ORG_B", 300_000),
        make_doc("c", "ORG_C", 300_000),
    ]
    taggings = [make_tagging("a"), make_tagging("b"), make_tagging("c")]
    # 원공간 코사인 유사도가 모두 0.99 이상이지만 평균 중심화 시 방향이 벌어지는 3벡터
    embeddings = [[1.0, 0.0], [0.99, 0.14], [0.99, -0.14]]

    groups = cluster_reasons(docs, taggings, embeddings, distance_threshold=0.05, mean_center=False)
    assert len(groups) == 1
    assert groups[0].scope is ClusterScope.ENTERPRISE_COMMON
    assert groups[0].doc_ids == ("a", "b", "c")


def test_운영_임베딩_텍스트와_클러스터링_기본값이_안C_평가_구성과_같다():
    import inspect
    from eval_p1_models import V2C_CANDIDATES, build_v2c_embed_text
    from vector_store import build_embed_text

    doc = make_doc("a", "ORG_A", 300_000)
    tag = make_tagging("a")
    assert build_embed_text(doc, tag) == build_v2c_embed_text(tag, "cause_only")

    raw_d045 = next(c for c in V2C_CANDIDATES if c.name == "raw_d045")
    sig = inspect.signature(cluster_reasons)
    assert sig.parameters["mean_center"].default is raw_d045.mean_center is False
    assert sig.parameters["distance_threshold"].default == raw_d045.distance_threshold == 0.45
