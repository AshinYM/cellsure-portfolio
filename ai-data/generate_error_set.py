#!/usr/bin/env python3
"""
오류 변형본 세트 E01 생성 (규칙 문서 4.9 SR-M14, 오류 정의서 §8, CELL-81)

    python generate_error_set.py                       S02 조직A 2026-09 파일에 오류 한 유형씩 넣은 변형본 3개, 정답표, manifest 생성
    python generate_error_set.py verify [세트 폴더]     엑셀로 재계산한 파일을 정답표와 대조

결과는 {DATA_DIR}/sets/E01_오류3/ 에 만든다(환경 변수 CELLSURE_SET_DIR로 바꿀 수 있다). S02 폴더는 건드리지 않는다.
차단 유형(E24·E25)은 갭을 계산하지 않으므로 갭·집계 정답을 만들지 않는다(사용자 결정 11/16). 확정값 변동(F1)은
기반 파일의 갭 정답을 그대로 둔다. 집계 정답표는 만들지 않는다.
"""
import csv
import os
import sys
from pathlib import Path

from openpyxl.utils import get_column_letter as L

import error_set as es
import generate_monthly_set as gms
import generate_synthetic_opex as gen
import monthly_set as ms

SET_DIR = Path(os.environ.get("CELLSURE_SET_DIR", gen.DATA_DIR / "sets" / "E01_오류3"))
TEAM_COL = "F"                                                   # OpEx 팀Code 열 (정답표 셀 주소의 열 글자)
NAME = {"E24": "입력 칸이 아닌 곳의 입력(P열)", "E25": "팀코드 칸에 실본부코드", "F1": "'25 마감 실적 변동"}


def base_context(ctx):
    plan = gms.make_plan(ctx, ms.ORGS.index(es.TARGET_ORG))
    plan["org"] = es.TARGET_ORG
    lines, plan_value = gms.plan_fn(plan)
    chain = ms.build_chain(ms.base_values(lines, plan_value, gen.SPECIAL), lines, plan_value, gen.PROFILE)
    ms.check_declared(chain)
    return plan, lines, plan_value, chain


def tag_expected(rows, code):
    """오류 칸의 정답표 행(사례 종류가 있는 행) 비고에 기대 처리를 적는다(오류 정의서 §8 4번)"""
    note = f"기대 처리={es.EXPECTED[code]}"
    return [{**r, "비고": f"{r['비고']}; {note}" if r["비고"] else note} if r["사례 종류"] else r for r in rows]


def build_case(ctx, code, out_dir, plan, lines, plan_value, chain):
    k = es.TARGET_MONTH
    case = es.apply_case(code, chain[k - 1]["vals"], plan)
    blocked = es.EXPECTED[code] == "차단"
    controls = set() if blocked else ms.declared_controls(chain, k)
    truth = [] if blocked else ms.gap_truth({"month": k, "vals": case["vals"]}, chain[k - 2], controls, lines,
                                           plan_value, gen.PROFILE)
    sizes = {} if blocked else {(c["sheet"], c["i"], c["month"]): c["size"]
                                for s in chain[:k] for c in s["changes"] if c["size"]}
    data = dict(ver=str(k), file=es.file_name(code), boundary=k, vals=case["vals"], p_cell=case["p_cell"],
                team_override=case["team_override"], planted=[], controls=[], fixed=case["fixed"],
                blocks={"opex": list(ms.BLOCKS), "rev": list(ms.BLOCKS)}, org_label=es.TARGET_ORG,
                label_colors=True, monthly_types=True, dev=ms.file_deviation(k))
    rows = tag_expected(gms.records(data, plan, ctx, truth, controls, sizes), code)
    rows = [{**r, "기준월": ms.base_month(k), "세트ID": es.SET_ID, "시나리오ID": es.scenario_id(code),
             "비교 기준 파일": es.prev_file_name()} for r in rows]
    path = out_dir / data["file"]
    gen.write_xlsx(data, plan, path)
    gen.file_checks(data, plan, ctx, path)
    gms.file_checks(path, data, plan)
    manifest = {"파일명": data["file"], "조직": es.TARGET_ORG, "기준월": ms.base_month(k), "업로드 순서": k,
                "비교 기준 파일": es.prev_file_name(), "시나리오 ID": es.scenario_id(code),
                "기대 처리": es.EXPECTED[code], "정답표 파일": gms.CSV_NAME, "집계 정답표 파일": ""}
    return rows, manifest, change_row(code, case, plan)


def change_row(code, case, plan):
    """심은 오류 한 칸의 선언 (SR-M14). 직전 값·새 값은 오류 심기 전·후의 칸 내용"""
    k = es.TARGET_MONTH
    base = {"조직": es.TARGET_ORG, "기준월": ms.base_month(k), "구분": f"오류 심기 {code}", "시트": gen.SH_OPEX,
            "크기": NAME[code]}
    if code == "E24":
        row = case["p_cell"][0]
        return {**base, "셀": f"P{row}", "기간": "", "직전 값(천원)": "", "새 값(천원)": case["p_cell"][1], "변화율": ""}
    if code == "E25":
        i, hq = case["team_override"]
        return {**base, "셀": f"{TEAM_COL}{gen.line_row('opex', plan, i)}", "기간": "",
                "직전 값(천원)": plan["lines"][i]["team"], "새 값(천원)": hq, "변화율": ""}
    fx = case["fixed"]
    r = gen.line_row(fx["sheet"], plan, fx["i"])
    return {**base, "셀": f"{L(gen.col_of(fx['sheet'], fx['blk'], fx['m']))}{r}", "기간": f"2025-{fx['m']:02d}",
            "직전 값(천원)": fx["old"], "새 값(천원)": fx["new"], "변화율": round((fx["new"] - fx["old"]) / fx["old"], 6)}


def main():
    ctx = gms.load_ctx()
    SET_DIR.mkdir(parents=True, exist_ok=True)
    plan, lines, plan_value, chain = base_context(ctx)
    rows, manifest, changes = [], [], []
    for code in es.CASES:
        r, m, c = build_case(ctx, code, SET_DIR, plan, lines, plan_value, chain)
        rows += r
        manifest.append(m)
        changes.append(c)
        print(f"{code}: {es.file_name(code)} 정답표 {len(r):,}행, 기대 처리 {es.EXPECTED[code]}")
    gms.write_csv(SET_DIR / gms.CSV_NAME, gms.CSV_COLS, rows)
    gms.write_csv(SET_DIR / "manifest.csv", gms.MANIFEST_COLS, manifest)
    gms.write_csv(SET_DIR / gms.CHANGES_NAME, gms.CHANGE_COLS, changes)
    print(f"\n파일 {len(manifest)}개, 정답표 {len(rows):,}행 -> {SET_DIR}")
    print("다음: python recalc_excel.py <세트 폴더>  ->  python generate_error_set.py verify <세트 폴더>")


def verify_all(set_dir):
    set_dir = Path(set_dir)
    manifest = list(csv.DictReader(open(set_dir / "manifest.csv", encoding="utf-8-sig")))
    bad = 0
    for row in manifest:
        try:
            gen.verify(set_dir / row["파일명"], es.SET_ID, set_dir / gms.CSV_NAME)
        except SystemExit:
            bad += 1
    print(f"\n대조 {len(manifest)}개 파일, 불일치 있는 파일 {bad}개")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "verify":
        verify_all(sys.argv[2] if len(sys.argv) > 2 else SET_DIR)
    else:
        main()
