"""다조직·재제출 시나리오 시험. 엑셀·CSV 없이 dict만 쓴다."""
import subprocess
import sys
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import generate_synthetic_opex as gen  # noqa: E402
import scenario_set as ss  # noqa: E402


def org_ctx(n=3):
    rows = []
    for b in range(n):
        for h in range(2):
            rows.append((f"B{b}", f"사업부{b}", f"H{b}{h}", f"본부{b}{h}", f"T{b}{h}", f"팀{b}{h}"))
    return {"org": rows}


def v2_data():
    vals = {"opex": [{"25A": {4: 110}, "26AE": {9: 120}}], "rev": []}
    return {"ver": "v2", "file": "x.xlsx", "boundary": 9, "vals": vals, "p_cell": (8, "메모"),
            "team_override": (7, "HQ"), "planted": [{"m": 9}], "controls": [{"m": 10}],
            "fixed": {"sheet": "opex", "i": 0, "blk": "25A", "m": 4, "old": 100, "new": 110}}


class ScenarioTest(unittest.TestCase):
    def test_조직_세_곳이고_파일_일곱_개다(self):
        self.assertEqual(ss.ORGS, ("조직A", "조직B", "조직C"))
        files = [ss.file_name(o, v) for o, v in ss.file_plan()]
        self.assertEqual(len(files), 7)
        self.assertEqual(len(set(files)), 7)
        self.assertIn("합성_첨부1_조직B_v2r.xlsx", files)
        self.assertNotIn("합성_첨부1_조직A_v2r.xlsx", files)

    def test_파일_이름에_조직과_버전이_들어간다(self):
        self.assertEqual(ss.file_name("조직A", "v1"), "합성_첨부1_조직A_v1.xlsx")

    def test_재제출본은_오류_사례를_고치고_갭은_유지한다(self):
        v2 = v2_data()
        r = ss.resubmit(v2)
        self.assertEqual(r["ver"], "v2r")
        self.assertIsNone(r["p_cell"])
        self.assertIsNone(r["team_override"])
        self.assertIsNone(r["fixed"])
        self.assertEqual(r["vals"]["opex"][0]["25A"][4], 100)         # 확정값 변동을 되돌림
        self.assertEqual(r["planted"], v2["planted"])
        self.assertEqual(r["controls"], v2["controls"])

    def test_재제출본을_만들어도_원본은_바뀌지_않는다(self):
        v2 = v2_data()
        ss.resubmit(v2)
        self.assertEqual(v2["vals"]["opex"][0]["25A"][4], 110)
        self.assertEqual(v2["ver"], "v2")
        self.assertIsNotNone(v2["p_cell"])

    def test_조직별_버전_목록은_재제출_조직만_세_개다(self):
        v1, v2 = dict(v2_data(), ver="v1"), v2_data()
        names = {o: [d["ver"] for d in ss.org_versions(o, v1, v2)] for o in ss.ORGS}
        self.assertEqual(names["조직A"], ["v1", "v2"])
        self.assertEqual(names["조직B"], ["v1", "v2", "v2r"])
        self.assertEqual(names["조직C"], ["v1", "v2"])
        self.assertEqual(ss.org_versions("조직B", v1, v2)[2]["file"], "합성_첨부1_조직B_v2r.xlsx")


class PickOrgTest(unittest.TestCase):
    def test_조직마다_다른_사업부를_고른다(self):
        codes = [gen._pick_org(org_ctx(), k)[0] for k in range(3)]
        self.assertEqual(codes, ["B0", "B1", "B2"])

    def test_기본값은_첫_사업부로_기존_결과와_같다(self):
        self.assertEqual(gen._pick_org(org_ctx())[0], "B0")

    def test_사업부가_모자라면_알린다(self):
        with self.assertRaises(SystemExit):
            gen._pick_org(org_ctx(2), 2)

    def test_생성기_모듈은_불러올_때_폐기된_S01_구성을_읽지_않는다(self):
        # 모든 세트가 generate_synthetic_opex를 import하므로, S01 전용 scenario_set은 main() 안에서만 가져온다.
        code = f"import sys; sys.path.insert(0, {str(AI_DATA)!r}); import generate_synthetic_opex; print('scenario_set' in sys.modules)"

        # -I는 사용자 site-packages를 꺼서 `pip install --user openpyxl` 환경에서 하위 프로세스가 openpyxl을 못 찾는다
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)

        self.assertEqual(result.stdout.strip(), "False")


if __name__ == "__main__":
    unittest.main()
