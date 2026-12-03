"""4.6.6(CELL-191) QnA 공동 경계 스키마 (`qna/schemas.py`, 담당 A·B 공동 합의 파일).

규칙(`AGENTS.md` 4장 1·3번):
- 패키지 내부 경계 타입(`FactLedger`·`EvidenceStore`·`LedgerFact`·`Provenance`, LLM 초안·최종 응답·검증 결과)은
  이 파일에 두고, 최종 응답 타입은 BE·FE OpenAPI 연동이 확정될 때 `contracts.py`로 승격한다.
- 기존 `contracts.py`의 `BoundSlot`은 P1 필수 필드를 그대로 유지하고 `LedgerFact(slot, provenance)`로 감싼다.
- QnA 전용 자리표시자는 `report_r_builder.py`의 금지 표기(`[[SLOT]]`)와 분리해 `⟨F_xxxx⟩`를 사용한다.
- `EvidenceStore`·`EvidenceDocument`는 요청 범위 메모리에만 두고 `__repr__`에 원문 문장을 출력하지 않는다.
"""
from __future__ import annotations

from collections.abc import Callable
from enum import Enum
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from contracts import ApprovalStatus, BoundSlot, NonEmpty, YearMonth

FACT_PLACEHOLDER_PREFIX = "⟨"
FACT_PLACEHOLDER_SUFFIX = "⟩"
FACT_ID_PATTERN = r"^F_[A-Za-z0-9_]{2,32}$"
FACT_PLACEHOLDER_RE = re.compile(r"⟨(F_[A-Za-z0-9_]{2,32})⟩")
DOC_REF_ALIAS_PATTERN = r"^REF-\d{2,}$"

FactId = Annotated[str, Field(pattern=FACT_ID_PATTERN)]
DocRefAlias = Annotated[str, Field(pattern=DOC_REF_ALIAS_PATTERN)]

APPROVAL_STATUS_LABELS: dict[ApprovalStatus, str] = {
    ApprovalStatus.UNAPPROVED: "[미승인]",
    ApprovalStatus.REJECTED: "[반려]",
}


def format_fact_placeholder(fact_id: str) -> str:
    """`fact_id`를 QnA 전용 자리표시자(`⟨F_xxxx⟩`) 문자열로 감싼다."""
    if not re.fullmatch(FACT_ID_PATTERN, fact_id):
        raise ValueError(f"유효하지 않은 fact_id 형식입니다: {fact_id!r}")
    return f"{FACT_PLACEHOLDER_PREFIX}{fact_id}{FACT_PLACEHOLDER_SUFFIX}"


