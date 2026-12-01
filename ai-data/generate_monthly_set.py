#!/usr/bin/env python3
"""
월별 연간 샘플 세트 S02 생성 (규칙 문서 4.9 SR-M, CELL-71)

    python generate_monthly_set.py                       5조직 × 2026년 1~12월 = 60파일, 정답표 2개, manifest 생성
    python generate_monthly_set.py --org-names <파일>     psql 변수 org_a_name~org_e_name으로 답안지 A2 표시
    python generate_monthly_set.py verify [세트 폴더]     엑셀로 재계산한 파일을 정답표와 대조
    python generate_monthly_set.py changes               단계별 변경 선언 목록(변경목록.csv)만 다시 만든다

결과는 {DATA_DIR}/sets/S02_연간60/ 에 만든다(환경 변수 CELLSURE_SET_DIR로 바꿀 수 있다). S01(out/)은 건드리지 않는다.
재계산은 recalc_excel.py로 한다(SR-S10). 값 규칙과 변경 선택은 monthly_set.py, 파일·정답표 쓰기는 생성기 함수를 그대로 쓴다.
"""
import argparse
import csv
import os
import re
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter as L

import generate_synthetic_opex as gen
import monthly_set as ms
from answer_key_columns import finish_row

SET_DIR = Path(os.environ.get("CELLSURE_SET_DIR", gen.DATA_DIR / "sets" / "S02_연간60"))
EXTRA_COLS = ["기준월", "세트ID", "시나리오ID", "비교 기준 파일"]        # SR-M13: 기존 열 뒤에만 붙인다
CSV_COLS = gen.CSV_COLS + EXTRA_COLS
AGG_COLS = gen.AGG_COLS + EXTRA_COLS
MANIFEST_COLS = ["파일명", "조직", "기준월", "업로드 순서", "비교 기준 파일", "시나리오 ID", "기대 처리",
                 "정답표 파일", "집계 정답표 파일"]
CSV_NAME, AGG_NAME = "정답표_첨부1.csv", "정답표_집계_첨부1.csv"
CHANGES_NAME = "변경목록.csv"
CHANGE_COLS = ["조직", "기준월", "구분", "시트", "셀", "기간", "직전 값(천원)", "새 값(천원)", "변화율", "크기"]
KIND_NAME = {"gap": "갭 후보", "control": "대조군", "agg": "집계 시험 줄"}
ORG_NAME_VARS = tuple(f"org_{letter}_name" for letter in "abcde")


def parse_org_names(text):
    names = {}
    for line in text.splitlines():
        fields = line.split(maxsplit=2)
        if len(fields) < 2 or fields[0] != r"\set" or fields[1] not in ORG_NAME_VARS:
            continue
        var = fields[1]
        if var in names:
            raise ValueError(f"조직 이름 변수가 중복되었습니다: {var}")
        value = re.fullmatch(r"'((?:[^'\\]|\\['\\])+)'", fields[2].rstrip()) if len(fields) == 3 else None
        if not value or not value[1].strip():
            raise ValueError(f"조직 이름은 작은따옴표로 감싼 빈칸 아닌 값이어야 합니다: {var}")
        names[var] = re.sub(r"\\(['\\])", r"\1", value[1])
    missing = [var for var in ORG_NAME_VARS if var not in names]
    if missing:
        raise ValueError(f"조직 이름 변수가 누락되었습니다: {', '.join(missing)}")
    return tuple(names[var] for var in ORG_NAME_VARS)


def make_plan(ctx, k):
    """OpEx 8줄·코드·팀은 S01과 같은 규칙, 매출은 양식 5~39행 35줄 전부 (SR-M9)"""
    plan = gen.make_plan(ctx, k)
    first = gen.REV_ROWS[0]
    plan["rev"] = [dict(spec, row=first + j, cat=ctx["rev_cats"][first + j], mgr=f"담당자{j + 9}",
                        texts=ctx["rev_texts"][first + j]) for j, spec in enumerate(ms.revenue_specs())]
    return plan


def plan_fn(plan):
    lines = {"opex": plan["lines"], "rev": plan["rev"]}
    return lines, lambda sheet, i, blk, m: gen.plan_value(lines[sheet][i], blk, m)


