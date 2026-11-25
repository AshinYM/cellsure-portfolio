"""P1 확인용(홀드아웃) 합성 소명 20건과 정답표 시험 (담당 A).

`mock_data/p1_eval_holdout/`은 `p1_eval/`과 같은 시나리오 구성·같은 채점 정의를 쓰는 확인용 세트다.
계약 모델 통과, 소명 금액·셀 갭 일치, 정답표 규칙, 정답 그룹 수치(데이터에서 다시 계산)를 확인하고,
탐색 세트(`p1_eval`)와 문서·소명 글이 겹치지 않는지도 본다. LLM·네트워크는 쓰지 않는다.
"""
import json
import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from contracts import ClusterScope, ImpactNature, ReasonTag
from data_adapter import LocalJsonSource

MOCK_DIR = Path(__file__).resolve().parents[1] / "mock_data"
HOLDOUT_DIR = MOCK_DIR / "p1_eval_holdout"
EXPLORE_DIR = MOCK_DIR / "p1_eval"
YEAR_MONTH = "2026-10"
GATE_MAX_ORG_SHARE = Decimal("0.75")      # 한 조직이 75%를 넘으면 공통 이슈로 보지 않는다(p1_eval과 같은 게이트)
SHARE_QUANT = Decimal("0.0001")
EXPECTED_FIELDS = {
    "doc_id", "expected_primary_tag", "expected_impact_nature", "expected_needs_followup",
    "expected_cluster_group", "expected_scope", "scenario",
}
SCENARIO_COUNTS = {
    "공통_통과": 6, "경계_차단": 2, "함정쌍": 4, "근거불충분": 2, "동일조직_다른원인": 4, "단독_국소": 2,
}
DOC_ID_PREFIX = "HLD_"


def load_json(name):
    return json.loads((HOLDOUT_DIR / name).read_text(encoding="utf-8"))


def cell_key(doc):
    meta = doc.metadata
    return (meta.org_id, meta.account_code, meta.year_month)


@pytest.fixture(scope="module")
def docs():
    return LocalJsonSource(HOLDOUT_DIR).explanations()


@pytest.fixture(scope="module")
def cells():
    return {(r.org_id, r.account_code, r.year_month): r for r in LocalJsonSource(HOLDOUT_DIR).monthly_pnl()}


@pytest.fixture(scope="module")
def expected():
    return load_json("expected.json")


@pytest.fixture(scope="module")
def groups():
    return load_json("expected_groups.json")


# ---------- 입력 데이터 ----------
def test_소명_20건과_셀_20개가_계약_모델을_통과한다(docs, cells):
    assert len(docs) == 20 and len(cells) == 20
    assert len({d.doc_id for d in docs}) == 20
    assert {d.metadata.year_month for d in docs} == {YEAR_MONTH}


def test_소명마다_같은_조직_계정_달의_셀이_있고_금액과_구분이_같다(docs, cells):
    for d in docs:
        cell = cells[cell_key(d)]
        assert d.metadata.gap_amount == cell.gap_amount, d.doc_id
        assert (d.metadata.org_name, d.metadata.sheet_type) == (cell.org_name, cell.sheet_type), d.doc_id


def test_소명_글에_적힌_억원_금액은_셀_갭과_정확히_같다(docs):
    for d in docs:
        found = re.findall(r"(\d+(?:\.\d+)?)억", d.text)
        if found:
            assert len(found) == 1, d.doc_id
            assert Decimal(found[0]) * 100_000 == abs(d.metadata.gap_amount), d.doc_id


def test_원본_태그에는_쉼표가_없어_벡터_메타데이터로_안전하게_이어_붙는다(docs):
    assert all("," not in tag for d in docs for tag in d.metadata.tags)


def test_소명_문서_ID는_HLD_접두사로_탐색_세트와_구분된다(docs):
    assert all(d.doc_id.startswith(DOC_ID_PREFIX) for d in docs)


# ---------- 탐색 세트와의 독립성 ----------
def test_탐색_세트와_문서_ID와_소명_글이_겹치지_않는다(docs):
    explore = LocalJsonSource(EXPLORE_DIR).explanations()
    assert not {d.doc_id for d in docs} & {d.doc_id for d in explore}
    assert not {d.text for d in docs} & {d.text for d in explore}


# ---------- 정답표 ----------
def test_정답표는_소명마다_한_줄이고_필드가_정확히_같다(docs, expected):
    assert [row["doc_id"] for row in expected] == [d.doc_id for d in docs]
    assert all(set(row) == EXPECTED_FIELDS for row in expected)


def test_정답_값은_담당_B_계약의_열거형_이름이다(expected):
    for row in expected:
        ReasonTag[row["expected_primary_tag"]]
        ImpactNature[row["expected_impact_nature"]]
        ClusterScope(row["expected_scope"])
        assert isinstance(row["expected_needs_followup"], bool)


def test_시나리오별_건수는_설계와_같다(expected):
    assert Counter(row["scenario"] for row in expected) == SCENARIO_COUNTS


