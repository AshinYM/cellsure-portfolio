"""4.6.6(CELL-191) QnA 운영 단일 진입 헬퍼 (`qna/service.py`, 담당 B)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from contracts import ApprovalStatus, ExplanationDoc, MonthlyPnl
from llm_client import LLMClient
from qna.catalog import build_qna_catalog
from qna.orchestrator import OrchestratorRunResult, run_qna_orchestrator
from qna.schemas import QnARequestContext
from qna.tools import build_qna_tools

if TYPE_CHECKING:
    from vector_store import ReasonVectorStore

QNA_DEFAULT_MAX_TOKENS = 4000  # 운영 QnA 출력 상한(평가 run-4~6과 동일). llm_client 기본 2000은 다른 기능 때문에 유지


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
    "QNA_DEFAULT_MAX_TOKENS",
    "run_qna_request",
]
