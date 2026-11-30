"""20장: A2A 대화 기록(CELL-216)과 앱 푸시(FCM). BE·FCM 없이(가짜 HTTP)."""

import asyncio
import io
import json
import unittest
from unittest import mock
from urllib.error import HTTPError

from cellsure_ax import a2a, conversation, notify_relay
from cellsure_ax.cellsure_api import ApiError
from cellsure_ax.fcm import FcmError, FcmSender


class FakeConversation:
    def __init__(self, error=None):
        self.bodies, self.error = [], error

    def record(self, body):
        if self.error:
            raise self.error
        self.bodies.append(body)
        return {"agent_message_id": str(len(self.bodies))}


SUBMITTED = [a2a.text_part("영업1팀: 버전 1499에 소명을 제출했습니다. 검토 부탁드립니다."),
             a2a.data_part({"event": "REASON_SUBMITTED", "document_version_id": "1499"})]


class ConversationTest(unittest.TestCase):

    def test_대화방과_종류는_data에서_글은_text에서(self):
        api = FakeConversation()
        conversation.record("부서 Agent", "경영기획 Agent", SUBMITTED, task_id="t1", api_factory=lambda: api)
        self.assertEqual(api.bodies, [{
            "from_agent": "부서 Agent", "to_agent": "경영기획 Agent", "message_kind": "REASON_SUBMITTED",
            "message_text": "영업1팀: 버전 1499에 소명을 제출했습니다. 검토 부탁드립니다.", "a2a_task_id": "t1",
            "document_version_id": "1499"}])

        hold = [a2a.text_part("회차 788 집계가 보류됐습니다."),
                a2a.data_part({"event": "AGGREGATE_HOLD", "collection_cycle_id": 788, "pending_id": 33})]
        conversation.record("경영기획 Agent", "부서 Agent", hold, api_factory=lambda: api)
        self.assertEqual((api.bodies[1]["collection_cycle_id"], api.bodies[1]["agent_proposal_id"]), ("788", "33"))
        self.assertNotIn("document_version_id", api.bodies[1])

    def test_대화방이나_글이나_키가_없으면_남기지_않는다(self):
        api = FakeConversation()
        self.assertIsNone(conversation.record("a", "b", [a2a.text_part("버전 없음")], api_factory=lambda: api))
        self.assertIsNone(conversation.record("a", "b", [SUBMITTED[1]], api_factory=lambda: api))
        self.assertIsNone(conversation.record("a", "b", SUBMITTED, api_factory=lambda: None))   # 서비스 키 없음
        self.assertEqual(api.bodies, [])

    def test_기록_실패는_A2A를_막지_않는다(self):
        logs = []
        for error in (ApiError(500, "INTERNAL_ERROR", ""), ApiError(400, "INVALID_REQUEST", "x"), OSError("refused")):
            out = conversation.record("a", "b", SUBMITTED, api_factory=lambda: FakeConversation(error), log=logs.append)
            self.assertIsNone(out)
        self.assertEqual(len(logs), 3)

    def test_보낼_때_보낸_쪽_이름을_metadata로_싣고_기록한다(self):
        sent, recorded = [], []
        with mock.patch.object(a2a, "fetch_card", return_value={"name": "CellSure 경영기획 Agent", "url": "http://p/"}), \
                mock.patch.object(a2a, "_rpc", side_effect=lambda url, m, params: sent.append(params) or {"id": "t9"}), \
                mock.patch.object(conversation, "record", side_effect=lambda *a, **k: recorded.append((a, k))):
            a2a.send_message("http://p", SUBMITTED, sender="CellSure 부서 Agent · 영업1팀")
        self.assertEqual(sent[0]["message"]["metadata"], {"sender": "CellSure 부서 Agent · 영업1팀"})
        (args, kwargs), = recorded
        self.assertEqual(args[:2], ("CellSure 부서 Agent · 영업1팀", "CellSure 경영기획 Agent"))
        self.assertEqual(kwargs["task_id"], "t9")

    def test_받은_쪽은_끝낸_말을_보낸_쪽에게로_남긴다(self):
        async def handler(task, msg):
            a2a.add_artifact(task, "review_opinion", [a2a.text_part("외주비 2·3월 근거가 부족해 반려를 제안해요."),
                                                     a2a.data_part({"pending_id": 41})])

        server = a2a.A2AServer({"name": "CellSure 경영기획 Agent", "url": "http://planner/"}, handler)
        recorded = []
        msg = a2a.message(SUBMITTED, sender="CellSure 부서 Agent · 영업1팀")
        with mock.patch.object(conversation, "record", side_effect=lambda *a, **k: recorded.append((a, k))):
            async def run():
                task = server.send(msg)
                await asyncio.gather(*server.background)
                return task
            task = asyncio.run(run())
        self.assertEqual(task["status"]["state"], "completed")
        (args, kwargs), = recorded
        self.assertEqual(args[:2], ("CellSure 경영기획 Agent", "CellSure 부서 Agent · 영업1팀"))
        self.assertEqual(kwargs["kind"], "REASON_SUBMITTED_DONE")
        self.assertEqual(kwargs["thread_parts"], msg["parts"])   # 대화방은 받은 메시지의 버전
        self.assertIn("반려를 제안해요", conversation.text_of(args[2]))
        self.assertEqual(conversation.proposal_of(args[2]), "41")


    def test_다시_올린_버전에_제안했으면_그_방에_제안과_잇고_원래_방에도_남긴다(self):
        # 실기기 시연에서 발견: 반려된 버전(1501)으로 받은 보완 요청에 다시 올린 버전(2183)으로 제안하면
        # 원래 방에 제안을 잇다가 BE가 400으로 거절해 설명이 빠졌다
        async def handler(task, msg):
            a2a.add_artifact(task, "revision_draft", [a2a.text_part("보완 초안을 만들어 제안했어요."),
                                                     a2a.data_part({"pending_id": 122, "proposed_on": "2183"})])

        server = a2a.A2AServer({"name": "CellSure 부서 Agent · 조직B", "url": "http://dept/"}, handler)
        api = FakeConversation()
        msg = a2a.message([a2a.text_part("반려됐습니다."),
                           a2a.data_part({"event": "REASON_REJECTED", "document_version_id": "1501"})],
                          sender="CellSure 경영기획 Agent")
        original = conversation.record
        with mock.patch.object(conversation, "record", lambda *a, **k: original(*a, api_factory=lambda: api, **k)):
            async def run():
                server.send(msg)
                await asyncio.gather(*server.background)
            asyncio.run(run())
        by_version = {b["document_version_id"]: b for b in api.bodies}
        self.assertEqual(set(by_version), {"2183", "1501"})
        self.assertEqual(by_version["2183"]["agent_proposal_id"], "122")
        self.assertNotIn("agent_proposal_id", by_version["1501"])
        self.assertEqual(by_version["2183"]["message_kind"], "REASON_REJECTED_DONE")


