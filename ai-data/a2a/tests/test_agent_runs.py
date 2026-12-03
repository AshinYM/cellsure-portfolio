"""F1: 실행 요청 워커(API-AX-10·11). 가짜 BE가 BE 계약(잠금·5분 만료·3회·완료 뒤 409)을 흉내 낸다."""

import asyncio
import io
import json
import unittest
from contextlib import redirect_stderr
from unittest import mock
from urllib.error import HTTPError

from cellsure_ax import agent_runs, run_executors as rx
from cellsure_ax.cellsure_api import ApiError

LOCK_SECONDS, MAX_ATTEMPTS = 300, 3


class FakeBe:
    """BE agent_runs 계약 초안 3.3. now를 직접 움직여 잠금 만료를 본다."""

    def __init__(self):
        self.now, self.rows, self.results, self.fail_queue, self.fail_result = 0, {}, [], None, None

    def add(self, run_id, kind="ASK", user="8", message="질문", parent=None, **over):
        self.rows[str(run_id)] = {"agent_run_id": str(run_id), "agent_run_kind": kind, "requester_app_user_id": user,
                                  "document_version_id": None, "collection_cycle_id": None, "message": message,
                                  "parent_agent_run_id": parent, "attempt_count": 0, "status": "PENDING",
                                  "locked_at": None, **over}

    def queue(self, limit):
        if self.fail_queue:
            raise self.fail_queue
        out = []
        for r in self.rows.values():
            stale = r["status"] == "RUNNING" and self.now - r["locked_at"] > LOCK_SECONDS
            if len(out) < limit and (r["status"] == "PENDING" or stale):
                if r["attempt_count"] >= MAX_ATTEMPTS:
                    r.update(status="FAILED", error_code="MAX_ATTEMPTS")
                    continue
                r.update(status="RUNNING", locked_at=self.now, attempt_count=r["attempt_count"] + 1)
                item = {k: r[k] for k in ("agent_run_id", "agent_run_kind", "requester_app_user_id",
                                         "document_version_id", "collection_cycle_id", "message",
                                         "parent_agent_run_id", "attempt_count")}
                turns = []
                parent = self.rows.get(r["parent_agent_run_id"])
                while parent and parent["requester_app_user_id"] == r["requester_app_user_id"] and len(turns) < 6:
                    turns.append({"message": parent["message"], "reply_text": parent.get("reply_text")})
                    parent = self.rows.get(parent["parent_agent_run_id"])
                out.append({**item, "history": list(reversed(turns))})
        return out

    def result(self, run_id, body):
        if self.fail_result:
            raise self.fail_result
        row = self.rows[str(run_id)]
        if row["status"] in ("SUCCEEDED", "FAILED"):
            raise ApiError(409, "CONFLICT", "이미 끝난 실행")
        row.update(status=body["status"], error_code=body.get("error_code"), reply_text=body.get("reply_text"))
        self.results.append((str(run_id), body))


def worker(be, execute, **kw):
    return agent_runs.RunWorker(be, execute, log=lambda m: None, **kw)


def done(reply="답", ids=()):
    async def execute(run, history=()):
        return {"reply_text": reply, "agent_proposal_ids": list(ids)}
    return execute


def failing(exc):
    async def execute(run, history=()):
        raise exc
    return execute


def go(w, limit=3):
    return asyncio.run(w.run_once(limit))


class SuccessTest(unittest.TestCase):

    def test_가져가_실행하고_답과_제안_ID를_기록한다(self):
        be = FakeBe()
        be.add(1, "DRAFT_REASON", document_version_id="5001")
        counts = go(worker(be, done("초안입니다", [41, 42])))

        self.assertEqual(counts["SUCCEEDED"], 1)
        run_id, body = be.results[0]
        self.assertEqual((run_id, body), ("1", {"status": "SUCCEEDED", "reply_text": "초안입니다",
                                               "agent_proposal_ids": [41, 42], "attempt_count": 1}))

    def test_한_번에_limit_건만_가져간다(self):
        be = FakeBe()
        for i in range(1, 6):
            be.add(i)
        seen = []

        async def execute(run, history=()):
            seen.append(run["agent_run_id"])
            return {"reply_text": "ok", "agent_proposal_ids": []}
        go(worker(be, execute), limit=2)
        self.assertEqual(seen, ["1", "2"])

    def test_이미_잠근_요청은_다시_주지_않아_두_번_실행되지_않는다(self):
        be = FakeBe()
        be.add(1)
        calls = []

        async def execute(run, history=()):
            calls.append(run["attempt_count"])
            return {"reply_text": "ok", "agent_proposal_ids": []}
        w = worker(be, execute)
        go(w)
        go(w)
        self.assertEqual(calls, [1])


