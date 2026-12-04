"""19장: 확정 이벤트 따라가기(CELL-200 Q4). 사람이 FE에서 Agent 제안을 확정하면 A2A 후속을 보낸다.

확인 대기가 BE로 옮겨 가서(17장) 운영에서는 사람이 FE에서 확정한다. 그러면 AX는 확정을 모르고, 예전에
confirm_cli가 확정 직후 보내던 A2A 후속이 나가지 않는다. 그래서 BE의 확정 이벤트를 1분마다 가져가(pull) 보낸다
(11/26 PM 승인, API-AX-06). 알림 중계기(18장)와 같은 방식이다. LLM은 쓰지 않는다.

  BE GET /agent-proposals/events?decided_after= ──▶ 이 프로세스 ──▶ A2A
     - 소명 제출 확정  → 경영기획 Agent (REASON_SUBMITTED)
     - 반려 확정       → 그 버전의 부서 Agent (REASON_REJECTED, 부서 Agent가 보완 초안을 만든다)
     - 집계 보류 확정  → 막는 원장의 부서 Agent마다 (AGGREGATE_HOLD). 회차가 마감돼 있으면 보내지 않는다
     - 그 밖(승인·집계 확정·버리기·실행 실패)은 보낼 것이 없다. 집계 확정(CONFIRM)은 BE가 회차를 실제로 마감하고
       결과에 collection_cycle_status=CLOSED를 남긴다(11/27 PM). 막는 대상이 없으니 부서가 할 일도 없다

규칙
- BE 인증은 서비스 키(CELLSURE_SERVICE_KEY)만. 이벤트 조회는 사용자를 대신하지 않는다
  - 보류의 막는 대상은 확정한 사람(경영기획)을 대신해 지금 다시 읽는다(조회만). 확정 뒤 바뀐 상태가 부서에 간다
- 이벤트에는 ID·종류·결과만 있다. 소명 본문·사유·금액은 BE가 내지 않는다
- 어디까지 봤는지(마지막 결정 시각·처리한 ID·다시 할 목록)는 저장소(AX_DB, 재시작해도 남는다)에 둔다
  - BE는 decided_after보다 늦은 것만 준다. 늦게 커밋된 확정을 놓치지 않게 2분을 겹쳐 묻고 처리한 ID로 거른다
  - 처음 시작하면 지금 이후의 결정만 따라간다(옛 확정의 후속을 한꺼번에 다시 보내지 않게). --since로 바꿀 수 있다
- 한 건이 실패해도 뒤의 건을 막지 않는다(11/27 C3). 닿지 않거나 예상 못한 오류로 실패한 건은 "다시 할 목록"에 두고
  1분·2분·4분… 최대 30분 간격으로 다시 보낸다. MAX_ATTEMPTS회 넘게 실패하면 dead-letter(저장소 dead_letters)에
  종류·횟수·사유와 함께 남기고 더 따라가지 않는다(`--dead-letters`로 본다). 커서는 실패와 상관없이 앞으로 간다
- 소명 제출·반려의 후속은 받은 A2A Task ID를 보관하고 완료를 확인한 뒤 처리한 것으로 기록한다.
  제안 호출이 없었음이 확인된 실패만 다시 보낸다. 결과가 불확실하면 dead-letter로 남긴다.
- 보낼 곳이 없으면(부서 등록부에 없음, 회차 없음) 기록만 남기고 넘어간다. 다시 해도 같다
- 같은 제안의 후속을 두 번 보내지 않으려면 이것을 돌릴 때 confirm_cli는 --no-notify로 쓴다

실행: python -m cellsure_ax.proposal_events [--once] [--interval 60] [--since 2026-11-26T00:00:00+09:00]
환경변수: CELLSURE_API, CELLSURE_SERVICE_KEY, AX_PLANNER_AGENT_URL, AX_DEPT_AGENT_URL
"""

import argparse
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from urllib.parse import quote

from . import a2a, obs, store
from .cellsure_api import BASE_URL, ApiError, CellSureApi, ServiceKeyApi

STATE_KEY = "proposal_events"
SERVICE = "proposal-events"
OVERLAP = timedelta(minutes=2)
MAX_ATTEMPTS = 8                       # 이 횟수만큼 실패하면 dead-letter. 백오프 합이 약 2시간
BACKOFF_BASE = timedelta(minutes=1)
BACKOFF_CAP = timedelta(minutes=30)
TASK_TIMEOUT = timedelta(minutes=10)


class FollowUpUnavailable(Exception):
    """상대 Agent나 BE에 닿지 않았다. 이 이벤트를 처리하지 않은 것으로 두고 다음 주기에 다시 한다."""


