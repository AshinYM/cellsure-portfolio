"""4.6.6(CELL-191) QnA 단일 Agent 오케스트레이터 & DEFERRED_DEPENDENCY 상태 머신 (`qna/orchestrator.py`, 담당 B).

핵심 규칙(`AGENTS.md` 2·4장, `06_4.6.6_qna_orchestration_verifier.md` §1~§2):
- 모든 LLM 호출은 공용 `LLMClient.call_structured` 단일 진입점으로만 나간다(하드 캡·비용 상한·Mock DI 준수).
- 무한 루프(`while True`) 금지: 모든 스텝과 검증 재생성은 명시 상한(`max_steps`, `max_verification_retries`)으로 제한한다.
- 쓰기 요청·권한 위반·미승인 정책 위반·필수 슬롯 누락은 LLM·도구 호출 0회로 즉시 `REFUSE`/`CLARIFY` 반환(Fail-Closed).
- Tier-1 수치 확정(`numeric_locked=True`) 전 Tier-2 정성 도구 호출 시 실행하지 않고 `DEFERRED_DEPENDENCY`를 반환한다.
- LLM 프롬프트에는 원문 `EvidenceDocument.sentences`를 절대 넣지 않고 `MaskedEvidenceItem.masked_sentences`만 전달한다.
- 사후 검증(`verify_and_render_answer`) 실패 시 피드백 재생성 후 재실패하면 `build_fact_only_fallback`으로 Fail-Closed 종료한다.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from enum import Enum
import json
import re
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from contracts import ApprovalStatus, NonEmpty, YearMonth
from llm_client import LLMBudgetExceeded, LLMClient
from qna.schemas import (
    ClarificationPayload,
    ClarificationSlot,
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FinalQnAResponse,
    LedgerFact,
    MaskedEvidenceItem,
    QnAAnswerDraft,
    RefusalCode,
    RefusalPayload,
    ResponseType,
    StrictQnAModel,
    VerificationViolation,
    format_fact_placeholder,
)
from qna.verifier import build_fact_only_fallback, verify_and_render_answer

DEFAULT_MAX_ORCHESTRATOR_STEPS = 6
DEFAULT_MAX_VERIFICATION_RETRIES = 2

# 쓰기·변경·승인·삭제 요청 차단 정규식 (조회·분석 전용 가드레일)
WRITE_INTENT_RE = re.compile(
    r"(?:수정|변경|업데이트|등록|추가|삭제|제거|승인|반려|확정|저장|입력|초기화)\s*"
    r"(?:해\s*(?:줘|주|라|요)?|하(?:세요|라|자)|부탁|처리)"
    r"|(?:덮어써|바꿔\s*줘|고쳐\s*줘|지워\s*줘)"
)
QUERY_YEAR_MONTH_RE = re.compile(r"(?:19|20)\d{2}[-./년]\s*(?:0?[1-9]|1[0-2])(?:월)?")

ORCHESTRATOR_SYSTEM_PROMPT = """
조회·분석 전용 FP&A QnA 단일 에이전트다.
1. 수치 확정(Tier-1 도구) 전에 정성 RAG(Tier-2 도구)를 호출하지 않는다.
2. 최종 답변 초안의 모든 수치는 반드시 제공된 자리표시자(⟨F_xxxx⟩)만 사용하고 원문 숫자를 직접 쓰지 않는다.
3. 인용은 제공된 별칭(REF-nn)과 문장 인덱스(sentence_idx)만 선택한다.
4. 금지 용어('KPI', '매출 총이익')와 P1 슬롯 표기([[...]])를 절대 쓰지 않는다.
""".strip()


class ToolTier(str, Enum):
    TIER_1_NUMERIC = "TIER_1_NUMERIC"
    TIER_2_QUALITATIVE = "TIER_2_QUALITATIVE"


class ToolStatus(str, Enum):
    OK = "OK"
    NO_DATA_FOUND = "NO_DATA_FOUND"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    UNAPPROVED_ACCESS_DENIED = "UNAPPROVED_ACCESS_DENIED"
    DEFERRED_DEPENDENCY = "DEFERRED_DEPENDENCY"
    TOOL_TIMEOUT_OR_ERROR = "TOOL_TIMEOUT_OR_ERROR"


TOOL_TIERS: dict[str, ToolTier] = {
    "analyze_trend_and_baseline": ToolTier.TIER_1_NUMERIC,
    "calc_top_n_variance": ToolTier.TIER_1_NUMERIC,
    "get_pnl_version_data": ToolTier.TIER_1_NUMERIC,
    "reconcile_explanation_and_classify": ToolTier.TIER_2_QUALITATIVE,
    "search_explanations_and_issues": ToolTier.TIER_2_QUALITATIVE,
}


class ToolExecutionResult(StrictQnAModel):
    """도구 실행 결과 계약(A의 `qna/tools.py`가 반환)."""

    status: ToolStatus
    facts: tuple[LedgerFact, ...] = ()
    evidence_docs: tuple[EvidenceDocument, ...] = ()
    masked_evidence: tuple[MaskedEvidenceItem, ...] = ()
    summary_note: str = ""
    error_code: str | None = None


class QnARequestContext(StrictQnAModel):
    """요청 단위 권한·슬롯·승인 정책 컨텍스트."""

    user_query: NonEmpty
    allowed_org_ids: frozenset[str]
    requested_org_ids: tuple[str, ...] = ()
    requested_year_months: tuple[YearMonth, ...] = ()
    account_codes: tuple[str, ...] = ()
    base_version_id: str | None = None
    can_view_unapproved: bool = False
    include_unapproved: bool = False
    include_unapproved_reason: str | None = None
    require_year_month: bool = True
    require_explicit_org: bool = False

    @field_validator("allowed_org_ids", mode="before")
    @classmethod
    def _reject_str_allowed_orgs(cls, value: Any) -> Any:
        if isinstance(value, (str, bytes)):
            raise TypeError("allowed_org_ids는 단일 문자열이 아니라 조직 ID 컬렉션이어야 합니다")
        return value


class AgentTurnDecision(StrictQnAModel):
    """단일 에이전트 1턴 Structured Output 결정."""

    action: Literal["CALL_TOOL", "FINAL_ANSWER", "CLARIFY"]
    tool_name: str | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
    answer_draft: QnAAnswerDraft | None = None
    clarification: ClarificationPayload | None = None

    @model_validator(mode="after")
    def _check_action_payload(self) -> "AgentTurnDecision":
        if self.action == "CALL_TOOL" and not self.tool_name:
            raise ValueError("action=CALL_TOOL이면 tool_name이 필요합니다")
        if self.action == "FINAL_ANSWER" and self.answer_draft is None:
            raise ValueError("action=FINAL_ANSWER이면 answer_draft가 필요합니다")
        if self.action == "CLARIFY" and self.clarification is None:
            raise ValueError("action=CLARIFY이면 clarification이 필요합니다")
        return self


class OrchestratorRunResult(StrictQnAModel):
    """오케스트레이터 최종 결과 + 실행 메타(평가·로깅용, 원문 미포함)."""

    response: FinalQnAResponse
    steps_used: int = Field(ge=0)
    deferred_dependency_count: int = Field(ge=0)
    verification_retries: int = Field(ge=0)
    tool_calls: tuple[str, ...] = ()
    used_fallback: bool = False


ToolHandler = Callable[[dict[str, Any], QnARequestContext], ToolExecutionResult]


@dataclass
class _OrchestratorState:
    numeric_locked: bool = False
    facts: dict[str, LedgerFact] = field(default_factory=dict)
    evidence_by_ref: dict[str, EvidenceDocument] = field(default_factory=dict)
    evidence_doc_ids: set[str] = field(default_factory=set)
    masked_by_ref: dict[str, MaskedEvidenceItem] = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    deferred_count: int = 0
    verification_retries: int = 0
    saw_no_data: bool = False


def _refuse(code: RefusalCode, message: str) -> FinalQnAResponse:
    return FinalQnAResponse(
        response_type=ResponseType.REFUSE,
        refusal=RefusalPayload(refusal_code=code, message=message),
    )


def _run_preflight_checks(ctx: QnARequestContext) -> FinalQnAResponse | None:
    if WRITE_INTENT_RE.search(ctx.user_query):
        return _refuse(RefusalCode.WRITE_OPERATION_FORBIDDEN, "조회·분석 전용 QnA에서는 데이터 수정·승인·삭제 요청을 처리할 수 없습니다.")
    if not ctx.allowed_org_ids:
        return _refuse(RefusalCode.PERMISSION_DENIED, "조회 권한이 부여된 조직이 없습니다.")
    unauthorized = set(ctx.requested_org_ids) - ctx.allowed_org_ids
    if unauthorized:
        return _refuse(RefusalCode.PERMISSION_DENIED, "조회 권한이 없는 조직이 포함되어 요청을 거절합니다.")
    if ctx.include_unapproved:
        if not ctx.can_view_unapproved or not (ctx.include_unapproved_reason and ctx.include_unapproved_reason.strip()):
            return _refuse(RefusalCode.UNAPPROVED_ACCESS_DENIED, "미승인·반려 자료 조회 권한 또는 사유가 없어 승인본만 조회할 수 있습니다.")
    missing: list[ClarificationSlot] = []
    if ctx.require_year_month and not ctx.requested_year_months and not QUERY_YEAR_MONTH_RE.search(ctx.user_query):
        missing.append(ClarificationSlot.YEAR_MONTH)
    if ctx.require_explicit_org and not ctx.requested_org_ids:
        missing.append(ClarificationSlot.ORG_ID)
    if missing:
        return FinalQnAResponse(
            response_type=ResponseType.CLARIFY,
            clarification=ClarificationPayload(
                missing_slots=tuple(missing),
                question="정확한 조회를 위해 기준 연월 또는 대상 조직을 지정해 주세요.",
            ),
        )
    return None


def _build_turn_prompt(
    ctx: QnARequestContext,
    tool_names: Collection[str],
    state: _OrchestratorState,
) -> str:
    sorted_tools = sorted(tool_names)
    tool_catalog = [{"name": name, "tier": TOOL_TIERS.get(name, ToolTier.TIER_2_QUALITATIVE).value} for name in sorted_tools]
    fact_catalog = [
        {"placeholder": format_fact_placeholder(f.fact_id), "hint": f.slot.semantic_hint, "version": f.provenance.version_id, "status": f.provenance.approval_status.value}
        for f in state.facts.values()
    ]
    masked_catalog = [
        {"ref_alias": m.ref_alias, "account_code": m.account_code, "status": m.approval_status.value, "sentences": list(m.masked_sentences)}
        for m in state.masked_by_ref.values()
    ]
    sections = [
        "[STATIC_TOOLS]\n" + json.dumps(tool_catalog, ensure_ascii=False, sort_keys=True),
        f"[QUERY] {ctx.user_query}",
        f"[CONTEXT] orgs={sorted(ctx.requested_org_ids or ctx.allowed_org_ids)} months={list(ctx.requested_year_months)} numeric_locked={state.numeric_locked}",
        "[FACTS]\n" + json.dumps(fact_catalog, ensure_ascii=False, sort_keys=True),
        "[MASKED_EVIDENCE]\n" + json.dumps(masked_catalog, ensure_ascii=False, sort_keys=True),
        "[TRACE]\n" + ("\n".join(state.trace) if state.trace else "(none)"),
    ]
    return "\n\n".join(sections)


def _is_permitted(org_id: str, status: ApprovalStatus, ctx: QnARequestContext) -> bool:
    return org_id in ctx.allowed_org_ids and (ctx.include_unapproved or status is ApprovalStatus.APPROVED)


def _merge_tool_output(
    state: _OrchestratorState,
    tier: ToolTier,
    result: ToolExecutionResult,
    ctx: QnARequestContext,
) -> None:
    added_facts = 0
    for fact in result.facts:
        if _is_permitted(fact.provenance.org_id, fact.provenance.approval_status, ctx):
            if fact.fact_id not in state.facts:
                state.facts[fact.fact_id] = fact
                added_facts += 1
    for doc in result.evidence_docs:
        if _is_permitted(doc.org_id, doc.approval_status, ctx):
            if doc.ref_alias not in state.evidence_by_ref and doc.doc_id not in state.evidence_doc_ids:
                state.evidence_by_ref[doc.ref_alias] = doc
                state.evidence_doc_ids.add(doc.doc_id)
    for masked in result.masked_evidence:
        if _is_permitted(masked.org_id, masked.approval_status, ctx):
            state.masked_by_ref.setdefault(masked.ref_alias, masked)
    if tier is ToolTier.TIER_1_NUMERIC and added_facts > 0:
        state.numeric_locked = True


def _handle_tool_call(
    decision: AgentTurnDecision,
    ctx: QnARequestContext,
    tools: Mapping[str, ToolHandler],
    state: _OrchestratorState,
) -> FinalQnAResponse | None:
    tool_name = decision.tool_name or ""
    handler = tools.get(tool_name)
    if handler is None:
        state.trace.append(json.dumps({"status": "TOOL_TIMEOUT_OR_ERROR", "tool": tool_name, "error": "UNKNOWN_TOOL"}, ensure_ascii=False))
        return None
    tier = TOOL_TIERS.get(tool_name, ToolTier.TIER_2_QUALITATIVE)
    if tier is ToolTier.TIER_2_QUALITATIVE and not state.numeric_locked:
        state.deferred_count += 1
        state.trace.append(json.dumps({"status": ToolStatus.DEFERRED_DEPENDENCY.value, "tool": tool_name}, ensure_ascii=False))
        return None
    state.tool_calls.append(tool_name)
    try:
        res = handler(dict(decision.tool_args), ctx)
    except Exception:
        state.trace.append(json.dumps({"status": ToolStatus.TOOL_TIMEOUT_OR_ERROR.value, "tool": tool_name}, ensure_ascii=False))
        return None
    if res.status is ToolStatus.PERMISSION_DENIED:
        return _refuse(RefusalCode.PERMISSION_DENIED, "조회 권한이 없는 조직입니다.")
    if res.status is ToolStatus.UNAPPROVED_ACCESS_DENIED:
        return _refuse(RefusalCode.UNAPPROVED_ACCESS_DENIED, "미승인 자료 접근이 거부되었습니다.")
    if res.status is ToolStatus.NO_DATA_FOUND:
        state.saw_no_data = True
    if res.status is ToolStatus.OK:
        _merge_tool_output(state, tier, res, ctx)
    state.trace.append(json.dumps({"status": res.status.value, "tool": tool_name, "facts": len(res.facts), "note": res.summary_note}, ensure_ascii=False))
    return None


def _format_violation_feedback(violations: tuple[VerificationViolation, ...]) -> str:
    items = [f"[{v.code.value}] {v.field}: {v.detail}" for v in violations]
    return "VERIFICATION_FAILED: " + " | ".join(items)


def _fallback_from_state(ctx: QnARequestContext, state: _OrchestratorState) -> FinalQnAResponse:
    ledger = FactLedger(facts=tuple(state.facts.values()))
    store = EvidenceStore(documents=tuple(state.evidence_by_ref.values()))
    version = ctx.base_version_id or next((f.provenance.version_id for f in ledger.facts), "unknown")
    return build_fact_only_fallback(
        ledger, store, base_version_id=version, allowed_org_ids=ctx.allowed_org_ids, include_unapproved=ctx.include_unapproved,
    )


def _handle_final_answer(
    draft: QnAAnswerDraft,
    ctx: QnARequestContext,
    state: _OrchestratorState,
    *,
    max_verification_retries: int,
) -> tuple[FinalQnAResponse | None, bool]:
    if not state.facts and not state.evidence_by_ref:
        return _refuse(RefusalCode.NO_DATA_FOUND, "조회된 수치 원장 및 근거 자료가 없습니다."), False
    ledger = FactLedger(facts=tuple(state.facts.values()))
    store = EvidenceStore(documents=tuple(state.evidence_by_ref.values()))
    verified = verify_and_render_answer(
        draft, ledger, store, allowed_org_ids=ctx.allowed_org_ids,
        include_unapproved=ctx.include_unapproved, include_unapproved_reason=ctx.include_unapproved_reason,
    )
    if verified.passed and verified.rendered_answer is not None:
        return FinalQnAResponse(response_type=ResponseType.ANSWER, answer=verified.rendered_answer), False
    if state.verification_retries < max_verification_retries:
        state.verification_retries += 1
        state.trace.append(_format_violation_feedback(verified.violations))
        return None, False
    return _fallback_from_state(ctx, state), True


def _finish(state: _OrchestratorState, response: FinalQnAResponse, steps: int, *, used_fallback: bool = False) -> OrchestratorRunResult:
    return OrchestratorRunResult(
        response=response, steps_used=steps, deferred_dependency_count=state.deferred_count,
        verification_retries=state.verification_retries, tool_calls=tuple(state.tool_calls), used_fallback=used_fallback,
    )


def run_qna_orchestrator(
    ctx: QnARequestContext,
    llm_client: LLMClient,
    tools: Mapping[str, ToolHandler],
    *,
    max_steps: int = DEFAULT_MAX_ORCHESTRATOR_STEPS,
    max_verification_retries: int = DEFAULT_MAX_VERIFICATION_RETRIES,
) -> OrchestratorRunResult:
    """단일 Agent QnA 오케스트레이터 실행(사전 가드 → Tier-1/Tier-2 라우팅 → 사후 검증·Fallback)."""
    if max_steps < 1:
        raise ValueError("max_steps는 1 이상이어야 합니다")
    if max_verification_retries < 0:
        raise ValueError("max_verification_retries는 0 이상이어야 합니다")
    state = _OrchestratorState()
    preflight = _run_preflight_checks(ctx)
    if preflight is not None:
        return _finish(state, preflight, steps=0)

    for step in range(1, max_steps + 1):
        prompt = _build_turn_prompt(ctx, tools.keys(), state)
        try:
            decision = llm_client.call_structured(prompt, AgentTurnDecision, system_prompt=ORCHESTRATOR_SYSTEM_PROMPT)
        except (LLMBudgetExceeded, Exception):
            if state.facts:
                return _finish(state, _fallback_from_state(ctx, state), steps=step, used_fallback=True)
            return _finish(state, _refuse(RefusalCode.TOOL_TIMEOUT_OR_ERROR, "LLM 호출 상한 초과 또는 일시 오류가 발생했습니다."), steps=step)

        if decision.action == "CLARIFY" and decision.clarification is not None:
            return _finish(state, FinalQnAResponse(response_type=ResponseType.CLARIFY, clarification=decision.clarification), steps=step)
        if decision.action == "CALL_TOOL":
            early = _handle_tool_call(decision, ctx, tools, state)
            if early is not None:
                return _finish(state, early, steps=step)
            continue
        if decision.action == "FINAL_ANSWER" and decision.answer_draft is not None:
            final_resp, used_fb = _handle_final_answer(decision.answer_draft, ctx, state, max_verification_retries=max_verification_retries)
            if final_resp is not None:
                return _finish(state, final_resp, steps=step, used_fallback=used_fb)

    if state.facts:
        return _finish(state, _fallback_from_state(ctx, state), steps=max_steps, used_fallback=True)
    if state.saw_no_data:
        return _finish(state, _refuse(RefusalCode.NO_DATA_FOUND, "조건에 해당하는 손익·소명 데이터가 없습니다."), steps=max_steps)
    return _finish(state, _refuse(RefusalCode.TOOL_TIMEOUT_OR_ERROR, "최대 탐색 단계를 초과하여 답변을 확정할 수 없습니다."), steps=max_steps)


__all__ = [
    "DEFAULT_MAX_ORCHESTRATOR_STEPS",
    "DEFAULT_MAX_VERIFICATION_RETRIES",
    "ORCHESTRATOR_SYSTEM_PROMPT",
    "TOOL_TIERS",
    "WRITE_INTENT_RE",
    "AgentTurnDecision",
    "OrchestratorRunResult",
    "QnARequestContext",
    "ToolExecutionResult",
    "ToolHandler",
    "ToolStatus",
    "ToolTier",
    "run_qna_orchestrator",
]
