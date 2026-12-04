"""4.6.6(CELL-191) QnA 단일 Agent 오케스트레이터 & DEFERRED_DEPENDENCY 상태 머신 (`qna/orchestrator.py`).

핵심 규칙(`AGENTS.md` 2·4장, `06_4.6.6_qna_orchestration_verifier.md` §1~§2):
- 모든 LLM 호출은 공용 `LLMClient.call_structured` 단일 진입점으로만 나간다(하드 캡·비용 상한·Mock DI 준수).
- 무한 루프(`while True`) 금지: 모든 스텝과 검증 재생성은 명시 상한(`max_steps`, `max_verification_retries`)으로 제한한다.
- 쓰기 요청·권한 위반·미승인 정책 위반·필수 슬롯 누락은 LLM·도구 호출 0회로 즉시 `REFUSE`/`CLARIFY` 반환(Fail-Closed).
- Tier-1 수치 확정(`numeric_locked=True`) 전 Tier-2 정성 도구 호출 시 실행하지 않고 `DEFERRED_DEPENDENCY`를 반환한다.
- LLM 프롬프트에는 원문 `EvidenceDocument.sentences`를 절대 넣지 않고 `[AMT_nn]` 마스킹 검증을 통과한 `MaskedEvidenceItem`만 전달한다.
- 사후 검증(`verify_and_render_answer`) 실패 시 피드백 재생성 후 재실패하면 `build_fact_only_fallback`으로 Fail-Closed 종료한다.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
import json
import logging
import re
from typing import Literal

from pydantic import Field, model_validator

from contracts import ApprovalStatus, SheetType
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
    QnARequestContext,
    RefusalCode,
    RefusalPayload,
    ResponseType,
    StrictQnAModel,
    ToolExecutionResult,
    ToolHandler,
    ToolStatus,
    VerificationViolation,
    format_fact_placeholder,
)
from qna.verifier import (
    build_fact_only_fallback,
    has_unbound_numeral,
    verify_and_render_answer,
    verify_fact_half_ulp,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_ORCHESTRATOR_STEPS = 6
DEFAULT_MAX_VERIFICATION_RETRIES = 2

# 쓰기·변경·승인·삭제 요청 차단 정규식 (조회 질문 오탐 방지를 위해 명령 종결형만 매칭)
WRITE_INTENT_RE = re.compile(
    r"(?:수정|변경|업데이트|등록|추가|삭제|제거|승인|반려|확정|저장|입력|초기화)\s*"
    r"(?:해\s*(?:줘|주세요|주십시오|라)|하(?:세요|라|자))"
    r"|(?:덮어써|바꿔\s*줘|고쳐\s*줘|지워\s*줘)"
)
QUERY_YEAR_MONTH_RE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}(?:년\s*(?:0?[1-9]|1[0-2])월|[-./]\s*(?:0?[1-9]|1[0-2])(?:월|(?![\d분기억만원천%])))"
)
MASKED_TOKEN_RE = re.compile(
    r"\[AMT_\d+\]|(?<!\d)\d+(?:"
    r"(?:건|명|개월|곳)(?:당|씩|간|째|이|은|을|의|에|도|만|과|으로)?"
    r"|(?:회|차|개)(?:당|씩|간|째|가|는|를|의|에|도|만|와|로)?"
    r")(?![가-힣])"
)
# 하위 호환 별칭 (PR #486 이전 내부 이름 유지)
_MASKED_TOKEN_RE = MASKED_TOKEN_RE

_STATUS_SEVERITY: dict[ApprovalStatus, int] = {
    ApprovalStatus.APPROVED: 0,
    ApprovalStatus.UNAPPROVED: 1,
    ApprovalStatus.REJECTED: 2,
}

# qna/tools.py와 합의한 도구별 인자 스펙(tool_args_json 키 가이드, 미승인 정책은 ctx 전용)
TOOL_ARG_SPECS: dict[str, dict[str, object]] = {
    "analyze_trend_and_baseline": {
        "tier": "TIER_1",
        "description": "지정 조직·연월·계정의 최근 N개월 추세, 전월/전년동월 대비 변동 및 권장 기준선 분석",
        "required": ["org_ids", "year_month"],
        "optional": ["account_codes", "window_months", "version_id"],
    },
    "calc_top_n_variance": {
        "tier": "TIER_1",
        "description": "지정 조직·연월의 갭 절대액 상위 N개 계정·기여 비중·영업이익 갭 계산",
        "required": ["org_ids", "year_month"],
        "optional": ["top_n", "sheet_type", "version_id"],
    },
    "get_pnl_version_data": {
        "tier": "TIER_1",
        "description": "지정 조직·연월·계정·시트·버전의 손익 실적·계획·갭·증감률 원장 수치 조회",
        "required": ["org_ids", "year_month"],
        "optional": ["account_codes", "sheet_type", "version_id"],
    },
    "reconcile_explanation_and_classify": {
        "tier": "TIER_2",
        "description": "특정 조직·계정·연월 소명 문서의 금액 정합성(R' 대사) 및 일회성/구조적 성격 검증(Tier-1 이후 호출)",
        "required": ["org_id", "account_code", "year_month"],
        "optional": ["doc_id"],
    },
    "search_explanations_and_issues": {
        "tier": "TIER_2",
        "description": "소명 문서 및 과거 반복 이슈 시맨틱 검색으로 마스킹된 근거 문장(REF-nn) 조회(Tier-1 이후 호출)",
        "required": ["query_text", "org_ids", "year_month_from", "year_month_to"],
        "optional": ["account_codes", "top_k"],
    },
}

TIER_1_TOOLS = frozenset(n for n, s in TOOL_ARG_SPECS.items() if s["tier"] == "TIER_1")
ALLOWED_SHEET_TYPES: tuple[str, ...] = tuple(st.value for st in SheetType)
_NON_MONETARY_DIAG_ARGS: tuple[str, ...] = (
    "org_ids", "org_id", "account_codes", "account_code", "sheet_type",
    "version_id", "year_month", "year_month_from", "year_month_to",
)
TOOL_ALLOWED_ARGS: dict[str, frozenset[str]] = {
    name: frozenset((*spec["required"], *spec["optional"]))  # type: ignore[misc]
    for name, spec in TOOL_ARG_SPECS.items()
}

ORCHESTRATOR_SYSTEM_PROMPT = """
조회·분석 전용 FP&A QnA 단일 에이전트다.
1. 도구 인자·대응표: `tool_args_json`은 JSON 객체 문자열로 전달한다. `org_ids`·`account_codes`는 문자열 배열(`list[str]`), `year_month`는 단일 문자열(`"YYYY-MM"`, 배열 금지), `sheet_type`은 `[CONTEXT]`의 `sheet_types` 값만 사용한다. 조직 ID·계정 코드·버전 ID는 `[CONTEXT]`의 대응표(`org_names`, `account_names`, `versions`)를 그대로 쓰고 추측하지 않는다(특정 계정이 없으면 `account_codes` 생략).
2. 2단계 조회: 수치 확정(Tier-1) 전에 정성 RAG(Tier-2)를 호출하지 않는다. 원인·소명·반복 이슈 질문은 Tier-1 후 `search_explanations_and_issues`, 소명 정합성·대사·일회성/구조적 검증 질문은 Tier-1 후 `reconcile_explanation_and_classify`를 반드시 호출한다.
3. 비승인·버전 비교: `include_unapproved=True`이면 버전 비교뿐 아니라 미승인·반려 조회·검증 시에도 동일 조직·계정·기간의 기준 버전(`version`)을 Tier-1에서 함께 조회한다(비교·대상 버전은 `version_id` 명시; `[CONTEXT]`의 `versions`에 `-pending` 등 미승인 버전이 있고 검토 대기 조직의 승인본이 없으면 해당 미승인 버전을 `version_id`로 지정해 Tier-1 조회한다). 조회된 사실·근거에 `UNAPPROVED`가 있으면 `summary_template`에 `[미승인]`, `REJECTED`가 있으면 `[반려]`를 반드시 표기한다. 해당 상태가 실제로 포함되지 않았으면(승인본만 조회) 두 라벨은 물론 "해당 없음" 같은 확인 문구도 출력하지 않는다. `answer_draft.base_version_id`는 항상 `[CONTEXT]`의 `version`과 일치시킨다.
4. 수치·암산 방지 및 findings 규칙: 최종 답변 초안의 모든 수치는 `[FACTS]` 자리표시자(`⟨F_xxxx⟩`)만 쓰고 원문 숫자·비율·배수·추정 암산 수치를 절대 직접 쓰지 않는다. `[MASKED_EVIDENCE]`가 비어 있으면 `findings`는 빈 배열(`[]`)로 두고 `summary_template`만 쓴다. `findings`를 쓸 때는 각 항목을 `citations`에 실제로 넣은 `REF-nn`에 1개 이상 연결한다. 초안은 간결하게 작성한다(`evidence_notes` 1~2줄, 모든 Fact 나열 금지).
5. 모호성 되묻기(`CLARIFY`, 도구 호출 0회) 슬롯 선택 기준:
   - 단순 비교('비교해줘'/'대비')인데 비교 기준(계획/전월/전년동월)이 없으면 `baseline_type`. 단, 비교 대상(조직 2개 이상·버전·기간)이 질문에 명시되면 `baseline_type`을 되묻지 않으며, 추세·흐름·권장 기준선 조회는 `analyze_trend_and_baseline`으로 바로 조회한다.
   - '그 비용'/'그 항목'처럼 특정 항목을 모호하게 지칭해 계정을 특정할 수 없으면 `account_code` (전체 손익·상위 갭 요약 제외).
   - 버전 비교 요청인데 비교 대상 버전이 명시되지 않았으면 `target_version`.
   - `[CONTEXT]`에 `include_unapproved=True`로 이미 허용된 미승인·반려 검증 요청은 되묻지 말고 바로 조회한다.
   - 되묻기 `question` 본문에는 계정 목록을 나열하지 않는다(선택지는 `suggested_options`에만 둔다).
