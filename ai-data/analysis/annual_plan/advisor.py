"""F8 반복 원인 추출 · LLM 정성 제언 · 사후 검증 · 공개 진입점.

- 숫자 계산은 100% Python(천원 `StrictInt` + 비율 `Decimal`). LLM에는 숫자를 가린 정성 텍스트만 보낸다.
- 각주 ID(`REF-nn`)는 LLM이 허용 목록에서만 고르고, 최종 렌더링은 Python이 슬롯 바인딩한다.
- 사후 검증 실패 시 최대 `max_retries`회 재시도 후 결정론적 안전 템플릿으로 폴백한다.
"""
from __future__ import annotations

import json
from hashlib import sha256
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import NamedTuple

from openai import OpenAIError

from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    SheetType,
    TaggingResult,
    YearMonth,
)
from llm_client import LLMBudgetExceeded, LLMClient
from reason_tagger_cluster import DEFAULT_DISTANCE_THRESHOLD, _group_indices, _unit_vectors
from report_r_builder import FORBIDDEN_TERMS, RAW_NUMBER, SAFE_NON_NUMERIC_WORDS
from vector_store import ReasonVectorStore

from .diagnostics import (
    NATURE_PRIORITY,
    build_account_trend,
    build_next_year_calendar_summary,
    build_window_months,
    dominant_nature,
    index_pnl_by_cell,
)
from .models import (
    AccountPlanActualTrend,
    AnnualPlanAdviceReport,
    CitationFootnote,
    GroupingMode,
    PlanAdviceItem,
    RecurringCauseRow,
    _PlanAdviceDraft,
)
from .report import render_markdown, verify_advice_against_db

logger = logging.getLogger(__name__)

DEFAULT_TOP_N = 5
DEFAULT_MIN_REPEAT_MONTHS = 2
DEFAULT_MAX_VALIDATION_RETRIES = 2

AUTO_MODIFY_FORBIDDEN = re.compile(
    r"계획값\s*자동\s*수정|자동\s*수정\s*완료|자동\s*반영\s*완료|자동으로\s*(?:계획|예산)을?\s*(?:수정|변경|반영)",
    re.IGNORECASE,
)
CITATION_TAG_LEAK = re.compile(r"\[?\s*REF-\d+\s*\]?", re.IGNORECASE)
# LLM 입력용 숫자 가리기: 금액·비율·월·개월 표현을 단위째 [수치]로 바꾼다 (원문 각주 표시는 Python이 그대로 렌더링)
NUMBER_SPAN = re.compile(r"[△▲\-+]?\d[\d,.]*(?:\s*(?:조|억|천만|백만|만|천))?(?:\s*(?:원|%p|%|개월|월))?")
NUMBER_MASK = "[수치]"

ADVICE_SYSTEM_PROMPT = """
한국 기업 경영기획실(FP&A)과 사업부 경영팀 양쪽의 차년도 경영계획 수립을 돕는 정성 제언 작성자다.
제공된 연간 반복 원인 상위군(조직·계정·사유 태그·지속성·갭 패턴·편향 및 배분 진단 플래그·정성 사유 요약·허용 근거 각주 목록)만 바탕으로,
각 항목(`group_key`)별로 내년 계획 수립 시 사업부의 합리적 편성 근거 정리와 기획실의 사전 검증 포인트에 모두 도움이 되는 실무 제언(1~2문장)과 근거 각주 ID(`citation_ids`)를 한국어로 작성한다.

필수 규칙:
1. 입력으로 받은 모든 `group_key`를 빠짐없이 1:1로 응답하고, 입력에 없는 `group_key`나 `citation_ids`를 지어내지 않는다.
2. `advice_text`에는 아라비아 숫자, 금액, 비율(%), 월/건수 숫자, 한글 배수·분수(두 배, 절반, 과반, 반토막 등), 각주 태그([REF-01] 등)를 절대 쓰지 않는다. (모든 수치와 추이 표는 Python이 별도 첨부한다. 입력의 [수치]는 가려진 숫자다.)
3. 계획값을 자동으로 수정하거나 특정 목표 금액·증감률을 지시하지 않는다. 사업부와 경영기획실이 협의·검토할 객관적 방향만 제언한다.
4. 지속성(`구조적_경상`·`시점차_이연`·`일회성`·`판단불가`)과 진단 플래그(만성 편향·연말 쏠림·연말 집중 집행·연초 급감)를 반영해 제언 성격을 구분한다:
   - 구조적_경상: 차년도 기준선·원가 구조·단가/인력 가정 재산정 검토
   - 시점차_이연: 월별 배분·분기 귀속 일정·이월 반영 기준 점검
   - 일회성: 정상화 경상 체력 기준 기저효과 제외 및 반복 가능성 재확인
   - 판단불가: 현업 추가 소명 및 원인 구체화 요청
5. 'KPI', '매출 총이익' 용어를 쓰지 않고, 주어진 소명 요약에 없는 사실이나 원인을 추측하지 않는다.
""".strip()

