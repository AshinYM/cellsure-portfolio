"""부서 Agent의 조회 도구. 2장(tool calling 직접 구현)에서 쓰고, 3장에서 MCP 도구로 옮긴다.

도구 하나 = (1) 파이썬 함수 + (2) 모델에게 보여 줄 JSON Schema 설명.
모델은 함수를 직접 실행하지 못한다. "이 도구를 이 인자로 불러 달라"고 요청만 하고, 실행은 우리 코드가 한다.

원칙
- 조회만 한다. 상태를 바꾸는 도구는 4장(HITL)에서 확인 단계와 함께 넣는다.
- 응답을 그대로 넘기지 않고 필요한 칸만 추린다. 토큰을 아끼고, 모델이 엉뚱한 ID를 숫자로 착각하지 않게 한다.
- 금액 단위는 천원. 숫자는 BE가 준 값 그대로 넘기고 모델이 계산하지 않게 한다.
"""

import re

from .cellsure_api import ApiError, CellSureApi

DOCUMENT_VERSION_ID_PATTERN = r"^[0-9]+$"


def is_document_version_id(value):
    return re.fullmatch(DOCUMENT_VERSION_ID_PATTERN, str(value)) is not None

# 모델이 영어 코드를 추측해 해석하지 않도록 뜻을 같이 넘긴다(2장 시험에서 PREVIOUS_VS_CURRENT를 "전월 대비"로 오해함).
COMPARISON_MEANING = {
    "PREVIOUS_VS_CURRENT": "직전 승인본 대비(같은 원장의 마지막 승인 버전과 비교)",
    "PLAN_VS_CURRENT": "연초 계획 기준선 대비",
}

def _match_key(key):
    """BE 키는 '행 의미 키|기간 시작|기간 끝'이고 행 의미 키의 칸 수는 시트마다 다르다(GapEngine.matchKey).
    OpEx는 시트|조직|계정|행 4칸, 매출은 시트|사업부|대분류|중분류|세부 5칸이다. 앞에서부터 6칸으로 자르면
    매출 갭의 기간이 '세부 항목명|기간 시작'으로 밀려 Agent가 기간을 잘못 읽었다(CELL-187 한 바퀴)."""
    parts = (key or "").split("|")
    if len(parts) < 3:
        return {"sheet": key}
    head = parts[:-2]
    return {"sheet": head[0],
            "organization_code": head[1] if len(head) > 1 else None,
            "account_code": head[2] if len(head) > 2 else None,
            "row_key": "|".join(head[3:]) or None,
            "period_start": parts[-2], "period_end": parts[-1]}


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
    gaps = [{
        "gap_cell_id": g["gap_cell_id"],
        "comparison": kinds.get(g["gap_comparison_id"]),
        "comparison_meaning": COMPARISON_MEANING.get(kinds.get(g["gap_comparison_id"])),
        **_match_key(g["gap_cell_match_key"]),
        "change_kind": g["gap_cell_change_kind"],
        "delta_thousand_krw": g["gap_cell_delta_value"],
        # 원시 비율(-0.0599…)을 그대로 주면 모델이 자릿수를 길게 옮긴다. 표시용 %로 바꿔 준다.
        "delta_rate_percent": None if g["gap_cell_delta_rate"] is None
        else round(float(g["gap_cell_delta_rate"]) * 100, 2),
    } for g in data["gaps"] if g["gap_cell_exceeds_threshold"]]
    return {
        "document_version_id": document_version_id,
        "status": data["version"]["document_version_workflow_status"],
        "gaps": gaps,
        "items_note": ITEM_NOTE,
        "items": _items(gaps),
    }


ITEM_NOTE = "같은 항목·기간을 기준만 달리해 비교한 갭 묶음. 원인·지속성·계획 영향은 묶음마다 하나로 쓰고, 금액은 갭마다 적는다"

# 모델에게 보여 줄 갭 상한. 갭 1,032건 버전의 get_gaps가 61만 자(약 30만 토큰)라 외부 모델 입력 한도를 넘었다
# (QA A-1, 12/4: 리포트 초안이 400 context_length_exceeded로 실패). 정상 회신은 갭 수십 건 안쪽이다.
MAX_GAPS_SHOWN = 60


