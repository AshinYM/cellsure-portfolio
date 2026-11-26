"""공용 13개월 합성 소명 데이터(mock_data/history_13m/) 정합성 테스트 (담당 A, Step 1).

F8(CELL-208 연간 반복 원인·내년 계획 제언), F6(CELL-207 과거 다월 이력 대조),
4.6.2(Q-T3 안 A 승인본·미승인·반려본 필터)가 공통으로 쓰는 합성 소명 이력을 검증한다.
기존 mock_data/explanations.json(2026-10 10건)은 건드리지 않는다.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import pytest

from contracts import ApprovalStatus, ExplanationDoc
from data_adapter import LocalJsonSource

MOCK_DIR = Path(__file__).resolve().parent.parent / "mock_data"
HISTORY_DIR = MOCK_DIR / "history_13m"
EXPECTED_MONTHS = (
    "2025-10", "2025-11", "2025-12",
    "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06",
    "2026-07", "2026-08", "2026-09", "2026-10",
)
EXPECTED_ORG_ACCT_COUNTS = {
    ("ORG_OPS", "OPEX_03"): 8,
    ("ORG_OPS", "REV_01"): 6,
    ("ORG_MKT", "OPEX_02"): 6,
    ("ORG_SALES", "OPEX_01"): 6,
    ("ORG_MKT", "REV_01"): 6,
    ("ORG_SALES", "OPEX_02"): 6,
    ("ORG_MKT", "OPEX_03"): 6,
    ("ORG_OPS", "OPEX_01"): 5,
    ("ORG_MKT", "OPEX_01"): 1,
    ("ORG_SALES", "OPEX_03"): 1,
    ("ORG_SALES", "REV_01"): 1,
}
EXPECTED_STATUS_COUNTS = {
    ApprovalStatus.APPROVED: 48,
    ApprovalStatus.UNAPPROVED: 2,
    ApprovalStatus.REJECTED: 2,
}
EXPECTED_NON_APPROVED = {
    "EXP_202608_ORG_OPS_OPEX_01": ApprovalStatus.UNAPPROVED,
    "EXP_202609_ORG_MKT_OPEX_03": ApprovalStatus.UNAPPROVED,
    "EXP_202606_ORG_SALES_OPEX_02": ApprovalStatus.REJECTED,
    "EXP_202609_ORG_OPS_OPEX_01": ApprovalStatus.REJECTED,
}
EXPECTED_NO_AMOUNT_DOCS = {"EXP_202606_ORG_SALES_OPEX_02"}
EXPECTED_BASE_OCT_GAPS = {
    "EXP_202610_ORG_MKT_OPEX_01": 500_000,
    "EXP_202610_ORG_MKT_OPEX_02": 180_000,
    "EXP_202610_ORG_MKT_OPEX_03": 70_000,
    "EXP_202610_ORG_MKT_REV_01": 150_000,
    "EXP_202610_ORG_OPS_OPEX_01": 40_000,
    "EXP_202610_ORG_OPS_OPEX_03": 120_000,
    "EXP_202610_ORG_OPS_REV_01": 60_000,
    "EXP_202610_ORG_SALES_OPEX_02": 210_000,
    "EXP_202610_ORG_SALES_OPEX_03": 90_000,
    "EXP_202610_ORG_SALES_REV_01": -400_000,
}
DEFER_TAGS = ("#매출이연", "#집행이연", "#납품이연")
EXPECTED_CHRONIC_ONE_OFF = {
    "EXP_202605_ORG_SALES_OPEX_01",
    "EXP_202607_ORG_SALES_OPEX_01",
    "EXP_202608_ORG_SALES_OPEX_01",
    "EXP_202609_ORG_SALES_OPEX_01",
    "EXP_202608_ORG_MKT_OPEX_02",
    "EXP_202609_ORG_MKT_OPEX_02",
}
EXPECTED_ZOMBIE_TIMING = {
    "EXP_202609_ORG_MKT_REV_01",
    "EXP_202609_ORG_SALES_OPEX_02",
}
POSITIVE_DIRECTION_WORDS = ("초과", "상회", "증가")
NEGATIVE_DIRECTION_WORDS = ("하회", "감소", "이연", "절감")


def _shift_ym(year_month: str, delta: int) -> str:
    year, month = int(year_month[:4]), int(year_month[5:])
    total = year * 12 + (month - 1) + delta
    return f"{total // 12}-{total % 12 + 1:02d}"


def _gap_sign(doc: ExplanationDoc) -> int:
    return 1 if doc.metadata.gap_amount > 0 else -1


def _simulate_f6_triggers(docs: Sequence[ExplanationDoc]) -> tuple[set[str], set[str]]:
    """데이터 설계 의도 고정용 F6 규칙 시뮬레이션(03 §2.2, APPROVED 이력 전용)."""
    approved = [d for d in docs if d.metadata.approval_status is ApprovalStatus.APPROVED]
    chronic: set[str] = set()
    zombie: set[str] = set()
    for doc in approved:
        meta = doc.metadata
        same_cell = [
            h for h in approved
            if (h.metadata.org_id, h.metadata.account_code) == (meta.org_id, meta.account_code)
        ]
        if "#일회성" in meta.tags:
            prev_6m = {_shift_ym(meta.year_month, -k) for k in range(1, 7)}
            if sum(1 for h in same_cell if h.metadata.year_month in prev_6m and "#일회성" in h.metadata.tags) >= 2:
                chronic.add(doc.doc_id)
        if any(tag in meta.tags for tag in DEFER_TAGS):
            prev_3m = {_shift_ym(meta.year_month, -k) for k in range(1, 4)}
            same_sign_defer = [
                h for h in same_cell
                if h.metadata.year_month in prev_3m
                and any(tag in h.metadata.tags for tag in DEFER_TAGS)
                and _gap_sign(h) == _gap_sign(doc)
            ]
            opposite_sign = [
                h for h in same_cell
                if h.metadata.year_month in prev_3m and _gap_sign(h) == -_gap_sign(doc)
            ]
            if len(same_sign_defer) >= 2 and not opposite_sign:
                zombie.add(doc.doc_id)
    return chronic, zombie


@pytest.fixture(scope="module")
def history_docs():
    return LocalJsonSource(HISTORY_DIR).explanations()


@pytest.fixture(scope="module")
def pnl_by_key():
    rows = LocalJsonSource(MOCK_DIR).monthly_pnl()
    return {(r.org_id, r.account_code, r.year_month): r for r in rows}


def test_공용_13개월_소명은_총_52건이고_전월과_조직계정별_건수가_정확히_고정된다(history_docs):
    months = tuple(sorted({doc.metadata.year_month for doc in history_docs}))
    orgs = {doc.metadata.org_id for doc in history_docs}
    org_acct_counts = dict(Counter((d.metadata.org_id, d.metadata.account_code) for d in history_docs))

    assert len(history_docs) == 52
    assert months == EXPECTED_MONTHS
    assert orgs == {"ORG_MKT", "ORG_SALES", "ORG_OPS"}
    assert org_acct_counts == EXPECTED_ORG_ACCT_COUNTS


def test_모든_행이_monthly_pnl과_조직_계정_연월_갭이_정확히_일치한다(history_docs, pnl_by_key):
    seen_doc_ids: set[str] = set()
    seen_cells: set[tuple[str, str, str]] = set()
    for doc in history_docs:
        meta = doc.metadata
        key = (meta.org_id, meta.account_code, meta.year_month)
        assert key in pnl_by_key, doc.doc_id
        pnl_row = pnl_by_key[key]
        assert meta.org_name == pnl_row.org_name, doc.doc_id
        assert meta.sheet_type is pnl_row.sheet_type, doc.doc_id
        assert meta.gap_amount == pnl_row.gap_amount, doc.doc_id
        assert meta.gap_amount != 0, doc.doc_id
        expected_id = f"EXP_{meta.year_month.replace('-', '')}_{meta.org_id}_{meta.account_code}"
        assert doc.doc_id == expected_id
        assert doc.doc_id not in seen_doc_ids
        assert key not in seen_cells
        seen_doc_ids.add(doc.doc_id)
        seen_cells.add(key)


def test_당월_2026_10_소명은_기존_explanations와_정확히_일치한다(history_docs):
    base_oct = {doc.doc_id: doc for doc in LocalJsonSource(MOCK_DIR).explanations()}
    hist_oct = {doc.doc_id: doc for doc in history_docs if doc.metadata.year_month == "2026-10"}

    assert hist_oct == base_oct
    assert all(doc.metadata.approval_status is ApprovalStatus.APPROVED for doc in hist_oct.values())


def test_F6_규칙_시뮬레이션의_만성_일회성과_좀비_이연_발동_문서가_정확히_일치한다(history_docs):
    chronic, zombie = _simulate_f6_triggers(history_docs)
    oct_ids = {d.doc_id for d in history_docs if d.metadata.year_month == "2026-10"}
    ops_labor_positive = [
        d for d in history_docs
        if d.metadata.approval_status is ApprovalStatus.APPROVED
        and (d.metadata.org_id, d.metadata.account_code) == ("ORG_OPS", "OPEX_03")
        and d.metadata.gap_amount > 0
    ]

    assert chronic == EXPECTED_CHRONIC_ONE_OFF
    assert zombie == EXPECTED_ZOMBIE_TIMING
    assert (chronic | zombie).isdisjoint(oct_ids)
    assert len(ops_labor_positive) == 8


def test_승인_상태_분포와_비승인_문서_위치가_정확히_고정된다(history_docs):
    status_counts = dict(Counter(doc.metadata.approval_status for doc in history_docs))
    non_approved = {
        doc.doc_id: doc.metadata.approval_status
        for doc in history_docs
        if doc.metadata.approval_status is not ApprovalStatus.APPROVED
    }
    approved_months = tuple(
        sorted({d.metadata.year_month for d in history_docs if d.metadata.approval_status is ApprovalStatus.APPROVED})
    )

    assert status_counts == EXPECTED_STATUS_COUNTS
    assert non_approved == EXPECTED_NON_APPROVED
    assert approved_months == EXPECTED_MONTHS


def test_기존_explanations_10건은_변경되지_않았다():
    docs = LocalJsonSource(MOCK_DIR).explanations()
    actual = {doc.doc_id: doc.metadata.gap_amount for doc in docs}

    assert len(docs) == 10
    assert actual == EXPECTED_BASE_OCT_GAPS


def test_과거_12개월_소명_본문_금액이_gap_amount와_정확히_일치한다(history_docs):
    from reconcile.amount_parser import extract_amounts

    no_amount_ids: set[str] = set()
    for doc in history_docs:
        if doc.metadata.year_month == "2026-10":
            continue
        amounts = extract_amounts(doc.text)
        if not amounts:
            no_amount_ids.add(doc.doc_id)
            continue
        assert len(amounts) == 1, doc.doc_id
        amt = amounts[0]
        assert amt.is_rounded is False and amt.unit_ambiguous is False, doc.doc_id
        assert amt.krw_thousand_min == abs(doc.metadata.gap_amount), doc.doc_id
        assert amt.krw_thousand_max == abs(doc.metadata.gap_amount), doc.doc_id

    assert no_amount_ids == EXPECTED_NO_AMOUNT_DOCS


def test_소명_본문의_방향어가_갭_부호와_일치한다(history_docs):
    for doc in history_docs:
        if doc.metadata.gap_amount > 0:
            assert any(word in doc.text for word in POSITIVE_DIRECTION_WORDS), doc.doc_id
        else:
            assert any(word in doc.text for word in NEGATIVE_DIRECTION_WORDS), doc.doc_id