# ---- 앱 푸시 -----------------------------------------------------------------

PROPOSAL_ITEM = {"notification_id": "7", "notification_kind": "AGENT_PROPOSAL", "notification_row_version": 2,
                 "document_version_id": None, "agent_proposal_id": "41", "organization_name": None,
                 "recipient": {"app_user_id": "1361", "push_tokens": ["fcm-a", "fcm-b"]}}


class FakePush:
    def __init__(self, fail=()):
        self.sent, self.fail = [], set(fail)

    def send(self, token, title, body, data):
        if token in self.fail:
            raise FcmError(404, "UNREGISTERED")
        self.sent.append((token, title, body, data))


class FakeRelayApi:
    def __init__(self, items):
        self.items, self.results = items, []

    def outbox(self, limit):
        return self.items

    def delivery(self, notification_id, body):
        self.results.append((notification_id, body))


class PushTest(unittest.TestCase):

    def test_사내_알림_호출_제한은_재시도하고_푸시하지_않는다(self):
        push = FakePush()
        api = FakeRelayApi([PROPOSAL_ITEM])
        counts = notify_relay.relay_once(api, lambda **args: {"error": "RATE_LIMITED"},
                                         log=lambda message: None, push=push)
        self.assertEqual(counts["FAILED"], 1)
        self.assertTrue(api.results[0][1]["retryable"])
        self.assertEqual(push.sent, [])

    def test_제안_알림은_제안_링크로_사내_알림과_기기마다_푸시(self):
        notices, push = [], FakePush(fail={"fcm-b"})
        api = FakeRelayApi([PROPOSAL_ITEM])
        counts = notify_relay.relay_once(api, lambda **a: notices.append(a) or {"status": "SENT"}, log=lambda m: None,
                                         push=push)
        self.assertEqual(counts["SENT"], 1)
        self.assertEqual(notices[0]["link_path"], "/agent?proposal=41")
        self.assertEqual(notices[0]["kind"], "AGENT_PROPOSAL")
        self.assertIn("전사", notices[0]["title"])   # 버전이 없는 기획 제안
        (token, title, body, data), = push.sent      # fcm-b는 실패했지만 결과는 사내 알림 기준으로 SENT
        self.assertEqual((token, title), ("fcm-a", "확인할 게 1건 있어요"))
        self.assertEqual(data["link"], "/agent?proposal=41")
        self.assertEqual(api.results[0][1]["result"], "SENT")

    def test_중복_방지로_막힌_알림과_기기가_없는_사람은_푸시하지_않는다(self):
        push = FakePush()
        notify_relay.relay_once(FakeRelayApi([PROPOSAL_ITEM]), lambda **a: {"status": "DUPLICATE"},
                                log=lambda m: None, push=push)
        no_device = {**PROPOSAL_ITEM, "recipient": {"app_user_id": "1361", "push_tokens": []}}
        notify_relay.relay_once(FakeRelayApi([no_device]), lambda **a: {"status": "SENT"}, log=lambda m: None, push=push)
        notify_relay.relay_once(FakeRelayApi([PROPOSAL_ITEM]), lambda **a: {"status": "SENT"}, log=lambda m: None,
                                push=None)   # FCM 끔
        self.assertEqual(push.sent, [])


