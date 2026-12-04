"""18장 알림 중계기 시험(CELL-205). BE·사내 알림 MCP 없이(가짜 BE, 가짜 notify)."""

import asyncio
import json
import unittest
from unittest import mock

from mcp import Client

from cellsure_ax import notify_mcp, notify_relay, store
from cellsure_ax.cellsure_api import ApiError


def item(nid="11", kind="PING", rv=2, org="조직Y", user="8", version="5101"):
    return {"notification_id": nid, "notification_kind": kind, "notification_status": "SENDING",
            "notification_attempt_count": 0, "notification_row_version": rv, "document_version_id": version,
            "organization_name": org,
            "recipient": {"app_user_id": user, "email": "dept.y@corp.example", "display_name": "부서Y 담당"}}


class FakeBe:
    def __init__(self, items, conflict=()):
        self.items, self.conflict, self.recorded, self.limits = items, set(conflict), [], []

    def outbox(self, limit=50):
        self.limits.append(limit)
        return self.items

    def delivery(self, nid, body):
        if nid in self.conflict:
            raise ApiError(409, "CONFLICT", "다른 변경과 충돌했습니다.")
        self.recorded.append((nid, body))
        return {}


class FakeNotify:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, **args):
        self.calls.append(args)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def proposal_item(nid="21", proposal="77", user="12", org="조직Y"):
    """BE 계약 3.4: AGENT_PROPOSAL은 버전·조직 구성원 없이 수신자 사용자·제안으로 온다."""
    return {"notification_id": nid, "notification_kind": "AGENT_PROPOSAL", "notification_status": "SENDING",
            "notification_attempt_count": 0, "notification_row_version": 3, "document_version_id": None,
            "organization_name": org, "agent_proposal_id": proposal, "recipient_app_user_id": user}


class RelayTest(unittest.TestCase):

    def run_once(self, items, answers, conflict=()):
        be, notify, logs = FakeBe(items, conflict), FakeNotify(answers), []
        counts = notify_relay.relay_once(be, notify, limit=7, log=logs.append)
        return be, notify, counts, logs

    def test_보내면_SENT로_기록하고_가져갈_때_받은_row_version을_보낸다(self):
        be, notify, counts, _ = self.run_once([item(rv=2)], [{"status": "SENT", "channel": "teams"}])

        self.assertEqual(be.limits, [7])
        self.assertEqual(be.recorded, [("11", {"notification_row_version": 2, "result": "SENT",
                                                "provider_message_id": None})])
        args = notify.calls[0]
        self.assertEqual((args["recipient_user_id"], args["kind"], args["link_path"]), ("8", "GAP_PING", "/versions/5101"))
        self.assertEqual(counts, {"SENT": 1, "FAILED": 0, "SKIPPED": 0})

    def test_로그_보내기와_10분_안_중복은_보낸_것으로_본다(self):
        be, _, counts, _ = self.run_once([item("1"), item("2")], [{"status": "QUEUED"}, {"status": "DUPLICATE"}])
        self.assertEqual([b["result"] for _, b in be.recorded], ["SENT", "SENT"])

    def test_반려_중계는_같은_버전에서도_알림_행_ID를_구분하고_재시도에는_같은_ID를_쓴다(self):
        items = [item("11", "REJECTED"), item("12", "REJECTED"), item("12", "REJECTED", rv=4), item("13")]
        _, notify, _, _ = self.run_once(items, [{"status": "QUEUED"}] * 4)
        self.assertEqual([args.get("meta") for args in notify.calls],
                         [{"cellsure/notification_id": n} for n in ("11", "12", "12")] + [None])
        self.assertEqual({args["link_path"] for args in notify.calls}, {"/versions/5101"})

    def test_실패는_다시_보낼_수_있는지_가려_보내고_사유는_오류_코드만(self):
        answers = [{"error": "SEND_FAILED", "message": "보내지 못했습니다: Graph 503"},
                   {"error": "DIRECTORY_UNAVAILABLE", "message": "…"},
                   {"error": "RECIPIENT_NOT_FOUND", "message": "CellSure 활성 사용자가 아니라 보내지 않았습니다."},
                   {"error": "CONTENT_HAS_AMOUNT", "message": "…"},
                   {"error": "INVALID_NOTICE"}]
        be, _, counts, _ = self.run_once([item(str(i)) for i in range(5)], answers)

        got = [(b["retryable"], b["failure_reason"]) for _, b in be.recorded]
        self.assertEqual(got, [(True, "SEND_FAILED"), (True, "DIRECTORY_UNAVAILABLE"), (False, "RECIPIENT_NOT_FOUND"),
                               (False, "CONTENT_HAS_AMOUNT"), (False, "INVALID_NOTICE")])
        self.assertNotIn("Graph", json.dumps(be.recorded))   # MCP 메시지는 보내지 않는다
        self.assertEqual(counts["FAILED"], 5)

    def test_모르는_종류는_보내지_않고_다시_보내지_않는_실패로_남긴다(self):
        be, notify, _, _ = self.run_once([item(kind="WEEKLY")], [])
        self.assertEqual(notify.calls, [])
        self.assertEqual(be.recorded[0][1]["failure_reason"], "UNKNOWN_KIND")
        self.assertFalse(be.recorded[0][1]["retryable"])

    def test_사내_알림_MCP에_닿지_않으면_결과를_남기지_않고_멈춘다(self):
        # 시도 횟수를 쓰지 않는다. BE가 SENDING 5분 뒤 다시 내준다
        be, notify, counts, logs = self.run_once(
            [item("1"), item("2"), item("3")],
            [{"status": "SENT"}, notify_relay.NotifyUnavailable("ConnectError")])

        self.assertEqual([nid for nid, _ in be.recorded], ["1"])
        self.assertEqual(len(notify.calls), 2)   # 세 번째는 부르지 않는다
        self.assertEqual(counts, {"SENT": 1, "FAILED": 0, "SKIPPED": 2})
        self.assertIn("5분 뒤", logs[-1])

    def test_결과_기록이_충돌하면_건너뛰고_다음_알림을_계속한다(self):
        be, _, counts, logs = self.run_once([item("1"), item("2")], [{"status": "SENT"}, {"status": "SENT"}],
                                            conflict={"1"})
        self.assertEqual([nid for nid, _ in be.recorded], ["2"])
        self.assertEqual(counts["SENT"], 1)
        self.assertIn("409", logs[0])

    def test_기록에_주소와_이름을_남기지_않는다(self):
        _, _, _, logs = self.run_once([item()], [{"status": "SENT"}])
        text = "\n".join(logs)
        self.assertNotIn("corp.example", text)
        self.assertNotIn("부서Y 담당", text)


