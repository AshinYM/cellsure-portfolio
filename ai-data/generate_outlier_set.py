#!/usr/bin/env python3
"""
내용상 이상치 변형본 세트 E03 생성 (오류 정의서 §4·§8·§9, 비차단 SCALE_OUTLIER)

    python generate_outlier_set.py                    S02 조직A 2026-09 기반 변형본 6개, 정답표, manifest, 변경목록 생성
    python generate_outlier_set.py verify [세트 폴더]  생성된 6개 파일의 이상치 심기 상태 점검

결과는 {DATA_DIR}/sets/E03_내용이상치6/ 에 만든다(환경 변수 CELLSURE_SET_DIR로 바꿀 수 있다).
내용상 이상치는 비차단 알림이며 값은 그대로 보존해 갭 탐지를 계속한다(AD-02·AD-15).
정답표에는 확인 필요(알림) 행과 직전 추정·승인 계획 갭 비교 행을 함께 기록한다.
"""
import copy
import csv
from decimal import Decimal
import os
import sys
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter as col_letter

import generate_monthly_set as gms
import generate_synthetic_opex as gen
import monthly_set as ms
import outlier_set as os_mod

SET_DIR = Path(os.environ.get("CELLSURE_SET_DIR", gen.DATA_DIR / "sets" / "E03_내용이상치6"))


def base_context(ctx):
    plan = gms.make_plan(ctx, ms.ORGS.index(os_mod.TARGET_ORG))
    plan["org"] = os_mod.TARGET_ORG
    lines, plan_value = gms.plan_fn(plan)
    chain = ms.build_chain(ms.base_values(lines, plan_value, gen.SPECIAL), lines, plan_value, gen.PROFILE)
    ms.check_declared(chain)
    return plan, lines, plan_value, chain


def change_row(code, spec):
    return {
        "조직": os_mod.TARGET_ORG,
        "기준월": ms.base_month(os_mod.TARGET_MONTH),
        "구분": f"내용상 이상치 {code}",
        "시트": spec["sheet"],
        "셀": spec["cell"],
        "기간": spec["period"],
        "직전 값(천원)": spec["old_value"],
        "새 값(천원)": spec["new_value"],
        "변화율": "",
        "크기": os_mod.NAME[code],
    }


def build_case(code, out_dir, plan, plan_value, chain):
    k = os_mod.TARGET_MONTH
    fname = os_mod.file_name(code)
    vals = copy.deepcopy(chain[k - 1]["vals"])
    prev_vals = chain[k - 2]["vals"]
    spec = os_mod.mutation_spec(code, vals)
    vals[spec["sheet_key"]][spec["line_idx"]][os_mod.TARGET_BLK][os_mod.TARGET_MONTH] = spec["new_value"]
    data = dict(
        ver=str(k), file=fname, boundary=k, vals=vals,
        p_cell=None, team_override=None, planted=[], controls=[], fixed=None,
        blocks={"opex": list(ms.BLOCKS), "rev": list(ms.BLOCKS)}, org_label=os_mod.TARGET_ORG,
        label_colors=True, monthly_types=True, dev=ms.file_deviation(k),
    )
    path = out_dir / fname
    gen.write_xlsx(data, plan, path)
    manifest = {
        "파일명": fname, "조직": os_mod.TARGET_ORG, "기준월": ms.base_month(k), "업로드 순서": k,
        "비교 기준 파일": os_mod.prev_file_name(), "시나리오 ID": os_mod.scenario_id(code),
        "기대 처리": os_mod.EXPECTED[code], "정답표 파일": gms.CSV_NAME, "집계 정답표 파일": "",
    }
    answer_rows = os_mod.build_answer_rows(fname, code, spec, prev_vals, plan_value, plan, gen.PROFILE)
    return answer_rows, manifest, change_row(code, spec)


def main():
    ctx = gms.load_ctx()
    SET_DIR.mkdir(parents=True, exist_ok=True)
    plan, _, plan_value, chain = base_context(ctx)
    rows, manifest, changes = [], [], []
    for code in os_mod.CASES:
        r_list, m, c = build_case(code, SET_DIR, plan, plan_value, chain)
        rows.extend(r_list)
        manifest.append(m)
        changes.append(c)
        print(f"{code}: {os_mod.file_name(code)} -> 기대 처리={os_mod.EXPECTED[code]} (정답표 {len(r_list)}행)")
    gms.write_csv(SET_DIR / gms.CSV_NAME, gms.CSV_COLS, rows)
    gms.write_csv(SET_DIR / "manifest.csv", gms.MANIFEST_COLS, manifest)
    gms.write_csv(SET_DIR / gms.CHANGES_NAME, gms.CHANGE_COLS, changes)
    print(f"\n파일 {len(manifest)}개, 정답표 {len(rows)}행(이슈+갭 공존) -> {SET_DIR}")
    print("다음: python recalc_excel.py <세트 폴더>  ->  python generate_outlier_set.py verify <세트 폴더>")