class EventsApi(ServiceKeyApi):
    """서비스 키로 확정 이벤트만 읽는다(API-AX-06). 사용자를 대신하지 않는다."""

    def __init__(self, service_key, base_url=BASE_URL, timeout=20):
        if not service_key:
            raise SystemExit("CELLSURE_SERVICE_KEY(BE에 등록한 AX 서비스 키)가 필요합니다.")
        super().__init__(service_key, base_url, timeout)

    def events(self, decided_after=None, limit=100):
        path = f"/agent-proposals/events?limit={limit}"
        if decided_after is not None:
            path += "&decided_after=" + quote(decided_after.isoformat())   # '+09:00'의 +를 %2B로
        return self._send("GET", path)


def parse_time(text):
    return datetime.fromisoformat(text)


# ---- 후속 -------------------------------------------------------------------------

def follow_up_for(event):
    """이벤트 → 보낼 후속 이름. 보낼 것이 없으면 None."""
    if event.get("agent_proposal_status") != "CONFIRMED":
        return None
    kind, decision = event.get("agent_proposal_kind"), event.get("decision")
    if kind == "SUBMIT_REASON":
        return "REASON_SUBMITTED"
    if kind == "REVIEW_DECISION" and decision == "REJECT":
        return "REASON_REJECTED"
    if kind == "AGGREGATE_DECISION" and decision == "HOLD" and not is_closed(event):
        return "AGGREGATE_HOLD"
    return None


def is_closed(event_or_result):
    """BE 확정 결과가 회차를 마감했다고 알리는가(collection_cycle_status=CLOSED)."""
    return event_or_result.get("collection_cycle_status") == "CLOSED"


def send_submitted(event):
    from .dept_notify import PLANNER_AGENT_URL, notify_reason_submitted
    task = notify_reason_submitted(event["document_version_id"], event.get("gap_reason_id"),
                                   user_id=event["owner_app_user_id"])
    return {**task, "_agent_url": PLANNER_AGENT_URL}


def send_rejected(event):
    from .planner_notify import notify_reason_rejected
    return notify_reason_rejected(event["document_version_id"])


def send_hold(event, api_factory=CellSureApi):
    """막는 대상은 확정한 경영기획을 대신해 지금 다시 읽는다. 그사이 풀린 원장에는 보내지 않는다."""
    from .planner_notify import notify_aggregate_hold
    from .tools import get_cycle_review
    cycle = event["collection_cycle_id"]
    review = get_cycle_review(api_factory(event["decided_by_app_user_id"]), cycle)
    if review.get("cycle_status") == "CLOSED":
        return "회차가 이미 마감돼 보내지 않음"   # 확정 뒤 마감됐다면 부서가 올릴 파일이 없다
    if not review["blockers"]:
        return "막는 원장이 이제 없어 보내지 않음"
    sent, skipped = notify_aggregate_hold(cycle, review["blockers"])
    note = f"부서 Agent {len(sent)}곳"
    return note + (f", 등록부에 없는 원장 {skipped}" if skipped else "")


SENDERS = {"REASON_SUBMITTED": send_submitted, "REASON_REJECTED": send_rejected, "AGGREGATE_HOLD": send_hold}


def run_follow_up(name, event, senders):
    """보낸 결과 문장. 닿지 않으면 FollowUpUnavailable, 보낼 곳이 없으면 LookupError."""
    try:
        return senders[name](event)
    except ApiError as e:
        if e.status >= 500:
            raise FollowUpUnavailable(f"BE {e.status}") from e
        raise LookupError(f"BE {e.status} {e.code}") from e
    except OSError as e:   # URLError·연결 거부·시간 초과
        raise FollowUpUnavailable(type(e).__name__) from e
    except RuntimeError as e:   # 상대 Agent가 JSON-RPC 오류로 거절했다. 다시 보내도 같다
        raise LookupError(f"상대 Agent 거절: {e}") from e


# ---- 한 주기 ------------------------------------------------------------------------

