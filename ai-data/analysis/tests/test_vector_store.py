import json
import subprocess
import sys
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings

from contracts import ApprovalStatus, ExplanationDoc, ExplanationMeta, ImpactNature, ReasonTag, SheetType, TaggingResult
from vector_store import (
    APPROVAL_LABELS,
    ReasonVectorStore,
    approval_status_label,
    build_embed_text,
    build_source_citation,
    decode_raw_tags,
    format_source_citation,
    to_yyyymm_int,
)


@pytest.fixture
def store(tmp_path):
    return ReasonVectorStore(persist_dir=tmp_path)


def reason(doc_id, *, month="2026-10", org="ORG_A", account="ACCOUNT_01", sheet=SheetType.OPEX, tags=(),
           nature=ImpactNature.RECURRING, approval_status=ApprovalStatus.APPROVED):
    doc = ExplanationDoc(
        doc_id=doc_id,
        text="프로모션 집행이 늘어났습니다.",
        metadata=ExplanationMeta(
            org_id=org, org_name=org, account_code=account, sheet_type=sheet,
            year_month=month, gap_amount=-2000, tags=list(tags),
            approval_status=approval_status,
        ),
    )
    tagging = TaggingResult(
        doc_id=doc_id, evidence_quote=doc.text, normalized_cause="프로모션 집행 증가",
        primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=nature, needs_followup=False,
    )
    return doc, tagging


@pytest.mark.parametrize("sheet", [SheetType.OPEX, SheetType.REVENUE])
def test_임베딩_입력은_프리픽스_없이_순수_원인구만_쓴다(sheet):
    doc, tagging = reason("reason-1", sheet=sheet)

    assert build_embed_text(doc, tagging) == "프로모션 집행 증가"


def test_저장_프로세스가_종료돼도_문서_벡터와_메타데이터_9개가_유지된다(tmp_path):
    doc, tagging = reason("reason-1", tags=("#캠페인", "#집행"))
    revenue, revenue_tag = reason("reason-2", sheet=SheetType.REVENUE)
    payload = json.dumps({
        "docs": [doc.model_dump(mode="json"), revenue.model_dump(mode="json")],
        "taggings": [tagging.model_dump(mode="json"), revenue_tag.model_dump(mode="json")],
    })
    writer = """
import json
import sys

sys.path.insert(0, sys.argv[1])
from contracts import ExplanationDoc, TaggingResult
from vector_store import ReasonVectorStore

payload = json.load(sys.stdin)
docs = [ExplanationDoc.model_validate(item) for item in payload["docs"]]
taggings = [TaggingResult.model_validate(item) for item in payload["taggings"]]
store = ReasonVectorStore(persist_dir=sys.argv[2])
assert store.upsert(docs, taggings, [[1, 0], [0, 1]]) == 2
assert store.upsert(docs[:1], taggings[:1], [[2, 0]]) == 1
"""

    subprocess.run(
        [sys.executable, "-c", writer, str(Path(__file__).resolve().parents[1]), str(tmp_path)],
        input=payload, text=True, cwd=tmp_path, check=True, timeout=30,
    )

    assert (tmp_path / "chroma.sqlite3").is_file()
    reopened = ReasonVectorStore(persist_dir=tmp_path)
    assert reopened.count() == 2

    client = chromadb.PersistentClient(path=tmp_path, settings=Settings(_env_file=None, anonymized_telemetry=False))
    collection = client.get_collection(client.list_collections()[0].name, embedding_function=None)
    stored = collection.get(ids=[doc.doc_id], include=["metadatas"])
    assert type(stored["metadatas"][0]["gap_amount"]) is int
    assert type(stored["metadatas"][0]["yyyymm_int"]) is int
    assert stored["metadatas"][0] == {
        "org_id": "ORG_A", "org_name": "ORG_A", "account_code": "ACCOUNT_01",
        "sheet_type": "OPEX", "year_month": "2026-10", "gap_amount": -2000,
        "raw_tags": "#캠페인,#집행", "primary_tag": "#마케팅_프로모션", "impact_nature": "구조적_경상",
        "approval_status": "APPROVED", "yyyymm_int": 202610,
    }

    rows = {row["id"]: row for row in reopened.get_by_year_month("2026-10")}
    assert rows[doc.doc_id]["document"] == doc.text
    assert rows[doc.doc_id]["embedding"] == [2, 0]
    assert rows[doc.doc_id]["metadata"]["raw_tags"] == ["#캠페인", "#집행"]
    assert rows[revenue.doc_id]["metadata"]["sheet_type"] == "REVENUE"
    assert rows[revenue.doc_id]["metadata"]["raw_tags"] == []
    assert decode_raw_tags("") == []