FALLBACK_ADVICE_BY_NATURE: dict[ImpactNature, str] = {
    ImpactNature.RECURRING: "반복되는 구조적 원인으로 확인되므로 차년도 기준선과 원가·단가 가정을 현업과 함께 재검토할 필요가 있습니다.",
    ImpactNature.TIMING: "시점차 및 이연 요인이 반복되므로 차년도 월별 배분과 분기 귀속 기준을 사전 점검할 필요가 있습니다.",
    ImpactNature.ONE_OFF: "일회성 요인이 반복 기재되었으므로 정상화 경상 체력을 기준으로 기저효과 제외 및 실질 반복 여부를 재확인할 필요가 있습니다.",
    ImpactNature.UNKNOWN: "원인 지속성이 명확하지 않으므로 차년도 계획 확정 전 현업의 상세 근거 확인과 보완 협의가 필요합니다.",
}

Pair = tuple[ExplanationDoc, TaggingResult]


class _Candidate(NamedTuple):
    repeat_months: int
    abs_gap: int
    group_key: str
    primary_tag: ReasonTag
    grouping_mode: GroupingMode
    pairs: list[Pair]
    months: tuple[str, ...]
    cum_gap: int


def mask_numbers(text: str) -> str:
    return NUMBER_SPAN.sub(NUMBER_MASK, text)


def _gap_pattern_label(trend: AccountPlanActualTrend | None, cumulative_gap: int) -> str:
    """LLM에 넘기는 순수 정성 갭 패턴 표현 (숫자 미포함)."""
    if trend is not None:
        if trend.annual_gap_amount == 0:
            return "계획 대비 균형"
        if trend.over_plan_months > 0 and trend.under_plan_months == 0:
            return "계획 대비 지속 초과"
        if trend.under_plan_months > 0 and trend.over_plan_months == 0:
            return "계획 대비 지속 미달"
        return "계획 대비 초과 우세" if trend.annual_gap_amount > 0 else "계획 대비 미달 우세"
    if cumulative_gap == 0:
        return "계획 대비 균형"
    return "계획 대비 초과 우세" if cumulative_gap > 0 else "계획 대비 미달 우세"


# ---------- Vector DB 조회 · 의미 군집화 연동 ----------