class State:
    """어디까지 봤나. cursor는 처리한 마지막 결정 시각, seen은 겹쳐 묻는 구간 안에서 처리한 제안 ID,
    retry는 보내지 못해 다시 할 이벤트({ID: {event, attempts, next_at, reason}}. 이벤트에는 ID·종류·결과만 있다)."""

    def __init__(self, cursor=None, seen=None, retry=None, db=None):
        self.cursor, self.seen, self.retry = cursor, dict(seen or {}), dict(retry or {})
        self.db = db or store.Db(store.MEMORY)

    @classmethod
    def load(cls, db, since=None):
        raw = db.state_get(STATE_KEY)
        if since is not None:
            return cls(since, {}, (raw or {}).get("retry"), db)
        if raw is None:
            return cls(datetime.now(timezone.utc), {}, {}, db)
        return cls(parse_time(raw["cursor"]), raw.get("seen"), raw.get("retry"), db)

    def done(self, event):
        at = parse_time(event["agent_proposal_decided_at"])
        self.seen[str(event["agent_proposal_id"])] = at.isoformat()
        self.cursor = max(self.cursor, at) if self.cursor else at

    def advance(self, event):
        """처리는 못 했지만 다시 할 목록에 올렸다. 커서는 앞으로 간다(그 건이 뒤의 건을 막지 않게)."""
        at = parse_time(event["agent_proposal_decided_at"])
        self.cursor = max(self.cursor, at) if self.cursor else at

    def track(self, event, receipt, now):
        eid = str(event["agent_proposal_id"])
        self.retry[eid] = {"event": event, "next_at": now.isoformat(), "task_id": receipt["id"],
                           "agent_url": receipt["_agent_url"], "deadline": (now + TASK_TIMEOUT).isoformat()}
        self.advance(event)
        self.save()

    def prune(self):
        keep_after = self.cursor - OVERLAP * 2
        self.seen = {k: v for k, v in self.seen.items() if parse_time(v) >= keep_after}

    def save(self):
        self.db.state_set(STATE_KEY, {"cursor": self.cursor.isoformat(), "seen": self.seen, "retry": self.retry})


def _backoff(attempts):
    return min(BACKOFF_BASE * 2 ** (attempts - 1), BACKOFF_CAP)


def _reason(error):
    """실패 사유. 이유만 짧게(주소·본문이 섞이지 않게 예외 종류와 짧은 메시지)."""
    text = str(error)
    return text[:120] if isinstance(error, FollowUpUnavailable) and text else type(error).__name__


def _can_resend(task):
    return task["status"]["state"] == "failed" and any(
        part.get("kind") == "data" and part.get("data", {}).get("retryable") is True
        for artifact in task.get("artifacts", []) if artifact.get("name") == "review_opinion"
        for part in artifact.get("parts", [])
    )


class _FollowCycle:
    """follow_once 한 주기의 상태(건수 집계·재시도 기록)와 건별 처리."""

    def __init__(self, state, senders, log, clock, max_attempts):
        self.state = state
        self.senders = senders
        self.log = log
        self.clock = clock
        self.max_attempts = max_attempts
        self.counts = {"SENT": 0, "NOTHING": 0, "UNDELIVERABLE": 0, "WAITING": 0, "DEAD": 0}

    def fail(self, event, name, label, error, *, permanent=False, tracked=None):
        state = self.state
        eid, reason = str(event["agent_proposal_id"]), _reason(error)
        attempts = state.db.attempt(f"proposal:{eid}", reason)
        if permanent or attempts >= self.max_attempts:
            state.db.dead_letter(SERVICE, f"proposal:{eid}", name, attempts, reason)
            state.db.clear_attempts(f"proposal:{eid}")
            state.retry.pop(eid, None)
            state.done(event)
            self.counts["DEAD"] += 1
            obs.log(SERVICE, "dead_letter", level="error", proposal=eid, kind=name, attempts=attempts, reason=reason)
            self.log(f"{label} → {name}: {attempts}회 실패해 dead-letter로 옮김({reason})")
            return
        wait = _backoff(attempts)
        state.retry[eid] = {**(tracked or {}), "event": event, "attempts": attempts, "reason": reason,
                            "next_at": (self.clock() + wait).isoformat()}
        state.advance(event)
        self.counts["WAITING"] += 1
        self.log(f"{label} → {name}: 실패({reason}). {int(wait.total_seconds() // 60)}분 뒤 다시 시도"
                 f"({attempts}/{self.max_attempts})")

    def finish(self, event):
        eid = str(event["agent_proposal_id"])
        self.state.retry.pop(eid, None)
        self.state.db.clear_attempts(f"proposal:{eid}")
        self.state.done(event)

    def poll_task(self, event, name, label, tracked):
        task_id = tracked["task_id"]
        expired = self.clock() >= parse_time(tracked["deadline"])
        try:
            task = a2a.get_task(tracked["agent_url"], task_id)
            status = task["status"]["state"]
        except Exception as error:
            reason = FollowUpUnavailable(f"Task {task_id[:8]} 조회 실패({type(error).__name__})")
            return self.fail(event, name, label, reason, tracked=tracked, permanent=expired)
        if status not in a2a.TERMINAL:
            if expired:
                return self.fail(event, name, label, FollowUpUnavailable(f"Task {task_id[:8]} 완료 확인 시간 초과"),
                                 permanent=True)
            self.counts["WAITING"] += 1
            return
        if status != "completed":
            return self.fail(event, name, label, FollowUpUnavailable(f"Task {task_id[:8]} {status}"),
                             permanent=not _can_resend(task))
        self.counts["SENT"] += 1
        self.log(f"{label} → {name}: Task {task_id[:8]} 완료")
        self.finish(event)

    def send(self, event, name, label):
        """전달 한 번. 끝났으면 True, 재시도·추적으로 넘겼으면 False."""
        try:
            note = run_follow_up(name, event, self.senders)
        except KeyError as e:   # KeyError도 LookupError지만 '보낼 곳 없음'이 아니라 이벤트·코드의 결함이다
            self.fail(event, name, label, e)
            return False
        except LookupError as e:
            self.counts["UNDELIVERABLE"] += 1
            self.log(f"{label} → {name}: 보낼 곳 없음({e})")
            return True
        except Exception as e:   # FollowUpUnavailable 포함. 한 건의 실패가 뒤의 건을 막지 않는다
            self.fail(event, name, label, e)
            return False
        if isinstance(note, dict):
            self.state.track(event, note, self.clock())
            self.counts["WAITING"] += 1
            self.log(f"{label} → {name}: Task {note['id'][:8]} 수락, 완료 대기")
            return False
        self.counts["SENT"] += 1
        self.log(f"{label} → {name}: {note}")
        return True

    def deliver(self, event):
        eid = str(event["agent_proposal_id"])
        name = follow_up_for(event)
        label = f"제안 {eid} {event['agent_proposal_kind']} {event['agent_proposal_status']}"
        tracked = self.state.retry.get(eid)
        if tracked and "task_id" in tracked:
            return self.poll_task(event, name, label, tracked)
        if name is None:
            self.counts["NOTHING"] += 1
        elif not self.send(event, name, label):
            return
        self.finish(event)