def test_쉼표가_든_태그는_배치_저장_전에_거부한다(store):
    valid, valid_tag = reason("valid")
    invalid, invalid_tag = reason("invalid", tags=("#프로모션,연장",))

    with pytest.raises(ValueError, match="쉼표"):
        store.upsert([valid, invalid], [valid_tag, invalid_tag], [[1, 0], [0, 1]])

    assert store.count() == 0


@pytest.fixture
def populated_store(store):
    docs, taggings = zip(
        reason("oct-opex-a"),
        reason("oct-opex-b", org="ORG_B"),
        reason("oct-revenue-a", sheet=SheetType.REVENUE, nature=ImpactNature.ONE_OFF),
        reason("sep-opex-a", month="2026-09", nature=ImpactNature.ONE_OFF),
    )
    store.upsert(docs, taggings, [[10, 0], [1, 1], [0, 1], [-1, 0]])
    return store


def test_연월에_조직과_시트_필터를_조합한다(populated_store):
    def ids(**filters):
        return {row["id"] for row in populated_store.get_by_year_month("2026-10", **filters)}

    assert ids() == {"oct-opex-a", "oct-opex-b", "oct-revenue-a"}
    assert ids(org_id="ORG_A") == {"oct-opex-a", "oct-revenue-a"}
    assert ids(sheet_type=SheetType.OPEX) == {"oct-opex-a", "oct-opex-b"}
    assert ids(org_id="ORG_A", sheet_type=SheetType.OPEX) == {"oct-opex-a"}
    assert ids(org_id="UNKNOWN") == set()


def test_코사인_거리순으로_정렬하고_검색_필터를_적용한다(populated_store):
    rows = populated_store.query_similar([1, 0], top_k=3)

    assert [row["id"] for row in rows] == ["oct-opex-a", "oct-opex-b", "oct-revenue-a"]
    assert [row["distance"] for row in rows] == pytest.approx([0, 1 - 2 ** -0.5, 1])
    assert [row["similarity"] for row in rows] == pytest.approx([1, 2 ** -0.5, 0])

    where = {"$and": [{"impact_nature": ImpactNature.ONE_OFF.value}, {"year_month": "2026-10"}]}
    matches = populated_store.query_similar([1, 0], where=where)
    assert [row["id"] for row in matches] == ["oct-revenue-a"]
    assert populated_store.query_similar([1, 0], where={"year_month": "2026-08"}) == []


@pytest.mark.parametrize("missing", ["docs", "taggings", "embeddings"])
def test_입력_길이_불일치를_거부한다(store, missing):
    doc, tagging = reason("reason-1")
    inputs = {"docs": [doc], "taggings": [tagging], "embeddings": [[1, 0]]}
    inputs[missing] = []

    with pytest.raises(ValueError, match="길이"):
        store.upsert(**inputs)


def test_문서와_태깅의_id_불일치를_거부한다(store):
    doc, _ = reason("reason-1")
    _, tagging = reason("reason-2")

    with pytest.raises(ValueError, match="doc_id"):
        store.upsert([doc], [tagging], [[1, 0]])


