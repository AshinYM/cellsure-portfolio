"""9장: 부서 등록부. 부서마다 부서 Agent를 하나씩 두기 위한 '조직 → 이름·담당자·원장·Agent 주소' 표.

이름은 첨부1 엑셀의 '조직코드' 시트(사업부코드·사업부명·실본부·팀)에서, 담당자·원장은 BE에서 가져온다.
  BE 조직 organization_key == 엑셀 사업부코드  →  사업부명, 실본부 수, 팀 수
  BE /users memberships(PRIMARY)              →  그 조직의 부서 담당자(부서 Agent가 대신하는 사람)
  BE /ledgers                                 →  그 조직의 원장

사업부코드는 실제 형식 코드라 Git에 넣지 않는다. 등록부는 실행 때 만들어 var/departments.json(.gitignore)에만 둔다.

  python -m cellsure_ax.departments <첨부1 엑셀> [--planner 1361]   → var/departments.json
"""

import argparse
import json
import os
import re
import zipfile
from pathlib import Path

from .cellsure_api import CellSureApi

REGISTRY_PATH = Path(os.environ.get("AX_DEPARTMENTS",
                                    Path(__file__).resolve().parent.parent / "var" / "departments.json"))
ORG_SHEET = "조직코드"
HEADER = ("사업부코드", "사업부명", "실본부코드", "실본부명", "팀코드", "팀명")


# ---- 엑셀 조직코드 시트(표준 라이브러리만: xlsx = zip 안의 XML) -----------------

def _sheet_rows(xlsx_path, sheet_name):
    with zipfile.ZipFile(xlsx_path) as z:
        wb = z.read("xl/workbook.xml").decode()
        rels = z.read("xl/_rels/workbook.xml.rels").decode()
        rid = re.search(rf'<sheet [^>]*name="{sheet_name}"[^>]*r:id="([^"]+)"', wb)
        if not rid:
            raise ValueError(f"'{sheet_name}' 시트가 없습니다.")
        target = re.search(rf'<Relationship [^>]*Id="{rid.group(1)}"[^>]*Target="([^"]+)"', rels) \
            or re.search(rf'<Relationship [^>]*Target="([^"]+)"[^>]*Id="{rid.group(1)}"', rels)
        xml = z.read("xl/" + target.group(1).lstrip("/").removeprefix("xl/")).decode()
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S):
                strings.append("".join(re.findall(r"<t[^>]*>([^<]*)</t>", si)))
    for _, body in re.findall(r'<row r="(\d+)"[^>]*>(.*?)</row>', xml, re.S):
        row = {}
        for col, attrs, value in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(?:.*?<v>([^<]*)</v>)?.*?</c>)',
                                            body, re.S):
            if value:
                row[col] = strings[int(value)] if 't="s"' in attrs else value
        yield row


def read_divisions(xlsx_path):
    """조직코드 시트 → {사업부코드: {name, headquarters:[실본부명], team_count}}. 머리글 줄을 찾아 그 아래만 읽는다."""
    divisions, columns = {}, None
    for row in _sheet_rows(xlsx_path, ORG_SHEET):
        if columns is None:
            by_value = {v: c for c, v in row.items()}
            if all(h in by_value for h in HEADER[:2]):
                columns = {h: by_value.get(h) for h in HEADER}
            continue
        code = row.get(columns["사업부코드"])
        if not code:
            continue
        d = divisions.setdefault(code, {"name": row.get(columns["사업부명"]), "headquarters": [], "team_count": 0})
        hq = row.get(columns["실본부명"])
        if hq and hq not in d["headquarters"]:
            d["headquarters"].append(hq)
        d["team_count"] += 1
    if columns is None:
        raise ValueError(f"'{ORG_SHEET}' 시트에서 머리글({', '.join(HEADER[:2])})을 찾지 못했습니다.")
    return divisions


# ---- 등록부 만들기 -----------------------------------------------------------

def build(divisions, organizations, users, ledgers):
    """BE 조직마다 부서 한 줄. 엑셀에 없는 조직은 BE 조직명만으로 둔다(이름이 비지 않게)."""
    primary = {}
    for u in users:
        if u["user"]["app_user_role"] != "ORG_MEMBER" or not u["user"]["app_user_active"]:
            continue
        for m in u["memberships"]:
            if m["organization_member_active"] and m["organization_member_responsibility"] == "PRIMARY":
                primary.setdefault(m["organization_id"], u["user"]["app_user_id"])
    departments = []
    for org in organizations:
        if not org["organization_active"]:
            continue
        division = divisions.get(org["organization_key"])
        departments.append({
            "slug": org["organization_id"],
            "organization_id": org["organization_id"],
            "organization_key": org["organization_key"],
            "organization_name": org["organization_name"],
            "division_name": division and division["name"],
            "headquarters": division["headquarters"] if division else [],
            "team_count": division["team_count"] if division else 0,
            "user_id": primary.get(org["organization_id"]),
            "ledger_ids": [l["ledger_id"] for l in ledgers if l["organization_id"] == org["organization_id"]],
        })
    return departments


def display_name(dept):
    if dept.get("division_name"):
        return f"{dept['division_name']} ({dept['organization_name']})"
    return dept["organization_name"]


def save(departments, path=REGISTRY_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(departments, ensure_ascii=False, indent=2), encoding="utf-8")


def load(path=REGISTRY_PATH):
    if not Path(path).exists():
        raise FileNotFoundError(f"부서 등록부가 없습니다: {path}. python -m cellsure_ax.departments <엑셀>로 만드세요.")
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---- 라우팅: 버전 → 원장 → 조직 → 부서 Agent ---------------------------------

def for_ledger(departments, ledger_id):
    return next((d for d in departments if str(ledger_id) in d["ledger_ids"]), None)


def for_version(api: CellSureApi, departments, document_version_id):
    ledger_id = api.get(f"/versions/{document_version_id}/gaps")["version"]["ledger_id"]
    return for_ledger(departments, ledger_id)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("xlsx", help="조직코드 시트가 있는 첨부1 엑셀")
    p.add_argument("--planner", default=os.environ.get("AX_PLANNER_USER_ID", "1361"))
    p.add_argument("--year", default="2026")
    a = p.parse_args()
    api = CellSureApi(a.planner)
    departments = build(read_divisions(a.xlsx), api.get("/organizations"), api.get("/users"),
                        api.get(f"/ledgers?ledger_planning_year={a.year}"))
    save(departments)
    print(f"부서 {len(departments)}개 → {REGISTRY_PATH}")
    for d in departments:   # 사업부코드는 화면에도 찍지 않는다
        print(f"  /dept/{d['slug']}/  {display_name(d)}  실본부 {len(d['headquarters'])}·팀 {d['team_count']}"
              f"  담당자 {d['user_id'] or '없음'}  원장 {d['ledger_ids']}")


if __name__ == "__main__":
    main()
