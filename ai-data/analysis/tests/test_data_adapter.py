"""data_adapter.py 시험: 합성 JSON을 계약 모델로 읽고, 깨진 입력은 위치를 알려 주며 실패한다."""
import json

import pytest

from data_adapter import DataSourceError, LocalJsonSource


def test_합성_손익은_3개_조직_13개월_각_4계정이다():
    rows = LocalJsonSource().monthly_pnl()
    assert len(rows) == 3 * 4 * 13
    assert {r.org_id for r in rows} == {"ORG_MKT", "ORG_SALES", "ORG_OPS"}
    assert sorted({r.year_month for r in rows})[0] == "2025-10"
    assert sorted({r.year_month for r in rows})[-1] == "2026-10"


def test_조직_계정_달_조합은_중복이_없다():
    rows = LocalJsonSource().monthly_pnl()
    keys = [(r.org_id, r.account_code, r.year_month) for r in rows]
    assert len(keys) == len(set(keys))


def test_당월_소명은_10건이고_손익_행과_조직_계정_갭이_일치한다():
    source = LocalJsonSource()
    pnl = {(r.org_id, r.account_code, r.year_month): r for r in source.monthly_pnl()}
    docs = source.explanations()
    assert len(docs) == 10
    for doc in docs:
        meta = doc.metadata
        key = (meta.org_id, meta.account_code, meta.year_month)
        assert key in pnl, doc.doc_id
        assert pnl[key].gap_amount == meta.gap_amount, doc.doc_id
        assert doc.doc_id == f"EXP_{meta.year_month.replace('-', '')}_{meta.org_id}_{meta.account_code}"


def test_공통_이슈_태그는_서로_다른_조직_2곳_이상에_있다():
    docs = LocalJsonSource().explanations()
    orgs = {d.metadata.org_id for d in docs if "#추석프로모션" in d.metadata.tags}
    assert len(orgs) >= 2


def test_파일이_없으면_DataSourceError():
    with pytest.raises(DataSourceError, match="monthly_pnl.json"):
        LocalJsonSource("/nonexistent-dir-for-test").monthly_pnl()


def test_깨진_행은_몇_번째_행인지_알려_준다(tmp_path):
    rows = json.loads((LocalJsonSource().directory / "monthly_pnl.json").read_text(encoding="utf-8"))
    rows[2]["gap_amount"] = rows[2]["gap_amount"] + 1
    (tmp_path / "monthly_pnl.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataSourceError, match=r"\[2\]"):
        LocalJsonSource(tmp_path).monthly_pnl()


def test_JSON이_아니면_DataSourceError(tmp_path):
    (tmp_path / "explanations.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(DataSourceError, match="explanations.json"):
        LocalJsonSource(tmp_path).explanations()