def test_근거_불충분은_OTHER_판단불가_보완필요가_함께_간다(expected):
    for row in expected:
        weak = row["expected_needs_followup"]
        assert weak == (row["expected_primary_tag"] == "OTHER"), row["doc_id"]
        assert weak == (row["expected_impact_nature"] == "UNKNOWN"), row["doc_id"]
    assert [r["scenario"] for r in expected if r["expected_needs_followup"]] == ["근거불충분"] * 2


def test_시점차_이연_정답은_지속성도_시점차다(expected):
    for row in expected:
        if row["expected_primary_tag"] == "TIMING_DEFER":
            assert row["expected_impact_nature"] == "TIMING", row["doc_id"]


def test_그룹_표시가_없는_소명은_단독이라_국소_이슈다(expected):
    for row in expected:
        if row["expected_cluster_group"] is None:
            assert row["expected_scope"] == "LOCAL_ISSUE", row["doc_id"]


def test_함정쌍은_같은_태그이고_조직이_다르며_묶이지_않는다(docs, expected):
    org_of = {d.doc_id: d.metadata.org_id for d in docs}
    by_tag = defaultdict(list)
    for row in expected:
        if row["scenario"] == "함정쌍":
            by_tag[row["expected_primary_tag"]].append(row)
    assert len(by_tag) == 2
    for rows in by_tag.values():
        assert len(rows) == 2 and len({org_of[r["doc_id"]] for r in rows}) == 2
        assert all(r["expected_cluster_group"] is None for r in rows)


def test_같은_조직_다른_원인_4건은_한_조직이고_정답_태그가_모두_다르다(docs, expected):
    org_of = {d.doc_id: d.metadata.org_id for d in docs}
    rows = [r for r in expected if r["scenario"] == "동일조직_다른원인"]
    assert len({org_of[r["doc_id"]] for r in rows}) == 1
    assert len({r["expected_primary_tag"] for r in rows}) == 4
    assert all(r["expected_cluster_group"] is None for r in rows)


# ---------- 정답 그룹: 데이터에서 다시 계산해 대조 ----------
def recompute(group, docs, cells):
    members = [d for d in docs if d.doc_id in group["doc_ids"]]
    amounts = {cell_key(d): abs(cells[cell_key(d)].gap_amount) for d in members}   # 고유 셀 기준 중복 제거
    by_org = defaultdict(int)
    for (org, _, _), amount in amounts.items():
        by_org[org] += amount
    total = sum(amounts.values())
    top_share = Decimal(max(by_org.values())) / Decimal(total)
    return members, sorted(by_org), total, top_share


def test_정답_그룹은_정답표의_그룹_표시와_구성원이_같다(expected, groups):
    assert [g["cluster_group"] for g in groups] == ["G1", "G2", "G3"]
    for g in groups:
        listed = [r["doc_id"] for r in expected if r["expected_cluster_group"] == g["cluster_group"]]
        assert listed == g["doc_ids"]
        assert {r["expected_scope"] for r in expected if r["doc_id"] in g["doc_ids"]} == {g["scope"]}


def test_그룹_수치는_데이터에서_다시_계산한_값과_같다(docs, cells, groups):
    for g in groups:
        members, orgs, total, share = recompute(g, docs, cells)
        assert orgs == sorted(g["org_ids"]) and len(orgs) == g["unique_org_count"]
        assert total == g["total_abs_gap"]
        assert share.quantize(SHARE_QUANT, ROUND_HALF_UP) == Decimal(g["max_org_gap_share"])
        assert sorted(g["cell_keys"], key=lambda k: k["org_id"]) == sorted(
            [{"org_id": o, "account_code": a, "year_month": y} for o, a, y in map(cell_key, members)],
            key=lambda k: k["org_id"])


def test_공통_이슈_판정은_조직_수_소명_수_75퍼센트_게이트로_결정된다(docs, cells, groups):
    for g in groups:
        members, orgs, _, share = recompute(g, docs, cells)
        passes = len(orgs) >= 2 and len(members) >= 2 and share <= GATE_MAX_ORG_SHARE
        assert g["scope"] == ("ENTERPRISE_COMMON" if passes else "LOCAL_ISSUE"), g["cluster_group"]


def test_경계_그룹은_한_조직_비중이_76에서_80퍼센트라_국소_이슈로_막힌다(groups):
    g3 = next(g for g in groups if g["cluster_group"] == "G3")
    assert Decimal("0.76") <= Decimal(g3["max_org_gap_share"]) <= Decimal("0.80")
    assert g3["scope"] == "LOCAL_ISSUE" and g3["unique_org_count"] == 2


def test_통과_그룹은_조직_2곳_이상이고_세_건씩이다(groups):
    commons = [g for g in groups if g["scope"] == "ENTERPRISE_COMMON"]
    assert len(commons) == 2
    assert all(len(g["doc_ids"]) == 3 and g["unique_org_count"] >= 2 for g in commons)