def _load_from_vector_store(
    vector_store: ReasonVectorStore,
    window_months: Sequence[str],
    existing_docs: Sequence[ExplanationDoc],
    existing_taggings: Sequence[TaggingResult],
) -> tuple[list[ExplanationDoc], list[TaggingResult], dict[str, list[float]]]:
    """Chroma에서 12개월 소명과 임베딩을 조회한다. 기존 전달된 docs/taggings가 있으면 우선 유지한다."""
    doc_by_id = {doc.doc_id: doc for doc in existing_docs}
    tag_by_id = {tag.doc_id: tag for tag in existing_taggings}
    embeddings_by_id: dict[str, list[float]] = {}

    for ym in window_months:
        for record in vector_store.get_by_year_month(ym):
            doc_id = record["id"]
            embeddings_by_id[doc_id] = list(record["embedding"])
            meta = record["metadata"]
            if doc_id not in doc_by_id:
                raw_tags = meta.get("raw_tags") or [meta["primary_tag"]]
                # vector_store가 approval_status를 저장하기 전(4.6.2)까지 없는 값은 미승인으로 본다(Fail-Closed)
                approval_raw = meta.get("approval_status", ApprovalStatus.UNAPPROVED.value)
                doc_by_id[doc_id] = ExplanationDoc(
                    doc_id=doc_id,
                    text=record["document"],
                    metadata=ExplanationMeta(
                        org_id=meta["org_id"],
                        org_name=meta["org_name"],
                        account_code=meta["account_code"],
                        sheet_type=SheetType(meta["sheet_type"]),
                        year_month=meta["year_month"],
                        gap_amount=int(meta["gap_amount"]),
                        tags=list(raw_tags),
                        approval_status=ApprovalStatus(approval_raw),
                    ),
                )
            if doc_id not in tag_by_id:
                tag_by_id[doc_id] = TaggingResult(
                    doc_id=doc_id,
                    evidence_quote=record["document"],
                    normalized_cause=record["document"],
                    primary_tag=ReasonTag(meta["primary_tag"]),
                    secondary_tags=(),
                    impact_nature=ImpactNature(meta["impact_nature"]),
                    needs_followup=False,
                    followup_reason=None,
                )

    return list(doc_by_id.values()), list(tag_by_id.values()), embeddings_by_id


def _group_account_pairs(
    org_id: str,
    account_code: str,
    pairs: Sequence[Pair],
    embeddings_by_id: Mapping[str, Sequence[float]],
    semantic_distance_threshold: float,
    match_exact_text: bool,
) -> list[tuple[str, ReasonTag, GroupingMode, list[Pair]]]:
    """같은 조직×계정 소명들을 임베딩 의미 군집(가능 시) 또는 태그 일치로 묶는다."""
    ordered = sorted(pairs, key=lambda p: (p[0].metadata.year_month, p[0].doc_id))
    if match_exact_text:
        by_text: dict[str, list[Pair]] = defaultdict(list)
        for pair in ordered:
            by_text[" ".join(pair[0].text.split())].append(pair)
        return [
            (f"{org_id}|{account_code}|TEXT|{sha256(text.encode()).hexdigest()}", ReasonTag.OTHER, "TEXT_EXACT", members)
            for text, members in sorted(by_text.items())
        ]
    has_all_embeddings = bool(embeddings_by_id) and all(doc.doc_id in embeddings_by_id for doc, _ in ordered)

    if has_all_embeddings and len(ordered) >= 2:
        unit_vecs = _unit_vectors([embeddings_by_id[doc.doc_id] for doc, _ in ordered], mean_center=False)
        clusters = _group_indices(unit_vecs, semantic_distance_threshold)
        # 결정론적 cluster_idx 부여를 위해 (최초 월, 최초 doc_id) 순으로 정렬
        clusters.sort(key=lambda idxs: (ordered[idxs[0]][0].metadata.year_month, ordered[idxs[0]][0].doc_id))
        results: list[tuple[str, ReasonTag, GroupingMode, list[Pair]]] = []
        for idx, member_indices in enumerate(clusters, 1):
            members = [ordered[i] for i in sorted(member_indices)]
            tag_counts = Counter(tag.primary_tag for _, tag in members)
            dominant_tag = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0].name))[0][0]
            results.append((f"{org_id}|{account_code}|{dominant_tag.name}|C{idx:02d}", dominant_tag, "SEMANTIC_CLUSTER", members))
        return results

    by_tag: dict[ReasonTag, list[Pair]] = defaultdict(list)
    for pair in ordered:
        by_tag[pair[1].primary_tag].append(pair)
    return [
        (f"{org_id}|{account_code}|{tag.name}", tag, "TAG_EXACT", members)
        for tag, members in sorted(by_tag.items(), key=lambda kv: kv[0].name)
    ]


# ---------- 반복 원인 추출 ----------


