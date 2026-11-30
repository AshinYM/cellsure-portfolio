"""조직 키 대조 시험 (CELL-140). 합성 정답표와 BE 최초 등록 SQL·시드의 조직 키가 같은지 본다.

현업 사업부코드는 git에 두지 않으므로 시험은 가짜 코드(TEST-*)로 돈다.
실행: python3 -m unittest discover -s ai-data/tests  (저장소 루트에서)
"""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import check_org_keys as chk  # noqa: E402
import monthly_set as ms  # noqa: E402

SEED_DIR = AI_DATA.parent / "be" / "cellsure" / "db" / "seed"
VARS = ("org_a", "org_b", "org_c", "org_d", "org_e")


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def write_truth(path, codes_by_org, months=(1, 2)):
    """정답표 모양(파일·사업부코드 열)만 흉내 낸다. 집계 줄처럼 코드가 빈 행도 섞는다."""
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["파일", "사업부코드"])
        w.writeheader()
        for org, code in codes_by_org.items():
            for m in months:
                w.writerow({"파일": ms.file_name(org, m), "사업부코드": code})
                w.writerow({"파일": ms.file_name(org, m), "사업부코드": ""})


FAKE = {org: f"TEST-{i}" for i, org in enumerate(ms.ORGS)}


class KeysFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def keys_text(self, codes):
        return "".join(f"\\set {v} {c}\n" for v, c in zip(VARS, codes))

    def test_psql_키_파일에서_조직_변수를_읽는다(self):
        path = write(self.dir / "keys.psql", "-- 주석\n" + self.keys_text(FAKE.values()))
        self.assertEqual(chk.read_org_keys(path), dict(zip(ms.ORGS, FAKE.values())))

    def test_따옴표로_감싼_코드는_따옴표를_벗긴다(self):
        path = write(self.dir / "keys.psql", self.keys_text(f"'{c}'" for c in FAKE.values()))
        self.assertEqual(chk.read_org_keys(path), FAKE)

    def test_변수가_빠진_키_파일은_오류를_낸다(self):
        path = write(self.dir / "keys.psql", self.keys_text(list(FAKE.values())[:4]))
        with self.assertRaises(ValueError):
            chk.read_org_keys(path)


class TruthCodesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_정답표에서_조직별_사업부코드_집합을_읽고_빈칸은_무시한다(self):
        truth = self.dir / "정답표_첨부1.csv"
        write_truth(truth, FAKE)
        self.assertEqual(chk.read_truth_codes(truth), {o: {c} for o, c in FAKE.items()})

    def test_조직을_알_수_없는_파일명은_오류를_낸다(self):
        truth = self.dir / "정답표_첨부1.csv"
        write(truth, "파일,사업부코드\n임의.xlsx,TEST-0\n")
        with self.assertRaises(ValueError):
            chk.read_truth_codes(truth)


class CompareTest(unittest.TestCase):
    def test_같으면_문제_목록이_비어_있다(self):
        keys = dict(FAKE)
        truth = {o: {c} for o, c in FAKE.items()}
        self.assertEqual(chk.compare(keys, truth), [])

    def test_조직_코드가_다르면_그_조직만_지목하고_코드는_적지_않는다(self):
        keys = dict(FAKE, 조직C="TEST-OTHER")
        truth = {o: {c} for o, c in FAKE.items()}
        problems = chk.compare(keys, truth)
        self.assertEqual(len(problems), 1)
        self.assertIn("조직C", problems[0])
        self.assertNotIn("TEST-OTHER", problems[0])
        self.assertNotIn("TEST-2", problems[0])

    def test_한_조직_파일에_사업부코드가_둘이면_문제로_본다(self):
        truth = {o: {c} for o, c in FAKE.items()}
        truth["조직A"] = {"TEST-0", "TEST-X"}
        self.assertTrue(any("조직A" in p for p in chk.compare(dict(FAKE), truth)))

    def test_두_조직이_같은_코드를_쓰면_문제로_본다(self):
        keys = dict(FAKE, 조직B=FAKE["조직A"])
        truth = {o: {keys[o]} for o in FAKE}
        self.assertTrue(chk.compare(keys, truth))

    def test_정답표에_없는_조직은_문제로_본다(self):
        truth = {o: {c} for o, c in FAKE.items() if o != "조직E"}
        self.assertTrue(any("조직E" in p for p in chk.compare(dict(FAKE), truth)))


class SeedPlaceholderTest(unittest.TestCase):
    """키 파일 없이 실행할 때 쓰는 ORG-A~E 자리표시가 조직A~E와 같은 순서로 이어지는지 본다."""

    def test_최초_등록_SQL의_조직_변수_이름_순서가_생성기와_같다(self):
        sql = (SEED_DIR / "campus_registration.sql").read_text(encoding="utf-8")
        self.assertEqual(chk.sql_org_names(sql), dict(zip(VARS, ms.ORGS)))

    def test_개발_시드의_조직_변수_이름_순서가_생성기와_같다(self):
        sql = (SEED_DIR / "dev_seed.sql").read_text(encoding="utf-8")
        self.assertEqual(chk.sql_org_names(sql), dict(zip(VARS, ms.ORGS)))


if __name__ == "__main__":
    unittest.main()
