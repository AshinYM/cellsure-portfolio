#!/usr/bin/env python3
"""
CellSure 합성 샘플 생성 스크립트  (규칙 문서 v0.2 통합본 기준 / CELL-71)

한 번 돌리면 (SR-K1: 정답표를 먼저 만들고, 그 값으로 엑셀을 만든다)
    out/정답표_첨부1.csv           칸 단위 정답표 (조직 3곳 × v1, v2 + 조직B 재제출본 v2r)
    out/정답표_집계_첨부1.csv      집계(합계) 갭 정답표 (SR-K9)
    out/합성_첨부1_조직{A,B,C}_v1.xlsx   경계월 8월 (연초 기준선으로 승인하는 버전)
    out/합성_첨부1_조직{A,B,C}_v2.xlsx   경계월 9월 (갭·대조군·오류 사례 포함)
    out/합성_첨부1_조직B_v2r.xlsx        반려 뒤 재제출본 (v2에서 오류 사례만 고침)
가 만들어진다. 조직·파일 구성은 scenario_set.py에 있다.

재계산 (SR-S10): 만든 xlsx는 openpyxl이 계산 결과를 비워 두므로, **엑셀에서 한 번 열고 저장**해야 완성본이다.
그 뒤에는 파이썬으로 다시 저장하지 말고 읽기만 한다.
    python generate_synthetic_opex.py verify out/합성_첨부1_조직A_v1.xlsx v1

준비물 (규칙 SR-S8: CELLSURE 저장소 밖 sk-final-project 폴더):
    {DATA_DIR}/template/  보호를 해제한 첨부1 사본 (코드표 3개 시트도 이 파일에서 읽는다)
    {DATA_DIR}/out/       결과 (git에 올리지 않는다)
환경 변수: CELLSURE_DATA_DIR(기본 현재 폴더), CELLSURE_TEMPLATE(기본 template/첨부1_보호해제.xlsx)
갭 임계(금액·변동률)는 이 폴더의 threshold_profile.json에서 읽는다 (B 소유, profile_loader.py).

    pip install openpyxl
    python generate_synthetic_opex.py
"""

import csv
import os
import random
import sys
from collections import defaultdict
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl.styles.colors import Color
from openpyxl.utils import get_column_letter as L

from basis_text import make_basis
from answer_key_columns import NEW_AGG_COLS, NEW_CSV_COLS, finish_aggregate, finish_row
from profile_loader import load_profile

# =============================================================
# 0. 설정 (금액 규칙 값은 여기 한곳에 모은다: SR-A4)
# =============================================================
DATA_DIR = Path(os.environ.get("CELLSURE_DATA_DIR", "."))
TEMPLATE = Path(os.environ.get("CELLSURE_TEMPLATE", DATA_DIR / "template" / "첨부1_보호해제.xlsx"))
OUT_DIR = DATA_DIR / "out"

SEED = 42                          # SR-S6: 같은 입력이면 같은 결과
BOUNDARY = {"v1": 8, "v2": 9}      # SR-P8: 경계월(마지막 실적 월)
AGG_MONTH = 8                      # SR-G17: 집계 시험 월 (제안: 마지막 실적 월)
PROFILE_PATH = Path(__file__).resolve().parent / "threshold_profile.json"   # I-3 (B 소유, A는 읽기만)
PROFILE = load_profile(PROFILE_PATH)

YEAR_COEF = {"25A": 1.00, "26P": 1.03, "27P": 1.06}          # SR-A3, 4.4 계수 표
def month_coef(m): return 1 + 0.01 * (m - 1)

# 줄별 (역할, 월 기준액(천원), 편차 크기). 기준액은 10,000~500,000 안 (SR-A3, SR-V18)
OPEX_LINES = [
    ("AGG_GAP", 260_000, 0.03), ("AGG_GAP", 280_000, 0.03), ("AGG_GAP", 300_000, 0.03),   # 집계 갭 3줄
    ("AGG_CTRL", 200_000, 0.03), ("AGG_CTRL", 200_000, 0.03),                           # 집계 대조군 2줄
    ("SOLO", 360_000, 0.0213), ("SOLO", 300_000, 0.0187), ("SOLO", 450_000, 0.0114),    # 서로 다른 계정 3줄
]
REV_LINES = [("SOLO", 500_000, 0.0231), ("SOLO", 300_000, 0.0192), ("SOLO", 360_000, 0.0208),
             ("SOLO", 270_000, 0.0105), ("SOLO", 270_000, 0.0113)]

# v2 변경: (시트, 줄, 월, 변화율, 크기 표시)  '26 실적·추정 블록의 칸 (SR-G5, SR-G16)
GAP_CELLS = [
    ("opex", 5, 9, +0.065, "임계 바로 위"), ("opex", 6, 9, -0.12, "중간"), ("opex", 7, 10, +0.25, "큰"),
    ("rev", 0, 11, -0.20, "큰"), ("rev", 1, 12, +0.10, "중간"), ("rev", 2, 10, -0.065, "임계 바로 위"),
]
CONTROL_CELLS = [("rev", 3, 10, +0.035), ("rev", 4, 11, -0.035)]          # 의도 대조군 (SR-G15)
FIXED_CHANGE = ("opex", 5, "25A", 4, +0.10)       # 확정값 변동: '25 실적(마감) 한 칸 (SR-G9 ③)
SPECIAL = {                                        # '25 실적 블록의 특수 칸 (SR-A6, SR-A7)
    ("opex", 5, 3): "neg", ("opex", 6, 10): "neg", ("opex", 7, 6): "zero", ("opex", 7, 11): "blank",
}
ERR_P_LINE = 2        # 오류 ①: P열 입력을 넣는 OpEx 줄
ERR_TEAM_LINE = 7     # 오류 ②: 팀Code 칸에 실본부코드를 넣는 OpEx 줄

# 시트·열 구조 (규칙 3.2)
SH_ANS, SH_REV, SH_OPEX = "답안지_IFRS15後", "매출_세부_IFRS15後", "OpEx_세부_IFRS15後"
SH_ORG, SH_BUD, SH_TASK = "조직코드", "예산코드", "실행과제코드"
OPEX_BLOCKS = ["25A", "26P", "26AE", "27P", "27E"]
REV_BLOCKS = ["25A", "26P", "26AE", "27P"]
OPEX_ROWS, REV_ROWS = (6, 375), (5, 39)
OPEX_COL0, REV_COL0, ANS_COL0, WIDTH = 17, 8, 9, 14      # Q, H, I
OPEX_INPUT_COLS = {"team": 6, "task": 8, "budget": 10, "mgr": 14, "basis": 15}   # F,H,J,N,O
REV_INPUT_COLS = {"org": 1, "mgr": 5, "basis": 6}                                 # A,E,F
ERR_P_COL = 16                                                                    # P
BLOCK_YEAR = {"25A": 2025, "26P": 2026, "26AE": 2026, "27P": 2027, "27E": 2027}
BLOCK_TYPE = {"25A": "실적", "26P": "계획", "26AE": "실적·추정", "27P": "계획", "27E": "추정"}

