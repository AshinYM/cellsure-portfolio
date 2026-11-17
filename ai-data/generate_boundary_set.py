#!/usr/bin/env python3
"""
임계 경계 사례 세트 G01 생성 (규칙 문서 4.9 SR-M22, CELL-81)

    python generate_boundary_set.py                       S02 조직A 2026-09 파일에 경계 칸 6개를 덮어쓴 변형본 1개, 정답표 2개, manifest 생성
    python generate_boundary_set.py verify [세트 폴더]     엑셀로 재계산한 파일을 정답표와 대조

결과는 {DATA_DIR}/sets/G01_경계1/ 에 만든다(환경 변수 CELLSURE_SET_DIR로 바꿀 수 있다). S02 폴더는 건드리지 않는다.
재계산은 recalc_excel.py로 한다(SR-S10). 값 규칙은 boundary_set.py, 파일·정답표 쓰기는 S02 생성기 함수를 그대로 쓴다.
"""
import csv
import os
import sys
from pathlib import Path

from openpyxl.utils import get_column_letter as L

import boundary_set as bs
import generate_monthly_set as gms
import generate_synthetic_opex as gen
import monthly_set as ms

SET_DIR = Path(os.environ.get("CELLSURE_SET_DIR", gen.DATA_DIR / "sets" / "G01_경계1"))
CHANGE_COLS = gms.CHANGE_COLS
REVIEW_MARK = "대상"                       # 정답표 '수기 검수' 열 (SR-K6). 경계 칸 6개만 표시한다(U-41)
REVIEW_NAME = "수기검수표.csv"
REVIEW_COLS = ["시트", "셀", "계정·분류", "기간", "사례", "직전 값 칸", "기대 직전 값(천원)", "기대 새 값(천원)",
               "기대 변동 금액(천원)", "기대 변동률", "기대 상태", "확인한 직전 값(천원)", "확인한 새 값(천원)", "일치 여부", "검수자"]
LABEL = {("amount", "below"): "금액 기준 미만", ("amount", "equal"): "금액 기준 동일", ("amount", "above"): "금액 기준 초과",
         ("rate", "below"): "증감률 기준 미만", ("rate", "equal"): "증감률 기준 동일", ("rate", "above"): "증감률 기준 초과"}


def with_extra(rows, prev_file):
    return [{**r, "기준월": ms.base_month(bs.TARGET_MONTH), "세트ID": bs.SET_ID, "시나리오ID": bs.scenario_id(),
             "비교 기준 파일": prev_file} for r in rows]


def tag_boundary(rows, plan, changes):
    """경계 칸의 정답표 행(입력 행과 비교 쌍 행)의 비고에 어떤 경계 사례인지 적는다"""
    cell = {}
    for c in changes:
        r = gen.line_row(c["sheet"], plan, c["i"])
        name = gen.SH_OPEX if c["sheet"] == "opex" else gen.SH_REV
        cell[(name, f"{L(gen.col_of(c['sheet'], '26AE', c['month']))}{r}")] = c
    out = []
    for row in rows:
        c = cell.get((row["시트"], row["셀"]))
        if c:
            note = f"G01 경계 칸: {LABEL[c['case']]}(변동 {c['new'] - c['prev']:,}천원)"
            row = {**row, "비고": f"{row['비고']}; {note}" if row["비고"] else note, "수기 검수": REVIEW_MARK}
        out.append(row)
    return out


def review_rows(rows):
    """사람이 엑셀에서 직접 읽어 옮겨 적을 검수표. 앞 10열은 정답표 기대값이고 뒤 5열은 검수자가 채운다"""
    out = []
    for r in rows:
        if r["수기 검수"] != REVIEW_MARK or r["gap_type"]:
            continue
        pair = next(p for p in rows if p["셀"] == r["셀"] and p["gap_type"] == "ACT_EST")
        out.append({"시트": r["시트"], "셀": r["셀"], "계정·분류": r["계정"], "기간": r["기간"],
                    "사례": r["비고"].split("G01 경계 칸: ")[-1], "직전 값 칸": f"S02 {bs.prev_file_name()} 의 같은 셀",
                    "기대 직전 값(천원)": pair["비교 기준 값"], "기대 새 값(천원)": r["값"],
                    "기대 변동 금액(천원)": pair["변동 금액"], "기대 변동률": pair["변동률"], "기대 상태": pair["기대 상태"]})
    return out


def build_variant(ctx):
    plan = gms.make_plan(ctx, ms.ORGS.index(bs.TARGET_ORG))
    plan["org"] = bs.TARGET_ORG
    lines, plan_value = gms.plan_fn(plan)
    chain = ms.build_chain(ms.base_values(lines, plan_value, gen.SPECIAL), lines, plan_value, gen.PROFILE)
    ms.check_declared(chain)
    return plan, lines, plan_value, chain, bs.build(chain, lines, plan_value, gen.PROFILE)