def test_빈_입력과_빈_컬렉션(store):
    assert store.upsert([], [], []) == 0
    assert store.count() == 0
    assert store.get_by_year_month("2026-10") == []
    assert store.query_similar([1, 0]) == []


def test_환경변수로_저장_경로를_설정한다(tmp_path, monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path))

    assert ReasonVectorStore().count() == 0
    assert (tmp_path / "chroma.sqlite3").is_file()


# ---------- 4.6.2 승인 상태 필터 · 열람 범위(Fail-Closed) · 출처 각주 (Q-T3 안 A) ----------


@pytest.fixture
def approval_store(store):
    docs, taggings = zip(
        reason("doc-approved-a", month="2026-10", org="ORG_A", account="OPEX_01"),
        reason("doc-unapproved-a", month="2026-10", org="ORG_A", account="OPEX_02",
               approval_status=ApprovalStatus.UNAPPROVED),
        reason("doc-rejected-a", month="2026-10", org="ORG_A", account="OPEX_03",
               approval_status=ApprovalStatus.REJECTED),
        reason("doc-approved-b", month="2026-10", org="ORG_B", account="OPEX_01"),
        reason("doc-sep-a", month="2026-09", org="ORG_A", account="OPEX_01"),
        reason("doc-jul-unapproved-a", month="2026-07", org="ORG_A", account="OPEX_01",
               approval_status=ApprovalStatus.UNAPPROVED),
        reason("doc-jun-a", month="2026-06", org="ORG_A", account="OPEX_01"),
    )
    embeddings = [[1, 0], [0.99, 0.1], [0.98, 0.2], [0.95, 0.3], [0.9, 0.4], [0.85, 0.5], [0.8, 0.6]]
    store.upsert(docs, taggings, embeddings)
    return store


def test_기본_조회는_승인본만_반환하고_미승인_반려본은_숨긴다(approval_store):
    ym_rows = approval_store.get_by_year_month("2026-10")
    sim_rows = approval_store.query_similar([1, 0], top_k=10)
    bypass_rows = approval_store.query_similar([1, 0], top_k=10, where={"approval_status": "REJECTED"})

    assert {r["id"] for r in ym_rows} == {"doc-approved-a", "doc-approved-b"}
    assert {r["id"] for r in sim_rows} == {"doc-approved-a", "doc-approved-b", "doc-sep-a", "doc-jun-a"}
    assert bypass_rows == []
    assert all(r["approval_label"] == "" for r in ym_rows)


def test_미승인_반려본_조회는_허용_사유가_있을_때만_열리고_라벨이_붙는다(approval_store):
    with pytest.raises(ValueError, match="사유"):
        approval_store.get_by_year_month("2026-10", include_unapproved=True)
    with pytest.raises(ValueError, match="사유"):
        approval_store.query_similar([1, 0], include_unapproved=True)
    with pytest.raises(ValueError, match="사유"):
        approval_store.get_by_year_month("2026-10", include_unapproved=True, unapproved_reason="FREE_BROWSE")

    rows = {
        r["id"]: r
        for r in approval_store.get_by_year_month(
            "2026-10", org_id="ORG_A", include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION",
        )
    }
    assert set(rows) == {"doc-approved-a", "doc-unapproved-a", "doc-rejected-a"}
    assert rows["doc-approved-a"]["approval_label"] == ""
    assert rows["doc-unapproved-a"]["approval_label"] == "[미승인]"
    assert rows["doc-rejected-a"]["approval_label"] == "[반려]"

    sim_rows = {
        r["id"]: r
        for r in approval_store.query_similar(
            [1, 0], top_k=10, where={"year_month": "2026-10"},
            include_unapproved=True, unapproved_reason="VERSION_COMPARISON",
        )
    }
    assert {"doc-unapproved-a", "doc-rejected-a"} <= set(sim_rows)
    assert sim_rows["doc-unapproved-a"]["approval_label"] == "[미승인]"
    assert sim_rows["doc-rejected-a"]["approval_label"] == "[반려]"