CSV_COLS = ["버전", "파일", "시트", "셀", "사업부코드", "팀코드", "예산코드", "계정", "기간", "값 유형", "칸 종류",
            "값", "단위", "억원 환산", "기대 상태", "사례 종류", "비교 기준 값", "변동 금액", "변동률",
            "gap_type", "compare_value_type", "프로파일 ID", "대조군 구분", "수기 검수", "비고"]
AGG_COLS = ["버전", "시트", "판정 층", "사업부코드", "계정명", "기간", "값 유형", "계획 합계(천원)",
            "해당 값 합계(천원)", "변동 금액", "변동률", "구성 셀", "프로파일 ID", "역할", "갭 여부", "비고"]
CSV_COLS += NEW_CSV_COLS          # 새 열은 뒤에만 붙인다 (I-1: 기존 열 이름·순서 유지)
AGG_COLS += NEW_AGG_COLS


# =============================================================
# 1. 템플릿 읽기 (코드표 3개 시트와 답안지 라벨을 이 파일에서 읽는다)
# =============================================================
def read_template(path):
    if not Path(path).exists():
        raise SystemExit(f"템플릿이 없습니다: {path}")
    wb = openpyxl.load_workbook(path)
    org = []
    for r in range(3, wb[SH_ORG].max_row + 1):
        v = [wb[SH_ORG].cell(r, c).value for c in range(1, 7)]
        if v[4]:
            org.append(tuple("" if x is None else str(x) for x in v))     # 사업부코드·명, 실본부코드·명, 팀코드·명
    bud = wb[SH_BUD]
    first = {}                                         # VLOOKUP은 코드의 첫 줄만 쓴다
    names = {}                                         # 예산코드 → 예산명칭 (산출근거 문장용, CELL-73)
    for r in range(3, 319):
        a = bud.cell(r, 1).value
        if isinstance(a, int) or (isinstance(a, str) and a.isdigit()):
            first.setdefault(int(a), (bud.cell(r, 3).value, str(bud.cell(r, 4).value or "").strip()))
            names.setdefault(int(a), str(bud.cell(r, 2).value or "").strip())
    hdr = next(r for r in range(300, bud.max_row + 1) if bud.cell(r, 1).value == "소분류")
    tier = {bud.cell(r, 1).value for r in range(hdr + 1, bud.max_row + 1) if bud.cell(r, 1).value}
    ans = wb[SH_ANS]
    e_rows, d_rows = defaultdict(list), defaultdict(list)
    for r in range(49, 202):
        if ans.cell(r, 5).value:
            e_rows[ans.cell(r, 5).value].append(r)
    for r in range(12, 42):
        if ans.cell(r, 4).value:
            d_rows[ans.cell(r, 4).value].append(r)
    tasks = [str(wb[SH_TASK].cell(r, 1).value) for r in range(3, wb[SH_TASK].max_row + 1)
             if wb[SH_TASK].cell(r, 1).value]
    rev_cats = {r: wb[SH_REV].cell(r, 2).value for r in range(REV_ROWS[0], REV_ROWS[1] + 1)}
    # SR-C7(148개 코드): 첫 줄의 실적집계기준이 계층표와 답안지 라벨(1번만 나옴)에 모두 있고 구분이 있는 코드
    n148 = sum(1 for c, (a, g) in first.items() if a in tier and a in e_rows)            # SR-C7: 148개
    ok = {c: (a, g) for c, (a, g) in first.items()                                          # 그중 추가 안전 장치
          if a in tier and len(e_rows.get(a, [])) == 1 and g}
    return dict(org=org, ok=ok, e_rows=e_rows, d_rows=d_rows, tasks=tasks, rev_cats=rev_cats,
                names=names, n_codes=len(first), n148=n148)


# =============================================================
# 2. 줄 구성 (SR-C, SR-G17)
# =============================================================
def _pick_org(ctx, k=0):
    """k번째 사업부 하나와 줄에 쓸 팀 3개를 고른다 (난수 없음)."""
    bu = {}
    for b, bn, h, hn, t, tn in ctx["org"]:
        bu.setdefault(b, {"name": bn, "hq": defaultdict(list)})["hq"][h].append(t)
    eligible = sorted(b for b, d in bu.items() if len(d["hq"]) >= 2 and
                      sum(len(v) for v in d["hq"].values()) >= 2)           # SR-V21
    if k >= len(eligible):
        raise SystemExit(f"조건을 만족하는 사업부가 {len(eligible)}개뿐이라 {k + 1}번째를 고를 수 없습니다")
    b_code = eligible[k]
    hq = bu[b_code]["hq"]
    hq_codes = sorted(hq)
    teams = [hq[hq_codes[0]][0], hq[hq_codes[1]][0]]
    extra = [t for h in hq_codes[:2] for t in hq[h] if t not in teams]
    teams.append(extra[0] if extra else teams[0])
    team_hq = {t: h for h, ts in hq.items() for t in ts}
    all_teams = {t for ts in hq.values() for t in ts}
    return b_code, bu[b_code]["name"], teams, team_hq, all_teams


def _pick_budget_codes(ctx, rng):
    by_acct = defaultdict(list)
    for c, (a, g) in sorted(ctx["ok"].items()):
        by_acct[a].append(c)
    for _ in range(500):                       # 구분 2종 이상이 될 때까지 (결정적)
        accts3 = sorted(a for a, v in by_acct.items() if len(v) >= 3)
        acct_a = rng.choice(accts3)
        acct_b = rng.choice(sorted(a for a, v in by_acct.items() if len(v) >= 2 and a != acct_a))
        solo_pool = sorted(a for a in by_acct if a not in (acct_a, acct_b))
        solo = rng.sample(solo_pool, 3)
        codes = rng.sample(by_acct[acct_a], 3) + rng.sample(by_acct[acct_b], 2) + \
            [rng.choice(by_acct[a]) for a in solo]
        if len({ctx["ok"][c][1] for c in codes}) >= 2 and len(set(codes)) == 8:
            return codes
    raise SystemExit("조건을 만족하는 예산코드 조합을 찾지 못했습니다")