def build(ctx, out_dir):
    k = bs.TARGET_MONTH
    plan, lines, plan_value, chain, variant = build_variant(ctx)
    prev_file = bs.prev_file_name()
    non_gap = {(c["sheet"], c["i"], c["month"]) for c in variant["changes"]
               if not ms.judge(c["prev"], c["new"], gen.PROFILE)[2]}               # 미만·동일 칸은 정상 대조군으로 적는다
    controls = ms.declared_controls(chain, k) | non_gap
    truth = ms.gap_truth(variant, chain[k - 2], controls, lines, plan_value, gen.PROFILE)
    sizes = {(c["sheet"], c["i"], c["month"]): c["size"] for s in chain[:k] for c in s["changes"] if c["size"]}
    sizes.update({(c["sheet"], c["i"], c["month"]): LABEL[c["case"]] for c in variant["changes"]})
    data = dict(ver=str(k), file=bs.file_name(), boundary=k, vals=variant["vals"], p_cell=None, team_override=None,
                planted=[], controls=[], fixed=None, blocks={"opex": list(ms.BLOCKS), "rev": list(ms.BLOCKS)},
                org_label=bs.TARGET_ORG, label_colors=True, monthly_types=True, dev=ms.file_deviation(k))
    rows = tag_boundary(gms.records(data, plan, ctx, truth, controls, sizes), plan, variant["changes"])
    rows = with_extra(rows, prev_file)
    agg = with_extra(gen.aggregate_rows(data, plan, ctx, months=list(range(ms.AGG_START, k + 1))), prev_file)
    path = out_dir / data["file"]
    gen.write_xlsx(data, plan, path)
    gen.file_checks(data, plan, ctx, path)
    gms.file_checks(path, data, plan)
    manifest = [{"파일명": data["file"], "조직": bs.TARGET_ORG, "기준월": ms.base_month(k), "업로드 순서": k,
                 "비교 기준 파일": prev_file, "시나리오 ID": bs.scenario_id(), "기대 처리": "",
                 "정답표 파일": gms.CSV_NAME, "집계 정답표 파일": gms.AGG_NAME}]
    return rows, agg, manifest, change_rows(plan, variant), review_rows(rows)


def change_rows(plan, variant):
    out = []
    for c in variant["changes"]:
        r = gen.line_row(c["sheet"], plan, c["i"])
        out.append({"조직": bs.TARGET_ORG, "기준월": ms.base_month(bs.TARGET_MONTH), "구분": "경계 칸",
                    "시트": gen.SH_OPEX if c["sheet"] == "opex" else gen.SH_REV,
                    "셀": f"{L(gen.col_of(c['sheet'], '26AE', c['month']))}{r}", "기간": ms.base_month(c["month"]),
                    "직전 값(천원)": c["prev"], "새 값(천원)": c["new"],
                    "변화율": round((c["new"] - c["prev"]) / abs(c["prev"]), 6), "크기": LABEL[c["case"]]})
    return out


def main():
    ctx = gms.load_ctx()
    SET_DIR.mkdir(parents=True, exist_ok=True)
    rows, agg, manifest, changes, review = build(ctx, SET_DIR)
    gms.write_csv(SET_DIR / gms.CSV_NAME, gms.CSV_COLS, rows)
    gms.write_csv(SET_DIR / gms.AGG_NAME, gms.AGG_COLS, agg)
    gms.write_csv(SET_DIR / "manifest.csv", gms.MANIFEST_COLS, manifest)
    gms.write_csv(SET_DIR / gms.CHANGES_NAME, CHANGE_COLS, changes)
    gms.write_csv(SET_DIR / REVIEW_NAME, REVIEW_COLS, review)
    print(f"파일 1개, 정답표 {len(rows):,}행, 집계 {len(agg)}행, 경계 칸 {len(changes)}개 -> {SET_DIR}")
    print("다음: python recalc_excel.py <세트 폴더>  ->  python generate_boundary_set.py verify <세트 폴더>")


def verify_all(set_dir):
    set_dir = Path(set_dir)
    manifest = list(csv.DictReader(open(set_dir / "manifest.csv", encoding="utf-8-sig")))
    bad = 0
    for row in manifest:
        try:
            gen.verify(set_dir / row["파일명"], bs.SET_ID, set_dir / gms.CSV_NAME)
        except SystemExit:
            bad += 1
    print(f"\n대조 {len(manifest)}개 파일, 불일치 있는 파일 {bad}개")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "verify":
        verify_all(sys.argv[2] if len(sys.argv) > 2 else SET_DIR)
    else:
        main()
