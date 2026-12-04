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
    extract_requested_year_months,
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


def test_approved_reason_uses_plan_gap_not_previous_version_amount() -> None:
    """승인본 소명 금액도 계획 대비 갭(/aggregates)을 쓴다. account_amounts.amount는 직전 승인본 대비 차액이라 쓰지 않는다."""
    payload = _be_payload(include_data=True)
    payload["gap_analysis_reasons"] = {
        "success": True,
        "data": [
            {
                **_MOCK_REASONS_RESPONSE["data"][0],
                "account_amounts": [
                    {"data_row_account_key": "판촉비", "amount": "-3000"},  # 직전 승인본 대비: 계획 대비(20,000)와 부호·크기 다름
                    {"data_row_account_key": "상품매출", "amount": None},  # 첫 제출·계획 대비 전용 소명
                ],
            }
        ],
    }

    _, kwargs = build_qna_request(payload, "2026년 9월 1사업부 판촉비 원인은?", [], "user-1")

    gaps = {d.metadata.account_code: d.metadata.gap_amount for d in kwargs["explanations"]}
    assert gaps == {"판촉비": 20_000, "상품매출": 120_000}
    assert all(d.metadata.approval_status is ApprovalStatus.APPROVED for d in kwargs["explanations"])


def test_approved_reason_without_plan_gap_is_excluded_even_with_amount() -> None:
    """승인 집계에 계획 대비 갭이 없으면 account_amounts.amount가 있어도 그 승인본 소명은 제외한다(Fail-Closed)."""
    payload = _be_payload(include_data=True)
    payload["aggregates"] = {
        **_MOCK_AGGREGATES_RESPONSE,
        "data": {
            **_MOCK_AGGREGATES_RESPONSE["data"],
            "organization_values": [
                v for v in _MOCK_AGGREGATES_RESPONSE["data"]["organization_values"] if v["account_key"] != "판촉비"
            ],
        },
    }
    # 기본 소명(7001)은 판촉비 amount "20000.00"을 그대로 갖는다.

    _, kwargs = build_qna_request(payload, "2026년 9월 1사업부 판촉비 원인은?", [], "user-1")

    assert kwargs["explanations"] == ()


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


def _submissions(*versions: tuple[int, str | None], org_id: int = 101) -> dict[str, Any]:
    """GET /submissions 응답(Submission 목록) — 버전마다 document_version_workflow_status."""
    return {
        "success": True,
        "data": [
            {
                "ledger": {"ledger_id": 1001, "organization_id": org_id},
                "versions": [
                    {"document_version_id": vid, "document_version_workflow_status": status}
                    for vid, status in versions
                ],
            }
        ],
    }


def _plan_gap_overview(account_key: str = "판촉비", plan: str = "80000.00", current: str = "127600.00") -> dict[str, Any]:
    """GET /gap-analysis?comparison_basis=PLAN 응답(GapOverview) — 검토 대기 제출본(parse_run 4002)의 당월 계획 대비 갭."""
    def _cell(cell_id: int, value_type: str, value: str) -> dict[str, Any]:
        return {
            "cell_value_id": cell_id, "parse_run_id": 4002, "data_row_id": 21,
            "cell_value_period_start": "2026-09-01", "cell_value_period_kind": "MONTH",
            "cell_value_value_type": value_type, "cell_value_value_kind": "AMOUNT",
            "cell_value_normalized_value": value,
        }

    return {
        "success": True,
        "data": {
            "comparisons": [],
            "gaps": [{"gap_cell_id": 6101, "baseline_cell_value_id": 31, "current_cell_value_id": 32}],
            "cells": [_cell(31, "PLAN", plan), _cell(32, "ESTIMATE", current)],
            "rows": [{
                "data_row_id": 21, "parse_run_id": 4002, "version_sheet_id": 11,
                "organization_id": 101, "data_row_account_key": account_key,
            }],
        },
    }


_PENDING_REASON_TEXT = "검토 대기 소명: 외부 추심 위탁 2,960만원 및 법무 1,800만원 증가"