def _pick_revenue_rows(ctx, rng):
    """매출: 양식의 35줄 중 서로 다른 관리분류 5줄"""
    rows = sorted(ctx["rev_cats"])
    rng.shuffle(rows)
    chosen, seen = [], set()
    for r in rows:
        cat = ctx["rev_cats"][r]
        if cat not in seen and cat in ctx["d_rows"]:
            seen.add(cat); chosen.append(r)
        if len(chosen) == 5:
            break
    return sorted(chosen)


def make_plan(ctx, k=0):
    rng = random.Random(SEED + k)
    b_code, bu_name, teams, team_hq, all_teams = _pick_org(ctx, k)
    codes = _pick_budget_codes(ctx, rng)
    lines = []
    for i, (role, base, size) in enumerate(OPEX_LINES):
        lines.append(dict(role=role, base=base, size=size, budget=codes[i], acct=ctx["ok"][codes[i]][0],
                          name=ctx["names"].get(codes[i]) or ctx["ok"][codes[i]][0],
                          gubun=ctx["ok"][codes[i]][1], team=teams[i % len(teams)],
                          task=rng.choice(ctx["tasks"]), mgr=f"담당자{i + 1}"))
    chosen = _pick_revenue_rows(ctx, rng)
    rev = [dict(role=role, base=base, size=size, row=chosen[i], cat=ctx["rev_cats"][chosen[i]],
                mgr=f"담당자{i + 9}") for i, (role, base, size) in enumerate(REV_LINES)]
    err_hq = team_hq[lines[ERR_TEAM_LINE]["team"]]
    assert err_hq not in all_teams and err_hq not in {t for t in ctx["org"] for t in t[4:5]}
    return dict(bu_code=b_code, bu_name=bu_name, lines=lines, rev=rev, err_hq=err_hq)


# =============================================================
# 3. 금액 만들기 (SR-A3, SR-A13) — 난수 없음
# =============================================================
def pat(line_no, month):                 # 줄 번호와 월로 정해지는 -1·0·+1 패턴
    return ((line_no + month) % 3) - 1


def deviation(line, idx, month, sheet, agg_months=(AGG_MONTH,)):
    """'26 실적·추정(및 '27 추정)의 같은 달 계획 대비 편차율. 집계 시험 줄은 월별 부호를 직접 지정(SR-A13 예외)."""
    role = line["role"]
    if role == "AGG_GAP":
        return line["size"] if month in agg_months else 0.0
    if role == "AGG_CTRL":
        return (line["size"] if idx == 3 else -line["size"]) if month in agg_months else 0.0
    return pat(idx + 1, month) * line["size"]


def build_values(plan):
    """값(천원 정수 또는 None) — v1과 v2의 기본 값. 경계월은 값이 아니라 값 유형만 바꾼다."""
    vals = {"opex": [], "rev": []}
    for sheet, lines, blocks in (("opex", plan["lines"], OPEX_BLOCKS), ("rev", plan["rev"], REV_BLOCKS)):
        for i, line in enumerate(lines):
            blk_vals = {}
            for blk in blocks:
                d = {}
                for m in range(1, 13):
                    if blk in YEAR_COEF:
                        v = round(line["base"] * YEAR_COEF[blk] * month_coef(m))
                    elif blk == "26AE":
                        p = round(line["base"] * YEAR_COEF["26P"] * month_coef(m))
                        v = round(p * (1 + deviation(line, i, m, sheet)))
                    else:                                    # '27 추정 (제안, U-20)
                        p = round(line["base"] * YEAR_COEF["27P"] * month_coef(m))
                        dev = 0.0 if line["role"] != "SOLO" else deviation(line, i, m, sheet)
                        v = round(p * (1 + dev))
                    d[m] = v
                blk_vals[blk] = d
            vals[sheet].append(blk_vals)
    for (sheet, i, m), kind in SPECIAL.items():
        v = vals[sheet][i]["25A"][m]
        vals[sheet][i]["25A"][m] = {"neg": -v, "zero": 0, "blank": None}[kind]
    return vals


def plan_value(line, blk, m):
    return round(line["base"] * YEAR_COEF[blk] * month_coef(m))


def basis_of(line):
    """줄의 산출근거 문장 (CELL-73). 계획 블록만 보므로 버전·월에 무관하다(SR-P10, SR-T3)."""
    annual = sum(plan_value(line, "26P", m) for m in range(1, 13))
    return make_basis(line.get("name") or line.get("cat"), line.get("gubun"), annual)


def judge(prev, new):
    """SYN-01 적용. (변동 금액, 변동률, 갭 여부, 두 기준이 갈리는지). 경계는 임계를 초과해야 갭이다(`>`, GD-20)."""
    d = new - prev
    pct = d / abs(prev) if prev else None
    a = abs(d) > PROFILE["amount"]
    p = pct is not None and abs(pct) > PROFILE["pct"]
    return d, pct, (a or p), (a != p)


def build_version(ver, plan, v1=None):
    vals = build_values(plan) if v1 is None else {s: [{b: dict(m) for b, m in ln.items()} for ln in v1["vals"][s]]
                                                  for s in v1["vals"]}
    data = dict(ver=ver, file=f"합성_첨부1_{ver}.xlsx", boundary=BOUNDARY[ver], vals=vals, p_cell=None,
                team_override=None, planted=[], controls=[], fixed=None)
    if ver == "v2":
        for sheet, i, m, frac, size in GAP_CELLS:
            old = vals[sheet][i]["26AE"][m]
            vals[sheet][i]["26AE"][m] = round(old * (1 + frac))
            data["planted"].append(dict(sheet=sheet, i=i, m=m, frac=frac, size=size))
        for sheet, i, m, frac in CONTROL_CELLS:
            old = vals[sheet][i]["26AE"][m]
            vals[sheet][i]["26AE"][m] = round(old * (1 + frac))
            data["controls"].append(dict(sheet=sheet, i=i, m=m, frac=frac))
        sheet, i, blk, m, frac = FIXED_CHANGE
        old = vals[sheet][i][blk][m]
        vals[sheet][i][blk][m] = round(old * (1 + frac))
        data["fixed"] = dict(sheet=sheet, i=i, blk=blk, m=m, old=old, new=vals[sheet][i][blk][m])
        data["p_cell"] = (6 + ERR_P_LINE, "메모(합성)")
        data["team_override"] = (ERR_TEAM_LINE, plan["err_hq"])
    return data


# =============================================================
# 4. 좌표 헬퍼
# =============================================================
def col_of(sheet, blk, m):                   # m=0이면 연간 칸
    k = (OPEX_BLOCKS if sheet == "opex" else REV_BLOCKS).index(blk)
    return (OPEX_COL0 if sheet == "opex" else REV_COL0) + WIDTH * k + m