def test_열람_권한_조직_범위를_벗어나면_Fail_Closed로_빈_결과를_반환한다(approval_store):
    assert {r["id"] for r in approval_store.get_by_year_month("2026-10", allowed_org_ids={"ORG_A"})} == {
        "doc-approved-a",
    }
    assert approval_store.get_by_year_month("2026-10", org_id="ORG_B", allowed_org_ids={"ORG_A"}) == []
    assert approval_store.get_by_year_month("2026-10", allowed_org_ids=set()) == []
    assert approval_store.query_similar([1, 0], top_k=10, allowed_org_ids=set()) == []
    assert approval_store.query_similar(
        [1, 0], top_k=10, where={"org_id": "ORG_B"}, allowed_org_ids={"ORG_A"},
    ) == []
    assert {r["id"] for r in approval_store.query_similar([1, 0], top_k=10, allowed_org_ids={"ORG_B"})} == {
        "doc-approved-b",
    }


def test_정수_연월_범위_조회는_승인_필터와_조직_권한을_함께_적용한다(approval_store):
    assert to_yyyymm_int("2026-10") == 202610
    with pytest.raises(ValueError, match="연월"):
        to_yyyymm_int("2026-13")
    with pytest.raises(ValueError, match="시작"):
        approval_store.get_by_month_range("2026-10", "2026-09")

    approved_only = approval_store.get_by_month_range("2026-07", "2026-09", allowed_org_ids={"ORG_A"})
    assert {r["id"] for r in approved_only} == {"doc-sep-a"}

    with_unapproved = approval_store.get_by_month_range(
        "2026-07", "2026-09",
        org_id="ORG_A", account_code="OPEX_01", allowed_org_ids={"ORG_A"},
        include_unapproved=True, unapproved_reason="VERSION_COMPARISON",
    )
    assert {r["id"] for r in with_unapproved} == {"doc-sep-a", "doc-jul-unapproved-a"}
    assert approval_store.get_by_month_range("2026-07", "2026-09", org_id="ORG_B", allowed_org_ids={"ORG_A"}) == []


def test_출처_각주는_표준_필드와_승인_상태_라벨을_일관되게_포함한다(approval_store):
    assert approval_status_label(ApprovalStatus.APPROVED) == ""
    assert approval_status_label(ApprovalStatus.UNAPPROVED) == "[미승인]"
    assert approval_status_label(ApprovalStatus.REJECTED) == "[반려]"

    rows = {
        r["id"]: r
        for r in approval_store.get_by_year_month(
            "2026-10", org_id="ORG_A", include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION",
        )
    }
    approved_cit = build_source_citation(rows["doc-approved-a"])
    assert approved_cit["doc_id"] == "doc-approved-a"
    assert approved_cit["org_name"] == "ORG_A"
    assert approved_cit["account_code"] == "OPEX_01"
    assert approved_cit["year_month"] == "2026-10"
    assert approved_cit["approval_status"] == "APPROVED"
    assert approved_cit["status_label"] == ""
    assert not rows["doc-approved-a"]["citation"].startswith("[미승인]")
    assert not rows["doc-approved-a"]["citation"].startswith("[반려]")

    unapproved_cit = format_source_citation(rows["doc-unapproved-a"], evidence_quote="핵심 근거 문구")
    assert unapproved_cit.startswith("[미승인] ")
    assert "doc-unapproved-a" in unapproved_cit and "OPEX_02" in unapproved_cit and "핵심 근거 문구" in unapproved_cit
    assert rows["doc-rejected-a"]["citation"].startswith("[반려] ")


def test_내부_where_빌더는_긍정_화이트리스트만_쓰고_부정_연산자를_생성하지_않는다():
    from vector_store import _build_where

    where_default = _build_where([{"year_month": "2026-10"}], include_unapproved=False, unapproved_reason="NONE")
    where_all = _build_where(
        [{"org_id": {"$in": ["ORG_A"]}}], include_unapproved=True, unapproved_reason="VERSION_COMPARISON",
    )
    dumped = json.dumps([where_default, where_all])
    assert "$ne" not in dumped and "$nin" not in dumped
    assert "$in" in dumped