class HistoryTest(unittest.TestCase):

    def test_같은_요청자의_이전_대화를_오래된_순으로_전달한다(self):
        be = FakeBe()
        histories = []

        async def execute(run, history):
            histories.append(history)
            return {"reply_text": "답 " + run["agent_run_id"], "agent_proposal_ids": []}

        w = worker(be, execute)
        be.add(1, message="열린 회차?")
        self.assertEqual(go(w)["SUCCEEDED"], 1)
        be.add(2, message="그 중 미제출?", parent="1")
        self.assertEqual(go(w)["SUCCEEDED"], 1)
        be.add(3, message="원인도 알려줘", parent="2")
        self.assertEqual(go(w)["SUCCEEDED"], 1)
        self.assertEqual(histories[-1], [("열린 회차?", "답 1"), ("그 중 미제출?", "답 2")])

    def test_새_워커도_BE가_준_이력을_사용한다(self):
        be = FakeBe()
        be.add(1, message="이전 질문")
        go(worker(be, done("이전 답")))
        be.add(2, parent="1")
        seen = []

        async def execute(run, history):
            seen.extend(history)
            return {"reply_text": "새 답", "agent_proposal_ids": []}

        self.assertEqual(go(worker(be, execute))["SUCCEEDED"], 1)
        self.assertEqual(seen, [("이전 질문", "이전 답")])

    def test_BE가_이력을_주지_않으면_실행_전에_실패한다(self):
        be = FakeBe()
        be.add(1)
        go(worker(be, done()))
        be.add(2, parent="1", user="9")
        self.assertEqual(go(worker(be, done()))["FAILED"], 1)
        self.assertEqual(be.results[-1][1]["error_code"], "HISTORY_UNAVAILABLE")
        self.assertIn("현재 버전", be.results[-1][1]["error_message"])
        self.assertIn("부모 실행 없이", be.results[-1][1]["error_message"])

    def test_대화_깊이에_상한이_있다(self):
        be = FakeBe()
        seen = []

        async def execute(run, history):
            seen.append(history)
            return {"reply_text": "답", "agent_proposal_ids": []}

        for i in range(1, 12):
            be.add(i, parent=str(i - 1) if i > 1 else None)
        go(worker(be, execute), limit=11)
        self.assertEqual(len(seen[-1]), agent_runs.MAX_HISTORY_TURNS)