def blocks_of(data, sheet):
    """파일에 쓰는 연도 블록. 월별 세트(S02)는 data["blocks"]로 '27 블록을 뺀다(SR-M6)"""
    return data.get("blocks", {}).get(sheet) or (OPEX_BLOCKS if sheet == "opex" else REV_BLOCKS)


def line_row(sheet, plan, i):
    return OPEX_ROWS[0] + i if sheet == "opex" else plan["rev"][i]["row"]


def val_type(blk, m, boundary):
    if blk == "26AE":
        return "실적" if m <= boundary else "추정"
    return BLOCK_TYPE[blk]


def excluded_lines(data):                    # 오류 ②: D열이 #N/A라 답안지 합계에서 빠지는 줄
    return {data["team_override"][0]} if data["team_override"] else set()


def sums(data, plan, ctx):
    """정답표용 기대값: 점검 합계 행, 답안지 리프 행 (억원)"""
    out = {"check": {}, "ans": {}}
    for sheet, blocks, row in (("opex", [b for b in blocks_of(data, "opex") if b != "27E"], 3),
                               ("rev", blocks_of(data, "rev"), 2)):
        for blk in blocks:
            tot_year = 0
            for m in range(1, 13):
                s = sum((ln[blk][m] or 0) for ln in data["vals"][sheet])
                tot_year += s
                out["check"][(sheet, blk, m)] = s / 100_000
            out["check"][(sheet, blk, 0)] = tot_year / 100_000
    ex = excluded_lines(data)
    for k, blk in enumerate(blocks_of(data, "rev")):
        base = ANS_COL0 + WIDTH * k
        for sheet, lines, keyf in (("opex", plan["lines"], lambda ln: ln["acct"]),
                                   ("rev", plan["rev"], lambda ln: ln["cat"])):
            groups = defaultdict(list)
            for i, ln in enumerate(lines):
                if sheet == "opex" and i in ex:
                    continue
                groups[keyf(ln)].append(i)
            for key, idxs in groups.items():
                row_map = ctx["e_rows"] if sheet == "opex" else ctx["d_rows"]
                if key not in row_map:                       # 답안지에 없는 관리분류는 합계에 나오지 않는다
                    continue
                rows = row_map[key]
                r = rows[0]
                tot = 0
                for m in range(1, 13):
                    s = sum((data["vals"][sheet][i][blk][m] or 0) for i in idxs) / 100_000
                    tot += s
                    out["ans"][(r, base + m)] = (sheet, key, blk, m, s)
                out["ans"][(r, base)] = (sheet, key, blk, 0, tot)
    return out


# =============================================================
# 5. 정답표 (SR-K)
# =============================================================
def _make_adder(rows, ver, bu, file):
    def add(**kw):
        r = {c: "" for c in CSV_COLS}
        r.update({"버전": ver, "파일": file, "사업부코드": bu, "프로파일 ID": ""})
        r.update(kw)
        rows.append(r)
    return add


def _opex_input_rows(add, data, ln, i, r, common, ex_team):
    tcode = ex_team.get(i, ln["team"])
    err = i in ex_team
    add(**{**common, "셀": f"{L(OPEX_INPUT_COLS['team'])}{r}", "칸 종류": "코드", "값": tcode,
           "팀코드": tcode, "기대 상태": "확인 필요 후보" if err else "정상",
           "사례 종류": "입력 오류: 위치에 맞지 않는 값(팀Code 칸에 실본부코드)" if err else "",
           "비고": "조회가 팀코드 열만 찾아 D·E·G가 #N/A, 답안지 합계에서 이 줄 제외" if err else ""})
    add(**{**common, "셀": f"{L(OPEX_INPUT_COLS['task'])}{r}", "칸 종류": "코드", "값": ln["task"],
           "비고": "실행과제코드는 짝 규칙 미확인(SR-C9)이라 임의 선택"})
    add(**{**common, "셀": f"{L(OPEX_INPUT_COLS['budget'])}{r}", "칸 종류": "코드", "값": ln["budget"],
           "비고": f"역할 {ln['role']}"})
    add(**{**common, "셀": f"{L(OPEX_INPUT_COLS['mgr'])}{r}", "칸 종류": "텍스트", "값": ln["mgr"]})
    add(**{**common, "셀": f"{L(OPEX_INPUT_COLS['basis'])}{r}", "칸 종류": "텍스트", "값": basis_of(ln),
           "비고": "SR-T2 결정: 수량 × 단가 + 조정 (양식 O4 지시, CELL-73)"})
    if data["p_cell"] and data["p_cell"][0] == r:
        add(**{**common, "셀": f"{L(ERR_P_COL)}{r}", "칸 종류": "입력 칸이 아닌 곳", "값": data["p_cell"][1],
               "기대 상태": "확인 필요 후보", "사례 종류": "입력 오류: 입력 칸이 아닌 곳의 입력(P열)"})


def _rev_input_rows(add, plan, ln, r, common):
    add(**{**common, "셀": f"{L(REV_INPUT_COLS['org'])}{r}", "칸 종류": "텍스트", "값": plan["bu_name"]})
    add(**{**common, "셀": f"{L(REV_INPUT_COLS['mgr'])}{r}", "칸 종류": "텍스트", "값": ln["mgr"]})
    add(**{**common, "셀": f"{L(REV_INPUT_COLS['basis'])}{r}", "칸 종류": "텍스트", "값": basis_of(ln)})