class FcmSenderTest(unittest.TestCase):
    ACCOUNT = {"project_id": "cellsure-demo", "client_email": "push@cellsure-demo.iam.gserviceaccount.com",
               "private_key": "KEY"}

    def opener(self, responses, seen):
        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def open_(req, timeout=None):
            seen.append(req)
            out = responses.pop(0)
            if isinstance(out, Exception):
                raise out
            return Resp(json.dumps(out).encode())
        return open_

    def test_접근_토큰을_받아_재사용하고_높은_중요도_채널로_보낸다(self):
        seen = []
        sender = FcmSender(self.ACCOUNT, opener=self.opener(
            [{"access_token": "ya29", "expires_in": 3600}, {"name": "m1"}, {"name": "m2"}], seen), clock=lambda: 1000)
        with mock.patch("jwt.encode", return_value="signed") as encode:
            self.assertEqual(sender.send("fcm-a", "제목", "본문", {"link": "/agent?proposal=41", "x": None}), "m1")
            sender.send("fcm-b", "제목", "본문", {})
        self.assertEqual(encode.call_count, 1)   # 토큰은 만료 전까지 다시 받지 않는다
        self.assertEqual(seen[0].full_url, "https://oauth2.googleapis.com/token")
        message = json.loads(seen[1].data)["message"]
        self.assertEqual(seen[1].full_url, "https://fcm.googleapis.com/v1/projects/cellsure-demo/messages:send")
        self.assertEqual(seen[1].get_header("Authorization"), "Bearer ya29")
        self.assertEqual(message["data"], {"link": "/agent?proposal=41"})   # None은 빼고 문자열만
        self.assertEqual(message["android"]["notification"]["channel_id"], "cellsure_confirm")

    def test_지워진_기기는_FcmError(self):
        body = json.dumps({"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}).encode()
        err = HTTPError("u", 404, "Not Found", {}, io.BytesIO(body))
        sender = FcmSender(self.ACCOUNT, opener=self.opener([{"access_token": "t"}, err], []), clock=lambda: 0)
        with mock.patch("jwt.encode", return_value="signed"), self.assertRaises(FcmError) as e:
            sender.send("gone", "제목", "본문", {})
        self.assertEqual((e.exception.status, e.exception.code), (404, "UNREGISTERED"))

    def test_설정이_없으면_푸시를_끈다(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(FcmSender.from_env())


if __name__ == "__main__":
    unittest.main()