class FailureTest(unittest.TestCase):

    def test_다시_해도_같은_요청은_바로_FAILED로_기록하고_원문은_남기지_않는다(self):
        be = FakeBe()
        be.add(1, "DRAFT_REASON")
        counts = go(worker(be, failing(rx.RunRejected("INVALID_RUN", "DRAFT_REASON 요청에는 document_version_id가 필요합니다."))))

        self.assertEqual(counts["FAILED"], 1)
        _, body = be.results[0]
        self.assertEqual((body["status"], body["error_code"]), ("FAILED", "INVALID_RUN"))
        self.assertNotIn("reply_text", body)

    def test_BE_권한_오류는_다시_해도_같아_FAILED로_기록한다(self):
        be = FakeBe()
        be.add(1)
        go(worker(be, failing(ApiError(403, "FORBIDDEN", "그 버전은 볼 수 없습니다"))))
        _, body = be.results[0]
        self.assertEqual((body["status"], body["error_code"]), ("FAILED", "FORBIDDEN"))

    def test_일시_오류는_결과를_남기지_않아_BE가_잠금_만료_뒤_다시_준다(self):
        be = FakeBe()
        be.add(1)
        w = worker(be, failing(ApiError(503, "UNAVAILABLE", "")))

        self.assertEqual(go(w)["RETRY"], 1)
        self.assertEqual(be.results, [])
        self.assertEqual(go(w), agent_runs.empty_counts())   # 아직 잠겨 있다
        be.now += LOCK_SECONDS + 1
        self.assertEqual(go(w)["RETRY"], 1)
        self.assertEqual(be.rows["1"]["attempt_count"], 2)

    def test_마지막_시도도_일시_오류면_FAILED를_기록한다(self):
        be = FakeBe()
        be.add(1)
        w = worker(be, failing(rx.AgentUnavailable("max_steps 초과")))
        for _ in range(MAX_ATTEMPTS):
            go(w)
            be.now += LOCK_SECONDS + 1

        self.assertEqual(len(be.results), 1)
        _, body = be.results[0]
        self.assertEqual((body["status"], body["error_code"]), ("FAILED", "AGENT_UNAVAILABLE"))
        self.assertEqual(be.rows["1"]["attempt_count"], MAX_ATTEMPTS)
        self.assertNotIn("max_steps", json.dumps(body, ensure_ascii=False))   # 원문 오류는 BE에 보내지 않는다

    def test_모델이_입력_한도_초과로_거절하면_재시도하지_않고_이유를_남긴다(self):
        # QA A-1(12/4): 리포트 초안이 context_length_exceeded 400인데 5분 간격 재시도 끝에 10분 뒤 AGENT_UNAVAILABLE이었다
        class BadRequest(Exception):
            status_code, code = 400, "context_length_exceeded"

        be = FakeBe()
        be.add(1)
        counts = go(worker(be, failing(ExceptionGroup("tool loop", [BadRequest("too long")]))))

        self.assertEqual(counts["FAILED"], 1)
        _, body = be.results[0]
        self.assertEqual((body["status"], body["error_code"]), ("FAILED", "AGENT_INPUT_TOO_LARGE"))
        self.assertIn("좁혀", body["error_message"])
        self.assertEqual(be.rows["1"]["attempt_count"], 1)

    def test_쓰기_실행은_모델_거절이어도_제안_여부를_모르니_기존대로_결과_불명으로_끝낸다(self):
        class BadRequest(Exception):
            status_code, code = 400, "invalid_request_error"

        be = FakeBe()
        be.add(1, "DRAFT_REASON")
        go(worker(be, failing(BadRequest("bad"))))
        _, body = be.results[0]
        self.assertEqual(body["error_code"], "PROPOSAL_OUTCOME_UNCERTAIN")

    def test_429나_5xx_모델_오류는_예전처럼_일시_오류로_다시_준다(self):
        class RateLimited(Exception):
            status_code, code = 429, "rate_limit_exceeded"

        be = FakeBe()
        be.add(1)
        self.assertEqual(go(worker(be, failing(RateLimited("slow down"))))["RETRY"], 1)
        self.assertEqual(be.results, [])

    def test_제한_시간을_넘기면_일시_오류로_본다(self):
        be = FakeBe()
        be.add(1)

        async def slow(run, history=()):
            await asyncio.sleep(5)
        counts = go(worker(be, slow, timeout=0.01))
        self.assertEqual(counts["RETRY"], 1)

    def test_알_수_없는_예외도_일시_오류로_보고_로그에는_종류만_남긴다(self):
        be = FakeBe()
        be.add(1)
        logs = []
        w = agent_runs.RunWorker(be, failing(RuntimeError("프롬프트에 있던 거래처명")), log=logs.append)
        self.assertEqual(go(w)["RETRY"], 1)
        self.assertTrue(any("RuntimeError" in m for m in logs))
        self.assertFalse(any("거래처명" in m for m in logs))

    def test_결과_기록이_409면_다른_워커가_끝낸_것이라_넘어간다(self):
        be = FakeBe()
        be.add(1)
        be.fail_result = ApiError(409, "CONFLICT", "이미 끝남")
        self.assertEqual(go(worker(be, done()))["CONFLICT"], 1)

    def test_결과_기록이_안_되면_남은_요청은_계속_처리한다(self):
        be = FakeBe()
        be.add(1)
        be.add(2)
        be.fail_result = ApiError(503, "UNAVAILABLE", "")
        counts = go(worker(be, done()))
        self.assertEqual(counts["UNREPORTED"], 2)

    def test_결과_재전송은_새_시도_번호를_쓰고_Agent를_다시_부르지_않는다(self):
        be = FakeBe()
        be.add(1)
        be.fail_result = ApiError(503, "UNAVAILABLE", "")
        calls = []

        async def execute(run, history):
            calls.append(run["agent_run_id"])
            return {"reply_text": "같은 답", "agent_proposal_ids": []}

        w = worker(be, execute)
        self.assertEqual(go(w)["UNREPORTED"], 1)
        be.fail_result = None
        be.now += LOCK_SECONDS + 1
        self.assertEqual(go(w)["SUCCEEDED"], 1)
        self.assertEqual(calls, ["1"])
        self.assertEqual(be.results[0][1]["attempt_count"], 2)

    def test_모르는_종류는_실행기가_거절한_대로_FAILED(self):
        be = FakeBe()
        be.add(1, "WHATEVER")
        go(worker(be, rx.execute))
        self.assertEqual(be.results[0][1]["error_code"], "UNSUPPORTED_KIND")

    def test_BE_큐를_못_읽으면_예외로_알린다(self):
        be = FakeBe()
        be.fail_queue = ApiError(503, "UNAVAILABLE", "")
        with self.assertRaises(ApiError):
            go(worker(be, done()))

    def test_답이_너무_길면_자른다(self):
        be = FakeBe()
        be.add(1)
        go(worker(be, done("가" * 20000)))
        self.assertEqual(len(be.results[0][1]["reply_text"]), agent_runs.MAX_REPLY_CHARS)


