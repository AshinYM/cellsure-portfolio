"""19장 확정 이벤트 따라가기 시험(CELL-200 Q4). BE·A2A 없이(가짜 BE, 가짜 보내기)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from cellsure_ax import proposal_events as pe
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
            return "보냄"
        return send


class FollowTest(unittest.TestCase):

    def run_once(self, events, state=None, answers=None, limit=100):
        be, senders, logs = FakeBe(events), Senders(answers), []
        state = state or pe.State(T0 - timedelta(hours=1))
        counts = pe.follow_once(be, state, senders, limit=limit, log=logs.append)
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
        self.assertEqual(counts, {"SENT": 3, "NOTHING": 4, "UNDELIVERABLE": 0, "WAITING": 0})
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

    def test_상대에_닿지_않으면_그_이벤트에서_멈추고_다음_주기에_다시(self):
        events = [event(1), event(2, at=T0 + timedelta(seconds=1)), event(3, at=T0 + timedelta(seconds=2))]
        _, senders, state, counts, logs = self.run_once(events, answers={"2": pe.FollowUpUnavailable("ConnectError")})

        self.assertEqual(senders.calls, [("REASON_SUBMITTED", "1"), ("REASON_SUBMITTED", "2")])
        self.assertEqual(counts["WAITING"], 2)
        self.assertEqual((state.cursor, set(state.seen)), (T0, {"1"}))
        self.assertIn("다음 주기", logs[-1])

        _, senders, _, counts, _ = self.run_once(events, state)
        self.assertEqual(senders.calls, [("REASON_SUBMITTED", "2"), ("REASON_SUBMITTED", "3")])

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

    def test_제출은_주인으로_부서를_찾아_경영기획에_알린다(self):
        with mock.patch("cellsure_ax.dept_notify.notify_reason_submitted",
                        return_value={"id": "abcdef0123"}) as notify:
            pe.send_submitted(event(1))
        notify.assert_called_once_with("1499", "77", user_id="1364")


class StateTest(unittest.TestCase):

    def test_처음이면_지금부터_저장하면_다시_읽는다(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "var" / "ev.json"
            state = pe.State.load(path)
            self.assertLess(datetime.now(timezone.utc) - state.cursor, timedelta(minutes=1))
            later = state.cursor + timedelta(seconds=5)
            state.done(event(5, at=later))
            state.save()
            again = pe.State.load(path)
            self.assertEqual((again.cursor, again.seen), (later, {"5": later.isoformat()}))
            self.assertEqual(pe.State.load(path, since=T0 - timedelta(days=1)).cursor, T0 - timedelta(days=1))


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