def _gap_rows(add, truth, plan, k, sizes):
    for t in truth:
        sheet, i, m = t["sheet"], t["i"], t["m"]
        ln = plan["lines"][i] if sheet == "opex" else plan["rev"][i]
        r = gen.line_row(sheet, plan, i)
        common = dict(시트=gen.SH_OPEX if sheet == "opex" else gen.SH_REV, 팀코드=ln.get("team", ""),
                      예산코드=ln.get("budget", ""), 계정=ln["acct"] if sheet == "opex" else ln["cat"])
        what = "직전 월 파일 추정" if t["pair"] == "prev" else "같은 달 계획"
        size = sizes.get((sheet, i, m), "")
        add(**dict(common, 셀=f"{L(gen.col_of(sheet, '26AE', m))}{r}", 기간=f"2026-{m:02d}",
                   **{"값 유형": gen.val_type("26AE", m, k), "칸 종류": "입력", "값": t["new"], "단위": "천원",
                      "비교 기준 값": t["base"], "변동 금액": t["d"],
                      "변동률": "" if t["pct"] is None else round(t["pct"], 6),
                      "gap_type": t["gap_type"], "compare_value_type": t["compare"],
                      "프로파일 ID": gen.PROFILE["id"],
                      "기대 상태": "갭 후보" if t["gap"] else "정상(허용치 내)",
                      "대조군 구분": "의도" if t["control"] else "",
                      "비고": f"기준={what}" + ("; 기준 불일치(금액·증감률 판정이 갈림)" if t["mism"] else "")
                      + (f"; 크기 {size}" if size and not t["control"] else "")}))


def records(data, plan, ctx, truth, controls, sizes):
    """정답표 행 (SR-K). 갭 행은 승인본 대비와 계획 대비를 한 쌍씩 적는다(SR-G14)"""
    rows = []
    add = gen._make_adder(rows, data["ver"], plan["bu_code"], data["file"])
    planted = {(t["sheet"], t["i"], t["m"]): t for t in truth if t["gap"]}
    ctrl = {key: True for key in controls}
    for sheet, lines, sname in (("opex", plan["lines"], gen.SH_OPEX), ("rev", plan["rev"], gen.SH_REV)):
        for i, ln in enumerate(lines):
            r = gen.line_row(sheet, plan, i)
            common = dict(시트=sname, 팀코드=ln.get("team", ""), 예산코드=ln.get("budget", ""),
                          계정=ln["acct"] if sheet == "opex" else ln["cat"])
            if sheet == "opex":
                gen._opex_input_rows(add, data, ln, i, r, common,
                                     dict([data["team_override"]]) if data.get("team_override") else {})
            else:
                gen._rev_input_rows(add, plan, ln, r, common)
                for col, text in zip((2, 3, 4), ln["texts"]):          # 관리분류·중분류·소분류 원문(분리·정규화하지 않음)
                    if not text:                                        # 양식에서 비어 있는 칸은 행을 만들지 않는다
                        continue
                    add(**{**common, "셀": f"{L(col)}{r}", "칸 종류": "텍스트", "값": text,
                           "비고": "매출 B~D 원문 보존(SR-M19), 답안지 집계 조건은 A+B"})
            gen._month_rows(add, data, sheet, gen.blocks_of(data, sheet), ln, i, r, common, planted, ctrl)
    _gap_rows(add, truth, plan, data["boundary"], sizes)
    gen._formula_rows(add, data, plan, ctx)
    return [finish_row(r) for r in rows]


def with_extra(rows, k, org, prev_file):
    return [{**r, "기준월": ms.base_month(k), "세트ID": ms.SET_ID, "시나리오ID": ms.scenario_id(k),
             "비교 기준 파일": prev_file} for r in rows]


def color_kind(cell):
    """6행 라벨 글자색: 빨강 / 검정. 엑셀이 저장하면 표기(indexed·rgb)가 바뀔 수 있어 느슨하게 본다"""
    c = cell.font.color
    if c is None:
        return "black"
    if c.type == "indexed":
        return "red" if c.indexed == 2 else "black"
    if c.type == "rgb":
        return "red" if str(c.rgb).upper().endswith("FF0000") else "black"
    return "black"