6. 인용·금지표기: `[MASKED_EVIDENCE]`에 문장이 있는 근거(`REF-nn`)를 `citations`에 `ref_alias`·`sentence_idx`(0부터)로 선택하고 관련 `findings.citation_refs`에 연결한다(문장이 빈 근거에는 `sentence_idx` 지정 금지). 금지 용어('KPI', '매출 총이익')와 P1 슬롯 표기(`[[...]]`)는 절대 쓰지 않는다.
""".strip()


class AgentTurnDecision(StrictQnAModel):
    """단일 에이전트 1턴 Structured Output 결정(OpenAI Strict 호환: dict[str, Any] 미사용)."""

    action: Literal["CALL_TOOL", "FINAL_ANSWER", "CLARIFY"]
    tool_name: str | None = None
    tool_args_json: str = "{}"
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
    last_verification_violations: tuple[str, ...] = ()
    tool_outcomes: tuple[str, ...] = ()
    tool_arg_summaries: tuple[str, ...] = ()
    llm_error: str | None = None


@dataclass
class _OrchestratorState:
    numeric_locked: bool = False
    facts: dict[str, LedgerFact] = field(default_factory=dict)
    evidence_by_ref: dict[str, EvidenceDocument] = field(default_factory=dict)
    evidence_ref_by_doc_id: dict[str, str] = field(default_factory=dict)
    masked_by_ref: dict[str, MaskedEvidenceItem] = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    tool_arg_summaries: list[str] = field(default_factory=list)
    executed_tool_calls: set[tuple[str, str]] = field(default_factory=set)
    deferred_count: int = 0
    reason_search_nudged: bool = False
    verification_retries: int = 0
    saw_no_data: bool = False
    last_verification_violations: list[str] = field(default_factory=list)
    llm_error: str | None = None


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
    if set(ctx.requested_org_ids) - ctx.allowed_org_ids:
        return _refuse(RefusalCode.PERMISSION_DENIED, "조회 권한이 없는 조직이 포함되어 요청을 거절합니다.")
    if ctx.include_unapproved:
        if not ctx.can_view_unapproved or not (ctx.include_unapproved_reason and ctx.include_unapproved_reason.strip()):
            return _refuse(RefusalCode.UNAPPROVED_ACCESS_DENIED, "미승인·반려 자료 조회 권한 또는 사유가 없어 승인본만 조회할 수 있습니다.")
    if not ctx.requested_year_months and not QUERY_YEAR_MONTH_RE.search(ctx.user_query):
        return FinalQnAResponse(
            response_type=ResponseType.CLARIFY,
            clarification=ClarificationPayload(
                missing_slots=(ClarificationSlot.YEAR_MONTH,),
                question="정확한 조회를 위해 기준 연월(예: 2026-09)을 지정해 주세요.",
            ),
        )
    if not ctx.requested_org_ids and len(ctx.allowed_org_ids) > 1:
        return FinalQnAResponse(
            response_type=ResponseType.CLARIFY,
            clarification=ClarificationPayload(
                missing_slots=(ClarificationSlot.ORG_ID,),
                question="정확한 조회를 위해 대상 조직을 지정해 주세요.",
            ),
        )
    return None


def _format_context_line(
    ctx: QnARequestContext,
    state: _OrchestratorState,
    catalog: Mapping[str, object] | None,
) -> str:
    payload: dict[str, object] = {
        "requested_orgs": sorted(ctx.requested_org_ids),
        "allowed_orgs": sorted(ctx.allowed_org_ids),
        "months": list(ctx.requested_year_months),
        "version": ctx.base_version_id,
        "include_unapproved": ctx.include_unapproved,
        "numeric_locked": state.numeric_locked,
        "sheet_types": list(ALLOWED_SHEET_TYPES),
    }
    if catalog:
        raw_orgs = catalog.get("org_names")
        if isinstance(raw_orgs, Mapping):
            payload["org_names"] = {str(k): str(v) for k, v in sorted(raw_orgs.items()) if str(k) in ctx.allowed_org_ids}
        raw_accs = catalog.get("account_names")
        if isinstance(raw_accs, Mapping):
            payload["account_names"] = {str(k): str(v) for k, v in sorted(raw_accs.items())}
        raw_vers = catalog.get("versions")
        if isinstance(raw_vers, (list, tuple)):
            payload["versions"] = [str(v) for v in raw_vers] if ctx.include_unapproved else [ctx.base_version_id]
    return "[CONTEXT] " + json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _build_turn_prompt(
    ctx: QnARequestContext,
    tool_names: Collection[str],
    state: _OrchestratorState,
    *,
    catalog: Mapping[str, object] | None = None,
) -> str:
    tool_catalog = [
        {"name": name, **TOOL_ARG_SPECS.get(name, {"tier": "TIER_1" if name in TIER_1_TOOLS else "TIER_2"})}
        for name in sorted(tool_names)
    ]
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
        _format_context_line(ctx, state, catalog),
        "[FACTS]\n" + json.dumps(fact_catalog, ensure_ascii=False, sort_keys=True),
        "[MASKED_EVIDENCE]\n" + json.dumps(masked_catalog, ensure_ascii=False, sort_keys=True),
        "[TRACE]\n" + ("\n".join(state.trace) if state.trace else "(none)"),
    ]
    return "\n\n".join(sections)


def _is_permitted(org_id: str, status: ApprovalStatus, ctx: QnARequestContext) -> bool:
    return org_id in ctx.allowed_org_ids and (ctx.include_unapproved or status is ApprovalStatus.APPROVED)


def _is_safely_masked(item: MaskedEvidenceItem) -> bool:
    return all(not has_unbound_numeral(sentence, MASKED_TOKEN_RE) for sentence in item.masked_sentences)


def _more_conservative_status(left: ApprovalStatus, right: ApprovalStatus) -> ApprovalStatus:
    return left if _STATUS_SEVERITY[left] >= _STATUS_SEVERITY[right] else right


def _merge_new_evidence(
    state: _OrchestratorState,
    doc: EvidenceDocument,
    incoming_masked: MaskedEvidenceItem | None,
    ctx: QnARequestContext,
) -> None:
    if doc.ref_alias in state.evidence_by_ref:
        logger.warning("QnA duplicate ref_alias ignored: ref_alias=%s", doc.ref_alias)
        return
    state.evidence_by_ref[doc.ref_alias] = doc
    state.evidence_ref_by_doc_id[doc.doc_id] = doc.ref_alias
    if incoming_masked is None or not _is_permitted(incoming_masked.org_id, incoming_masked.approval_status, ctx):
        return
    if not _is_safely_masked(incoming_masked):
        logger.warning("QnA masked evidence dropped due to unmasked numeral: ref_alias=%s", incoming_masked.ref_alias)
        return
    state.masked_by_ref[doc.ref_alias] = incoming_masked


def _merge_existing_evidence(
    state: _OrchestratorState,
    existing_ref: str,
    doc: EvidenceDocument,
    incoming_masked: MaskedEvidenceItem | None,
    ctx: QnARequestContext,
) -> None:
    existing_doc = state.evidence_by_ref[existing_ref]
    if existing_doc.org_id != doc.org_id:
        return
    merged_status = _more_conservative_status(existing_doc.approval_status, doc.approval_status)
    existing_masked = state.masked_by_ref.get(existing_ref)
    if merged_status is not existing_doc.approval_status:
        state.evidence_by_ref[existing_ref] = existing_doc.model_copy(update={"approval_status": merged_status})
        existing_doc = state.evidence_by_ref[existing_ref]
        if existing_masked is not None:
            state.masked_by_ref[existing_ref] = existing_masked.model_copy(update={"approval_status": merged_status})
            existing_masked = state.masked_by_ref[existing_ref]
    if incoming_masked is None or not _is_permitted(incoming_masked.org_id, incoming_masked.approval_status, ctx):
        return
    if not _is_safely_masked(incoming_masked):
        logger.warning("QnA masked evidence dropped due to unmasked numeral: ref_alias=%s", incoming_masked.ref_alias)
        return
    if len(incoming_masked.masked_sentences) != len(doc.sentences):
        return
    existing_set = set(existing_doc.sentences)
    new_indices = [idx for idx, sentence in enumerate(doc.sentences) if sentence not in existing_set]
    if not new_indices:
        return
    new_raw = tuple(doc.sentences[idx] for idx in new_indices)
    new_masked = tuple(incoming_masked.masked_sentences[idx] for idx in new_indices)
    if existing_masked is not None:
        state.evidence_by_ref[existing_ref] = existing_doc.model_copy(
            update={"sentences": existing_doc.sentences + new_raw}
        )
        state.masked_by_ref[existing_ref] = existing_masked.model_copy(
            update={"masked_sentences": existing_masked.masked_sentences + new_masked}
        )
    elif not existing_doc.sentences:
        state.evidence_by_ref[existing_ref] = existing_doc.model_copy(
            update={"sentences": new_raw}
        )
        state.masked_by_ref[existing_ref] = incoming_masked.model_copy(
            update={"ref_alias": existing_ref, "masked_sentences": new_masked, "approval_status": merged_status}
        )


def _merge_tool_output(
    state: _OrchestratorState,
    is_tier1: bool,
    result: ToolExecutionResult,
    ctx: QnARequestContext,
) -> None:
    added_facts = 0
    for fact in result.facts:
        if not _is_permitted(fact.provenance.org_id, fact.provenance.approval_status, ctx):
            continue
        if verify_fact_half_ulp(fact) is not None:
            logger.warning("QnA fact dropped due to Half-ULP mismatch: fact_id=%s", fact.fact_id)
            continue
        if fact.fact_id not in state.facts:
            state.facts[fact.fact_id] = fact
            added_facts += 1
    masked_by_incoming_ref = {item.ref_alias: item for item in result.masked_evidence}
    for doc in result.evidence_docs:
        if not _is_permitted(doc.org_id, doc.approval_status, ctx):
            continue
        incoming_masked = masked_by_incoming_ref.get(doc.ref_alias)
        existing_ref = state.evidence_ref_by_doc_id.get(doc.doc_id)
        if existing_ref is None:
            _merge_new_evidence(state, doc, incoming_masked, ctx)
        else:
            _merge_existing_evidence(state, existing_ref, doc, incoming_masked, ctx)
    if is_tier1:
        if added_facts > 0:
            state.numeric_locked = True
        else:  # 권한·미승인·Half-ULP로 모두 걸러진 경우도 수치 없음으로 본다
            state.saw_no_data = True


def _parse_tool_args(raw_json: str) -> dict[str, object] | None:
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _summarize_tool_args(tool_name: str, parsed_args: Mapping[str, object]) -> str:
    items = [f"{k}={parsed_args[k]!r}" for k in _NON_MONETARY_DIAG_ARGS if k in parsed_args]
    return f"{tool_name}({','.join(items)})"


def _record_duplicate_call(state: _OrchestratorState, tool_name: str) -> None:
    state.trace.append(json.dumps({
        "status": "DUPLICATE_TOOL_CALL", "tool": tool_name, "facts": 0, "evidence": 0,
        "message": "중복 호출: 이미 동일한 도구·인자로 조회했습니다. 재호출하지 말고 확보된 결과로 답변하거나 CLARIFY를 반환하세요.",
    }, ensure_ascii=False))


# 원인·사유 질문인데 Tier-2 없이 최종 답을 내면 한 번 돌려보낸다(시스템 프롬프트 2번을 코드로 보강).
# 12/4 RAG 끝까지 확인에서 같은 원인 질문 4번 중 3번이 수치 조회 뒤 검색 없이 "근거 없음"으로 끝났다.
# '사유 없이'처럼 원인이 아닌 '사유'는 제외한다. 검증 표현이 있으면 reconcile로 안내한다.
CAUSE_QUERY_RE = re.compile(r"원인|이유|사유(?!\s*(없|미기재))|소명|왜|배경|때문")
VERIFY_QUERY_RE = re.compile(r"검증|정합|대사|일회성|구조적")
REASON_SEARCH_MIN_REMAINING_STEPS = 2   # 검색 → 최종 답. 이보다 적으면 돌려보내도 폴백으로 끝난다


def _reason_tool_to_nudge(
    ctx: QnARequestContext, tools: Collection[str], state: _OrchestratorState, remaining_steps: int,
) -> str | None:
    """돌려보내며 부를 Tier-2 도구 이름, 돌려보내지 않으면 None."""
    if (state.reason_search_nudged or not state.numeric_locked or ctx.include_unapproved
            or remaining_steps < REASON_SEARCH_MIN_REMAINING_STEPS
            or any(name not in TIER_1_TOOLS for name in state.tool_calls)
            or not CAUSE_QUERY_RE.search(ctx.user_query)):
        return None
    tool = ("reconcile_explanation_and_classify" if VERIFY_QUERY_RE.search(ctx.user_query)
            else "search_explanations_and_issues")
    return tool if tool in tools else None


def _nudge_reason_search(
    ctx: QnARequestContext, tools: Collection[str], state: _OrchestratorState, remaining_steps: int,
) -> bool:
    """돌려보내야 하면 안내를 trace에 남기고 True."""
    tool_name = _reason_tool_to_nudge(ctx, tools, state, remaining_steps)
    if tool_name is None:
        return False
    state.reason_search_nudged = True
    state.trace.append(json.dumps({
        "status": "REASON_SEARCH_REQUIRED", "tool": tool_name,
        "message": (f"원인·사유를 묻는 질문인데 소명 근거를 조회하지 않았습니다. 최종 답 전에 `{tool_name}`를 한 번 호출하세요"
                    "(확정된 수치는 그대로 씁니다). 조회해도 근거가 없으면 그대로 답하세요."),
    }, ensure_ascii=False))
    return True


def _record_deferred_call(state: _OrchestratorState, tool_name: str) -> None:
    # 안내 없이 상태만 남기면 모델이 같은 Tier-2를 반복해 최대 단계를 소진한다(12/4 소명 검색 시험에서 확인)
    state.deferred_count += 1
    if state.saw_no_data:
        message = "Tier-1 조회 결과 수치가 없어 실행하지 않았습니다. 같은 조회를 반복하지 말고 조건을 바꿔 다시 조회하거나 CLARIFY를 반환하세요."
    else:
        message = (f"수치 확정 전이라 실행하지 않았습니다. 먼저 Tier-1 도구({', '.join(sorted(TIER_1_TOOLS))})로 "
                   "조직·연월 수치를 조회한 뒤 다시 호출하세요(계정은 선택).")
    state.trace.append(json.dumps(
        {"status": ToolStatus.DEFERRED_DEPENDENCY.value, "tool": tool_name, "message": message}, ensure_ascii=False,
    ))


def _record_tool_trace(state: _OrchestratorState, tool_name: str, res: ToolExecutionResult) -> None:
    entry: dict[str, object] = {
        "status": res.status.value, "tool": tool_name, "facts": len(res.facts),
        "evidence": len(res.evidence_docs), "error_code": res.error_code,
    }
    if res.error_code == "INVALID_ARGUMENTS" and res.message:
        entry["message"] = res.message
    state.trace.append(json.dumps(entry, ensure_ascii=False))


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
    is_tier1 = tool_name in TIER_1_TOOLS
    if not is_tier1 and not state.numeric_locked:
        _record_deferred_call(state, tool_name)
        return None
    parsed_args = _parse_tool_args(decision.tool_args_json)
    if parsed_args is None:
        state.trace.append(json.dumps({"status": "TOOL_TIMEOUT_OR_ERROR", "tool": tool_name, "error": "INVALID_TOOL_ARGS_JSON"}, ensure_ascii=False))
        return None
    # 허용 스펙(required+optional) 외 LLM 인자는 모두 제거한다(미승인·권한 정책은 ctx 전용)
    allowed_keys = TOOL_ALLOWED_ARGS.get(tool_name, frozenset())
    parsed_args = {k: v for k, v in parsed_args.items() if k in allowed_keys}
    call_key = (tool_name, json.dumps(parsed_args, ensure_ascii=False, sort_keys=True))
    if call_key in state.executed_tool_calls:
        _record_duplicate_call(state, tool_name)
        return None
    state.tool_calls.append(tool_name)
    state.tool_arg_summaries.append(_summarize_tool_args(tool_name, parsed_args))
    try:
        res = handler(parsed_args, ctx)
    except LLMBudgetExceeded:
        raise
    except Exception:
        logger.exception("QnA tool execution failed: tool=%s", tool_name)
        state.trace.append(json.dumps({"status": ToolStatus.TOOL_TIMEOUT_OR_ERROR.value, "tool": tool_name}, ensure_ascii=False))
        return None
    state.executed_tool_calls.add(call_key)
    refusal = _tool_error_refusal(tool_name, res)
    if refusal is not None:
        return refusal
    if res.status is ToolStatus.NO_DATA_FOUND:
        state.saw_no_data = True
    if res.status is ToolStatus.OK:
        _merge_tool_output(state, is_tier1, res, ctx)
    _record_tool_trace(state, tool_name, res)
    return None


def _tool_error_refusal(tool_name: str, res: ToolExecutionResult) -> FinalQnAResponse | None:
    if res.status is ToolStatus.PERMISSION_DENIED:
        return _refuse(RefusalCode.PERMISSION_DENIED, "조회 권한이 없는 조직입니다.")
    if res.status is ToolStatus.UNAPPROVED_ACCESS_DENIED:
        return _refuse(RefusalCode.UNAPPROVED_ACCESS_DENIED, "미승인 자료 접근이 거부되었습니다.")
    if res.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR and tool_name == "reconcile_explanation_and_classify":
        return _refuse(RefusalCode.TOOL_TIMEOUT_OR_ERROR, "소명 검증 도구 실행 오류로 검증하지 못했습니다.")
    return None


def _format_violation_feedback(violations: tuple[VerificationViolation, ...]) -> str:
    return "VERIFICATION_FAILED: " + " | ".join(f"[{v.code.value}] {v.field}: {v.detail}" for v in violations)


def _fallback_from_state(ctx: QnARequestContext, state: _OrchestratorState) -> FinalQnAResponse:
    ledger = FactLedger(facts=tuple(state.facts.values()))
    store = EvidenceStore(documents=tuple(state.evidence_by_ref.values()))
    return build_fact_only_fallback(
        ledger, store, base_version_id=ctx.base_version_id,
        allowed_org_ids=ctx.allowed_org_ids, include_unapproved=ctx.include_unapproved,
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
        state.last_verification_violations.clear()
        return FinalQnAResponse(response_type=ResponseType.ANSWER, answer=verified.rendered_answer), False
    state.last_verification_violations = [f"{v.code.value}:{v.field}" for v in verified.violations]
    if state.verification_retries < max_verification_retries:
        state.verification_retries += 1
        state.trace.append(_format_violation_feedback(verified.violations))
        return None, False
    return _fallback_from_state(ctx, state), True


def _extract_tool_outcomes(trace: list[str]) -> tuple[str, ...]:
    outcomes: list[str] = []
    for line in trace:
        if not line.startswith("{"):
            continue
        item = json.loads(line)
        tool = str(item.get("tool", ""))
        status = str(item.get("status", ""))
        facts = int(item.get("facts", 0))
        evidence = int(item.get("evidence", 0))
        err = item.get("error") or item.get("error_code")
        outcomes.append(f"{tool}:{status}:{facts}:{evidence}:{err}" if err else f"{tool}:{status}:{facts}:{evidence}")
    return tuple(outcomes)


def _finish(state: _OrchestratorState, response: FinalQnAResponse, steps: int, *, used_fallback: bool = False) -> OrchestratorRunResult:
    return OrchestratorRunResult(
        response=response, steps_used=steps, deferred_dependency_count=state.deferred_count,
        verification_retries=state.verification_retries, tool_calls=tuple(state.tool_calls),
        used_fallback=used_fallback, last_verification_violations=tuple(state.last_verification_violations),
        tool_outcomes=_extract_tool_outcomes(state.trace), tool_arg_summaries=tuple(state.tool_arg_summaries),
        llm_error=state.llm_error,
    )


def run_qna_orchestrator(
    ctx: QnARequestContext,
    llm_client: LLMClient,
    tools: Mapping[str, ToolHandler],
    *,
    max_steps: int = DEFAULT_MAX_ORCHESTRATOR_STEPS,
    max_verification_retries: int = DEFAULT_MAX_VERIFICATION_RETRIES,
    catalog: Mapping[str, object] | None = None,
) -> OrchestratorRunResult:
    """단일 Agent QnA 오케스트레이터 실행(사전 가드 → Tier-1/Tier-2 라우팅 → 사후 검증·Fallback)."""
    if max_steps < 1 or max_verification_retries < 0:
        raise ValueError("max_steps>=1, max_verification_retries>=0 이어야 합니다")
    state = _OrchestratorState()
    preflight = _run_preflight_checks(ctx)
    if preflight is not None:
        return _finish(state, preflight, steps=0)

    for step in range(1, max_steps + 1):
        prompt = _build_turn_prompt(ctx, tools.keys(), state, catalog=catalog)
        try:
            decision = llm_client.call_structured(prompt, AgentTurnDecision, system_prompt=ORCHESTRATOR_SYSTEM_PROMPT)
        except LLMBudgetExceeded:
            raise
        except Exception as exc:
            state.llm_error = type(exc).__name__
            logger.exception("QnA LLM step failed: step=%d", step)
            if state.facts:
                return _finish(state, _fallback_from_state(ctx, state), steps=step, used_fallback=True)
            return _finish(state, _refuse(RefusalCode.TOOL_TIMEOUT_OR_ERROR, "LLM 호출 상한 초과 또는 일시 오류가 발생했습니다."), steps=step)

        if decision.action == "CLARIFY":
            return _finish(state, FinalQnAResponse(response_type=ResponseType.CLARIFY, clarification=decision.clarification), steps=step)
        if decision.action == "CALL_TOOL":
            early = _handle_tool_call(decision, ctx, tools, state)
            if early is not None:
                return _finish(state, early, steps=step)
            continue
        assert decision.answer_draft is not None
        if _nudge_reason_search(ctx, tools.keys(), state, remaining_steps=max_steps - step):
            continue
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
    "MASKED_TOKEN_RE",
    "ORCHESTRATOR_SYSTEM_PROMPT",
    "TIER_1_TOOLS",
    "TOOL_ARG_SPECS",
    "WRITE_INTENT_RE",
    "AgentTurnDecision",
    "OrchestratorRunResult",
    "run_qna_orchestrator",
]
