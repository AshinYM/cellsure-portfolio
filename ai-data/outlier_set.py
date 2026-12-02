"""내용상 이상치(E4 단위 혼용·E17 자릿수 이상치) 판정 기준과 변형본 세트 E03 계산.

기획서 AD-02·AD-15 및 오류 정의서 §1·§2·§4·§9의 비차단 내용상 이상치 규칙을 고정 상수와 순수 함수로 정의한다.
(12/02 PM 임시 기준 승인 · 전체 블록 매월 검사 · 보조 신호 미도입; 공통 개발문서 반영은 여유 시 후속)
- 형식 오류(FileBlockPolicy 9종, UPLOAD_BLOCKED)와 달리 업로드를 차단하지 않는다.
- 원본 금액을 자동 수정하지 않고(GR-1) 비차단 경고(SCALE_OUTLIER)만 남긴 뒤 갭 탐지를 계속한다.
- 0원과 정상 규모 음수 추정값은 오류로 보지 않는다(현업 Q&A 3차 확정).

E03 = S02 조직A 2026-09 파일을 복사해 내용상 이상치 한 유형만 심은 변형본 6개다. 비교 기준은 S02 조직A 2026-08이다.
  E4           OpEx 단위 혼용 의심 (천원→원 1,000배 입력)   -> 비차단 알림(RATIO_HIGH) + 갭 탐지 지속
  E17_HIGH     OpEx 자릿수 과다 오타 (×100)                 -> 비차단 알림(RATIO_HIGH) + 갭 탐지 지속
  E17_LOW      OpEx 자릿수 누락 오타 (÷100, 같은 부호)      -> 비차단 알림(RATIO_LOW) + 갭 탐지 지속
  E17_NEG      OpEx 음수 자릿수 과다 오타 (-×100)           -> 비차단 알림(RATIO_HIGH) + 갭 탐지 지속
  E17_TRILLION OpEx 절대 규모 상한 초과 (1.5조 원 오입력)   -> 비차단 알림(ABSOLUTE_CEILING) + 갭 탐지 지속
  E4_REV       매출 시트 단위 혼용 의심 (×1,000)            -> 비차단 알림(RATIO_HIGH) + 갭 탐지 지속
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import statistics
from typing import Mapping

from openpyxl.utils import get_column_letter as col_letter

from answer_key_columns import finish_row
import generate_synthetic_opex as gen
import monthly_set as ms

WARNING_CODE = "SCALE_OUTLIER"

# 임시 규모·자릿수 이상치 기준 (천원 단위, KRW_THOUSAND · 12/02 PM 임시 기준 승인)
RATIO_UPPER = Decimal("50")                 # leave-one-out 중앙값 대비 50배 초과 / 1/50 미만
MIN_NONZERO_MONTHS = 3                      # 자기 제외(leave-one-out) 0 아닌 월 수 하한
MIN_MEDIAN_ABS = Decimal("100")             # 소액 행(중앙값 10만 원 미만) 상대 배수 오탐 방지 하한
PEER_SIMILARITY_RATIO = Decimal("10")       # 유사 규모 판정 배수(10배 이내)
MIN_PATTERN_PEERS = 2                       # 유사 규모 동료 월 ≥ 2(자기 포함 3개월↑)면 반복 패턴으로 제외
ABSOLUTE_CEILING = Decimal("1000000000")    # 단일 월 절댓값 1조 원(10억 천원) 이상 절대 상한
ABSOLUTE_CEILING_SHEETS = frozenset({gen.SH_OPEX})  # 절대 상한은 OpEx 시트만 적용(매출 대금액 오탐 방지)

SET_ID = "E03"
TARGET_ORG = "조직A"
TARGET_MONTH = 9
TARGET_LINE = 5       # OpEx SOLO 줄 (11행)
TARGET_REV_LINE = 0   # 매출 첫 줄 (5행)
TARGET_BLK = "26AE"

CASES = ("E4", "E17_HIGH", "E17_LOW", "E17_NEG", "E17_TRILLION", "E4_REV")
EXPECTED = {code: "알림" for code in CASES}
NAME = {
    "E4": "OpEx 단위 혼용 의심(천원→원 1,000배 입력, SCALE_OUTLIER)",
    "E17_HIGH": "OpEx 자릿수 과다 오타(×100, SCALE_OUTLIER)",
    "E17_LOW": "OpEx 자릿수 누락 오타(÷100, SCALE_OUTLIER)",
    "E17_NEG": "OpEx 음수 자릿수 과다 오타(-×100, SCALE_OUTLIER)",
    "E17_TRILLION": "OpEx 절대 규모 상한 초과(1.5조 원 오입력, SCALE_OUTLIER)",
    "E4_REV": "매출 단위 혼용 의심(천원→원 1,000배 입력, SCALE_OUTLIER)",
}

E4_MULTIPLIER = 1000
E17_HIGH_MULTIPLIER = 100
E17_LOW_DIVISOR = 100
E17_TRILLION_VALUE = 1_500_000_000  # 천원 단위 = 1.5조 원


@dataclass(frozen=True)
class ScaleOutlierHit:
    """단일 월 금액 칸의 내용상 이상치 판정 결과."""
    key: object
    value: Decimal
    baseline_median: Decimal | None
    reason: str      # "ABSOLUTE_CEILING" | "RATIO_HIGH" | "RATIO_LOW"
    code: str = WARNING_CODE
    message: str = ""


def _parse_finite_decimal(raw) -> Decimal | None:
    """숫자가 아닌 입력(bool·문자열·NaN·무한대)은 예외 없이 건너뛴다."""
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw if raw.is_finite() else None
    try:
        val = Decimal(str(raw))
    except InvalidOperation:
        return None
    return val if val.is_finite() else None


def _abs_median(values: list[Decimal]) -> Decimal:
    return Decimal(str(statistics.median(sorted(values))))


def _same_majority_sign(value: Decimal, others: list[Decimal]) -> bool:
    pos = sum(1 for v in others if v > 0)
    neg = len(others) - pos
    if pos > neg:
        return value > 0
    if neg > pos:
        return value < 0
    return False


def _has_recurring_peers(av: Decimal, other_abs: list[Decimal]) -> bool:
    peers = sum(
        1 for oa in other_abs
        if oa * PEER_SIMILARITY_RATIO >= av and av * PEER_SIMILARITY_RATIO >= oa
    )
    return peers >= MIN_PATTERN_PEERS


def _format_hit(key, value: Decimal, median: Decimal | None, reason: str) -> ScaleOutlierHit:
    if reason == "ABSOLUTE_CEILING":
        msg = f"단일 월 금액이 절대 규모 상한({ABSOLUTE_CEILING:,}천원) 이상입니다: {value:,}천원"
    elif reason == "RATIO_HIGH":
        ratio = int(abs(value) / median)
        msg = f"같은 행 월별 중앙값({median:,}천원) 대비 약 {ratio:,}배로 자릿수·단위 확인이 필요합니다: {value:,}천원"
    else:
        msg = f"같은 행 월별 중앙값({median:,}천원) 대비 1/{RATIO_UPPER} 미만으로 자릿수 확인이 필요합니다: {value:,}천원"
    return ScaleOutlierHit(key=key, value=value, baseline_median=median, reason=reason, message=msg)


def _check_relative(key, v: Decimal, others: list[Decimal]) -> ScaleOutlierHit | None:
    if len(others) < MIN_NONZERO_MONTHS:
        return None
    other_abs = [abs(o) for o in others]
    median = _abs_median(other_abs)
    if median < MIN_MEDIAN_ABS:
        return None
    av = abs(v)
    if _has_recurring_peers(av, other_abs):
        return None
    if av > median * RATIO_UPPER:
        return _format_hit(key, v, median, "RATIO_HIGH")
    if av * RATIO_UPPER < median and _same_majority_sign(v, others):
        return _format_hit(key, v, median, "RATIO_LOW")
    return None


def detect_scale_outliers(
    row_values: Mapping[object, Decimal | int | str | None],
    *,
    sheet: str,
) -> list[ScaleOutlierHit]:
    """같은 행·같은 블록의 월별 금액(천원)에서 내용상 이상치 칸을 비차단 판정한다.

    - sheet는 필수 키워드 인자다(OpEx 시트에만 절대 상한 적용).
    - 0원·빈칸·숫자 아닌 값은 건너뛰고, 정상 규모 음수는 절댓값 기준으로 비교한다.
    - 상대 배수는 자기 제외(leave-one-out) 중앙값 기준이며 반복 패턴(유사 규모 3개월↑)은 제외한다.
    - RATIO_LOW는 같은 부호일 때만 적용하고, 같은 행에 RATIO_HIGH가 나오면 마스킹 반전 방지를 위해 버린다.
    """
    parsed = [(k, d) for k, raw in row_values.items() if (d := _parse_finite_decimal(raw)) is not None]
    apply_ceiling = sheet in ABSOLUTE_CEILING_SHEETS

    hits: list[ScaleOutlierHit] = []
    for k, v in parsed:
        if v == 0:
            continue
        if apply_ceiling and abs(v) >= ABSOLUTE_CEILING:
            hits.append(_format_hit(k, v, None, "ABSOLUTE_CEILING"))
            continue
        others = [ov for ok, ov in parsed if ok != k and ov != 0]
        hit = _check_relative(k, v, others)
        if hit is not None:
            hits.append(hit)

    if any(h.reason == "RATIO_HIGH" for h in hits):
        return [h for h in hits if h.reason != "RATIO_LOW"]
    return hits


def file_name(code: str) -> str:
    return ms.file_name(TARGET_ORG, TARGET_MONTH).replace(".xlsx", f"_{code}.xlsx")


def prev_file_name() -> str:
    return ms.file_name(TARGET_ORG, TARGET_MONTH - 1)


def scenario_id(code: str) -> str:
    return f"{SET_ID}-{code}"


def _row_of(sheet_key: str, line_idx: int) -> int:
    return (6 + line_idx) if sheet_key == "opex" else (gen.REV_ROWS[0] + line_idx)


def mutation_spec(code: str, base_vals: dict) -> dict:
    """기반 파일(S02 조직A 2026-09)에 적용할 내용상 이상치 단일 변형 명세를 반환한다."""
    sheet_key = "rev" if code == "E4_REV" else "opex"
    line_idx = TARGET_REV_LINE if sheet_key == "rev" else TARGET_LINE
    sheet_name = gen.SH_REV if sheet_key == "rev" else gen.SH_OPEX
    row = _row_of(sheet_key, line_idx)
    month_col = col_letter(gen.col_of(sheet_key, TARGET_BLK, TARGET_MONTH))
    old_val = base_vals[sheet_key][line_idx][TARGET_BLK][TARGET_MONTH]

    if code in ("E4", "E4_REV"):
        new_val, expected_reason = old_val * E4_MULTIPLIER, "RATIO_HIGH"
    elif code == "E17_HIGH":
        new_val, expected_reason = old_val * E17_HIGH_MULTIPLIER, "RATIO_HIGH"
    elif code == "E17_LOW":
        new_val, expected_reason = max(1, old_val // E17_LOW_DIVISOR), "RATIO_LOW"
    elif code == "E17_NEG":
        new_val, expected_reason = -abs(old_val) * E17_HIGH_MULTIPLIER, "RATIO_HIGH"
    elif code == "E17_TRILLION":
        new_val, expected_reason = E17_TRILLION_VALUE, "ABSOLUTE_CEILING"
    else:
        raise ValueError(f"알 수 없는 내용상 이상치 유형: {code}")

    return {
        "code": code,
        "kind": "cell_override",
        "warning_code": WARNING_CODE,
        "expected_reason": expected_reason,
        "continues_gap": True,
        "sheet_key": sheet_key,
        "line_idx": line_idx,
        "sheet": sheet_name,
        "cell": f"{month_col}{row}",
        "period": ms.base_month(TARGET_MONTH),
        "old_value": old_val,
        "new_value": new_val,
    }


def _with_extra(row: dict, code: str) -> dict:
    return {
        **row,
        "기준월": ms.base_month(TARGET_MONTH),
        "세트ID": SET_ID,
        "시나리오ID": scenario_id(code),
        "비교 기준 파일": prev_file_name(),
    }


def build_answer_rows(fname: str, code: str, spec: dict, prev_vals: dict, plan_value, plan: dict, profile: dict) -> list[dict]:
    """변형 1건의 정답표 행 묶음: 확인 필요(알림) 1행 + 직전 추정·승인 계획 갭 비교 2행(AD-15 공존 검증)."""
    sheet_key, i = spec["sheet_key"], spec["line_idx"]
    ln = plan["lines"][i] if sheet_key == "opex" else plan["rev"][i]
    common = dict(
        시트=spec["sheet"],
        팀코드=ln.get("team", ""),
        예산코드=ln.get("budget", ""),
        계정=ln["acct"] if sheet_key == "opex" else ln["cat"],
        셀=spec["cell"],
        기간=spec["period"],
        **{"값 유형": gen.val_type(TARGET_BLK, TARGET_MONTH, TARGET_MONTH), "칸 종류": "입력", "값": spec["new_value"], "단위": "천원"},
    )
    rows: list[dict] = []
    add = gen._make_adder(rows, str(TARGET_MONTH), plan["bu_code"], fname)
    add(**common, **{
        "기대 상태": "확인 필요 후보",
        "사례 종류": NAME[code],
        "비고": f"기대 처리={EXPECTED[code]};warning={spec['warning_code']};reason={spec['expected_reason']};갭탐지지속=Y",
    })

    prev_base = prev_vals[sheet_key][i][TARGET_BLK][TARGET_MONTH]
    plan_base = plan_value(sheet_key, i, "26P", TARGET_MONTH)
    comparisons = (
        ("직전 월 파일 추정", prev_base, "ACT_EST", ""),
        ("같은 달 계획", plan_base, "PLAN", "ACT"),
    )
    for what, base, gap_type, compare_vt in comparisons:
        d, pct, is_gap, mism = ms.judge(base, spec["new_value"], profile)
        add(**common, **{
            "비교 기준 값": base,
            "변동 금액": d,
            "변동률": "" if pct is None else round(pct, 6),
            "gap_type": gap_type,
            "compare_value_type": compare_vt,
            "프로파일 ID": profile["id"],
            "기대 상태": "갭 후보" if is_gap else "정상(허용치 내)",
            "사례 종류": NAME[code],
            "비고": f"기준={what}" + ("; 기준 불일치(금액·증감률 판정이 갈림)" if mism else "") + ";내용상 이상치 갭 공존(AD-15)",
        })

    return [_with_extra(finish_row(r), code) for r in rows]