def _month_rows(add, data, sheet, blocks, ln, i, r, common, planted, controls):
    b, fx = data["boundary"], data["fixed"]
    for blk in blocks:
        year = BLOCK_YEAR[blk]
        for m in range(1, 13):
            v = data["vals"][sheet][i][blk][m]
            cell = f"{L(col_of(sheet, blk, m))}{r}"
            kind = "빈 칸" if v is None else "입력"
            kw = dict(common, 셀=cell, 기간=f"{year}-{m:02d}", **{"값 유형": val_type(blk, m, b)})
            kw.update({"칸 종류": kind, "값": "" if v is None else v, "단위": "천원",
                       "억원 환산": "" if v is None else round(v / 100_000, 6), "기대 상태": "정상"})
            key = (sheet, i, m)
            if blk == "26AE":
                if key in planted:
                    kw["기대 상태"] = "갭 후보"
                elif key in controls:
                    kw["대조군 구분"] = "의도"
                elif data.get("dev", deviation)(ln, i, m, sheet) != 0:
                    kw["대조군 구분"] = "자연"
            if fx and (sheet, i, blk, m) == (fx["sheet"], fx["i"], fx["blk"], fx["m"]):
                kw.update({"기대 상태": "확인 필요 후보", "사례 종류": "확정값 변동: 마감 실적('25) 변동",
                           "비교 기준 값": fx["old"], "변동 금액": fx["new"] - fx["old"],
                           "변동률": round((fx["new"] - fx["old"]) / fx["old"], 6)})
            if (sheet, i, blk, m) in [(s, ii, "25A", mm) for (s, ii, mm) in SPECIAL]:
                kw["비고"] = "특수 칸(" + {"neg": "음수", "zero": "명시적 0", "blank": "빈 칸"}[
                    SPECIAL[(sheet, i, m)]] + ", SR-A6·A7)"
            add(**kw)
        tot = sum((data["vals"][sheet][i][blk][m] or 0) for m in range(1, 13))
        add(**dict(common, 셀=f"{L(col_of(sheet, blk, 0))}{r}", 기간=f"{year}연간",
                   **{"값 유형": BLOCK_TYPE[blk], "칸 종류": "수식", "값": tot, "단위": "천원",
                      "억원 환산": round(tot / 100_000, 6), "기대 상태": "정상",
                      "비고": "연간 칸=월 합. 값은 재계산 뒤 엑셀과 대조(SR-V12)"}))


def _gap_rows(add, data, plan, v1, sheet, ln, i, r, common, planted, controls):
    """v2 갭 행: (칸, 갭 종류) 한 쌍마다 한 줄 (SR-G14)"""
    b = data["boundary"]
    for (s2, i2, m2), info in list(planted.items()) + list(controls.items()):
        if s2 != sheet or i2 != i:
            continue
        is_ctrl = (s2, i2, m2) in controls
        p1 = v1["vals"][s2][i2]["26AE"][m2]
        p2 = data["vals"][s2][i2]["26AE"][m2]
        pl = plan_value(ln, "26P", m2)
        cell = f"{L(col_of(s2, '26AE', m2))}{r}"
        pairs = [("ACT_EST" if m2 <= b else "EST_EST", "", p1, "직전 버전(v1) 추정"),
                 ("PLAN", "ACT" if m2 <= b else "EST", pl, "같은 달 계획")]
        for gtype, cvt, base_v, what in pairs:
            d, pct, gap, mism = judge(base_v, p2)
            if is_ctrl:
                assert not gap, ("의도 대조군이 임계를 넘음", cell, gtype, d, pct)
            add(**dict(common, 셀=cell, 기간=f"2026-{m2:02d}", **{"값 유형": val_type("26AE", m2, b)},
                       **{"칸 종류": "입력", "값": p2, "단위": "천원", "비교 기준 값": base_v,
                          "변동 금액": d, "변동률": "" if pct is None else round(pct, 6),
                          "gap_type": gtype, "compare_value_type": cvt,
                          "프로파일 ID": PROFILE["id"],
                          "기대 상태": ("정상(허용치 내)" if is_ctrl else ("갭 후보" if gap else "정상(허용치 내)")),
                          "대조군 구분": "의도" if is_ctrl else "",
                          "비고": f"기준={what}" + ("; 기준 불일치(금액·증감률 판정이 갈림)" if mism else "")
                          + ("" if is_ctrl else f"; 크기 {info['size']}")}))


def _formula_rows(add, data, plan, ctx):
    """수식 칸: 점검 합계 행, 답안지 (값은 억원)"""
    b = data["boundary"]
    s = sums(data, plan, ctx)
    # S02: 월별 수식 칸은 경계월에 맞춰 실적·추정으로 나누고 연간 칸만 혼합 값 `실적·추정`으로 둔다(SR-M18)
    vt = lambda blk, m: val_type(blk, m, b) if (m and data.get("monthly_types")) else BLOCK_TYPE[blk]
    for (sheet, blk, m), eok in s["check"].items():
        row = 3 if sheet == "opex" else 2
        add(시트=SH_OPEX if sheet == "opex" else SH_REV, 셀=f"{L(col_of(sheet, blk, m))}{row}",
            기간=f"{BLOCK_YEAR[blk]}-{m:02d}" if m else f"{BLOCK_YEAR[blk]}연간", **{"값 유형": vt(blk, m)},
            **{"칸 종류": "수식", "값": round(eok, 6), "단위": "억원", "억원 환산": round(eok, 6),
               "기대 상태": "정상", "비고": "점검 합계 행(SUBTOTAL÷100000). 재계산 뒤 채워짐"})
    for (r, c), (sheet, key, blk, m, eok) in s["ans"].items():
        add(시트=SH_ANS, 셀=f"{L(c)}{r}", 계정=key, 기간=f"{BLOCK_YEAR[blk]}-{m:02d}" if m else f"{BLOCK_YEAR[blk]}연간",
            **{"값 유형": vt(blk, m), "칸 종류": "수식", "값": round(eok, 6), "단위": "억원",
               "억원 환산": round(eok, 6), "기대 상태": "정상",
               "비고": "답안지 합계(계정·관리분류 단위)" + ("; 오류 ② 줄 제외" if excluded_lines(data) and sheet == "opex" else "")})
    add(시트=SH_ANS, 셀="A5", **{"칸 종류": "텍스트", "값": plan["bu_name"], "기대 상태": "정상"})
    if data.get("org_label"):                                  # S02: A2는 라벨 뒤에 조직 이름 (SR-M10)
        add(시트=SH_ANS, 셀="A2", **{"칸 종류": "텍스트", "값": f"▣ 조직명: {data['org_label']}", "기대 상태": "정상",
                                  "비고": "라벨 뒤에 파일의 조직 이름. 합계 수식은 A5를 쓴다(SR-M10)"})
    for m in range(1, 13):
        add(시트=SH_ANS, 셀=f"{L(ANS_COL0 + WIDTH * 2 + m)}6", 기간=f"2026-{m:02d}",
            **{"값 유형": val_type("26AE", m, b), "칸 종류": "텍스트", "값": val_type("26AE", m, b), "기대 상태": "정상",
               "비고": "경계월 표시(SR-P4)"})


