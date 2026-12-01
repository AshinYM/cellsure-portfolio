"""월별 연간 샘플 세트 S02의 12개월 체인 계획 (규칙 문서 4.9 SR-M, 난수 없음).

k월 파일 = (k-1)월 파일 + 단계 k의 선언된 변경이다(SR-M17 ①).
- 1월 파일이 기준 파일이다. '27 계획·'27 추정은 만들지 않는다(SR-M6).
- 2~12월 파일은 새 실적 월(k)과 이후 추정 월에만 변경을 둔다(SR-P9). 계획과 마감 실적은 바뀌지 않는다.
- 변경은 갭 후보 6칸(증가 3·감소 3), 정상 대조군 2칸(증가 1·감소 1), 집계 시험 줄 5개다(SR-M16).
- 한 칸은 한 번만 바뀌고, 선택은 단계 번호와 줄 번호로 정하는 고정식이다.
이 모듈은 엑셀·CSV를 모르는 순수 계산이다. 값은 천원 정수다.
"""
from copy import deepcopy

SET_ID = "S02"
ORGS = ("조직A", "조직B", "조직C", "조직D", "조직E")
MONTHS = tuple(range(1, 13))
BLOCKS = ("25A", "26P", "26AE")          # '27 계획·'27 추정은 만들지 않는다 (SR-M6)
REV_LINE_COUNT = 35                      # 매출_세부 5~39행 (SR-M9)
AGG_START = 2                            # 집계 시험은 2월 파일부터 (SR-M16 ④)

# (구분, 월 종류, 선호 오프셋, 변화율, 크기 표시). S01 v2의 갭 구성과 같다(SR-G5, SR-G15, SR-G16)
SLOTS = (
    ("gap", "ACT", 0, +0.065, "임계 바로 위"),
    ("gap", "ACT", 0, -0.12, "중간"),
    ("gap", "EST", 1, +0.25, "큰"),
    ("gap", "EST", 2, -0.20, "큰"),
    ("gap", "EST", 3, +0.10, "중간"),
    ("gap", "EST", 1, -0.065, "임계 바로 위"),
    ("control", "EST", 1, +0.035, ""),
    ("control", "EST", 2, -0.035, ""),
)
NEAR = "임계 바로 위"
_REV_SIZES = (0.0105, 0.0113, 0.0187, 0.0192, 0.0208, 0.0213, 0.0231)


def file_name(org, month):
    return f"합성_첨부1_{org}_2026-{month:02d}.xlsx"


def base_month(month):
    return f"2026-{month:02d}"


def scenario_id(month):
    return f"{SET_ID}-BASE" if month == 1 else f"{SET_ID}-MONTH"


def revenue_specs(n=REV_LINE_COUNT):
    """매출 n줄의 (월 기준액, 편차 크기). 줄 번호로만 정한다. 기준액 270,000~500,000천원 (SR-A3)"""
    return [dict(role="SOLO", base=270_000 + 10_000 * ((7 * i) % 24), size=_REV_SIZES[i % len(_REV_SIZES)])
            for i in range(n)]


def natural_deviation(line, i, month):
    """줄 번호와 월로 정해지는 -1·0·+1 패턴 × 줄별 크기 (SR-A13). 집계 시험 줄은 기본 값에서 편차가 없다"""
    if line["role"] != "SOLO":
        return 0.0
    return (((i + 1 + month) % 3) - 1) * line["size"]


def agg_sign(i):
    """집계 시험 줄의 부호: 갭 줄 3개와 대조군 첫 줄은 +, 대조군 둘째 줄은 - (SR-G17)"""
    return -1 if i == 4 else 1


def agg_deviation(line, i, month, k):
    """k월 파일에서 집계 시험 줄의 월별 편차. 2월부터 k월까지가 실적 월마다 편차를 갖는다"""
    if line["role"] not in ("AGG_GAP", "AGG_CTRL") or not AGG_START <= month <= k:
        return 0.0
    return agg_sign(i) * line["size"]


