"""사람이 쓰는 명령(confirm_cli·aggregate_request)과 A2A 알림(dept_notify·planner_notify).
A2A·BE·모델 없이: 보내는 함수를 가짜로 바꾸고 무엇을 어디로 보냈는지 본다."""

import contextlib
import io
import sys
import unittest
from unittest import mock

from cellsure_ax import a2a, aggregate_request, confirm_cli, dept_notify, planner_notify

DEPTS = [
    {"slug": "11", "organization_id": "11", "organization_name": "조직X", "division_name": "사업부X",
     "headquarters": [], "team_count": 0, "user_id": "8", "ledger_ids": ["7001"]},
    {"slug": "12", "organization_id": "12", "organization_name": "조직Y", "division_name": None,
     "headquarters": [], "team_count": 0, "user_id": "9", "ledger_ids": ["7002"]},
]


class FakeApi:
    """버전 → 원장만 아는 가짜 BE."""
    LEDGER = {"5001": "7001", "5002": "7002", "5009": "7999"}

    def __init__(self, user_id="1"):
        self.user_id = user_id

    def get(self, path):
        version = path.split("/")[2]
        return {"version": {"ledger_id": self.LEDGER[version]}}


class Sent:
    """a2a.send_message 대신 쓴다. 보낸 주소·데이터를 모은다."""

    def __init__(self):
        self.calls = []
        self.senders = []

    def __call__(self, url, parts, context_id=None, sender=None):
        self.senders.append(sender)
        self.calls.append((url, next(p["data"] for p in parts if p["kind"] == "data")))
        return {"id": f"task-{len(self.calls):04d}", "status": {"state": "submitted"}}