class StrictQnAModel(BaseModel):
    """QnA 패키지 공통 불변·엄격 모델 베이스."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Provenance(StrictQnAModel):
    """Fact 원천 출처 메타데이터 (조직·계정·연월·버전·승인 상태 강제)."""

    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    year_month: YearMonth
    version_id: NonEmpty
    approval_status: ApprovalStatus
    source_row_id: NonEmpty | None = None
    doc_id: NonEmpty | None = None


class LedgerFact(StrictQnAModel):
    """원장 수치 Fact 1건. `contracts.BoundSlot`을 감싸고 출처(`Provenance`)를 강제한다."""

    fact_id: FactId
    slot: BoundSlot
    provenance: Provenance


class FactLedger(StrictQnAModel):
    """요청 턴의 Tier-1/Tier-2 수치 Fact 원장(중복 `fact_id` 금지)."""

    facts: tuple[LedgerFact, ...] = ()

    @model_validator(mode="after")
    def _check_unique_fact_ids(self) -> "FactLedger":
        seen: set[str] = set()
        for fact in self.facts:
            if fact.fact_id in seen:
                raise ValueError(f"중복된 fact_id가 존재합니다: {fact.fact_id}")
            seen.add(fact.fact_id)
        return self

    def by_id(self) -> dict[str, LedgerFact]:
        return {fact.fact_id: fact for fact in self.facts}

    def get(self, fact_id: str) -> LedgerFact | None:
        for fact in self.facts:
            if fact.fact_id == fact_id:
                return fact
        return None

    def fact_ids(self) -> frozenset[str]:
        return frozenset(fact.fact_id for fact in self.facts)


class EvidenceDocument(StrictQnAModel):
    """권한·승인본 필터를 통과한 요청 턴의 근거 문서 1건(메모리 전용, 원문 로깅 금지)."""

    ref_alias: DocRefAlias
    doc_id: NonEmpty
    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    year_month: YearMonth
    version_id: NonEmpty
    approval_status: ApprovalStatus
    sentences: tuple[NonEmpty, ...] = Field(default=(), repr=False)

    def get_sentence(self, sentence_idx: int) -> str | None:
        if 0 <= sentence_idx < len(self.sentences):
            return self.sentences[sentence_idx]
        return None

    def __repr__(self) -> str:
        return (
            f"EvidenceDocument(ref_alias={self.ref_alias!r}, doc_id={self.doc_id!r}, "
            f"org_id={self.org_id!r}, account_code={self.account_code!r}, "
            f"year_month={self.year_month!r}, version_id={self.version_id!r}, "
            f"approval_status={self.approval_status.value!r}, "
            f"sentence_count={len(self.sentences)})"
        )

    __str__ = __repr__


class MaskedEvidenceItem(StrictQnAModel):
    """LLM 입력용 마스킹 근거 문서(원문 `EvidenceDocument`와 분리, `ref_alias`로 매핑)."""

    ref_alias: DocRefAlias
    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    year_month: YearMonth
    version_id: NonEmpty
    approval_status: ApprovalStatus
    masked_sentences: tuple[NonEmpty, ...] = ()


class EvidenceStore(StrictQnAModel):
    """요청 범위 메모리 전용 근거 저장소(LLM에는 `ref_alias`만 노출하고 원문은 서버가 바인딩)."""

    documents: tuple[EvidenceDocument, ...] = ()

    @model_validator(mode="after")
    def _check_unique_keys(self) -> "EvidenceStore":
        seen_refs: set[str] = set()
        seen_docs: set[str] = set()
        for doc in self.documents:
            if doc.ref_alias in seen_refs:
                raise ValueError(f"중복된 ref_alias가 존재합니다: {doc.ref_alias}")
            if doc.doc_id in seen_docs:
                raise ValueError(f"중복된 doc_id가 존재합니다: {doc.doc_id}")
            seen_refs.add(doc.ref_alias)
            seen_docs.add(doc.doc_id)
        return self

    def get_by_ref(self, ref_alias: str) -> EvidenceDocument | None:
        for doc in self.documents:
            if doc.ref_alias == ref_alias:
                return doc
        return None

    def get_by_doc_id(self, doc_id: str) -> EvidenceDocument | None:
        for doc in self.documents:
            if doc.doc_id == doc_id:
                return doc
        return None

    def __repr__(self) -> str:
        refs = tuple(doc.ref_alias for doc in self.documents)
        return f"EvidenceStore(document_count={len(self.documents)}, refs={refs!r})"

    __str__ = __repr__


class FindingCategory(str, Enum):
    VARIANCE_DRIVER = "VARIANCE_DRIVER"
    RECURRING_ISSUE = "RECURRING_ISSUE"
    ONE_OFF_ISSUE = "ONE_OFF_ISSUE"
    RECONCILIATION = "RECONCILIATION"
    TREND = "TREND"


class ClarificationSlot(str, Enum):
    ORG_ID = "org_id"
    YEAR_MONTH = "year_month"
    BASELINE_TYPE = "baseline_type"
    ACCOUNT_CODE = "account_code"
    TARGET_VERSION = "target_version"


class RefusalCode(str, Enum):
    WRITE_OPERATION_FORBIDDEN = "WRITE_OPERATION_FORBIDDEN"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    UNAPPROVED_ACCESS_DENIED = "UNAPPROVED_ACCESS_DENIED"
    TOOL_TIMEOUT_OR_ERROR = "TOOL_TIMEOUT_OR_ERROR"
    NO_DATA_FOUND = "NO_DATA_FOUND"
    VERIFICATION_BLOCKED = "VERIFICATION_BLOCKED"


class ResponseType(str, Enum):
    ANSWER = "ANSWER"
    CLARIFY = "CLARIFY"
    REFUSE = "REFUSE"


# ---------- LLM 초안 스키마 (Placeholder + ref_alias + sentence_idx 선택 전용) ----------


class QnACitationSelection(StrictQnAModel):
    """LLM이 선택하는 인용 포인터(`ref_alias` + 소명 문장 인덱스 `sentence_idx`만 지정)."""

    ref_alias: DocRefAlias
    sentence_idx: StrictInt | None = Field(default=None, ge=0)


class QnAFindingDraft(StrictQnAModel):
    """LLM이 작성하는 세부 분석 항목 초안(수치 대신 `⟨F_xxxx⟩`만 사용)."""

    category: FindingCategory
    template: NonEmpty
    citation_refs: tuple[DocRefAlias, ...] = ()


class QnAAnswerDraft(StrictQnAModel):
    """LLM이 출력하는 답변 초안(`reasoning_plan` 금지, 근거 요약 필드를 앞쪽에 배치)."""

    evidence_notes: tuple[NonEmpty, ...] = ()
    summary_template: NonEmpty
    base_version_id: NonEmpty
    findings: tuple[QnAFindingDraft, ...] = ()
    citations: tuple[QnACitationSelection, ...] = ()


# ---------- 서버 렌더링 후 최종 응답 스키마 ----------


class CitationItem(StrictQnAModel):
    """서버가 `EvidenceStore` 원문에서 바인딩한 최종 인용 항목."""

    doc_id: NonEmpty
    ref_alias: DocRefAlias
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    year_month: YearMonth
    version_id: NonEmpty
    approval_status: ApprovalStatus
    sentence_idx: StrictInt | None = Field(default=None, ge=0)
    excerpt: str = ""
    status_label: str | None = None


class FindingItem(StrictQnAModel):
    """서버 치환이 완료된 세부 분석 항목."""

    category: FindingCategory
    text: NonEmpty
    citation_ids: tuple[NonEmpty, ...]


class DataSourceItem(StrictQnAModel):
    """답에 쓴 원장 수치(Fact)의 출처 1건. `[DATA-01]` 출처 각주로 렌더링한다."""

    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    year_month: YearMonth
    approval_status: ApprovalStatus


class AnswerPayload(StrictQnAModel):
    """최종 검증·치환 완료 답변 본문."""

    summary: NonEmpty
    base_version_id: NonEmpty
    included_statuses: tuple[ApprovalStatus, ...]
    findings: tuple[FindingItem, ...]
    citations: tuple[CitationItem, ...]
    is_fact_only_fallback: bool = False
    data_sources: tuple[DataSourceItem, ...] = ()


class ClarificationPayload(StrictQnAModel):
    """필수 슬롯 미확정 시 되묻기 페이로드(수치 도구 0회)."""

    missing_slots: tuple[ClarificationSlot, ...] = Field(min_length=1)
    question: NonEmpty
    suggested_options: tuple[NonEmpty, ...] = ()


class RefusalPayload(StrictQnAModel):
    """권한·쓰기·승인본·검증 실패 시 안전 거절 페이로드."""

    refusal_code: RefusalCode
    message: NonEmpty


class FinalQnAResponse(StrictQnAModel):
    """QnA 최종 3분기 응답(`ANSWER` / `CLARIFY` / `REFUSE`)."""

    response_type: ResponseType
    answer: AnswerPayload | None = None
    clarification: ClarificationPayload | None = None
    refusal: RefusalPayload | None = None

    @model_validator(mode="after")
    def _check_single_branch_payload(self) -> "FinalQnAResponse":
        expected = {
            ResponseType.ANSWER: (self.answer is not None, self.clarification is None, self.refusal is None),
            ResponseType.CLARIFY: (self.answer is None, self.clarification is not None, self.refusal is None),
            ResponseType.REFUSE: (self.answer is None, self.clarification is None, self.refusal is not None),
        }[self.response_type]
        if not all(expected):
            raise ValueError(f"response_type={self.response_type.value}에 맞는 페이로드 1개만 설정해야 합니다")
        return self


# ---------- 사후 검증 결과 스키마 ----------


class VerificationErrorCode(str, Enum):
    RENDER_INTEGRITY = "RENDER_INTEGRITY"
    UNBOUND_NUMERAL = "UNBOUND_NUMERAL"
    LEDGER_MISMATCH = "LEDGER_MISMATCH"
    CITATION_GAP = "CITATION_GAP"
    POLICY = "POLICY"


class VerificationViolation(StrictQnAModel):
    code: VerificationErrorCode
    field: NonEmpty
    detail: NonEmpty


class VerificationResult(StrictQnAModel):
    passed: bool
    violations: tuple[VerificationViolation, ...] = ()
    rendered_answer: AnswerPayload | None = None
    used_fact_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check_result_consistency(self) -> "VerificationResult":
        if self.passed and self.violations:
            raise ValueError("passed=True이면 violations가 비어 있어야 합니다")
        if self.passed and self.rendered_answer is None:
            raise ValueError("passed=True이면 rendered_answer가 필요합니다")
        if not self.passed and not self.violations:
            raise ValueError("passed=False이면 violations가 1건 이상 필요합니다")
        return self


# ---------- 도구 실행 · 오케스트레이터 공동 경계 스키마 (A tools.py ↔ B orchestrator.py) ----------


class ToolStatus(str, Enum):
    OK = "OK"
    NO_DATA_FOUND = "NO_DATA_FOUND"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    UNAPPROVED_ACCESS_DENIED = "UNAPPROVED_ACCESS_DENIED"
    DEFERRED_DEPENDENCY = "DEFERRED_DEPENDENCY"
    TOOL_TIMEOUT_OR_ERROR = "TOOL_TIMEOUT_OR_ERROR"


class ToolExecutionResult(StrictQnAModel):
    """도구 실행 결과 계약(담당 A `qna/tools.py` 반환 → 담당 B `qna/orchestrator.py` 소비)."""

    status: ToolStatus
    facts: tuple[LedgerFact, ...] = ()
    evidence_docs: tuple[EvidenceDocument, ...] = ()
    masked_evidence: tuple[MaskedEvidenceItem, ...] = ()
    error_code: str | None = None
    message: str | None = None


class QnARequestContext(StrictQnAModel):
    """요청 단위 권한·슬롯·승인 정책 컨텍스트."""

    user_query: NonEmpty
    allowed_org_ids: frozenset[str]
    base_version_id: NonEmpty
    requested_org_ids: tuple[str, ...] = ()
    requested_year_months: tuple[YearMonth, ...] = ()
    can_view_unapproved: bool = False
    include_unapproved: bool = False
    include_unapproved_reason: Literal["VERSION_COMPARISON", "EXPLANATION_VERIFICATION"] | None = None

    @field_validator("allowed_org_ids", mode="before")
    @classmethod
    def _reject_str_allowed_orgs(cls, value: Any) -> Any:
        if isinstance(value, (str, bytes)):
            raise TypeError("allowed_org_ids는 단일 문자열이 아니라 조직 ID 컬렉션이어야 합니다")
        return value


ToolHandler = Callable[[dict[str, Any], QnARequestContext], ToolExecutionResult]
