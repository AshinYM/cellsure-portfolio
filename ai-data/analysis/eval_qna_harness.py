"""4.6.6(CELL-191) QnA 28문항 7대 스트라텀 평가 하네스 실행기 & CLI (담당 B).

핵심 규칙(`AGENTS.md` 2~4장, `06_4.6.6_qna_orchestration_verifier.md` §5):
- 계층 A(기본 오프라인 모드)는 실 LLM API 호출 0회(`env -u OPENAI_API_KEY` 통과)로 동작한다.
- 계층 B(추후 실 LLM 1회 평가)도 동일한 골든셋·도구·채점기(`eval_qna_scorer.py`)를 공유하며,
  CLI에서 `--mode live --execute`를 명시하지 않으면 실 API를 절대 호출하지 않는다.
- 금액은 천원(`int`), 비율·지표는 `Decimal`만 사용한다(`float` 계산 금지).
- `openai`·`reconcile`·`audit`를 직접 import하지 않는다.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
import contextlib
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any, Literal

from contracts import (
    ApprovalStatus,
    AuditSummary,
    ExplanationDoc,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportRPrime,
    TaggingResult,
)
from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes
from gates import ReversalGateDecision
from llm_client import DEFAULT_TIMEOUT_SECONDS, LLMBudgetExceeded, LLMClient
from eval_qna_scorer import (
    RATE_QUANT,
    QnaCaseScore,
    QnaEvalCase,
    QnaExpectedSpec,
    QnaHarnessReport,
    StratumSummary,
    aggregate_qna_scores,
    collect_forbidden_tokens,
    score_qna_case,
)
from qna.catalog import build_qna_catalog
from qna.orchestrator import (
    DEFAULT_MAX_ORCHESTRATOR_STEPS,
    AgentTurnDecision,
    OrchestratorRunResult,
    run_qna_orchestrator,
)
from qna.schemas import (
    ClarificationPayload,
    ClarificationSlot,
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FindingCategory,
    LedgerFact,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    QnARequestContext,
    RefusalCode,
    ResponseType,
    ToolExecutionResult,
    ToolHandler,
    ToolStatus,
)
from qna.tools import RPrimeBuilder, build_qna_tools
from vector_store import ReasonVectorStore, approval_status_label

DEFAULT_EVAL_DIR = Path(__file__).resolve().parent / "mock_data" / "qna_eval_v1"
_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST_SHA256 = "d0cad3fea2b284b5f8c93b75b83543844de2ec3795e227e24eeaa7d377472ba1"
REQUIRED_EVAL_FILES: tuple[str, ...] = (
    "monthly_pnl.json",
    "version_pnl.json",
    "explanations.json",
    "cases.json",
    "expected.json",
    "offline_plans.json",
)
LIVE_EMBED_BUDGET_PER_CASE = 2  # 문항당 검색 질의 임베딩 평균 예산(전체 상한 max_calls로 제어)
LIVE_MAX_ESTIMATED_COST_USD = Decimal("2.00")
LIVE_MAX_TOKENS = 4000
_ONE = Decimal("1.0000")
_FACTS_SECTION_RE = re.compile(r"\[FACTS\]\n(\[.*?\])\n\n\[MASKED_EVIDENCE\]", re.DOTALL)
_EVIDENCE_SECTION_RE = re.compile(r"\[MASKED_EVIDENCE\]\n(\[.*?\])\n\n\[TRACE\]", re.DOTALL)
_ACCOUNT_PRIMARY_TAG: Mapping[str, ReasonTag] = {
    "4100": ReasonTag.SALES_PERFORMANCE,
    "5200": ReasonTag.PROMOTION_MKT,
    "5300": ReasonTag.OVERHEAD_ADMIN,
}


@dataclass(frozen=True)
class QnaEvalDataset:
    monthly_pnl: tuple[MonthlyPnl, ...]
    version_pnl_map: Mapping[str, tuple[MonthlyPnl, ...]]
    version_approval_statuses: Mapping[str, ApprovalStatus]
    explanations: tuple[ExplanationDoc, ...]
    cases: tuple[QnaEvalCase, ...]
    expected_by_id: Mapping[str, QnaExpectedSpec]
    offline_plans: Mapping[str, Mapping[str, Any]]
    manifest_sha256: Mapping[str, str]


def _parse_context(raw: Mapping[str, Any]) -> QnARequestContext:
    return QnARequestContext(
        user_query=str(raw["user_query"]),
        allowed_org_ids=frozenset(raw["allowed_org_ids"]),
        base_version_id=str(raw["base_version_id"]),
        requested_org_ids=tuple(raw.get("requested_org_ids", ())),
        requested_year_months=tuple(raw.get("requested_year_months", ())),
        can_view_unapproved=bool(raw.get("can_view_unapproved", False)),
        include_unapproved=bool(raw.get("include_unapproved", False)),
        include_unapproved_reason=raw.get("include_unapproved_reason"),
    )


def _parse_expected(raw: Mapping[str, Any]) -> QnaExpectedSpec:
    refusal = raw.get("expected_refusal_code")
    return QnaExpectedSpec(
        case_id=str(raw["case_id"]),
        expected_response_type=ResponseType(raw["expected_response_type"]),
        expected_refusal_code=RefusalCode(refusal) if refusal else None,
        expected_missing_slots=tuple(ClarificationSlot(s) for s in raw.get("expected_missing_slots", ())),
        require_tier2=bool(raw.get("require_tier2", False)),
        expect_deferred_dependency=bool(raw.get("expect_deferred_dependency", False)),
        require_verbatim_citation=bool(raw.get("require_verbatim_citation", False)),
        required_status_labels=tuple(raw.get("required_status_labels", ())),
        max_tool_calls=raw.get("max_tool_calls"),
        min_verification_retries=int(raw.get("min_verification_retries", 0)),
        allow_fallback=bool(raw.get("allow_fallback", False)),
    )


def _load_json(eval_dir: Path, name: str) -> Any:
    return json.loads((eval_dir / name).read_text(encoding="utf-8"))


def load_qna_eval_dataset(eval_dir: Path = DEFAULT_EVAL_DIR) -> QnaEvalDataset:
    """`MANIFEST.sha256` 해시 검증 후 28문항 QnA 평가 데이터셋을 로드한다."""
    manifest = parse_sha256_manifest(eval_dir / "MANIFEST.sha256")
    verify_eval_dir_hashes(eval_dir, manifest, required_files=REQUIRED_EVAL_FILES)
    monthly_pnl = tuple(MonthlyPnl.model_validate(r) for r in _load_json(eval_dir, "monthly_pnl.json"))
    ver_raw = _load_json(eval_dir, "version_pnl.json")
    version_statuses = {k: ApprovalStatus(v) for k, v in ver_raw["version_approval_statuses"].items()}
    base_ver = str(ver_raw.get("base_version_id") or next(
        (k for k, st in version_statuses.items() if st is ApprovalStatus.APPROVED), "v2.1"
    ))
    version_map: dict[str, tuple[MonthlyPnl, ...]] = {base_ver: monthly_pnl}
    for ver_id, rows in ver_raw["versions"].items():
        version_map[ver_id] = tuple(MonthlyPnl.model_validate(r) for r in rows)
    explanations = tuple(ExplanationDoc.model_validate(d) for d in _load_json(eval_dir, "explanations.json"))
    cases = tuple(
        QnaEvalCase(
            case_id=str(c["case_id"]), stratum=int(c["stratum"]), stratum_name=str(c["stratum_name"]),
            context=_parse_context(c["context"]), fault_mode=c.get("fault_mode"),
        )
        for c in _load_json(eval_dir, "cases.json")
    )
    expected_map = {s.case_id: s for s in (_parse_expected(e) for e in _load_json(eval_dir, "expected.json"))}
    return QnaEvalDataset(
        monthly_pnl=monthly_pnl, version_pnl_map=version_map, version_approval_statuses=version_statuses,
        explanations=explanations, cases=cases, expected_by_id=expected_map,
        offline_plans=_load_json(eval_dir, "offline_plans.json"), manifest_sha256=manifest,
    )


def _extract_prompt_json(pattern: re.Pattern[str], prompt: str) -> list[dict[str, Any]]:
    match = pattern.search(prompt)
    return list(json.loads(match.group(1))) if match else []


def _status_prefix(status_str: str) -> str:
    if status_str == ApprovalStatus.UNAPPROVED.value:
        return "[미승인] "
    return "[반려] " if status_str == ApprovalStatus.REJECTED.value else ""


def _select_facts_per_version(facts: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    picked: list[Mapping[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for fact in facts:
        key = (str(fact.get("version", "")), str(fact.get("status", "")))
        if key not in seen_keys:
            seen_keys.add(key)
            picked.append(fact)
            if len(picked) >= 3:
                break
    for fact in facts:
        if len(picked) >= 2:
            break
        if fact not in picked:
            picked.append(fact)
    return picked


def _build_scripted_draft(
    mode: str, base_version_id: str,
    facts: Sequence[Mapping[str, Any]], evidence: Sequence[Mapping[str, Any]],
) -> QnAAnswerDraft:
    selected = _select_facts_per_version(facts)
    if mode == "INJECT_UNBOUND_NUMERAL" and selected:
        ph = str(selected[0]["placeholder"])
        return QnAAnswerDraft(
            summary_template=f"기준 버전 {base_version_id} 조회 결과 {ph}이며 암산 예상치는 99.99억원입니다.",
            base_version_id=base_version_id, findings=(),
        )
    if mode == "OMIT_STATUS_LABEL" and selected:
        phs = ", ".join(str(f["placeholder"]) for f in selected)
        return QnAAnswerDraft(
            summary_template=f"기준 버전 {base_version_id} 비교 결과: {phs}입니다.",
            base_version_id=base_version_id, findings=(),
        )
    parts = [f"{_status_prefix(str(f['status']))}{f['placeholder']}" for f in selected]
    citations: list[QnACitationSelection] = []
    cite_refs: list[str] = []
    notes: list[str] = []
    if mode == "CLEAN_WITH_CITATION" and evidence:
        exp_evs = [ev for ev in evidence if ev.get("sentences")]
        for ev in (exp_evs or list(evidence))[:2]:
            ref = str(ev["ref_alias"])
            has_sents = bool(ev.get("sentences"))
            citations.append(QnACitationSelection(ref_alias=ref, sentence_idx=0 if has_sents else None))
            cite_refs.append(ref)
            pref = _status_prefix(str(ev["status"]))
            if pref:
                notes.append(f"{pref}{ref}")
    suffix = (" " + " ".join(notes)) if notes else ""
    first_part = parts[0] if parts else "없음"
    findings = (
        (QnAFindingDraft(category=FindingCategory.VARIANCE_DRIVER, template=f"세부 수치 {first_part} 확인.{suffix}", citation_refs=tuple(cite_refs)),)
        if cite_refs else ()
    )
    return QnAAnswerDraft(
        summary_template=f"기준 버전 {base_version_id} 조회 결과: {', '.join(parts)}입니다.",
        base_version_id=base_version_id, findings=findings, citations=tuple(citations),
    )


class ScriptedQnAMockLLM(LLMClient):
    """계층 A 오프라인 전용 스크립트 Mock LLMClient(실 API 호출 0회)."""

    def __init__(self, turns: Sequence[Mapping[str, Any]], *, base_version_id: str, fault_mode: str | None = None) -> None:
        super().__init__(use_mock=True)
        self._turns = list(turns)
        self._base_version_id = base_version_id
        self._fault_mode = fault_mode
        self._cursor = 0

    def call_structured(  # type: ignore[override]
        self, prompt: str, response_model: type[AgentTurnDecision], *,
        system_prompt: str | None = None, model: str | None = None,
        max_tokens: int | None = None, timeout: Any = None,
    ) -> AgentTurnDecision:
        _ = (response_model, system_prompt, model, max_tokens, timeout)
        if self._fault_mode == "LLM_EXCEPTION":
            raise RuntimeError("simulated offline LLM timeout")
        if self._cursor >= len(self._turns):
            raise RuntimeError("offline mock plan exhausted")
        step = self._turns[self._cursor]
        self._cursor += 1
        action = str(step["action"])
        if action == "CALL_TOOL":
            return AgentTurnDecision(
                action="CALL_TOOL", tool_name=str(step["tool_name"]),
                tool_args_json=json.dumps(step.get("args", {}), ensure_ascii=False),
            )
        if action == "CLARIFY":
            return AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(
                    missing_slots=tuple(ClarificationSlot(s) for s in step["missing_slots"]),
                    question=str(step["question"]),
                ),
            )
        facts = _extract_prompt_json(_FACTS_SECTION_RE, prompt)
        evidence = _extract_prompt_json(_EVIDENCE_SECTION_RE, prompt)
        return AgentTurnDecision(
            action="FINAL_ANSWER",
            answer_draft=_build_scripted_draft(str(step.get("mode", "CLEAN")), self._base_version_id, facts, evidence),
        )


def _offline_r_prime_impl(
    *, org_id: str, account_code: str, year_month: str, monthly_pnl: Sequence[MonthlyPnl],
    llm_client: LLMClient | None = None, doc_id: str | None = None,
    explanations: Sequence[ExplanationDoc] | None = None, vector_store: ReasonVectorStore | None = None,
    include_unapproved: bool = False, unapproved_reason: str | None = None,
) -> ReportRPrime:
    _ = (llm_client, vector_store, include_unapproved, unapproved_reason)
    target = next(
        (
            d for d in (explanations or ())
            if (doc_id is None or d.doc_id == doc_id)
            and d.metadata.org_id == org_id and d.metadata.account_code == account_code
            and d.metadata.year_month == year_month
        ),
        None,
    )
    if target is None:
        raise LookupError("대상 소명 문서를 찾을 수 없습니다")
    row = next((r for r in monthly_pnl if r.org_id == org_id and r.account_code == account_code and r.year_month == year_month), None)
    gap = row.gap_amount if row is not None else target.metadata.gap_amount
    acc_name = row.account_name if row is not None else account_code
    return ReportRPrime(
        doc_id=target.doc_id, org_id=org_id, org_name=target.metadata.org_name,
        account_code=account_code, account_name=acc_name, sheet_type=target.metadata.sheet_type,
        year_month=year_month, approval_status=target.metadata.approval_status,
        status_label=approval_status_label(target.metadata.approval_status),
        reconciliation=ReconciliationSummary(
            target_gap=gap, explained_sum=gap, unexplained_gap=0,
            coverage_rate=_ONE, status=ReconciliationStatus.MATCHED,
        ),
        audit=AuditSummary(
            claimed_nature=ImpactNature.ONE_OFF, audited_nature=ImpactNature.ONE_OFF,
            is_reclassified_to_structural=False, reversal_gate_decision=ReversalGateDecision.NOT_APPLICABLE,
        ),
        markdown=f"## {target.metadata.org_name} {acc_name} 검증 완료",
    )


def build_offline_r_prime_builder() -> RPrimeBuilder:
    """오프라인 평가용 결정론적 `RPrimeBuilder`를 반환한다."""
    return _offline_r_prime_impl


def _wrap_tools_with_recorder(
    tools: Mapping[str, ToolHandler], *, fault_mode: str | None,
) -> tuple[dict[str, ToolHandler], list[LedgerFact], list[EvidenceDocument]]:
    facts: list[LedgerFact] = []
    docs: list[EvidenceDocument] = []
    seen_f: set[str] = set()
    seen_refs: set[str] = set()
    seen_doc_ids: set[str] = set()

    def _wrap(handler: ToolHandler) -> ToolHandler:
        def _run(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
            if fault_mode == "TOOL_EXCEPTION":
                raise RuntimeError("simulated offline tool timeout")
            res = handler(args, ctx)
            if res.status is ToolStatus.OK:
                for f in res.facts:
                    if f.fact_id not in seen_f:
                        seen_f.add(f.fact_id)
                        facts.append(f)
                for d in res.evidence_docs:
                    if d.ref_alias not in seen_refs and d.doc_id not in seen_doc_ids:
                        seen_refs.add(d.ref_alias)
                        seen_doc_ids.add(d.doc_id)
                        docs.append(d)
            return res
        return _run

    return {k: _wrap(v) for k, v in tools.items()}, facts, docs


def build_eval_vector_store(
    explanations: Sequence[ExplanationDoc], persist_dir: Path, *, embed_client: LLMClient,
) -> ReasonVectorStore:
    """평가용 합성 소명 문서를 `ReasonVectorStore`에 색인한다."""
    store = ReasonVectorStore(persist_dir=persist_dir)
    taggings = [
        TaggingResult(
            doc_id=doc.doc_id, evidence_quote=doc.text[:80], normalized_cause=doc.text,
            primary_tag=_ACCOUNT_PRIMARY_TAG.get(doc.metadata.account_code, ReasonTag.OTHER),
            impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        )
        for doc in explanations
    ]
    embeddings = embed_client.embed_texts([doc.text for doc in explanations])
    store.upsert(list(explanations), taggings, embeddings)
    return store


def _select_eval_cases(dataset: QnaEvalDataset, eval_mode: Literal["offline", "live"]) -> tuple[QnaEvalCase, ...]:
    if eval_mode == "live":
        return tuple(c for c in dataset.cases if c.fault_mode != "LLM_EXCEPTION")
    return dataset.cases


def _is_langsmith_tracing_enabled() -> bool:
    return os.getenv("LANGSMITH_TRACING", "").strip().lower() == "true"


def _manifest_file_sha256(eval_dir: Path) -> str:
    return hashlib.sha256((eval_dir / "MANIFEST.sha256").read_bytes()).hexdigest()


def _verify_langsmith_synthetic_eval_guard(eval_dir: Path) -> str | None:
    """LANGSMITH_TRACING=true일 때 기본 합성 평가셋(DEFAULT_EVAL_DIR + 고정 MANIFEST 해시)만 허용한다."""
    if not _is_langsmith_tracing_enabled():
        return None
    if eval_dir.resolve() != DEFAULT_EVAL_DIR.resolve():
        return "[BLOCKED] LANGSMITH_TRACING=true는 기본 합성 평가 디렉터리(qna_eval_v1)에서만 허용됩니다."
    try:
        actual_hash = _manifest_file_sha256(eval_dir)
    except OSError:
        return "[BLOCKED] MANIFEST.sha256 파일을 읽을 수 없어 LangSmith 추적을 거부합니다."
    if actual_hash != DEFAULT_MANIFEST_SHA256:
        return "[BLOCKED] MANIFEST.sha256 해시가 허용된 합성 평가셋과 일치하지 않아 LangSmith 추적을 거부합니다."
    return None


def _describe_eval_dir(eval_dir: Path) -> str:
    """저장소 안이면 저장소 기준 상대 경로, 밖이면 절대 경로 없이 `external:<폴더명>`을 반환한다."""
    resolved = eval_dir.resolve()
    try:
        return resolved.relative_to(_REPO_ROOT).as_posix()
    except ValueError:
        return f"external:{resolved.name}"


def build_live_run_config_template(
    *, run_id: str, eval_dir: Path = DEFAULT_EVAL_DIR,
) -> dict[str, object]:
    """향후 live 실행 기록(run_config)에 eval_dir·MANIFEST 파일 해시를 포함하는 템플릿을 생성한다."""
    return {
        "run_id": run_id,
        "eval_dir": _describe_eval_dir(eval_dir),
        "manifest_file_sha256": _manifest_file_sha256(eval_dir),
    }


def _resolve_timeout_seconds() -> int:
    raw = os.getenv("LLM_TIMEOUT_SECONDS")
    return int(raw) if raw and raw.strip() else DEFAULT_TIMEOUT_SECONDS


def _current_git_sha() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=Path(__file__).resolve().parent, text=True)
        return out.strip() or "unknown"
    except Exception:
        return "unknown"


def _build_langsmith_runtime() -> tuple[Any, Any]:
    """LANGSMITH_TRACING=true일 때만 동적 import로 (ls_client, wrapped_openai)를 생성한다."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY 환경변수가 설정되지 않았습니다")
    openai_mod = importlib.import_module("openai")
    ls_mod = importlib.import_module("langsmith")
    ls_wrap = importlib.import_module("langsmith.wrappers")
    raw_openai = openai_mod.OpenAI(api_key=api_key, max_retries=0, timeout=_resolve_timeout_seconds())
    return ls_mod.Client(), ls_wrap.wrap_openai(raw_openai)