def file_checks(path, data, plan):
    """S02 파일 점검 (SR-V32·V33·V29). 재계산 전후 모두 읽기만 한다"""
    wb = openpyxl.load_workbook(path)
    ox, rv, an = wb[gen.SH_OPEX], wb[gen.SH_REV], wb[gen.SH_ANS]
    for ws, rows, cols0, n in ((ox, gen.OPEX_ROWS, gen.OPEX_COL0, 5), (rv, gen.REV_ROWS, gen.REV_COL0, 4)):
        for r in range(rows[0], rows[1] + 1):
            for k in range(3, n):                                    # '27 계획·'27 추정 블록
                for m in range(1, 13):
                    assert ws.cell(r, cols0 + gen.WIDTH * k + m).value is None, f"'27 블록 칸이 비어 있지 않음 {ws.title} r{r}"
    assert an["A5"].value == plan["bu_name"]
    assert an["A2"].value == f"▣ 조직명: {data['org_label']}", "답안지 A2 조직 표시 이름이 일치하지 않습니다"
    for r in range(gen.REV_ROWS[0], gen.REV_ROWS[1] + 1):
        assert rv.cell(r, gen.REV_INPUT_COLS["org"]).value == plan["bu_name"], f"매출 A열이 A5와 다름 r{r}"
    for m in range(1, 13):
        cell = an.cell(6, gen.ANS_COL0 + gen.WIDTH * 2 + m)
        want = "실적" if m <= data["boundary"] else "추정"
        assert cell.value == want and color_kind(cell) == ("black" if want == "실적" else "red"), (m, cell.value)


def build_org(ctx, k, org, out_dir, *, org_label=None):
    plan = make_plan(ctx, k)
    plan["org"] = org
    lines, plan_value = plan_fn(plan)
    vals1 = ms.base_values(lines, plan_value, gen.SPECIAL)
    chain = ms.build_chain(vals1, lines, plan_value, gen.PROFILE)
    ms.check_declared(chain)
    rows, agg, manifest = [], [], []
    for step in chain:
        mo = step["month"]
        prev = chain[mo - 2] if mo > 1 else None
        controls = ms.declared_controls(chain, mo)
        truth = ms.gap_truth(step, prev, controls, lines, plan_value, gen.PROFILE)
        sizes = {(c["sheet"], c["i"], c["month"]): c["size"] for s in chain[:mo] for c in s["changes"] if c["size"]}
        prev_file = ms.file_name(org, mo - 1) if prev else ""
        data = dict(ver=str(mo), file=ms.file_name(org, mo), boundary=mo, vals=step["vals"], p_cell=None,
                    team_override=None, planted=[], controls=[], fixed=None,
                    blocks={"opex": list(ms.BLOCKS), "rev": list(ms.BLOCKS)}, org_label=org_label or org, label_colors=True,
                    monthly_types=True, dev=ms.file_deviation(mo))
        rows += with_extra(records(data, plan, ctx, truth, controls, sizes), mo, org, prev_file)
        agg += with_extra(gen.aggregate_rows(data, plan, ctx, months=list(range(ms.AGG_START, mo + 1))), mo, org, prev_file)
        path = out_dir / data["file"]
        gen.write_xlsx(data, plan, path)
        gen.file_checks(data, plan, ctx, path)
        file_checks(path, data, plan)
        manifest.append({"파일명": data["file"], "조직": org, "기준월": ms.base_month(mo), "업로드 순서": mo,
                         "비교 기준 파일": prev_file, "시나리오 ID": ms.scenario_id(mo), "기대 처리": "",
                         "정답표 파일": CSV_NAME, "집계 정답표 파일": AGG_NAME})
    return rows, agg, manifest


def change_rows(plan, chain, org):
    """단계별 선언 변경 목록 (SR-M17 ③). 엑셀을 만들지 않고 계산만 한다"""
    out = []
    for step in chain:
        for c in step["changes"]:
            sheet = c["sheet"]
            r = gen.line_row(sheet, plan, c["i"])
            out.append({"조직": org, "기준월": ms.base_month(step["month"]), "구분": KIND_NAME[c["kind"]],
                        "시트": gen.SH_OPEX if sheet == "opex" else gen.SH_REV,
                        "셀": f"{L(gen.col_of(sheet, '26AE', c['month']))}{r}", "기간": ms.base_month(c["month"]),
                        "직전 값(천원)": c["prev"], "새 값(천원)": c["new"], "변화율": round(c["frac"], 4),
                        "크기": c["size"]})
    return out