class AgentProposalNoticeTest(unittest.TestCase):

    def test_제안_알림은_수신자_사용자에게_제안_링크로_보낸다(self):
        args = notify_relay.notice_for(proposal_item())
        self.assertEqual((args["recipient_user_id"], args["kind"], args["link_path"]),
                         ("12", "AGENT_PROPOSAL", "/agent?proposal=77"))
        self.assertIsNone(notify_mcp.check_notice(args["kind"], args["title"], args["message"], args["link_path"]))

    def test_조직_이름이_없는_기획_제안도_보낼_수_있다(self):
        args = notify_relay.notice_for(proposal_item(org=None))
        self.assertIn("확인", args["title"])

    def test_수신자와_제안_ID가_없으면_다시_보내지_않는_실패로_남긴다(self):
        broken = [{**proposal_item("1"), "agent_proposal_id": None},
                  {k: v for k, v in proposal_item("2").items() if k != "recipient_app_user_id"}]
        be, notify = FakeBe(broken), FakeNotify([])
        notify_relay.relay_once(be, notify, log=lambda m: None)
        self.assertEqual(notify.calls, [])
        self.assertEqual([(b["failure_reason"], b["retryable"]) for _, b in be.recorded],
                         [("INVALID_NOTICE", False)] * 2)

    def test_제안_알림이_실제_사내_알림_MCP_인자_검사를_통과한다(self):
        users = [{"user": {"app_user_id": 12, "app_user_email": "plan@corp.example",
                           "app_user_display_name": "기획", "app_user_active": True}, "memberships": []}]

        class FakeApi:
            def __init__(self, uid):
                pass

            def get(self, path):
                return users

        class Sender:
            name = "fake"

            def send(self, channel, recipient, title, message, url):
                self.url = url
                return {"delivered": True, "provider_message_id": "req-9"}

        sender = Sender()

        async def go(args):
            async with Client(notify_mcp.server) as c:
                return json.loads((await c.call_tool("notify_person", args)).content[0].text)

        with mock.patch.object(notify_mcp, "DIRECTORY", notify_mcp.Directory("1", api_factory=FakeApi)), \
                mock.patch.object(notify_mcp, "SENDER", sender), mock.patch.object(notify_mcp, "DEDUP", store.Dedup(store.Db(store.MEMORY), 600)), \
                mock.patch.object(notify_mcp, "_audit", lambda *a: None), \
                mock.patch.object(notify_mcp, "WEB_URL", "https://cellsure.intra.example"):
            out = asyncio.run(go(notify_relay.notice_for(proposal_item())))
        self.assertEqual(out["status"], "SENT")
        self.assertEqual(sender.url, "https://cellsure.intra.example/agent?proposal=77")
        self.assertEqual(out["provider_message_id"], "req-9")


