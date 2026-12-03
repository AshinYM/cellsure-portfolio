"""조직 키 대조 시험 (CELL-140). 합성 정답표와 BE 최초 등록 SQL·시드의 조직 키가 같은지 본다.

현업 사업부코드는 git에 두지 않으므로 시험은 가짜 코드(TEST-*)로 돈다.
실행: python3 -m unittest discover -s ai-data/tests  (저장소 루트에서)
SeedPlaceholderTest는 ai-data 밖의 be/cellsure/db/seed/*.sql을 읽기 전용으로 본다(없으면 건너뜀).
"""
import contextlib
import csv
import io
import re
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


class DuplicateKeyTest(unittest.TestCase):
    def test_같은_변수가_두_번_나오면_오류를_낸다(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = "".join(f"\\set {v} TEST-{i}\n" for i, v in enumerate(VARS)) + "\\set org_a TEST-9\n"
            path = write(Path(tmp) / "keys.psql", text)
            with self.assertRaises(ValueError):
                chk.read_org_keys(path)


class MainExitCodeTest(unittest.TestCase):
    """CLI 종료코드: 일치 0, 어긋남 1, 인자·읽기 오류 2. 어긋남 출력에 코드 값이 없어야 한다."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.truth = self.dir / "정답표_첨부1.csv"
        write_truth(self.truth, FAKE)

    def keys_file(self, codes):
        return write(self.dir / "keys.psql", "".join(f"\\set {v} {c}\n" for v, c in zip(VARS, codes)))

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = chk.main(["check_org_keys.py", *map(str, args)])
        return code, out.getvalue()

    def test_일치하면_0을_돌려준다(self):
        code, _ = self.run_main(self.keys_file(FAKE.values()), self.truth)
        self.assertEqual(code, 0)

    def test_어긋나면_1을_돌려주고_코드_값은_출력하지_않는다(self):
        codes = list(FAKE.values())
        codes[2] = "TEST-OTHER"
        code, out = self.run_main(self.keys_file(codes), self.truth)
        self.assertEqual(code, 1)
        self.assertIn("조직C", out)
        self.assertNotIn("TEST-", out)

    def test_인자_수가_틀리면_2를_돌려준다(self):
        code, _ = self.run_main(self.truth)
        self.assertEqual(code, 2)

    def test_읽을_수_없는_파일이면_2를_돌려준다(self):
        code, _ = self.run_main(self.dir / "없음.psql", self.truth)
        self.assertEqual(code, 2)


# 자리표시 ORG-A~E, psql 변수 org_a~e, 기본 조직명 조직A~E, 선택 조직명 변수 org_a_name~org_e_name 4열을 함께 검증한다.
SEED_ROW = re.compile(
    r"\('(ORG-[A-E])',\s*:'(org_[a-e])',\s*'(조직[A-E])',\s*NULLIF\(:'(org_[a-e])_name',\s*''\)\)"
)


class SeedPlaceholderTest(unittest.TestCase):
    """BE 시드 SQL(`be/cellsure/db/seed/`)을 읽기 전용으로 본다. BE가 서식을 바꾸면 여기서 깨진다."""

    def read_seed(self, name):
        path = SEED_DIR / name
        if not path.exists():
            self.skipTest(f"BE 시드 파일이 없습니다: {name}")
        return path.read_text(encoding="utf-8")

    def expected_rows(self):
        return [(f"ORG-{o[-1]}", v, o, v) for v, o in zip(VARS, ms.ORGS)]

    def test_최초_등록_SQL의_자리표시_변수_조직이름이_같은_순서로_이어진다(self):
        found = SEED_ROW.findall(self.read_seed("campus_registration.sql"))
        self.assertEqual(found, self.expected_rows())

    def test_개발_시드의_변수_조직이름이_같은_순서로_이어진다(self):
        found = SEED_ROW.findall(self.read_seed("dev_seed.sql"))
        self.assertEqual(found, self.expected_rows())

    def test_어긋난_조직_순서와_4번째_열_불일치_쓰레기_문자열을_걸러낸다(self):
        swapped = "('ORG-B', :'org_a', '조직A', NULLIF(:'org_a_name', ''))"
        self.assertEqual(SEED_ROW.findall(swapped), [("ORG-B", "org_a", "조직A", "org_a")])

        wrong_name_var = "('ORG-A', :'org_a', '조직A', NULLIF(:'org_b_name', ''))"
        self.assertEqual(SEED_ROW.findall(wrong_name_var), [("ORG-A", "org_a", "조직A", "org_b")])

        garbage_fourth_col = "('ORG-A', :'org_a', '조직A', 'GARBAGE')"
        self.assertEqual(SEED_ROW.findall(garbage_fourth_col), [])


if __name__ == "__main__":
    unittest.main()