def test_공용_13개월_합성_소명_52건으로_승인본_미승인_반려_필터를_통합_검증한다(store):
    from data_adapter import LocalJsonSource

    history_dir = Path(__file__).resolve().parent.parent / "mock_data" / "history_13m"
    docs = LocalJsonSource(history_dir).explanations()
    taggings = [
        TaggingResult(
            doc_id=d.doc_id, evidence_quote=d.text, normalized_cause=d.text,
            primary_tag=ReasonTag.OTHER, impact_nature=ImpactNature.UNKNOWN, needs_followup=False,
        )
        for d in docs
    ]
    assert store.upsert(docs, taggings, [[1.0, 0.0]] * len(docs)) == 52

    approved = store.get_by_month_range("2025-10", "2026-10")
    all_rows = store.get_by_month_range(
        "2025-10", "2026-10", include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION",
    )
    ops_only = store.get_by_month_range("2025-10", "2026-10", allowed_org_ids={"ORG_OPS"})

    assert len(approved) == 48
    assert len(all_rows) == 52
    assert sum(1 for r in all_rows if r["approval_label"] == "[미승인]") == 2
    assert sum(1 for r in all_rows if r["approval_label"] == "[반려]") == 2
    assert ops_only and all(r["metadata"]["org_id"] == "ORG_OPS" for r in ops_only)
    assert all(r["metadata"]["approval_status"] == "APPROVED" for r in ops_only)


# ---------- 4.6.2 보강: Fail-Closed 기본값 · 구 메타데이터 · 입력 검증 · 실제 where 검사 ----------


class _SpyCollection:
    """Chroma 컬렉션으로 실제 넘어가는 `where`를 기록하면서 그대로 위임한다."""

    def __init__(self, inner):
        self._inner = inner
        self.wheres = []

    def get(self, **kwargs):
        self.wheres.append(kwargs["where"])
        return self._inner.get(**kwargs)

    def query(self, **kwargs):
        self.wheres.append(kwargs["where"])
        return self._inner.query(**kwargs)


def test_승인_상태가_없는_레코드는_미승인으로_보고_라벨을_붙인다():
    record = {
        "id": "x", "document": "근거 문구",
        "metadata": {"org_name": "ORG_A", "account_code": "OPEX_01", "year_month": "2026-10"},
    }

    citation = build_source_citation(record)

    assert citation["approval_status"] == "UNAPPROVED"
    assert citation["status_label"] == "[미승인]"
    assert citation["formatted"] == "[미승인] [x | ORG_A | OPEX_01 | 2026-10] 근거 문구"


def test_조회_결과_변환도_승인_상태가_없으면_미승인_라벨을_붙인다():
    from vector_store import _format_record

    metadata = {"org_name": "ORG_A", "account_code": "OPEX_01", "year_month": "2026-10", "raw_tags": ""}

    record = _format_record("x", "근거 문구", metadata, extra={})

    assert record["approval_label"] == "[미승인]"
    assert record["citation"].startswith("[미승인] ")


def test_승인_라벨표는_바꿀_수_없다():
    with pytest.raises(TypeError):
        APPROVAL_LABELS[ApprovalStatus.APPROVED] = "[승인]"


