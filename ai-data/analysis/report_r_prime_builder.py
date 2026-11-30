"""P2 소명 검증 통합 리포트 R' 빌더 (담당 B · FR-M6-14 · CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `reconcile/`(F5 금액 정합성)와 `audit/`(F6 과거 이력 대조 감사)를 함께 import할 수 있는 유일한 모듈이다.
- 조직 권한 검증(`allowed_org_ids`)은 호출부(`qna/tools.py`·`qna/auth_filter.py`)에서
  R' 호출 전에 Fail-Closed로 완료하므로, 이 모듈은 `org_ids` 인자를 받지 않는다.
- 미승인·반려 소명 열람 선택 인자(`include_unapproved`, `unapproved_reason`)는
  `vector_store.py`와 동일한 이름·허용 값을 사용하며 당월 검증 대상 조회에만 적용한다.
  F6 과거 이력 대조는 `AGENTS.md` 4장 3번에 따라 항상 `APPROVED` 이력만 사용한다.
- `FR-M6-14`: 판별 결과는 참고용이며 승인·반려를 자동 결정하지 않는다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from contracts import ExplanationDoc, ImpactNature, MonthlyPnl, ReportRPrime
from llm_client import LLMClient
from vector_store import ReasonVectorStore, UnapprovedReason


def build_report_r_prime(
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    monthly_pnl: Sequence[MonthlyPnl],
    llm_client: LLMClient,
    doc_id: str | None = None,
    explanations: Sequence[ExplanationDoc] = (),
    vector_store: ReasonVectorStore | None = None,
    include_unapproved: bool = False,
    unapproved_reason: UnapprovedReason = "NONE",
    claimed_nature: ImpactNature | None = None,
    query_embedding: Sequence[float] | None = None,
    history_embeddings: Mapping[str, Sequence[float]] | None = None,
) -> ReportRPrime:
    """단일 소명 건에 대해 F5 금액 정합성과 F6 일시/구조 감사를 통합한 리포트 R'를 조립한다.

    Parameters
    ----------
    org_id:
        검증 대상 조직 ID. 호출부(`qna/tools.py`·`qna/auth_filter.py`)에서
        조직 권한 검증을 Fail-Closed로 마친 값만 전달해야 한다(`org_ids` 인자 미제공).
    account_code:
        검증 대상 계정 코드 (`qna/orchestrator.py` `reconcile_explanation_and_classify` 필수 인자).
    year_month:
        검증 기준 연월 (`YYYY-MM`).
    monthly_pnl:
        당월 갭 확인 및 F6 `PHANTOM_REVERSAL` 직전 2개월 대조용 정형 손익 레코드 시퀀스.
    llm_client:
        공용 LLM 래퍼(`llm_client.py` 단일 진입점).
    doc_id:
        검증 대상 소명 문서 ID (선택, 미지정 시 `(org_id, account_code, year_month)` 기준으로 조회).
    explanations:
        메모리 내 소명 문서 시퀀스(오프라인 테스트·fixture 경로용).
    vector_store:
        Chroma 벡터 스토어(제공 시 승인 필터·과거 이력 RAG 조회에 사용).
    include_unapproved:
        당월 검증 대상 소명 조회 시 미승인·반려 소명 포함 여부(`vector_store.py` 동일 기본값 `False`).
        F6 과거 이력 대조에는 적용되지 않으며, 과거 이력은 항상 `APPROVED`만 사용한다.
    unapproved_reason:
        미승인·반려 열람 사유(`"NONE" | "VERSION_COMPARISON" | "EXPLANATION_VERIFICATION"`).
        `include_unapproved=True`일 때는 `"VERSION_COMPARISON"` 또는 `"EXPLANATION_VERIFICATION"`이어야 한다.
    claimed_nature:
        당월 소명의 주장 성격(`ImpactNature`). 미지정 시 태깅/라벨 결과에서 도출한다.
    query_embedding:
        당월 소명 임베딩 벡터(선택, 오프라인 테스트·캐시 주입용).
    history_embeddings:
        과거 승인 소명 `doc_id -> embedding` 매핑(선택, 오프라인 테스트·캐시 주입용).

    Returns
    -------
    ReportRPrime
        F5 정합성·F6 감사·논리 결함·보완 질문·마크다운(내부 자리표시자 미노출 검증 완료)을 담은 R' 계약 객체.
    """
    raise NotImplementedError(
        "build_report_r_prime 본 구현은 F5 진입점 병합 후 후속 PR에서 연결됩니다 (CELL-207)."
    )


__all__ = ["build_report_r_prime"]