class ApiClientTest(unittest.TestCase):

    def test_서비스_키로만_부르고_경로와_본문이_계약과_같다(self):
        sent = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(request, timeout=None):
            sent.append((request.get_method(), request.full_url, dict(request.header_items()), request.data))
            return Resp(json.dumps({"success": True, "data": []}).encode())

        api = agent_runs.AgentRunApi("run-key", "http://be/api/v1")
        with mock.patch("cellsure_ax.cellsure_api.urlopen", fake_urlopen):
            api.queue(3)
            api.result("9", {"status": "FAILED", "error_code": "X"})

        (m1, u1, h1, _), (m2, u2, h2, d2) = sent
        self.assertEqual((m1, u1), ("GET", "http://be/api/v1/agent-runs/queue?limit=3"))
        self.assertEqual((m2, u2, json.loads(d2)), ("POST", "http://be/api/v1/agent-runs/9/result",
                                                    {"status": "FAILED", "error_code": "X"}))
        self.assertEqual(h1["X-service-key"], "run-key")
        self.assertNotIn("X-on-behalf-of", h1)   # 큐·결과는 사용자를 대신하지 않는다
        self.assertNotIn("X-user-id", h1)

    def test_키가_없으면_시작하지_않는다(self):
        with self.assertRaises(SystemExit):
            agent_runs.AgentRunApi(None)


class StartupTest(unittest.TestCase):

    def test_대리_인증_키_없이는_시작하지_않는다(self):
        # 없으면 MCP가 개발용 헤더(X-User-Id)로 BE를 부른다. 운영 BE는 받지 않고 개발 BE에서는 아무나 대신할 수 있게 된다
        with mock.patch.dict("os.environ", {"AX_RUN_SERVICE_KEY": "k"}, clear=True), \
                self.assertRaises(SystemExit) as e:
            agent_runs.build_worker()
        self.assertIn("CELLSURE_SERVICE_KEY", str(e.exception))

    def test_둘_다_있으면_만든다(self):
        env = {"AX_RUN_SERVICE_KEY": "k1", "CELLSURE_SERVICE_KEY": "k2", "CELLSURE_API": "http://be/api/v1"}
        with mock.patch.dict("os.environ", env, clear=True):
            w = agent_runs.build_worker()
        self.assertEqual(w.api.base_url, "http://be/api/v1")


if __name__ == "__main__":
    unittest.main()
