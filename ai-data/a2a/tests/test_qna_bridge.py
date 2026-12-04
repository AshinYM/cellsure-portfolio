"""CELL-191: 경영기획 일반 질문(ASK)을 분석 QnA로 보내는 연결. BE·분석 코드·모델은 가짜로 바꾼다."""

import asyncio
import types
import unittest
from unittest import mock

from cellsure_ax import qna_bridge as qb, run_executors as rx

ON = {qb.FLAG: "on"}
CYCLES = [
    {"collection_cycle_id": "787", "collection_cycle_collection_month": "2026-01-01", "collection_cycle_status": "CLOSED"},
    {"collection_cycle_id": "788", "collection_cycle_collection_month": "2026-02-01", "collection_cycle_status": "OPEN"},
    {"collection_cycle_id": "789", "collection_cycle_collection_month": "2026-03-01", "collection_cycle_status": "CLOSED"},
]
AGGREGATES = {"used_versions": [
    {"ledger": {"ledger_id": "1329"}, "review_event": {"parse_run_id": "1440"}},
    {"ledger": {"ledger_id": "1330"}, "review_event": {"parse_run_id": "1986"}},
    {"ledger": {"ledger_id": "1332"}, "review_event": None},   # 승인본 없는 원장은 grid를 부르지 않는다
], "organization_values": []}
SUBMISSIONS = [   # API-SY-02. 조직C 원장: v2190 승인, v2196 검토 대기(제출 두 번, 마지막 parse_run 2001)
    {"ledger": {"ledger_id": "1332", "organization_id": "1344"},
     "versions": [{"document_version_id": "2190", "document_version_workflow_status": "APPROVED"},
                  {"document_version_id": "2195", "document_version_workflow_status": "SUPERSEDED"},
                  {"document_version_id": "2196", "document_version_workflow_status": "PENDING_REVIEW"}],
     "review_events": [{"review_event_id": "1040", "document_version_id": "2190", "review_event_action": "APPROVE",
                        "parse_run_id": "1990"},
                       {"review_event_id": "1060", "document_version_id": "2196", "review_event_action": "SUBMIT",
                        "parse_run_id": "1999"},
                       {"review_event_id": "1062", "document_version_id": "2196", "review_event_action": "SUBMIT",
                        "parse_run_id": "2001"}]},
    {"ledger": {"ledger_id": "1330", "organization_id": "1343"},   # 승인본만(검토 대기 없음)
     "versions": [{"document_version_id": "2100", "document_version_workflow_status": "APPROVED"}],
     "review_events": []},
    {"ledger": {"ledger_id": "1329", "organization_id": "1342"},   # 제출 사건에 parse_run이 없는 검토 대기
     "versions": [{"document_version_id": "2200", "document_version_workflow_status": "PENDING_REVIEW"}],
     "review_events": []},
]
GAP_PLAN = {"gaps": [], "cells": [], "rows": []}   # API /gap-analysis 계획 대비. 내용은 분석 쪽이 읽는다


class FakeApi:
    def __init__(self, user, role="PLANNER"):
        self.user, self.role, self.paths = user, role, []

    def get(self, path):
        self.paths.append(path)
        if path == "/me":
            return {"user": {"app_user_id": self.user, "app_user_role": self.role}}
        if path == "/cycles":
            return CYCLES
        if path.startswith("/aggregates"):
            return AGGREGATES
        if path.startswith("/parse-runs/"):
            return {"parse_run_id": path.split("/")[2], "sheets": [], "rows": []}
        if path == "/organizations":
            return [{"organization_id": "1343", "organization_name": "조직B"}]
        if path.startswith("/gap-analysis/reasons"):
            return []
        if path.startswith("/gap-analysis?"):
            return GAP_PLAN
        if path.startswith("/submissions"):
            return SUBMISSIONS
        raise AssertionError(path)


