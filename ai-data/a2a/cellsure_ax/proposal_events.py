"""19장: 확정 이벤트 따라가기(CELL-200 Q4). 사람이 FE에서 Agent 제안을 확정하면 A2A 후속을 보낸다.

확인 대기가 BE로 옮겨 가서(17장) 운영에서는 사람이 FE에서 확정한다. 그러면 AX는 확정을 모르고, 예전에
confirm_cli가 확정 직후 보내던 A2A 후속이 나가지 않는다. 그래서 BE의 확정 이벤트를 1분마다 가져가(pull) 보낸다
(11/26 PM 승인, API-AX-06). 알림 중계기(18장)와 같은 방식이다. LLM은 쓰지 않는다.

  BE GET /agent-proposals/events?decided_after= ──▶ 이 프로세스 ──▶ A2A
     - 소명 제출 확정  → 경영기획 Agent (REASON_SUBMITTED)
     - 반려 확정       → 그 버전의 부서 Agent (REASON_REJECTED, 부서 Agent가 보완 초안을 만든다)
     - 집계 보류 확정  → 막는 원장의 부서 Agent마다 (AGGREGATE_HOLD)
     - 그 밖(승인·집계 확정·버리기·실행 실패)은 보낼 것이 없다

규칙
- BE 인증은 서비스 키(CELLSURE_SERVICE_KEY)만. 이벤트 조회는 사용자를 대신하지 않는다
  - 보류의 막는 대상은 확정한 사람(경영기획)을 대신해 지금 다시 읽는다(조회만). 확정 뒤 바뀐 상태가 부서에 간다
- 이벤트에는 ID·종류·결과만 있다. 소명 본문·사유·금액은 BE가 내지 않는다
- 어디까지 봤는지(마지막 결정 시각과 처리한 ID)는 var/proposal_events.json에 둔다
  - BE는 decided_after보다 늦은 것만 준다. 늦게 커밋된 확정을 놓치지 않게 2분을 겹쳐 묻고 처리한 ID로 거른다
  - 처음 시작하면 지금 이후의 결정만 따라간다(옛 확정의 후속을 한꺼번에 다시 보내지 않게). --since로 바꿀 수 있다
- 상대 Agent나 BE에 닿지 않으면 그 이벤트에서 멈추고 다음 주기에 다시 한다(커서를 넘기지 않는다)
- 보낼 곳이 없으면(부서 등록부에 없음, 회차 없음) 기록만 남기고 넘어간다. 다시 해도 같다
- 같은 제안의 후속을 두 번 보내지 않으려면 이것을 돌릴 때 confirm_cli는 --no-notify로 쓴다

실행: python -m cellsure_ax.proposal_events [--once] [--interval 60] [--since 2026-11-26T00:00:00+09:00]
환경변수: CELLSURE_API, CELLSURE_SERVICE_KEY, AX_PLANNER_AGENT_URL, AX_DEPT_AGENT_URL
"""

import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote

from .cellsure_api import BASE_URL, ApiError, CellSureApi, ServiceKeyApi

STATE_PATH = Path(__file__).resolve().parent.parent / "var" / "proposal_events.json"
OVERLAP = timedelta(minutes=2)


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
    if kind == "AGGREGATE_DECISION" and decision == "HOLD":
        return "AGGREGATE_HOLD"
    return None


def send_submitted(event):
    from .dept_notify import notify_reason_submitted
    task = notify_reason_submitted(event["document_version_id"], event.get("gap_reason_id"),
                                   user_id=event["owner_app_user_id"])
    return f"경영기획 Agent Task {task['id'][:8]}"


def send_rejected(event):
    from .planner_notify import notify_reason_rejected
    task = notify_reason_rejected(event["document_version_id"])
    return f"부서 Agent Task {task['id'][:8]}"


