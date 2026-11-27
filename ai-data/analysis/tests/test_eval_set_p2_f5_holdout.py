"""P2 F5 확인 세트(`mock_data/p2_f5_eval_holdout/`) 해시 봉인 및 스키마 검증 테스트."""
from __future__ import annotations

import json
from pathlib import Path

from contracts import ReconciliationStatus, SheetType
from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes

HOLDOUT_DIR = Path(__file__).resolve().parents[1] / "mock_data" / "p2_f5_eval_holdout"
REQUIRED_FILES = ("cases.json", "expected.json")

# 해시 고정 상수: 확인 세트 수정 후 MANIFEST.sha256만 다시 생성하는 실수를 차단한다.
EXPECTED_HOLDOUT_HASHES: dict[str, str] = {
    "cases.json": "c2bc24e0e1d26e51bb474c952ebfde7b25ff9968d91b136f409f4a4a94469350",
    "expected.json": "3ff14646374f97702eeec26d68b293eb44b169041adac3f93e1ad78933bf9c18",
}


def test_p2_f5_holdout_manifest_and_pinned_hashes_match():
    manifest_path = HOLDOUT_DIR / "MANIFEST.sha256"
    assert manifest_path.is_file()
    manifest_hashes = parse_sha256_manifest(manifest_path)
    assert manifest_hashes == EXPECTED_HOLDOUT_HASHES
    verify_eval_dir_hashes(HOLDOUT_DIR, EXPECTED_HOLDOUT_HASHES, required_files=REQUIRED_FILES)


def test_p2_f5_holdout_cases_and_expected_align_with_contracts():
    cases = json.loads((HOLDOUT_DIR / "cases.json").read_text(encoding="utf-8"))
    expected = json.loads((HOLDOUT_DIR / "expected.json").read_text(encoding="utf-8"))

    assert len(cases) == len(expected) == 18
    assert [c["case_id"] for c in cases] == [e["case_id"] for e in expected]
    assert len({c["case_id"] for c in cases}) == len(cases)

    statuses = set()
    for case, exp in zip(cases, expected, strict=True):
        SheetType(case["sheet_type"])
        assert isinstance(case["target_gap_krw_thousand"], int)
        assert not isinstance(case["target_gap_krw_thousand"], bool)
        assert isinstance(case["text"], str) and case["text"].strip()

        status = ReconciliationStatus(exp["status"])
        statuses.add(status)
        assert isinstance(exp["explained_sum"], int)
        assert isinstance(exp["unexplained_gap"], int)
        if exp["is_range_match"]:
            assert status is ReconciliationStatus.MATCHED
            assert exp["explained_min_krw_thousand"] is not None
            assert exp["explained_max_krw_thousand"] is not None
            assert exp["explained_min_krw_thousand"] <= exp["explained_max_krw_thousand"]
            assert exp["explained_sum"] == case["target_gap_krw_thousand"]
        assert exp["unexplained_gap"] == case["target_gap_krw_thousand"] - exp["explained_sum"]

    assert statuses == set(ReconciliationStatus)