class FakeAnalysis:
    """build_qna_request·run_qna_request·render_reply_text·LLMClient 대신. 받은 인자를 모은다."""

    def __init__(self, build_error=None, opens_unapproved=None):
        self.calls = {}
        self.build_error = build_error
        self.opens_unapproved = opens_unapproved   # None이면 분석처럼 요청(verify)대로 연다

        def build(be, message, history, user, *, verify_unapproved_explanations=False):
            self.calls["build"] = (be, message, history, user)
            self.calls["verify"] = verify_unapproved_explanations
            if build_error:
                raise build_error
            opened = verify_unapproved_explanations if self.opens_unapproved is None else self.opens_unapproved
            return types.SimpleNamespace(include_unapproved=opened), {"monthly_pnl": ()}

        def run(ctx, **kw):
            self.calls["run"] = (ctx, kw)
            response = types.SimpleNamespace(response_type=types.SimpleNamespace(value="ANSWER"))
            return types.SimpleNamespace(response=response, steps_used=2, used_fallback=False, llm_error=None)

        class LLMClient:
            def __init__(self, **kw):
                self.kw = kw
                self.calls_seen = kw

        self.be_inputs = types.SimpleNamespace(build_qna_request=build)
        self.service = types.SimpleNamespace(run_qna_request=run, QNA_DEFAULT_MAX_TOKENS=4000,
                                             render_reply_text=lambda response: "2월 조직B 매출은 …")
        self.llm_client = types.SimpleNamespace(LLMClient=LLMClient)

    def __call__(self, env):
        return self.be_inputs, self.service, self.llm_client


def ask(message="2월 조직B 매출 갭 원인은?", **over):
    return {"agent_run_id": "9", "agent_run_kind": "ASK", "requester_app_user_id": "1361", "message": message,
            "document_version_id": None, "collection_cycle_id": None, "parent_agent_run_id": None,
            "attempt_count": 1, **over}


def answer(run, history=(), role="PLANNER", analysis=None, env=None):
    apis = []

    def factory(user):
        apis.append(FakeApi(user, role))
        return apis[-1]

    analysis = analysis or FakeAnalysis()
    env = {**ON, "OPENAI_API_KEY": "agent-key", "OPENAI_BASE_URL": "http://gateway/v1"} if env is None else env
    out = asyncio.run(qb.try_answer(run, list(history), api_factory=factory, loader=analysis, env=env))
    return out, (apis[0] if apis else None), analysis


class RoutingTest(unittest.TestCase):

    def test_플래그가_꺼져_있으면_BE도_부르지_않고_기존_경로로(self):
        out, api, _ = answer(ask(), env={})
        self.assertIsNone(out)
        self.assertIsNone(api)

    def test_리포트_초안_요청은_기존_경로로(self):
        out, api, _ = answer(ask("[CellSure 리포트 초안] 월간 | 2026-02\n대상: 2026-02"))
        self.assertIsNone(out)
        self.assertIsNone(api)

    def test_조직_담당자_질문은_역할만_보고_기존_경로로(self):
        out, api, _ = answer(ask(), role="ORG_MEMBER")
        self.assertIsNone(out)
        self.assertEqual(api.paths, ["/me"])   # /aggregates(경영기획 전용)를 부르지 않는다

    def test_회차_제출현황_질문은_BE도_부르지_않고_기존_경로로(self):
        # 분석 QnA는 원장 수치·소명 전용이라 조직·연월을 되묻는다. 기존 ASK에는 제출 현황·회차 검토 도구가 있다
        for message in ("지금 몇회차야", "지금 회차 미제출 조직 알려줘", "미제출 조직과 검토 대기 현황을 요약해 주세요",
                        "이번 제출 현황 보여줘", "현재 회차 상태 어때?", "검토 큐에 뭐 있어?"):
            out, api, _ = answer(ask(message))
            self.assertIsNone(out, message)
            self.assertIsNone(api, message)

    def test_사용법_메타_질문은_기존_경로로(self):
        for message in ("정확한 조회를 위해 대상 조직을 지정해 달라는 추가 요구는 왜 자꾸 나오는거지?",
                        "이거 어떻게 써?", "여기서 뭘 물어볼 수 있어?", "사용법 알려줘"):
            out, api, _ = answer(ask(message))
            self.assertIsNone(out, message)
            self.assertIsNone(api, message)

    def test_분석_질문은_검토_대기가_들어가도_QnA로(self):
        # 시연 5단계: '검토 대기' 단독은 미승인 소명 검증(분석 QnA) 키워드라 운영 질문으로 보지 않는다
        for message in ("마케팅본부 검토 대기 소명 검증해줘", "2월 조직B 매출 갭 원인은?", "2월 조직C 비용이 왜 자꾸 늘어?",
                        "2026-02 조직C 조사분석비 갭은 얼마이고, 사무실 옮기는 일정과 관련된 사유가 있어?"):
            out, _, _ = answer(ask(message))
            self.assertIsNotNone(out, message)

    def test_분석_코드가_없으면_기존_경로로(self):
        def missing(env):
            raise ModuleNotFoundError("qna")
        out = asyncio.run(qb.try_answer(ask(), [], api_factory=FakeApi, loader=missing, env=ON))
        self.assertIsNone(out)