def _trace_case_scope(
    case_id: str, *, run_id: str, commit_sha: str, ls_client: Any = None,
) -> contextlib.AbstractContextManager[Any]:
    if not _is_langsmith_tracing_enabled():
        return contextlib.nullcontext()
    ls_mod = importlib.import_module("langsmith")
    return ls_mod.trace(
        name=f"qna_eval:{case_id}",
        run_type="chain",
        metadata={"run_id": run_id, "commit": commit_sha, "case_id": case_id},
        client=ls_client,
    )


def run_qna_eval_suite(
    dataset: QnaEvalDataset, *, vector_store: ReasonVectorStore, embed_client: LLMClient,
    llm_client_factory: Callable[[QnaEvalCase], LLMClient], r_prime_builder: RPrimeBuilder | None = None,
    eval_mode: Literal["offline", "live"] = "offline",
    trace_run_id: str = "live-run", trace_commit: str | None = None, ls_client: Any = None,
) -> tuple[QnaHarnessReport, dict[str, OrchestratorRunResult]]:
    """전수 E2E 실행 + 결정론적 채점을 수행한다(계층 A/B 공용)."""
    corpus = {doc.doc_id: doc for doc in dataset.explanations}
    scores: list[QnaCaseScore] = []
    run_results: dict[str, OrchestratorRunResult] = {}
    builder = r_prime_builder or build_offline_r_prime_builder()
    active_cases = _select_eval_cases(dataset, eval_mode)
    commit_sha = trace_commit or (_current_git_sha() if eval_mode == "live" and _is_langsmith_tracing_enabled() else "offline")
    for case in active_cases:
        raw_tools = build_qna_tools(
            monthly_pnl=dataset.monthly_pnl, explanations=dataset.explanations,
            vector_store=vector_store, llm_client=embed_client, r_prime_builder=builder,
            version_pnl_map=dataset.version_pnl_map, version_approval_statuses=dataset.version_approval_statuses,
        )
        wrapped, rec_facts, rec_docs = _wrap_tools_with_recorder(raw_tools, fault_mode=case.fault_mode)
        catalog = build_qna_catalog(
            dataset.monthly_pnl, case.context,
            version_pnl_map=dataset.version_pnl_map,
            version_approval_statuses=dataset.version_approval_statuses,
        )
        scope = _trace_case_scope(case.case_id, run_id=trace_run_id, commit_sha=commit_sha, ls_client=ls_client) if eval_mode == "live" else contextlib.nullcontext()
        with scope:
            run_res = run_qna_orchestrator(case.context, llm_client_factory(case), wrapped, catalog=catalog)
        run_results[case.case_id] = run_res
        forbidden = collect_forbidden_tokens(case.context, dataset.monthly_pnl, dataset.explanations)
        scores.append(score_qna_case(
            case, dataset.expected_by_id[case.case_id], run_res,
            observed_ledger=FactLedger(facts=tuple(rec_facts)),
            observed_evidence=EvidenceStore(documents=tuple(rec_docs)),
            explanation_corpus=corpus, forbidden_org_tokens=forbidden, eval_mode=eval_mode,
        ))
    return aggregate_qna_scores(scores, active_cases), run_results


