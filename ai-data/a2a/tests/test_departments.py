"""9장: 부서 등록부 시험. 조직코드 시트 읽기·BE 조직과 맞추기·버전 → 부서 라우팅(가짜 코드만 쓴다)."""

import tempfile
import unittest
import zipfile
from pathlib import Path

from cellsure_ax import departments, planner_notify

HEAD = ("사업부코드", "사업부명", "실본부코드", "실본부명", "팀코드", "팀명")
ROWS = [("X01", "사업부가", "H1", "실본부가", "T1", "팀가"),
        ("X01", "사업부가", "H1", "실본부가", "T2", "팀나"),
        ("X01", "사업부가", "H2", "실본부나", "T3", "팀다"),
        ("X02", "사업부나", "H3", "실본부다", "T4", "팀라")]


def make_xlsx(path):
    strings, cells_xml = [], []
    def s(v):
        if v not in strings:
            strings.append(v)
        return strings.index(v)
    table = [("■ Fund Center",)] + [HEAD] + ROWS
    for r, row in enumerate(table, start=1):
        cells = "".join(f'<c r="{"ABCDEF"[i]}{r}" t="s"><v>{s(v)}</v></c>' for i, v in enumerate(row))
        cells_xml.append(f'<row r="{r}">{cells}</row>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="답안지" sheetId="1" r:id="rId1"/>'
                                      '<sheet name="조직코드" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData/></worksheet>")
        z.writestr("xl/worksheets/sheet2.xml", f"<worksheet><sheetData>{''.join(cells_xml)}</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml",
                   "<sst>" + "".join(f"<si><t>{v}</t></si>" for v in strings) + "</sst>")


def org(oid, key, name, active=True):
    return {"organization_id": oid, "organization_key": key, "organization_name": name, "organization_active": active}


def user(uid, role, org_id=None, resp="PRIMARY"):
    ms = [{"organization_id": org_id, "organization_member_active": True,
           "organization_member_responsibility": resp}] if org_id else []
    return {"user": {"app_user_id": uid, "app_user_role": role, "app_user_active": True}, "memberships": ms}


class DepartmentsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.xlsx = Path(self.tmp.name) / "첨부1.xlsx"
        make_xlsx(self.xlsx)

    def tearDown(self):
        self.tmp.cleanup()

    def test_조직코드_시트에서_사업부별_이름과_규모를_읽는다(self):
        d = departments.read_divisions(self.xlsx)
        self.assertEqual(d["X01"], {"name": "사업부가", "headquarters": ["실본부가", "실본부나"], "team_count": 3})
        self.assertEqual(d["X02"]["name"], "사업부나")

    def test_BE_조직마다_부서_하나_담당자와_원장을_붙인다(self):
        depts = departments.build(
            departments.read_divisions(self.xlsx),
            [org("1", "X01", "조직가"), org("2", "Z99", "조직엑셀없음"), org("3", "X02", "꺼진조직", active=False)],
            [user("10", "PLANNER"), user("11", "ORG_MEMBER", "1", "BACKUP"), user("12", "ORG_MEMBER", "1")],
            [{"ledger_id": "100", "organization_id": "1"}, {"ledger_id": "200", "organization_id": "2"}])
        self.assertEqual([d["organization_id"] for d in depts], ["1", "2"])   # 비활성 조직 제외
        self.assertEqual(depts[0]["user_id"], "12")                         # PRIMARY 담당자만
        self.assertEqual(departments.display_name(depts[0]), "사업부가 (조직가)")
        self.assertEqual(departments.display_name(depts[1]), "조직엑셀없음")
        self.assertIsNone(depts[1]["user_id"])
        self.assertEqual(departments.for_ledger(depts, "200")["organization_id"], "2")

    def test_반려_알림은_버전의_원장_부서_Agent로_간다(self):
        depts = [{"slug": "1", "ledger_ids": ["100"], "organization_name": "조직가", "division_name": None},
                 {"slug": "2", "ledger_ids": ["200"], "organization_name": "조직나", "division_name": None}]

        class FakeApi:
            def get(self, path):
                return {"version": {"ledger_id": "200" if path == "/versions/55/gaps" else "999"}}
        url, dept = planner_notify.dept_agent_url("55", depts, FakeApi())
        self.assertTrue(url.endswith("/dept/2"))
        with self.assertRaises(LookupError):   # 모르는 원장이면 아무 부서에나 보내지 않는다
            planner_notify.dept_agent_url("56", depts, FakeApi())

    def test_조직코드_시트가_없으면_분명히_실패한다(self):
        bad = Path(self.tmp.name) / "bad.xlsx"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="답안지" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
        with self.assertRaises(ValueError):
            departments.read_divisions(bad)


if __name__ == "__main__":
    unittest.main()
