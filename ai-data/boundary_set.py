"""임계 경계 사례 세트 G01의 계산 (규칙 문서 4.9 SR-M22, CELL-81, 난수 없음).

G01 = S02 조직A 2026-09 파일을 복사해 '26 9월 입력 칸 6개만 바꾼 변형본 1개다. 비교 기준은 S02 조직A 2026-08이다.
6칸은 금액 기준(미만·동일·초과)과 증감률 기준(미만·동일·초과)이다. 한 칸은 한 기준의 경계만 시험하고 다른 기준은
갭을 만들지 않는다. 계획 값, 8월 파일 값, 9월 파일 값이 같은 줄만 쓰므로 계획 대비와 직전 달 대비의 변동이 같다.
이 모듈은 엑셀·CSV를 모르는 순수 계산이다. 값은 천원 정수다.
"""
from copy import deepcopy
from fractions import Fraction
from math import ceil, floor

import monthly_set as ms

SET_ID = "G01"
TARGET_ORG = "조직A"
TARGET_MONTH = 9
CASES = (("amount", "below"), ("amount", "equal"), ("amount", "above"),
         ("rate", "below"), ("rate", "equal"), ("rate", "above"))
_AMOUNT_STEP = {"below": -1, "equal": 0, "above": 1}
_RATE_STEP = {"below": Fraction(-1, 1000), "equal": Fraction(0), "above": Fraction(1, 1000)}   # 4.9 · 5.0 · 5.1%
_ALLOCATION_ORDER = (("rate", "equal"),) + tuple(c for c in CASES if c != ("rate", "equal"))   # 가장 까다로운 칸부터


def file_name():
    return ms.file_name(TARGET_ORG, TARGET_MONTH).replace(".xlsx", f"_{SET_ID}.xlsx")


def prev_file_name():
    return ms.file_name(TARGET_ORG, TARGET_MONTH - 1)


def scenario_id():
    return f"{SET_ID}-BOUNDARY"


def candidates(chain, lines, plan_value, k=TARGET_MONTH):
    """계획·(k-1)월 파일·k월 파일의 k월 값이 같은 줄 [(시트, 줄 번호, 값)]. OpEx 다음 매출, 줄 번호 오름차순.
    k월 단계에서 바뀐 줄은 값이 달라져 자동으로 빠진다"""
    out = []
    for sheet in ("opex", "rev"):
        for i in range(len(lines[sheet])):
            plan = plan_value(sheet, i, "26P", k)
            before = chain[k - 2]["vals"][sheet][i]["26AE"][k]
            now = chain[k - 1]["vals"][sheet][i]["26AE"][k]
            if plan == before == now:
                out.append((sheet, i, plan))
    return out


def delta_for(kind, when, base, profile):
    """경계 칸의 변동 금액(천원). 조건을 만들 수 없는 줄이면 None.
    금액: 임계 -1·0·+1천원이면서 증감률이 임계 미만. 증감률: 4.9·5.0·5.1%(5.0%는 정확히 나눠떨어질 때만)이면서
    변동 금액이 임계 미만"""
    pct = Fraction(str(profile["pct"]))
    if kind == "amount":
        d = profile["amount"] + _AMOUNT_STEP[when]
        return d if Fraction(d, base) < pct else None
    x = base * (pct + _RATE_STEP[when])
    if when == "equal":
        d = int(x) if x.denominator == 1 else None
    else:
        d = floor(x) if when == "below" else ceil(x)
    return d if d is not None and 0 < d < profile["amount"] else None


def build(chain, lines, plan_value, profile, k=TARGET_MONTH):
    """k월 파일의 값에 경계 칸 6개를 덮어쓴 {'month', 'vals', 'changes'}. 칸을 못 고르면 ValueError"""
    vals = deepcopy(chain[k - 1]["vals"])
    cands = candidates(chain, lines, plan_value, k)
    used, picked = set(), {}
    for case in _ALLOCATION_ORDER:
        for sheet, i, base in cands:
            if (sheet, i) in used:
                continue
            d = delta_for(*case, base, profile)
            if d is None or base + d in vals[sheet][i]["26AE"].values():       # 한 줄의 월 값은 서로 달라야 한다 (SR-V8)
                continue
            used.add((sheet, i))
            picked[case] = dict(case=case, sheet=sheet, i=i, month=k, kind="boundary", prev=base, new=base + d, step=k)
            break
        else:
            raise ValueError(f"경계 칸을 고르지 못했습니다: {case}")
    changes = [picked[c] for c in CASES]
    for c in changes:
        vals[c["sheet"]][c["i"]]["26AE"][k] = c["new"]
    return {"month": k, "vals": vals, "changes": changes}
