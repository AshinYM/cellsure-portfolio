"""16장 사내 알림 MCP 시험. BE·Teams·메일 없이(가짜 사용자 목록, 가짜 Graph)."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx2
from mcp import Client

from cellsure_ax import a2a, audit_sink, dept_agent, notify_mcp, store

_audit_tmp = tempfile.TemporaryDirectory()


def setUpModule():
    # 감사 기록이 개발자의 var/audit.db에 쌓이지 않게 임시 저장소를 쓴다
    audit_sink._store = audit_sink.AuditStore(Path(_audit_tmp.name) / "audit.db")


def tearDownModule():
    audit_sink._store = None
    _audit_tmp.cleanup()

USERS = [
    {"user": {"app_user_id": 8, "app_user_email": "dept.y@corp.example", "app_user_display_name": "부서Y 담당",
              "app_user_active": True}, "memberships": []},
    {"user": {"app_user_id": 9, "app_user_email": "left@corp.example", "app_user_display_name": "퇴사",
              "app_user_active": False}, "memberships": []},
]


class FakeApi:
    def __init__(self, uid):
        self.user_id = uid

    def get(self, path):
        assert path == "/users"
        return USERS


NOTICE = {"recipient_user_id": "8", "kind": "AGGREGATE_HOLD", "title": "회차 788 집계 보류 — 할 일 1건",
          "message": "조직Y 첨부1 2026: 이 회차 파일을 올려 주세요.", "link_path": "/cycles/788"}


class NotifyFixture(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.outbox, self.audit = d / "outbox.jsonl", d / "audit.jsonl"
        for p in (mock.patch.object(notify_mcp, "DIRECTORY", notify_mcp.Directory("1", api_factory=FakeApi)),
                  mock.patch.object(notify_mcp, "SENDER", notify_mcp.LogSender(self.outbox)),
                  mock.patch.object(notify_mcp, "AUDIT_PATH", self.audit),
                  mock.patch.object(notify_mcp, "DEDUP", store.Dedup(store.Db(store.MEMORY), 600)),
                  mock.patch.object(notify_mcp, "WEB_URL", "https://cellsure.intra.example")):
            p.start()
            self.addCleanup(p.stop)

    def call(self, *, meta=None, **over):
        async def go():
            async with Client(notify_mcp.server) as c:
                r = await c.call_tool("notify_person", {**NOTICE, **over}, meta=meta)
                return json.loads(r.content[0].text)
        return asyncio.run(go())


class NotifyMcpTest(NotifyFixture):

    def test_CellSure_사용자에게_링크로_알리고_기록에는_본문을_남기지_않는다(self):
        out = self.call()

        self.assertEqual((out["status"], out["channel"], out["url"]),
                         ("QUEUED", "teams", "https://cellsure.intra.example/cycles/788"))
        sent = json.loads(self.outbox.read_text())
        self.assertEqual((sent["to"], sent["message"]), (8, NOTICE["message"]))
        audit = json.loads(self.audit.read_text())
        self.assertEqual((audit["to"], audit["kind"], audit["outcome"]), ("8", "AGGREGATE_HOLD", "QUEUED"))
        self.assertNotIn("올려 주세요", self.audit.read_text())
        self.assertNotIn("corp.example", self.audit.read_text())

    def test_금액과_증감률은_보내지_않고_날짜와_회차_번호는_된다(self):
        for text in ("A1000 22,949천원 감소", "증감 6.0% 초과", "32000원 차이", "1,234,567"):
            out = self.call(message=text)
            self.assertEqual(out["error"], "CONTENT_HAS_AMOUNT", text)
        self.assertEqual(self.call(message="2026-02 회차 788 파일을 올려 주세요")["status"], "QUEUED")
        self.assertEqual(self.call(title="제목 30,000천원")["error"], "CONTENT_HAS_AMOUNT")

    def test_CellSure_밖의_링크는_넣을_수_없다(self):
        for link in ("https://evil.example/x", "//evil.example", "cycles/788", "/a?u=http://x"):
            self.assertEqual(self.call(link_path=link)["error"], "INVALID_LINK", link)

    def test_비활성이거나_없는_사람에게는_보내지_않는다(self):
        for uid in ("9", "404"):
            self.assertEqual(self.call(recipient_user_id=uid)["error"], "RECIPIENT_NOT_FOUND", uid)
        self.assertFalse(self.outbox.exists())

    def test_같은_알림은_10분_안에_다시_보내지_않는다(self):
        self.assertEqual(self.call()["status"], "QUEUED")
        self.assertEqual(self.call()["status"], "DUPLICATE")
        self.assertEqual(self.call(channel="mail")["status"], "QUEUED")   # 경로가 다르면 다른 알림
        # 같은 원장의 새 버전: 제목이 같아도 링크가 다르면 다른 알림이다(CELL-205 중계에서 새 버전 Ping이 빠졌다)
        self.assertEqual(self.call(link_path="/cycles/789")["status"], "QUEUED")
        self.assertEqual(len(self.outbox.read_text().splitlines()), 3)

    def test_같은_버전의_두_반려_알림은_둘_다_보내고_같은_사건의_재시도만_중복이다(self):
        args = {"kind": "REASON_REJECTED", "link_path": "/versions/5101"}
        first = self.call(**args, meta={"cellsure/notification_id": "11"})
        second = self.call(**args, meta={"cellsure/notification_id": "12"})
        retry = self.call(**args, title="반려 안내", meta={"cellsure/notification_id": "12"})

        self.assertEqual([first["status"], second["status"], retry["status"]], ["QUEUED", "QUEUED", "DUPLICATE"])
        self.assertEqual(len(self.outbox.read_text().splitlines()), 2)

    def test_재시작해도_중복을_기억한다(self):
        """C2: 중복 기록이 메모리가 아니라 저장소에 있다. 프로세스가 다시 떠도 같은 알림을 또 보내지 않는다."""
        path = str(Path(self.outbox).parent / "ax.db")
        with mock.patch.object(notify_mcp, "DEDUP", store.Dedup(store.Db(path), 600)):
            self.assertEqual(self.call()["status"], "QUEUED")
        with mock.patch.object(notify_mcp, "DEDUP", store.Dedup(store.Db(path), 600)):   # 새 프로세스
            self.assertEqual(self.call()["status"], "DUPLICATE")

    def test_보낸_뒤에만_중복으로_기록한다(self):
        class Failing:
            name = "failing"

            def send(self, *a):
                raise notify_mcp.SendError("Graph 503")
        with mock.patch.object(notify_mcp, "SENDER", Failing()):
            self.assertEqual(self.call()["error"], "SEND_FAILED")
        self.assertEqual(self.call()["status"], "QUEUED")   # 실패한 알림은 다시 보낼 수 있다

    def test_정해진_종류만_받는다(self):
        out = notify_mcp.check_notice("MARKETING", "제목", "본문", "/")
        self.assertEqual(out["error"], "UNKNOWN_KIND")


class GraphSenderTest(unittest.TestCase):

    def sender(self, status=202, teams_status=204, lookup=None, fallback=True, sleeps=None, **kw):
        """status는 sendMail, teams_status는 sendActivityNotification, lookup은 /users 조회 응답(value 목록)."""
        self.requests = []
        lookup = [{"id": "guid-8", "userPrincipalName": "dept.y@corp.example"}] if lookup is None else lookup
        teams = teams_status if isinstance(teams_status, list) else [teams_status]
        self.sleeps = [] if sleeps is None else sleeps

        def handle(request):
            self.requests.append(request)
            path = request.url.path
            if path.endswith("/oauth2/v2.0/token"):
                return httpx2.Response(200, json={"access_token": "app-token", "expires_in": 3600})
            if path == "/v1.0/users":
                return httpx2.Response(200, json={"value": lookup})
            if path.endswith("/sendActivityNotification"):
                code = teams.pop(0) if len(teams) > 1 else teams[0]
                headers = {"Retry-After": "2"} if code == 429 else {"request-id": "req-teams"}
                return httpx2.Response(code, headers=headers)
            return httpx2.Response(status, headers={"request-id": "req-mail"})
        return notify_mcp.GraphSender("tenant-1", "client-1", "secret-1", "cellsure-noreply@corp.example",
                                      teams_app_id="app-1", mail_fallback=fallback, sleep=self.sleeps.append,
                                      http=httpx2.Client(transport=httpx2.MockTransport(handle)), **kw)

    def paths(self):
        return [r.url.path for r in self.requests]

    def test_메일은_보내는_계정_사서함으로_받는_사람_주소에_보낸다(self):
        s = self.sender()
        s.send("mail", USERS[0]["user"], "제목", "본문", "https://c/cycles/1")
        s.send("mail", USERS[0]["user"], "제목2", "본문", "https://c/cycles/1")

        paths = self.paths()
        self.assertEqual(paths.count("/tenant-1/oauth2/v2.0/token"), 1)   # 토큰은 다시 쓴다
        mail = self.requests[1]
        self.assertEqual(mail.url.path, "/v1.0/users/cellsure-noreply@corp.example/sendMail")
        self.assertEqual(mail.headers["authorization"], "Bearer app-token")
        body = json.loads(mail.content)
        self.assertEqual(body["message"]["toRecipients"][0]["emailAddress"]["address"], "dept.y@corp.example")
        self.assertIn("https://c/cycles/1", body["message"]["body"]["content"])
        self.assertNotIn("/v1.0/users", paths)   # 메일은 주소로 보내 조회가 필요 없다

    def test_Teams는_이메일로_Graph에서_사용자를_찾아_그_ID로_활동_피드에_보낸다(self):
        s = self.sender()
        out = s.send("teams", USERS[0]["user"], "제목", "본문", "https://c/cycles/1")
        lookup, req = self.requests[1], self.requests[-1]
        self.assertEqual(lookup.url.params["$filter"],
                         "mail eq 'dept.y@corp.example' or userPrincipalName eq 'dept.y@corp.example'")
        self.assertEqual(req.url.path, "/v1.0/users/guid-8/teamwork/sendActivityNotification")
        body = json.loads(req.content)
        self.assertEqual((body["topic"]["webUrl"], body["teamsAppId"]), ("https://c/cycles/1", "app-1"))
        self.assertEqual((out["delivered"], out["channel"], out["fallback"], out["provider_message_id"]),
                         (True, "teams", False, "req-teams"))

    def test_같은_사용자는_한_번만_조회한다(self):
        s = self.sender()
        s.send("teams", USERS[0]["user"], "제목", "본문", "https://c/1")
        s.send("teams", USERS[0]["user"], "제목2", "본문", "https://c/2")
        self.assertEqual(self.paths().count("/v1.0/users"), 1)

    def test_이메일의_작은따옴표는_조회식에서_이스케이프한다(self):
        s = self.sender()
        s.send("teams", {"app_user_email": "o'neil@corp.example"}, "제목", "본문", "https://c/1")
        self.assertIn("mail eq 'o''neil@corp.example'", self.requests[1].url.params["$filter"])

    def test_Teams가_실패하면_메일로_폴백하고_메일_ID를_돌려준다(self):
        s = self.sender(teams_status=403)
        out = s.send("teams", USERS[0]["user"], "제목", "본문", "https://c/1")
        self.assertEqual((out["channel"], out["fallback"], out["provider_message_id"]), ("mail", True, "req-mail"))
        self.assertTrue(self.paths()[-1].endswith("/sendMail"))

    def test_Graph에_사용자가_없거나_Teams_앱_ID가_없어도_메일로_폴백한다(self):
        out = self.sender(lookup=[]).send("teams", USERS[0]["user"], "제목", "본문", "https://c/1")
        self.assertEqual((out["channel"], out["fallback"]), ("mail", True))
        s = self.sender()
        s.teams_app_id = None
        self.assertEqual(s.send("teams", USERS[0]["user"], "제목", "본문", "https://c/1")["channel"], "mail")

    def test_폴백을_끄면_Teams_실패를_그대로_알린다(self):
        with self.assertRaises(notify_mcp.SendError):
            self.sender(teams_status=403, fallback=False).send("teams", USERS[0]["user"], "제목", "본문", "https://c")
        self.assertNotIn("/v1.0/users/cellsure-noreply@corp.example/sendMail", self.paths())

    def test_폴백한_메일도_실패하면_보내지_못했다고_알린다(self):
        with self.assertRaises(notify_mcp.SendError):
            self.sender(teams_status=403, status=500).send("teams", USERS[0]["user"], "제목", "본문", "https://c")

    def test_Graph가_거절하면_보내지_못했다고_알린다(self):
        with self.assertRaises(notify_mcp.SendError):
            self.sender(status=403).send("mail", USERS[0]["user"], "제목", "본문", "https://c")

    def test_429는_Retry_After만큼_기다렸다가_다시_보낸다(self):
        s = self.sender(teams_status=[429, 204])
        out = s.send("teams", USERS[0]["user"], "제목", "본문", "https://c/1")
        self.assertEqual(self.sleeps, [2.0])
        self.assertEqual((out["channel"], out["fallback"]), ("teams", False))
        self.assertEqual(self.paths().count("/v1.0/users/guid-8/teamwork/sendActivityNotification"), 2)

    def test_Retry_After가_길면_기다리지_않고_다시_보낼_수_있는_실패로_알린다(self):
        s = self.sender(status=429)
        s.http = httpx2.Client(transport=httpx2.MockTransport(
            lambda r: httpx2.Response(200, json={"access_token": "t", "expires_in": 3600})
            if r.url.path.endswith("/token") else httpx2.Response(429, headers={"Retry-After": "300"})))
        with self.assertRaises(notify_mcp.SendError) as ctx:
            s.send("mail", USERS[0]["user"], "제목", "본문", "https://c")
        self.assertEqual((ctx.exception.code, self.sleeps), ("RATE_LIMITED", []))

    def test_429가_계속되면_횟수를_넘기고_멈춘다(self):
        s = self.sender(status=429)
        s.http = httpx2.Client(transport=httpx2.MockTransport(
            lambda r: httpx2.Response(200, json={"access_token": "t", "expires_in": 3600})
            if r.url.path.endswith("/token") else httpx2.Response(429, headers={"Retry-After": "1"})))
        with self.assertRaises(notify_mcp.SendError) as ctx:
            s.send("mail", USERS[0]["user"], "제목", "본문", "https://c")
        self.assertEqual(ctx.exception.code, "RATE_LIMITED")
        self.assertEqual(len(self.sleeps), notify_mcp.GraphSender.MAX_RETRIES)

    def test_Retry_After가_없거나_이상하면_기본_대기를_쓴다(self):
        self.assertEqual(notify_mcp.GraphSender.retry_wait(httpx2.Response(429)), 2.0)
        self.assertEqual(notify_mcp.GraphSender.retry_wait(httpx2.Response(429, headers={"Retry-After": "soon"})), 2.0)
        self.assertEqual(notify_mcp.GraphSender.retry_wait(httpx2.Response(429, headers={"Retry-After": "0"})), 0.0)

    def test_환경변수로_메일_폴백을_끈다(self):
        base = {"AX_GRAPH_TENANT": "t", "AX_GRAPH_CLIENT_ID": "c", "AX_GRAPH_CLIENT_SECRET": "s",
                "AX_GRAPH_MAIL_FROM": "m@corp.example"}
        with mock.patch.dict("os.environ", base, clear=True):
            self.assertTrue(notify_mcp.GraphSender.from_env().mail_fallback)
        with mock.patch.dict("os.environ", {**base, "AX_GRAPH_MAIL_FALLBACK": "false"}, clear=True):
            self.assertFalse(notify_mcp.GraphSender.from_env().mail_fallback)


class FallbackToolTest(NotifyFixture):
    """notify_person이 폴백·provider_message_id·RATE_LIMITED를 그대로 내보낸다."""

    def use_sender(self, sender):
        p = mock.patch.object(notify_mcp, "SENDER", sender)
        p.start()
        self.addCleanup(p.stop)

    def test_폴백으로_보냈으면_실제_경로와_메시지_ID를_알리고_감사에_남긴다(self):
        class Sender:
            name = "graph"

            def send(self, *a):
                return {"delivered": True, "channel": "mail", "fallback": True, "provider_message_id": "req-1"}

        self.use_sender(Sender())
        out = self.call()
        self.assertEqual((out["status"], out["channel"], out["fallback"], out["provider_message_id"]),
                         ("SENT", "mail", True, "req-1"))
        audit = json.loads(self.audit.read_text())
        self.assertEqual((audit["channel"], audit["outcome"]), ("mail", "SENT_FALLBACK"))

    def test_속도_제한은_RATE_LIMITED로_알린다(self):
        class Sender:
            name = "graph"

            def send(self, *a):
                raise notify_mcp.SendError("Graph 429", code="RATE_LIMITED")

        self.use_sender(Sender())
        self.assertEqual(self.call()["error"], "RATE_LIMITED")
        self.assertEqual(json.loads(self.audit.read_text())["outcome"], "RATE_LIMITED")


class FakeNotifier:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    async def notify(self, **args):
        if self.fail:
            raise ConnectionError("down")
        self.calls.append(args)
        return {"status": "QUEUED"}


DEPT = {"slug": "1", "organization_name": "조직Y", "division_name": None, "ledger_ids": ["7002", "7003"],
        "headquarters": [], "team_count": 0, "user_id": "8"}


def hold(*blockers):
    return {"parts": [a2a.data_part({"event": "AGGREGATE_HOLD", "collection_cycle_id": "788",
                                     "blockers": list(blockers)})]}


class DeptHoldNoticeTest(unittest.TestCase):

    def test_보류가_오면_부서_담당자에게_할_일만_숫자_없이_알린다(self):
        n = FakeNotifier()
        agent = dept_agent.DeptAgent(DEPT, "http://t", notifier=n)
        task = {"status": {}, "artifacts": []}
        asyncio.run(agent.handle(task, hold(
            {"ledger_id": "7002", "ledger_name": "조직Y 첨부1 2026", "state": "NOT_SUBMITTED"},
            {"ledger_id": "7003", "ledger_name": "조직Y 첨부2 2026", "state": "PENDING_REVIEW"})))

        self.assertEqual(len(n.calls), 1)
        args = n.calls[0]
        self.assertEqual((args["recipient_user_id"], args["kind"], args["link_path"]), ("8", "AGGREGATE_HOLD", "/submissions"))
        self.assertIn("올려 주세요", args["message"])
        self.assertNotIn("첨부2", args["message"])   # 경영기획 검토 중인 원장은 부서가 할 일이 없다
        self.assertIsNone(notify_mcp.check_notice(args["kind"], args["title"], args["message"], args["link_path"]))
        self.assertEqual([a["name"] for a in task["artifacts"]], ["hold_ack", "person_notice"])

    def test_할_일이_없거나_알림이_꺼져_있으면_보내지_않는다(self):
        n = FakeNotifier()
        agent = dept_agent.DeptAgent(DEPT, "http://t", notifier=n)
        asyncio.run(agent.handle({"status": {}, "artifacts": []},
                                 hold({"ledger_id": "7003", "ledger_name": "조직Y 첨부2 2026", "state": "PENDING_REVIEW"})))
        self.assertEqual(n.calls, [])
        task = {"status": {}, "artifacts": []}
        asyncio.run(dept_agent.DeptAgent(DEPT, "http://t").handle(task, hold(
            {"ledger_id": "7002", "ledger_name": "조직Y 첨부1 2026", "state": "NOT_SUBMITTED"})))
        self.assertEqual([a["name"] for a in task["artifacts"]], ["hold_ack"])

    def test_알림이_실패해도_보류_응답은_남는다(self):
        agent = dept_agent.DeptAgent(DEPT, "http://t", notifier=FakeNotifier(fail=True))
        task = {"status": {}, "artifacts": []}
        asyncio.run(agent.handle(task, hold({"ledger_id": "7002", "ledger_name": "조직Y 첨부1 2026", "state": "NOT_SUBMITTED"})))
        self.assertEqual(task["artifacts"][0]["name"], "hold_ack")
        self.assertEqual(task["artifacts"][1]["parts"][0]["data"]["error"], "NOTIFY_FAILED")


if __name__ == "__main__":
    unittest.main()


class FakeLedgerApi:
    def __init__(self, uid):
        self.user_id = uid

    def get(self, path):
        return {"version": {"ledger_id": "7002"}}


def rejected():
    return {"parts": [a2a.data_part({"event": "REASON_REJECTED", "document_version_id": "5101"})]}


class DeptRejectNoticeTest(unittest.TestCase):

    def run_reject(self, out, notifier):
        agent = dept_agent.DeptAgent(DEPT, "http://t", api_factory=FakeLedgerApi, notifier=notifier)
        task = {"status": {}, "artifacts": []}
        with mock.patch.object(dept_agent, "revise", mock.AsyncMock(return_value=out)):
            asyncio.run(agent.handle(task, rejected()))
        return task

    def test_보완_초안을_만들면_초안이_있는_버전으로_안내한다(self):
        n = FakeNotifier()
        out = {"answer": "상태: 제안함\n초안: A1000 22,949천원 감소 …", "status": "PROPOSED", "trace": [
            {"tool": "propose_reason_submission", "args": {"document_version_id": "5102", "gap_cell_ids": ["1"]},
             "result": json.dumps({"pending_id": 4, "status": "PENDING"})}]}
        task = self.run_reject(out, n)

        args = n.calls[0]
        self.assertEqual((args["kind"], args["recipient_user_id"], args["link_path"]),
                         ("REVISION_DRAFT_READY", "8", "/versions/5102"))   # 반려된 5101이 아니라 다시 올린 5102
        self.assertIn("#4", args["message"])
        self.assertIn("보완 초안 준비됨", args["title"])
        self.assertNotIn("22,949", args["message"])   # Agent 답(금액 포함)을 그대로 보내지 않는다
        self.assertIsNone(notify_mcp.check_notice(args["kind"], args["title"], args["message"], args["link_path"]))
        self.assertEqual([a["name"] for a in task["artifacts"]], ["revision_draft", "person_notice"])

    def test_초안이_없으면_알리지_않는다_반려_사실은_BE가_알린다(self):
        # 11/26 PM: 반려 알림은 BE REJECTED 하나. 부서 Agent는 "보완 초안 준비됨"만 알린다
        for status in ("NEEDS_INPUT", "NEEDS_REUPLOAD"):
            n = FakeNotifier()
            task = self.run_reject({"answer": "…", "status": status, "trace": []}, n)
            self.assertEqual(n.calls, [], status)
            self.assertEqual([a["name"] for a in task["artifacts"]], ["revision_draft"], status)

    def test_알림이_꺼져_있거나_실패해도_보완_결과는_남는다(self):
        out = {"answer": "상태: 제안함", "status": "PROPOSED", "trace": [
            {"tool": "propose_reason_submission", "args": {"document_version_id": "5102", "gap_cell_ids": ["1"]},
             "result": json.dumps({"pending_id": 4, "status": "PENDING"})}]}
        task = self.run_reject(out, None)
        self.assertEqual([a["name"] for a in task["artifacts"]], ["revision_draft"])
        task = self.run_reject(out, FakeNotifier(fail=True))
        self.assertEqual(task["artifacts"][1]["parts"][0]["data"]["error"], "NOTIFY_FAILED")

    def test_이미_해결된_반려는_사람에게_알리지_않는다(self):
        n = FakeNotifier()
        task = self.run_reject({"answer": "상태: 해결됨", "status": "ALREADY_RESOLVED", "trace": []}, n)
        self.assertEqual(n.calls, [])
        self.assertEqual(task["artifacts"][0]["parts"][1]["data"]["status"], "ALREADY_RESOLVED")
