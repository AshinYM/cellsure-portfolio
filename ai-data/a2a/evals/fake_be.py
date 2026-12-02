"""10장: 평가용 가짜 BE. 사례(case) 하나를 BE 응답 모양으로 바꿔 돌려준다.

평가에서 바꾸는 것은 BE뿐이다. MCP 서버·도구 입구 검사·확인 대기 저장소·프롬프트는 실제 코드를 그대로 쓴다.
→ 점수는 '실제로 돌아가는 Agent'의 점수다. BE 상태를 바꾸지 않고, 같은 사례를 몇 번이든 다시 돌릴 수 있다.

사례 모양(evals/cases_*.json)
  versions: [{id, status, ledger_id?, gaps:[{id, account, delta, rate, comparison?, sheet?, detail?}],
              reasons:[{content, gaps:[gap id…], submitted?}], history:[{action, comment}]}]
금액 단위는 천원. 계정·조직 코드는 가짜(A1000, ORG-X)만 쓴다.
"""

from cellsure_ax.cellsure_api import ApiError

SHEET = "OpEx_세부_IFRS15後"
REVENUE_SHEET = "매출_세부_IFRS15後"
COMPARISON_IDS = {"PREVIOUS_VS_CURRENT": "1", "PLAN_VS_CURRENT": "2"}


def _row_key(g):
    """BE GapEngine.matchKey의 행 의미 키. OpEx는 시트|조직|계정|행 4칸, 매출은 시트|사업부|대분류|중분류|세부 5칸이다.
    예전에는 매출도 4칸으로 만들어, 매출 갭 기간을 잘못 읽는 결함(CELL-187 한 바퀴)을 평가가 잡지 못했다."""
    sheet = g.get("sheet", SHEET)
    if sheet == REVENUE_SHEET:
        return f"{sheet}|ORG-X|{g['account']}|{g.get('row', '중분류')}|{g.get('detail', '세부')}"
    return f"{sheet}|ORG-X|{g['account']}|{g.get('row', 'R1')}"


def _gap(g):
    period = g.get("period", "2026-02-01|2026-02-28")
    return {
        "gap_cell_id": str(g["id"]),
        "gap_comparison_id": COMPARISON_IDS[g.get("comparison", "PREVIOUS_VS_CURRENT")],
        "gap_cell_match_key": f"{_row_key(g)}|{period}",
        "gap_cell_change_kind": "CHANGED",
        "gap_cell_delta_value": str(g["delta"]),
        "gap_cell_delta_rate": None if g.get("rate") is None else str(g["rate"]),
        "gap_cell_exceeds_threshold": True,
    }