def file_deviation(k):
    """k월 파일의 줄별 편차 함수 (대조군 구분 표시용)"""
    def dev(line, i, month, sheet):
        return natural_deviation(line, i, month) + (agg_deviation(line, i, month, k) if sheet == "opex" else 0.0)
    return dev


def judge(prev, new, profile):
    """(변동 금액, 변동률, 갭 여부, 두 기준이 갈리는지). 경계는 임계를 초과해야 갭이다(`>`, GD-20)"""
    d = new - prev
    pct = d / abs(prev) if prev else None
    a = abs(d) > profile["amount"]
    p = pct is not None and abs(pct) > profile["pct"]
    return d, pct, (a or p), (a != p)


def base_values(lines, plan_value, special):
    """1월 파일 값. plan_value(sheet, i, blk, m)는 천원 정수. special은 '25 실적의 음수·0·빈 칸 (SR-A6·A7)"""
    vals = {}
    for sheet in ("opex", "rev"):
        vals[sheet] = []
        for i, line in enumerate(lines[sheet]):
            blk_vals = {}
            for blk in BLOCKS:
                d = {}
                for m in MONTHS:
                    if blk == "26AE":
                        p = plan_value(sheet, i, "26P", m)
                        d[m] = round(p * (1 + natural_deviation(line, i, m)))
                    else:
                        d[m] = plan_value(sheet, i, blk, m)
                blk_vals[blk] = d
            vals[sheet].append(blk_vals)
    for (sheet, i, m), kind in special.items():
        v = vals[sheet][i]["25A"][m]
        vals[sheet][i]["25A"][m] = {"neg": -v, "zero": 0, "blank": None}[kind]
    return vals


def _month_options(estimate, k, offset):
    last = MONTHS[-1]
    if not estimate or k == last:
        return [k]
    first = min(k + offset, last)
    return [first] + [m for m in range(k + 1, last + 1) if m != first]


def _accept(kind, label, prev, new, plan, profile):
    d, pct, gap, _ = judge(prev, new, profile)
    if kind == "control":
        return (not gap) and not judge(plan, new, profile)[2]
    if not gap:
        return False
    if label == NEAR:
        return 1.2 <= abs(d) / profile["amount"] <= 1.5 and 1.2 <= abs(pct) / profile["pct"] <= 1.5
    return True


def _change(sheet, i, month, kind, frac, label, prev, new, step):
    return dict(sheet=sheet, i=i, month=month, kind=kind, frac=frac, size=label, prev=prev, new=new, step=step)


def _next_step(k, prev_vals, lines, plan_value, profile, used):
    vals = deepcopy(prev_vals)
    changes = []
    for i, line in enumerate(lines["opex"]):                      # 집계 시험 줄 (SR-M16 ④)
        if line["role"] in ("AGG_GAP", "AGG_CTRL"):
            new = round(plan_value("opex", i, "26P", k) * (1 + agg_sign(i) * line["size"]))
            old = vals["opex"][i]["26AE"][k]
            vals["opex"][i]["26AE"][k] = new
            changes.append(_change("opex", i, k, "agg", agg_sign(i) * line["size"], "", old, new, k))
    cells = [("opex", i) for i, ln in enumerate(lines["opex"]) if ln["role"] == "SOLO"] + \
        [("rev", i) for i in range(len(lines["rev"]))]
    step_lines = set()
    for si, (kind, month_kind, offset, frac, label) in enumerate(SLOTS):
        start = (k * 5 + si * 7) % len(cells)
        order = cells[start:] + cells[:start]
        chosen = None
        for month in _month_options(month_kind == "EST", k, offset):
            for sheet, i in order:
                if (sheet, i) in step_lines or (sheet, i, month) in used:
                    continue
                prev = vals[sheet][i]["26AE"][month]
                new = round(prev * (1 + frac))
                if new in vals[sheet][i]["26AE"].values():       # 한 줄의 월 값은 서로 달라야 한다 (SR-V8)
                    continue
                if _accept(kind, label, prev, new, plan_value(sheet, i, "26P", month), profile):
                    chosen = (sheet, i, month, prev, new)
                    break
            if chosen:
                break
        if not chosen:
            raise ValueError(f"{k}월 파일의 변경 칸을 고르지 못했습니다: 슬롯 {si} {kind} {frac:+.3f}")
        sheet, i, month, prev, new = chosen
        vals[sheet][i]["26AE"][month] = new
        used.add((sheet, i, month))
        step_lines.add((sheet, i))
        changes.append(_change(sheet, i, month, kind, frac, label, prev, new, k))
    return {"month": k, "vals": vals, "changes": changes}


