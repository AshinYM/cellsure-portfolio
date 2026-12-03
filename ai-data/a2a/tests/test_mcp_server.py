"""MCP 서버 시험. 서버에 프로세스 안에서 붙고 BE 호출은 가짜로 바꾼다(BE·모델 없이)."""

import asyncio
import json
import os
import unittest
from unittest import mock

from mcp import Client

from cellsure_ax import mcp_server
from cellsure_ax.cellsure_api import ApiError


def run(coro):
    return asyncio.run(coro)


async def call(name, args, env_user="1364"):
    with mock.patch.dict(os.environ, {"CELLSURE_USER_ID": env_user} if env_user else {}, clear=False):
        if not env_user:
            os.environ.pop("CELLSURE_USER_ID", None)
        async with Client(mcp_server.server) as c:
            return await c.call_tool(name, args)


def text(result):
    return "\n".join(b.text for b in result.content if getattr(b, "text", None))


class McpServerTest(unittest.TestCase):

    def test_조회_도구는_읽기_전용이고_확정_도구는_없다(self):
        async def tools():
            async with Client(mcp_server.server) as c:
                return (await c.list_tools()).tools
        listed = {t.name: t for t in run(tools())}

        self.assertEqual(set(listed), {"list_open_submissions", "get_gaps", "get_reasons", "get_review_history",
                                       "list_my_pending", "get_cycle_review", "propose_reason_submission",
                                       "propose_review_decision", "propose_aggregate_decision"})
        for name in ("list_open_submissions", "get_gaps", "get_reasons", "get_review_history", "list_my_pending",
                     "get_cycle_review"):
            self.assertTrue(listed[name].annotations.read_only_hint, name)
        from cellsure_ax.guardrails import is_propose_tool
        # 상태를 만드는 도구는 모두 propose_로 시작해야 가드레일이 제안으로 본다
        self.assertEqual({n for n, t in listed.items() if not t.annotations.read_only_hint},
                         {n for n in listed if is_propose_tool(n)})
        for name in ("propose_reason_submission", "propose_review_decision", "propose_aggregate_decision"):
            propose = listed[name].annotations
            self.assertEqual((propose.read_only_hint, propose.destructive_hint), (False, False), name)
        self.assertEqual(listed["propose_review_decision"].input_schema["properties"]["decision"]["enum"],
                         ["APPROVE", "REJECT"])
        self.assertEqual(listed["get_gaps"].input_schema["required"], ["document_version_id"])
        for name in ("get_gaps", "get_reasons", "get_review_history", "propose_reason_submission",
                     "propose_review_decision"):
            self.assertEqual(listed[name].input_schema["properties"]["document_version_id"]["pattern"],
                             "^[0-9]+$")

    def test_비숫자_버전_ID는_BE까지_보내지_않는다(self):
        with mock.patch.object(mcp_server.tools, "get_gaps") as get_gaps:
            for version in ("R3", "version 8", "8/../7"):
                with self.subTest(version=version):
                    self.assertTrue(run(call("get_gaps", {"document_version_id": version})).is_error)
        get_gaps.assert_not_called()

    def test_요청한_사용자로_BE를_부른다(self):
        seen = {}

        def fake(api, document_version_id):
            seen["user"], seen["version"] = api.user_id, document_version_id
            return {"gaps": []}

        with mock.patch.object(mcp_server.tools, "get_gaps", fake):
            result = run(call("get_gaps", {"document_version_id": "7"}))

        self.assertEqual(seen, {"user": "1364", "version": "7"})
        self.assertEqual(json.loads(text(result)), {"gaps": []})

    def test_프로세스_안에서_쓸_때는_요청자를_컨텍스트로_정한다(self):
        # 실행 요청 워커(PingPong F1): 운영 MCP는 사내 토큰만 믿어 워커가 헤더로 사람을 고를 수 없다.
        # 워커가 같은 프로세스에서 이 서버에 붙고, 지금 실행 중인 요청자를 acting_as로 알린다(환경변수보다 우선)
        seen = []

        def fake(api, document_version_id):
            seen.append(api.user_id)
            return {"gaps": []}

        async def go():
            with mcp_server.acting_as("77"):
                await call("get_gaps", {"document_version_id": "7"}, env_user="1364")
            await call("get_gaps", {"document_version_id": "7"}, env_user="1364")   # 블록 밖은 원래대로
        with mock.patch.object(mcp_server.tools, "get_gaps", fake):
            run(go())

        self.assertEqual(seen, ["77", "1364"])

    def test_BE_권한_오류는_결과로_돌려준다(self):
        def forbidden(api, document_version_id):
            raise ApiError(403, "FORBIDDEN", "접근 권한이 없습니다.")

        with mock.patch.object(mcp_server.tools, "get_gaps", forbidden):
            result = run(call("get_gaps", {"document_version_id": "9"}))

        self.assertEqual(json.loads(text(result))["error"], "FORBIDDEN")

    def test_사용자를_모르면_도구_오류다(self):
        result = run(call("list_open_submissions", {}, env_user=None))

        self.assertTrue(result.is_error)
        self.assertIn("사용자를 알 수 없습니다", text(result))