def _pending_be_payload() -> dict[str, Any]:
    payload = _be_payload(include_data=True)
    payload["can_view_unapproved"] = True
    payload["submissions"] = _submissions((3001, "SUPERSEDED"), (2002, "PENDING_REVIEW"))
    payload["gap_analysis_plan"] = _plan_gap_overview()
    payload["gap_analysis_reasons"] = {
        "success": True,
        "data": [
            *_MOCK_REASONS_RESPONSE["data"],
            {
                "reason": {
                    "gap_reason_id": 7002,
                    "document_version_id": 2002,
                    "app_user_id": 201,
                },
                "revisions": [
                    {
                        "reason_revision_id": 8010,
                        "gap_reason_id": 7002,
                        "reason_revision_revision_no": 1,
                        "reason_revision_reason_kind": "ORIGINAL",
                        "reason_revision_content": _PENDING_REASON_TEXT,
                        "reason_revision_submitted_at": "2026-09-26T09:00:00Z",
                    }
                ],
                # amount는 BE 기준상 직전 승인본 대비(PREVIOUS_VS_CURRENT) 차액이라 계획 대비 대사에 쓰지 않는다.
                "account_amounts": [
                    {"data_row_account_key": "판촉비", "amount": "12000"},
                    {"data_row_account_key": "상품매출", "amount": None},
                ],
            },
        ],
    }
    return payload


def _verify(payload: dict[str, Any], requester: str = "planner-1", *, verify: bool = True) -> tuple[QnARequestContext, dict[str, Any]]:
    return build_qna_request(
        payload, "2026년 9월 1사업부 판촉비 소명 검증해줘", [], requester, verify_unapproved_explanations=verify
    )


def test_pending_review_reason_uses_plan_gap_and_separate_unapproved_version() -> None:
    """검토 대기 소명은 /gap-analysis 계획 대비 갭과 대사하고, 그 손익은 별도 미승인 버전으로 둔다."""
    ctx, kwargs = _verify(_pending_be_payload())
    assert ctx.can_view_unapproved is True
    assert ctx.include_unapproved is True
    assert ctx.include_unapproved_reason == "EXPLANATION_VERIFICATION"

    pending_docs = [d for d in kwargs["explanations"] if d.metadata.approval_status is ApprovalStatus.UNAPPROVED]
    assert [d.doc_id for d in pending_docs] == ["reason-7002-판촉비"]  # 계획 대비 갭 없는 상품매출 제외
    assert pending_docs[0].metadata.gap_amount == 47_600  # amount(12000)가 아니라 127,600 - 80,000

    pending_version = "cycle-12-2026-09-pending"
    assert kwargs["version_approval_statuses"] == {
        ctx.base_version_id: ApprovalStatus.APPROVED,
        pending_version: ApprovalStatus.UNAPPROVED,
    }
    [row] = kwargs["version_pnl_map"][pending_version]
    assert (row.org_id, row.account_code, row.base_amount, row.curr_amount, row.gap_amount) == ("101", "판촉비", 80_000, 127_600, 47_600)
    assert row.value_type is ValueType.ESTIMATE
    assert row.sheet_type is SheetType.OPEX
    assert kwargs["monthly_pnl"] == kwargs["version_pnl_map"][ctx.base_version_id]  # 승인본 손익은 그대로


