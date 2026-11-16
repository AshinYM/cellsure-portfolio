"""오류 변형본 세트 E01의 계산 (규칙 문서 4.9 SR-M14, 오류 정의서 §8, 난수 없음).

E01 = S02 조직A 2026-09 파일을 복사해 오류 한 유형만 넣은 변형본 3개다. 비교 기준은 S02 조직A 2026-08이다.
  E24  입력 칸이 아닌 곳의 입력(OpEx P열)           -> 형식 오류, 파일 단위 차단
  E25  팀코드 칸에 실본부코드(위치에 맞지 않는 값)    -> 형식 오류, 파일 단위 차단
  F1   '25 마감 실적 한 칸이 승인본과 달라짐(확정값 변동) -> 확인 필요
오류를 넣는 칸과 값은 기존 S01 v2와 같다(generate_synthetic_opex의 ERR_P_LINE·ERR_TEAM_LINE·FIXED_CHANGE).
이 모듈은 엑셀·CSV를 모르는 순수 계산이다. 값은 천원 정수다.
"""
from copy import deepcopy

import generate_synthetic_opex as gen
import monthly_set as ms

SET_ID = "E01"
TARGET_ORG = "조직A"
TARGET_MONTH = 9
CASES = ("E24", "E25", "F1")
EXPECTED = {"E24": "차단", "E25": "차단", "F1": "확인 필요"}
P_CELL_TEXT = "메모(합성)"


def file_name(code):
    return ms.file_name(TARGET_ORG, TARGET_MONTH).replace(".xlsx", f"_{code}.xlsx")


def prev_file_name():
    return ms.file_name(TARGET_ORG, TARGET_MONTH - 1)


def scenario_id(code):
    return f"{SET_ID}-{code}"


def apply_case(code, base_vals, plan):
    """기반 값(바뀌지 않음)에 오류 한 유형을 넣은 {'vals', 'p_cell', 'team_override', 'fixed'}"""
    vals = deepcopy(base_vals)
    out = dict(vals=vals, p_cell=None, team_override=None, fixed=None)
    if code == "E24":
        out["p_cell"] = (6 + gen.ERR_P_LINE, P_CELL_TEXT)
    elif code == "E25":
        out["team_override"] = (gen.ERR_TEAM_LINE, plan["err_hq"])
    elif code == "F1":
        sheet, i, blk, m, frac = gen.FIXED_CHANGE
        old = vals[sheet][i][blk][m]
        vals[sheet][i][blk][m] = round(old * (1 + frac))
        out["fixed"] = dict(sheet=sheet, i=i, blk=blk, m=m, old=old, new=vals[sheet][i][blk][m])
    else:
        raise ValueError(f"알 수 없는 오류 유형: {code}")
    return out