class AnswerTest(unittest.TestCase):

    def test_경영기획_질문은_요청자_권한으로_5종을_모아_QnA_답을_돌려준다(self):
        out, api, analysis = answer(ask(), history=[("1월은?", "1월 답")])

        self.assertEqual(out, {"reply_text": "2월 조직B 매출은 …", "agent_proposal_ids": []})
        self.assertEqual(api.user, "1361")
        be, message, history, user = analysis.calls["build"]
        self.assertEqual(set(be), {"organizations", "cycle", "aggregates", "grids", "gap_analysis_reasons",
                                   "can_view_unapproved", "submissions", "gap_analysis_plan"})
        self.assertEqual(be["organizations"], [{"organization_id": "1343", "organization_name": "조직B"}])
        self.assertEqual(be["cycle"]["collection_cycle_id"], "788")   # 열린 회차 중 가장 늦은 것
        self.assertIn("/aggregates?collection_cycle_id=788", api.paths)
        self.assertIn("/gap-analysis/reasons?collection_cycle_id=788", api.paths)
        self.assertEqual([g["parse_run_id"] for g in be["grids"]], ["1440", "1986", "2001"])   # 승인본 + 검토 대기 제출본
        self.assertEqual((message, user), ("2월 조직B 매출 갭 원인은?", "1361"))
        self.assertEqual(history, [{"message": "1월은?", "reply_text": "1월 답"}])

    def test_QnA_모델_호출도_Gateway_주소와_별칭으로(self):
        _, _, analysis = answer(ask())
        client = analysis.calls["run"][1]["llm_client"]
        self.assertEqual(client.kw["llm_model"], "ax-default")
        self.assertEqual(client.kw["max_tokens"], 4000)
        self.assertEqual(str(client.kw["openai_client"].base_url), "http://gateway/v1/")
        self.assertEqual(client.kw["openai_client"].max_retries, 0)

    def test_Gateway_필수인데_주소가_없으면_보내지_않는다(self):
        with self.assertRaises(SystemExit):
            answer(ask(), env={**ON, "OPENAI_API_KEY": "k", "AX_REQUIRE_GATEWAY": "true"})

    def test_검토_대기_판별용_제출_현황은_가공_없이_그대로_넘긴다(self):
        """분석 #669: 검토 대기 상태·권한 조직 판별은 분석 be_inputs가 한다. 브리지는 원문만 넘긴다."""
        _, api, analysis = answer(ask())
        be = analysis.calls["build"][0]
        self.assertIs(be["can_view_unapproved"], True)
        self.assertIs(be["submissions"], SUBMISSIONS)
        self.assertIn("/submissions?collection_cycle_id=788", api.paths)

    def test_검토_대기_소명_금액은_회차_수집월_계획_대비_갭으로(self):
        """account_amounts.amount는 직전 승인본 대비만이라 계획 대비 소명은 null이다. 분석 쪽이 이 응답에서 읽는다."""
        _, api, analysis = answer(ask())
        self.assertIs(analysis.calls["build"][0]["gap_analysis_plan"], GAP_PLAN)
        self.assertIn("/gap-analysis?collection_cycle_id=788&period_month=2026-02&comparison_basis=PLAN", api.paths)

    def test_검토_대기_제출본_grid는_마지막_제출_것만(self):
        _, api, _ = answer(ask())
        self.assertNotIn("/parse-runs/1999/grid", api.paths)   # 같은 버전의 앞선 제출본은 부르지 않는다
        self.assertNotIn("/parse-runs/1990/grid", api.paths)   # 승인본 grid는 집계의 반영본 기준 그대로

    def test_요청한_회차를_쓴다(self):
        _, api, analysis = answer(ask(collection_cycle_id="787"))
        self.assertEqual(analysis.calls["build"][0]["cycle"]["collection_cycle_id"], "787")

    def test_없는_회차면_입력_불가로_끝낸다(self):
        with self.assertRaises(qb.QnAInputRejected):
            answer(ask(collection_cycle_id="999"))

    def test_입력_변환이_막으면_입력_불가로_끝낸다(self):
        with self.assertRaises(qb.QnAInputRejected):
            answer(ask(), analysis=FakeAnalysis(build_error=ValueError("cycle 없음")))