def test_pending_review_reason_verified_end_to_end_through_orchestrator(monkeypatch: pytest.MonkeyPatch) -> None:
    """실제 오케스트레이터 경로: 미승인 버전 Tier-1 조회로 수치 확정 → doc_id 없이 reconcile → 검토 대기 소명이 계획 대비 갭과 일치."""
    import json

    import report_r_prime_builder
    from contracts import ReconciliationStatus

    reports: list[Any] = []
    real_builder = report_r_prime_builder.build_report_r_prime

    def _recording_builder(**call_kwargs: Any) -> Any:
        reports.append(real_builder(**call_kwargs))
        return reports[-1]

    monkeypatch.setattr(report_r_prime_builder, "build_report_r_prime", _recording_builder)
    ctx, kwargs = _verify(_pending_be_payload())
    decisions = [
        AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json=json.dumps(
            {"org_ids": ["101"], "year_month": "2026-09", "account_codes": ["판촉비"], "version_id": "cycle-12-2026-09-pending"})),
        AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify", tool_args_json=json.dumps(
            {"org_id": "101", "account_code": "판촉비", "year_month": "2026-09"})),
        AgentTurnDecision(action="CLARIFY", clarification=ClarificationPayload(
            missing_slots=(ClarificationSlot.ACCOUNT_CODE,), question="계속할까요?")),
    ]
    slot_items = [
        {"placeholder_id": f"DOC_01:AMT_0{i}", "structural_cue": f"DOC_01:AMT_0{i}", "direction": "INCREASE",
         "is_duplicate_or_subtotal": False, "parent_placeholder_id": None, "impact_nature": "일회성",
         "expected_reversal_month": None}
        for i in (1, 2)
    ]
    other_responses = [
        {"items": slot_items},
        {"evidence_quote": "외부 추심 위탁", "is_tautology": False, "is_vague_cause": False, "reasoning": "구체적 원인"},
    ]

    def _handler(prompt: str, schema: Any, system_prompt: str | None) -> Any:
        if schema is AgentTurnDecision:
            return decisions.pop(0)
        return schema.model_validate(other_responses.pop(0))

    result = run_qna_request(ctx, **kwargs, llm_client=LLMClient(use_mock=True, mock_structured=_handler, max_calls=10))

    assert result.deferred_dependency_count == 0  # 첫 제출·재제출 모두 미승인 버전 수치로 Tier-2가 열린다
    assert result.tool_calls[:2] == ("get_pnl_version_data", "reconcile_explanation_and_classify")
    assert result.tool_outcomes[:2] == ("get_pnl_version_data:OK:4:1", "reconcile_explanation_and_classify:OK:4:1")
    [report] = reports
    assert report.doc_id == "reason-7002-판촉비"  # doc_id 없이도 구 승인본(7001)이 아니라 검토 대기 소명
    assert report.approval_status is ApprovalStatus.UNAPPROVED
    assert report.reconciliation.target_gap == 47_600  # 승인본 갭(20,000)·amount(12,000)가 아니라 계획 대비 갭
    assert report.reconciliation.status is ReconciliationStatus.MATCHED  # 2,960만원 + 1,800만원 = 47,600천원


def test_pending_review_fallback_without_approved_rows_or_version_id_through_orchestrator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """실제 오케스트레이터 경로: 승인본 행 0건 + version_id 생략 → -pending 자동 폴백으로 Tier-1 확정 → Tier-2 reconcile MATCHED."""
    import json

    import report_r_prime_builder
    from contracts import ReconciliationStatus

    reports: list[Any] = []
    real_builder = report_r_prime_builder.build_report_r_prime

    def _recording_builder(**call_kwargs: Any) -> Any:
        reports.append(real_builder(**call_kwargs))
        return reports[-1]

    monkeypatch.setattr(report_r_prime_builder, "build_report_r_prime", _recording_builder)
    payload = _pending_be_payload()
    payload["aggregates"] = {
        **payload["aggregates"],
        "data": {**payload["aggregates"]["data"], "organization_values": []},
    }
    ctx, kwargs = _verify(payload)
    assert kwargs["monthly_pnl"] == ()
    assert "cycle-12-2026-09-pending" in kwargs["version_pnl_map"]

    decisions = [
        AgentTurnDecision(
            action="CALL_TOOL",
            tool_name="get_pnl_version_data",
            tool_args_json=json.dumps({"org_ids": ["101"], "year_month": "2026-09", "account_codes": ["판촉비"]}),
        ),
        AgentTurnDecision(
            action="CALL_TOOL",
            tool_name="reconcile_explanation_and_classify",
            tool_args_json=json.dumps({"org_id": "101", "account_code": "판촉비", "year_month": "2026-09"}),
        ),
        AgentTurnDecision(
            action="CLARIFY",
            clarification=ClarificationPayload(
                missing_slots=(ClarificationSlot.ACCOUNT_CODE,), question="계속할까요?"
            ),
        ),
    ]
    slot_items = [
        {"placeholder_id": f"DOC_01:AMT_0{i}", "structural_cue": f"DOC_01:AMT_0{i}", "direction": "INCREASE",
         "is_duplicate_or_subtotal": False, "parent_placeholder_id": None, "impact_nature": "일회성",
         "expected_reversal_month": None}
        for i in (1, 2)
    ]
    other_responses = [
        {"items": slot_items},
        {"evidence_quote": "외부 추심 위탁", "is_tautology": False, "is_vague_cause": False, "reasoning": "구체적 원인"},
    ]

    def _handler(prompt: str, schema: Any, system_prompt: str | None) -> Any:
        if schema is AgentTurnDecision:
            return decisions.pop(0)
        return schema.model_validate(other_responses.pop(0))

    result = run_qna_request(ctx, **kwargs, llm_client=LLMClient(use_mock=True, mock_structured=_handler, max_calls=10))

    assert result.deferred_dependency_count == 0
    assert result.tool_calls[:2] == ("get_pnl_version_data", "reconcile_explanation_and_classify")
    assert result.tool_outcomes[:2] == ("get_pnl_version_data:OK:4:1", "reconcile_explanation_and_classify:OK:4:1")
    [report] = reports
    assert report.doc_id == "reason-7002-판촉비"
    assert report.approval_status is ApprovalStatus.UNAPPROVED
    assert report.reconciliation.target_gap == 47_600
    assert report.reconciliation.status is ReconciliationStatus.MATCHED