def test_구_메타데이터_레코드는_재색인하기_전까지_어떤_조회에도_나오지_않는다(approval_store):
    legacy_meta = {
        "org_id": "ORG_A", "org_name": "ORG_A", "account_code": "OPEX_01", "sheet_type": "OPEX",
        "year_month": "2026-10", "gap_amount": -2000, "raw_tags": "",
        "primary_tag": ReasonTag.PROMOTION_MKT.value, "impact_nature": ImpactNature.RECURRING.value,
    }
    approval_store._collection.upsert(
        ids=["legacy-1"], documents=["구 레코드"], embeddings=[[1, 0]], metadatas=[legacy_meta],
    )
    open_kw = {"include_unapproved": True, "unapproved_reason": "VERSION_COMPARISON"}

    def legacy_visible():
        results = [
            approval_store.get_by_year_month("2026-10"),
            approval_store.get_by_year_month("2026-10", **open_kw),
            approval_store.get_by_month_range("2026-10", "2026-10", **open_kw),
            approval_store.query_similar([1, 0], top_k=20, **open_kw),
        ]
        return [any(row["id"] == "legacy-1" for row in rows) for rows in results]

    assert legacy_visible() == [False, False, False, False]

    doc, tagging = reason("legacy-1", month="2026-10", org="ORG_A", account="OPEX_01")
    approval_store.upsert([doc], [tagging], [[1, 0]])

    assert legacy_visible() == [True, True, True, True]


def test_잘못된_연월과_문자열_허용_조직은_조회하기_전에_거부한다(approval_store):
    with pytest.raises(ValueError, match="연월"):
        approval_store.get_by_year_month("abc")
    with pytest.raises(ValueError, match="연월"):
        approval_store.get_by_month_range("2026-1", "2026-10")

    calls = (
        lambda: approval_store.get_by_year_month("2026-10", allowed_org_ids="ORG_A"),
        lambda: approval_store.get_by_month_range("2026-09", "2026-10", allowed_org_ids="ORG_A"),
        lambda: approval_store.query_similar([1, 0], allowed_org_ids="ORG_A"),
    )
    for call in calls:
        with pytest.raises(TypeError, match="컬렉션"):
            call()


def test_실제_Chroma로_넘어가는_where도_긍정_화이트리스트만_쓰고_승인_조건을_항상_포함한다(approval_store):
    spy = _SpyCollection(approval_store._collection)
    approval_store._collection = spy
    open_kw = {"include_unapproved": True, "unapproved_reason": "VERSION_COMPARISON"}

    approval_store.get_by_year_month("2026-10", org_id="ORG_A", sheet_type=SheetType.OPEX)
    approval_store.get_by_year_month("2026-10", allowed_org_ids={"ORG_A"}, **open_kw)
    approval_store.get_by_month_range("2026-07", "2026-10", account_code="OPEX_01", allowed_org_ids={"ORG_A"})
    approval_store.query_similar(
        [1, 0], where={"year_month": "2026-10"}, allowed_org_ids={"ORG_A", "ORG_B"}, **open_kw,
    )

    dumped = [json.dumps(where) for where in spy.wheres]
    assert len(dumped) == 4
    assert all("$ne" not in text and "$nin" not in text for text in dumped)
    assert all('"approval_status"' in text for text in dumped)
    assert '"$in": ["APPROVED"]' in dumped[0]
    assert '"$in": ["APPROVED", "UNAPPROVED", "REJECTED"]' in dumped[1]


def test_미승인_조회를_열지_않으면_사유가_있어도_승인본만_반환한다(approval_store):
    rows = approval_store.get_by_year_month(
        "2026-10", org_id="ORG_A", unapproved_reason="EXPLANATION_VERIFICATION",
    )

    assert {r["id"] for r in rows} == {"doc-approved-a"}


def test_범위_조회는_계정_시트_필터를_함께_적용하고_빈_where는_빈_결과를_낸다(approval_store):
    rows = approval_store.get_by_month_range(
        "2026-06", "2026-10", account_code="OPEX_01", sheet_type=SheetType.OPEX,
    )

    assert {r["id"] for r in rows} == {"doc-approved-a", "doc-approved-b", "doc-sep-a", "doc-jun-a"}
    assert approval_store.get_by_month_range("2026-06", "2026-10", sheet_type=SheetType.REVENUE) == []
    assert approval_store._get_with_where(None) == []