def limit_gaps(result, limit=MAX_GAPS_SHOWN):
    """get_gaps 결과가 크면 증감액이 큰 갭부터 limit건만 남기고 전체 건수·종류별 건수를 붙인다.
    모델에게 보여 줄 때만 쓴다. 소명 제안 검사는 잘리지 않은 get_gaps를 쓴다."""
    if not isinstance(result, dict) or len(result.get("gaps") or []) <= limit:
        return result
    gaps = result["gaps"]
    shown = sorted(gaps, key=lambda g: abs(float(g.get("delta_thousand_krw") or 0)), reverse=True)[:limit]
    by_comparison, by_sheet = {}, {}
    for g in gaps:
        by_comparison[g.get("comparison")] = by_comparison.get(g.get("comparison"), 0) + 1
        by_sheet[g.get("sheet")] = by_sheet.get(g.get("sheet"), 0) + 1
    return {**result, "gaps": shown, "items": _items(shown),
            "total_gaps": len(gaps), "shown_gaps": len(shown),
            "gaps_by_comparison": by_comparison, "gaps_by_sheet": by_sheet,
            "truncated_note": f"갭이 {len(gaps)}건이라 증감액이 큰 {len(shown)}건만 보여 줍니다. "
                              "전체 건수는 total_gaps·gaps_by_comparison·gaps_by_sheet를 쓰고, "
                              "보이지 않은 갭의 금액을 지어내지 마세요."}


def _items(gaps):
    """같은 행·기간 갭 묶음. 계획 대비와 직전 승인본 대비가 같은 칸이면 일은 하나다.
    CELL-187 한 바퀴: 갭 9건(항목 5개)에 담당자가 항목별 사실 5개를 주자, Agent가 '나머지 갭의 사실이 없다'며 거듭 되물었다."""
    items = {}
    for g in gaps:
        key = (g.get("sheet"), g.get("organization_code"), g.get("account_code"), g.get("row_key"),
               g.get("period_start"), g.get("period_end"))
        item = items.setdefault(key, {"sheet": key[0], "account_code": key[2], "row_key": key[3],
                                      "period_start": key[4], "period_end": key[5], "gaps": []})
        item["gaps"].append({"gap_cell_id": g["gap_cell_id"], "comparison": g["comparison"],
                             "delta_thousand_krw": g["delta_thousand_krw"]})
    return list(items.values())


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


def _versions_before(api: CellSureApi, document_version_id: str, limit: int = 20):
    """같은 원장 계보에서 이 버전 앞 버전 ID(가까운 것부터)."""
    version = api.get(f"/versions/{document_version_id}/gaps")["version"]
    lineage = api.get(f"/ledgers/{version['ledger_id']}/lineage")["versions"]
    previous = {str(v["document_version_id"]): v.get("previous_document_version_id") for v in lineage}
    found, current = [], version.get("previous_document_version_id")
    while current and len(found) < limit:
        found.append(str(current))
        current = previous.get(str(current))
    return found


def earlier_reasons(api: CellSureApi, document_version_id: str, max_versions: int = 3):
    """같은 원장 계보에서 이 버전 앞 버전들의 소명(가까운 것부터, 소명이 있는 버전만 max_versions개까지).
    재업로드한 버전에는 아직 소명이 없고 반려된 직전 버전에 있다. 화면 보완은 그 소명을 맥락·근거 원문으로 쓴다(QA-3, 12/2)."""
    found = []
    for current in _versions_before(api, document_version_id):
        reasons = get_reasons(api, current)
        if reasons:
            rejects = [e["comment"] for e in get_review_history(api, current) if e["action"] == "REJECT" and e.get("comment")]
            # 반려 사유를 같이 준다. 반려된 그 근거를 반려본 문장으로 되풀이하지 않게(12/2 평가 U07)
            found.append({"document_version_id": current, "reasons": reasons, "reject_comment": rejects[-1] if rejects else None})
            if len(found) >= max_versions:
                break
    return found


def confirmed_basis(api: CellSureApi, document_version_id: str):
    """계보상 가장 가까운 앞 버전에서 담당자가 확정한 소명 제출 제안의 근거(basis)와 그 버전 ID.
    확정본(final_payload)이 있으면 그것을, 없으면 원안을 쓴다. 없으면 (None, [])."""
    before = _versions_before(api, document_version_id)
    if not before:
        return None, []
    confirmed = [p for p in api.get("/agent-proposals?status=CONFIRMED")
                 if p.get("agent_proposal_kind") == "SUBMIT_REASON" and p.get("document_version_id") is not None]
    for version in before:
        mine = [p for p in confirmed if str(p["document_version_id"]) == version]
        if mine:
            latest = max(mine, key=lambda p: int(p["agent_proposal_id"]))
            payload = latest.get("agent_proposal_final_payload") or latest.get("agent_proposal_payload") or {}
            basis = [b for b in payload.get("basis") or [] if b.get("account") and b.get("quote")]
            return version, basis
    return None, []