def test_pending_reasons_closed_without_explicit_verification_request() -> None:
    """경영기획이라도 호출자가 소명 검증 요청으로 명시하지 않으면 일반 질문에 미승인 소명·손익을 열지 않는다."""
    ctx, kwargs = _verify(_pending_be_payload(), verify=False)
    assert ctx.can_view_unapproved is True
    assert ctx.include_unapproved is False
    assert ctx.include_unapproved_reason is None
    assert all(d.metadata.approval_status is ApprovalStatus.APPROVED for d in kwargs["explanations"])
    assert list(kwargs["version_pnl_map"]) == [ctx.base_version_id]


def test_org_user_never_receives_pending_review_reasons() -> None:
    """조직 담당자(can_view_unapproved=False/미지정) 요청에는 검토 대기 소명이 절대 포함되지 않는다."""
    for flag in (False, None):
        payload = _pending_be_payload()
        if flag is None:
            payload.pop("can_view_unapproved")
        else:
            payload["can_view_unapproved"] = False
        ctx, kwargs = _verify(payload, "org-user-1")
        assert ctx.can_view_unapproved is False
        assert ctx.include_unapproved is False
        assert ctx.include_unapproved_reason is None
        assert all(d.metadata.approval_status is ApprovalStatus.APPROVED for d in kwargs["explanations"])
        assert all(d.doc_id != "reason-7002-판촉비" for d in kwargs["explanations"])


def test_approved_only_behavior_unchanged_when_no_pending_versions() -> None:
    """승인본만 있을 때는 검증 요청이어도 include_unapproved=False로 기존 동작이 유지된다."""
    payload = _be_payload(include_data=True)
    payload["can_view_unapproved"] = True
    payload["submissions"] = _submissions((3001, "APPROVED"))

    ctx, kwargs = _verify(payload)
    assert ctx.can_view_unapproved is True
    assert ctx.include_unapproved is False
    assert ctx.include_unapproved_reason is None
    assert len(kwargs["explanations"]) == 1
    assert kwargs["explanations"][0].metadata.approval_status is ApprovalStatus.APPROVED


def test_submissions_keep_approved_version_status() -> None:
    """승인본으로 쓰인 버전(3001)은 PENDING_REVIEW로 와도 APPROVED를 유지한다."""
    payload = _be_payload(include_data=True)
    payload["can_view_unapproved"] = True
    payload["submissions"] = _submissions((3001, "PENDING_REVIEW"))
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is False
    assert [d.metadata.approval_status for d in kwargs["explanations"]] == [ApprovalStatus.APPROVED]


@pytest.mark.parametrize("status_value", ["", None, "REJECTED", "SUPERSEDED", "APPROVED"])
def test_versions_without_pending_review_workflow_status_are_excluded(status_value: str | None) -> None:
    """document_version_workflow_status가 PENDING_REVIEW가 아니거나 비었으면 검토 대기로 받지 않는다(Fail-Closed)."""
    payload = _pending_be_payload()
    payload["submissions"] = _submissions((2002, status_value))
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is False
    assert all(d.metadata.approval_status is ApprovalStatus.APPROVED for d in kwargs["explanations"])


def test_pending_version_of_org_outside_allowed_scope_is_ignored() -> None:
    """권한 범위(organizations) 밖 조직의 검토 대기 버전은 받지 않는다."""
    payload = _pending_be_payload()
    payload["submissions"] = _submissions((2002, "PENDING_REVIEW"), org_id=999)
    payload["gap_analysis_plan"]["data"]["rows"][0]["organization_id"] = 999
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is False
    assert list(kwargs["version_pnl_map"]) == [ctx.base_version_id]