def chains(ctx):
    """조직별 (plan, chain). 엑셀을 쓰지 않는 계산"""
    for k, org in enumerate(ms.ORGS):
        plan = make_plan(ctx, k)
        lines, plan_value = plan_fn(plan)
        chain = ms.build_chain(ms.base_values(lines, plan_value, gen.SPECIAL), lines, plan_value, gen.PROFILE)
        ms.check_declared(chain)
        yield org, plan, chain


def load_ctx():
    ctx = gen.read_template(gen.TEMPLATE)
    tpl_rev = openpyxl.load_workbook(gen.TEMPLATE)[gen.SH_REV]
    ctx["rev_texts"] = {r: tuple(tpl_rev.cell(r, c).value or "" for c in (2, 3, 4))
                        for r in range(gen.REV_ROWS[0], gen.REV_ROWS[1] + 1)}
    return ctx


def write_changes():
    rows = []
    for org, plan, chain in chains(load_ctx()):
        rows += change_rows(plan, chain, org)
    SET_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(SET_DIR / CHANGES_NAME, CHANGE_COLS, rows)
    print(f"변경 목록 {len(rows):,}행 -> {SET_DIR / CHANGES_NAME}")


def write_csv(path, cols, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main(org_names=ms.ORGS):
    ctx = load_ctx()
    SET_DIR.mkdir(parents=True, exist_ok=True)
    rows, agg, manifest = [], [], []
    for k, (org, org_label) in enumerate(zip(ms.ORGS, org_names, strict=True)):
        r, a, m = build_org(ctx, k, org, SET_DIR, org_label=org_label)
        rows += r
        agg += a
        manifest += m
        print(f"{org}: 파일 {len(m)}개, 정답표 {len(r):,}행, 집계 {len(a)}행")
    write_csv(SET_DIR / CSV_NAME, CSV_COLS, rows)
    write_csv(SET_DIR / AGG_NAME, AGG_COLS, agg)
    write_csv(SET_DIR / "manifest.csv", MANIFEST_COLS, manifest)
    write_changes()
    print(f"\n정답표 {len(rows):,}행 / 집계 정답표 {len(agg):,}행 / 엑셀 {len(manifest)}개 -> {SET_DIR}")
    print("다음: python recalc_excel.py <세트 폴더>  ->  python generate_monthly_set.py verify <세트 폴더>")


def verify_all(set_dir):
    set_dir = Path(set_dir)
    manifest = list(csv.DictReader(open(set_dir / "manifest.csv", encoding="utf-8-sig")))
    bad = 0
    for row in manifest:
        try:
            gen.verify(set_dir / row["파일명"], "S02", set_dir / CSV_NAME)
        except SystemExit:
            bad += 1
    print(f"\n대조 {len(manifest)}개 파일, 불일치 있는 파일 {bad}개")
    raise SystemExit(1 if bad else 0)


def cli(argv=None):
    parser = argparse.ArgumentParser(description="월별 연간 샘플 세트 S02 생성 및 검증")
    parser.add_argument("mode", nargs="?", choices=("verify", "changes"))
    parser.add_argument("set_dir", nargs="?", type=Path, default=SET_DIR)
    parser.add_argument("--org-names", type=Path, metavar="파일", help="생성 시 답안지 A2에 표시할 psql 조직 이름")
    args = parser.parse_args(argv)
    if args.org_names and args.mode:
        parser.error("--org-names는 S02 파일 생성에 사용합니다")
    if args.mode == "verify":
        verify_all(args.set_dir)
    elif args.mode == "changes":
        write_changes()
    else:
        names = ms.ORGS
        if args.org_names:
            try:
                names = parse_org_names(args.org_names.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError):
                parser.error("조직 이름 파일을 UTF-8로 읽을 수 없습니다")
            except ValueError as exc:
                parser.error(str(exc))
        main(names)


if __name__ == "__main__":
    cli()