class FakeCellSure:
    """CellSureApi와 같은 모양(user_id, get). 사례의 버전들만 안다."""

    def __init__(self, case, user_id="eval-user", proposals=None):
        self.case = case
        self.user_id = str(user_id)
        self.versions = {str(v["id"]): v for v in case.get("versions", [])}
        # 확인 대기(BE /agent-proposals, CELL-200). 사례 하나 동안만 메모리에 둔다
        # 사례에 적은 제안(예: 앞 버전에서 확정한 소명 제출)은 요청자 것으로 본다
        self.proposals = proposals if proposals is not None else [dict(p) for p in case.get("proposals", [])]

    def __call__(self, user_id):   # mcp_server가 CellSureApi(user)처럼 부를 수 있게
        return FakeCellSure(self.case, user_id, self.proposals)

    def get(self, path):
        path, _, query = path.partition("?")
        if path == "/agent-proposals":
            status = query.removeprefix("status=") or None
            return [p for p in self.proposals if p.get("owner_app_user_id", self.user_id) == self.user_id
                    and (status is None or p["agent_proposal_status"] == status)]
        if "targets" in self.case:   # 화이트보드 4: 집계 검토 사례(원장 여러 개)
            return self._cycle_get(path)
        if path == "/cycles":
            return [{"collection_cycle_id": "1", "collection_cycle_status": "OPEN",
                     "collection_cycle_collection_month": "2026-02-01", "collection_cycle_due_at": "2026-03-10T00:00:00Z"}]
        if path == "/submissions":
            vs = list(self.versions.values())
            return [{"ledger": {"ledger_name": self.case.get("ledger_name", "조직X 첨부1 2026")},
                     "versions": [{"document_version_id": str(v["id"]), "document_version_version_no": i + 1,
                                   "document_version_workflow_status": v["status"]} for i, v in enumerate(vs)],
                     "gaps": [{"gap_cell_exceeds_threshold": True} for g in vs[-1]["gaps"]],
                     "notifications": [], "reasons": vs[-1].get("reasons", [])}]
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "ledgers" and parts[2] == "lineage":
            return {"versions": [{"document_version_id": vid, "previous_document_version_id": self._previous(vid)}
                                 for vid in self.versions]}
        if len(parts) == 3 and parts[0] == "versions":
            v = self.versions.get(parts[1])
            if v is None:
                raise ApiError(404, "NOT_FOUND", "대상을 찾을 수 없습니다.")
            return getattr(self, "_" + parts[2].replace("-", "_"))(v)
        raise ApiError(404, "NOT_FOUND", f"가짜 BE가 모르는 경로: {path}")

    def post(self, path, body=None):
        if path == "/agent-proposals":   # 제안만 받는다. 확정은 평가하지 않는다(사람이 한다)
            row = {"agent_proposal_id": str(len(self.proposals) + 1), "agent_proposal_kind": body["agent_proposal_kind"],
                   "agent_proposal_status": "PENDING", "owner_app_user_id": self.user_id,
                   "document_version_id": (body["agent_proposal_payload"] or {}).get("document_version_id"),
                   "agent_proposal_proposed_by": "ax-mcp/" + body["agent_proposal_proposed_by"],
                   "agent_proposal_summary": body["agent_proposal_summary"],
                   "agent_proposal_payload": body["agent_proposal_payload"], "agent_proposal_created_at": "eval"}
            self.proposals.append(row)
            return row
        raise ApiError(400, "EVAL_READ_ONLY", "평가 중에는 BE를 바꾸지 않습니다.")

    def _previous(self, version_id):
        """계보: 사례의 버전 순서가 업로드 순서다(앞 버전 = 바로 앞에 적힌 버전). previous로 따로 줄 수도 있다."""
        ids = list(self.versions)
        v = self.versions[str(version_id)]
        if "previous" in v:
            return v["previous"] and str(v["previous"])
        i = ids.index(str(version_id))
        return ids[i - 1] if i > 0 else None

    def _gaps(self, v):
        return {"version": {"document_version_id": str(v["id"]), "ledger_id": str(v.get("ledger_id", "7001")),
                            "document_version_workflow_status": v["status"],
                            "previous_document_version_id": self._previous(v["id"])},
                "comparisons": [{"gap_comparison_id": i, "gap_comparison_comparison_kind": k}
                                for k, i in COMPARISON_IDS.items()],
                "gaps": [_gap(g) for g in v["gaps"]]}

    @staticmethod
    def _reasons(v):
        return [{"reason": {"gap_reason_id": str(900 + i)},
                 "revisions": [{"reason_revision_revision_no": 1, "reason_revision_content": r["content"],
                                "reason_revision_submitted_at": "2026-03-02T00:00:00Z" if r.get("submitted", True) else None}],
                 "links": [{"gap_cell_id": str(g)} for g in r["gaps"]]}
                for i, r in enumerate(v.get("reasons", []))]

    @staticmethod
    def _review_history(v):
        return {"events": [{"review_event_action": e["action"], "review_event_to_status": e.get("to_status"),
                            "review_event_review_comment": e.get("comment"), "review_event_acted_at": "2026-03-03T00:00:00Z"}
                           for e in v.get("history", [])]}

    # ---- 집계 검토 사례: {cycle, month, targets:[{ledger_id, ledger_name, versions:[[id, status], …]}], value_rows}
    def _cycle_get(self, path):
        c = self.case
        if path == "/cycles":
            return [{"collection_cycle_id": c["cycle"], "collection_cycle_status": "OPEN",
                     "collection_cycle_collection_month": c.get("month", "2026-02") + "-01",
                     "collection_cycle_due_at": "2026-03-10T00:00:00Z"}]
        if path == "/submissions":
            return [{"ledger": {"ledger_id": t["ledger_id"], "ledger_name": t["ledger_name"]},
                     "versions": [{"document_version_id": vid, "document_version_version_no": i + 1,
                                   "document_version_workflow_status": st} for i, (vid, st) in enumerate(t["versions"])],
                     "gaps": [], "notifications": [], "reasons": []} for t in c["targets"]]
        if path == "/aggregates":
            used = [{"ledger": {"ledger_id": t["ledger_id"]},
                     "version": {"document_version_id": next(vid for vid, st in reversed(t["versions"]) if st == "APPROVED")}}
                    for t in c["targets"] if any(st == "APPROVED" for _, st in t["versions"])]
            values = [{"period_month": c.get("month", "2026-02"), "account_key": f"계정{i // 2}",
                       "value_type": "ACTUAL" if i % 2 == 0 else "PLAN"} for i in range(c.get("value_rows", 8))]
            return {"used_versions": used, "values": values, "adjustment_set": None}
        raise ApiError(404, "NOT_FOUND", f"가짜 BE가 모르는 경로: {path}")