def test_duplicate_plan_gaps_for_same_account_are_excluded() -> None:
    """같은 (조직, 계정)에 계획 대비 갭이 2건이면 어느 갭이 소명 대상인지 알 수 없으므로 검토 대기 손익·소명에서 뺀다."""
    payload = _pending_be_payload()
    overview = payload["gap_analysis_plan"]["data"]
    overview["gaps"].append({"gap_cell_id": 6102, "baseline_cell_value_id": 31, "current_cell_value_id": 32})
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is False
    assert list(kwargs["version_pnl_map"]) == [ctx.base_version_id]


def test_plan_gap_with_mismatched_delta_is_excluded() -> None:
    """BE 차이값(gap_cell_delta_value)이 현재 - 계획과 다르면 어느 값이 맞는지 알 수 없으므로 뺀다(explanation_audit_inputs와 같은 규칙)."""
    payload = _pending_be_payload()
    payload["gap_analysis_plan"]["data"]["gaps"][0]["gap_cell_delta_value"] = "47599.00"
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is False
    assert list(kwargs["version_pnl_map"]) == [ctx.base_version_id]

    payload["gap_analysis_plan"]["data"]["gaps"][0]["gap_cell_delta_value"] = "47600.00"
    ctx, _ = _verify(payload)
    assert ctx.include_unapproved is True


def _two_pending_orgs_payload() -> dict[str, Any]:
    """조직 101(버전 2002)과 102(버전 2005)가 함께 검토 대기인 회차."""
    payload = _pending_be_payload()
    payload["submissions"]["data"].append(_submissions((2005, "PENDING_REVIEW"), org_id=102)["data"][0])
    overview = payload["gap_analysis_plan"]["data"]
    overview["rows"].append({**overview["rows"][0], "data_row_id": 22, "organization_id": 102})
    overview["cells"] += [
        {**overview["cells"][0], "cell_value_id": 41, "data_row_id": 22, "cell_value_normalized_value": "10000"},
        {**overview["cells"][1], "cell_value_id": 42, "data_row_id": 22, "cell_value_normalized_value": "15000"},
    ]
    overview["gaps"].append({"gap_cell_id": 6103, "baseline_cell_value_id": 41, "current_cell_value_id": 42})
    payload["gap_analysis_reasons"]["data"].append({
        "reason": {"gap_reason_id": 7005, "document_version_id": 2005, "app_user_id": 202},
        "revisions": [{
            "reason_revision_id": 8020, "gap_reason_id": 7005, "reason_revision_revision_no": 1,
            "reason_revision_reason_kind": "ORIGINAL", "reason_revision_content": "2사업부 판촉비 500만원 증가",
            "reason_revision_submitted_at": "2026-09-27T09:00:00Z",
        }],
        "account_amounts": [{"data_row_account_key": "판촉비", "amount": None}],
    })
    return payload


def _pending_doc_ids(kwargs: dict[str, Any]) -> list[str]:
    return sorted(d.doc_id for d in kwargs["explanations"] if d.metadata.approval_status is ApprovalStatus.UNAPPROVED)


def test_without_target_version_all_pending_versions_open() -> None:
    """대상 버전을 지정하지 않은 검증 요청(a2a 임시 2안)은 회차의 검토 대기 버전을 모두 연다."""
    ctx, kwargs = _verify(_two_pending_orgs_payload())
    assert ctx.include_unapproved is True
    assert _pending_doc_ids(kwargs) == ["reason-7002-판촉비", "reason-7005-판촉비"]


@pytest.mark.parametrize("target", ["2002", 2002])
def test_target_version_opens_only_that_pending_version(target: Any) -> None:
    """verify_document_version_id가 있으면 그 검토 대기 버전 하나만 연다(다른 조직의 검토 대기 소명·손익은 닫힘)."""
    payload = _two_pending_orgs_payload()
    payload["verify_document_version_id"] = target
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is True
    assert _pending_doc_ids(kwargs) == ["reason-7002-판촉비"]
    pending_rows = kwargs["version_pnl_map"]["cycle-12-2026-09-pending"]
    assert {r.org_id for r in pending_rows} == {"101"}


