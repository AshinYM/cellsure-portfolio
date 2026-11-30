"""18장: 알림 중계기(CELL-205). BE에 쌓인 발송 요청을 사내 알림 MCP로 보내고 결과를 BE에 남긴다.

BE는 Ping·리마인드·반려 때 notifications에 PENDING만 기록한다(Gmail 미사용, 11/25). 이 중계기가 1분마다
가져가(pull) 보낸다(11/26 PM 결정, API-NT-04·05). LLM은 쓰지 않는다. 문구는 종류별로 코드가 정한다.

  BE GET /notifications/outbox ──▶ 중계기 ──▶ 사내 알림 MCP notify_person ──▶ Teams·메일
     ◀── POST /notifications/{id}/delivery (SENT·FAILED)

규칙
- BE 인증은 알림 전용 서비스 키(X-Service-Key)만. 사용자를 대신하지 않는다(X-On-Behalf-Of 없음)
- 받는 사람 확인·금액 검사·10분 중복 방지·감사 기록은 사내 알림 MCP가 한다. 중계기는 MCP의 답을 BE 결과로 옮긴다
  - SENT·QUEUED·DUPLICATE → SENT (DUPLICATE는 이미 보냈다는 뜻, 11/26 PM)
  - 받는 사람 없음, 문구·링크·종류 검사 실패 → FAILED, 다시 보내지 않는다(retryable=false)
  - 보내기 실패·사용자 목록 조회 실패 → FAILED, 다시 보낸다(BE가 3회까지 5분 뒤)
- 사내 알림 MCP에 닿지 않으면 결과를 남기지 않고 이번 주기를 멈춘다. BE가 5분 뒤 다시 내준다(시도 횟수를 쓰지 않는다)
- 실패 사유는 MCP 오류 코드만 보낸다. 주소·이름·본문은 보내지 않는다(감사에는 비밀값·개인정보·금액 금지)
- 문구·링크에 금액을 넣지 않는다. 링크는 CellSure 안 경로(/versions/{버전}, 제안은 /agent?proposal={제안})만
- 앱 푸시(20장, CELL-216): 받는 사람이 앱에 로그인해 기기를 등록했으면(BE가 recipient.push_tokens로 준다)
  사내 알림을 보낸 뒤 같은 문구로 FCM 푸시도 보낸다. FCM_SERVICE_ACCOUNT가 없으면 끈다.
  푸시는 덤이다. 실패해도 BE 결과는 사내 알림 기준이고, 중복 방지로 막힌 알림(DUPLICATE)은 푸시하지 않는다

실행: python -m cellsure_ax.notify_relay [--once] [--interval 60]
환경변수: CELLSURE_API, AX_RELAY_SERVICE_KEY(알림 전용 키), AX_NOTIFY_URL(예: http://127.0.0.1:8767/mcp),
         FCM_SERVICE_ACCOUNT(선택, Firebase 서비스 계정 JSON 경로)
"""

import argparse
import asyncio
import os
import time
from urllib.error import URLError

from .cellsure_api import BASE_URL, ApiError, ServiceKeyApi

AGENT_NAME = "notify-relay"
TITLE_MAX = 80

# BE notification_kind → (사내 알림 MCP 종류, 제목, 본문). 조직 이름만 넣는다. 금액·증감률은 CellSure 안에서만 본다
NOTICES = {
    "PING": ("GAP_PING", "갭 소명 요청 — {org}",
             "{org} 제출본에 기준을 넘은 갭이 있습니다. CellSure에서 갭을 확인하고 소명을 작성해 주세요."),
    "REMINDER": ("GAP_REMINDER", "갭 소명 리마인드 — {org}",
                 "{org} 제출본의 갭 소명이 아직 끝나지 않았습니다. CellSure에서 확인하고 소명을 마무리해 주세요."),
    "REJECTED": ("REASON_REJECTED", "소명 반려 — {org}",
                 "경영기획이 {org} 제출본의 소명을 반려했습니다. CellSure에서 반려 사유를 확인하고 보완해 주세요."),
    # 경영기획 수신은 버전이 없을 수 있다(회차 집계 제안). 그때 조직은 "전사"로 쓴다
    "AGENT_PROPOSAL": ("AGENT_PROPOSAL", "확인할 게 있어요 — {org}",
                       "Agent가 {org} 건의 확인을 요청했습니다. CellSure에서 근거를 보고 처리해 주세요."),
}
PUSH_TITLE = {"AGENT_PROPOSAL": "확인할 게 1건 있어요"}   # 앱 잠금 화면 제목(설계 M-06). 없으면 알림 제목
SENT_STATUSES = {"SENT", "QUEUED", "DUPLICATE"}
RETRYABLE_ERRORS = {"SEND_FAILED", "DIRECTORY_UNAVAILABLE", "NOTIFY_FAILED"}


class NotifyUnavailable(Exception):
    """사내 알림 MCP에 닿지 않았다. 결과를 남기지 않는다."""


class RelayApi(ServiceKeyApi):
    """알림 전용 서비스 키로 BE 알림 중계 두 경로만 부른다(API-NT-04·05)."""

    def __init__(self, service_key, base_url=BASE_URL, timeout=20):
        if not service_key:
            raise SystemExit("AX_RELAY_SERVICE_KEY(BE에 알림 전용으로 등록한 서비스 키)가 필요합니다.")
        super().__init__(service_key, base_url, timeout)

    def outbox(self, limit=50):
        return self._send("GET", f"/notifications/outbox?limit={limit}")

    def delivery(self, notification_id, body):
        return self._send("POST", f"/notifications/{notification_id}/delivery", body)


