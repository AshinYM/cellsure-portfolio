"""4.6.6(CELL-191) QnA 운영 단일 진입 헬퍼 (`qna/service.py`)."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING

from contracts import ApprovalStatus, ExplanationDoc, MonthlyPnl
from llm_client import LLMClient
from qna.catalog import build_qna_catalog
from qna.orchestrator import OrchestratorRunResult, run_qna_orchestrator
from qna.schemas import (
    APPROVAL_STATUS_LABELS,
    AnswerPayload,
    CitationItem,
    ClarificationPayload,
    DataSourceItem,
    FinalQnAResponse,
    QnARequestContext,
    ResponseType,
)
from qna.tool_common import ReasonSearcher
from qna.tools import build_qna_tools

if TYPE_CHECKING:
    from vector_store import ReasonVectorStore

CLARIFY_HEADER = "[추가 확인 필요]"
_EMPTY_REPLY_FALLBACK = "답변을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요."
QNA_DEFAULT_MAX_TOKENS = 4000  # 운영 QnA 출력 상한(평가 run-4~6과 동일). llm_client 기본 2000은 다른 기능 때문에 유지
# AX가 답을 8,000자에서 자르고(a2a `run_executors.MAX_REPLY_CHARS`) 그 앞에 "※ 점검" 문구를 붙이므로 여유를 둔다
REPLY_CHAR_BUDGET = 7_500
DATA_LINES_WHEN_LONG = 10  # 상한을 넘을 때 남기는 원장 수치 출처 줄 수(나머지는 "외 M건" 한 줄)
CLARIFY_OPTION_LIMIT = 5  # 되묻기 선택지 표시 상한(원장 외 용어 질문에 전체 계정 목록이 나열된 12/4 QA 결함)


def _strip_clarify_header(text: str) -> str:
    """이어 묻기(CLARIFY) 오인 방지를 위해 선두 `CLARIFY_HEADER` 접두사를 제거한다."""
    cleaned = text.strip()
    while cleaned.startswith(CLARIFY_HEADER):
        cleaned = cleaned[len(CLARIFY_HEADER) :].lstrip()
    return cleaned


def _format_citation_line(citation: CitationItem) -> str:
    """인용 항목 1건을 `[REF-01]` 출처 각주 한 줄로 포맷한다(FE가 파일을 찾도록 줄 끝에 근거 ID)."""
    prefix = f"[{citation.ref_alias}]"
    if citation.status_label:
        prefix = f"{prefix} {citation.status_label.strip()}"
    meta = f"{citation.org_name} · {citation.year_month} · {citation.account_name}({citation.account_code})"
    line = f"{prefix} {meta}"
    excerpt = citation.excerpt.strip()
    if excerpt:
        line = f'{line} — "{excerpt}"'
    return f"{line} · 근거 ID {citation.doc_id}"


def _format_data_source_line(index: int, source: DataSourceItem) -> str:
    """원장 수치 출처 1건을 `[DATA-01]` 각주 한 줄로 포맷한다(승인본은 라벨 없음)."""
    label = APPROVAL_STATUS_LABELS.get(source.approval_status)
    prefix = f"[DATA-{index:02d}] {label}" if label else f"[DATA-{index:02d}]"
    return f"{prefix} {source.org_name} · {source.year_month} · {source.account_name}({source.account_code})"


def _join_answer(summary: str, findings: list[str], data: list[str], refs: list[str]) -> str:
    # REF 줄을 맨 끝에 둔다: FE 각주 파서가 끝에서 위로 읽다 모르는 줄([DATA-nn])에서 멈춰도 REF 출처는 남는다.
    sections = [summary] if summary else []
    if findings:
        sections.append("\n".join(findings))
    if data or refs:
        sections.append("\n".join(["출처", *data, *refs]))
    return "\n\n".join(sections)


def _trim_tail(lines: list[str], fits: Callable[[list[str]], bool], note: Callable[[int, int], str]) -> list[str]:
    """뒤 줄부터 빼며 `fits`를 만족하는 가장 긴 앞부분에 생략 안내 줄(`note(남긴 수, 뺀 수)`)을 붙인다."""
    for keep in range(len(lines), -1, -1):
        candidate = lines[:keep] + ([note(keep, len(lines) - keep)] if keep < len(lines) else [])
        if fits(candidate):
            return candidate
    return [note(0, len(lines))] if lines else []


def _data_block(lines: list[str], keep: int) -> list[str]:
    """DATA 줄 앞 `keep`줄 + `[DATA] 외 M건`. 안내 줄 형식은 FE 각주 파서와 맞춘 고정 형식이다(#715 FE 합의)."""
    if keep >= len(lines):
        return lines
    return [*lines[:keep], f"[DATA] 외 {len(lines) - keep}건"]


def _cut_at_line(text: str, limit: int) -> str:
    """`limit`자 안에서 줄 단위로 끊어 마지막 줄이 깨지지 않게 한다(줄바꿈이 없으면 글자 단위)."""
    if len(text) <= limit:
        return text
    head = text[: max(limit, 0)]
    return head[: head.rfind("\n")] if "\n" in head else head


def _render_answer(answer: AnswerPayload) -> str:
    """답을 렌더링하고, AX 답 길이 상한을 넘으면 DATA → 본문 → DATA → 요약 순으로 줄인다.

    REF 줄은 줄이지 않는다: 본문의 `[REF-nn]` 표기가 출처 목록에 없으면 FE가 글자로 둔다(#715 FE 합의).
    """
    summary = _strip_clarify_header(answer.summary)
    findings = [f"- {finding.text.strip()}" for finding in answer.findings]
    data = [_format_data_source_line(i, s) for i, s in enumerate(answer.data_sources, start=1)]
    refs = [_format_citation_line(c) for c in answer.citations]

    def fits(f: list[str], d: list[str], r: list[str]) -> bool:
        return len(_join_answer(summary, f, d, r)) <= REPLY_CHAR_BUDGET

    if fits(findings, data, refs):
        return _join_answer(summary, findings, data, refs)
    keep = min(len(data), DATA_LINES_WHEN_LONG)
    findings = _trim_tail(
        findings, lambda f: fits(f, _data_block(data, keep), refs),
        lambda _keep, n: f"- 외 수치 {n}건은 답 길이 제한으로 생략했습니다.",
    )
    while keep > 0 and not fits(findings, _data_block(data, keep), refs):
        keep -= 1
    data = _data_block(data, keep)
    if not fits(findings, data, refs):
        rest = len(_join_answer("", findings, data, refs))
        summary = _cut_at_line(summary, REPLY_CHAR_BUDGET - rest - len("\n\n"))
    # 출처 줄만으로 넘치는 극단 경우에만 줄 단위로 끊는다(이때는 뒤쪽 REF가 빠질 수 있다)
    return _cut_at_line(_join_answer(summary, findings, data, refs), REPLY_CHAR_BUDGET)


def _render_clarification(clarification: ClarificationPayload) -> str:
    question = _strip_clarify_header(clarification.question)
    lines = [f"{CLARIFY_HEADER} {question}" if question else CLARIFY_HEADER]
    options = clarification.suggested_options
    if options:
        lines.append("")
        lines.extend(f"- {option.strip()}" for option in options[:CLARIFY_OPTION_LIMIT])
        if len(options) > CLARIFY_OPTION_LIMIT:
            lines.append(f"외 {len(options) - CLARIFY_OPTION_LIMIT}개 선택지는 생략했습니다. 직접 입력해 주세요.")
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
    reason_searcher: ReasonSearcher | None = None,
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
        reason_searcher=reason_searcher,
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