class NoticeTest(unittest.TestCase):

    def test_종류마다_정해진_문구이고_모두_알림_검사를_통과한다(self):
        for kind, mcp_kind, word in (("PING", "GAP_PING", "소명을 작성"), ("REMINDER", "GAP_REMINDER", "마무리"),
                                     ("REJECTED", "REASON_REJECTED", "반려 사유")):
            args = notify_relay.notice_for(item(kind=kind))
            self.assertEqual(args["kind"], mcp_kind)
            self.assertIn(word, args["message"])
            self.assertIn("조직Y", args["title"])
            self.assertIsNone(notify_mcp.check_notice(args["kind"], args["title"], args["message"], args["link_path"]))

    def test_검토_요청_도착은_경영기획_직접_수신자에게_갭_검토_화면_링크로_보낸다(self):
        review = {**item(kind="REVIEW_REQUESTED", org="조직Y"), "recipient": None, "recipient_app_user_id": "1361"}
        args = notify_relay.notice_for(review)
        self.assertEqual((args["recipient_user_id"], args["kind"]), ("1361", "REVIEW_REQUESTED"))
        self.assertIn("조직Y", args["title"])
        self.assertIn("검토", args["message"])
        self.assertEqual(args["link_path"], "/versions/5101/gaps")
        self.assertIsNone(notify_mcp.check_notice(args["kind"], args["title"], args["message"], args["link_path"]))

    def test_조직_이름이_없거나_길어도_보낼_수_있다(self):
        args = notify_relay.notice_for(item(org=None))
        self.assertIn("소속 조직", args["title"])
        args = notify_relay.notice_for(item(org="가" * 200))
        self.assertLessEqual(len(args["title"]), notify_relay.TITLE_MAX)

    def test_만든_인자를_실제_사내_알림_MCP가_받는다(self):
        # 문구 길이·종류가 notify_person의 인자 검사(pydantic)를 통과하는지 실제 MCP 서버로 본다
        users = [{"user": {"app_user_id": 8, "app_user_email": "dept.y@corp.example",
                           "app_user_display_name": "부서Y 담당", "app_user_active": True}, "memberships": []}]

        class FakeApi:
            def __init__(self, uid):
                pass

            def get(self, path):
                return users

        sent = []

        class Sender:
            name = "fake"

            def send(self, channel, recipient, title, message, url):
                sent.append((recipient["app_user_id"], title, url))
                return {"delivered": True}

        async def go(args):
            async with Client(notify_mcp.server) as c:
                r = await c.call_tool("notify_person", args)
                return json.loads(r.content[0].text)

        with mock.patch.object(notify_mcp, "DIRECTORY", notify_mcp.Directory("1", api_factory=FakeApi)), \
                mock.patch.object(notify_mcp, "SENDER", Sender()), \
                mock.patch.object(notify_mcp, "DEDUP", store.Dedup(store.Db(store.MEMORY), 600)), \
                mock.patch.object(notify_mcp, "_audit", lambda *a: None), \
                mock.patch.object(notify_mcp, "WEB_URL", "https://cellsure.intra.example"):
            for kind in notify_relay.NOTICES:
                out = asyncio.run(go(notify_relay.notice_for(item(kind=kind, org="가" * 200))))
                self.assertEqual(out["status"], "SENT", kind)
        self.assertEqual(sent[0][2], "https://cellsure.intra.example/versions/5101")


class RelayApiTest(unittest.TestCase):

    def test_알림_전용_키만_보내고_사용자를_대신하지_않는다(self):
        seen = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"success": true, "data": []}'

        def fake_urlopen(req, timeout):
            seen.append(req)
            return Resp()

        with mock.patch("cellsure_ax.cellsure_api.urlopen", fake_urlopen):
            api = notify_relay.RelayApi("k", "http://be/api/v1/")
            api.outbox(5)
            api.delivery("11", {"result": "SENT", "notification_row_version": 2})

        self.assertEqual(seen[0].full_url, "http://be/api/v1/notifications/outbox?limit=5")
        self.assertEqual(seen[1].full_url, "http://be/api/v1/notifications/11/delivery")
        self.assertEqual(seen[1].get_method(), "POST")
        for req in seen:
            headers = {k.lower(): v for k, v in req.header_items()}
            self.assertEqual(headers["x-service-key"], "k")
            self.assertNotIn("x-on-behalf-of", headers)

    def test_키가_없으면_시작하지_않는다(self):
        with self.assertRaises(SystemExit):
            notify_relay.RelayApi(None)


if __name__ == "__main__":
    unittest.main()