@pytest.mark.parametrize("target", ["3001", "9999", "", " ", True, 2002.0])
def test_target_version_that_is_not_pending_opens_nothing(target: Any) -> None:
    """지정한 값이 이 회차의 검토 대기 버전 id가 아니면(승인본·없는 버전·빈 값·잘못된 형식) 아무것도 열지 않는다(Fail-Closed)."""
    payload = _two_pending_orgs_payload()
    payload["verify_document_version_id"] = target
    ctx, kwargs = _verify(payload)
    assert ctx.include_unapproved is False
    assert _pending_doc_ids(kwargs) == []
    assert list(kwargs["version_pnl_map"]) == [ctx.base_version_id]


@pytest.mark.parametrize(
    ("query", "cycle_ym", "expected"),
    [
        ("기업사업부 최근 매출 추세 알려줘", "2026-10", ("2026-10",)),
        ("마케팅본부 검토 대기 소명 검증해줘", "2026-10", ("2026-10",)),
        ("마케팅본부 9월 매출 알려줘", "2026-10", ("2026-09",)),
        ("마케팅본부 26년 9월 매출 알려줘", "2026-10", ("2026-09",)),
        ("'26년 9월 실적 알려줘", "2026-10", ("2026-09",)),
        ("2026-10 기업사업부 매출", "2026-10", ("2026-10",)),
        ("2026년 9월과 10월 비교", "2026-10", ("2026-09", "2026-10")),
        ("지난달 매출 알려줘", "2026-10", ("2026-09",)),
        ("전월 대비 변동", "2026-01", ("2025-12",)),
        ("이번 달 영업이익 알려줘", "2026-10", ("2026-10",)),
        ("작년 9월 매출 알려줘", "2026-10", ("2025-09",)),
        ("전년 9월 실적", "2026-10", ("2025-09",)),
        ("지난해 9월 판촉비", "2026-10", ("2025-09",)),
        ("지난 해 9월 판촉비", "2026-10", ("2025-09",)),
        ("작년 9월과 올해 9월 비교", "2026-10", ("2025-09", "2026-09")),
        ("전년 동월 대비 9월 매출", "2026-10", ("2026-09",)),
        ("전년 12월 매출 알려줘", "2026-01", ("2025-12",)),
        ("올해 12월 추정 매출", "2026-01", ("2026-12",)),
        ("재작년 9월 매출", "2026-10", ()),
        ("내년 3월 계획", "2026-10", ()),
        ("2026년 3분기 매출 알려줘", "2026-10", ()),
        ("2026년 12억 판촉비", "2026-10", ()),
        ("2026년 1사업부 매출", "2026-10", ()),
        ("12월 매출 알려줘", "2026-01", ()),
        ("1사업부 판촉비 원인은?", "2026-10", ()),
    ],
)
def test_extract_requested_year_months_natural_language(
    query: str, cycle_ym: str, expected: tuple[str, ...],
) -> None:
    """자연어 연월·상대 시점·현재 회차 표현을 YYYY-MM으로 정규화하고, 시간 단서가 없으면 빈 튜플을 반환한다."""
    assert extract_requested_year_months(query, cycle_ym) == expected


@pytest.mark.parametrize(
    "query",
    [
        "2026년 3분기 매출 알려줘",
        "2026년 12억 판촉비",
        "2026년 1사업부 매출",
    ],
)
def test_query_year_month_re_does_not_misparse_quarter_amount_or_org_number(query: str) -> None:
    """오케스트레이터 preflight 정규식도 '2026년 3분기'·'2026년 12억'·'2026년 1사업부'를 연월로 오인식하지 않는다."""
    assert QUERY_YEAR_MONTH_RE.search(query) is None


def test_build_qna_request_populates_requested_year_months_for_demo_queries() -> None:
    """시연 질문 3종(최근/검토 대기/9월)은 별도 YYYY-MM 없이도 requested_year_months가 채워진다."""
    payload = _be_payload(include_data=True)
    ctx_recent, _ = build_qna_request(payload, "1사업부 최근 매출 추세 알려줘", [], "user-1")
    ctx_pending, _ = build_qna_request(payload, "1사업부 검토 대기 소명 검증해줘", [], "user-1")
    ctx_month, _ = build_qna_request(payload, "1사업부 9월 매출 알려줘", [], "user-1")
    ctx_ambiguous, _ = build_qna_request(payload, "1사업부 판촉비 원인은?", [], "user-1")

    assert ctx_recent.requested_year_months == ("2026-09",)
    assert ctx_pending.requested_year_months == ("2026-09",)
    assert ctx_month.requested_year_months == ("2026-09",)
    assert ctx_ambiguous.requested_year_months == ()