class VerifyPendingTest(unittest.TestCase):
    """검토 대기 소명은 소명 검증 요청일 때만 연다(12/2 분석 B 제안 1안 + 시연 전 임시 2안)."""

    def test_일반_질문은_승인본만(self):
        out, _, analysis = answer(ask("2월 조직C 소명 검토 대기 건은?"))   # 키워드가 있어도 플래그가 꺼져 있으면
        self.assertIs(analysis.calls["verify"], False)
        self.assertNotIn("verify_document_version_id", analysis.calls["build"][0])
        self.assertEqual(out["reply_text"], "2월 조직B 매출은 …")

    def test_1안_검토_대기_버전을_붙여_물으면_그_버전만_연다(self):
        out, _, analysis = answer(ask("이 버전 소명 맞나요?", document_version_id="2196"))
        self.assertIs(analysis.calls["verify"], True)
        self.assertEqual(analysis.calls["build"][0]["verify_document_version_id"], "2196")
        self.assertTrue(out["reply_text"].startswith(qb.UNAPPROVED_NOTICE))

    def test_1안_검토_대기가_아닌_버전이면_키워드가_있어도_열지_않는다(self):
        env = {**ON, qb.VERIFY_KEYWORDS_FLAG: "on", "OPENAI_API_KEY": "k"}
        for version in ("2190", "2195", "9999"):   # 승인본, 대체됨, 이 회차에 없음
            _, _, analysis = answer(ask("미승인 소명 검증", document_version_id=version), env=env)
            self.assertIs(analysis.calls["verify"], False, version)

    def test_요청했어도_분석이_미승인을_열지_않았으면_안내를_붙이지_않는다(self):
        """검토 대기 버전에 소명이 없거나 계획 대비 갭과 맞지 않으면 분석은 승인본만 쓴다(include_unapproved=False)."""
        out, _, analysis = answer(ask("이 버전 소명 맞나요?", document_version_id="2196"),
                                  analysis=FakeAnalysis(opens_unapproved=False))
        self.assertIs(analysis.calls["verify"], True)
        self.assertFalse(out["reply_text"].startswith(qb.UNAPPROVED_NOTICE))
        self.assertEqual(out["reply_text"], "2월 조직B 매출은 …")

    def test_2안_플래그를_켜면_키워드로_연다(self):
        env = {**ON, qb.VERIFY_KEYWORDS_FLAG: "on", "OPENAI_API_KEY": "k"}
        out, _, analysis = answer(ask("조직C 검토 대기 소명 검증해 줘"), env=env)
        self.assertIs(analysis.calls["verify"], True)
        self.assertNotIn("verify_document_version_id", analysis.calls["build"][0])
        self.assertTrue(out["reply_text"].startswith(qb.UNAPPROVED_NOTICE))

    def test_2안_검토_대기_버전이_없으면_키워드여도_열지_않는다(self):
        self.assertEqual(qb.verify_target({"message": "미승인 소명", "document_version_id": None},
                                          [SUBMISSIONS[1]], {qb.VERIFY_KEYWORDS_FLAG: "on"}), (False, None))

    def test_조직_담당자는_키워드여도_QnA로_오지_않는다(self):
        env = {**ON, qb.VERIFY_KEYWORDS_FLAG: "on", "OPENAI_API_KEY": "k"}
        out, _, analysis = answer(ask("미승인 소명 검증"), role="ORG_MEMBER", env=env)
        self.assertIsNone(out)
        self.assertNotIn("build", analysis.calls)