def records(data, plan, ctx, v1):
    rows = []
    add = _make_adder(rows, data["ver"], plan["bu_code"], data["file"])
    planted = {(p["sheet"], p["i"], p["m"]): p for p in data["planted"]}
    controls = {(c["sheet"], c["i"], c["m"]): c for c in data["controls"]}
    ex_team = dict([data["team_override"]]) if data["team_override"] else {}
    for sheet, lines, blocks, sname in (("opex", plan["lines"], blocks_of(data, "opex"), SH_OPEX),
                                        ("rev", plan["rev"], blocks_of(data, "rev"), SH_REV)):
        for i, ln in enumerate(lines):
            r = line_row(sheet, plan, i)
            acct = ln["acct"] if sheet == "opex" else ln["cat"]
            common = dict(시트=sname, 팀코드=ln.get("team", ""), 예산코드=ln.get("budget", ""), 계정=acct)
            if sheet == "opex":
                _opex_input_rows(add, data, ln, i, r, common, ex_team)
            else:
                _rev_input_rows(add, plan, ln, r, common)
            _month_rows(add, data, sheet, blocks, ln, i, r, common, planted, controls)
            if data["planted"]:
                _gap_rows(add, data, plan, v1, sheet, ln, i, r, common, planted, controls)
    _formula_rows(add, data, plan, ctx)
    return [finish_row(r) for r in rows]


def aggregate_rows(data, plan, ctx, months=None):
    """SR-K9: 집계 갭 1건·집계 대조군 1건 (월별 세트는 months마다 한 쌍, SR-M16 ④)"""
    out = []
    lines = plan["lines"]
    for month in ([AGG_MONTH] if months is None else months):
        for role_key, idxs, role in (("AGG_GAP", [0, 1, 2], "집계 갭"), ("AGG_CTRL", [3, 4], "집계 대조군")):
            plan_sum = sum(plan_value(lines[i], "26P", month) for i in idxs)
            act_sum = sum(data["vals"]["opex"][i]["26AE"][month] for i in idxs)
            d, pct, gap, mism = judge(plan_sum, act_sum)
            cells = ";".join(f"{L(col_of('opex', '26AE', month))}{line_row('opex', plan, i)}" for i in idxs)
            out.append({"버전": data["ver"], "시트": SH_OPEX, "판정 층": "실적집계기준", "사업부코드": plan["bu_code"],
                        "계정명": lines[idxs[0]]["acct"], "기간": f"2026-{month:02d}",
                        "값 유형": val_type("26AE", month, data["boundary"]), "계획 합계(천원)": plan_sum,
                        "해당 값 합계(천원)": act_sum, "변동 금액": d, "변동률": round(pct, 6) if pct is not None else "",
                        "구성 셀": cells, "프로파일 ID": PROFILE["id"], "역할": role,
                        "갭 여부": "갭" if gap else "갭 아님",
                        "비고": "기준 불일치(금액만 초과)" if mism else ""})
            assert (role == "집계 갭") == gap, ("집계 갭/대조군 판정이 설계와 다름", role, d, pct)
    return [finish_aggregate(r) for r in out]


# =============================================================
# 6. 엑셀 쓰기 (SR-F: 템플릿을 열어 입력 칸만 쓴다)
# =============================================================
def write_xlsx(data, plan, path):
    wb = openpyxl.load_workbook(TEMPLATE)
    ox, rv, an = wb[SH_OPEX], wb[SH_REV], wb[SH_ANS]
    # 예시 값 지우기 (SR-F9): 입력 칸만
    months_o = [OPEX_COL0 + WIDTH * k + m for k in range(5) for m in range(1, 13)]
    for r in range(OPEX_ROWS[0], OPEX_ROWS[1] + 1):
        for c in list(OPEX_INPUT_COLS.values()) + months_o:
            if ox.cell(r, c).value is not None:
                ox.cell(r, c).value = None
    months_r = [REV_COL0 + WIDTH * k + m for k in range(4) for m in range(1, 13)]
    for r in range(REV_ROWS[0], REV_ROWS[1] + 1):
        for c in [REV_INPUT_COLS["mgr"], REV_INPUT_COLS["basis"]] + months_r:
            if rv.cell(r, c).value is not None:
                rv.cell(r, c).value = None
    team_over = dict([data["team_override"]]) if data["team_override"] else {}
    for i, ln in enumerate(plan["lines"]):
        r = OPEX_ROWS[0] + i
        ox.cell(r, OPEX_INPUT_COLS["team"]).value = team_over.get(i, ln["team"])
        ox.cell(r, OPEX_INPUT_COLS["task"]).value = ln["task"]
        ox.cell(r, OPEX_INPUT_COLS["budget"]).value = ln["budget"]
        ox.cell(r, OPEX_INPUT_COLS["mgr"]).value = ln["mgr"]
        ox.cell(r, OPEX_INPUT_COLS["basis"]).value = basis_of(ln)
        for blk in blocks_of(data, "opex"):
            for m in range(1, 13):
                v = data["vals"]["opex"][i][blk][m]
                if v is not None:
                    ox.cell(r, col_of("opex", blk, m)).value = v
    if data["p_cell"]:
        ox.cell(data["p_cell"][0], ERR_P_COL).value = data["p_cell"][1]
    for i, ln in enumerate(plan["rev"]):
        r = ln["row"]
        rv.cell(r, REV_INPUT_COLS["org"]).value = plan["bu_name"]
        rv.cell(r, REV_INPUT_COLS["mgr"]).value = ln["mgr"]
        rv.cell(r, REV_INPUT_COLS["basis"]).value = basis_of(ln)
        for blk in blocks_of(data, "rev"):
            for m in range(1, 13):
                v = data["vals"]["rev"][i][blk][m]
                if v is not None:
                    rv.cell(r, col_of("rev", blk, m)).value = v
    an["A5"].value = plan["bu_name"]
    if data.get("org_label"):                              # S02: A2는 라벨 뒤에 파일의 조직 이름 (SR-M10)
        an["A2"].value = f"{an['A2'].value}: {data['org_label']}"
    for m in range(1, 13):                                  # 경계월 표시 (SR-P4)
        cell = an.cell(6, ANS_COL0 + WIDTH * 2 + m)
        cell.value = val_type("26AE", m, data["boundary"])
        if data.get("label_colors"):                        # S02: 추정은 빨강, 실적은 검정 글자 (SR-M5)
            font = copy(cell.font)
            font.color = Color(indexed=2) if cell.value == "추정" else Color(theme=1)
            cell.font = font
    wb.properties.creator = "synthetic"                    # SR-S2 ②, SR-S12 ①
    wb.properties.lastModifiedBy = "synthetic"
    wb.calculation.fullCalcOnLoad = True                   # 열 때 전체 재계산(엑셀에서 확인 필요)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


