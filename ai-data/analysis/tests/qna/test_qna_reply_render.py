"""4.6.6(CELL-191) FinalQnAResponse → reply_text 변환(`render_reply_text`) 단위 테스트."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

import qna
from contracts import ApprovalStatus, MonthlyPnl, SheetType, ValueType
from llm_client import LLMClient
from qna import CLARIFY_HEADER, render_reply_text, run_qna_request
from qna.orchestrator import AgentTurnDecision
from qna.schemas import (
    AnswerPayload,
    CitationItem,
    DataSourceItem,
    ClarificationPayload,
    ClarificationSlot,
    FinalQnAResponse,
    FindingCategory,
    FindingItem,
    QnARequestContext,
    RefusalCode,
    RefusalPayload,
    ResponseType,
)


def _sample_citation(
    *,
    ref_alias: str = "REF-01",
    doc_id: str = "DOC-001",
    org_name: str = "1사업부",
    account_code: str = "5200",
    account_name: str = "판촉비",
    year_month: str = "2026-09",
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
    excerpt: str = "",
    status_label: str | None = None,
) -> CitationItem:
    return CitationItem(
        doc_id=doc_id,
        ref_alias=ref_alias,
        org_name=org_name,
        account_code=account_code,
        account_name=account_name,
        year_month=year_month,
        version_id="v2.1",
        approval_status=approval_status,
        excerpt=excerpt,
        status_label=status_label,
    )


def test_render_reply_text_answer_full_with_findings_and_citations() -> None:
    """ANSWER 응답은 summary, findings, [REF-01] 출처 각주(status_label·excerpt 유무 포함)를 렌더링한다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="2026년 9월 1사업부 판촉비는 전월 대비 2,000만 원 증가했습니다.",
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED),
            findings=(
                FindingItem(
                    category=FindingCategory.VARIANCE_DRIVER,
                    text="추석 프로모션 집행으로 판촉비가 2,000만 원 증가했습니다.",
                    citation_ids=("DOC-001",),
                ),
                FindingItem(
                    category=FindingCategory.ONE_OFF_ISSUE,
                    text="신규 채널 런칭 지원금은 일회성 비용으로 분류됩니다.",
                    citation_ids=("DOC-002",),
                ),
            ),
            citations=(
                _sample_citation(
                    ref_alias="REF-01",
                    doc_id="DOC-001",
                    approval_status=ApprovalStatus.UNAPPROVED,
                    status_label="[미승인]",
                    excerpt="추석 프로모션 집행으로 2천만 원 증가",
                ),
                _sample_citation(
                    ref_alias="REF-02",
                    doc_id="DOC-002",
                    account_code="5300",
                    account_name="물류비",
                    excerpt="",
                    status_label=None,
                ),
            ),
        ),
    )

    reply = render_reply_text(resp)

    assert not reply.startswith(CLARIFY_HEADER)
    paragraphs = reply.split("\n\n")
    assert paragraphs[0] == "2026년 9월 1사업부 판촉비는 전월 대비 2,000만 원 증가했습니다."
    assert "추석 프로모션 집행으로 판촉비가 2,000만 원 증가했습니다." in reply
    assert "신규 채널 런칭 지원금은 일회성 비용으로 분류됩니다." in reply
    assert "[REF-01] [미승인] 1사업부 · 2026-09 · 판촉비(5200)" in reply
    assert "추석 프로모션 집행으로 2천만 원 증가" in reply
    assert "[REF-02] 1사업부 · 2026-09 · 물류비(5300)" in reply
    assert '""' not in reply


def test_render_reply_text_answer_without_findings_and_citations() -> None:
    """findings와 citations가 비어 있으면 summary만 깔끔하게 반환한다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="2026년 9월 1사업부 판촉비는 변동이 없습니다.",
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=(),
            citations=(),
        ),
    )

    reply = render_reply_text(resp)

    assert reply == "2026년 9월 1사업부 판촉비는 변동이 없습니다."
    assert "출처" not in reply


def test_render_reply_text_answer_strips_clarify_header_prefix_from_summary() -> None:
    """ANSWER summary가 CLARIFY_HEADER로 시작하면 접두사를 제거해 이어 묻기 오인을 막는다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary=f"  {CLARIFY_HEADER} 2026년 9월 1사업부 판촉비 요약입니다.",
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=(),
            citations=(),
        ),
    )

    reply = render_reply_text(resp)

    assert not reply.lstrip().startswith(CLARIFY_HEADER)
    assert reply == "2026년 9월 1사업부 판촉비 요약입니다."


