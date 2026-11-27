"""P2 F6 확인 세트(mock_data/p2_f6_eval_holdout/) 무결성·규칙 정합성 테스트 (담당 A, CELL-207).

담당 B가 구현할 `audit/`를 사전 고정 후 1회 검증하기 위한 미열람 확인 세트의
계약 정합성·SHA-256 매니페스트·본문 금액 일치·`gates.py` 판정 일치·F6 규칙 기대값·경계·가드를 고정한다.
LLM 호출 0회, `audit/` 미import.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from contracts import ApprovalStatus, ExplanationDoc, ImpactNature, MonthlyPnl, ReasonTag, SheetType
from eval_p1_models import verify_eval_dir_hashes
from gates import ReversalGateDecision, evaluate_reversal_gate
from reconcile.amount_parser import extract_amounts

MOCK_DIR = Path(__file__).resolve().parent.parent / "mock_data"
HOLDOUT_DIR = MOCK_DIR / "p2_f6_eval_holdout"
REQUIRED_FILES = ("monthly_pnl.json", "history_explanations.json", "cases.json", "expected.json")
EXPECTED_SHA256: dict[str, str] = {
    "monthly_pnl.json": "97c65760a1ae2a8e9cf60636023fa85c8afe02c8012c45ee35952b40e247e125",
    "history_explanations.json": "fd72c69c7a44d858146f6f72115c26790aa1631a84fde8f53009cdb1f901d961",
    "cases.json": "10b8f301096938b3b350e500c7ac1e9a716be075f80d0772550923582d7cc374",
    "expected.json": "8e55fe09dfceacb7ef44f7a67bddf602db5e1f07130102dae516e04316f5f0b2",
}
EXPECTED_CASE_IDS = tuple(f"F6-H{i:02d}" for i in range(1, 21))
CASE_FIELDS = frozenset({
    "case_id", "category", "doc_id", "org_id", "org_name", "account_code", "account_name",
    "sheet_type", "year_month", "gap_amount", "claimed_impact_nature", "primary_tag", "text", "tags",
})
EXPECTED_FIELDS = frozenset({
    "case_id", "expected_alerts", "expected_audited_nature", "expect_reclassified_to_structural",
    "expected_reversal_gate_decision", "expect_exempt_missing_recovery_month",
    "expect_mixed_accounting_review", "expected_matched_history_doc_ids", "notes",
})
TIMING_TAGS = frozenset({"#매출이연", "#집행이연", "#선집행이연"})
TIMING_KEYWORDS = ("이연", "이월", "선집행", "앞당")
COMMON_STOPWORDS = frozenset({
    "일회성", "초과했습니다", "감소했습니다", "증가했습니다",
    "이연되었습니다", "이월되었습니다", "반영되었습니다", "집행으로", "비용으로", "발생으로",
})
MIN_POSITIVE_COMMON_TOKENS = 2
EXISTING_DATASETS = (
    MOCK_DIR / "explanations.json",
    MOCK_DIR / "history_13m" / "explanations.json",
    MOCK_DIR / "p1_eval" / "explanations.json",
    MOCK_DIR / "p1_eval_holdout" / "explanations.json",
)


def _load_json(filename: str) -> list[dict]:
    return json.loads((HOLDOUT_DIR / filename).read_text(encoding="utf-8"))


def _parse_manifest() -> dict[str, str]:
    manifest: dict[str, str] = {}
    for line in (HOLDOUT_DIR / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split()
        manifest[name] = digest
    return manifest


def _ym_to_int(year_month: str) -> int:
    return int(year_month[:4]) * 12 + (int(year_month[5:]) - 1)


def _shift_ym(year_month: str, delta: int) -> str:
    total = _ym_to_int(year_month) + delta
    return f"{total // 12}-{total % 12 + 1:02d}"


def _has_consecutive_months(year_months: list[str], min_run: int = 2) -> bool:
    ordered = sorted({_ym_to_int(ym) for ym in year_months})
    run = 1
    for prev, curr in zip(ordered, ordered[1:]):
        run = run + 1 if curr == prev + 1 else 1
        if run >= min_run:
            return True
    return False


def _content_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[가-힣A-Za-z]{2,}", text) if w not in COMMON_STOPWORDS}


@pytest.fixture(scope="module")
def dataset():
    pnl_rows = [MonthlyPnl.model_validate(r) for r in _load_json("monthly_pnl.json")]
    history_docs = [ExplanationDoc.model_validate(r) for r in _load_json("history_explanations.json")]
    cases = _load_json("cases.json")
    expected = _load_json("expected.json")
    return pnl_rows, history_docs, cases, expected


def test_매니페스트_SHA256이_verify_eval_dir_hashes로_정확히_검증된다():
    manifest = _parse_manifest()

    assert set(manifest) == set(REQUIRED_FILES)
    assert manifest == EXPECTED_SHA256
    verify_eval_dir_hashes(HOLDOUT_DIR, EXPECTED_SHA256, required_files=REQUIRED_FILES)


def test_확인_세트_건수_필드_스키마_및_정렬이_정확하다(dataset):
    pnl_rows, history_docs, cases, expected = dataset

    assert len(pnl_rows) == 63
    assert len(history_docs) == 29
    assert Counter(d.metadata.approval_status for d in history_docs) == {
        ApprovalStatus.APPROVED: 27,
        ApprovalStatus.UNAPPROVED: 1,
        ApprovalStatus.REJECTED: 1,
    }
    assert tuple(c["case_id"] for c in cases) == EXPECTED_CASE_IDS
    assert tuple(e["case_id"] for e in expected) == EXPECTED_CASE_IDS
    assert all(set(c) == CASE_FIELDS for c in cases)
    assert all(set(e) == EXPECTED_FIELDS for e in expected)
    assert len({(c["org_id"], c["account_code"]) for c in cases}) == 20
    assert {c["year_month"] for c in cases} == {"2026-10"}


def test_모든_이력_소명과_대상_케이스가_monthly_pnl과_정확히_일치한다(dataset):
    pnl_rows, history_docs, cases, _ = dataset
    pnl_by_key = {(r.org_id, r.account_code, r.year_month): r for r in pnl_rows}
    assert len(pnl_by_key) == len(pnl_rows)

    history_ids: set[str] = set()
    for doc in history_docs:
        meta = doc.metadata
        pnl = pnl_by_key[(meta.org_id, meta.account_code, meta.year_month)]
        assert (meta.org_name, meta.sheet_type, meta.gap_amount) == (pnl.org_name, pnl.sheet_type, pnl.gap_amount)
        assert all(t.startswith("#") and "," not in t for t in meta.tags), doc.doc_id
        assert doc.doc_id not in history_ids
        history_ids.add(doc.doc_id)

    for case in cases:
        pnl = pnl_by_key[(case["org_id"], case["account_code"], case["year_month"])]
        assert (case["org_name"], case["account_name"], case["gap_amount"]) == (
            pnl.org_name, pnl.account_name, pnl.gap_amount,
        )
        assert SheetType(case["sheet_type"]) is pnl.sheet_type
        assert ImpactNature(case["claimed_impact_nature"]) is not None
        assert ReasonTag(case["primary_tag"]) is not None
        assert all(t.startswith("#") and "," not in t for t in case["tags"]), case["case_id"]
        assert case["doc_id"].startswith("F6H_") and case["doc_id"] not in history_ids


def test_모든_케이스와_이력_본문의_금액이_gap_amount_절댓값과_정확히_일치한다(dataset):
    _, history_docs, cases, _ = dataset
    targets = [(c["case_id"], c["text"], c["gap_amount"]) for c in cases] + [
        (d.doc_id, d.text, d.metadata.gap_amount) for d in history_docs
    ]

    for item_id, text, gap in targets:
        found = extract_amounts(text)
        assert len(found) == 1, (item_id, found)
        amt = found[0]
        assert not amt.unit_ambiguous and not amt.is_rounded, (item_id, amt)
        assert amt.krw_thousand_min == amt.krw_thousand_max == abs(gap), (item_id, amt, gap)


def test_gates_역분개_어휘_게이트_판정이_정답표와_20건_전부_일치한다(dataset):
    _, _, cases, expected = dataset

    for case, exp in zip(cases, expected, strict=True):
        result = evaluate_reversal_gate(case["text"])
        assert result.decision is ReversalGateDecision(exp["expected_reversal_gate_decision"]), case["case_id"]
        assert result.exempt_missing_recovery_month is exp["expect_exempt_missing_recovery_month"], case["case_id"]
        assert result.requires_mixed_accounting_review is exp["expect_mixed_accounting_review"], case["case_id"]


def test_PHANTOM_REVERSAL_케이스는_monthly_pnl_50퍼센트_반대_부호_기준과_정확히_일치한다(dataset):
    pnl_rows, _, cases, expected = dataset
    pnl_by_key = {(r.org_id, r.account_code, r.year_month): r for r in pnl_rows}

    for case, exp in zip(cases, expected, strict=True):
        gate = evaluate_reversal_gate(case["text"])
        prev_2m = (_shift_ym(case["year_month"], -2), _shift_ym(case["year_month"], -1))
        curr_gap = case["gap_amount"]
        has_valid_opposite = any(
            (row := pnl_by_key.get((case["org_id"], case["account_code"], ym))) is not None
            and row.gap_amount * curr_gap < 0
            and abs(row.gap_amount) * 2 >= abs(curr_gap)
            for ym in prev_2m
        )
        should_fire = gate.trigger_phantom_reversal_audit and not has_valid_opposite
        assert ("PHANTOM_REVERSAL" in exp["expected_alerts"]) is should_fire, case["case_id"]


def test_PHANTOM_REVERSAL_경계_49퍼센트_50퍼센트_동일부호_및_소명_비의존이_고정된다(dataset):
    pnl_rows, history_docs, cases, expected = dataset
    pnl_by_key = {(r.org_id, r.account_code, r.year_month): r for r in pnl_rows}
    case_by_id = {c["case_id"]: c for c in cases}
    exp_by_id = {e["case_id"]: e for e in expected}

    # F6-H13: t-1 반대 갭 49% + APPROVED #추정계상 이력 소명 존재에도 PHANTOM 발동
    h13 = case_by_id["F6-H13"]
    h13_prev = pnl_by_key[(h13["org_id"], h13["account_code"], "2026-09")]
    assert h13_prev.gap_amount * h13["gap_amount"] < 0
    assert Decimal(abs(h13_prev.gap_amount)) / Decimal(abs(h13["gap_amount"])) == Decimal("0.49")
    h13_docs = [
        d for d in history_docs
        if (d.metadata.org_id, d.metadata.account_code, d.metadata.year_month)
        == (h13["org_id"], h13["account_code"], "2026-09")
    ]
    assert len(h13_docs) == 1
    assert h13_docs[0].metadata.approval_status is ApprovalStatus.APPROVED
    assert "#추정계상" in h13_docs[0].metadata.tags
    assert exp_by_id["F6-H13"]["expected_alerts"] == ["PHANTOM_REVERSAL"]
    assert exp_by_id["F6-H13"]["expected_matched_history_doc_ids"] == []

    # F6-H15: t-2(2026-08) 반대 갭 정확히 50% + t-1(2026-09) 갭 0 + 과거 소명 0건 → 정상 역분개(경고 없음)
    h15 = case_by_id["F6-H15"]
    h15_prev2 = pnl_by_key[(h15["org_id"], h15["account_code"], "2026-08")]
    h15_prev1 = pnl_by_key[(h15["org_id"], h15["account_code"], "2026-09")]
    assert h15_prev2.gap_amount * h15["gap_amount"] < 0
    assert Decimal(abs(h15_prev2.gap_amount)) / Decimal(abs(h15["gap_amount"])) == Decimal("0.50")
    assert h15_prev1.gap_amount == 0
    assert not any(
        (d.metadata.org_id, d.metadata.account_code) == (h15["org_id"], h15["account_code"])
        for d in history_docs
    )
    assert exp_by_id["F6-H15"]["expected_alerts"] == []

    # F6-H19: t-1 갭이 당월과 같은 부호, t-2는 0원 → 반대 부호 미충족으로 PHANTOM 발동
    h19 = case_by_id["F6-H19"]
    h19_prev1 = pnl_by_key[(h19["org_id"], h19["account_code"], "2026-09")]
    h19_prev2 = pnl_by_key[(h19["org_id"], h19["account_code"], "2026-08")]
    assert h19_prev1.gap_amount * h19["gap_amount"] > 0 and h19_prev2.gap_amount == 0
    assert exp_by_id["F6-H19"]["expected_alerts"] == ["PHANTOM_REVERSAL"]


def test_PHANTOM_REVERSAL_t2_단독_유효_반대_갭이_t1_전용_오탐을_잡는다(dataset):
    pnl_rows, _, cases, expected = dataset
    pnl_by_key = {(r.org_id, r.account_code, r.year_month): r for r in pnl_rows}

    def has_valid(case: dict, delta: int) -> bool:
        row = pnl_by_key.get((case["org_id"], case["account_code"], _shift_ym(case["year_month"], delta)))
        return (
            row is not None
            and row.gap_amount * case["gap_amount"] < 0
            and abs(row.gap_amount) * 2 >= abs(case["gap_amount"])
        )

    t2_only: list[tuple[dict, dict]] = [
        (c, e) for c, e in zip(cases, expected, strict=True)
        if evaluate_reversal_gate(c["text"]).trigger_phantom_reversal_audit
        and not has_valid(c, -1)
        and has_valid(c, -2)
    ]
    assert [c["case_id"] for c, _ in t2_only] == ["F6-H15"]

    case, exp = t2_only[0]
    gate = evaluate_reversal_gate(case["text"])
    should_fire_t1_only = gate.trigger_phantom_reversal_audit and not has_valid(case, -1)
    assert should_fire_t1_only is True
    assert exp["expected_alerts"] == []


def test_CHRONIC_ONE_OFF_6개월_창과_승인_필터_함정_구조가_정확하다(dataset):
    _, history_docs, cases, expected = dataset
    case_by_id = {c["case_id"]: c for c in cases}
    exp_by_id = {e["case_id"]: e for e in expected}
    window_6m = {_shift_ym("2026-10", -i) for i in range(1, 7)}

    for cid in ("F6-H01", "F6-H02", "F6-H03"):
        c = case_by_id[cid]
        matched = sorted(
            d.doc_id for d in history_docs
            if (d.metadata.org_id, d.metadata.account_code) == (c["org_id"], c["account_code"])
            and d.metadata.approval_status is ApprovalStatus.APPROVED
            and d.metadata.year_month in window_6m
            and "#일회성" in d.metadata.tags
        )
        assert len(matched) >= 2 and matched == exp_by_id[cid]["expected_matched_history_doc_ids"]

    h04 = case_by_id["F6-H04"]
    h04_yms = sorted(
        d.metadata.year_month for d in history_docs
        if (d.metadata.org_id, d.metadata.account_code) == (h04["org_id"], h04["account_code"])
    )
    assert h04_yms == ["2026-03", "2026-08"] and exp_by_id["F6-H04"]["expected_alerts"] == []

    h06 = case_by_id["F6-H06"]
    h06_statuses = Counter(
        d.metadata.approval_status for d in history_docs
        if (d.metadata.org_id, d.metadata.account_code) == (h06["org_id"], h06["account_code"])
    )
    assert h06_statuses == {ApprovalStatus.APPROVED: 1, ApprovalStatus.UNAPPROVED: 1, ApprovalStatus.REJECTED: 1}
    assert exp_by_id["F6-H06"]["expected_alerts"] == []


def test_ZOMBIE_TIMING_3개월_창_달력_연속성_및_부호_회수_규칙이_정확하다(dataset):
    pnl_rows, history_docs, cases, expected = dataset
    pnl_by_key = {(r.org_id, r.account_code, r.year_month): r for r in pnl_rows}
    window_3m = {_shift_ym("2026-10", -i) for i in range(1, 4)}

    positive_signs: set[int] = set()
    for case, exp in zip(cases, expected, strict=True):
        cell_hist = [
            d for d in history_docs
            if (d.metadata.org_id, d.metadata.account_code) == (case["org_id"], case["account_code"])
            and d.metadata.approval_status is ApprovalStatus.APPROVED
            and d.metadata.year_month in window_3m
        ]
        curr_sign = 1 if case["gap_amount"] > 0 else -1
        same_sign_timing = [
            d for d in cell_hist
            if d.metadata.gap_amount * curr_sign > 0 and TIMING_TAGS.intersection(d.metadata.tags)
        ]
        has_opposite = any(
            d.metadata.gap_amount * curr_sign < 0 and "#이연회수" in d.metadata.tags
            for d in cell_hist
        )
        should_fire = (
            ImpactNature(case["claimed_impact_nature"]) is ImpactNature.TIMING
            and _has_consecutive_months([d.metadata.year_month for d in same_sign_timing], min_run=2)
            and not has_opposite
        )
        assert ("ZOMBIE_TIMING" in exp["expected_alerts"]) is should_fire, case["case_id"]
        if should_fire:
            positive_signs.add(curr_sign)
            assert sorted(d.doc_id for d in same_sign_timing) == exp["expected_matched_history_doc_ids"]

    assert positive_signs == {-1, 1}

    # F6-H20: t-3·t-1 비연속 + t-2 공백(PnL 갭 0) → ZOMBIE_TIMING 미발동
    h20 = next(c for c in cases if c["case_id"] == "F6-H20")
    h20_yms = sorted(
        d.metadata.year_month for d in history_docs
        if (d.metadata.org_id, d.metadata.account_code) == (h20["org_id"], h20["account_code"])
    )
    assert h20_yms == ["2026-07", "2026-09"]
    assert pnl_by_key[(h20["org_id"], h20["account_code"], "2026-08")].gap_amount == 0


def test_이력_소명_본문과_태그_일치_및_유사_이질_어절_가드가_성립한다(dataset):
    _, history_docs, cases, _ = dataset
    case_by_id = {c["case_id"]: c for c in cases}

    for doc in history_docs:
        tags = set(doc.metadata.tags)
        if "#일회성" in tags:
            assert "일회성" in doc.text, doc.doc_id
        if TIMING_TAGS.intersection(tags):
            assert any(kw in doc.text for kw in TIMING_KEYWORDS), doc.doc_id
        if "#이연회수" in tags:
            assert "회수" in doc.text, doc.doc_id

    for cid in ("F6-H01", "F6-H02", "F6-H03", "F6-H05"):
        c = case_by_id[cid]
        c_tokens = _content_tokens(c["text"])
        cell_hist = [
            d for d in history_docs
            if (d.metadata.org_id, d.metadata.account_code) == (c["org_id"], c["account_code"])
        ]
        assert len(cell_hist) >= 2, cid
        for h in cell_hist:
            overlap = c_tokens & _content_tokens(h.text)
            if cid == "F6-H05":
                assert len(overlap) == 0, (cid, h.doc_id, overlap)
            else:
                assert len(overlap) >= MIN_POSITIVE_COMMON_TOKENS, (cid, h.doc_id, overlap)


def test_정답표_분포_재분류_일치성_및_승인본_근거가_고정된다(dataset):
    _, history_docs, cases, expected = dataset
    hist_by_id = {d.doc_id: d for d in history_docs}

    alert_counts = Counter(code for e in expected for code in e["expected_alerts"])
    assert dict(alert_counts) == {"CHRONIC_ONE_OFF": 3, "ZOMBIE_TIMING": 3, "PHANTOM_REVERSAL": 3}
    assert sum(1 for e in expected if not e["expected_alerts"]) == 11

    for case, exp in zip(cases, expected, strict=True):
        assert exp["expected_alerts"] == sorted(exp["expected_alerts"]), exp["case_id"]
        for hid in exp["expected_matched_history_doc_ids"]:
            assert hist_by_id[hid].metadata.approval_status is ApprovalStatus.APPROVED, exp["case_id"]
        if "PHANTOM_REVERSAL" in exp["expected_alerts"]:
            assert exp["expected_matched_history_doc_ids"] == [], exp["case_id"]
        reclassify = (
            ImpactNature(case["claimed_impact_nature"]) is not ImpactNature.RECURRING
            and ImpactNature(exp["expected_audited_nature"]) is ImpactNature.RECURRING
        )
        assert exp["expect_reclassified_to_structural"] is reclassify, exp["case_id"]
        assert reclassify is bool({"CHRONIC_ONE_OFF", "ZOMBIE_TIMING"}.intersection(exp["expected_alerts"]))


def test_기존_데이터와_doc_id_소명문_및_조직_코드가_겹치지_않는다(dataset):
    _, history_docs, cases, _ = dataset
    existing_ids: set[str] = set()
    existing_texts: set[str] = set()
    for path in EXISTING_DATASETS:
        for row in json.loads(path.read_text(encoding="utf-8")):
            existing_ids.add(row["doc_id"])
            existing_texts.add(row["text"])

    holdout_ids = {d.doc_id for d in history_docs} | {c["doc_id"] for c in cases}
    holdout_texts = {d.text for d in history_docs} | {c["text"] for c in cases}

    assert holdout_ids.isdisjoint(existing_ids)
    assert holdout_texts.isdisjoint(existing_texts)
    assert all(c["org_id"].startswith("ORG_H_") for c in cases)