# =============================================================
# 7. 점검 (재계산 전: 정답표·파일 구조, SR-V)
# =============================================================
def file_checks(data, plan, ctx, path):
    tpl = openpyxl.load_workbook(TEMPLATE)
    out = openpyxl.load_workbook(path)
    assert tpl.sheetnames == out.sheetnames, "시트 이름·순서가 다름 (SR-F8)"
    nform = changed = 0
    allowed_changed = 0
    for ws in tpl.worksheets:
        w2 = out[ws.title]
        assert (ws.max_row, ws.max_column) == (w2.max_row, w2.max_column) or ws.title == SH_OPEX, \
            f"행·열 수가 다름 {ws.title}"
        for row in ws.iter_rows():
            for c in row:
                v2 = w2[c.coordinate].value
                if isinstance(c.value, str) and c.value.startswith("="):
                    nform += 1
                    assert v2 == c.value, f"수식 문장이 다름 {ws.title}!{c.coordinate}"   # SR-V16
                elif v2 != c.value:
                    changed += 1
        # 템플릿에 없던 칸(P열 오류 등)
    cols_in = lambda sheet, cols: set(cols)
    for ws in tpl.worksheets:
        w2 = out[ws.title]
        for row in w2.iter_rows():
            for c in row:
                t = ws[c.coordinate].value
                if c.value == t:
                    continue
                ok = False
                if ws.title == SH_OPEX:
                    ok = (OPEX_ROWS[0] <= c.row <= OPEX_ROWS[1] and (c.column in OPEX_INPUT_COLS.values()
                          or any(OPEX_COL0 + WIDTH * k + 1 <= c.column <= OPEX_COL0 + WIDTH * k + 12 for k in range(5))
                          or (c.column == ERR_P_COL and data["p_cell"] and c.row == data["p_cell"][0])))
                elif ws.title == SH_REV:
                    ok = (REV_ROWS[0] <= c.row <= REV_ROWS[1] and (c.column in REV_INPUT_COLS.values()
                          or any(REV_COL0 + WIDTH * k + 1 <= c.column <= REV_COL0 + WIDTH * k + 12 for k in range(4))))
                elif ws.title == SH_ANS:
                    ok = (c.coordinate == "A5") or (c.coordinate == "A2" and bool(data.get("org_label"))) or \
                        (c.row == 6 and ANS_COL0 + WIDTH * 2 + 1 <= c.column <= ANS_COL0 + WIDTH * 2 + 12)
                assert ok, f"허용 칸 밖 변경(정답표에 없음) {ws.title}!{c.coordinate} (SR-V6)"
                allowed_changed += 1
    print(f"  [{data['ver']}] 수식 {nform:,}개 문장 동일, 변경 칸 {allowed_changed:,}개 모두 허용 칸 (SR-V6, V16)")


def _check_codes(plan, ctx):
    ok = ctx["ok"]
    assert len({ln["budget"] for ln in plan["lines"]}) == 8
    assert all(ln["budget"] in ok for ln in plan["lines"])
    assert len({ok[ln["budget"]][1] for ln in plan["lines"]}) >= 2
    print("OK  SR-V2  예산코드 8개가 서로 다르고 모두 사용 가능 코드(148개의 부분집합) 안, 구분 2종 이상")
    accts = [ln["acct"] for ln in plan["lines"]]
    assert accts[0] == accts[1] == accts[2] and accts[3] == accts[4] and len(set(accts)) == 5
    assert len({ln["cat"] for ln in plan["rev"]}) == 5
    print("OK  SR-G17 집계 시험 배치(3줄·2줄·서로 다른 3줄), 매출 관리분류 5종")


def _check_month_values(v1, v2):
    for ver in (v1, v2):
        for sheet in ("opex", "rev"):
            for ln_vals in ver["vals"][sheet]:
                for blk, mv in ln_vals.items():
                    nn = [v for v in mv.values() if v is not None]
                    assert len(set(nn)) == len(nn), "한 줄의 월 값이 서로 달라야 함 (SR-V8)"
    print("OK  SR-V8  한 줄의 월 값이 서로 다르다")
    flat = [v for ln in v1["vals"]["opex"] for blk in ln.values() for v in blk.values()]
    neg, zero, blank = sum(1 for v in flat if v is not None and v < 0), flat.count(0), flat.count(None)
    assert neg >= 2 and zero >= 1 and blank >= 1
    print(f"OK  SR-V9  음수 {neg}칸, 명시적 0 {zero}칸, 빈 칸 {blank}칸")


def _check_v1_line_deviation(v1, plan):
    """SR-V18, V22: v1 줄 단위"""
    worst = 0
    for sheet, lines in (("opex", plan["lines"]), ("rev", plan["rev"])):
        for i, ln in enumerate(lines):
            for m in range(1, 13):
                pl = plan_value(ln, "26P", m)
                v = v1["vals"][sheet][i]["26AE"][m]
                d, pct, gap, mism = judge(pl, v)
                assert abs(pct) <= 0.03 + 1e-5, "편차가 ±3%를 넘음 (SR-V18)"   # 정수 반올림 오차 허용
                assert not gap, f"v1 줄 단위가 임계를 넘음 {sheet}{i}{m} (SR-V22)"
                worst = max(worst, abs(d))
    print(f"OK  SR-V18·V22  v1 줄 단위 편차는 모두 ±3% 안이고 임계 미만 (최대 {worst:,}천원)")


def _check_planted_gaps(v1, v2, plan):
    """SR-V19, V23~V25"""
    inc = sum(1 for p in v2["planted"] if p["frac"] > 0)
    dec = len(v2["planted"]) - inc
    assert (inc, dec) == (3, 3) and len(v2["controls"]) == 2
    types = defaultdict(int)
    for p in v2["planted"]:
        ln = (plan["lines"] if p["sheet"] == "opex" else plan["rev"])[p["i"]]
        p1 = v1["vals"][p["sheet"]][p["i"]]["26AE"][p["m"]]
        p2 = v2["vals"][p["sheet"]][p["i"]]["26AE"][p["m"]]
        pl = plan_value(ln, "26P", p["m"])
        act = p["m"] <= BOUNDARY["v2"]
        d1, pc1, g1, _ = judge(p1, p2)
        d2, pc2, g2, _ = judge(pl, p2)
        if g1:
            types["ACT_EST" if act else "EST_EST"] += 1
        if g2:
            types["PLAN_ACT" if act else "PLAN_EST"] += 1
        if p["size"] == "임계 바로 위":
            assert 1.2 <= abs(d1) / PROFILE["amount"] <= 1.5 and 1.2 <= abs(pc1) / PROFILE["pct"] <= 1.5, \
                ("임계 바로 위가 1.2~1.5배 밖", d1, pc1)
    assert set(types) == {"ACT_EST", "EST_EST", "PLAN_ACT", "PLAN_EST"}, types
    assert any(p["m"] == 9 and p["frac"] > 0 for p in v2["planted"]) and any(p["m"] == 9 and p["frac"] < 0 for p in v2["planted"])
    assert any(p["m"] >= 10 and p["frac"] > 0 for p in v2["planted"]) and any(p["m"] >= 10 and p["frac"] < 0 for p in v2["planted"])
    print(f"OK  SR-V19·V23·V25  갭 후보 증가 {inc}·감소 {dec}, 대조군 2, 갭 4유형 모두 있음 {dict(types)}")