def test_render_reply_text_clarify_without_options() -> None:
    """CLARIFY 응답은 선택지가 없어도 CLARIFY_HEADER로 시작하고 질문을 포함한다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.CLARIFY,
        clarification=ClarificationPayload(
            missing_slots=(ClarificationSlot.ACCOUNT_CODE,),
            question="조회할 계정을 지정해 주세요.",
        ),
    )

    reply = render_reply_text(resp)

    assert reply.startswith(CLARIFY_HEADER)
    assert "조회할 계정을 지정해 주세요." in reply


def test_render_reply_text_clarify_with_suggested_options() -> None:
    """CLARIFY 응답에 suggested_options가 있으면 CLARIFY_HEADER로 시작하고 선택지를 나열한다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.CLARIFY,
        clarification=ClarificationPayload(
            missing_slots=(ClarificationSlot.ACCOUNT_CODE,),
            question="어느 계정을 조회할까요?",
            suggested_options=("판촉비(5200)", "물류비(5300)"),
        ),
    )

    reply = render_reply_text(resp)

    assert reply.startswith(CLARIFY_HEADER)
    assert "어느 계정을 조회할까요?" in reply
    assert "- 판촉비(5200)" in reply
    assert "- 물류비(5300)" in reply


def test_render_reply_text_clarify_caps_suggested_options() -> None:
    """선택지가 상한(5개)을 넘으면 앞 5개만 보이고 나머지 수를 일반 줄로 알린다. 상한 이하면 생략 줄이 없다."""
    accounts = tuple(f"계정{i}(5{i:03d})" for i in range(1, 8))

    def _render(options: tuple[str, ...]) -> str:
        return render_reply_text(FinalQnAResponse(
            response_type=ResponseType.CLARIFY,
            clarification=ClarificationPayload(
                missing_slots=(ClarificationSlot.ACCOUNT_CODE,),
                question="어느 계정을 조회할까요?",
                suggested_options=options,
            ),
        ))

    capped = _render(accounts)
    assert "- 계정5(5005)" in capped
    assert "계정6" not in capped and "계정7" not in capped
    assert capped.endswith("\n외 2개 선택지는 생략했습니다. 직접 입력해 주세요.")

    exact = _render(accounts[:5])
    assert "- 계정5(5005)" in exact
    assert "생략" not in exact