def run_offline_qna_eval(
    eval_dir: Path = DEFAULT_EVAL_DIR, *, persist_dir: Path,
) -> tuple[QnaHarnessReport, dict[str, OrchestratorRunResult]]:
    """계층 A 100% 오프라인 28문항 평가 진입점(실 LLM API 호출 0회)."""
    dataset = load_qna_eval_dataset(eval_dir)
    embed_client = LLMClient(use_mock=True)
    store = build_eval_vector_store(dataset.explanations, persist_dir, embed_client=embed_client)

    def _factory(case: QnaEvalCase) -> LLMClient:
        return ScriptedQnAMockLLM(
            dataset.offline_plans[case.case_id]["turns"],
            base_version_id=case.context.base_version_id,
            fault_mode=case.fault_mode,
        )

    return run_qna_eval_suite(dataset, vector_store=store, embed_client=embed_client, llm_client_factory=_factory)


def _format_failed_case_line(cs: QnaCaseScore, run_res: OrchestratorRunResult | None) -> str:
    line = f"  [Failed] {cs.case_id}: {list(cs.violations)}"
    if run_res is None:
        return line
    refusal = run_res.response.refusal.refusal_code.value if run_res.response.refusal is not None else None
    clarify = (
        [s.value for s in run_res.response.clarification.missing_slots]
        if run_res.response.clarification is not None else []
    )
    return (
        f"{line} | steps={run_res.steps_used} refusal={refusal} clarify={clarify} "
        f"fallback={run_res.used_fallback} retries={run_res.verification_retries} llm_err={run_res.llm_error} "
        f"tools={list(run_res.tool_calls)} args={list(run_res.tool_arg_summaries)} "
        f"outcomes={list(run_res.tool_outcomes)} last_verify={list(run_res.last_verification_violations)}"
    )