def _collect_pairs(
    explanations: Sequence[ExplanationDoc],
    taggings: Sequence[TaggingResult],
    window_set: set[str],
    include_unapproved: bool,
) -> tuple[dict[tuple[str, str], list[Pair]], dict[tuple[str, str, str], Counter[ImpactNature]]]:
    """승인·창 필터를 통과한 소명을 조직×계정별로 모으고, 월별 지속성(정상화 경상 체력용)을 센다."""
    tags_by_doc = {tag.doc_id: tag for tag in taggings}
    by_account: dict[tuple[str, str], list[Pair]] = defaultdict(list)
    natures: dict[tuple[str, str, str], Counter[ImpactNature]] = defaultdict(Counter)
    for doc in explanations:
        meta = doc.metadata
        if meta.year_month not in window_set:
            continue
        if not include_unapproved and meta.approval_status is not ApprovalStatus.APPROVED:
            continue
        tag = tags_by_doc.get(doc.doc_id)
        if tag is None:
            continue
        by_account[(meta.org_id, meta.account_code)].append((doc, tag))
        natures[(meta.org_id, meta.account_code, meta.year_month)][tag.impact_nature] += 1
    return by_account, natures


def _rank_candidates(
    by_account: Mapping[tuple[str, str], list[Pair]],
    pnl_by_cell: Mapping[tuple[str, str, str], MonthlyPnl],
    min_repeat_months: int,
    embeddings_by_id: Mapping[str, Sequence[float]],
    semantic_distance_threshold: float,
    match_exact_text: bool,
) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    for (org_id, account_code), pairs in sorted(by_account.items()):
        groups = _group_account_pairs(org_id, account_code, pairs, embeddings_by_id, semantic_distance_threshold, match_exact_text)
        for group_key, primary_tag, grouping_mode, ordered_pairs in groups:
            months = tuple(sorted({doc.metadata.year_month for doc, _ in ordered_pairs}))
            if len(months) < min_repeat_months:
                continue
            gaps = []
            for ym in months:
                cell = pnl_by_cell.get((org_id, account_code, ym))
                if cell is not None:
                    gaps.append(cell.gap_amount)
                else:
                    gaps.append(next(doc for doc, _ in ordered_pairs if doc.metadata.year_month == ym).metadata.gap_amount)
            candidates.append(_Candidate(
                len(months), sum(abs(g) for g in gaps), group_key, primary_tag, grouping_mode,
                ordered_pairs, months, sum(gaps),
            ))
    candidates.sort(key=lambda c: (-c.repeat_months, -c.abs_gap, c.group_key))
    return candidates


def _to_cause_row(
    cand: _Candidate,
    account_name: str,
    first_ref: int,
) -> tuple[RecurringCauseRow, list[CitationFootnote]]:
    first_doc = cand.pairs[0][0].metadata
    nature_counter = Counter(tag.impact_nature for _, tag in cand.pairs)
    citations: list[CitationFootnote] = []
    causes: list[str] = []
    for offset, (doc, tag) in enumerate(cand.pairs):
        citations.append(CitationFootnote(
            ref_id=f"REF-{first_ref + offset:02d}",
            doc_id=doc.doc_id,
            year_month=doc.metadata.year_month,
            org_id=first_doc.org_id,
            org_name=first_doc.org_name,
            account_code=first_doc.account_code,
            account_name=account_name,
            evidence_quote=tag.evidence_quote,
            normalized_cause=tag.normalized_cause,
            approval_status=doc.metadata.approval_status,
        ))
        if tag.normalized_cause not in causes:
            causes.append(tag.normalized_cause)
    row = RecurringCauseRow(
        group_key=cand.group_key,
        org_id=first_doc.org_id,
        org_name=first_doc.org_name,
        account_code=first_doc.account_code,
        account_name=account_name,
        sheet_type=first_doc.sheet_type,
        primary_tag=cand.primary_tag,
        dominant_impact_nature=dominant_nature(nature_counter),
        impact_nature_counts={n: nature_counter[n] for n in NATURE_PRIORITY if nature_counter[n]},
        repeat_month_count=cand.repeat_months,
        months=cand.months,
        doc_count=len(cand.pairs),
        cumulative_gap_amount=cand.cum_gap,
        cumulative_abs_gap_amount=cand.abs_gap,
        grouping_mode=cand.grouping_mode,
        citation_ids=tuple(c.ref_id for c in citations),
        cause_summaries=tuple(causes),
    )
    return row, citations


