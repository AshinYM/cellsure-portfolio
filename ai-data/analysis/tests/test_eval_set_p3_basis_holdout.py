"""P3 근거 유형 확인 세트(`mock_data/p3_basis_eval_holdout/`) 해시 봉인 및 형식 검증 테스트."""
from __future__ import annotations

import json
from pathlib import Path

from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes

HOLDOUT_DIR = Path(__file__).resolve().parents[1] / "mock_data" / "p3_basis_eval_holdout"
REQUIRED_FILES = ("cases.json", "expected.json")
BASIS_TYPES = {
    "FACT_CONTRACT",
    "FACT_FIXED_COST",
    "FACT_CALENDAR",
    "ASSUMPTION_DEMAND",
    "ASSUMPTION_PRICE",
    "ASSUMPTION_COST",
    "ASSUMPTION_MACRO",
}

# 해시 고정 상수: 확인 세트 수정 후 MANIFEST.sha256만 다시 생성하는 실수를 차단한다.
EXPECTED_HOLDOUT_HASHES: dict[str, str] = {
    "cases.json": "253964ce42f30024775e53d7e2ab07fe9f7026c7e8dd9d9a1b1c5d0a4aeee40a",
    "expected.json": "21e5114d7424c196d007af0e5b32a2f73158b05d4811ee82796f428e549e698c",
}


def test_p3_basis_holdout_manifest_and_pinned_hashes_match():
    manifest_hashes = parse_sha256_manifest(HOLDOUT_DIR / "MANIFEST.sha256")
    assert manifest_hashes == EXPECTED_HOLDOUT_HASHES
    verify_eval_dir_hashes(HOLDOUT_DIR, EXPECTED_HOLDOUT_HASHES, required_files=REQUIRED_FILES)


def test_p3_basis_holdout_cases_and_expected_align():
    cases = json.loads((HOLDOUT_DIR / "cases.json").read_text(encoding="utf-8"))
    expected = json.loads((HOLDOUT_DIR / "expected.json").read_text(encoding="utf-8"))

    assert len(cases) == len(expected) == 24
    assert [c["case_id"] for c in cases] == [e["case_id"] for e in expected]
    assert len({c["case_id"] for c in cases}) == len(cases)
    assert all(set(c) == {"case_id", "text"} and c["text"].strip() for c in cases)
    assert {e["expected_basis_type"] for e in expected} == BASIS_TYPES
    for exp in expected:
        assert exp["expected_is_fact"] is exp["expected_basis_type"].startswith("FACT_")