class VectorSearchTest(unittest.TestCase):
    """RAG 3단계(12/4): AX_VECTOR_SEARCH=on이면 분석 QnA의 reason_searcher에 BE 유사 검색을 붙인다(vector_store는 건드리지 않는다)."""

    VEC = {**ON, "OPENAI_API_KEY": "agent-key", "OPENAI_BASE_URL": "http://gateway/v1", "AX_VECTOR_SEARCH": "on"}

    def answer_with(self, run, env):
        apis = []

        class SearchApi(FakeApi):
            def post(self, path, body):
                self.paths.append(("POST", path))
                return []

        def factory(user):
            apis.append(SearchApi(user))
            return apis[-1]

        analysis = FakeAnalysis()
        asyncio.run(qb.try_answer(run, [], api_factory=factory, loader=analysis, env=env))
        return analysis.calls["run"][1], apis[0]

    def test_켜져_있으면_reason_searcher만_넘기고_사전_검색은_하지_않는다(self):
        kw, api = self.answer_with(ask(), self.VEC)
        self.assertTrue(callable(kw.get("reason_searcher")))
        self.assertIsNone(kw.get("vector_store"))   # R′·F6 이력 경로는 그대로
        self.assertNotIn(("POST", "/search-documents/search"), api.paths)
        self.assertEqual(kw["llm_client"].kw["embedding_model"], "ax-embedding")   # 질문 임베딩도 같은 Gateway 별칭

    def test_꺼져_있으면_둘_다_넘기지_않고_BE_검색도_없다(self):
        kw, api = self.answer_with(ask(), {**self.VEC, "AX_VECTOR_SEARCH": "off"})
        self.assertNotIn("reason_searcher", kw)
        self.assertNotIn("vector_store", kw)
        self.assertNotIn(("POST", "/search-documents/search"), api.paths)

    def test_미승인_소명을_여는_검증_질문은_검색기를_넘기지_않는다(self):
        kw, _ = self.answer_with(ask(document_version_id="2196"), self.VEC)
        self.assertNotIn("reason_searcher", kw)
        self.assertNotIn("vector_store", kw)

    def test_검색기는_플래그와_승인본_전용일_때만_만든다(self):
        self.assertIsNotNone(qb.reason_searcher_for(object(), False, self.VEC))
        self.assertIsNone(qb.reason_searcher_for(object(), True, self.VEC))
        self.assertIsNone(qb.reason_searcher_for(object(), False, {}))


class CycleRuleTest(unittest.TestCase):

    def test_열린_회차가_없으면_가장_늦은_회차(self):
        closed = [{**c, "collection_cycle_status": "CLOSED"} for c in CYCLES]
        self.assertEqual(qb.pick_cycle(closed)["collection_cycle_id"], "789")

    def test_회차가_하나도_없으면_None(self):
        self.assertIsNone(qb.pick_cycle([]))


class ExecutorTest(unittest.TestCase):

    def test_QnA가_답하면_조회_대화_Agent를_부르지_않는다(self):
        async def qna(run, history):
            return {"reply_text": "QnA 답", "agent_proposal_ids": []}
        with mock.patch.object(qb, "try_answer", qna), mock.patch.object(rx, "_ask") as old:
            out = asyncio.run(rx.execute(ask()))
        self.assertEqual(out["reply_text"], "QnA 답")
        old.assert_not_called()

    def test_QnA가_맡지_않으면_기존_조회_대화로(self):
        async def none(run, history):
            return None

        async def old(run, history):
            return {"reply_text": "기존 답", "agent_proposal_ids": []}
        with mock.patch.object(qb, "try_answer", none), mock.patch.object(rx, "_ask", old):
            self.assertEqual(asyncio.run(rx.execute(ask()))["reply_text"], "기존 답")

    def test_입력_불가는_다시_해도_같은_실패로(self):
        async def rejected(run, history):
            raise qb.QnAInputRejected("회차 없음")
        with mock.patch.object(qb, "try_answer", rejected):
            with self.assertRaises(rx.RunRejected) as caught:
                asyncio.run(rx.execute(ask()))
        self.assertEqual(caught.exception.code, "QNA_INPUT_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
