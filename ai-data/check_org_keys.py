#!/usr/bin/env python3
"""
조직 키 대조 (CELL-140): 합성 정답표의 사업부코드가 BE 최초 등록 키 파일과 같은지 본다.

    python3 check_org_keys.py <db/seed/.env.org-keys.psql> <정답표_첨부1.csv>

- 키 파일: BE `campus_registration.sql`·`dev_seed.sql`이 먼저 읽는 psql 변수 파일(`\\set org_a <코드>` 다섯 줄)
- 정답표: `generate_monthly_set.py`가 만든 S02 `정답표_첨부1.csv`(`파일`·`사업부코드` 열)
- 사업부코드는 현업 코드라 출력하지 않는다. 어느 조직이 어긋났는지만 알린다(docs/security.md).
- 코드 없이 확인되는 부분(SQL의 조직 변수와 조직 이름 순서)은 tests/test_org_keys.py가 본다.
"""
import csv
import re
import sys
from pathlib import Path

from monthly_set import ORGS

ORG_VARS = ("org_a", "org_b", "org_c", "org_d", "org_e")
SET_LINE = re.compile(r"^\\set\s+(org_[a-e])\s+(\S+)\s*$")
FILE_ORG = re.compile(r"_(조직[A-E])_")
# campus_registration.sql: ('ORG-A', :'org_a', '조직A') / dev_seed.sql: (:'org_a', 'TEAM', '조직A')
SQL_ORG = re.compile(r":'(org_[a-e])'[^()]*?'(조직[A-E])'")


def read_org_keys(path: Path) -> dict:
    """키 파일 → {조직 이름: 코드}. 다섯 조직이 모두 없으면 ValueError"""
    found = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = SET_LINE.match(line.strip())
        if m:
            found[m.group(1)] = m.group(2).strip("'\"")
    missing = [v for v in ORG_VARS if v not in found]
    if missing:
        raise ValueError(f"키 파일에 {', '.join(missing)} 줄이 없습니다")
    return {org: found[var] for var, org in zip(ORG_VARS, ORGS)}


def read_truth_codes(path: Path) -> dict:
    """정답표 → {조직 이름: {사업부코드...}}. 빈 칸은 무시하고, 조직을 못 읽는 파일명은 ValueError"""
    codes = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            m = FILE_ORG.search(row["파일"])
            if not m:
                raise ValueError(f"파일명에서 조직을 읽을 수 없습니다: {row['파일']}")
            codes.setdefault(m.group(1), set())
            if row["사업부코드"]:
                codes[m.group(1)].add(row["사업부코드"])
    return codes


def compare(keys: dict, truth: dict) -> list:
    """어긋난 점의 설명 목록(코드 값은 적지 않는다). 비어 있으면 일치"""
    problems = []
    for org in ORGS:
        found = truth.get(org)
        if not found:
            problems.append(f"{org}: 정답표에 사업부코드가 없습니다")
        elif len(found) > 1:
            problems.append(f"{org}: 정답표 한 조직에 사업부코드가 {len(found)}개입니다")
        elif found != {keys[org]}:
            problems.append(f"{org}: 키 파일의 코드가 정답표의 사업부코드와 다릅니다")
    if len(set(keys.values())) < len(keys):
        problems.append("키 파일에서 서로 다른 조직이 같은 코드를 씁니다")
    return problems


def sql_org_names(sql_text: str) -> dict:
    """SQL의 `org_x` 변수 → 조직 이름. 자리표시 ORG-A~E와 조직A~E의 짝을 확인할 때 쓴다"""
    return dict(SQL_ORG.findall(sql_text))


def main(argv: list) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    try:
        problems = compare(read_org_keys(argv[1]), read_truth_codes(argv[2]))
    except (OSError, ValueError, KeyError) as e:
        print(f"확인하지 못했습니다: {e}")
        return 2
    for p in problems:
        print(p)
    print("조직 키가 일치합니다" if not problems else f"어긋난 항목 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
