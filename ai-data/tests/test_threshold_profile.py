"""threshold_profile.json 읽기 시험 (I-3). 엑셀·CSV 없이 임시 JSON만 쓴다.

실행: python3 -m unittest discover -s ai-data/tests  (저장소 루트에서)
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import generate_synthetic_opex as gen  # noqa: E402

VALID = {
    "schema_version": "0.1",
    "profile_id": "T-01",
    "gap_policy_amount_threshold": 30000,
    "amount_unit": "KRW_THOUSAND",
    "gap_policy_rate_threshold": 0.07,
    "gap_policy_threshold_operator": "OR",
}


class ProfileFileCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, data):
        path = self.dir / "profile.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def without(self, key):
        return {k: v for k, v in VALID.items() if k != key}


class LoadProfileTest(ProfileFileCase):
    def test_JSON의_id_금액_변동률을_읽는다(self):
        profile = gen.load_profile(self.write(VALID))
        self.assertEqual(profile, {"id": "T-01", "amount": 30000, "pct": 0.07})

    def test_파일이_없으면_경로를_적어_알린다(self):
        missing = self.dir / "nope.json"
        with self.assertRaisesRegex(ValueError, "nope.json"):
            gen.load_profile(missing)

    def test_JSON이_깨졌으면_알린다(self):
        path = self.dir / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "JSON"):
            gen.load_profile(path)

    def test_필수_필드가_없으면_필드_이름을_적어_알린다(self):
        for key in ("profile_id", "gap_policy_amount_threshold",
                    "gap_policy_rate_threshold", "gap_policy_threshold_operator", "amount_unit"):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, key):
                    gen.load_profile(self.write(self.without(key)))

    def test_OR_이외의_결합은_지원하지_않는다고_알린다(self):
        with self.assertRaisesRegex(ValueError, "AND"):
            gen.load_profile(self.write({**VALID, "gap_policy_threshold_operator": "AND"}))

    def test_지원하지_않는_금액_단위면_알린다(self):
        with self.assertRaisesRegex(ValueError, "amount_unit"):
            gen.load_profile(self.write({**VALID, "amount_unit": "USD"}))

    def test_원_단위_KRW는_받지_않고_즉시_중단한다(self):
        raw = {**VALID, "amount_unit": "KRW", "gap_policy_amount_threshold": 20_000_000}
        with self.assertRaisesRegex(ValueError, "KRW_THOUSAND"):
            gen.load_profile(self.write(raw))

    def test_임계가_0_이하이거나_숫자가_아니면_알린다(self):
        for key, bad in (("gap_policy_amount_threshold", 0),
                         ("gap_policy_rate_threshold", -0.1),
                         ("gap_policy_amount_threshold", "20000")):
            with self.subTest(key=key, bad=bad):
                with self.assertRaisesRegex(ValueError, key):
                    gen.load_profile(self.write({**VALID, key: bad}))


class JudgeUsesProfileTest(unittest.TestCase):
    def test_판정은_읽어온_임계를_쓴다(self):
        loose = {"id": "T", "amount": 1_000_000, "pct": 0.5}
        tight = {"id": "T", "amount": 10, "pct": 0.001}
        with mock.patch.dict(gen.PROFILE, loose):
            self.assertFalse(gen.judge(100_000, 130_000)[2])
        with mock.patch.dict(gen.PROFILE, tight):
            self.assertTrue(gen.judge(100_000, 130_000)[2])


class JudgeBoundaryTest(unittest.TestCase):
    def test_임계와_같은_값은_갭이_아니고_초과해야_갭이다(self):
        with mock.patch.dict(gen.PROFILE, {"id": "T", "amount": 20_000, "pct": 0.5}):
            self.assertFalse(gen.judge(100_000, 120_000)[2])
            self.assertTrue(gen.judge(100_000, 120_001)[2])


class RepoProfileTest(unittest.TestCase):
    def test_저장소의_threshold_profile_json을_읽는다(self):
        profile = gen.load_profile(AI_DATA / "threshold_profile.json")
        self.assertEqual(profile, {"id": "SYN-01", "amount": 20_000, "pct": 0.05})

    def test_스크립트의_PROFILE이_JSON_값과_같다(self):
        self.assertEqual(gen.PROFILE, gen.load_profile(AI_DATA / "threshold_profile.json"))


if __name__ == "__main__":
    unittest.main()