def notice_for(item):
    """BE 알림 한 건 → notify_person 인자. 모르는 종류면 None."""
    spec = NOTICES.get(item.get("notification_kind"))
    if spec is None:
        return None
    kind, title, message = spec
    org = item.get("organization_name") or ("전사" if item.get("agent_proposal_id") else "소속 조직")
    link = (f"/agent?proposal={item['agent_proposal_id']}" if item.get("notification_kind") == "AGENT_PROPOSAL"
            else f"/versions/{item['document_version_id']}")
    return {"recipient_user_id": str(item["recipient"]["app_user_id"]), "kind": kind,
            "title": title.format(org=org)[:TITLE_MAX], "message": message.format(org=org), "link_path": link}


def push_all(push, item, args, log=print):
    """받는 사람의 앱 기기마다 푸시. 보낸 수. push가 없거나 기기가 없으면 0. 실패해도 예외를 올리지 않는다."""
    tokens = (item.get("recipient") or {}).get("push_tokens") or []
    if push is None or not tokens or args is None:
        return 0
    title = PUSH_TITLE.get(item["notification_kind"], args["title"])
    data = {"link": args["link_path"], "notification_kind": item["notification_kind"],
            "agent_proposal_id": item.get("agent_proposal_id"), "document_version_id": item.get("document_version_id")}
    sent = 0
    for token in tokens:
        try:
            push.send(token, title, args["message"], data)
            sent += 1
        except Exception as e:   # FcmError·연결 실패. 기기 토큰은 남기지 않는다
            log(f"알림 {item['notification_id']} 푸시 실패: {e}")
    return sent


def result_for(item, out):
    """사내 알림 MCP의 답 → BE delivery 본문"""
    body = {"notification_row_version": item["notification_row_version"]}
    if out.get("status") in SENT_STATUSES:
        return {**body, "result": "SENT", "provider_message_id": out.get("provider_message_id")}
    code = out.get("error") or "UNKNOWN"
    return {**body, "result": "FAILED", "retryable": code in RETRYABLE_ERRORS, "failure_reason": code}


class McpNotify:
    """사내 알림 MCP의 notify_person을 부른다. 닿지 않으면 NotifyUnavailable."""

    def __init__(self, url):
        if not url:
            raise SystemExit("AX_NOTIFY_URL(사내 알림 MCP 주소, 예: http://127.0.0.1:8767/mcp)이 필요합니다.")
        from .dept_agent import McpNotifier
        self.notifier = McpNotifier(url, AGENT_NAME)

    def __call__(self, **args):
        try:
            return asyncio.run(self.notifier.notify(**args))
        except ValueError:
            # MCP가 인자 검증 오류(JSON이 아닌 답)를 냈다. 다시 보내도 같으니 다시 보내지 않는 실패로 남긴다
            return {"error": "INVALID_NOTICE"}
        except Exception as e:   # 연결 실패 등. MCP가 답한 오류(error 키)는 여기로 오지 않는다
            raise NotifyUnavailable(type(e).__name__) from e


def relay_once(api, notify, limit=50, log=print, push=None):
    """한 주기. 돌려주는 값은 {"SENT": n, "FAILED": n, "SKIPPED": n}. SKIPPED는 MCP에 닿지 않아 남겨 둔 건수다."""
    items = api.outbox(limit)
    counts = {"SENT": 0, "FAILED": 0, "SKIPPED": 0}
    for i, item in enumerate(items):
        args = notice_for(item)
        if args is None:
            out = {"error": "UNKNOWN_KIND"}
        else:
            try:
                out = notify(**args)
            except NotifyUnavailable as e:
                # 남은 것도 같은 이유로 실패한다. 결과를 남기지 않으면 BE가 5분 뒤 다시 내준다
                counts["SKIPPED"] = len(items) - i
                log(f"사내 알림 MCP에 닿지 않음({e}). {counts['SKIPPED']}건은 5분 뒤 다시 가져간다")
                break
        body = result_for(item, out)
        if out.get("status") in ("SENT", "QUEUED"):
            pushed = push_all(push, item, args, log)
            if pushed:
                log(f"알림 {item['notification_id']} 앱 푸시 {pushed}대")
        try:
            api.delivery(item["notification_id"], body)
        except ApiError as e:   # 409: 이미 다른 중계기가 다시 가져갔다. 그쪽 결과가 남는다
            log(f"알림 {item['notification_id']} 결과 기록 실패: {e.status} {e.code}")
            continue
        counts[body["result"]] += 1
        # 주소·이름·본문은 남기지 않는다
        log(f"알림 {item['notification_id']} {item['notification_kind']} → {body['result']}"
            + (f" ({body['failure_reason']})" if body["result"] == "FAILED" else ""))
    return counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true", help="한 주기만 돌고 끝낸다")
    p.add_argument("--interval", type=int, default=60, help="주기(초). 기본 60")
    p.add_argument("--limit", type=int, default=50)
    a = p.parse_args()
    api = RelayApi(os.environ.get("AX_RELAY_SERVICE_KEY"), os.environ.get("CELLSURE_API", BASE_URL))
    notify = McpNotify(os.environ.get("AX_NOTIFY_URL"))
    from .fcm import FcmSender
    push = FcmSender.from_env()
    print(f"알림 중계기: BE {api.base_url}, 주기 {a.interval}초, 앱 푸시 {'켬' if push else '끔(FCM_SERVICE_ACCOUNT 없음)'}")
    while True:
        try:
            counts = relay_once(api, notify, a.limit, push=push)
            if any(counts.values()):
                print(f"이번 주기: {counts}")
        except (ApiError, URLError, OSError) as e:   # BE가 잠시 안 되면 다음 주기에 다시
            print(f"BE를 부르지 못함: {e}")
        if a.once:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
