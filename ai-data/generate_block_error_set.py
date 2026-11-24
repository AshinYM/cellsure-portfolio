#!/usr/bin/env python3
"""
차단·오류 변형본 세트 E02 생성 (오류 정의서 §9, 11/20 AI/Data 결정)

    python generate_block_error_set.py                    S02 조직A 2026-09 기반 변형본 7개, 정답표, manifest, 변경목록 생성
    python generate_block_error_set.py verify [세트 폴더]  생성된 7개 파일의 오류 심기 상태 점검

결과는 {DATA_DIR}/sets/E02_차단7/ 에 만든다(환경 변수 CELLSURE_SET_DIR로 바꿀 수 있다). S02·E01 폴더는 건드리지 않는다.
차단 유형 5종(E3·E6·E20·VALUE_UNDECIDED·CODE_NA)은 갭을 계산하지 않으므로 갭·집계 정답을 만들지 않는다.
비차단 2종(E14 합계 불일치 SUM_MISMATCH · E11 확정 줄 키 중복)은 확인 필요 대상으로 기록한다.
"""
import csv
import os
import sys
from pathlib import Path

import openpyxl

import block_error_set as bes
import generate_monthly_set as gms
import generate_synthetic_opex as gen
import monthly_set as ms

SET_DIR = Path(os.environ.get("CELLSURE_SET_DIR", gen.DATA_DIR / "sets" / "E02_차단7"))


def base_context(ctx):
    plan = gms.make_plan(ctx, ms.ORGS.index(bes.TARGET_ORG))
    plan["org"] = bes.TARGET_ORG
    lines, plan_value = gms.plan_fn(plan)
    chain = ms.build_chain(ms.base_values(lines, plan_value, gen.SPECIAL), lines, plan_value, gen.PROFILE)
    ms.check_declared(chain)
    return plan, lines, plan_value, chain


def apply_xlsx_mutation(path, spec):
    """저장된 정상 기반 xlsx에 E02 단일 오류 변형을 적용해 덮어쓴다."""
    wb = openpyxl.load_workbook(path)
    kind = spec["kind"]
    if kind == "cell_override":
        wb[spec["sheet"]][spec["cell"]] = spec["new_value"]
    elif kind == "delete_sheet":
        del wb[spec["sheet"]]
    elif kind == "duplicate_key":
        ws = wb[spec["sheet"]]
        for col in spec["cols"]:
            ws[f"{col}{spec['target_row']}"] = ws[f"{col}{spec['source_row']}"].value
    else:
        raise ValueError(f"지원하지 않는 변형 방식: {kind}")
    wb.save(path)


def issue_row(file_name, code, spec, plan):
    """심은 오류 1건의 정답표 행."""
    row = {col: "" for col in gms.CSV_COLS}
    row.update({
        "파일": file_name,
        "버전": str(bes.TARGET_MONTH),
        "기준월": ms.base_month(bes.TARGET_MONTH),
        "세트ID": bes.SET_ID,
        "시나리오ID": bes.scenario_id(code),
        "비교 기준 파일": bes.prev_file_name(),
        "사업부코드": plan["bu_code"],
        "시트": spec["sheet"],
        "셀": spec["cell"] or "-",
        "칸 종류": "시트" if spec["kind"] == "delete_sheet" else "입력",
        "기간": spec["period"],
        "값": str(spec["new_value"]),
        "기대 상태": "확인 필요 후보",
        "사례 종류": bes.NAME[code],
        "비고": f"기대 처리={bes.EXPECTED[code]}",
    })
    return row


def change_row(code, spec):
    return {
        "조직": bes.TARGET_ORG,
        "기준월": ms.base_month(bes.TARGET_MONTH),
        "구분": f"오류 심기 {code}",
        "시트": spec["sheet"],
        "셀": spec["cell"] or "-",
        "기간": spec["period"],
        "직전 값(천원)": spec["old_value"],
        "새 값(천원)": spec["new_value"],
        "변화율": "",
        "크기": bes.NAME[code],
    }