def follow_once(api, state, senders=None, limit=100, log=None, now=None, max_attempts=MAX_ATTEMPTS):
    """한 주기. {"SENT", "NOTHING", "UNDELIVERABLE", "WAITING", "DEAD"} 건수.
    WAITING은 전달 재시도 또는 Task 완료 확인을 기다리는 건수, DEAD는 dead-letter로 옮긴 건수."""
    cycle = _FollowCycle(
        state,
        senders or SENDERS,
        log or (lambda text: obs.log(SERVICE, "follow_up", message=text)),
        now or (lambda: datetime.now(timezone.utc)),
        max_attempts,
    )

    for eid in sorted(state.retry):   # 먼저 밀린 것. 기다림이 끝난 것만
        item = state.retry[eid]
        if parse_time(item["next_at"]) <= cycle.clock():
            cycle.deliver(item["event"])

    after = state.cursor - OVERLAP if state.cursor else None
    while True:
        events = api.events(after, limit)
        for event in events:
            eid = str(event["agent_proposal_id"])
            if eid not in state.seen and eid not in state.retry:
                cycle.deliver(event)
        if len(events) < limit:
            break
        after = parse_time(events[-1]["agent_proposal_decided_at"])   # 한 쪽이 가득 차면 다음 쪽(겹치지 않게)
    state.prune()
    state.save()
    return cycle.counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true", help="한 주기만 돌고 끝낸다")
    p.add_argument("--interval", type=int, default=60, help="주기(초). 기본 60")
    p.add_argument("--since", type=parse_time, help="이 시각 뒤의 결정부터(시간대 포함). 없으면 저장한 위치, 처음이면 지금")
    p.add_argument("--dead-letters", action="store_true", help="dead-letter(끝내 보내지 못한 건)를 보여 주고 끝낸다")
    a = p.parse_args()
    db = store.open_default()
    if a.dead_letters:
        for row in db.dead_letters(SERVICE):
            print(f"{row['at']} {row['ref']} {row['kind']} {row['attempts']}회 {row['reason']}")
        return
    api = EventsApi(os.environ.get("CELLSURE_SERVICE_KEY"), os.environ.get("CELLSURE_API", BASE_URL))
    state = State.load(db, since=a.since)
    obs.log(SERVICE, "start", be=api.base_url, interval=a.interval, since=state.cursor.isoformat(), retry=len(state.retry))
    while True:
        with obs.trace():   # 주기마다 trace_id를 새로 정해 A2A·BE 로그와 이어 본다
            try:
                counts = follow_once(api, state)
                if counts["SENT"] or counts["UNDELIVERABLE"] or counts["WAITING"] or counts["DEAD"]:
                    obs.log(SERVICE, "cycle", **counts)
            except (ApiError, URLError, OSError) as e:   # BE가 잠시 안 되면 다음 주기에 다시
                obs.log(SERVICE, "be_unavailable", level="warn", error=type(e).__name__)
        if a.once:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