def _extract_recurring_causes(
    *,
    monthly_pnl: Sequence[MonthlyPnl],
    explanations: Sequence[ExplanationDoc],
    taggings: Sequence[TaggingResult],
    window_months: tuple[str, ...],
    top_n: int,
    min_repeat_months: int,
    include_unapproved: bool,
    embeddings_by_id: Mapping[str, Sequence[float]],
    semantic_distance_threshold: float,
    match_exact_text: bool,
) -> tuple[tuple[RecurringCauseRow, ...], tuple[AccountPlanActualTrend, ...], tuple[CitationFootnote, ...]]:
    window_set = set(window_months)
    pnl_by_cell = index_pnl_by_cell(monthly_pnl, window_set)
    history_by_account: dict[tuple[str, str], list[MonthlyPnl]] = defaultdict(list)
    for row in monthly_pnl:
        history_by_account[(row.org_id, row.account_code)].append(row)

    by_account, natures = _collect_pairs(explanations, taggings, window_set, include_unapproved)
    selected = _rank_candidates(
        by_account, pnl_by_cell, min_repeat_months, embeddings_by_id, semantic_distance_threshold, match_exact_text,
    )[:top_n]

    rows: list[RecurringCauseRow] = []
    citations: list[CitationFootnote] = []
    for cand in selected:
        meta = cand.pairs[0][0].metadata
        history = history_by_account.get((meta.org_id, meta.account_code), [])
        account_name = history[0].account_name if history else meta.account_code
        row, cites = _to_cause_row(cand, account_name, first_ref=len(citations) + 1)
        rows.append(row)
        citations += cites

    trends: list[AccountPlanActualTrend] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row.org_id, row.account_code)
        window_rows = [r for r in history_by_account.get(key, []) if r.year_month in window_set]
        if key in seen or not window_rows:
            continue
        seen.add(key)
        trends.append(build_account_trend(row.org_id, row.account_code, window_rows, natures, history_by_account[key]))

    return tuple(rows), tuple(trends), tuple(citations)


# ---------- 사후 검증 & LLM 정성 제언 생성 ----------


