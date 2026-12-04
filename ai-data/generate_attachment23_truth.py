"""첨부2·3 합성 샘플(S03) 독립 정답표 CSV 생성 및 BE 파서 결과 채점 스크립트.

원본 합성 샘플(.xlsx)을 openpyxl로 직접 읽어 양식 구조 기준 정답표 CSV
(`정답표_첨부2.csv`, `정답표_첨부3.csv`)를 생성하고, BE 파서 덤프 CSV와 비교해
`unit_conversion_accuracy` 등 지표를 산출한다.

사용법:
    # 정답표 CSV 생성
    python3 generate_attachment23_truth.py --sample-dir /path/to/s03/xlsx --out-dir /path/to/out

    # 정답표 생성 + BE 파서 덤프 채점
    python3 generate_attachment23_truth.py --sample-dir /path/to/s03/xlsx --out-dir /path/to/out --be-dump /path/to/be_dump.csv

    # 이미 생성된 정답표로 BE 파서 덤프만 재채점
    python3 generate_attachment23_truth.py --out-dir /path/to/out --be-dump /path/to/be_dump.csv --compare-only

환경변수:
    CELLSURE_S03_SAMPLE_DIR : --sample-dir 미지정 시 기본 샘플 xlsx 폴더
    CELLSURE_DATA_DIR       : --out-dir 미지정 시 기본 출력 상위 폴더 (기본값: 스크립트 폴더)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

SCRIPT_DIR = Path(__file__).resolve().parent

# 정답표_첨부1.csv와 동일한 28개 컬럼
CSV_COLUMNS = [
    "버전", "파일", "시트", "셀", "사업부코드", "팀코드", "예산코드", "계정",
    "기간", "값 유형", "칸 종류", "값", "단위", "억원 환산", "기대 상태",
    "사례 종류", "비교 기준 값", "변동 금액", "변동률", "gap_type",
    "compare_value_type", "프로파일 ID", "대조군 구분", "수기 검수", "비고",
    "gap_comparison_comparison_kind", "baseline_value_type", "current_value_type",
]

HUNDRED_MILLION_TO_THOUSAND = Decimal("100000")  # 1억원 = 100,000천원
RATIO_LABELS = {"영업이익률", "EBITDA margin", "세전이익률", "유효법인세율", "당기순이익율"}


def clean_decimal(val) -> Decimal:
    """float/int 값을 부동소수점 노이즈 없이 Decimal로 변환한다."""
    if isinstance(val, int):
        return Decimal(val)
    return Decimal(f"{val:.15g}")


def fmt_decimal(d: Decimal) -> str:
    """불필요한 뒤 0과 지수 표기를 제거한 일반 소수 문자열."""
    norm = d.normalize()
    s = format(norm, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def is_formula(val_f) -> bool:
    return isinstance(val_f, str) and val_f.startswith("=")


def parse_year(text) -> int | None:
    if text is None:
        return None
    s = re.sub(r"\s+", "", str(text))
    m = re.fullmatch(r"'?(\d{4}|\d{2})년", s)
    if not m:
        return None
    y = int(m.group(1))
    return 2000 + y if y < 100 else y


def parse_month(text) -> int | None:
    if text is None:
        return None
    m = re.fullmatch(r"(\d{1,2})월", str(text).strip())
    if not m:
        return None
    mo = int(m.group(1))
    return mo if 1 <= mo <= 12 else None


def make_row(**kwargs) -> dict:
    row = {c: "" for c in CSV_COLUMNS}
    row.update(kwargs)
    return row


# -------------------------------------------------------------------
# 첨부2 (1.연결PL, 2.상세PL)
# -------------------------------------------------------------------
# (시트, 연도 행, 구분 행, 월 행, 첫 데이터 행, 구간 열, 구간 접두, 기본 구간, 라벨 열들)
ATTACHMENT2_SHEET_SPECS = [
    ("1.연결PL", 2, 3, 4, 5, "A", None, None, ["C", "D"]),
    ("2.상세PL", 2, 3, 5, 6, "A", "■", "별도", ["A", "B", "C", "D"]),
]
PERIOD_KINDS = ("실적", "계획", "추정")


@dataclass(frozen=True)
class _A2Row:
    file_name: str
    sheet: str
    section: str | None
    account_path: str
    is_ratio: bool


def _a2_periods(ws_v, y_row: int, k_row: int, m_row: int) -> list[tuple[int, str, str]]:
    periods: list[tuple[int, str, str]] = []
    cur_year: int | None = None
    cur_kind: str | None = None
    for col in range(1, ws_v.max_column + 1):
        yt = ws_v.cell(y_row, col).value
        kt = ws_v.cell(k_row, col).value
        mt = ws_v.cell(m_row, col).value
        if yt is not None and str(yt).strip() != "":
            cur_year = parse_year(yt)
        if kt is not None and str(kt).strip() != "":
            kt_s = str(kt).strip()
            cur_kind = kt_s if kt_s in PERIOD_KINDS else None
        mo = parse_month(mt)
        if mo is not None and cur_year is not None and cur_kind is not None:
            periods.append((col, f"{cur_year}-{mo:02d}", cur_kind))
    return periods


def _a2_find_label(ws_v, r: int, line_col_idxs: list[int], ancestors: list[str | None]):
    """행의 라벨(가장 왼쪽 값)을 찾고, 그 깊이 아래 조상을 비운 새 조상 목록과 함께 돌려준다."""
    for depth, cidx in enumerate(line_col_idxs):
        lv = ws_v.cell(r, cidx).value
        if lv is not None and str(lv).strip() != "":
            label = str(lv).strip()
            return label, [*ancestors[:depth], label, *([None] * (len(ancestors) - depth - 1))]
    return None, ancestors


def _a2_number(ws_v, r: int, col: int):
    """숫자 칸만 값을 돌려준다(빈 칸·오류 문자열·불리언·문자열은 None)."""
    vv = ws_v.cell(r, col).value
    if vv is None or (isinstance(vv, str) and (vv.strip() == "" or vv.strip().startswith("#"))):
        return None
    if isinstance(vv, bool) or not isinstance(vv, (int, float)):
        return None
    return vv


def _a2_row_cells(ws_v, ws_f, r: int, periods: list[tuple[int, str, str]], rc: _A2Row) -> list[dict]:
    rows: list[dict] = []
    for col, period_str, kind_str in periods:
        vv = _a2_number(ws_v, r, col)
        if vv is None:
            continue
        vf = ws_f.cell(r, col).value
        raw_dec = clean_decimal(vv)
        if rc.is_ratio:
            norm_str, unit_str, eok_str = fmt_decimal(raw_dec), "비율", ""
        else:
            norm_str, unit_str, eok_str = fmt_decimal(raw_dec * HUNDRED_MILLION_TO_THOUSAND), "억원", fmt_decimal(raw_dec)
        rows.append(make_row(
            버전="v1",
            파일=rc.file_name,
            시트=rc.sheet,
            셀=f"{get_column_letter(col)}{r}",
            사업부코드=rc.section or "",
            계정=rc.account_path,
            기간=period_str,
            **{"값 유형": kind_str, "칸 종류": "수식" if is_formula(vf) else "입력"},
            값=norm_str,
            단위=unit_str,
            **{"억원 환산": eok_str, "기대 상태": "정상"},
        ))
    return rows


def _a2_sheet_rows(file_name: str, ws_v, ws_f, spec: tuple) -> list[dict]:
    sname, y_row, k_row, m_row, first_row, sec_col, sec_prefix, def_sec, line_cols = spec
    sec_col_idx = column_index_from_string(sec_col)
    line_col_idxs = [column_index_from_string(c) for c in line_cols]
    periods = _a2_periods(ws_v, y_row, k_row, m_row)

    rows: list[dict] = []
    section = def_sec
    ancestors: list[str | None] = [None] * len(line_col_idxs)
    for r in range(first_row, ws_v.max_row + 1):
        sec_val = ws_v.cell(r, sec_col_idx).value
        sec_text = str(sec_val).strip() if sec_val is not None and str(sec_val).strip() != "" else None
        if sec_text is not None and (sec_prefix is None or sec_text.startswith(sec_prefix)):
            section = sec_text if sec_prefix is None else sec_text[len(sec_prefix):].strip()
            ancestors = [None] * len(line_col_idxs)
            continue

        label, ancestors = _a2_find_label(ws_v, r, line_col_idxs, ancestors)
        path_parts = [a for a in ancestors if a]
        account_path = ">".join(path_parts) if label else (">".join(path_parts + [f"행{r}"]) if path_parts else f"행{r}")
        rc = _A2Row(file_name, sname, section, account_path, label in RATIO_LABELS)
        rows.extend(_a2_row_cells(ws_v, ws_f, r, periods, rc))
    return rows


def extract_attachment2(xlsx_path: Path) -> list[dict]:
    file_name = unicodedata.normalize("NFC", xlsx_path.name)
    wb_v = openpyxl.load_workbook(xlsx_path, data_only=True)
    wb_f = openpyxl.load_workbook(xlsx_path, data_only=False)
    rows_out: list[dict] = []
    for spec in ATTACHMENT2_SHEET_SPECS:
        rows_out.extend(_a2_sheet_rows(file_name, wb_v[spec[0]], wb_f[spec[0]], spec))
    return rows_out


# -------------------------------------------------------------------
# 첨부3 (투자사업 총괄표 , 이월사업 총괄표, 고정자산 취득계획)
# -------------------------------------------------------------------
# (시트, 제목 열, 제목 접두, 머리 행 수, 라벨 열, 합계 라벨, 금액 열들)
ATTACHMENT3_PROJECT_SPECS = [
    ("투자사업 총괄표", "B", "▣", 2, "I", "합계", {"AL"}),
    ("이월사업 총괄표", "B", "▣", 1, "I", "합계", {"N", "O", "P", "Q", "R"}),
]
FIXED_ASSET_SHEET = "고정자산 취득계획"
FIXED_ASSET_YEAR_ROW, FIXED_ASSET_MONTH_ROW = 9, 10


def _a3_find_sheet(wb_v, target: str) -> str:
    for n in wb_v.sheetnames:
        if n.strip() == target.strip():
            return n
    raise KeyError(f"시트 없음: {target}")


def _a3_number(ws_v, ws_f, r: int, col: int):
    """숫자 칸이면 (Decimal 값, 칸 종류)를, 아니면 None을 돌려준다."""
    vv = ws_v.cell(r, col).value
    if vv is None or isinstance(vv, bool) or not isinstance(vv, (int, float)):
        return None
    vf = ws_f.cell(r, col).value
    return clean_decimal(vv), "수식" if is_formula(vf) else "입력"


def _a3_cell_row(ctx: dict, col: int, r: int, cell: tuple[Decimal, str], **fields) -> dict:
    raw_dec, cell_kind = cell
    return make_row(
        버전="v1",
        **ctx,
        셀=f"{get_column_letter(col)}{r}",
        **{"칸 종류": cell_kind},
        값=fmt_decimal(raw_dec * HUNDRED_MILLION_TO_THOUSAND),
        단위="억원",
        **{"억원 환산": fmt_decimal(raw_dec), "기대 상태": "정상"},
        **fields,
    )


def _squash_ws(value) -> str | None:
    return re.sub(r"\s+", "", str(value)) if value is not None and str(value).strip() != "" else None


def _a3_header_columns(ws_v, main_r: int, sub_r: int | None, amt_idxs: set[int]):
    """블록 머리 행에서 기간 열과 금액 열을 찾는다."""
    periods: list[tuple[int, str]] = []
    amts: list[tuple[int, str]] = []
    cur_year = None
    for col in range(1, ws_v.max_column + 1):
        top = _squash_ws(ws_v.cell(main_r, col).value)
        bot = _squash_ws(ws_v.cell(sub_r, col).value if sub_r else None)
        if top is not None:
            cur_year = parse_year(top)
        mo = parse_month(bot)
        header = bot if bot is not None else top
        if col in amt_idxs:
            if header:
                amts.append((col, header))
        elif mo is not None and cur_year is not None:
            periods.append((col, f"{cur_year}-{mo:02d}"))
        elif bot in ("연간", "합계"):
            pass
        elif bot is None and top is not None and parse_year(top) is not None:
            periods.append((col, f"{parse_year(top)}연간"))
    return periods, amts


def _a3_project_row_cells(ws_v, ws_f, r: int, ctx: dict, periods, amts) -> list[dict]:
    rows: list[dict] = []
    for col, p_str in periods:
        cell = _a3_number(ws_v, ws_f, r, col)
        if cell is not None:
            rows.append(_a3_cell_row(ctx, col, r, cell, 기간=p_str, **{"값 유형": "계획"}))
    for col, hdr in amts:
        cell = _a3_number(ws_v, ws_f, r, col)
        if cell is not None:
            rows.append(_a3_cell_row(ctx, col, r, cell, 기간="", **{"값 유형": ""}, 비고=hdr))
    return rows


def _a3_project_rows(file_name: str, sname: str, ws_v, ws_f, spec: tuple) -> list[dict]:
    _, title_col, title_prefix, header_rows, label_col, total_label, amount_cols = spec
    t_idx = column_index_from_string(title_col)
    l_idx = column_index_from_string(label_col)
    amt_idxs = {column_index_from_string(c) for c in amount_cols}

    rows: list[dict] = []
    r = 1
    block = None
    periods: list[tuple[int, str]] = []
    amts: list[tuple[int, str]] = []
    while r <= ws_v.max_row:
        tv = ws_v.cell(r, t_idx).value
        title = str(tv).strip() if tv is not None and str(tv).strip() != "" else None
        if title is not None and title.startswith(title_prefix):
            sub_r = r + 2 if header_rows > 1 else None
            periods, amts = _a3_header_columns(ws_v, r + 1, sub_r, amt_idxs)
            if periods or amts:
                block = title[len(title_prefix):].strip()
                r += header_rows + 1
            else:
                block = None
                r += 1
            continue

        if block is None:
            r += 1
            continue

        is_total = (title == total_label)
        lv = ws_v.cell(r, l_idx).value
        label = total_label if is_total else (str(lv).strip() if lv is not None and str(lv).strip() != "" else f"행{r}")
        ctx = {"파일": file_name, "시트": sname, "사업부코드": block, "계정": label}
        rows.extend(_a3_project_row_cells(ws_v, ws_f, r, ctx, periods, amts))

        if is_total:
            block = None
        r += 1
    return rows


def _a3_fixed_asset_rows(file_name: str, sname: str, ws_v, ws_f) -> list[dict]:
    y_row, m_row = FIXED_ASSET_YEAR_ROW, FIXED_ASSET_MONTH_ROW
    cur_year = None
    asset_periods: list[tuple[int, str]] = []
    for col in range(1, ws_v.max_column + 1):
        yt = ws_v.cell(y_row, col).value
        if yt is not None and str(yt).strip() != "":
            cur_year = parse_year(yt)
        mo = parse_month(ws_v.cell(m_row, col).value)
        if mo is not None and cur_year is not None:
            asset_periods.append((col, f"{cur_year}-{mo:02d}"))

    rows: list[dict] = []
    project = None
    asset_class = ""
    for r in range(m_row + 1, ws_v.max_row + 1):
        pv = ws_v.cell(r, 3).value
        if pv is not None and str(pv).strip() != "":
            project = str(pv).strip()
            asset_class = ""
        cv = ws_v.cell(r, 4).value
        if cv is not None and str(cv).strip() != "":
            asset_class = str(cv).strip()
        if project is None:
            continue
        ev = ws_v.cell(r, 5).value
        label = "Total" if asset_class == "Total" else (str(ev).strip() if ev is not None and str(ev).strip() != "" else f"행{r}")
        ctx = {"파일": file_name, "시트": sname, "사업부코드": project, "계정": f"{asset_class}>{label}"}
        for col, p_str in asset_periods:
            cell = _a3_number(ws_v, ws_f, r, col)
            if cell is not None:
                rows.append(_a3_cell_row(ctx, col, r, cell, 기간=p_str, **{"값 유형": "계획"}))
    return rows


def extract_attachment3(xlsx_path: Path) -> list[dict]:
    file_name = unicodedata.normalize("NFC", xlsx_path.name)
    wb_v = openpyxl.load_workbook(xlsx_path, data_only=True)
    wb_f = openpyxl.load_workbook(xlsx_path, data_only=False)
    rows_out: list[dict] = []
    for spec in ATTACHMENT3_PROJECT_SPECS:
        sname = _a3_find_sheet(wb_v, spec[0])
        rows_out.extend(_a3_project_rows(file_name, sname, wb_v[sname], wb_f[sname], spec))
    sname = _a3_find_sheet(wb_v, FIXED_ASSET_SHEET)
    rows_out.extend(_a3_fixed_asset_rows(file_name, sname, wb_v[sname], wb_f[sname]))
    return rows_out


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def compare_with_be(truth_rows: list[dict], be_csv: Path, template_key: str) -> dict:
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    import evaluate_parser as ev

    prof = ev.load_profile()
    t = ev.build_truth(truth_rows, prof)

    be_values = {}
    be_raw = {}
    be_recognized = set()
    be_all_keys = set()

    with open(be_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["template_key"] != template_key:
                continue
            k = (r["file"], r["sheet"], r["source_cell"])
            be_all_keys.add(k)
            be_values[k] = r["normalized_value"]
            be_raw[k] = r["raw_value"]
            if r["recognized"].lower() == "true":
                be_recognized.add(k)

    s = ev.SystemOutput(values=be_values, raw_values=be_raw, recognized_cells=be_recognized)
    m = ev.evaluate(t, s)

    truth_keys = set(t.values.keys())
    only_in_truth = truth_keys - be_all_keys
    only_in_be = be_all_keys - truth_keys

    all_amount_truth = {
        (r["파일"], r["시트"], r["셀"]): r["값"]
        for r in truth_rows
        if r["단위"] == "억원"
    }
    all_amount_hit = sum(1 for k, v in all_amount_truth.items() if k in s.values and ev.same_number(s.values[k], v))

    return {
        "template_key": template_key,
        "truth_rows": len(truth_rows),
        "be_cells": len(be_all_keys),
        "only_in_truth": len(only_in_truth),
        "only_in_be": len(only_in_be),
        "evaluate": m,
        "all_amount_hit": all_amount_hit,
        "all_amount_total": len(all_amount_truth),
        "kind_counts": dict(Counter(r["칸 종류"] for r in truth_rows)),
        "unit_counts": dict(Counter(r["단위"] for r in truth_rows)),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    default_out = Path(os.environ.get("CELLSURE_DATA_DIR", SCRIPT_DIR)) / "out"
    default_sample = os.environ.get("CELLSURE_S03_SAMPLE_DIR")
    p = argparse.ArgumentParser(description="첨부2·3(S03) 독립 정답표 CSV 생성 및 BE 파서 결과 채점")
    p.add_argument("--sample-dir", type=Path, default=Path(default_sample) if default_sample else None,
                   help="첨부2·3 합성 샘플(.xlsx) 폴더 경로 (또는 환경변수 CELLSURE_S03_SAMPLE_DIR)")
    p.add_argument("--out-dir", type=Path, default=default_out,
                   help="정답표 CSV 저장/조회 폴더 (기본: $CELLSURE_DATA_DIR/out)")
    p.add_argument("--be-dump", type=Path, default=None,
                   help="BE 파서 덤프 CSV 경로 (지정 시 채점 수행)")
    p.add_argument("--compare-only", action="store_true",
                   help="정답표 CSV를 다시 만들지 않고 --out-dir의 기존 CSV로 채점만 수행")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    a2_csv = args.out_dir / "정답표_첨부2.csv"
    a3_csv = args.out_dir / "정답표_첨부3.csv"

    if args.compare_only:
        a2_rows = read_csv(a2_csv)
        a3_rows = read_csv(a3_csv)
    else:
        if args.sample_dir is None or not args.sample_dir.is_dir():
            print("오류: --sample-dir 또는 환경변수 CELLSURE_S03_SAMPLE_DIR에 유효한 샘플 폴더를 지정하세요.", file=sys.stderr)
            return 2
        a2_files = sorted(
            p for p in args.sample_dir.iterdir()
            if p.suffix == ".xlsx" and not p.name.startswith("~$")
            and "첨부2" in unicodedata.normalize("NFC", p.name)
        )
        a3_files = sorted(
            p for p in args.sample_dir.iterdir()
            if p.suffix == ".xlsx" and not p.name.startswith("~$")
            and "첨부3" in unicodedata.normalize("NFC", p.name)
        )
        a2_rows = [row for p in a2_files for row in extract_attachment2(p)]
        a3_rows = [row for p in a3_files for row in extract_attachment3(p)]
        write_csv(a2_csv, a2_rows)
        write_csv(a3_csv, a3_rows)
        print(f"생성 완료: {a2_csv} ({len(a2_rows):,}행)")
        print(f"생성 완료: {a3_csv} ({len(a3_rows):,}행)")

    if args.be_dump is not None:
        for tkey, rows in [("ATTACHMENT_2", a2_rows), ("ATTACHMENT_3", a3_rows)]:
            res = compare_with_be(rows, args.be_dump, tkey)
            print(f"\n=== [{tkey}] 비교 결과 ===")
            print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