def build_chain(vals1, lines, plan_value, profile):
    """1~12월 파일의 값과 단계별 선언 변경 목록. 1월 파일은 변경이 없다"""
    chain = [{"month": 1, "vals": deepcopy(vals1), "changes": []}]
    used = set()
    for k in MONTHS[1:]:
        chain.append(_next_step(k, chain[-1]["vals"], lines, plan_value, profile, used))
    return chain


def gap_truth(step, prev_step, controls, lines, plan_value, profile):
    """k월 파일의 줄 단위 갭 정답 행 설명('26 실적/추정 블록). 1월 파일은 비교할 승인본이 없어 없다(SR-M8 ①).
    - 승인본 대비('prev'): 직전 추정과 값이 다른 칸 중 갭이거나 대조군인 칸
    - 계획 대비('plan'): 같은 달 계획과 비교해 갭이거나 대조군인 칸. 값이 그대로면 이후 파일에도 이어진다(GD-22)
    controls는 지금까지 선언된 대조군 칸 (sheet, i, month)의 집합"""
    if prev_step is None:
        return []
    k = step["month"]
    out = []
    for sheet in ("opex", "rev"):
        for i in range(len(lines[sheet])):
            for m in MONTHS:
                cur = step["vals"][sheet][i]["26AE"][m]
                prv = prev_step["vals"][sheet][i]["26AE"][m]
                is_ctrl = (sheet, i, m) in controls
                if m > prev_step["month"] and cur != prv:
                    d, pct, gap, mism = judge(prv, cur, profile)
                    if gap or is_ctrl:
                        out.append(dict(sheet=sheet, i=i, m=m, pair="prev", gap_type="ACT_EST" if m <= k else "EST_EST",
                                        compare="", base=prv, new=cur, d=d, pct=pct, gap=gap, mism=mism, control=is_ctrl))
                pl = plan_value(sheet, i, "26P", m)
                d, pct, gap, mism = judge(pl, cur, profile)
                if gap or is_ctrl:
                    out.append(dict(sheet=sheet, i=i, m=m, pair="plan", gap_type="PLAN", compare="ACT" if m <= k else "EST",
                                    base=pl, new=cur, d=d, pct=pct, gap=gap, mism=mism, control=is_ctrl))
    return out


def declared_controls(chain, upto):
    """upto월 파일까지 선언된 대조군 칸의 집합"""
    return {(c["sheet"], c["i"], c["month"]) for s in chain[:upto] for c in s["changes"] if c["kind"] == "control"}


def check_declared(chain):
    """마감 실적과 계획을 고정하고 그 밖의 값 변동은 선언 목록과 대조한다(SR-P9·V34)."""
    for prev, cur in zip(chain, chain[1:]):
        diff = {(sheet, i, blk, m) for sheet in ("opex", "rev") for i in range(len(cur["vals"][sheet]))
                for blk in BLOCKS for m in MONTHS
                if prev["vals"][sheet][i][blk][m] != cur["vals"][sheet][i][blk][m]}
        locked = {(sheet, i, blk, m) for sheet, i, blk, m in diff if blk != "26AE" or m <= prev["month"]}
        if locked:
            raise ValueError(f"{cur['month']}월 파일의 계획 또는 마감 실적이 바뀌었습니다: {sorted(locked)[:5]}")
        declared = {(c["sheet"], c["i"], "26AE", c["month"]) for c in cur["changes"]}
        if diff != declared:
            raise ValueError(f"{cur['month']}월 파일의 달라진 칸이 선언 목록과 다릅니다: {sorted(diff ^ declared)[:5]}")