def send_hold(event, api_factory=CellSureApi):
    """막는 대상은 확정한 경영기획을 대신해 지금 다시 읽는다. 그사이 풀린 원장에는 보내지 않는다."""
    from .planner_notify import notify_aggregate_hold
    from .tools import get_cycle_review
    cycle = event["collection_cycle_id"]
    review = get_cycle_review(api_factory(event["decided_by_app_user_id"]), cycle)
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
    """어디까지 봤나. cursor는 처리한 마지막 결정 시각, seen은 겹쳐 묻는 구간 안에서 처리한 제안 ID."""

    def __init__(self, cursor=None, seen=None, path=None):
        self.cursor, self.seen, self.path = cursor, dict(seen or {}), path

    @classmethod
    def load(cls, path=STATE_PATH, since=None):
        if since is not None:
            return cls(since, {}, path)
        try:
            raw = json.loads(Path(path).read_text())
            return cls(parse_time(raw["cursor"]), raw.get("seen"), path)
        except FileNotFoundError:
            return cls(datetime.now(timezone.utc), {}, path)

    def done(self, event):
        at = parse_time(event["agent_proposal_decided_at"])
        self.seen[str(event["agent_proposal_id"])] = at.isoformat()
        self.cursor = max(self.cursor, at) if self.cursor else at

    def prune(self):
        keep_after = self.cursor - OVERLAP * 2
        self.seen = {k: v for k, v in self.seen.items() if parse_time(v) >= keep_after}

    def save(self):
        if self.path is None:
            return
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(self.path) + ".tmp")
        tmp.write_text(json.dumps({"cursor": self.cursor.isoformat(), "seen": self.seen}))
        tmp.replace(self.path)


def follow_once(api, state, senders=None, limit=100, log=print):
    """한 주기. {"SENT": n, "NOTHING": n, "UNDELIVERABLE": n, "WAITING": n}. WAITING은 닿지 않아 다음 주기로 미룬 건수."""
    senders = senders or SENDERS
    counts = {"SENT": 0, "NOTHING": 0, "UNDELIVERABLE": 0, "WAITING": 0}
    after = state.cursor - OVERLAP if state.cursor else None
    while True:
        events = api.events(after, limit)
        for i, event in enumerate(events):
            eid = str(event["agent_proposal_id"])
            if eid in state.seen:
                continue
            name = follow_up_for(event)
            label = f"제안 {eid} {event['agent_proposal_kind']} {event['agent_proposal_status']}"
            if name is None:
                counts["NOTHING"] += 1
            else:
                try:
                    note = run_follow_up(name, event, senders)
                    counts["SENT"] += 1
                    log(f"{label} → {name}: {note}")
                except FollowUpUnavailable as e:
                    # 뒤의 것도 순서대로 기다린다. 커서를 넘기지 않으니 다음 주기에 이 이벤트부터 다시 한다
                    counts["WAITING"] = len(events) - i
                    log(f"{label} → {name}: 닿지 않음({e}). 다음 주기에 다시")
                    state.prune()
                    state.save()
                    return counts
                except LookupError as e:
                    counts["UNDELIVERABLE"] += 1
                    log(f"{label} → {name}: 보낼 곳 없음({e})")
            state.done(event)
        if len(events) < limit:
            break
        after = parse_time(events[-1]["agent_proposal_decided_at"])   # 한 쪽이 가득 차면 다음 쪽(겹치지 않게)
    state.prune()
    state.save()
    return counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true", help="한 주기만 돌고 끝낸다")
    p.add_argument("--interval", type=int, default=60, help="주기(초). 기본 60")
    p.add_argument("--since", type=parse_time, help="이 시각 뒤의 결정부터(시간대 포함). 없으면 저장한 위치, 처음이면 지금")
    a = p.parse_args()
    api = EventsApi(os.environ.get("CELLSURE_SERVICE_KEY"), os.environ.get("CELLSURE_API", BASE_URL))
    state = State.load(since=a.since)
    print(f"확정 이벤트 따라가기: BE {api.base_url}, 주기 {a.interval}초, {state.cursor.isoformat()} 뒤부터")
    while True:
        try:
            counts = follow_once(api, state)
            if counts["SENT"] or counts["UNDELIVERABLE"] or counts["WAITING"]:
                print(f"이번 주기: {counts}")
        except (ApiError, URLError, OSError) as e:   # BE가 잠시 안 되면 다음 주기에 다시
            print(f"BE를 부르지 못함: {e}")
        if a.once:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
