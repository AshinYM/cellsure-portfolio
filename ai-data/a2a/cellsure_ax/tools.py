"""부서 Agent의 조회 도구. 2장(tool calling 직접 구현)에서 쓰고, 3장에서 MCP 도구로 옮긴다.

도구 하나 = (1) 파이썬 함수 + (2) 모델에게 보여 줄 JSON Schema 설명.
모델은 함수를 직접 실행하지 못한다. "이 도구를 이 인자로 불러 달라"고 요청만 하고, 실행은 우리 코드가 한다.

원칙
- 조회만 한다. 상태를 바꾸는 도구는 4장(HITL)에서 확인 단계와 함께 넣는다.
- 응답을 그대로 넘기지 않고 필요한 칸만 추린다. 토큰을 아끼고, 모델이 엉뚱한 ID를 숫자로 착각하지 않게 한다.
- 금액 단위는 천원. 숫자는 BE가 준 값 그대로 넘기고 모델이 계산하지 않게 한다.
"""

from .cellsure_api import ApiError, CellSureApi

# 모델이 영어 코드를 추측해 해석하지 않도록 뜻을 같이 넘긴다(2장 시험에서 PREVIOUS_VS_CURRENT를 "전월 대비"로 오해함).
COMPARISON_MEANING = {
    "PREVIOUS_VS_CURRENT": "직전 승인본 대비(같은 원장의 마지막 승인 버전과 비교)",
    "PLAN_VS_CURRENT": "연초 계획 기준선 대비",
}

MATCH_KEY_FIELDS = ("sheet", "organization_code", "account_code", "row_key", "period_start", "period_end")


def _match_key(key):
    return dict(zip(MATCH_KEY_FIELDS, key.split("|")))


def list_open_submissions(api: CellSureApi):
    """열린 회차에서 내가 볼 수 있는 제출 대상과 최신 버전 상태."""
    result = []
    for cycle in api.get("/cycles"):
        if cycle["collection_cycle_status"] != "OPEN":
            continue
        for s in api.get(f"/submissions?collection_cycle_id={cycle['collection_cycle_id']}"):
            latest = max(s["versions"], key=lambda v: v["document_version_version_no"], default=None)
            result.append({
                "collection_month": cycle["collection_cycle_collection_month"][:7],
                "due_at": cycle["collection_cycle_due_at"],
                "ledger_name": s["ledger"]["ledger_name"],
                "latest_document_version_id": latest and latest["document_version_id"],
                "latest_status": latest and latest["document_version_workflow_status"],
                "gaps_over_threshold": sum(g["gap_cell_exceeds_threshold"] for g in s["gaps"]),
                "pending_pings": sum(n["notification_kind"] == "PING" and n["notification_status"] == "PENDING"
                                     for n in s["notifications"]),
                "reasons_written": len(s["reasons"]),
            })
    return result


def get_gaps(api: CellSureApi, document_version_id: str):
    """한 버전에서 임계를 넘은 갭(소명 대상). 임계를 넘지 않은 비교 칸은 뺀다."""
    data = api.get(f"/versions/{document_version_id}/gaps")
    kinds = {c["gap_comparison_id"]: c["gap_comparison_comparison_kind"] for c in data["comparisons"]}
    return {
        "document_version_id": document_version_id,
        "status": data["version"]["document_version_workflow_status"],
        "gaps": [{
            "gap_cell_id": g["gap_cell_id"],
            "comparison": kinds.get(g["gap_comparison_id"]),
            "comparison_meaning": COMPARISON_MEANING.get(kinds.get(g["gap_comparison_id"])),
            **_match_key(g["gap_cell_match_key"]),
            "change_kind": g["gap_cell_change_kind"],
            "delta_thousand_krw": g["gap_cell_delta_value"],
            # 원시 비율(-0.0599…)을 그대로 주면 모델이 자릿수를 길게 옮긴다. 표시용 %로 바꿔 준다.
            "delta_rate_percent": None if g["gap_cell_delta_rate"] is None
            else round(float(g["gap_cell_delta_rate"]) * 100, 2),
        } for g in data["gaps"] if g["gap_cell_exceeds_threshold"]],
    }


def get_reasons(api: CellSureApi, document_version_id: str):
    """한 버전에 이미 쓴 소명(최신 개정 내용과 연결된 갭)."""
    reasons = []
    for r in api.get(f"/versions/{document_version_id}/reasons"):
        latest = max(r["revisions"], key=lambda v: v.get("reason_revision_revision_no", 0), default={})
        reasons.append({
            "gap_reason_id": r["reason"]["gap_reason_id"],
            "submitted": latest.get("reason_revision_submitted_at") is not None,
            "content": latest.get("reason_revision_content"),
            "gap_cell_ids": [link.get("gap_cell_id") for link in r["links"]],
        })
    return reasons


def get_review_history(api: CellSureApi, document_version_id: str):
    """한 버전의 검토 이력(제출·승인·반려와 반려 사유)."""
    events = api.get(f"/versions/{document_version_id}/review-history")["events"]
    return [{"action": e["review_event_action"], "to_status": e["review_event_to_status"],
             "comment": e["review_event_review_comment"], "acted_at": e["review_event_acted_at"]} for e in events]


# 모델에게 보여 줄 도구 설명(OpenAI tools 형식). description이 곧 "언제 이 도구를 쓰는지"의 지침이다.
TOOL_SPECS = [
    {"type": "function", "function": {
        "name": "list_open_submissions",
        "description": "열린 수집 회차에서 내 조직의 제출 현황을 본다. 최신 버전 ID·상태, 임계 초과 갭 수, 대기 중인 Ping(소명 요청) 수. "
                       "어떤 버전을 봐야 할지 모를 때 가장 먼저 부른다.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "get_gaps",
        "description": "한 버전에서 임계를 넘어 소명이 필요한 갭 목록. 시트·계정·기간·비교 종류·증감액(천원)·증감률.",
        "parameters": {"type": "object", "properties": {
            "document_version_id": {"type": "string", "description": "list_open_submissions가 준 버전 ID"}},
            "required": ["document_version_id"], "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "get_reasons",
        "description": "한 버전에 이미 작성된 소명 목록과 연결된 갭 ID.",
        "parameters": {"type": "object", "properties": {
            "document_version_id": {"type": "string"}},
            "required": ["document_version_id"], "additionalProperties": False},
    }},
]

FUNCTIONS = {"list_open_submissions": list_open_submissions, "get_gaps": get_gaps, "get_reasons": get_reasons}


def run_tool(api: CellSureApi, name: str, args: dict):
    """모델이 요청한 도구를 실행한다. 실패도 모델이 읽을 수 있는 결과로 돌려준다(루프가 죽지 않게)."""
    if name not in FUNCTIONS:
        return {"error": f"없는 도구: {name}"}
    try:
        return FUNCTIONS[name](api, **args)
    except ApiError as e:
        return {"error": e.code, "message": e.message}
    except TypeError as e:  # 모델이 인자를 잘못 준 경우
        return {"error": "BAD_ARGUMENTS", "message": str(e)}