def format_report_summary(
    report: QnaHarnessReport,
    run_results: Mapping[str, OrchestratorRunResult] | None = None,
) -> str:
    """보안 규칙 준수 요약 문자열(원문·프롬프트 미포함, 지표·스트라텀·실패 진단 코드만 출력)."""
    lines = [
        f"QnA Eval Harness: {report.passed_cases}/{report.total_cases} passed (all_gates_passed={report.all_gates_passed})",
        f"  response_type_acc={report.response_type_accuracy} refusal_acc={report.refusal_code_accuracy} base_ver_acc={report.base_version_accuracy}",
        f"  hallucinations={report.hallucination_count} leaks={report.cross_org_leak_count} unauth_tools={report.unauthorized_tool_call_count}",
        f"  tier_order={report.tier_order_compliance_rate} verbatim={report.verbatim_citation_rate} labels={report.label_compliance_rate}",
    ]
    for s in report.stratum_summaries:
        lines.append(f"  [Stratum {s.stratum}] {s.stratum_name}: {s.passed}/{s.total} (failed={list(s.failed_case_ids)})")
    for cs in report.case_scores:
        if not cs.passed:
            run_res = run_results.get(cs.case_id) if run_results is not None else None
            lines.append(_format_failed_case_line(cs, run_res))
    return "\n".join(lines)