def _same_numeric(a, b) -> bool:
    if a is None:
        return False
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a) == str(b)


def summarize_truth_rows(all_truth: list[dict]) -> tuple[dict[str, dict], dict[str, int]]:
    """정답표 CSV 행에서 파일별 이슈 행과 갭 비교 행 개수를 집계한다(CSV 구성 확인용, xlsx 검사 아님)."""
    issue_by_file: dict[str, dict] = {}
    gap_count_by_file: dict[str, int] = {}
    for r in all_truth:
        fname = r["파일"]
        if r.get("gap_type"):
            gap_count_by_file[fname] = gap_count_by_file.get(fname, 0) + 1
        elif r.get("기대 상태") == "확인 필요 후보":
            issue_by_file[fname] = r
    return issue_by_file, gap_count_by_file


def extract_expected_reason(truth_row: dict) -> str | None:
    """정답표 비고에서 기대 reason(RATIO_HIGH·RATIO_LOW·ABSOLUTE_CEILING)을 꺼낸다."""
    for part in (truth_row.get("비고") or "").split(";"):
        part = part.strip()
        if part.startswith("reason="):
            val = part.split("=", 1)[1].strip()
            return val or None
    return None


def verify_cell_reason(wb, sheet_name: str, cell_addr: str, expected_reason: str | None) -> tuple[bool, str | None]:
    """해당 행의 TARGET_BLK 12개월 값에 규칙을 적용해 cell_addr의 reason이 기대와 같은지 확인한다."""
    sheet_key = "rev" if sheet_name == gen.SH_REV else "opex"
    row_num = int("".join(ch for ch in cell_addr if ch.isdigit()))
    ws = wb[sheet_name]
    row_values = {}
    for m in range(1, 13):
        addr = f"{col_letter(gen.col_of(sheet_key, os_mod.TARGET_BLK, m))}{row_num}"
        row_values[addr] = ws[addr].value
    hits = [h for h in os_mod.detect_scale_outliers(row_values, sheet=sheet_name) if h.key == cell_addr]
    got = hits[0].reason if len(hits) == 1 else None
    return (expected_reason is not None and got == expected_reason), got


def verify_all(set_dir):
    set_dir = Path(set_dir)
    manifest = list(csv.DictReader(open(set_dir / "manifest.csv", encoding="utf-8-sig")))
    all_truth = list(csv.DictReader(open(set_dir / gms.CSV_NAME, encoding="utf-8-sig")))
    issue_by_file, gap_count_by_file = summarize_truth_rows(all_truth)
    bad = 0
    for row in manifest:
        fname = row["파일명"]
        code = row["시나리오 ID"].split("-", 1)[1]
        trow = issue_by_file.get(fname)
        if trow is None:
            print(f"  {code:<14} FAIL ({fname} 정답표 이슈 행 없음)")
            bad += 1
            continue
        wb = openpyxl.load_workbook(set_dir / fname, data_only=False)
        cell_val = wb[trow["시트"]][trow["셀"]].value
        val_ok = _same_numeric(cell_val, trow["값"])
        want_reason = extract_expected_reason(trow)
        reason_ok, got_reason = verify_cell_reason(wb, trow["시트"], trow["셀"], want_reason)
        # 갭 2행 여부는 xlsx가 아니라 정답표 CSV 행 구성 확인이다
        gap_count = gap_count_by_file.get(fname, 0)
        ok = val_ok and reason_ok and gap_count == 2
        print(
            f"  {code:<14} {'OK' if ok else 'FAIL'} "
            f"({fname} {trow['셀']}={cell_val}, reason={got_reason}/{want_reason}, 정답표 행 구성(갭 비교 {gap_count}행))"
        )
        if not ok:
            bad += 1
    print(f"\n점검 {len(manifest)}개 파일, 불일치 {bad}개")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "verify":
        verify_all(sys.argv[2] if len(sys.argv) > 2 else SET_DIR)
    else:
        main()