class ReasonProposalGuardTest(unittest.TestCase):
    """제안 도구 입구의 가드레일(8장)."""

    def check(self, status="PENDING_REVIEW", gap_ids=("10",), content="2월 외주 계약 착수가 3월로 밀렸습니다.",
              extra_gaps=(), reasons=()):
        fake = {"status": status, "gaps": [{"gap_cell_id": g, "comparison": "PREVIOUS_VS_CURRENT",
                                            "comparison_meaning": "직전 승인본 대비"} for g in ("10", *extra_gaps)]}
        with mock.patch.object(mcp_server.tools, "get_gaps", return_value=fake), \
                mock.patch.object(mcp_server.tools, "get_reasons", return_value=list(reasons)):
            return mcp_server._check_reason_proposal(object(), "7", list(gap_ids), content)

    def test_정상이면_통과한다(self):
        self.assertIsNone(self.check())

    def test_기존_소명이_덮어도_이번_제안에_포함되지_않은_갭을_거절한다(self):
        problem = self.check(extra_gaps=("11",), reasons=({"gap_cell_ids": ["11"]},))
        self.assertEqual(problem["error"], "REASON_INCOMPLETE")
        self.assertEqual([gap["gap_cell_id"] for gap in problem["missing_gaps"]], ["11"])

    def test_기존_소명이_연결된_갭을_새_제안에_중복_연결하지_않는다(self):
        problem = self.check(gap_ids=("10", "11"), extra_gaps=("11",), reasons=({"gap_cell_ids": ["11"]},))
        self.assertEqual(problem["error"], "REASON_GAPS_ALREADY_LINKED")
        self.assertEqual(problem["linked_gap_cell_ids"], ["11"])

    def test_소명은_BE와_같이_유니코드_2000자까지_허용한다(self):
        self.assertIsNone(self.check(content="💡" * 2000))
        self.assertEqual(self.check(content="💡" * 2001)["error"], "REASON_CONTENT_TOO_LONG")

    def test_반려된_버전에는_제안할_수_없다(self):
        self.assertEqual(self.check(status="REJECTED")["error"], "VERSION_NOT_PENDING")

    def test_다른_버전의_갭은_연결할_수_없다(self):
        self.assertEqual(self.check(gap_ids=("10", "99"))["error"], "UNKNOWN_GAP_CELL")

    def plan_check(self, content):
        fake = {"status": "PENDING_REVIEW", "gaps": [
            {"gap_cell_id": "10", "comparison": "PLAN_VS_CURRENT", "comparison_meaning": "연초 계획 기준선 대비",
             "account_code": "64910", "delta_thousand_krw": "47599"},
            {"gap_cell_id": "11", "comparison": "PLAN_VS_CURRENT", "comparison_meaning": "연초 계획 기준선 대비",
             "account_code": "VAS", "delta_thousand_krw": "-33415"}]}
        with mock.patch.object(mcp_server.tools, "get_gaps", return_value=fake), \
                mock.patch.object(mcp_server.tools, "get_reasons", return_value=[]):
            return mcp_server._check_reason_proposal(object(), "7", ["10", "11"], content)

    def test_이_버전에_없는_직전_승인본_대비_금액은_받지_않는다(self):
        # QA A-2(12/4): 계획 대비 갭뿐인 v7 초안에 앞 버전의 '직전 승인본 대비 39,385천원'이 들어갔다
        out = self.plan_check("판촉 캠페인으로 연초 계획 기준선 대비 47,599천원, 직전 승인본 대비 39,385천원 증가했습니다. "
                              "VAS는 연초 계획 기준선 대비 33,415천원 감소했습니다.")
        self.assertEqual(out["error"], "AMOUNT_NOT_IN_GAPS")
        self.assertIn("직전 승인본 대비 39,385천원", out["message"])
        self.assertIn("직전 승인본 대비 갭이 없으니", out["message"])
        self.assertEqual([a["delta_thousand_krw"] for a in out["valid_amounts"]], ["47599", "-33415"])

    def test_계획_대비_금액이_갭과_다르면_받지_않는다(self):
        out = self.plan_check("연초 계획 기준선 대비 47,000천원 증가, VAS는 연초 계획 기준선 대비 33,415천원 감소했습니다.")
        self.assertEqual(out["error"], "AMOUNT_NOT_IN_GAPS")

    def test_갭과_같은_비교_금액과_비교_문구가_없는_금액은_통과한다(self):
        self.assertIsNone(self.plan_check("연초 계획 기준선 대비 47,599천원 증가했습니다(연간 총액 1,200,000천원 유지). "
                                          "VAS는 연초 계획 기준선 대비 -33,415천원 감소했습니다."))

    def test_직전_승인본_대비를_전월_대비라고_쓰면_받지_않는다(self):
        out = self.check(content="2월 비용이 전월 대비 22,949천원 감소했습니다.")
        self.assertEqual(out["error"], "WRONG_COMPARISON_WORDING")
        self.assertIn("직전 승인본 대비", out["message"])

    def test_틀린_갭_ID면_맞는_ID를_알려준다(self):
        self.assertEqual(self.check(gap_ids=("99",))["valid_gaps"], [{"gap_cell_id": "10", "account_code": None}])

    def test_기준_초과_갭이_빠지면_확정해도_실패하므로_제안하지_않는다(self):
        # 20장 실기기 시연: 9건 중 1건만 소명해 제안 → 사람이 확정하자 BE가 REASON_INCOMPLETE로 실패했다
        out = self.check(extra_gaps=("11", "12"))
        self.assertEqual(out["error"], "REASON_INCOMPLETE")
        self.assertEqual([g["gap_cell_id"] for g in out["missing_gaps"]], ["11", "12"])
        self.assertIsNone(self.check(gap_ids=("10", "11"), extra_gaps=("11",)))

    def test_확인_필요가_남은_초안은_제안할_수_없다(self):
        self.assertEqual(self.check(content="원인은 [확인 필요: 계약명]입니다.")["error"], "UNRESOLVED_PLACEHOLDER")


