"""P2 공용 어휘 게이트 순수 함수 모듈 (담당 B, CELL-207).

F5(`reconcile/`) 단계 2와 F6(`audit/`)이 함께 사용하는 결정론적 순수 함수만 둔다.
패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 다른 분석 모듈을 import하지 않는다.

구현 범위:
- K-IFRS 3계층 전월 추정 충당금 역분개·정산 Python 어휘 게이트
  - Tier 1-A: 일반 일회성 회계조정 하드 차단(장기 충당부채, 손상/평가/대손, 전기오류/세무/법무)
  - Tier 1-B: 역분개·정산 없는 충당금 신규·일괄 설정 차단
  - Tier 2: 고신뢰 직결 복합구(미지급비용 역분개, 전월 추정치 환입 등)
  - Tier 3: 같은 절 30자 이내 동시 출현
    - 추정·미지급·가결산 앵커(`ESTIMATION_ANCHOR_RE`) + 모든 행위 어휘(`ACCRUAL_ACTION_RE`)
    - 시점 단독 앵커(`PRIOR_TEMPORAL_ONLY_RE`) + 강한 행위 어휘(`STRONG_ACCRUAL_ACTION_RE`, 일반 `정산` 제외)
- 부정어·미래/미확정 표현 차단: 앞붙이 '미'(미정산분·미환입 등) 또는 매치 끝 8자(절 경계 절단) 이내 부정어 차단
- 혼재 안전밸브: 전월 추정 역분개·정산 신호와 일반 일회성/신규 설정이 한 문장에 공존하면
  `CONFLICT_MIXED_ACCOUNTING_REVIEW`로 분기하여 절 단위 분리 또는 검토 라우팅을 유도한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re

NEGATION_WINDOW_CHARS = 8
TIER3_MAX_DISTANCE_CHARS = 30

# Tier 1-A: 일반 일회성 회계조정 하드 차단 (장기 충당부채, 손상/평가/대손, 전기오류/세무/법무)
ONEOFF_EXCLUSION_RE = re.compile(
    r"(?:하자\s*보증|판매\s*보증|복구\s*충당|소송\s*충당|구조\s*조정\s*충당|온실가스"
    r"|퇴직\s*급여\s*충당|장기\s*충당|장기\s*미지급|우발\s*부채|보증\s*충당"
    r"|손상\s*차손|영업권\s*손상|대손\s*충당금|재고(?:자산)?\s*평가\s*(?:충당금|손실)"
    r"|자산\s*(?:처분|폐기|매각)|투자\s*주식\s*처분"
    r"|전기\s*오류|과거\s*(?:연도|년도|사업연도)|전년(?:도|말|기)?\s*(?:추정|충당|결산|세무|법인세)|전\s*년도"
    r"|경정\s*청구|세무\s*(?:조정|조사|추징|환급)"
    r"|과징금|벌금|과태료|합의금|배상금|위약금|명예\s*퇴직|희망\s*퇴직|구조\s*조정|사업\s*철수|공장\s*폐쇄|일회성\s*회계\s*조정)"
)

# Tier 1-B: 역분개/정산 없는 충당금 신규·일괄 설정 차단
NEW_PROVISION_ONLY_RE = re.compile(
    r"(?:충당(?:금|부채)\s*(?:신규|추가|일괄)\s*(?:설정|적립|계상)"
    r"|(?:신규|추가)\s*충당(?:금|부채)\s*(?:설정|적립|반영))"
)

# Tier 2: 고신뢰 직결 복합구
DIRECT_ACCRUAL_TRUEUP_RE = re.compile(
    r"(?:미지급\s*비용\s*(?:역\s*분개|역\s*기표|환입|정산|대체)"
    r"|전월\s*추정(?:\s*(?:비용|충당금)|치|액|분)?\s*(?:역\s*분개|역\s*기표|환입|정산|취소|차액)"
    r"|가결산\s*(?:추정)?\s*(?:역\s*분개|환입|정산|차액)"
    r"|(?:과대|과소|초과)\s*추정(?:분|액)?\s*(?:환입|정산|조정)"
    r"|추정\s*대\s*실적\s*(?:차액|정산))"
)

_COMPARATIVE_LOOKAHEAD = r"(?!(?:\s*[가-힣]{1,12}){0,2}?\s*(?:대비|보다|[과와]\s*비교|에\s*비해))"

# Tier 3-A1: 단기/전월 시점 단독 앵커 (강한 행위 어휘와만 결합, 일반 '정산'은 제외)
PRIOR_TEMPORAL_ONLY_RE = re.compile(
    rf"(?:전월|직전월|전분기|월말){_COMPARATIVE_LOOKAHEAD}(?:\s*(?:말|분|치))?"
)

# Tier 3-A2: 미지급·추정·가결산 앵커 ('정산' 포함 모든 행위 어휘와 결합 가능)
ESTIMATION_ANCHOR_RE = re.compile(
    rf"(?:가결산{_COMPARATIVE_LOOKAHEAD}(?:\s*(?:말|분|치))?"
    r"|(?:미지급\s*비용|미청구\s*비용|미확정\s*비용|추정\s*비용|추정\s*충당금|추정치|추정액|추정분|추정\s*계상|추정\s*반영)"
    r"|(?:과대\s*(?:추정|계상)|과소\s*(?:추정|계상)|초과\s*(?:추정|계상)|월\s*마감\s*추정))"
)

# Tier 3-A 통합 패턴(시점 또는 미지급·추정 앵커)
PRIOR_TEMPORAL_OR_EST_RE = re.compile(
    rf"(?:{PRIOR_TEMPORAL_ONLY_RE.pattern}|{ESTIMATION_ANCHOR_RE.pattern})"
)

# Tier 3-B1: 강한 역분개·환입·대체 행위 어휘
STRONG_ACCRUAL_ACTION_RE = re.compile(
    r"(?:역\s*분개|역\s*기표|자동\s*역분개|취소\s*분개"
    r"|환입(?:되|됨|된|하|함|액|분|처리)?"
    r"|추정\s*차이|직접\s*대체|정산\s*대사|상계\s*처리)"
)

# Tier 3-B2: 정산 행위 어휘 (추정·미지급·가결산 앵커와 함께일 때만 인정)
SETTLEMENT_ACTION_RE = re.compile(
    r"(?:(?:실적|확정|차액|인보이스|청구서|정산)\s*)?정산(?:되|됨|된|하|함|차액|분|환입|반영)?"
)

# Tier 3-B 통합 패턴
ACCRUAL_ACTION_RE = re.compile(
    rf"(?:{STRONG_ACCRUAL_ACTION_RE.pattern}|{SETTLEMENT_ACTION_RE.pattern})"
)

# 절 경계(천단위 쉼표·소수점은 제외, 과거형·역접 연결어미 포함)
CLAUSE_BOUNDARY_RE = re.compile(
    r"(?<!\d)[,.](?!\d)|[;!?/\n]"
    r"|(?:\s+(?:및|그리고|또한|반면|다만|한편|그러나|하지만)\s+)"
    r"|(?:(?:었|았|했|였)고|(?:으)?며|(?:었|았|했|였)으나|지만)\s+"
)

# 앞붙이 '미' 부정(예: 미정산분, 미환입, 미역분개)
PREFIX_NEGATION_RE = re.compile(r"(?:^|[^가-힣])미\s*$")

# 행위 어휘 매치 끝에서 8자 안에 부정어·미확정·미래 표현이 있으면 게이트를 적용하지 않는다
NEGATION_RE = re.compile(
    r"(?:없|미발생|아니|않|검토\s*중|예정"
    r"|(?<![가-힣])못|(?<![가-힣])안(?=\s|$|하|함|한|해|했|할|되|됨|된|될|됐)"
    r"|불가|보류|지연)"
)

# '역분개로 차이 없음'처럼 행위가 실제로 발생해 결과 차이가 없음을 뜻하는 인과 표현 예외
CAUSAL_NO_DIFF_RE = re.compile(
    r"^(?:으)?로\s+(?:인해\s+)?(?:차이|변동|잔액|이슈|이상|문제|영향)\s*없"
)


class ReversalGateDecision(str, Enum):
    """K-IFRS 3계층 전월 추정 역분개·정산 어휘 게이트 최종 판정."""

    PRIOR_MONTH_ACCRUAL_TRUEUP = "PRIOR_MONTH_ACCRUAL_TRUEUP"
    CONFLICT_MIXED_ACCOUNTING_REVIEW = "CONFLICT_MIXED_ACCOUNTING_REVIEW"
    ONEOFF_EXCLUDED = "ONEOFF_EXCLUDED"
    NEW_PROVISION_EXCLUDED = "NEW_PROVISION_EXCLUDED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class ReversalGateResult:
    """전월 추정 역분개·정산 어휘 게이트 판정 결과 (불변)."""

    decision: ReversalGateDecision
    exempt_missing_recovery_month: bool
    trigger_phantom_reversal_audit: bool
    requires_mixed_accounting_review: bool
    matched_tier: int | None
    oneoff_exclusion_matches: tuple[str, ...] = ()
    new_provision_matches: tuple[str, ...] = ()
    direct_trueup_matches: tuple[str, ...] = ()
    temporal_or_est_matches: tuple[str, ...] = ()
    action_matches: tuple[str, ...] = ()
    negated_matches: tuple[str, ...] = ()


@dataclass(frozen=True)
class _TrueupSignals:
    direct_valid: list[re.Match[str]]
    temporal_valid: list[re.Match[str]]
    action_valid: list[re.Match[str]]
    negated: list[re.Match[str]]
    matched_tier: int | None


def _has_prefix_negation(text: str, match: re.Match[str]) -> bool:
    raw = match.group(0)
    core_start = match.start() + (len(raw) - len(raw.lstrip()))
    return bool(PREFIX_NEGATION_RE.search(text[:core_start]))


def has_negated_action(
    text: str,
    action_match: re.Match[str],
    *,
    window: int = NEGATION_WINDOW_CHARS,
) -> bool:
    """앞붙이 '미' 부정 또는 매치 끝 `window`자(절 경계 절단) 이내 부정어 존재 여부를 판별한다."""
    if _has_prefix_negation(text, action_match):
        return True
    if window <= 0:
        return False
    end = action_match.end()
    tail = text[end : end + window]
    boundary = CLAUSE_BOUNDARY_RE.search(tail)
    if boundary is not None:
        tail = tail[: boundary.start()]
    if CAUSAL_NO_DIFF_RE.search(tail):
        return False
    return bool(NEGATION_RE.search(tail))


def _overlaps_any(match: re.Match[str], spans: tuple[tuple[int, int], ...]) -> bool:
    start, end = match.span()
    return any(start < other_end and other_start < end for other_start, other_end in spans)


def _has_same_clause_pair(
    text: str,
    anchors: list[re.Match[str]],
    actions: list[re.Match[str]],
    *,
    max_distance: int = TIER3_MAX_DISTANCE_CHARS,
) -> bool:
    for anchor in anchors:
        for action in actions:
            left, right = (anchor, action) if anchor.start() <= action.start() else (action, anchor)
            between = text[left.end() : right.start()] if left.end() <= right.start() else ""
            if len(between) <= max_distance and not CLAUSE_BOUNDARY_RE.search(between):
                return True
    return False


def _match_tier3(
    text: str,
    oneoff_spans: tuple[tuple[int, int], ...],
    action_valid: list[re.Match[str]],
) -> bool:
    est_valid = [m for m in ESTIMATION_ANCHOR_RE.finditer(text) if not _overlaps_any(m, oneoff_spans)]
    if _has_same_clause_pair(text, est_valid, action_valid):
        return True
    temporal_valid = [
        m for m in PRIOR_TEMPORAL_ONLY_RE.finditer(text) if not _overlaps_any(m, oneoff_spans)
    ]
    strong_actions = [m for m in action_valid if STRONG_ACCRUAL_ACTION_RE.fullmatch(m.group(0).strip())]
    return _has_same_clause_pair(text, temporal_valid, strong_actions)


def _collect_trueup_signals(
    text: str,
    oneoff_spans: tuple[tuple[int, int], ...],
) -> _TrueupSignals:
    negated: list[re.Match[str]] = []
    direct_valid: list[re.Match[str]] = []
    for match in DIRECT_ACCRUAL_TRUEUP_RE.finditer(text):
        if _overlaps_any(match, oneoff_spans):
            continue
        (negated if has_negated_action(text, match) else direct_valid).append(match)

    temporal_valid = [
        m for m in PRIOR_TEMPORAL_OR_EST_RE.finditer(text) if not _overlaps_any(m, oneoff_spans)
    ]
    action_valid: list[re.Match[str]] = []
    for match in ACCRUAL_ACTION_RE.finditer(text):
        (negated if has_negated_action(text, match) else action_valid).append(match)

    matched_tier: int | None = None
    if direct_valid:
        matched_tier = 2
    elif _match_tier3(text, oneoff_spans, action_valid):
        matched_tier = 3

    return _TrueupSignals(
        direct_valid=direct_valid,
        temporal_valid=temporal_valid,
        action_valid=action_valid,
        negated=negated,
        matched_tier=matched_tier,
    )


def _resolve_decision(
    matched_tier: int | None,
    has_oneoff: bool,
    has_new_provision: bool,
) -> ReversalGateDecision:
    has_trueup = matched_tier is not None
    if has_trueup and (has_oneoff or has_new_provision):
        return ReversalGateDecision.CONFLICT_MIXED_ACCOUNTING_REVIEW
    if has_trueup:
        return ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    if has_oneoff:
        return ReversalGateDecision.ONEOFF_EXCLUDED
    if has_new_provision:
        return ReversalGateDecision.NEW_PROVISION_EXCLUDED
    return ReversalGateDecision.NOT_APPLICABLE


def _dedupe_texts(matches: list[re.Match[str]]) -> tuple[str, ...]:
    seen: list[str] = []
    for match in matches:
        token = match.group(0).strip()
        if token and token not in seen:
            seen.append(token)
    return tuple(seen)


def evaluate_reversal_gate(text: str) -> ReversalGateResult:
    """소명 원문에 K-IFRS 3계층 전월 추정 역분개·정산 어휘 게이트를 적용한다."""
    if not text or not text.strip():
        return ReversalGateResult(
            decision=ReversalGateDecision.NOT_APPLICABLE,
            exempt_missing_recovery_month=False,
            trigger_phantom_reversal_audit=False,
            requires_mixed_accounting_review=False,
            matched_tier=None,
        )

    oneoff_matches = list(ONEOFF_EXCLUSION_RE.finditer(text))
    new_provision_matches = list(NEW_PROVISION_ONLY_RE.finditer(text))
    signals = _collect_trueup_signals(text, tuple(m.span() for m in oneoff_matches))
    decision = _resolve_decision(
        signals.matched_tier,
        bool(oneoff_matches),
        bool(new_provision_matches),
    )

    return ReversalGateResult(
        decision=decision,
        exempt_missing_recovery_month=decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP,
        trigger_phantom_reversal_audit=decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP,
        requires_mixed_accounting_review=(
            decision is ReversalGateDecision.CONFLICT_MIXED_ACCOUNTING_REVIEW
        ),
        matched_tier=signals.matched_tier,
        oneoff_exclusion_matches=_dedupe_texts(oneoff_matches),
        new_provision_matches=_dedupe_texts(new_provision_matches),
        direct_trueup_matches=_dedupe_texts(signals.direct_valid),
        temporal_or_est_matches=_dedupe_texts(signals.temporal_valid),
        action_matches=_dedupe_texts(signals.action_valid),
        negated_matches=_dedupe_texts(signals.negated),
    )


def is_prior_month_accrual_trueup(text: str) -> bool:
    """전월 추정 역분개·정산(`PRIOR_MONTH_ACCRUAL_TRUEUP`) 해당 여부 단축 함수."""
    return (
        evaluate_reversal_gate(text).decision
        is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    )


__all__ = [
    "ACCRUAL_ACTION_RE",
    "CAUSAL_NO_DIFF_RE",
    "CLAUSE_BOUNDARY_RE",
    "DIRECT_ACCRUAL_TRUEUP_RE",
    "ESTIMATION_ANCHOR_RE",
    "NEGATION_RE",
    "NEGATION_WINDOW_CHARS",
    "NEW_PROVISION_ONLY_RE",
    "ONEOFF_EXCLUSION_RE",
    "PREFIX_NEGATION_RE",
    "PRIOR_TEMPORAL_ONLY_RE",
    "PRIOR_TEMPORAL_OR_EST_RE",
    "SETTLEMENT_ACTION_RE",
    "STRONG_ACCRUAL_ACTION_RE",
    "TIER3_MAX_DISTANCE_CHARS",
    "ReversalGateDecision",
    "ReversalGateResult",
    "evaluate_reversal_gate",
    "has_negated_action",
    "is_prior_month_accrual_trueup",
]