def run_cli(module, *argv):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "argv", ["x", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        module.main()
    return out.getvalue(), err.getvalue()


def done_task(text="검토 의견", data=None, message=None):
    task = {"id": "task-0001", "status": {"state": "completed"},
            "artifacts": [{"name": "a", "parts": [a2a.text_part(text), a2a.data_part(data or {"k": 1})]}]}
    if message:
        task["status"]["message"] = {"parts": [a2a.text_part(message)]}
    return task


# ---- 경영기획 → 부서 ----------------------------------------------------------

class PlannerNotifyTest(unittest.TestCase):

    def test_반려는_버전의_원장을_따라_그_부서_Agent로_간다(self):
        url, dept = planner_notify.dept_agent_url("5002", DEPTS, FakeApi())
        self.assertEqual((url.rsplit("/", 1)[1], dept["organization_name"]), ("12", "조직Y"))

    def test_등록부에_없는_원장이면_보낼_곳을_추측하지_않는다(self):
        with self.assertRaises(LookupError):
            planner_notify.dept_agent_url("5009", DEPTS, FakeApi())

    def test_반려_알림에는_이벤트와_버전만_담는다(self):
        sent = Sent()
        with mock.patch.object(planner_notify.departments, "load", return_value=DEPTS), \
                mock.patch.object(planner_notify, "CellSureApi", FakeApi), \
                mock.patch.object(a2a, "send_message", sent), contextlib.redirect_stdout(io.StringIO()):
            task = planner_notify.notify_reason_rejected("5001")
        self.assertEqual(sent.calls, [(f"{planner_notify.DEPT_BASE_URL}/dept/11",
                                       {"event": "REASON_REJECTED", "document_version_id": "5001"})])
        self.assertTrue(task["_agent_url"].endswith("/dept/11"))   # 기다릴 때 같은 부서 Agent에 묻는다

    def test_보류는_원장별로_그_부서에만_자기_대상을_보내고_모르는_원장은_알려_준다(self):
        sent = Sent()
        blockers = [{"ledger_id": "7002", "ledger_name": "조직Y 첨부1 2026", "state": "NOT_SUBMITTED"},
                    {"ledger_id": 7001, "ledger_name": "조직X 첨부1 2026", "state": "PENDING_REVIEW"},
                    {"ledger_id": "7999", "ledger_name": "모름", "state": "NOT_SUBMITTED"}]
        with mock.patch.object(a2a, "send_message", sent):
            out, skipped = planner_notify.notify_aggregate_hold("788", blockers, DEPTS)

        self.assertEqual(skipped, ["7999"])
        # 사업부명이 없는 조직(조직Y)은 BE 조직명만으로 부른다(9장)
        self.assertEqual([d["department"] for d in out], ["사업부X (조직X)", "조직Y"])
        for url, data in sent.calls:
            self.assertEqual(data["event"], "AGGREGATE_HOLD")
            self.assertEqual(len(data["blockers"]), 1)   # 다른 부서의 대상은 보내지 않는다
        self.assertEqual(sent.calls[0][1]["blockers"][0]["ledger_name"], "조직X 첨부1 2026")

    def test_명령으로_보내고_끝날_때까지_기다린다(self):
        sent = Sent()
        with mock.patch.object(planner_notify.departments, "load", return_value=DEPTS), \
                mock.patch.object(planner_notify, "CellSureApi", FakeApi), \
                mock.patch.object(a2a, "send_message", sent), \
                mock.patch.object(a2a, "wait_task", return_value=done_task("보완 초안", message="끝")) as wait:
            out, _ = run_cli(planner_notify, "5001", "--wait")
        self.assertTrue(wait.call_args.args[0].endswith("/dept/11"))
        self.assertIn("보완 초안", out)
        self.assertIn("끝", out)


# ---- 부서 → 경영기획 ----------------------------------------------------------

class DeptNotifyTest(unittest.TestCase):

    def test_제출_알림에는_보낸_부서_이름을_담는다(self):
        sent = Sent()
        with mock.patch.object(dept_notify.departments, "load", return_value=DEPTS), \
                mock.patch.object(dept_notify, "CellSureApi", FakeApi), mock.patch.object(a2a, "send_message", sent):
            dept_notify.notify_reason_submitted("5001", gap_reason_id="g1", note="메모", user_id="8")
        url, data = sent.calls[0]
        self.assertEqual(url, dept_notify.PLANNER_AGENT_URL)
        self.assertEqual(data, {"event": "REASON_SUBMITTED", "document_version_id": "5001", "gap_reason_id": "g1",
                                "note": "메모", "department": "사업부X (조직X)"})

    def test_등록부가_없어도_알림은_보낸다(self):
        sent = Sent()
        with mock.patch.object(dept_notify.departments, "load", side_effect=FileNotFoundError("없음")), \
                mock.patch.object(a2a, "send_message", sent):
            dept_notify.notify_reason_submitted("5001", user_id="8")
        self.assertIsNone(sent.calls[0][1]["department"])

    def test_명령은_상대_Card를_보여_주고_기다린다(self):
        card = {"name": "CellSure 경영기획 Agent", "skills": [{"name": "소명 검토"}]}
        with mock.patch.object(a2a, "fetch_card", return_value=card), mock.patch.object(a2a, "send_message", Sent()), \
                mock.patch.object(a2a, "wait_task", return_value=done_task("권고: 반려")):
            out, _ = run_cli(dept_notify, "5001", "--wait")
        self.assertIn("소명 검토", out)
        self.assertIn("권고: 반려", out)


class AggregateRequestTest(unittest.TestCase):

    def test_경영기획_Agent에_집계_검토를_요청한다(self):
        sent = Sent()
        with mock.patch.object(a2a, "send_message", sent), \
                mock.patch.object(a2a, "wait_task", return_value=done_task("권고: 보류", message="pending 8")):
            out, _ = run_cli(aggregate_request, "788", "--wait")
        self.assertEqual(sent.calls[0][1], {"event": "AGGREGATE_REVIEW_REQUESTED", "collection_cycle_id": "788"})
        self.assertIn("권고: 보류", out)


# ---- 사람 확인 명령 ------------------------------------------------------------

def confirmed(kind, payload, result=None):
    return {"pending_id": 3, "kind": kind, "status": "CONFIRMED", "owner_user_id": "8",
            "final_payload": payload, "result": result or {}}


class ConfirmCliTest(unittest.TestCase):

    def test_목록은_내_확인_대기만_보여_준다(self):
        rows = [{"pending_id": 3, "kind": "SUBMIT_REASON", "summary": "버전 5001 소명 제출 제안",
                 "proposed_by": "dept-agent", "created_at": "2026-11-25"}]
        with mock.patch.object(confirm_cli.pending, "list_for", return_value=rows) as list_for:
            out, _ = run_cli(confirm_cli, "--user", "8", "list")
        api = list_for.call_args.args[0]
        self.assertEqual((api.user_id, api.service_key), ("8", None))   # 사람으로 부른다(서비스 키 안 씀)
        self.assertIn("#3 [SUBMIT_REASON] 버전 5001 소명 제출 제안", out)

    def test_확정한_사람과_고친_본문으로_확정한다(self):
        action = confirmed("SUBMIT_REASON", {"document_version_id": "5001"}, {"gap_reason_id": "g1"})
        with mock.patch.object(confirm_cli.pending, "confirm", return_value=action) as confirm, \
                mock.patch.object(confirm_cli, "notify") as notify:
            run_cli(confirm_cli, "--user", "8", "confirm", "3", "--content", "고친 본문")
        api, pending_id, content = confirm.call_args.args
        self.assertEqual((api.user_id, api.service_key, pending_id, content), ("8", None, 3, "고친 본문"))
        notify.assert_called_once_with(action)

    def test_확정한_종류에_따라_알릴_상대가_다르다(self):
        cases = [
            (confirmed("SUBMIT_REASON", {"document_version_id": "1"}), "notify"),
            (confirmed("REVIEW_DECISION", {"document_version_id": "1", "decision": "REJECT"}), "notify_rejected"),
            (confirmed("REVIEW_DECISION", {"document_version_id": "1", "decision": "APPROVE"}), None),
            (confirmed("AGGREGATE_DECISION", {"collection_cycle_id": "788", "decision": "HOLD"}), "notify_hold"),
            (confirmed("AGGREGATE_DECISION", {"collection_cycle_id": "788", "decision": "CONFIRM"}), None),
            # BE 계약 3.2: 집계 확정은 회차를 마감한다. 마감된 회차의 보류 알림은 없다
            (confirmed("AGGREGATE_DECISION", {"collection_cycle_id": "788", "decision": "CONFIRM"},
                       {"collection_cycle_status": "CLOSED"}), None),
            (confirmed("AGGREGATE_DECISION", {"collection_cycle_id": "788", "decision": "HOLD"},
                       {"collection_cycle_status": "CLOSED"}), None),
        ]
        for action, expected in cases:
            with mock.patch.object(confirm_cli.pending, "confirm", return_value=action), \
                    mock.patch.object(confirm_cli, "notify") as n1, \
                    mock.patch.object(confirm_cli, "notify_rejected") as n2, \
                    mock.patch.object(confirm_cli, "notify_hold") as n3:
                run_cli(confirm_cli, "--user", "8", "confirm", "3")
            called = {"notify": n1.called, "notify_rejected": n2.called, "notify_hold": n3.called}
            self.assertEqual([k for k, v in called.items() if v], [expected] if expected else [], action["kind"])

    def test_알리지_않기를_고르면_알리지_않는다(self):
        action = confirmed("SUBMIT_REASON", {"document_version_id": "1"})
        with mock.patch.object(confirm_cli.pending, "confirm", return_value=action), \
                mock.patch.object(confirm_cli, "notify") as notify:
            run_cli(confirm_cli, "--user", "8", "confirm", "3", "--no-notify")
        notify.assert_not_called()

    def test_남의_제안이나_없는_제안은_거부하고_멈춘다(self):
        for error in (PermissionError("남의 제안"), LookupError("없음"), ValueError("이미 확정")):
            with mock.patch.object(confirm_cli.pending, "discard", side_effect=error):
                with self.assertRaises(SystemExit) as e:
                    run_cli(confirm_cli, "--user", "8", "discard", "3")
            self.assertIn("거부:", str(e.exception))

    def test_보기와_버리기(self):
        with mock.patch.object(confirm_cli.pending, "get", return_value={"pending_id": 3, "status": "PENDING"}):
            out, _ = run_cli(confirm_cli, "--user", "8", "show", "3")
        self.assertIn('"status": "PENDING"', out)
        with mock.patch.object(confirm_cli.pending, "discard",
                               return_value={"pending_id": 3, "status": "DISCARDED"}) as discard:
            run_cli(confirm_cli, "--user", "8", "discard", "3")
        api, pending_id = discard.call_args.args
        self.assertEqual((api.user_id, pending_id), ("8", 3))

    def test_알림이_실패해도_확정은_되돌리지_않고_알려_준다(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch("cellsure_ax.dept_notify.notify_reason_submitted", side_effect=OSError("연결 거부")):
                confirm_cli.notify(confirmed("SUBMIT_REASON", {"document_version_id": "1"}, {"gap_reason_id": "g"}))
            with mock.patch("cellsure_ax.planner_notify.notify_reason_rejected", side_effect=LookupError("등록부 없음")):
                confirm_cli.notify_rejected(confirmed("REVIEW_DECISION", {"document_version_id": "1"}))
            with mock.patch("cellsure_ax.planner_notify.notify_aggregate_hold", side_effect=OSError("down")):
                confirm_cli.notify_hold(confirmed("AGGREGATE_DECISION", {"collection_cycle_id": "1"},
                                                  {"blockers_at_confirm": []}))
        self.assertIn("제출은 완료됨", err.getvalue())
        self.assertIn("반려는 완료됨", err.getvalue())
        self.assertIn("보류 기록은 완료됨", err.getvalue())

    def test_알림이_되면_보낸_Task를_보여_주고_등록부에_없는_원장도_알린다(self):
        out, err = io.StringIO(), io.StringIO()
        task = {"id": "abcdef123456", "status": {"state": "submitted"}}
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with mock.patch("cellsure_ax.dept_notify.notify_reason_submitted", return_value=task) as submitted:
                confirm_cli.notify(confirmed("SUBMIT_REASON", {"document_version_id": "5001"}, {"gap_reason_id": "g"}))
            with mock.patch("cellsure_ax.planner_notify.notify_reason_rejected", return_value=task):
                confirm_cli.notify_rejected(confirmed("REVIEW_DECISION", {"document_version_id": "5001"}))
            with mock.patch("cellsure_ax.planner_notify.notify_aggregate_hold",
                            return_value=([{"department": "조직Y", "task_id": "abcdef12"}], ["7999"])) as hold:
                confirm_cli.notify_hold(confirmed("AGGREGATE_DECISION", {"collection_cycle_id": "788"},
                                                  {"blockers_at_confirm": [{"ledger_id": "7002"}]}))
        submitted.assert_called_once_with("5001", "g", user_id="8")   # 확정한 사람의 부서로
        hold.assert_called_once_with("788", [{"ledger_id": "7002"}])   # 확정 시점에 다시 계산한 대상
        self.assertIn("Task abcdef12", out.getvalue())
        self.assertIn("7999", err.getvalue())


if __name__ == "__main__":
    unittest.main()