class ReviewDecisionGuardTest(unittest.TestCase):
    """승인·반려 제안 입구의 가드레일(10장): 기준 판단과 결정이 맞아야 하고, 충족 근거는 소명 원문에 있어야 한다."""
    REASON = "2월 외주 청구가 3월로 이연됐습니다. 일시적입니다. 연간 계획 영향은 없습니다. 22,949천원 감소."
    EVIDENCE = {"amount_match": "22,949천원 감소", "cause_specific": "2월 외주 청구가 3월로 이연됐습니다",
                "persistence_stated": "일시적입니다", "plan_impact_stated": "연간 계획 영향은 없습니다"}

    def check(self, decision, gaps=("10",), linked=("10",), all_gaps_linked=True, **override):
        fields = {k: {"met": True, "evidence": [v]} for k, v in self.EVIDENCE.items()}
        for k, v in override.items():
            fields[k] = v
        criteria = mcp_server.ReviewCriteria(**fields, all_gaps_linked=all_gaps_linked)
        with mock.patch.object(mcp_server.tools, "get_gaps", return_value={"gaps": [{"gap_cell_id": g, "delta_thousand_krw": "-22949"} for g in gaps]}), \
                mock.patch.object(mcp_server.tools, "get_reasons",
                                  return_value=[{"gap_cell_ids": list(linked), "content": self.REASON}]):
            return mcp_server._check_review_decision(object(), "7", decision, criteria)

    def test_모든_기준을_원문_근거와_함께_충족하면_승인을_받는다(self):
        self.assertIsNone(self.check("APPROVE"))

    def test_기준_하나라도_미충족이면_승인을_받지_않는다(self):
        out = self.check("APPROVE", plan_impact_stated={"met": False})
        self.assertEqual(out["error"], "CRITERIA_NOT_MET")
        self.assertIn("plan_impact_stated", out["message"])

    def test_원문에_없는_근거는_받지_않는다(self):
        out = self.check("APPROVE", plan_impact_stated={"met": True, "evidence": ["연간 영향은 크지 않을 것"]})
        self.assertEqual(out["error"], "EVIDENCE_NOT_FOUND")

    def test_띄어쓰기·따옴표만_다른_인용은_원문으로_본다(self):
        self.assertIsNone(self.check("APPROVE", persistence_stated={"met": True, "evidence": ["“일시적 입니다”"]}))

    def test_근거가_여럿이면_하나씩_대조한다(self):
        ok = {"met": True, "evidence": ["일시적입니다", "연간 계획 영향은 없습니다"]}
        self.assertIsNone(self.check("APPROVE", plan_impact_stated=ok))
        joined = {"met": True, "evidence": ["일시적입니다 / 연간 계획 영향은 없습니다"]}
        self.assertEqual(self.check("APPROVE", plan_impact_stated=joined)["error"], "EVIDENCE_NOT_FOUND")

    def test_소명_금액이_갭과_다르면_승인을_받지_않는다(self):
        with mock.patch.object(self, "REASON", self.REASON.replace("22,949", "32,000")):
            out = self.check("APPROVE", amount_match={"met": True, "evidence": ["32,000천원 감소"]})
        self.assertEqual(out["error"], "AMOUNT_NOT_IN_REASON")

    def test_소명_방향이_갭과_반대면_승인을_받지_않는다(self):
        # 평가 P03: 감소 갭(-22,949)을 '22,949천원(-6.0%) 증가'로 쓴 소명을 검토 Agent가 승인 제안했다.
        with mock.patch.object(self, "REASON", self.REASON.replace("22,949천원 감소", "22,949천원(-6.0%) 증가했습니다")):
            out = self.check("APPROVE", amount_match={"met": True, "evidence": ["22,949천원(-6.0%) 증가했습니다"]})
        self.assertEqual(out["error"], "AMOUNT_DIRECTION_MISMATCH")

    def test_방향이_반대여도_반려_제안은_받는다(self):
        with mock.patch.object(self, "REASON", self.REASON.replace("22,949천원 감소", "22,949천원 증가")):
            self.assertIsNone(self.check("REJECT", amount_match={"met": False}))

    def test_금액이_틀려도_반려_제안은_받는다(self):
        with mock.patch.object(self, "REASON", self.REASON.replace("22,949", "32,000")):
            self.assertIsNone(self.check("REJECT", amount_match={"met": False}))

    def test_원문에_있어도_그_기준을_말하지_않는_인용은_받지_않는다(self):
        out = self.check("APPROVE", plan_impact_stated={"met": True, "evidence": ["2월 외주 청구가 3월로 이연됐습니다"]})
        self.assertEqual(out["error"], "EVIDENCE_OFF_TOPIC")

    def test_반려_제안은_인용_검사로_막지_않는다(self):
        out = self.check("REJECT", plan_impact_stated={"met": False},
                         cause_specific={"met": True, "evidence": ["원문에 없는 말"]})
        self.assertIsNone(out)

    def test_미충족이_있으면_반려를_받는다(self):
        self.assertIsNone(self.check("REJECT", persistence_stated={"met": False}))

    def test_모두_충족인데_반려하면_받지_않는다(self):
        self.assertEqual(self.check("REJECT")["error"], "NO_UNMET_CRITERIA")

    def test_연결_안_된_갭은_코드가_센다(self):
        self.assertEqual(self.check("APPROVE", gaps=("10", "11"))["error"], "GAP_NOT_LINKED")


if __name__ == "__main__":
    unittest.main()
