"""19장 확정 이벤트 따라가기 시험(CELL-200 Q4). BE·A2A 없이(가짜 BE, 가짜 보내기)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from cellsure_ax import proposal_events as pe, store
from cellsure_ax.cellsure_api import ApiError

T0 = datetime(2026, 11, 26, 5, 0, tzinfo=timezone.utc)


def event(eid, kind="SUBMIT_REASON", status="CONFIRMED", decision=None, at=T0, **over):
    return {"agent_proposal_id": str(eid), "agent_proposal_kind": kind, "agent_proposal_status": status,
            "owner_app_user_id": "1364", "decided_by_app_user_id": "1361", "document_version_id": "1499",
            "collection_cycle_id": "788", "agent_proposal_decided_at": at.isoformat(), "decision": decision,
            "gap_reason_id": "77", "blocker_ledger_ids": None, **over}


class FakeBe:
    """decided_after보다 늦은 것만, 결정 순으로, limit만큼(BE와 같다)."""

    def __init__(self, events):
        self.all, self.asked = events, []

    def events(self, after=None, limit=100):
        self.asked.append(after)
        out = [e for e in self.all if after is None or datetime.fromisoformat(e["agent_proposal_decided_at"]) > after]
        out.sort(key=lambda e: (e["agent_proposal_decided_at"], int(e["agent_proposal_id"])))
        return out[:limit]


class Senders(dict):
    def __init__(self, answers=None):
        self.calls, self.answers = [], dict(answers or {})
        super().__init__({name: self._make(name) for name in pe.SENDERS})

    def _make(self, name):
        def send(event):
            self.calls.append((name, event["agent_proposal_id"]))
            answer = self.answers.get(event["agent_proposal_id"])
            if isinstance(answer, Exception):
                raise answer
            return answer if answer is not None else "보냄"
        return send


class FollowTest(unittest.TestCase):

    now = T0 + timedelta(hours=1)

    def run_once(self, events, state=None, answers=None, limit=100):
        be, senders, logs = FakeBe(events), Senders(answers), []
        state = state or pe.State(T0 - timedelta(hours=1))
        counts = pe.follow_once(be, state, senders, limit=limit, log=logs.append, now=lambda: self.now)
        return be, senders, state, counts, logs

    def test_확정된_제출_반려_보류만_후속을_보낸다(self):
        events = [event(1), event(2, "REVIEW_DECISION", decision="REJECT", at=T0 + timedelta(seconds=1)),
                  event(3, "AGGREGATE_DECISION", decision="HOLD", at=T0 + timedelta(seconds=2)),
                  event(4, "REVIEW_DECISION", decision="APPROVE", at=T0 + timedelta(seconds=3)),
                  event(5, "AGGREGATE_DECISION", decision="CONFIRM", at=T0 + timedelta(seconds=4)),
                  event(6, status="DISCARDED", at=T0 + timedelta(seconds=5)),
                  event(7, status="FAILED", at=T0 + timedelta(seconds=6))]
        _, senders, state, counts, _ = self.run_once(events)

        self.assertEqual(senders.calls, [("REASON_SUBMITTED", "1"), ("REASON_REJECTED", "2"), ("AGGREGATE_HOLD", "3")])
        self.assertEqual(counts, {"SENT": 3, "NOTHING": 4, "UNDELIVERABLE": 0, "WAITING": 0, "DEAD": 0})
        self.assertEqual(state.cursor, T0 + timedelta(seconds=6))

    def test_겹쳐_묻고_이미_처리한_것은_다시_보내지_않는다(self):
        state = pe.State(T0 - timedelta(hours=1))
        _, _, state, _, _ = self.run_once([event(1)], state)
        # 늦게 커밋된 확정: 결정 시각은 앞인데 나중에 보인다
        late = event(2, at=T0 - timedelta(seconds=30))
        be, senders, state, _, _ = self.run_once([event(1), late], state)

        self.assertEqual(be.asked, [T0 - pe.OVERLAP])
        self.assertEqual(senders.calls, [("REASON_SUBMITTED", "2")])
        self.assertEqual(state.cursor, T0)   # 커서는 뒤로 가지 않는다

    def test_한_건이_실패해도_뒤의_이벤트는_계속_보낸다(self):
        events = [event(1), event(2, at=T0 + timedelta(seconds=1)), event(3, at=T0 + timedelta(seconds=2))]
        _, senders, state, counts, logs = self.run_once(events, answers={"2": pe.FollowUpUnavailable("ConnectError")})

        self.assertEqual([c[1] for c in senders.calls], ["1", "2", "3"])        # 2번이 막지 않는다
        self.assertEqual((counts["SENT"], counts["WAITING"]), (2, 1))
        self.assertEqual(state.cursor, T0 + timedelta(seconds=2))               # 커서는 앞으로 간다
        self.assertEqual(set(state.retry), {"2"})                                # 실패한 것만 다시 할 목록에
        self.assertEqual(state.retry["2"]["attempts"], 1)
        self.assertIn("다시 시도", logs[1])

    def test_실패한_건은_기다린_뒤_다시_보내고_성공하면_목록에서_뺀다(self):
        events = [event(1)]
        _, senders, state, _, _ = self.run_once(events, answers={"1": pe.FollowUpUnavailable("x")})
        senders.answers.clear()

        self.now = T0 + timedelta(hours=1, seconds=10)      # 아직 기다리는 중
        _, again, state, counts, _ = self.run_once([], state)
        self.assertEqual((again.calls, counts["SENT"]), ([], 0))

        self.now = T0 + timedelta(hours=1, minutes=5)       # 기다림이 끝났다
        _, again, state, counts, _ = self.run_once([], state)
        self.assertEqual((again.calls, counts["SENT"], state.retry), ([("REASON_SUBMITTED", "1")], 1, {}))

    def test_계속_실패하면_횟수와_사유를_남기고_dead_letter로_옮긴다(self):
        db = store.Db(store.MEMORY)
        state = pe.State(T0 - timedelta(hours=1), db=db)
        answers = {"1": pe.FollowUpUnavailable("ConnectError")}
        counts = None
        for i in range(pe.MAX_ATTEMPTS):
            self.now = T0 + timedelta(days=i)
            _, _, state, counts, logs = self.run_once([event(1)] if i == 0 else [], state, answers)
        self.assertEqual(counts["DEAD"], 1)
        self.assertEqual(state.retry, {})
        dead = db.dead_letters(pe.SERVICE)
        self.assertEqual([(d["ref"], d["kind"], d["attempts"], d["reason"]) for d in dead],
                         [("proposal:1", "REASON_SUBMITTED", pe.MAX_ATTEMPTS, "ConnectError")])
        # 죽은 건은 겹쳐 묻는 구간에 다시 와도 되살아나지 않는다
        self.now += timedelta(minutes=1)
        _, senders, _, _, _ = self.run_once([event(1)], state)
        self.assertEqual(senders.calls, [])

    def test_예상하지_못한_오류도_그_건만_격리한다(self):
        events = [event(1), event(2, at=T0 + timedelta(seconds=1))]
        _, senders, state, counts, _ = self.run_once(events, answers={"1": KeyError("owner")})
        self.assertEqual((counts["SENT"], counts["WAITING"], list(state.retry)), (1, 1, ["1"]))
        self.assertEqual(state.retry["1"]["reason"], "KeyError")

    def test_재시작해도_다시_할_목록과_커서가_남는다(self):
        db = store.Db(store.MEMORY)
        state = pe.State(T0 - timedelta(hours=1), db=db)
        _, _, state, _, _ = self.run_once([event(1)], state, {"1": pe.FollowUpUnavailable("x")})
        state.save()
        reloaded = pe.State.load(db)
        self.assertEqual((reloaded.cursor, list(reloaded.retry)), (T0, ["1"]))

    def test_A2A_수락은_완료와_구분하고_재시작해도_같은_task를_조회한다(self):
        receipt = {"id": "a1", "_agent_url": "http://localhost:8097", "status": {"state": "submitted"}}
        _, sender, state, counts, _ = self.run_once([event(1)], answers={"1": receipt})
        self.assertEqual((counts["SENT"], counts["WAITING"]), (0, 1))
        self.assertEqual(sender.calls, [("REASON_SUBMITTED", "1")])
        self.assertNotIn("1", state.seen)
        state = pe.State.load(state.db)
        self.now += timedelta(minutes=1)
        with mock.patch("cellsure_ax.a2a.get_task", return_value={"status": {"state": "completed"}}) as get_task:
            _, sender, state, counts, _ = self.run_once([event(1)], state)
        get_task.assert_called_once_with("http://localhost:8097", "a1")
        self.assertEqual((counts["SENT"], sender.calls, state.retry), (1, [], {}))

    def test_task_조회_연결이_끊겨도_재전송_없이_같은_task를_다시_확인한다(self):
        receipt = {"id": "a1", "_agent_url": "http://localhost:8097", "status": {"state": "submitted"}}
        _, _, state, _, _ = self.run_once([event(1)], answers={"1": receipt})
        with mock.patch("cellsure_ax.a2a.get_task", side_effect=URLError("연결 끊김")):
            _, sender, state, counts, _ = self.run_once([event(1)], state)
        self.assertEqual((counts["WAITING"], sender.calls, state.retry["1"]["task_id"]), (1, [], "a1"))

        self.now += pe.TASK_TIMEOUT + timedelta(minutes=1)
        with mock.patch("cellsure_ax.a2a.get_task", return_value={"status": {"state": "completed"}}):
            _, sender, state, counts, _ = self.run_once([event(1)], pe.State.load(state.db))
        self.assertEqual((counts["SENT"], sender.calls, state.retry), (1, [], {}))

    def test_미생성이_확실한_task만_실패_뒤_다시_보낸다(self):
        receipt = {"id": "a1", "_agent_url": "http://localhost:8097", "status": {"state": "submitted"}}
        for retryable in (True, False):
            with self.subTest(retryable=retryable):
                self.now = T0 + timedelta(hours=1)
                _, _, state, _, _ = self.run_once([event(1)], answers={"1": receipt})
                self.now += timedelta(minutes=1)
                failure = {"status": {"state": "failed"}, "artifacts": [
                    {"name": "review_opinion", "parts": [{"kind": "data", "data": {"retryable": retryable}}]},
                ]}
                with mock.patch("cellsure_ax.a2a.get_task", return_value=failure):
                    _, sender, state, counts, _ = self.run_once([event(1)], state)
                self.assertEqual((counts["WAITING"], counts["DEAD"], sender.calls),
                                 (int(retryable), int(not retryable), []))
                self.now += timedelta(minutes=2)
                _, sender, _, _, _ = self.run_once([event(1)], state)
                self.assertEqual(sender.calls, [("REASON_SUBMITTED", "1")] if retryable else [])

    def test_보낼_곳이_없으면_남기고_넘어간다(self):
        events = [event(1), event(2, at=T0 + timedelta(seconds=1))]
        _, senders, state, counts, logs = self.run_once(events, answers={"1": LookupError("등록부에 없음")})
        self.assertEqual(counts["UNDELIVERABLE"], 1)
        self.assertEqual(set(state.seen), {"1", "2"})
        self.assertIn("보낼 곳 없음", logs[0])

    def test_한_쪽이_가득_차면_다음_쪽도_가져간다(self):
        events = [event(i, at=T0 + timedelta(seconds=i)) for i in range(1, 6)]
        be, senders, _, _, _ = self.run_once(events, limit=2)
        self.assertEqual([c[1] for c in senders.calls], ["1", "2", "3", "4", "5"])
        self.assertEqual(len(be.asked), 3)

    def test_오래된_처리_기록은_지운다(self):
        state = pe.State(T0, {"9": (T0 - timedelta(hours=1)).isoformat()})
        self.run_once([], state)
        self.assertEqual(state.seen, {})


class RunFollowUpTest(unittest.TestCase):

    def test_오류를_다시_할_것과_넘길_것으로_나눈다(self):
        cases = [(URLError("refused"), pe.FollowUpUnavailable), (ApiError(503, "X", ""), pe.FollowUpUnavailable),
                 (ApiError(404, "NOT_FOUND", ""), LookupError), (RuntimeError("bad"), LookupError),
                 (LookupError("no dept"), LookupError)]
        for error, expected in cases:
            def boom(e, error=error):
                raise error
            with self.assertRaises(expected, msg=repr(error)):
                pe.run_follow_up("X", event(1), {"X": boom})

    def test_보류는_확정한_경영기획으로_지금_막는_대상을_다시_읽는다(self):
        users, sent = [], []
        review = {"blockers": [{"ledger_id": "1330", "ledger_name": "원장A", "state": "REJECTED_NOT_RESUBMITTED"}]}

        def factory(user):
            users.append(user)
            return "api"
        with mock.patch("cellsure_ax.tools.get_cycle_review", return_value=review) as get, \
                mock.patch("cellsure_ax.planner_notify.notify_aggregate_hold",
                           side_effect=lambda c, b: (sent.append((c, b)) or ([{"x": 1}], []))):
            note = pe.send_hold(event(3, "AGGREGATE_DECISION", decision="HOLD"), api_factory=factory)
        self.assertEqual(users, ["1361"])
        get.assert_called_once_with("api", "788")
        self.assertEqual(sent, [("788", review["blockers"])])
        self.assertIn("1곳", note)

        with mock.patch("cellsure_ax.tools.get_cycle_review", return_value={"blockers": []}), \
                mock.patch("cellsure_ax.planner_notify.notify_aggregate_hold") as hold:
            note = pe.send_hold(event(3, "AGGREGATE_DECISION", decision="HOLD"), api_factory=factory)
        hold.assert_not_called()
        self.assertIn("없어", note)

    def test_집계_확정은_회차를_마감하므로_부서에_알리지_않고_보류만_알린다(self):
        # BE 계약 3.2: CONFIRM = 실제 마감(결과에 collection_cycle_status=CLOSED). 막는 대상이 없으니 부서가 할 일이 없다
        closed = event(5, "AGGREGATE_DECISION", decision="CONFIRM", collection_cycle_status="CLOSED")
        self.assertIsNone(pe.follow_up_for(closed))
        self.assertIsNone(pe.follow_up_for(event(5, "AGGREGATE_DECISION", decision="CONFIRM")))
        self.assertEqual(pe.follow_up_for(event(3, "AGGREGATE_DECISION", decision="HOLD")), "AGGREGATE_HOLD")
        self.assertEqual(pe.follow_up_for(event(3, "AGGREGATE_DECISION", decision="HOLD", collection_cycle_status="OPEN")),
                         "AGGREGATE_HOLD")

    def test_확정_이벤트에_마감이_보이면_보류_알림도_보내지_않는다(self):
        late = event(3, "AGGREGATE_DECISION", decision="HOLD", collection_cycle_status="CLOSED")
        self.assertIsNone(pe.follow_up_for(late))   # 보류 뒤 곧바로 마감됐다면 부서가 올릴 파일은 없다

    def test_보내기_직전에_회차가_마감돼_있으면_보류_알림을_보내지_않는다(self):
        review = {"cycle_status": "CLOSED",
                  "blockers": [{"ledger_id": "1330", "ledger_name": "원장A", "state": "NOT_SUBMITTED"}]}
        with mock.patch("cellsure_ax.tools.get_cycle_review", return_value=review), \
                mock.patch("cellsure_ax.planner_notify.notify_aggregate_hold") as hold:
            note = pe.send_hold(event(3, "AGGREGATE_DECISION", decision="HOLD"), api_factory=lambda user: "api")
        hold.assert_not_called()
        self.assertIn("마감", note)

    def test_제출은_주인으로_부서를_찾아_경영기획에_알린다(self):
        with mock.patch("cellsure_ax.dept_notify.notify_reason_submitted",
                        return_value={"id": "abcdef0123"}) as notify:
            pe.send_submitted(event(1))
        notify.assert_called_once_with("1499", "77", user_id="1364")


class StateTest(unittest.TestCase):

    def test_처음이면_지금부터_저장하면_다시_읽는다(self):
        with tempfile.TemporaryDirectory() as d:
            db = store.Db(str(Path(d) / "var" / "ax.db"))
            state = pe.State.load(db)
            self.assertLess(datetime.now(timezone.utc) - state.cursor, timedelta(minutes=1))
            later = state.cursor + timedelta(seconds=5)
            state.done(event(5, at=later))
            state.save()
            again = pe.State.load(store.Db(str(Path(d) / "var" / "ax.db")))   # 재시작
            self.assertEqual((again.cursor, again.seen), (later, {"5": later.isoformat()}))
            self.assertEqual(pe.State.load(db, since=T0 - timedelta(days=1)).cursor, T0 - timedelta(days=1))


class EventsApiTest(unittest.TestCase):

    def test_서비스_키만_보내고_시각의_더하기를_인코딩한다(self):
        seen = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"success": True, "data": []}).encode()

        def fake_urlopen(req, timeout):
            seen.append(req)
            return Resp()

        with mock.patch("cellsure_ax.cellsure_api.urlopen", fake_urlopen):
            api = pe.EventsApi("k", "http://be/api/v1")
            api.events(datetime(2026, 11, 26, 14, 0, tzinfo=timezone(timedelta(hours=9))), 5)
            api.events(None)
        self.assertEqual(seen[0].full_url,
                         "http://be/api/v1/agent-proposals/events?limit=5&decided_after=2026-11-26T14%3A00%3A00%2B09%3A00")
        self.assertEqual(seen[1].full_url, "http://be/api/v1/agent-proposals/events?limit=100")
        headers = {k.lower(): v for k, v in seen[0].header_items()}
        self.assertEqual(headers["x-service-key"], "k")
        self.assertNotIn("x-on-behalf-of", headers)

    def test_키가_없으면_시작하지_않는다(self):
        with self.assertRaises(SystemExit):
            pe.EventsApi(None)


if __name__ == "__main__":
    unittest.main()