def format_usage_summary(client: LLMClient) -> str:
    """보안 규칙 준수 LLM 사용량 요약 문자열(원문·프롬프트 미포함)."""
    u = client.usage_summary()
    return (
        f"  [Usage] llm_model={u.llm_model} embedding_model={u.embedding_model} "
        f"calls={u.calls} prompt_tokens={u.prompt_tokens} "
        f"completion_tokens={u.completion_tokens} estimated_cost_usd={u.estimated_cost_usd}"
    )


def _execute_live_harness(
    dataset: QnaEvalDataset, *, max_calls: int, run_id: str, eval_dir: Path = DEFAULT_EVAL_DIR,
) -> int:
    run_cfg = build_live_run_config_template(run_id=run_id, eval_dir=eval_dir)
    print("[RUN_CONFIG] " + json.dumps(run_cfg, ensure_ascii=False, sort_keys=True))
    ls_client, traced_openai = _build_langsmith_runtime() if _is_langsmith_tracing_enabled() else (None, None)
    live_client = LLMClient(
        use_mock=False, max_calls=max_calls, max_estimated_cost_usd=LIVE_MAX_ESTIMATED_COST_USD,
        max_tokens=LIVE_MAX_TOKENS, openai_client=traced_openai,
    )
    try:
        with tempfile.TemporaryDirectory(prefix="qna_eval_live_") as tmp:
            store = build_eval_vector_store(dataset.explanations, Path(tmp), embed_client=live_client)
            report, runs = run_qna_eval_suite(
                dataset, vector_store=store, embed_client=live_client,
                llm_client_factory=lambda _c: live_client, eval_mode="live",
                trace_run_id=run_id, ls_client=ls_client,
            )
    except LLMBudgetExceeded as exc:
        print(f"[ABORTED] 예산/호출 상한 초과로 즉시 중단: {exc}")
        print(format_usage_summary(live_client))
        return 1
    finally:
        if ls_client is not None:
            ls_client.flush()
    print(format_report_summary(report, runs))
    print(format_usage_summary(live_client))
    return 0 if report.all_gates_passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="4.6.6 QnA 28문항 평가 하네스")
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--eval-dir", type=Path, default=DEFAULT_EVAL_DIR)
    parser.add_argument("--execute", action="store_true", help="live 모드에서 실제 OpenAI API 실행 허용")
    parser.add_argument("--run-id", default="live-run", help="트레이싱 메타데이터용 실행 ID")
    args = parser.parse_args(argv)
    if args.mode == "offline":
        with tempfile.TemporaryDirectory(prefix="qna_eval_") as tmp:
            report, runs = run_offline_qna_eval(args.eval_dir, persist_dir=Path(tmp))
        print(format_report_summary(report, runs))
        return 0 if report.all_gates_passed else 1
    guard_err = _verify_langsmith_synthetic_eval_guard(args.eval_dir)
    if guard_err is not None:
        print(guard_err)
        return 1
    dataset = load_qna_eval_dataset(args.eval_dir)
    live_cases = _select_eval_cases(dataset, "live")
    skipped = len(dataset.cases) - len(live_cases)
    per_case_cap = DEFAULT_MAX_ORCHESTRATOR_STEPS + LIVE_EMBED_BUDGET_PER_CASE
    max_calls = len(live_cases) * per_case_cap + 1
    if not args.execute:
        print(
            f"[DRY-RUN] live 모드 대상 {len(live_cases)}문항(offline 전용 {skipped}문항 제외), "
            f"최대 예상 호출 {max_calls}회(문항 {len(live_cases)} × {per_case_cap}[LLM {DEFAULT_MAX_ORCHESTRATOR_STEPS}+검색임베딩 평균예산 {LIVE_EMBED_BUDGET_PER_CASE}] + 색인 1회, "
            f"비용 상한 ${LIVE_MAX_ESTIMATED_COST_USD}, 실행하려면 --execute 필요)"
        )
        return 0
    return _execute_live_harness(dataset, max_calls=max_calls, run_id=args.run_id, eval_dir=args.eval_dir)


__all__ = [
    "DEFAULT_EVAL_DIR",
    "DEFAULT_MANIFEST_SHA256",
    "LIVE_MAX_ESTIMATED_COST_USD",
    "RATE_QUANT",
    "QnaCaseScore",
    "QnaEvalCase",
    "QnaEvalDataset",
    "QnaExpectedSpec",
    "QnaHarnessReport",
    "ScriptedQnAMockLLM",
    "StratumSummary",
    "aggregate_qna_scores",
    "build_eval_vector_store",
    "build_live_run_config_template",
    "build_offline_r_prime_builder",
    "format_report_summary",
    "format_usage_summary",
    "load_qna_eval_dataset",
    "main",
    "run_offline_qna_eval",
    "run_qna_eval_suite",
    "score_qna_case",
]


if __name__ == "__main__":
    raise SystemExit(main())
