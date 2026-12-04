"""18장: 알림 중계기(CELL-205). BE에 쌓인 발송 요청을 사내 알림 MCP로 보내고 결과를 BE에 남긴다.

BE는 Ping·리마인드·반려·Agent 제안(AGENT_PROPOSAL, 11/27)·검토 요청 도착(REVIEW_REQUESTED, 12/4) 때 notifications에 PENDING만 기록한다(Gmail 미사용, 11/25). 이 중계기가 1분마다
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
- 문구·링크에 금액을 넣지 않는다. 링크는 CellSure 안 경로(/versions/{버전}, 제안은 /agent?proposal={id})만

실행: python -m cellsure_ax.notify_relay [--once] [--interval 60]
환경변수: CELLSURE_API, AX_RELAY_SERVICE_KEY(알림 전용 키), AX_NOTIFY_URL(예: http://127.0.0.1:8767/mcp)
"""

import argparse
import asyncio
import os
import time
from urllib.error import URLError

from .cellsure_api import BASE_URL, ApiError, ServiceKeyApi

AGENT_NAME = "notify-relay"
TITLE_MAX = 80
NOTIFICATION_ID_META = "cellsure/notification_id"

# BE notification_kind → (사내 알림 MCP 종류, 제목, 본문). 조직 이름만 넣는다. 금액·증감률은 CellSure 안에서만 본다
NOTICES = {
    "PING": ("GAP_PING", "갭 소명 요청 — {org}",
             "{org} 제출본에 기준을 넘은 갭이 있습니다. CellSure에서 갭을 확인하고 소명을 작성해 주세요."),
    "REMINDER": ("GAP_REMINDER", "갭 소명 리마인드 — {org}",
                 "{org} 제출본의 갭 소명이 아직 끝나지 않았습니다. CellSure에서 확인하고 소명을 마무리해 주세요."),
    "REJECTED": ("REASON_REJECTED", "소명 반려 — {org}",
                 "경영기획이 {org} 제출본의 소명을 반려했습니다. CellSure에서 반려 사유를 확인하고 보완해 주세요."),
    # 경영기획에게 직접(recipient_app_user_id): 조직이 검토를 요청해 검토 큐에 들어왔다(12/4)
    "REVIEW_REQUESTED": ("REVIEW_REQUESTED", "소명 검토 요청 — {org}",
                         "{org} 제출본의 소명이 검토 큐에 들어왔습니다. CellSure에서 갭·소명을 검토해 주세요."),
}
# 종류별 링크 뒤쪽(버전 화면 탭). 없으면 버전 화면 첫 탭
LINK_TAB = {"REVIEW_REQUESTED": "/gaps"}
# BE 계약 3.4(API-NT-04): 수신자 사용자·제안 단위 알림. 링크는 FE의 Agent 화면(UI-16)이 제안 ID로 연다
PROPOSAL_NOTICE = ("AGENT_PROPOSAL", "Agent 제안 확인 요청{org}",
                   "PingPong Agent가 확인할 제안을 올렸습니다. CellSure에서 내용을 확인하고 확정하거나 버려 주세요.")
PUSH_TITLE = {"AGENT_PROPOSAL": "확인할 게 1건 있어요", "REVIEW_REQUESTED": "검토할 소명이 도착했어요"}
SENT_STATUSES = {"SENT", "QUEUED", "DUPLICATE"}
RETRYABLE_ERRORS = {"SEND_FAILED", "DIRECTORY_UNAVAILABLE", "NOTIFY_FAILED", "RATE_LIMITED"}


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


def recipient_id(item):
    """수신자 app_user_id. 제안 알림은 recipient_app_user_id, 조직 구성원 알림은 recipient 객체로 온다."""
    direct = item.get("recipient_app_user_id")
    return direct if direct is not None else (item.get("recipient") or {}).get("app_user_id")


def notice_for(item):
    """BE 알림 한 건 → notify_person 인자. 모르는 종류거나 보낼 대상이 비어 있으면 None."""
    kind = item.get("notification_kind")
    to = recipient_id(item)
    if to is None:
        return None
    if kind == "AGENT_PROPOSAL":
        if item.get("agent_proposal_id") is None:
            return None
        mcp_kind, title, message = PROPOSAL_NOTICE
        org = item.get("organization_name") or "전사"
        return {"recipient_user_id": str(to), "kind": mcp_kind,
                "title": title.format(org=f" — {org}")[:TITLE_MAX], "message": message,
                "link_path": f"/agent?proposal={item['agent_proposal_id']}"}
    spec = NOTICES.get(kind)
    if spec is None or item.get("document_version_id") is None:
        return None
    mcp_kind, title, message = spec
    org = item.get("organization_name") or "소속 조직"
    return {"recipient_user_id": str(to), "kind": mcp_kind,
            "title": title.format(org=org)[:TITLE_MAX], "message": message.format(org=org),
            "link_path": f"/versions/{item['document_version_id']}{LINK_TAB.get(kind, '')}"}


def result_for(item, out):
    """사내 알림 MCP의 답 → BE delivery 본문"""
    body = {"notification_row_version": item["notification_row_version"]}
    if out.get("status") in SENT_STATUSES:
        return {**body, "result": "SENT", "provider_message_id": out.get("provider_message_id")}
    code = out.get("error") or "UNKNOWN"
    return {**body, "result": "FAILED", "retryable": code in RETRYABLE_ERRORS, "failure_reason": code}


def push_all(push, item, args, log=print):
    """받는 사람의 기기에 푸시한다. 실패는 사내 알림 결과에 영향을 주지 않는다."""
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
        except Exception as error:
            log(f"알림 {item['notification_id']} 푸시 실패: {type(error).__name__}")
    return sent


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
            known = item.get("notification_kind") in NOTICES or item.get("notification_kind") == "AGENT_PROPOSAL"
            out = {"error": "INVALID_NOTICE" if known else "UNKNOWN_KIND"}
        else:
            if item["notification_kind"] == "REJECTED":
                args = {**args, "meta": {NOTIFICATION_ID_META: str(item["notification_id"])}}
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
    print(f"알림 중계기: BE {api.base_url}, 주기 {a.interval}초")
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