def build_case(ctx, code, out_dir, plan, chain):
    k = bes.TARGET_MONTH
    fname = bes.file_name(code)
    spec = bes.mutation_spec(code, chain[k - 1]["vals"], plan)
    data = dict(
        ver=str(k), file=fname, boundary=k, vals=chain[k - 1]["vals"],
        p_cell=None, team_override=None, planted=[], controls=[], fixed=None,
        blocks={"opex": list(ms.BLOCKS), "rev": list(ms.BLOCKS)}, org_label=bes.TARGET_ORG,
        label_colors=True, monthly_types=True, dev=ms.file_deviation(k),
    )
    path = out_dir / fname
    gen.write_xlsx(data, plan, path)
    apply_xlsx_mutation(path, spec)
    manifest = {
        "파일명": fname, "조직": bes.TARGET_ORG, "기준월": ms.base_month(k), "업로드 순서": k,
        "비교 기준 파일": bes.prev_file_name(), "시나리오 ID": bes.scenario_id(code),
        "기대 처리": bes.EXPECTED[code], "정답표 파일": gms.CSV_NAME, "집계 정답표 파일": "",
    }
    return issue_row(fname, code, spec, plan), manifest, change_row(code, spec)


def main():
    ctx = gms.load_ctx()
    SET_DIR.mkdir(parents=True, exist_ok=True)
    plan, _, _, chain = base_context(ctx)
    rows, manifest, changes = [], [], []
    for code in bes.CASES:
        r, m, c = build_case(ctx, code, SET_DIR, plan, chain)
        rows.append(r)
        manifest.append(m)
        changes.append(c)
        print(f"{code}: {bes.file_name(code)} -> 기대 처리={bes.EXPECTED[code]}")
    gms.write_csv(SET_DIR / gms.CSV_NAME, gms.CSV_COLS, rows)
    gms.write_csv(SET_DIR / "manifest.csv", gms.MANIFEST_COLS, manifest)
    gms.write_csv(SET_DIR / gms.CHANGES_NAME, gms.CHANGE_COLS, changes)
    print(f"\n파일 {len(manifest)}개, 오류 정답 {len(rows)}행 -> {SET_DIR}")
    print("다음: python recalc_excel.py <세트 폴더>  ->  python generate_block_error_set.py verify <세트 폴더>")


def verify_all(set_dir):
    set_dir = Path(set_dir)
    manifest = list(csv.DictReader(open(set_dir / "manifest.csv", encoding="utf-8-sig")))
    bad = 0
    for row in manifest:
        code = row["시나리오 ID"].split("-", 1)[1]
        wb = openpyxl.load_workbook(set_dir / row["파일명"], data_only=False)
        ok = True
        if code == "E20":
            ok = gen.SH_REV not in wb.sheetnames
        elif code == "E3":
            ok = wb[gen.SH_OPEX]["BB11"].value == bes.NON_NUMERIC_TEXT
        elif code == "E6":
            ok = str(wb[gen.SH_OPEX]["J11"].value) == bes.UNKNOWN_BUDGET_CODE
        elif code == "E14":
            ok = wb[gen.SH_OPEX]["AS11"].value == bes.OVERWRITE_ANNUAL_VALUE
        elif code == "VALUE_UNDECIDED":
            ok = wb[gen.SH_OPEX]["BB11"].value == bes.UNDECIDED_TEXT
        elif code == "CODE_NA":
            ok = str(wb[gen.SH_OPEX]["H11"].value) == bes.UNKNOWN_TASK_CODE
        elif code == "E11":
            ws = wb[gen.SH_OPEX]
            ok = all(ws[f"{c}11"].value == ws[f"{c}12"].value for c in bes.OPEX_KEY_COLS)
        print(f"  {code:<16} {'OK' if ok else 'FAIL'} ({row['파일명']})")
        if not ok:
            bad += 1
    print(f"\n점검 {len(manifest)}개 파일, 불일치 {bad}개")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "verify":
        verify_all(sys.argv[2] if len(sys.argv) > 2 else SET_DIR)
    else:
        main()