def _check_v2_changes(v1, v2, plan, ctx):
    """집계 (SR-V27) — aggregate_rows가 판정까지 검사. v1·v2: 집계 시험 줄은 그대로, 계획 블록·경계월 이전 실적 불변 (SR-V7)"""
    for ver in (v1, v2):
        ag = aggregate_rows(ver, plan, ctx)
        assert [r["갭 여부"] for r in ag] == ["갭", "갭 아님"]
    changeable = {(p["sheet"], p["i"], "26AE", p["m"]) for p in v2["planted"] + v2["controls"]}
    fx = v2["fixed"]
    changeable.add((fx["sheet"], fx["i"], fx["blk"], fx["m"]))
    for sheet, lines in (("opex", plan["lines"]), ("rev", plan["rev"])):
        for i in range(len(lines)):
            for blk in v1["vals"][sheet][i]:
                for m in range(1, 13):
                    if v1["vals"][sheet][i][blk][m] == v2["vals"][sheet][i][blk][m]:
                        continue
                    key = (sheet, i, blk, m)
                    assert key in changeable, f"v2에서 바뀌면 안 되는 칸이 바뀜 {key} (SR-V7)"
                    if sheet == "opex":
                        assert not (i <= 4), "집계 시험 줄은 v2에서 값을 바꾸지 않는다 (SR-G17)"
    print("OK  SR-V7·V27  v2 변경은 갭 후보·대조군·확정값 변동 칸뿐, 집계 시험 줄 불변, 집계 갭 1·대조군 1")


def self_checks(v1, v2, plan, ctx):
    _check_codes(plan, ctx)
    _check_month_values(v1, v2)
    _check_v1_line_deviation(v1, plan)
    _check_planted_gaps(v1, v2, plan)
    _check_v2_changes(v1, v2, plan, ctx)


# =============================================================
# 8. 재계산 뒤 대조 (엑셀에서 열고 저장한 파일을 읽기만 한다)
# =============================================================
def verify(xlsx, ver, csv_path=None):
    csv_path = Path(csv_path) if csv_path else OUT_DIR / "정답표_첨부1.csv"
    rows = [r for r in csv.DictReader(open(csv_path, encoding="utf-8-sig")) if r["파일"] == Path(xlsx).name]
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    bad, n, v17 = [], 0, 0
    for r in rows:
        if r["gap_type"] or r["칸 종류"] in ("빈 칸",):
            continue
        ws = wb[r["시트"]]
        got = ws[r["셀"]].value
        exp = r["값"]
        n += 1
        if r["칸 종류"] == "수식":
            if got is None:
                bad.append((r["시트"], r["셀"], "계산 결과 없음(재계산 필요)")); continue
            e = float(r["억원 환산"]) if r["단위"] == "억원" else float(exp)
            if r["시트"] == SH_ANS or r["단위"] == "억원":
                g = float(got)
            else:
                g = float(got)
            tol = 1e-4 if r["시트"] == SH_ANS or r["단위"] == "억원" else 0.5
            if abs(g - e) > tol + 1e-5 * abs(e):
                bad.append((r["시트"], r["셀"], f"기대 {e} / 읽음 {g}"))
            if r["시트"] in (SH_OPEX, SH_REV) and r["단위"] == "억원" and not r["기간"].endswith("연간"):
                v17 += 1                                           # SR-V17b, SR-A10: 월 열 합계가 0.01억원 이상
                if abs(g) < 0.01:
                    bad.append((r["시트"], r["셀"], f"점검 합계가 0.01억원 미만 {g}"))
        elif r["칸 종류"] in ("입력",):
            if got is None or float(got) != float(exp):
                bad.append((r["시트"], r["셀"], f"기대 {exp} / 읽음 {got}"))
        elif r["칸 종류"] in ("코드", "텍스트", "입력 칸이 아닌 곳"):
            if str(got) != str(exp):
                bad.append((r["시트"], r["셀"], f"기대 {exp} / 읽음 {got}"))
    if ver == "v2":
        ox = wb[SH_OPEX]
        r = OPEX_ROWS[0] + ERR_TEAM_LINE
        for col in "DEG":
            if ox[f"{col}{r}"].value != "#N/A":
                bad.append((SH_OPEX, f"{col}{r}", "오류 ② 줄의 조회 결과가 #N/A가 아님"))
    print(f"[{ver}] 대조 {n:,}칸, 불일치 {len(bad)}건 (점검 합계 월 칸 {v17}개 확인)")
    for b in bad[:15]:
        print("  -", b)
    if bad:
        raise SystemExit(1)
    print("SR-V11·V12b·V14·V17b 통과")


# =============================================================
# 9. 실행
# =============================================================
def main():
    from scenario_set import ORGS, org_versions   # 폐기된 S01 전용. 모든 세트가 이 모듈을 import하므로 여기서만 읽는다
    ctx = read_template(TEMPLATE)
    print(f"템플릿 읽음: 예산코드 {ctx['n_codes']}개 중 규칙상 사용 가능 {ctx['n148']}개(SR-C7), "
          f"그중 답안지 라벨 중복·구분 없음을 빼고 {len(ctx['ok'])}개에서 고름")
    rows, agg, files = [], [], []
    for k, org in enumerate(ORGS):
        plan = make_plan(ctx, k)
        v1 = build_version("v1", plan)
        v2 = build_version("v2", plan, v1)
        self_checks(v1, v2, plan, ctx)
        for data in org_versions(org, v1, v2):
            rows += records(data, plan, ctx, v1)                         # SR-K1: 정답표 먼저
            agg += aggregate_rows(data, plan, ctx)
            files.append((data, plan))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "정답표_첨부1.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS); w.writeheader(); w.writerows(rows)
    with open(OUT_DIR / "정답표_집계_첨부1.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=AGG_COLS); w.writeheader(); w.writerows(agg)
    for data, plan in files:
        path = OUT_DIR / data["file"]
        write_xlsx(data, plan, path)
        file_checks(data, plan, ctx, path)
    print(f"\n정답표 {len(rows):,}행 / 집계 정답표 {len(agg)}행 / 엑셀 {len(files)}개 -> {OUT_DIR}")
    print("다음: 모든 xlsx를 엑셀에서 열고 저장(재계산) -> verify 로 대조")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "verify":
        verify(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        main()
