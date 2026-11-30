"""P2 F6 과거 이력 대조 감사 모듈 (담당 B, CELL-207).

확정 경계 규칙(`AGENTS.md` 4장 3번, `03` 문서보다 우선):
- 조회 창은 당월(`t`)을 제외한 직전 N개월만 집계한다:
  - `CHRONIC_ONE_OFF`: `t-6 ~ t-1` (유사 `#일회성` 승인 이력 2건 이상 → `구조적_경상` 재분류)
  - `ZOMBIE_TIMING`: `t-3 ~ t-1` (달력상 인접 2개월 이상 동일 부호 이연 + 반대 부호 `#이연회수` 0건 → `구조적_경상` 재분류)
  - `PHANTOM_REVERSAL`: `t-2 ~ t-1` (`gates.evaluate_reversal_gate` == `PRIOR_MONTH_ACCRUAL_TRUEUP`일 때만 `MonthlyPnl` 단독 판정,
    재분류 없음, 근거 이력 빈 목록)
- `CHRONIC_ONE_OFF` 유사 원인 판정은 **임베딩 코사인 유사도 단일 방식**으로 고정한다(토큰 fallback 미사용).
- `UNVERIFIED_SEASONAL`은 확인 세트·`AGENTS.md` 1차 범위 외이므로 의도적으로 제외한다.
- `audit/`에서는 `reconcile/`을 절대 import하지 않는다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
import math

from audit.pnl_history import (
    CellMonthKey,
    build_pnl_gap_index,
    extract_adjacent_months,
    get_cell_gap,
    has_valid_prior_reversal_gap,
    previous_months,
)
from audit.schemas import (
    AuditAlert,
    AuditAlertCode,
    AuditHistoryRef,
    AuditResult,
    AuditSeverity,
)
from contracts import ApprovalStatus, ExplanationDoc, ImpactNature, MonthlyPnl
from gates import ReversalGateResult, evaluate_reversal_gate
from vector_store import ReasonVectorStore

CHRONIC_ONE_OFF_WINDOW_MONTHS = 6
CHRONIC_ONE_OFF_MIN_HISTORY_HITS = 2
ZOMBIE_TIMING_WINDOW_MONTHS = 3
PHANTOM_REVERSAL_WINDOW_MONTHS = 2
# text-embedding-3-large 실측(history_13m #일회성 13건 + 개발셋 6건, 확인 세트 미사용):
# same_cell 25쌍 min=0.6801 / mean=0.7302, diff_event=0.4008·0.5606 → 중간점 0.62 확정.
DEFAULT_SIM_THRESHOLD = Decimal("0.62")
SIM_QUANT = Decimal("0.0001")

ONE_OFF_TAG = "#일회성"
DEFERRAL_TAGS = frozenset({"#매출이연", "#집행이연", "#선집행이연"})
RECOVERY_TAG = "#이연회수"


@dataclass(frozen=True)
class _HistoryEntry:
    doc_id: str
    year_month: str
    text: str
    tags: frozenset[str]
    gap_amount: int
    embedding: tuple[float, ...] | None = None


def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> Decimal:
    if len(vec_a) != len(vec_b) or len(vec_a) == 0:
        raise ValueError("코사인 유사도 계산 대상 임베딩의 차원이 비어 있거나 일치하지 않습니다")
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return Decimal("0.0000")
    raw = max(-1.0, min(1.0, dot / (norm_a * norm_b)))
    return Decimal(str(raw)).quantize(SIM_QUANT, rounding=ROUND_HALF_UP)


def _load_from_vector_store(
    current_doc: ExplanationDoc,
    window_months: tuple[str, ...],
    vector_store: ReasonVectorStore,
) -> list[_HistoryEntry]:
    window_set = frozenset(window_months)
    records = vector_store.get_by_month_range(
        window_months[0],
        window_months[-1],
        org_id=current_doc.metadata.org_id,
        account_code=current_doc.metadata.account_code,
        include_unapproved=False,
    )
    entries = [
        _HistoryEntry(
            doc_id=str(rec["id"]),
            year_month=str(rec["metadata"]["year_month"]),
            text=str(rec["document"]),
            tags=frozenset(rec["metadata"].get("raw_tags", ())),
            gap_amount=int(rec["metadata"]["gap_amount"]),
            embedding=tuple(rec["embedding"]) if rec.get("embedding") is not None else None,
        )
        for rec in records
        if str(rec["id"]) != current_doc.doc_id
        and str(rec["metadata"]["year_month"]) in window_set
    ]
    return sorted(entries, key=lambda e: (e.year_month, e.doc_id))


def _load_from_history_docs(
    current_doc: ExplanationDoc,
    window_months: tuple[str, ...],
    history_docs: Sequence[ExplanationDoc],
    history_embeddings: Mapping[str, Sequence[float]] | None,
) -> list[_HistoryEntry]:
    window_set = frozenset(window_months)
    org_id = current_doc.metadata.org_id
    account_code = current_doc.metadata.account_code
    emb_map = history_embeddings or {}
    entries = []
    for doc in history_docs:
        meta = doc.metadata
        if (
            doc.doc_id == current_doc.doc_id
            or meta.approval_status is not ApprovalStatus.APPROVED
            or meta.org_id != org_id
            or meta.account_code != account_code
            or meta.year_month not in window_set
        ):
            continue
        emb = emb_map.get(doc.doc_id)
        entries.append(
            _HistoryEntry(
                doc_id=doc.doc_id,
                year_month=meta.year_month,
                text=doc.text,
                tags=frozenset(meta.tags),
                gap_amount=meta.gap_amount,
                embedding=tuple(emb) if emb is not None else None,
            )
        )
    return sorted(entries, key=lambda e: (e.year_month, e.doc_id))


def _load_approved_history(
    current_doc: ExplanationDoc,
    *,
    window_months: tuple[str, ...],
    history_docs: Sequence[ExplanationDoc],
    vector_store: ReasonVectorStore | None,
    history_embeddings: Mapping[str, Sequence[float]] | None,
) -> list[_HistoryEntry]:
    """당월(`t`)을 제외한 직전 창(`t-6 ~ t-1`)의 동일 `(org_id, account_code)` APPROVED 이력만 수집한다."""
    if vector_store is not None:
        return _load_from_vector_store(current_doc, window_months, vector_store)
    return _load_from_history_docs(current_doc, window_months, history_docs, history_embeddings)


def _evaluate_chronic_one_off(
    current_doc: ExplanationDoc,
    *,
    claimed_nature: ImpactNature,
    history_6m: Sequence[_HistoryEntry],
    query_embedding: Sequence[float] | None,
    sim_threshold: Decimal,
) -> AuditAlert | None:
    """`t-6 ~ t-1` 승인 `#일회성` 이력 중 임베딩 코사인 유사도 >= 임계치인 건이 2건 이상이면 발동."""
    if claimed_nature is not ImpactNature.ONE_OFF:
        return None

    candidates = [entry for entry in history_6m if ONE_OFF_TAG in entry.tags]
    if len(candidates) < CHRONIC_ONE_OFF_MIN_HISTORY_HITS:
        return None
    if query_embedding is None:
        raise ValueError("CHRONIC_ONE_OFF 판정을 위해 query_embedding이 필요합니다")

    matched: list[AuditHistoryRef] = []
    for entry in candidates:
        if entry.embedding is None:
            raise ValueError(f"이력 문서({entry.doc_id})의 임베딩이 누락되었습니다")
        sim = _cosine_similarity(query_embedding, entry.embedding)
        if sim >= sim_threshold:
            matched.append(
                AuditHistoryRef(
                    doc_id=entry.doc_id,
                    year_month=entry.year_month,
                    gap_amount=entry.gap_amount,
                    similarity=sim,
                    text=entry.text,
                )
            )

    if len(matched) < CHRONIC_ONE_OFF_MIN_HISTORY_HITS:
        return None
    months_cited = ", ".join(sorted({ref.year_month for ref in matched}))
    return AuditAlert(
        code=AuditAlertCode.CHRONIC_ONE_OFF,
        severity=AuditSeverity.HIGH,
        message=(
            f"직전 6개월 중 {len(matched)}회({months_cited}) 유사한 '일회성' 소명이 반복되었습니다. "
            "구조적_경상 비용/변동으로 재분류 검토가 필요합니다."
        ),
        matched_history=tuple(matched),
    )


def _evaluate_zombie_timing(
    current_doc: ExplanationDoc,
    *,
    claimed_nature: ImpactNature,
    curr_gap: int,
    history_3m: Sequence[_HistoryEntry],
    pnl_index: Mapping[CellMonthKey, int],
) -> AuditAlert | None:
    """`t-3 ~ t-1` 인접 2개월 이상 동일 부호 이연 + 반대 부호 `#이연회수` 0건이면 발동.

    동일/반대 부호 판정은 이력 소명이 아니라 그 달 `MonthlyPnl` 갭(`pnl_index`) 기준이다.
    """
    if claimed_nature is not ImpactNature.TIMING or curr_gap == 0:
        return None
    org_id, account_code = current_doc.metadata.org_id, current_doc.metadata.account_code
    same_sign_deferrals: list[tuple[_HistoryEntry, int]] = []
    for entry in history_3m:
        # ZOMBIE_TIMING의 동일/반대 부호는 그 달 MonthlyPnl 갭 기준으로 판정한다(행 없으면 0).
        month_gap = get_cell_gap(pnl_index, org_id, account_code, entry.year_month)
        if RECOVERY_TAG in entry.tags and month_gap * curr_gap < 0:
            return None
        if (DEFERRAL_TAGS & entry.tags) and month_gap * curr_gap > 0:
            same_sign_deferrals.append((entry, month_gap))

    adjacent_months = extract_adjacent_months(entry.year_month for entry, _ in same_sign_deferrals)
    if not adjacent_months:
        return None
    matched = tuple(
        AuditHistoryRef(doc_id=e.doc_id, year_month=e.year_month, gap_amount=g, text=e.text)
        for e, g in same_sign_deferrals
        if e.year_month in adjacent_months
    )
    months_cited = ", ".join(sorted(adjacent_months))
    return AuditAlert(
        code=AuditAlertCode.ZOMBIE_TIMING,
        severity=AuditSeverity.HIGH,
        message=(
            f"직전 3개월 중 인접 월({months_cited})에 동일 방향 이연 소명이 반복되었고 "
            "반대 방향 회수(#이연회수) 이력이 없습니다. 구조적_경상 재분류 검토가 필요합니다."
        ),
        matched_history=matched,
    )


def _evaluate_phantom_reversal(
    current_doc: ExplanationDoc,
    *,
    curr_gap: int,
    gate_result: ReversalGateResult,
    pnl_index: Mapping[CellMonthKey, int],
) -> AuditAlert | None:
    """`gates.evaluate_reversal_gate` == `PRIOR_MONTH_ACCRUAL_TRUEUP`일 때만 `MonthlyPnl`로 단독 판정."""
    if not gate_result.trigger_phantom_reversal_audit:
        return None
    if has_valid_prior_reversal_gap(
        pnl_index,
        org_id=current_doc.metadata.org_id,
        account_code=current_doc.metadata.account_code,
        year_month=current_doc.metadata.year_month,
        curr_gap=curr_gap,
        window_months=PHANTOM_REVERSAL_WINDOW_MONTHS,
    ):
        return None
    prev_2m = ", ".join(previous_months(current_doc.metadata.year_month, PHANTOM_REVERSAL_WINDOW_MONTHS))
    return AuditAlert(
        code=AuditAlertCode.PHANTOM_REVERSAL,
        severity=AuditSeverity.MEDIUM,
        message=(
            f"전월 추정 역분개·정산으로 소명했으나 직전 2개월({prev_2m}) "
            "MonthlyPnl에 당월 갭 50% 이상의 반대 방향 갭이 확인되지 않습니다."
        ),
        matched_history=(),
    )


def _collect_evidence_doc_ids(alerts: Sequence[AuditAlert]) -> tuple[str, ...]:
    seen: list[str] = []
    for alert in alerts:
        for ref in alert.matched_history:
            if ref.doc_id not in seen:
                seen.append(ref.doc_id)
    return tuple(sorted(seen))


def _build_audit_result(
    current_doc: ExplanationDoc,
    *,
    claimed_nature: ImpactNature,
    raw_alerts: Sequence[AuditAlert | None],
    gate_result: ReversalGateResult,
) -> AuditResult:
    alerts = tuple(sorted((a for a in raw_alerts if a is not None), key=lambda a: a.code.value))
    alert_codes = tuple(alert.code for alert in alerts)
    triggers_reclass = any(
        code in {AuditAlertCode.CHRONIC_ONE_OFF, AuditAlertCode.ZOMBIE_TIMING}
        for code in alert_codes
    )
    audited_nature = ImpactNature.RECURRING if triggers_reclass else claimed_nature
    meta = current_doc.metadata
    return AuditResult(
        doc_id=current_doc.doc_id,
        org_id=meta.org_id,
        account_code=meta.account_code,
        year_month=meta.year_month,
        claimed_nature=claimed_nature,
        audited_nature=audited_nature,
        is_reclassified_to_structural=(
            audited_nature is ImpactNature.RECURRING and claimed_nature is not ImpactNature.RECURRING
        ),
        alert_codes=alert_codes,
        alerts=alerts,
        reversal_gate_decision=gate_result.decision,
        exempt_missing_recovery_month=gate_result.exempt_missing_recovery_month,
        requires_mixed_accounting_review=gate_result.requires_mixed_accounting_review,
        evidence_doc_ids=_collect_evidence_doc_ids(alerts),
    )


def audit_explanation(
    current_doc: ExplanationDoc,
    *,
    claimed_nature: ImpactNature,
    monthly_pnl: Sequence[MonthlyPnl],
    history_docs: Sequence[ExplanationDoc] = (),
    vector_store: ReasonVectorStore | None = None,
    query_embedding: Sequence[float] | None = None,
    history_embeddings: Mapping[str, Sequence[float]] | None = None,
    sim_threshold: Decimal = DEFAULT_SIM_THRESHOLD,
) -> AuditResult:
    """당월 소명 1건에 대해 F6 과거 이력 대조 감사(3대 규칙 + 역분개 어휘 게이트)를 수행한다."""
    if not isinstance(sim_threshold, Decimal):
        raise TypeError("sim_threshold는 float가 아니라 Decimal이어야 합니다")
    pnl_index = build_pnl_gap_index(monthly_pnl)
    meta = current_doc.metadata
    curr_gap = pnl_index.get((meta.org_id, meta.account_code, meta.year_month), meta.gap_amount)

    window_6m = previous_months(meta.year_month, CHRONIC_ONE_OFF_WINDOW_MONTHS)
    window_3m = frozenset(previous_months(meta.year_month, ZOMBIE_TIMING_WINDOW_MONTHS))
    history_6m = _load_approved_history(
        current_doc,
        window_months=window_6m,
        history_docs=history_docs,
        vector_store=vector_store,
        history_embeddings=history_embeddings,
    )
    history_3m = [entry for entry in history_6m if entry.year_month in window_3m]
    gate_result = evaluate_reversal_gate(current_doc.text)

    raw_alerts = (
        _evaluate_chronic_one_off(
            current_doc, claimed_nature=claimed_nature, history_6m=history_6m,
            query_embedding=query_embedding, sim_threshold=sim_threshold,
        ),
        _evaluate_zombie_timing(
            current_doc, claimed_nature=claimed_nature, curr_gap=curr_gap,
            history_3m=history_3m, pnl_index=pnl_index,
        ),
        _evaluate_phantom_reversal(
            current_doc, curr_gap=curr_gap, gate_result=gate_result, pnl_index=pnl_index,
        ),
    )
    return _build_audit_result(
        current_doc, claimed_nature=claimed_nature, raw_alerts=raw_alerts, gate_result=gate_result,
    )