def _check_clean_advice_text(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError("INVALID_ADVICE: 빈 제언 문장")
    if CITATION_TAG_LEAK.search(cleaned):
        raise ValueError("CITATION_TAG_LEAK: advice_text 안에 각주 태그가 직접 포함됨")
    if FORBIDDEN_TERMS.search(cleaned):
        raise ValueError("FORBIDDEN_TERM: 금지 용어(KPI/매출 총이익) 포함")
    if AUTO_MODIFY_FORBIDDEN.search(cleaned):
        raise ValueError("AUTO_MODIFY_FORBIDDEN: 계획값 자동 수정 표현 포함")
    if RAW_NUMBER.search(SAFE_NON_NUMERIC_WORDS.sub("", cleaned)):
        raise ValueError("RAW_NUMBER_LEAK: 제언 본문에 숫자/비율 표현 유출")
    return cleaned


def _advice_item(row: RecurringCauseRow, advice_text: str, refs: Sequence[str]) -> PlanAdviceItem:
    return PlanAdviceItem(
        group_key=row.group_key,
        org_id=row.org_id,
        org_name=row.org_name,
        account_code=row.account_code,
        account_name=row.account_name,
        primary_tag=row.primary_tag,
        dominant_impact_nature=row.dominant_impact_nature,
        advice_text=advice_text,
        citation_ids=tuple(refs),
        rendered_advice=f"{advice_text} [{', '.join(refs)}]",
    )


def verify_advice_draft(
    draft: _PlanAdviceDraft,
    recurring_causes: Sequence[RecurringCauseRow],
) -> tuple[PlanAdviceItem, ...]:
    """LLM 초안의 1:1 키 매핑 · 각주 유효성 · 숫자 유출 · 금지 용어를 검증한다."""
    expected_keys = [row.group_key for row in recurring_causes]
    draft_keys = [item.group_key for item in draft.items]
    if len(draft_keys) != len(set(draft_keys)) or set(draft_keys) != set(expected_keys):
        raise ValueError("KEY_MISMATCH: 입력 group_key와 응답 group_key가 1:1로 일치하지 않음")

    draft_by_key = {item.group_key: item for item in draft.items}
    verified: list[PlanAdviceItem] = []
    for row in recurring_causes:
        item = draft_by_key[row.group_key]
        advice_text = _check_clean_advice_text(item.advice_text)
        refs: list[str] = []
        for ref_id in item.citation_ids:
            if ref_id not in row.citation_ids:
                raise ValueError(f"INVALID_CITATION: 허용되지 않은 각주 ID({ref_id})")
            if ref_id not in refs:
                refs.append(ref_id)
        if not refs:
            raise ValueError("INVALID_CITATION: 근거 각주 ID가 비어 있음")
        verified.append(_advice_item(row, advice_text, refs))
    return tuple(verified)


def _fallback_advice_items(recurring_causes: Sequence[RecurringCauseRow]) -> tuple[PlanAdviceItem, ...]:
    return tuple(
        _advice_item(row, FALLBACK_ADVICE_BY_NATURE[row.dominant_impact_nature], row.citation_ids)
        for row in recurring_causes
    )


def _advice_payload(
    recurring_causes: Sequence[RecurringCauseRow],
    account_trends: Sequence[AccountPlanActualTrend],
    citations: Sequence[CitationFootnote],
) -> str:
    """금액·비율·월수·건수를 넣지 않고, 소명 문장 속 숫자도 [수치]로 가린 정성 페이로드."""
    trend_by_acct = {(t.org_id, t.account_code): t for t in account_trends}
    citation_by_id = {c.ref_id: c for c in citations}
    payload = {
        "recurring_causes": [
            {
                "group_key": row.group_key,
                "org_name": row.org_name,
                "account_name": row.account_name,
                "primary_tag": row.primary_tag.value,
                "dominant_impact_nature": row.dominant_impact_nature.value,
                "gap_pattern": _gap_pattern_label(trend_by_acct.get((row.org_id, row.account_code)), row.cumulative_gap_amount),
                "diagnostic_flags": list(
                    trend_by_acct[(row.org_id, row.account_code)].bias_diagnosis.qualitative_flags
                ) if (row.org_id, row.account_code) in trend_by_acct else [],
                "cause_summaries": [mask_numbers(cause) for cause in row.cause_summaries],
                "allowed_citations": [
                    {"ref_id": ref_id, "summary": mask_numbers(citation_by_id[ref_id].normalized_cause)}
                    for ref_id in row.citation_ids
                ],
            }
            for row in recurring_causes
        ]
    }
    return json.dumps(payload, ensure_ascii=False)


def _generate_advice_items(
    recurring_causes: Sequence[RecurringCauseRow],
    account_trends: Sequence[AccountPlanActualTrend],
    citations: Sequence[CitationFootnote],
    llm_client: LLMClient | None,
    max_retries: int,
) -> tuple[tuple[PlanAdviceItem, ...], bool]:
    if not recurring_causes:
        return (), False
    if llm_client is None:
        return _fallback_advice_items(recurring_causes), True

    prompt = _advice_payload(recurring_causes, account_trends, citations)
    feedback = ""
    for _ in range(max_retries + 1):
        try:
            draft = llm_client.call_structured(prompt + feedback, _PlanAdviceDraft, system_prompt=ADVICE_SYSTEM_PROMPT)
            return verify_advice_draft(draft, recurring_causes), False
        except (LLMBudgetExceeded, OpenAIError, RuntimeError) as exc:
            logger.warning("F8 LLM 호출 실패(%s) → 안전 템플릿 폴백", type(exc).__name__)
            break
        except ValueError as exc:
            code = str(exc).partition(":")[0]
            logger.warning("F8 초안 사후 검증 실패(%s)", code)
            feedback = (
                f"\n이전 초안 검증 오류: {code}. "
                "입력 group_key와 1:1 일치시키고, advice_text에서 숫자·각주 태그·금지 용어를 제거한 뒤 "
                "허용된 citation_ids만 선택해 다시 작성한다."
            )
    return _fallback_advice_items(recurring_causes), True


# ---------- 공개 진입점 1개 ----------


def _validate_advice_options(
    top_n: int, min_repeat_months: int, max_retries: int, semantic_distance_threshold: float,
) -> None:
    if top_n <= 0:
        raise ValueError("top_n은 1 이상이어야 합니다")
    if min_repeat_months <= 0:
        raise ValueError("min_repeat_months는 1 이상이어야 합니다")
    if max_retries < 0:
        raise ValueError("max_retries는 0 이상이어야 합니다")
    if not (0.0 < semantic_distance_threshold <= 2.0):
        raise ValueError("semantic_distance_threshold는 (0, 2] 범위여야 합니다")


def _verify_and_render(
    preliminary: AnnualPlanAdviceReport, monthly_pnl: Sequence[MonthlyPnl],
) -> AnnualPlanAdviceReport:
    verified, errors = verify_advice_against_db(preliminary, monthly_pnl)
    checked = preliminary.model_copy(update={"db_verification_passed": verified, "db_verification_errors": errors})
    return checked.model_copy(update={"markdown": render_markdown(checked)})


def generate_next_year_plan_advice(
    monthly_pnl: Sequence[MonthlyPnl],
    explanations: Sequence[ExplanationDoc] = (),
    taggings: Sequence[TaggingResult] = (),
    *,
    end_month: YearMonth,
    top_n: int = DEFAULT_TOP_N,
    min_repeat_months: int = DEFAULT_MIN_REPEAT_MONTHS,
    include_unapproved: bool = False,
    vector_store: ReasonVectorStore | None = None,
    semantic_distance_threshold: float = DEFAULT_DISTANCE_THRESHOLD,
    llm_client: LLMClient | None = None,
    max_retries: int = DEFAULT_MAX_VALIDATION_RETRIES,
    match_exact_text: bool = False,
) -> AnnualPlanAdviceReport:
    """F8 공개 함수: 최근 12개월 반복 원인 집계표 + 경상 체력/편향 진단 + 근거 각주 포함 내년 계획 제언을 생성한다."""
    _validate_advice_options(top_n, min_repeat_months, max_retries, semantic_distance_threshold)

    window_months = build_window_months(end_month)
    embeddings_by_id: dict[str, list[float]] = {}
    resolved_docs: Sequence[ExplanationDoc] = explanations
    resolved_tags: Sequence[TaggingResult] = taggings
    if vector_store is not None:
        resolved_docs, resolved_tags, embeddings_by_id = _load_from_vector_store(
            vector_store, window_months, explanations, taggings,
        )

    recurring_causes, account_trends, citations = _extract_recurring_causes(
        monthly_pnl=monthly_pnl,
        explanations=resolved_docs,
        taggings=resolved_tags,
        window_months=window_months,
        top_n=top_n,
        min_repeat_months=min_repeat_months,
        include_unapproved=include_unapproved,
        embeddings_by_id=embeddings_by_id,
        semantic_distance_threshold=semantic_distance_threshold,
        match_exact_text=match_exact_text,
    )
    advice_items, used_fallback = _generate_advice_items(
        recurring_causes, account_trends, citations, llm_client, max_retries,
    )

    preliminary = AnnualPlanAdviceReport(
        start_month=window_months[0],
        end_month=window_months[-1],
        window_months=window_months,
        recurring_causes=recurring_causes,
        account_trends=account_trends,
        next_year_calendar=build_next_year_calendar_summary(window_months[-1]),
        advice_items=advice_items,
        citations=citations,
        used_fallback=used_fallback,
        db_verification_passed=True,
        markdown="",
    )
    return _verify_and_render(preliminary, monthly_pnl)
