import json
import subprocess
import sys
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings

from contracts import ExplanationDoc, ExplanationMeta, ImpactNature, ReasonTag, SheetType, TaggingResult
from vector_store import ReasonVectorStore, build_embed_text, decode_raw_tags


@pytest.fixture
def store(tmp_path):
    return ReasonVectorStore(persist_dir=tmp_path)


def reason(doc_id, *, month="2026-10", org="ORG_A", sheet=SheetType.OPEX, tags=(),
           nature=ImpactNature.RECURRING):
    doc = ExplanationDoc(
        doc_id=doc_id,
        text="프로모션 집행이 늘어났습니다.",
        metadata=ExplanationMeta(
            org_id=org, org_name=org, account_code="ACCOUNT_01", sheet_type=sheet,
            year_month=month, gap_amount=-2000, tags=list(tags),
        ),
    )
    tagging = TaggingResult(
        doc_id=doc_id, evidence_quote=doc.text, normalized_cause="프로모션 집행 증가",
        primary_tag=ReasonTag.PROMOTION_MKT, impact_nature=nature, needs_followup=False,
    )
    return doc, tagging


@pytest.mark.parametrize("sheet", [SheetType.OPEX, SheetType.REVENUE])
def test_임베딩_입력에_enum_값을_쓴다(sheet):
    doc, tagging = reason("reason-1", sheet=sheet)

    assert build_embed_text(doc, tagging) == f"[{sheet.value}|#마케팅_프로모션] 프로모션 집행 증가"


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
    assert stored["metadatas"][0] == {
        "org_id": "ORG_A", "org_name": "ORG_A", "account_code": "ACCOUNT_01",
        "sheet_type": "OPEX", "year_month": "2026-10", "gap_amount": -2000,
        "raw_tags": "#캠페인,#집행", "primary_tag": "#마케팅_프로모션", "impact_nature": "구조적_경상",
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
