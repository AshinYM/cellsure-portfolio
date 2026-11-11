"""threshold_profile.json(I-3, B 소유)에서 갭 임계를 읽는다. A는 읽기만 한다 (SR-G13)."""
import json
from pathlib import Path

AMOUNT_UNIT_DIVISOR = {"KRW_THOUSAND": 1, "KRW": 1000}   # 파일의 단위 → 스크립트의 금액 단위(천원)로 나누는 수
PROFILE_FIELDS = ("profile_id", "gap_policy_amount_threshold", "gap_policy_rate_threshold",
                  "gap_policy_threshold_operator", "amount_unit")


def _positive_number(raw, key):
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"{key}는 0보다 큰 숫자여야 합니다: {value!r}")
    return value


def load_profile(path):
    """threshold_profile.json에서 임계를 읽어 {id, amount, pct}를 돌려준다 (SR-G13, I-3).
    파일이 없거나 형식이 맞지 않으면 ValueError로 빨리 알린다."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"임계 프로파일 파일이 없습니다: {path}") from None
    except json.JSONDecodeError as e:
        raise ValueError(f"임계 프로파일이 올바른 JSON이 아닙니다: {path} ({e})") from None
    missing = [k for k in PROFILE_FIELDS if k not in raw]
    if missing:
        raise ValueError(f"임계 프로파일에 필드가 없습니다: {', '.join(missing)} ({path})")
    if raw["amount_unit"] not in AMOUNT_UNIT_DIVISOR:
        raise ValueError(f"amount_unit은 {'·'.join(AMOUNT_UNIT_DIVISOR)}만 지원합니다: {raw['amount_unit']!r}")
    if raw["gap_policy_threshold_operator"] != "OR":
        raise ValueError("gap_policy_threshold_operator는 OR만 지원합니다 "
                         f"(AND 등은 미지원): {raw['gap_policy_threshold_operator']!r}")
    amount = _positive_number(raw, "gap_policy_amount_threshold") / AMOUNT_UNIT_DIVISOR[raw["amount_unit"]]
    return {"id": raw["profile_id"],
            "amount": int(amount) if amount == int(amount) else amount,
            "pct": _positive_number(raw, "gap_policy_rate_threshold")}
