"""차단·오류 변형본 세트 E02의 계산 (오류 정의서 §9, 11/20 AI/Data·PM·BE 합의, 난수 없음).

E02 = S02 조직A 2026-09 파일을 복사해 오류 한 유형만 넣은 변형본 7개다. 비교 기준은 S02 조직A 2026-08이다.
  E3               금액 칸에 문자열 입력(VALUE_NOT_NUMERIC)          -> 형식 오류, 파일 단위 차단
  E6               예산코드(J) 칸에 코드표 미등록 코드(CODE_NOT_FOUND) -> 형식 오류, 파일 단위 차단
  E20              필수 시트(매출_세부_IFRS15後) 삭제(SHEET_MISSING)   -> 형식 오류, 파일 단위 차단
  VALUE_UNDECIDED  금액 칸에 미확정 표기("TBD") 입력                  -> 형식 오류, 파일 단위 차단
  CODE_NA          실행과제코드(H) 미등록으로 조회 수식 일부 #N/A      -> 형식 오류, 파일 단위 차단
  E14              연간 합계 수식 덮어쓰기·합계 불일치(SUM_MISMATCH)   -> 비차단, 확인 필요 (11/20 합의)
  E11              SOLO 두 줄의 확정 줄 키(팀·예산·실행과제) 중복       -> 비차단, 확인 필요
기준이 보류된 E9(실행과제Code 공란)는 제외한다.
이 모듈은 엑셀·CSV를 모르는 순수 계산이다.
"""
from openpyxl.utils import get_column_letter as col_letter

import generate_synthetic_opex as gen
import monthly_set as ms

SET_ID = "E02"
TARGET_ORG = "조직A"
TARGET_MONTH = 9
TARGET_LINE = 5       # OpEx SOLO 줄 (11행)
DUP_TARGET_LINE = 6   # OpEx SOLO 줄 (12행, E11 중복 대상)
TARGET_BLK = "26AE"

CASES = ("E3", "E6", "E14", "E20", "VALUE_UNDECIDED", "CODE_NA", "E11")
EXPECTED = {
    "E3": "차단",
    "E6": "차단",
    "E14": "확인 필요",
    "E20": "차단",
    "VALUE_UNDECIDED": "차단",
    "CODE_NA": "차단",
    "E11": "확인 필요",
}
NAME = {
    "E3": "금액 칸에 문자열 입력(VALUE_NOT_NUMERIC)",
    "E6": "예산코드(J) 미등록 코드(CODE_NOT_FOUND)",
    "E14": "연간 합계 수식 덮어쓰기·합계 불일치(SUM_MISMATCH)",
    "E20": "필수 시트 누락(매출_세부 삭제)",
    "VALUE_UNDECIDED": "금액 칸에 미확정 표기(TBD)",
    "CODE_NA": "OpEx 3개 코드 중 실행과제코드(H) 일부 #N/A",
    "E11": "확정 줄 키(팀·예산·실행과제) 중복(DUPLICATE_ROW_KEY)",
}

NON_NUMERIC_TEXT = "1,234천원"
UNDECIDED_TEXT = "TBD"
UNKNOWN_BUDGET_CODE = "99999"
UNKNOWN_TASK_CODE = "NA99999"
OVERWRITE_ANNUAL_VALUE = 999999
OPEX_KEY_COLS = ("F", "H", "J")


def file_name(code):
    return ms.file_name(TARGET_ORG, TARGET_MONTH).replace(".xlsx", f"_{code}.xlsx")


def prev_file_name():
    return ms.file_name(TARGET_ORG, TARGET_MONTH - 1)


def scenario_id(code):
    return f"{SET_ID}-{code}"


def _opex_row(line_idx):
    return 6 + line_idx


def mutation_spec(code, base_vals, plan):
    """기반 파일(S02 조직A 2026-09)에 적용할 단일 오류 변형 명세를 반환한다."""
    row = _opex_row(TARGET_LINE)
    month_col = col_letter(gen.col_of("opex", TARGET_BLK, TARGET_MONTH))
    annual_col = col_letter(gen.col_of("opex", TARGET_BLK, 0))
    old_month_val = base_vals["opex"][TARGET_LINE][TARGET_BLK][TARGET_MONTH]
    line_plan = plan["lines"][TARGET_LINE]

    if code == "E3":
        return {
            "code": code, "kind": "cell_override", "sheet": gen.SH_OPEX,
            "cell": f"{month_col}{row}", "period": ms.base_month(TARGET_MONTH),
            "old_value": old_month_val, "new_value": NON_NUMERIC_TEXT,
        }
    if code == "E6":
        return {
            "code": code, "kind": "cell_override", "sheet": gen.SH_OPEX,
            "cell": f"J{row}", "period": "",
            "old_value": line_plan["budget"], "new_value": UNKNOWN_BUDGET_CODE,
        }
    if code == "E14":
        return {
            "code": code, "kind": "cell_override", "sheet": gen.SH_OPEX,
            "cell": f"{annual_col}{row}", "period": "2026-연간",
            "old_value": f"=SUM({col_letter(gen.col_of('opex', TARGET_BLK, 1))}{row}:{col_letter(gen.col_of('opex', TARGET_BLK, 12))}{row})",
            "new_value": OVERWRITE_ANNUAL_VALUE,
        }
    if code == "E20":
        return {
            "code": code, "kind": "delete_sheet", "sheet": gen.SH_REV,
            "cell": "", "period": "",
            "old_value": gen.SH_REV, "new_value": "(삭제)",
        }
    if code == "VALUE_UNDECIDED":
        return {
            "code": code, "kind": "cell_override", "sheet": gen.SH_OPEX,
            "cell": f"{month_col}{row}", "period": ms.base_month(TARGET_MONTH),
            "old_value": old_month_val, "new_value": UNDECIDED_TEXT,
        }
    if code == "CODE_NA":
        return {
            "code": code, "kind": "cell_override", "sheet": gen.SH_OPEX,
            "cell": f"H{row}", "period": "",
            "old_value": line_plan["task"], "new_value": UNKNOWN_TASK_CODE,
        }
    if code == "E11":
        dup_row = _opex_row(DUP_TARGET_LINE)
        dup_plan = plan["lines"][DUP_TARGET_LINE]
        return {
            "code": code, "kind": "duplicate_key", "sheet": gen.SH_OPEX,
            "cell": f"F{dup_row}", "period": "",
            "source_row": row, "target_row": dup_row, "cols": OPEX_KEY_COLS,
            "old_value": f"{dup_plan['team']}|{dup_plan['budget']}|{dup_plan['task']}",
            "new_value": f"{line_plan['team']}|{line_plan['budget']}|{line_plan['task']}",
        }
    raise ValueError(f"알 수 없는 오류 유형: {code}")