def get_review_history(api: CellSureApi, document_version_id: str):
    """한 버전의 검토 이력(제출·승인·반려와 반려 사유)."""
    events = api.get(f"/versions/{document_version_id}/review-history")["events"]
    return [{"action": e["review_event_action"], "to_status": e["review_event_to_status"],
             "comment": e["review_event_review_comment"], "acted_at": e["review_event_acted_at"]} for e in events]


# ---- 화이트보드 4: 집계 검토(경영기획) --------------------------------------------

TARGET_STATES = {
    "APPROVED": "이 회차 승인본이 집계에 반영됨",
    "PENDING_REVIEW": "검토 대기 버전이 있음(승인·반려 전)",
    "APPROVED_WITH_NEWER_PENDING": "승인본은 있으나 그 뒤에 올린 검토 대기 버전이 있음(어느 쪽을 쓸지 미정)",
    "REJECTED_NOT_RESUBMITTED": "반려된 뒤 다시 올리지 않음",
    "NOT_SUBMITTED": "이 회차에 아무것도 올리지 않음",
}


def target_state(versions):
    """회차 대상 하나의 상태. 버전 번호 순서로 본다(코드가 정하는 사실 — 집계 확정 가능 여부의 근거)."""
    live = [v for v in sorted(versions, key=lambda v: v["document_version_version_no"])
            if v["document_version_workflow_status"] != "SUPERSEDED"]
    if not live:
        return "NOT_SUBMITTED"
    latest = live[-1]["document_version_workflow_status"]
    approved = any(v["document_version_workflow_status"] == "APPROVED" for v in live)
    if latest == "APPROVED":
        return "APPROVED"
    if latest == "PENDING_REVIEW":
        return "APPROVED_WITH_NEWER_PENDING" if approved else "PENDING_REVIEW"
    if latest == "REJECTED":
        return "APPROVED" if approved else "REJECTED_NOT_RESUBMITTED"
    return latest


def get_cycle_review(api: CellSureApi, collection_cycle_id: str):
    """한 회차의 집계를 확정해도 되는지 판단할 사실. 확정을 막는 대상(blockers)은 코드가 정한다."""
    cycle = next((c for c in api.get("/cycles") if str(c["collection_cycle_id"]) == str(collection_cycle_id)), None)
    if cycle is None:
        raise ApiError(404, "NOT_FOUND", f"회차 {collection_cycle_id}를 찾을 수 없습니다.")
    month = cycle["collection_cycle_collection_month"][:7]
    targets = []
    for s in api.get(f"/submissions?collection_cycle_id={collection_cycle_id}"):
        state = target_state(s["versions"])
        live = sorted(s["versions"], key=lambda v: v["document_version_version_no"])
        targets.append({
            "ledger_id": str(s["ledger"]["ledger_id"]),
            "ledger_name": s["ledger"]["ledger_name"],
            "state": state,
            "state_meaning": TARGET_STATES.get(state, state),
            "versions": [{"document_version_id": v["document_version_id"],
                          "status": v["document_version_workflow_status"]} for v in live],
            "gaps_over_threshold": sum(g["gap_cell_exceeds_threshold"] for g in s["gaps"]),
        })
    agg = api.get(f"/aggregates?collection_cycle_id={collection_cycle_id}&period_month={month}")
    used = {str(u["ledger"]["ledger_id"]): u for u in agg.get("used_versions") or []}
    for t in targets:
        u = used.get(t["ledger_id"])
        t["aggregate_uses_version"] = u and (u.get("version") or {}).get("document_version_id")
    return {
        "collection_cycle_id": str(collection_cycle_id),
        "collection_month": month,
        "cycle_status": cycle["collection_cycle_status"],
        "targets": targets,
        "blockers": [{"ledger_id": t["ledger_id"], "ledger_name": t["ledger_name"], "state": t["state"],
                      "state_meaning": t["state_meaning"]}
                     for t in targets if t["state"] != "APPROVED"],
        "aggregate": {"period_month": month, "value_rows": len(agg.get("values") or []),
                      "accounts": len({v["account_key"] for v in agg.get("values") or []}),
                      "has_adjustments": agg.get("adjustment_set") is not None},
    }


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
