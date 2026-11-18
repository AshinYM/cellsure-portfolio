"""CellSure 파서·갭 엔진 평가 (B5, CELL-74)

정답표를 기준으로 시스템 출력을 채점한다.

갭 판정은 (b) 재계산 방식이다. 정답표의 '기대 상태' 열을 읽지 않고
'변동 금액'·'변동률'에서 threshold_profile.json의 임계로 다시 판정한다.
임계를 바꿔 가며 탐지율·오탐률을 볼 수 있어야 하기 때문이다(사용자 결정 11/11).

칸 단위 판정은 "어느 비교든 하나라도 임계를 초과하면 그 칸은 갭"이다(갭 정의서 GD-6).
경계는 임계를 초과해야 갭(`>`)이고, 임계와 같은 값은 해당 기준에서 갭이 아니다(GD-20, PM 결정 11/12).

사용법:
    python3 evaluate_parser.py selfcheck          # 파서 없이 자기 점검
    python3 evaluate_parser.py sweep              # 임계를 쓸어 가며 지표 변화
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(os.environ.get("CELLSURE_DATA_DIR", Path(__file__).parent))
OUT_DIR = DATA_DIR / "out"
PROFILE_PATH = Path(__file__).resolve().parent / "threshold_profile.json"   # 임계 파일은 스크립트 옆(ai-data/), 정답표는 DATA_DIR/out

Key = tuple  # (파일, 시트, 셀) — 조직이 여럿이면 같은 버전·셀이 파일마다 나오므로 파일로 구분한다


# -------------------------------------------------------------------
# 1. 입력
# -------------------------------------------------------------------
def load_profile(path: Path = PROFILE_PATH) -> dict:
    """임계 프로파일. ERD gap_policies 열 이름을 쓴다."""
    p = json.loads(path.read_text(encoding="utf-8"))
    # 단위 가드: 이 코드는 정답표의 천원 열('변동 금액')을 임계와 직접 비교한다.
    # 임계가 다른 단위로 바뀌면 비교가 1,000배 틀어지면서 금액 기준이 조용히 꺼진다
    # (2026-11-11 실제 발생: 집계 갭 탐지율 100% -> 0%, 자기 점검은 "통과"로 표시).
    unit = p.get("amount_unit")
    if unit != "KRW_THOUSAND":
        raise ValueError(
            f"임계 단위가 천원이 아니다: amount_unit={unit!r}. "
            "평가 코드는 천원 열과 비교한다. 단위를 바꾸려면 비교 열도 함께 고쳐라 "
            "(접점 메모 I-3 4절 주의)."
        )
    return {
        "id": p["profile_id"],
        "amount": p.get("gap_policy_amount_threshold"),
        "rate": p.get("gap_policy_rate_threshold"),
        "operator": p.get("gap_policy_threshold_operator", "OR"),
    }


def load_truth(path: Path = None) -> list[dict]:
    path = path or OUT_DIR / "정답표_첨부1.csv"
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_truth_agg(path: Path = None) -> list[dict]:
    path = path or OUT_DIR / "정답표_집계_첨부1.csv"
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(s):
    if s is None or s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def key(row) -> Key:
    return (row["파일"], row["시트"], row["셀"])


# -------------------------------------------------------------------
# 2. 정답 만들기 — (b) 재계산
# -------------------------------------------------------------------
def exceeds_threshold(d, pct, prof: dict) -> bool:
    """임계를 초과해야 갭이다(`>`, 갭 정의서 GD-20). 임계와 같은 값은 해당 기준에서 갭이 아니다.

    증감률이 없는 칸(기준값 0·음수, 신규·삭제 줄)은 금액 기준만 쓴다. 기준값 0은 증감액으로
    판정한다(PM 결정 11/12, GD-13). 결합이 AND여도 증감률이 빠지면 금액 기준만 남는다.
    줄 층과 집계 층이 같은 함수를 쓴다.
    """
    hits = []
    if prof["amount"] is not None and d is not None:
        hits.append(abs(d) > prof["amount"])
    if prof["rate"] is not None and pct is not None:
        hits.append(abs(pct) > prof["rate"])
    if not hits:
        return False
    return all(hits) if prof["operator"].upper() == "AND" and len(hits) > 1 else any(hits)


def row_is_gap(row: dict, prof: dict) -> bool | None:
    """비교 쌍 한 줄의 갭 여부. 비교가 없는 줄은 None."""
    if not row.get("gap_type"):
        return None
    d, pct = num(row["변동 금액"]), num(row["변동률"])
    if d is None:
        return None
    return exceeds_threshold(d, pct, prof)


@dataclass
class Truth:
    values: dict = field(default_factory=dict)       # 칸 → 기대 값 (판독 채점용)
    gap_cells: set = field(default_factory=set)      # 갭인 칸
    control_cells: set = field(default_factory=set)  # 비교는 있으나 임계 미달 (오탐 시험)
    issue_cells: dict = field(default_factory=dict)  # 확인 필요 칸 → 사례 종류
    negative_cells: dict = field(default_factory=dict)  # 음수 입력 칸 → 기대 값 (부호 유지 채점용)
    blank_cells: set = field(default_factory=set)    # 빈칸→0 변환 칸 (정규값 0, 원본값 없음)
    unit_cells: dict = field(default_factory=dict)   # 천원이 아닌 단위로 입력된 칸 → 기대 값 (단위 변환 채점용)


def _collect_conversion_cells(t: "Truth", k: Key, r: dict) -> None:
    """변환 채점 대상: 음수 입력, 빈칸→0, 천원이 아닌 단위로 입력된 칸."""
    if r["칸 종류"] == "빈 칸":
        t.blank_cells.add(k)
    elif r["칸 종류"] == "입력":
        v = num(r["값"])
        if v is not None and v < 0:
            t.negative_cells[k] = r["값"]
        if r.get("단위") not in (None, "", "천원"):
            t.unit_cells[k] = r["값"]


def build_truth(rows: list[dict], prof: dict) -> Truth:
    t = Truth()
    per_cell: dict[Key, list[bool]] = defaultdict(list)

    for r in rows:
        k = key(r)
        if not r.get("gap_type"):
            # 비교가 아닌 줄 = 칸 자체. 판독 채점 대상
            if r["칸 종류"] not in ("빈 칸",):
                t.values[k] = r["값"]
            _collect_conversion_cells(t, k, r)
            if r["기대 상태"] == "확인 필요 후보":
                t.issue_cells[k] = r.get("사례 종류", "")
            continue
        v = row_is_gap(r, prof)
        if v is not None:
            per_cell[k].append(v)

    # GD-6 ②: 어느 비교든 하나라도 임계를 초과하면 그 칸은 갭
    for k, verdicts in per_cell.items():
        (t.gap_cells if any(verdicts) else t.control_cells).add(k)
    return t


# -------------------------------------------------------------------
# 3. 시스템 출력
# -------------------------------------------------------------------
@dataclass
class SystemOutput:
    """평가 대상. 파서 출력 형식이 확정되면(BE, 미결) 어댑터만 바꾼다."""
    values: dict = field(default_factory=dict)
    gap_cells: set = field(default_factory=set)
    issue_cells: set = field(default_factory=set)
    raw_values: dict = field(default_factory=dict)   # 칸 → 원본값. 빈칸→0이 원래 입력된 0과 구별되는지 채점용


# -------------------------------------------------------------------
# 4. 채점
# -------------------------------------------------------------------
def rate(hit: int, total: int) -> float:
    return hit / total if total else 0.0


def same_number(a, b) -> bool:
    """표기(-50, -50.0)가 달라도 같은 수면 같다."""
    if str(a) == str(b):
        return True
    x, y = num(str(a)), num(str(b))
    return x is not None and y is not None and x == y


def rate_or_none(hit: int, total: int):
    return hit / total if total else None


def evaluate(t: Truth, s: SystemOutput) -> dict:
    read_hit = sum(1 for k, v in t.values.items() if k in s.values and str(s.values[k]) == str(v))
    gap_hit = len(t.gap_cells & s.gap_cells)
    false_pos = len(t.control_cells & s.gap_cells)
    issue_hit = len(set(t.issue_cells) & s.issue_cells)
    neg_hit = sum(1 for k, v in t.negative_cells.items() if k in s.values and same_number(s.values[k], v))
    blank_hit = sum(1 for k in t.blank_cells
                    if k in s.values and same_number(s.values[k], 0) and s.raw_values.get(k) in (None, ""))
    unit_hit = sum(1 for k, v in t.unit_cells.items() if k in s.values and same_number(s.values[k], v))
    return {
        "판독 정확도": rate(read_hit, len(t.values)),
        "판독 분모": len(t.values),
        "갭 탐지율": rate(gap_hit, len(t.gap_cells)),
        "갭 정답 수": len(t.gap_cells),
        "갭 미탐": len(t.gap_cells - s.gap_cells),
        "대조군 오탐률": rate(false_pos, len(t.control_cells)),
        "대조군 수": len(t.control_cells),
        "오류 탐지율": rate(issue_hit, len(t.issue_cells)),
        "오류 정답 수": len(t.issue_cells),
        "음수 변환 정확도": rate_or_none(neg_hit, len(t.negative_cells)),
        "음수 분모": len(t.negative_cells),
        "빈칸→0 정확도": rate_or_none(blank_hit, len(t.blank_cells)),
        "빈칸 분모": len(t.blank_cells),
        "단위 변환 정확도": rate_or_none(unit_hit, len(t.unit_cells)),
        "단위 변환 분모": len(t.unit_cells),
    }


def evaluate_agg(rows: list[dict], prof: dict, detected: set | None = None) -> dict:
    """집계 층. 키는 (버전, 층, 사업부, 계정, 기간)."""
    truth_gap, truth_ctrl = set(), set()
    for r in rows:
        k = (r["버전"], r["판정 층"], r["사업부코드"], r["계정명"], r["기간"])
        d, pct = num(r["변동 금액"]), num(r["변동률"])
        (truth_gap if exceeds_threshold(d, pct, prof) else truth_ctrl).add(k)
    if detected is None:          # 완벽한 출력 = 정답 갭만 집어낸 경우
        detected = truth_gap
    return {
        "집계 갭 탐지율": rate(len(truth_gap & detected), len(truth_gap)),
        "집계 갭 정답 수": len(truth_gap),
        "집계 오탐률": rate(len(truth_ctrl & detected), len(truth_ctrl)),
        "집계 대조군 수": len(truth_ctrl),
    }


# -------------------------------------------------------------------
# 5. 자기 점검 — 파서가 없어도 돌아간다
# -------------------------------------------------------------------
def perfect_output(t: Truth) -> SystemOutput:
    values = dict(t.values)
    values.update({k: "0" for k in t.blank_cells})   # 빈칸은 0으로 읽고 원본값은 없다
    return SystemOutput(values=values, gap_cells=set(t.gap_cells), issue_cells=set(t.issue_cells),
                        raw_values={k: None for k in t.blank_cells})


def degrade(t: Truth, drop_read=0.1, drop_gap=0.3, add_fp=1) -> SystemOutput:
    """일부러 망가뜨린 출력. 점수가 떨어져야 채점기가 동작하는 것이다."""
    s = perfect_output(t)
    vs = sorted(s.values)
    for k in vs[: int(len(vs) * drop_read)]:
        s.values[k] = "망가진값"
    gs = sorted(s.gap_cells)
    for k in gs[: int(len(gs) * drop_gap)]:
        s.gap_cells.discard(k)
    for k in sorted(t.control_cells)[:add_fp]:
        s.gap_cells.add(k)
    if s.issue_cells:
        s.issue_cells.discard(sorted(s.issue_cells)[0])
    return s


def show(title: str, m: dict):
    print(f"\n[{title}]")
    for k, v in m.items():
        print(f"  {k:<14} {v:.1%}" if isinstance(v, float) else f"  {k:<14} {'해당 사례 없음' if v is None else v}")


def selfcheck():
    prof = load_profile()
    rows = load_truth()
    t = build_truth(rows, prof)
    print(f"프로파일 {prof['id']}: 금액 {prof['amount']:,}천원(KRW_THOUSAND) / 증감률 {prof['rate']:.0%} / {prof['operator']}")
    print(f"정답표 {len(rows):,}행 → 판독 대상 {len(t.values):,}칸, "
          f"갭 {len(t.gap_cells)}칸, 대조군 {len(t.control_cells)}칸, 오류 {len(t.issue_cells)}칸")

    m1 = evaluate(t, perfect_output(t))
    show("완벽한 출력 — 전부 100%여야 한다", m1)
    ok = all(m1[k] == 1.0 for k in ("판독 정확도", "갭 탐지율", "오류 탐지율")) and m1["대조군 오탐률"] == 0.0
    ok = ok and all(m1[k] in (1.0, None) for k in ("음수 변환 정확도", "빈칸→0 정확도", "단위 변환 정확도"))
    print(f"  → 자기 점검 {'통과 ✅' if ok else '실패 ❌'}")

    m2 = evaluate(t, degrade(t))
    show("망가뜨린 출력 — 점수가 떨어져야 한다", m2)
    ok2 = m2["판독 정확도"] < 1.0 and m2["갭 탐지율"] < 1.0 and m2["대조군 오탐률"] > 0.0
    print(f"  → 하락 확인 {'통과 ✅' if ok2 else '실패 ❌'}")

    agg = load_truth_agg()
    show("집계 층 — 완벽한 출력", evaluate_agg(agg, prof))
    all_agg = {(r["버전"], r["판정 층"], r["사업부코드"], r["계정명"], r["기간"]) for r in agg}
    show("집계 층 — 전부 갭이라 한 출력 (오탐 100%여야 한다)", evaluate_agg(agg, prof, all_agg))
    return ok and ok2


def sweep():
    """임계를 바꿔 가며 지표가 어떻게 움직이는지. (b) 방식이라 재생성 없이 가능하다.

    OR이라 두 기준을 동시에 켜면 서로를 가린다. 한 축씩 따로 본다.
    """
    rows = load_truth()
    base = load_profile()

    def line(prof, label):
        t = build_truth(rows, prof)
        s_perfect = perfect_output(t)
        m = evaluate(t, s_perfect)
        return (f"{label:>12}{len(t.gap_cells):>6}{len(t.control_cells):>8}"
                f"{m['갭 탐지율']:>9.0%}{m['대조군 오탐률']:>9.0%}")

    print("증감률만 켠 경우 (금액 기준 끔)")
    print(f"{'증감률':>12}{'갭':>6}{'대조군':>8}{'탐지율':>9}{'오탐률':>9}")
    print("-" * 44)
    for r in (0.030, 0.035, 0.040, 0.046, 0.050, 0.065, 0.070, 0.120, 0.250, 0.260):
        print(line({**base, "rate": r, "amount": None}, f"{r:.1%}"))

    print("\n금액만 켠 경우 (증감률 기준 끔)")
    print(f"{'금액(천원)':>12}{'갭':>6}{'대조군':>8}{'탐지율':>9}{'오탐률':>9}")
    print("-" * 44)
    for a in (10_000, 10_800, 14_000, 17_000, 20_000, 25_500, 26_300, 41_600, 124_900):
        print(line({**base, "amount": a, "rate": None}, f"{a:,}"))

    print("\n둘 다 켠 경우 (현재 설정, OR)")
    print(line({**base}, "현재"))
    print("\n심은 갭: 증감률 6.5% 3건, 10~12% 4건, 20~25% 4건 / 금액 25,476~124,864천원")
    print("대조군: 증감률 3.5~4.6% / 금액 10,707~16,946천원")
    print("탐지율·오탐률은 완벽한 출력 기준이라 100%/0%가 정상이다. 숫자가 움직이는 것은 정답 집합 자체가 바뀌기 때문이다.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "selfcheck"
    if cmd == "sweep":
        sweep()
    else:
        sys.exit(0 if selfcheck() else 1)
