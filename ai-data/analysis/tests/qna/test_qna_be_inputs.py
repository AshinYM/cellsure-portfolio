"""4.6.6(CELL-191) BE 응답 → QnA 입력 변환 함수 ①(`qna/be_inputs.py`) 단위 테스트."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from contracts import ApprovalStatus, SheetType, ValueType
from llm_client import LLMClient
from qna.be_inputs import (
    CLARIFY_HEADER,
    build_qna_request,
    build_user_query,
    parse_krw_thousand_amount,
)
from qna.orchestrator import QUERY_YEAR_MONTH_RE, AgentTurnDecision
from qna.schemas import ClarificationPayload, ClarificationSlot, QnARequestContext, ResponseType
from qna.service import run_qna_request

# origin/main OrganizationResponse(ApiAuth06Response) + mock_data/qna_eval_v1 합성 조직명
_MOCK_ORGS_RESPONSE: dict[str, Any] = {
    "success": True,
    "data": [
        {"organization_id": 101, "organization_key": "ORG_A", "organization_name": "1사업부"},
        {"organization_id": 102, "organization_key": "ORG_B", "organization_name": "2사업부"},
        {"organization_id": 103, "organization_key": "ORG_C", "organization_name": "3사업부"},
    ],
    "error": None,
    "meta": {},
}

# origin/main CycleResponse
_MOCK_CYCLE_RESPONSE: dict[str, Any] = {
    "success": True,
    "data": {
        "collection_cycle_id": 12,
        "collection_cycle_planning_year": 2026,
        "collection_cycle_collection_month": "2026-09-01",
        "collection_cycle_status": "OPEN",
    },
    "error": None,
    "meta": {},
}

# origin/main AggregateResponse (원장 1001 승인됨, 원장 1002 미승인)
_MOCK_AGGREGATES_RESPONSE: dict[str, Any] = {
    "success": True,
    "data": {
        "used_versions": [
            {
                "ledger": {
                    "ledger_id": 1001,
                    "organization_id": 101,
                    "template_id": 1,
                    "ledger_planning_year": 2026,
                    "current_review_event_id": 5001,
                    "ledger_name": "1사업부 손익원장",
                },
                "review_event": {
                    "review_event_id": 5001,
                    "document_version_id": 3001,
                    "parse_run_id": 4001,
                },
                "version": {
                    "document_version_id": 3001,
                    "ledger_id": 1001,
                    "document_version_version_no": 2,
                },
            },
            {
                "ledger": {
                    "ledger_id": 1002,
                    "organization_id": 102,
                    "template_id": 1,
                    "ledger_planning_year": 2026,
                    "current_review_event_id": None,
                    "ledger_name": "2사업부 미승인원장",
                },
                "review_event": None,
                "version": None,
            },
        ],
        "values": [],
        "adjustment_set": None,
        "organization_values": [
            {
                "ledger_id": 1001,
                "period_month": "2026-09",
                "account_key": "상품매출",
                "value_type": "PLAN",
                "approved_amount": "1000000.00",
            },
            {
                "ledger_id": 1001,
                "period_month": "2026-09",
                "account_key": "상품매출",
                "value_type": "ACTUAL",
                "approved_amount": "1120000",
            },
            {
                "ledger_id": 1001,
                "period_month": "2026-09",
                "account_key": "판촉비",
                "value_type": "PLAN",
                "approved_amount": "80000.00",
            },
            {
                "ledger_id": 1001,
                "period_month": "2026-09",
                "account_key": "판촉비",
                "value_type": "ACTUAL",
                "approved_amount": "100000.00",
            },
            # 미승인 원장(1002)의 값은 건너뛰어야 한다.
            {
                "ledger_id": 1002,
                "period_month": "2026-09",
                "account_key": "판촉비",
                "value_type": "ACTUAL",
                "approved_amount": "999999",
            },
        ],
    },
    "error": None,
    "meta": {},
}

# origin/main GridResponse
_MOCK_GRIDS_RESPONSE: list[dict[str, Any]] = [
    {
        "success": True,
        "data": {
            "document_version_id": 3001,
            "parse_run_id": 4001,
            "sheets": [
                {
                    "version_sheet_id": 10,
                    "parse_run_id": 4001,
                    "version_sheet_sheet_name": "매출_세부_IFRS15後",
                    "version_sheet_sheet_order": 1,
                    "version_sheet_sheet_role": "DETAIL",
                },
                {
                    "version_sheet_id": 11,
                    "parse_run_id": 4001,
                    "version_sheet_sheet_name": "OpEx_세부_IFRS15後",
                    "version_sheet_sheet_order": 2,
                    "version_sheet_sheet_role": "DETAIL",
                },
            ],
            "rows": [
                {
                    "data_row_id": 1,
                    "parse_run_id": 4001,
                    "version_sheet_id": 10,
                    "organization_id": 101,
                    "data_row_account_key": "상품매출",
                },
                {
                    "data_row_id": 2,
                    "parse_run_id": 4001,
                    "version_sheet_id": 11,
                    "organization_id": 101,
                    "data_row_account_key": "판촉비",
                },
            ],
            "cells": [],
        },
        "error": None,
        "meta": {},
    }
]

# origin/main ReasonView 목록 (/gap-analysis/reasons)
_MOCK_REASONS_RESPONSE: dict[str, Any] = {
    "success": True,
    "data": [
        {
            "reason": {"gap_reason_id": 7001, "document_version_id": 3001, "app_user_id": 5},
            "revisions": [
                {
                    "reason_revision_id": 8001,
                    "gap_reason_id": 7001,
                    "reason_revision_revision_no": 1,
                    "reason_revision_reason_kind": "ORIGINAL",
                    "reason_revision_content": "추석 프로모션 집행으로 판촉비 증가",
                    "reason_revision_submitted_at": "2026-10-02T09:00:00+09:00",
                },
                {
                    "reason_revision_id": 8002,
                    "gap_reason_id": 7001,
                    "reason_revision_revision_no": 2,
                    "reason_revision_reason_kind": "PLANNING",
                    "reason_revision_content": "경영기획 정리본(account_amounts 기준과 분리)",
                    "reason_revision_submitted_at": "2026-10-03T10:00:00+09:00",
                },
            ],
            "links": [{"reason_gap_id": 9001, "reason_revision_id": 8001, "gap_cell_id": 6001}],
            "account_amounts": [
                {"data_row_account_key": "판촉비", "amount": "20000.00"},
            ],
        },
        # 승인본 목록에 없는 미승인 버전(3999) 소명은 제외되어야 한다.
        {
            "reason": {"gap_reason_id": 7002, "document_version_id": 3999, "app_user_id": 6},
            "revisions": [
                {
                    "reason_revision_id": 8003,
                    "gap_reason_id": 7002,
                    "reason_revision_revision_no": 1,
                    "reason_revision_reason_kind": "ORIGINAL",
                    "reason_revision_content": "미승인 버전 소명",
                    "reason_revision_submitted_at": "2026-10-02T09:00:00+09:00",
                }
            ],
            "links": [],
            "account_amounts": [{"data_row_account_key": "판촉비", "amount": "5000"}],
        },
    ],
    "error": None,
    "meta": {},
}


def _be_payload(
    orgs_response: dict[str, Any] | None = None,
    *,
    cycle: Any = ...,
    include_data: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "organizations": _MOCK_ORGS_RESPONSE if orgs_response is None else orgs_response,
    }
    if cycle is ...:
        payload["cycle"] = _MOCK_CYCLE_RESPONSE
    elif cycle is not None:
        payload["cycle"] = cycle
    if include_data:
        payload["aggregates"] = _MOCK_AGGREGATES_RESPONSE
        payload["grids"] = _MOCK_GRIDS_RESPONSE
        payload["gap_analysis_reasons"] = _MOCK_REASONS_RESPONSE
    return payload


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("267800", 267800),
        ("267800.00", 267800),
        (" 267800.0 ", 267800),
        ("0", 0),
        ("0.00", 0),
        ("-1500", -1500),
        ("-1500.00", -1500),
    ],
)
def test_parse_krw_thousand_amount_accepts_exact_integers(raw: str, expected: int) -> None:
    """천원 단위 정수 문자열(소수점 이하 0 포함)은 정확히 int로 변환한다."""
    result = parse_krw_thousand_amount(raw)
    assert type(result) is int
    assert result == expected


@pytest.mark.parametrize(
    "raw",
    [
        "267800.5",
        "-267800.5",
        "267800.01",
        "",
        "   ",
        "1e3",
        "2.678e5",
        "1E+3",
        "abc",
        "NaN",
        "Infinity",
        "-Infinity",
        "1_000",
        "1,000",
    ],
)
def test_parse_krw_thousand_amount_rejects_fractional_empty_exp_and_non_numeric(raw: str) -> None:
    """소수 잔여분·빈 값·지수 표기·숫자 아닌 값은 임의 반올림 없이 예외를 발생시킨다."""
    with pytest.raises(ValueError):
        parse_krw_thousand_amount(raw)


@pytest.mark.parametrize("raw", [None, 267800, 267800.0, True])
def test_parse_krw_thousand_amount_rejects_non_string(raw: Any) -> None:
    """문자열이 아닌 입력은 TypeError로 거절한다."""
    with pytest.raises(TypeError):
        parse_krw_thousand_amount(raw)


def test_build_user_query_combines_on_clarify_and_excludes_reply_example_date() -> None:
    """직전 응답이 CLARIFY이면 직전 질문+이번 질문만 합치고, 예시 날짜가 든 답변 본문은 절대 넣지 않는다."""
    history = [
        {
            "message": "1사업부 판촉비 원인은?",
            "reply_text": f"{CLARIFY_HEADER} 정확한 조회를 위해 기준 연월(예: 2026-09)을 지정해 주세요.",
            "response_type": "CLARIFY",
        }
    ]
    user_query = build_user_query("판촉비 세부 내역만", history)

    assert user_query == "1사업부 판촉비 원인은? 판촉비 세부 내역만"
    assert "2026-09" not in user_query
    assert CLARIFY_HEADER not in user_query
    assert QUERY_YEAR_MONTH_RE.search(user_query) is None


def test_build_user_query_preserves_original_question_across_two_stage_clarify() -> None:
    """연월 → 조직 2단 연속 되묻기에서도 최초 사용자 질문이 유실되지 않고 시간순으로 합쳐진다."""
    history = [
        {
            "message": "지난달 매출 알려줘",
            "reply_text": "지난달 매출은 10억원입니다.",
            "response_type": "ANSWER",
        },
        {
            "message": "판촉비 변동 원인은?",
            "reply_text": "정확한 조회를 위해 기준 연월(예: 2026-09)을 지정해 주세요.",
            "response_type": "CLARIFY",
        },
        {
            "message": "2026-09",
            "reply_text": "정확한 조회를 위해 대상 조직을 지정해 주세요.",
            "response_type": "CLARIFY",
        },
    ]
    user_query = build_user_query("1사업부", history)
    assert user_query == "판촉비 변동 원인은? 2026-09 1사업부"
    assert "지난달 매출" not in user_query


def test_build_user_query_supports_header_fallback_when_response_type_omitted() -> None:
    """BE history에 response_type이 아직 없을 때는 CLARIFY_HEADER 접두사로 되묻기를 판정한다."""
    history = [
        {
            "message": "1사업부 판촉비 원인은?",
            "reply_text": f"{CLARIFY_HEADER} 기준 연월(예: 2026-09)을 지정해 주세요.",
        }
    ]
    assert build_user_query("판촉비만", history) == "1사업부 판촉비 원인은? 판촉비만"


def test_build_user_query_uses_only_current_message_when_not_clarify() -> None:
    """직전 응답이 되묻기가 아니거나 이력이 없으면 이번 message만 사용한다."""
    history = [
        {
            "message": "2026년 8월 1사업부 매출 알려줘",
            "reply_text": "2026년 8월 1사업부 매출은 10억원입니다. [REF-01]",
            "response_type": "ANSWER",
        }
    ]
    assert build_user_query("2026년 9월 2사업부 판촉비는?", history) == "2026년 9월 2사업부 판촉비는?"
    assert build_user_query("2026년 9월 2사업부 판촉비는?", []) == "2026년 9월 2사업부 판촉비는?"


def test_build_qna_request_matches_org_names_with_numeric_organization_ids() -> None:
    """OpenAPI OrganizationResponse(숫자 organization_id)에서 조직명을 대조해 문자열 ID로 변환한다."""
    ctx_single, _ = build_qna_request(
        _be_payload(),
        "2026년 9월 1사업부 판촉비 변동 원인은?",
        [],
        "user-1",
    )
    assert isinstance(ctx_single, QnARequestContext)
    assert ctx_single.allowed_org_ids == frozenset({"101", "102", "103"})
    assert ctx_single.requested_org_ids == ("101",)
    assert ctx_single.base_version_id == "cycle-12-2026-09-approved"
    assert ctx_single.can_view_unapproved is False
    assert ctx_single.include_unapproved is False

    ctx_multi, _ = build_qna_request(
        _be_payload(),
        "2026년 9월 1사업부랑 3사업부 비교해줘",
        [],
        "user-1",
    )
    assert ctx_multi.requested_org_ids == ("101", "103")


def test_build_qna_request_reads_organizations_without_response_envelope() -> None:
    """BE 클라이언트가 봉투({"data": ...})를 벗긴 조직 목록을 넘겨도 다른 키처럼 그대로 읽는다(#609 피드백)."""
    ctx, _ = build_qna_request(
        _be_payload(orgs_response=_MOCK_ORGS_RESPONSE["data"]),
        "2026년 9월 1사업부 판촉비 변동 원인은?",
        [],
        "user-1",
    )
    assert ctx.allowed_org_ids == frozenset({"101", "102", "103"})
    assert ctx.requested_org_ids == ("101",)


def test_build_qna_request_avoids_substring_collision_and_defaults_to_empty_when_unmatched() -> None:
    """부분 문자열('사업부' vs '1사업부') 오탐을 막고, 조직명이 없으면 빈 튜플을 반환한다."""
    orgs = {
        "success": True,
        "data": [
            {"organization_id": 100, "organization_name": "사업부"},
            {"organization_id": 101, "organization_name": "1사업부"},
            {"organization_id": 102, "organization_name": "2사업부"},
        ],
        "error": None,
        "meta": {},
    }
    ctx_longest, _ = build_qna_request(_be_payload(orgs), "2026년 9월 1사업부 매출은?", [], "user-1")
    assert ctx_longest.requested_org_ids == ("101",)

    ctx_none, _ = build_qna_request(_be_payload(), "2026년 9월 전사 매출 알려줘", [], "user-1")
    assert ctx_none.requested_org_ids == ()
    assert ctx_none.allowed_org_ids == frozenset({"101", "102", "103"})


@pytest.mark.parametrize(
    "bad_cycle",
    [
        None,
        {"name": "2026-09"},  # CycleResponse 명세에 없는 키는 거절
        {"collection_cycle_id": 12},
        {"collection_cycle_collection_month": "2026-09-01"},
    ],
)
def test_build_qna_request_rejects_missing_or_invalid_cycle_fail_closed(bad_cycle: Any) -> None:
    """CycleResponse 필수 키가 없거나 형식이 잘못되면 Fail-Closed로 ValueError를 발생시킨다."""
    with pytest.raises(ValueError):
        build_qna_request(_be_payload(cycle=bad_cycle), "2026년 9월 1사업부 매출은?", [], "user-1")


def test_build_qna_request_converts_aggregates_grids_and_reasons_to_contracts() -> None:
    """BE AggregateResponse·GridResponse·ReasonView를 MonthlyPnl·ExplanationDoc으로 변환하고 승인본만 남긴다."""
    ctx, kwargs = build_qna_request(
        _be_payload(include_data=True),
        "2026년 9월 1사업부 판촉비 변동 원인은?",
        [],
        "user-1",
    )

    pnl = kwargs["monthly_pnl"]
    assert len(pnl) == 2  # 미승인 원장(1002) 제외
    by_acc = {row.account_code: row for row in pnl}

    rev = by_acc["상품매출"]
    assert rev.org_id == "101"
    assert rev.org_name == "1사업부"
    assert rev.sheet_type is SheetType.REVENUE
    assert rev.value_type is ValueType.ACTUAL
    assert rev.base_amount == 1_000_000
    assert rev.curr_amount == 1_120_000
    assert rev.gap_amount == 120_000
    assert rev.gap_rate == Decimal("0.1200")

    opex = by_acc["판촉비"]
    assert opex.sheet_type is SheetType.OPEX
    assert opex.base_amount == 80_000
    assert opex.curr_amount == 100_000
    assert opex.gap_amount == 20_000
    assert opex.gap_rate == Decimal("0.2500")

    docs = kwargs["explanations"]
    assert len(docs) == 1  # 미승인 버전(3999) 소명 제외
    doc = docs[0]
    assert doc.doc_id == "reason-7001-판촉비"
    assert doc.text == "추석 프로모션 집행으로 판촉비 증가"  # 제출된 ORIGINAL만 채택(PLANNING·미제출 초안 제외)
    assert doc.metadata.org_id == "101"
    assert doc.metadata.org_name == "1사업부"
    assert doc.metadata.sheet_type is SheetType.OPEX
    assert doc.metadata.year_month == "2026-09"
    assert doc.metadata.gap_amount == 20_000
    assert doc.metadata.approval_status is ApprovalStatus.APPROVED

    # base_version_id 일치 검증(verifier.py 484행)
    assert kwargs["version_pnl_map"] == {ctx.base_version_id: pnl}
    assert kwargs["version_approval_statuses"] == {ctx.base_version_id: ApprovalStatus.APPROVED}


def test_build_qna_request_skips_null_amounts_and_unmapped_grid_rows_fail_closed() -> None:
    """approved_amount=None, amount=None(손익 미존재), grid 미매핑('매출원가') 행은 추측·0 생성 없이 제외한다."""
    payload = _be_payload(include_data=True)
    # 1) approved_amount=None 행과 grid에 없는 '매출원가' 행 추가
    payload["aggregates"] = {
        "success": True,
        "data": {
            **_MOCK_AGGREGATES_RESPONSE["data"],
            "organization_values": [
                *_MOCK_AGGREGATES_RESPONSE["data"]["organization_values"],
                {
                    "ledger_id": 1001,
                    "period_month": "2026-09",
                    "account_key": "판촉비",
                    "value_type": "ESTIMATE",
                    "approved_amount": None,
                },
                {
                    "ledger_id": 1001,
                    "period_month": "2026-09",
                    "account_key": "매출원가",
                    "value_type": "ACTUAL",
                    "approved_amount": "50000",
                },
            ],
        },
    }
    # 2) grid에는 있으나 손익에 없는 '물류비'에 amount=None 소명 추가
    payload["grids"] = [
        {
            "success": True,
            "data": {
                **_MOCK_GRIDS_RESPONSE[0]["data"],
                "rows": [
                    *_MOCK_GRIDS_RESPONSE[0]["data"]["rows"],
                    {
                        "data_row_id": 3,
                        "parse_run_id": 4001,
                        "version_sheet_id": 11,
                        "organization_id": 101,
                        "data_row_account_key": "물류비",
                    },
                ],
            },
        }
    ]
    payload["gap_analysis_reasons"] = {
        "success": True,
        "data": [
            {
                **_MOCK_REASONS_RESPONSE["data"][0],
                "account_amounts": [
                    {"data_row_account_key": "판촉비", "amount": "20000.00"},
                    {"data_row_account_key": "물류비", "amount": None},
                ],
            }
        ],
    }

    _, kwargs = build_qna_request(payload, "2026년 9월 1사업부 현황 알려줘", [], "user-1")
    pnl_accounts = {r.account_code for r in kwargs["monthly_pnl"]}
    assert "매출원가" not in pnl_accounts
    assert pnl_accounts == {"상품매출", "판촉비"}

    doc_accounts = [d.metadata.account_code for d in kwargs["explanations"]]
    assert doc_accounts == ["판촉비"]


def test_build_qna_request_excludes_reason_when_latest_original_is_unsubmitted() -> None:
    """최신 ORIGINAL 개정이 미제출이면 본문·금액 개정 불일치를 막기 위해 그 소명 전체를 제외한다."""
    payload = _be_payload(include_data=True)
    payload["gap_analysis_reasons"] = {
        "success": True,
        "data": [
            {
                **_MOCK_REASONS_RESPONSE["data"][0],
                "revisions": [
                    *_MOCK_REASONS_RESPONSE["data"][0]["revisions"],
                    {
                        "reason_revision_id": 8004,
                        "gap_reason_id": 7001,
                        "reason_revision_revision_no": 3,
                        "reason_revision_reason_kind": "ORIGINAL",
                        "reason_revision_content": "작성 중 초안",
                        "reason_revision_submitted_at": None,
                    },
                ],
            }
        ],
    }
    _, kwargs = build_qna_request(payload, "2026년 9월 1사업부 판촉비 원인은?", [], "user-1")
    assert kwargs["explanations"] == ()


def test_build_qna_request_raises_when_org_values_exist_but_grids_missing() -> None:
    """organization_values가 존재하는데 grid 매핑이 비어 있으면 조용히 0건을 내지 않고 ValueError를 발생시킨다."""
    payload = _be_payload(include_data=True)
    payload["grids"] = []
    with pytest.raises(ValueError):
        build_qna_request(payload, "2026년 9월 1사업부 현황 알려줘", [], "user-1")


def test_build_qna_request_plan_null_excludes_cell_while_missing_plan_keeps_base_zero() -> None:
    """PLAN approved_amount=None인 칸은 제외하고, PLAN 행 자체가 없는 신규 계정은 base=0(AD-01)으로 유지한다."""
    payload = _be_payload(include_data=True)
    payload["grids"] = [
        {
            "success": True,
            "data": {
                **_MOCK_GRIDS_RESPONSE[0]["data"],
                "rows": [
                    *_MOCK_GRIDS_RESPONSE[0]["data"]["rows"],
                    {
                        "data_row_id": 3,
                        "parse_run_id": 4001,
                        "version_sheet_id": 11,
                        "organization_id": 101,
                        "data_row_account_key": "계획미확정비",
                    },
                    {
                        "data_row_id": 4,
                        "parse_run_id": 4001,
                        "version_sheet_id": 11,
                        "organization_id": 101,
                        "data_row_account_key": "신규계정비",
                    },
                ],
            },
        }
    ]
    payload["aggregates"] = {
        "success": True,
        "data": {
            **_MOCK_AGGREGATES_RESPONSE["data"],
            "organization_values": [
                *_MOCK_AGGREGATES_RESPONSE["data"]["organization_values"],
                # PLAN 행이 있지만 approved_amount=None → 칸 제외
                {
                    "ledger_id": 1001,
                    "period_month": "2026-09",
                    "account_key": "계획미확정비",
                    "value_type": "PLAN",
                    "approved_amount": None,
                },
                {
                    "ledger_id": 1001,
                    "period_month": "2026-09",
                    "account_key": "계획미확정비",
                    "value_type": "ACTUAL",
                    "approved_amount": "30000",
                },
                # PLAN 행 자체가 없는 신규 계정 → base_amount=0 유지
                {
                    "ledger_id": 1001,
                    "period_month": "2026-09",
                    "account_key": "신규계정비",
                    "value_type": "ACTUAL",
                    "approved_amount": "50000",
                },
            ],
        },
    }

    _, kwargs = build_qna_request(payload, "2026년 9월 1사업부 현황 알려줘", [], "user-1")
    by_acc = {r.account_code: r for r in kwargs["monthly_pnl"]}

    assert "계획미확정비" not in by_acc
    assert "신규계정비" in by_acc
    new_row = by_acc["신규계정비"]
    assert new_row.base_amount == 0
    assert new_row.curr_amount == 50_000
    assert new_row.gap_amount == 50_000
    assert new_row.gap_rate is None


def test_build_qna_request_kwargs_run_with_run_qna_request_mock_llm() -> None:
    """build_qna_request 반환값(ctx, kwargs)을 그대로 run_qna_request에 넘길 수 있다."""
    history = [
        {
            "message": "1사업부 판촉비 원인은?",
            "reply_text": "정확한 조회를 위해 기준 연월(예: 2026-09)을 지정해 주세요.",
            "response_type": "CLARIFY",
        }
    ]
    ctx, kwargs = build_qna_request(
        _be_payload(include_data=True),
        "2026년 9월 기준으로 알려줘",
        history,
        "user-1",
    )

    assert ctx.requested_org_ids == ("101",)
    assert QUERY_YEAR_MONTH_RE.search(ctx.user_query) is not None

    mock_client = LLMClient(
        use_mock=True,
        mock_structured=lambda prompt, model, sys: AgentTurnDecision(
            action="CLARIFY",
            clarification=ClarificationPayload(
                missing_slots=(ClarificationSlot.ACCOUNT_CODE,),
                question="계정을 지정해 주세요.",
            ),
        ),
    )
    result = run_qna_request(ctx, **kwargs, llm_client=mock_client)
    assert result.response.response_type is ResponseType.CLARIFY


def test_be_inputs_imports_clarify_header_from_service() -> None:
    """be_inputs.CLARIFY_HEADER는 중복 정의 없이 qna.service 원본과 동일 객체여야 한다."""
    from qna import service as qna_service

    assert CLARIFY_HEADER is qna_service.CLARIFY_HEADER