def test_render_reply_text_refuse_returns_message_without_clarify_header() -> None:
    """REFUSE 응답은 안내 문구를 반환하며 CLARIFY_HEADER로 시작하지 않는다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.REFUSE,
        refusal=RefusalPayload(
            refusal_code=RefusalCode.PERMISSION_DENIED,
            message="조회 권한이 없는 조직입니다.",
        ),
    )

    reply = render_reply_text(resp)

    assert not reply.startswith(CLARIFY_HEADER)
    assert "조회 권한이 없는 조직입니다." in reply


def test_run_qna_request_response_renders_directly_with_render_reply_text() -> None:
    """run_qna_request 결과(result.response)를 render_reply_text에 바로 넘겨 렌더링할 수 있다."""
    decision = AgentTurnDecision(
        action="CLARIFY",
        clarification=ClarificationPayload(
            missing_slots=(ClarificationSlot.ACCOUNT_CODE,),
            question="조회할 계정을 선택해 주세요.",
            suggested_options=("판촉비(5200)",),
        ),
    )

    def _mock_structured(prompt: str, response_model: type[Any], system_prompt: str | None) -> Any:
        return decision

    client = LLMClient(use_mock=True, mock_structured=_mock_structured, max_calls=5)
    ctx = QnARequestContext(
        user_query="2026년 9월 1사업부 비용 변동 원인을 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=("ORG_01",),
        requested_year_months=("2026-09",),
    )
    pnl = MonthlyPnl(
        fiscal_year=2026,
        month=9,
        year_month="2026-09",
        value_type=ValueType.ACTUAL,
        org_id="ORG_01",
        org_name="1사업부",
        sheet_type=SheetType.OPEX,
        account_code="5200",
        account_name="판촉비",
        curr_amount=100,
        base_amount=80,
        gap_amount=20,
        gap_rate=Decimal("0.2500"),
    )

    result = run_qna_request(ctx, monthly_pnl=[pnl], explanations=(), llm_client=client)
    reply = render_reply_text(result.response)

    assert result.response.response_type is ResponseType.CLARIFY
    assert reply.startswith(CLARIFY_HEADER)
    assert "조회할 계정을 선택해 주세요." in reply
    assert "판촉비(5200)" in reply


def test_qna_package_exports_clarify_header_and_render_reply_text() -> None:
    """qna 공개 패키지는 CLARIFY_HEADER와 render_reply_text를 알파벳 순 __all__로 export한다."""
    assert CLARIFY_HEADER == "[추가 확인 필요]"
    assert "CLARIFY_HEADER" in qna.__all__
    assert "render_reply_text" in qna.__all__
    assert qna.__all__ == sorted(qna.__all__)


def test_render_reply_text_returns_fixed_fallback_when_rendered_text_is_empty() -> None:
    """접두사 제거 후 본문이 비는 극단 입력에서도 빈 문자열 대신 고정 안내 문장을 반환한다."""
    empty_answer = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary=CLARIFY_HEADER,
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=(),
            citations=(),
        ),
    )
    empty_refusal = FinalQnAResponse(
        response_type=ResponseType.REFUSE,
        refusal=RefusalPayload(
            refusal_code=RefusalCode.PERMISSION_DENIED,
            message=CLARIFY_HEADER,
        ),
    )

    answer_reply = render_reply_text(empty_answer)
    refusal_reply = render_reply_text(empty_refusal)

    assert answer_reply.strip() != ""
    assert not answer_reply.startswith(CLARIFY_HEADER)
    assert refusal_reply.strip() != ""
    assert not refusal_reply.startswith(CLARIFY_HEADER)
    assert answer_reply == refusal_reply


def test_render_reply_text_lists_ledger_sources_when_answer_has_no_citations() -> None:
    """소명 인용 없이 숫자만 답해도 원장 수치 출처가 [DATA-nn] 줄로 붙는다(미승인은 라벨 표시)."""
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="2026년 9월 1사업부 판촉비는 2,000만 원 증가했습니다.",
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED),
            findings=(),
            citations=(),
            data_sources=(
                DataSourceItem(org_name="1사업부", account_code="5200", account_name="판촉비",
                               year_month="2026-09", approval_status=ApprovalStatus.APPROVED),
                DataSourceItem(org_name="1사업부", account_code="5300", account_name="물류비",
                               year_month="2026-09", approval_status=ApprovalStatus.UNAPPROVED),
            ),
        ),
    )

    reply = render_reply_text(resp)

    assert "출처\n[DATA-01] 1사업부 · 2026-09 · 판촉비(5200)\n[DATA-02] [미승인] 1사업부 · 2026-09 · 물류비(5300)" in reply


def test_render_reply_text_appends_evidence_doc_id_to_every_citation_line() -> None:
    """모든 REF 출처 줄 끝에 ` · 근거 ID <doc_id>`가 붙어 FE가 업로드 파일까지 찾아갈 수 있다."""
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="요약입니다.",
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=(),
            citations=(
                _sample_citation(ref_alias="REF-01", doc_id="reason-41-판촉비", excerpt="추석 프로모션 집행"),
                _sample_citation(ref_alias="REF-02", doc_id="reason-42-물류비", account_name="물류비"),
            ),
        ),
    )

    reply = render_reply_text(resp)

    assert '[REF-01] 1사업부 · 2026-09 · 판촉비(5200) — "추석 프로모션 집행" · 근거 ID reason-41-판촉비' in reply
    assert "[REF-02] 1사업부 · 2026-09 · 물류비(5200) · 근거 ID reason-42-물류비" in reply


def test_render_reply_text_puts_ref_lines_last_so_older_fe_parser_keeps_them() -> None:
    """REF·DATA가 함께 있으면 DATA 줄을 위, REF 줄을 맨 끝에 둔다.

    FE 각주 파서는 끝 줄부터 위로 읽다 모르는 줄에서 멈추므로, DATA 표기를 모르는 FE에서도 REF 출처가 남는다.
    """
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="요약입니다.",
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=(),
            citations=(_sample_citation(ref_alias="REF-01", doc_id="reason-41-판촉비"),),
            data_sources=(
                DataSourceItem(org_name="1사업부", account_code="5200", account_name="판촉비",
                               year_month="2026-09", approval_status=ApprovalStatus.APPROVED),
            ),
        ),
    )

    reply = render_reply_text(resp)

    assert reply.endswith(
        "출처\n[DATA-01] 1사업부 · 2026-09 · 판촉비(5200)\n"
        "[REF-01] 1사업부 · 2026-09 · 판촉비(5200) · 근거 ID reason-41-판촉비"
    )


def _long_answer(*, summary: str = "요약입니다.", findings: int = 0, data: int = 0, refs: int = 2) -> FinalQnAResponse:
    return FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary=summary,
            base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=tuple(
                FindingItem(category=FindingCategory.VARIANCE_DRIVER, text=f"이동통신사업부 계정{i:03d}(2026-09): +12.34억원", citation_ids=())
                for i in range(findings)
            ),
            citations=tuple(
                _sample_citation(ref_alias=f"REF-{i:02d}", doc_id=f"reason-{i}-판촉비", excerpt="추석 프로모션 집행 확대")
                for i in range(1, refs + 1)
            ),
            data_sources=tuple(
                DataSourceItem(org_name="이동통신사업부", account_code=f"{5000 + i}", account_name=f"계정{i:03d}",
                               year_month="2026-09", approval_status=ApprovalStatus.APPROVED)
                for i in range(data)
            ),
        ),
    )


def test_long_answer_keeps_reply_within_ax_limit_and_all_ref_lines() -> None:
    """AX 8,000자 잘림 전에 답을 줄이되, REF 출처 줄은 모두 맨 끝에 온전히 남긴다."""
    reply = render_reply_text(_long_answer(findings=360, data=120, refs=3))

    assert len(reply) <= qna.service.REPLY_CHAR_BUDGET
    assert reply.endswith("[REF-03] 1사업부 · 2026-09 · 판촉비(5200) — \"추석 프로모션 집행 확대\" · 근거 ID reason-3-판촉비")
    assert all(f"[REF-{i:02d}]" in reply for i in (1, 2, 3))
    assert "이동통신사업부 · 2026-09 · 계정009(5009)\n[DATA] 외 110건\n[REF-01] " in reply
    assert "[DATA-11]" not in reply
    assert "답 길이 제한으로 생략했습니다" in reply


def test_long_ledger_sources_are_capped_before_findings_are_cut() -> None:
    """DATA 줄만 길면 앞 10줄 + `[DATA] 외 M건`(FE 안내 글자 형식)으로 줄이고, 본문 줄은 그대로 둔다."""
    reply = render_reply_text(_long_answer(findings=5, data=300))

    assert len(reply) <= qna.service.REPLY_CHAR_BUDGET
    assert "\n[DATA] 외 290건\n" in reply
    assert "이동통신사업부 계정004(2026-09)" in reply
    assert "생략했습니다" not in reply


def test_short_answer_is_not_trimmed() -> None:
    """길이 제한 안이면 DATA 줄을 줄이지 않는다."""
    reply = render_reply_text(_long_answer(findings=3, data=12))

    assert "[DATA-12] " in reply and "[DATA] 외" not in reply


def test_oversized_summary_is_cut_but_ref_lines_stay_whole() -> None:
    """요약만으로 넘치면 요약을 줄 단위로 줄이고, "출처" 제목과 REF 줄은 그대로 둔다."""
    summary = "\n".join(f"{i:04d} [REF-01] " + "가" * 80 for i in range(200))

    reply = render_reply_text(_long_answer(summary=summary, refs=2))

    assert len(reply) <= qna.service.REPLY_CHAR_BUDGET
    assert "\n\n출처\n[REF-01] " in reply
    assert reply.endswith("· 근거 ID reason-2-판촉비")
    assert all(line.endswith("가" * 80) for line in reply.split("\n\n")[0].split("\n"))
