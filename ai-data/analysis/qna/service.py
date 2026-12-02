"""4.6.6(CELL-191) QnA 운영 단일 진입 헬퍼 (`qna/service.py`, 담당 B)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from contracts import ApprovalStatus, ExplanationDoc, MonthlyPnl
from llm_client import LLMClient
from qna.catalog import build_qna_catalog
from qna.orchestrator import OrchestratorRunResult, run_qna_orchestrator
from qna.schemas import (
    AnswerPayload,
    CitationItem,
    ClarificationPayload,
    FinalQnAResponse,
    QnARequestContext,
    ResponseType,
)
from qna.tools import build_qna_tools

if TYPE_CHECKING:
    from vector_store import ReasonVectorStore

CLARIFY_HEADER = "[추가 확인 필요]"
_EMPTY_REPLY_FALLBACK = "답변을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요."
QNA_DEFAULT_MAX_TOKENS = 4000  # 운영 QnA 출력 상한(평가 run-4~6과 동일). llm_client 기본 2000은 다른 기능 때문에 유지


def _strip_clarify_header(text: str) -> str:
    """이어 묻기(CLARIFY) 오인 방지를 위해 선두 `CLARIFY_HEADER` 접두사를 제거한다."""
    cleaned = text.strip()
    while cleaned.startswith(CLARIFY_HEADER):
        cleaned = cleaned[len(CLARIFY_HEADER) :].lstrip()
    return cleaned


def _format_citation_line(citation: CitationItem) -> str:
    """인용 항목 1건을 `[REF-01]` 출처 각주 한 줄로 포맷한다."""
    prefix = f"[{citation.ref_alias}]"
    if citation.status_label:
        prefix = f"{prefix} {citation.status_label.strip()}"
    meta = f"{citation.org_name} · {citation.year_month} · {citation.account_name}({citation.account_code})"
    line = f"{prefix} {meta}"
    excerpt = citation.excerpt.strip()
    if excerpt:
        return f'{line} — "{excerpt}"'
    return line


def _render_answer(answer: AnswerPayload) -> str:
    sections: list[str] = []
    summary = _strip_clarify_header(answer.summary)
    if summary:
        sections.append(summary)
    if answer.findings:
        finding_lines = [f"- {finding.text.strip()}" for finding in answer.findings]
        sections.append("\n".join(finding_lines))
    if answer.citations:
        citation_lines = ["출처", *(_format_citation_line(c) for c in answer.citations)]
        sections.append("\n".join(citation_lines))
    return "\n\n".join(sections)


def _render_clarification(clarification: ClarificationPayload) -> str:
    question = _strip_clarify_header(clarification.question)
    lines = [f"{CLARIFY_HEADER} {question}" if question else CLARIFY_HEADER]
    if clarification.suggested_options:
        lines.append("")
        lines.extend(f"- {option.strip()}" for option in clarification.suggested_options)
    return "\n".join(lines)


def render_reply_text(resp: FinalQnAResponse) -> str:
    """최종 QnA 응답(`FinalQnAResponse`)을 사람이 읽는 `reply_text`로 변환한다."""
    if resp.response_type is ResponseType.ANSWER and resp.answer is not None:
        rendered = _render_answer(resp.answer)
    elif resp.response_type is ResponseType.CLARIFY and resp.clarification is not None:
        rendered = _render_clarification(resp.clarification)
    elif resp.response_type is ResponseType.REFUSE and resp.refusal is not None:
        rendered = _strip_clarify_header(resp.refusal.message)
    else:
        raise ValueError(f"지원하지 않는 응답 형식입니다: {resp.response_type!r}")
    return rendered if rendered.strip() else _EMPTY_REPLY_FALLBACK


def run_qna_request(
    ctx: QnARequestContext,
    *,
    monthly_pnl: Sequence[MonthlyPnl],
    explanations: Sequence[ExplanationDoc],
    vector_store: ReasonVectorStore | None = None,
    pnl_approval_statuses: Mapping[tuple[str, str, str], ApprovalStatus] | None = None,
    version_pnl_map: Mapping[str, Sequence[MonthlyPnl]] | None = None,
    version_approval_statuses: Mapping[str, ApprovalStatus] | None = None,
    llm_client: LLMClient | None = None,
) -> OrchestratorRunResult:
    """운영 QnA 단일 진입점: 도구·대응표를 만들고 출력 상한 4000 클라이언트로 오케스트레이터를 실행한다."""
    client = llm_client if llm_client is not None else LLMClient(max_tokens=QNA_DEFAULT_MAX_TOKENS)
    tools = build_qna_tools(
        monthly_pnl=monthly_pnl,
        explanations=explanations,
        vector_store=vector_store,
        llm_client=client,
        pnl_approval_statuses=pnl_approval_statuses,
        version_pnl_map=version_pnl_map,
        version_approval_statuses=version_approval_statuses,
    )
    catalog = build_qna_catalog(
        monthly_pnl,
        ctx,
        version_pnl_map=version_pnl_map,
        version_approval_statuses=version_approval_statuses,
    )
    return run_qna_orchestrator(ctx, client, tools, catalog=catalog)


__all__ = [
    "CLARIFY_HEADER",
    "QNA_DEFAULT_MAX_TOKENS",
    "render_reply_text",
    "run_qna_request",
]
