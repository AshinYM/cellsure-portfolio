"""16장: 사내 알림 MCP. CellSure Agent가 사람에게 Teams·메일로 알린다("사내 MCP" B).

13장(A)은 사내 AI가 CellSure를 쓰는 방향, 이 서버는 반대로 CellSure Agent가 사내 시스템을 쓰는 방향이다.
알림은 회사 밖·사람에게 닿는 행동이라 CellSure 도구 서버(mcp_server)와 나눠 권한·기록을 따로 둔다.

규칙(도구 입구에서 코드로 검사 — 8장)
- 받는 사람은 CellSure 활성 사용자만. 주소를 직접 받지 않고 app_user_id를 받아 BE에서 찾는다(아무 주소로나 보내지 못하게)
- 알림 종류는 정해진 것만(KINDS)
- 본문에 금액·증감률을 넣지 않는다. 숫자는 로그인 후 CellSure 안에서만 본다(기획서 9.2). 링크는 CellSure 안 경로만
- 같은 사람에게 같은 알림(종류·제목·링크가 같음)을 10분 안에 다시 보내지 않는다(Agent 재시도·중복 이벤트).
  BE 반려 알림에 행 ID가 있으면 같은 버전에서도 각 반려 사건을 별도로 보낸다.
  기록은 저장소(AX_DB)에 둬서 재시작·여러 레플리카에서도 유지된다(11/27 C2)
- 감사 기록(var/notify_audit.jsonl): 누가·누구에게·종류·경로·결과. 본문은 남기지 않는다

보내는 곳(AX_NOTIFY_SENDER)
- log(기본): 보내지 않고 var/notify_outbox.jsonl에 쌓는다(개발·시연)
- graph: Microsoft Graph(사내 IdP를 Entra ID로 가정, 11/25)
  - 메일: POST /users/{보내는 계정}/sendMail (애플리케이션 권한 Mail.Send — 보내는 사서함 하나로 제한하는 정책을 함께 건다)
  - Teams: GET /users?$filter=mail eq … or userPrincipalName eq …(User.Read.All)로 이메일 → 사용자 ID, 그다음
    POST /users/{ID}/teamwork/sendActivityNotification (TeamsActivity.Send, 사내 Teams 앱 설치 필요)
  - Teams가 안 되면 메일로 폴백(AX_GRAPH_MAIL_FALLBACK, 기본 켬, 11/27 PM). 429는 Retry-After를 지켜 다시 보낸다
  - provider_message_id는 Graph 응답의 request-id(Graph는 메시지 ID를 주지 않는다)
  - 앱 전용 토큰: client credentials. 비밀값은 환경변수로만

실행: python -m cellsure_ax.notify_mcp   (http://127.0.0.1:8767/mcp, 루프백만)
"""

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

import httpx2
from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import audit_sink, intranet_auth, netconf, obs, store
from .cellsure_api import ApiError, CellSureApi
from .notify_relay import NOTIFICATION_ID_META

VAR = Path(__file__).resolve().parent.parent / "var"
AUDIT_PATH = VAR / "notify_audit.jsonl"
OUTBOX_PATH = VAR / "notify_outbox.jsonl"
WEB_URL = os.environ.get("AX_WEB_URL", "http://localhost:5173")
KINDS = {
    "AGGREGATE_HOLD": "집계 보류 — 부서가 할 일",
    "REVIEW_REQUESTED": "소명 검토 요청",   # BE REVIEW_REQUESTED(경영기획 직접 수신, 12/4)도 이 종류로 보낸다
    # 부서 Agent가 반려를 받아 보완 초안을 만들었다(확인 대기). 반려 사실은 BE가 알린다(11/26 PM)
    "REVISION_DRAFT_READY": "보완 초안 준비됨",
    # BE 발송 요청을 알림 중계기(notify_relay, CELL-205)가 보낼 때. BE notification_kind PING·REMINDER·REJECTED
    "GAP_PING": "갭 소명 요청",
    "GAP_REMINDER": "갭 소명 리마인드",
    "REASON_REJECTED": "소명 반려 — 보완 필요",
    # Agent가 낸 제안을 확정할 사람에게(BE AGENT_PROPOSAL, 11/27). 링크는 /agent?proposal={id}
    "AGENT_PROPOSAL": "Agent 제안 확인 요청",
}
# 금액(천 단위 쉼표, 단위가 붙은 숫자)·증감률. 날짜(2026-02)·회차 번호 같은 숫자는 막지 않는다
AMOUNT_RE = re.compile(r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*(?:천원|만원|억원|백만원|원|%)")
DEDUP_SECONDS = 600
SEND = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True)

server = MCPServer(name="cellsure-notify", title="CellSure 사내 알림",
                   instructions="CellSure 사용자에게 Teams·메일로 알린다. 본문에 금액을 넣지 않고 CellSure 링크로 안내한다.")


# ---- 받는 사람 -----------------------------------------------------------------

class Directory:
    """app_user_id → 활성 사용자(이메일·이름). BE /users를 사용자 목록을 볼 수 있는 계정으로 읽어 잠시 캐시한다."""

    def __init__(self, lookup_user_id, api_factory=CellSureApi, ttl=300, clock=time.monotonic):
        self.lookup_user_id, self.api_factory, self.ttl, self.clock = lookup_user_id, api_factory, ttl, clock
        self._by_id, self._loaded_at = {}, None

    def get(self, user_id):
        if self._loaded_at is None or self.clock() - self._loaded_at > self.ttl or str(user_id) not in self._by_id:
            items = self.api_factory(self.lookup_user_id).get("/users")
            self._by_id = {str(i["user"]["app_user_id"]): i["user"] for i in items}
            self._loaded_at = self.clock()
        user = self._by_id.get(str(user_id))
        return user if user and user.get("app_user_active") else None


# ---- 보내는 곳 -----------------------------------------------------------------

class LogSender:
    name = "log"

    def __init__(self, path=None):
        self.path = path

    def send(self, channel, recipient, title, message, url):
        path = self.path or OUTBOX_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": _now(), "channel": channel, "to": recipient["app_user_id"],
                                "title": title, "message": message, "url": url}, ensure_ascii=False) + "\n")
        return {"delivered": False, "queued": "outbox"}


class SendError(Exception):
    def __init__(self, message, code="SEND_FAILED"):
        super().__init__(message)
        self.code = code


class GraphSender:
    name = "graph"
    MAX_RETRIES = 2          # 429를 만났을 때 다시 보내는 횟수
    MAX_INLINE_WAIT = 10.0   # 이보다 오래 기다리라면 기다리지 않고 RATE_LIMITED로 돌려준다(BE가 5분 뒤 다시 내준다)
    DEFAULT_RETRY_WAIT = 2.0

    def __init__(self, tenant, client_id, client_secret, mail_from, teams_app_id=None,
                 graph_url=netconf.GRAPH_URL, login_url=netconf.LOGIN_URL, http=None, mail_fallback=True, sleep=time.sleep):
        self.tenant, self.client_id, self.client_secret = tenant, client_id, client_secret
        self.mail_from, self.teams_app_id = mail_from, teams_app_id
        self.graph_url, self.login_url = graph_url.rstrip("/"), login_url.rstrip("/")
        self.http = http or httpx2.Client(timeout=20, **netconf.httpx_kwargs())   # 프록시·사내 CA는 환경변수(C8)
        self.mail_fallback, self.sleep = mail_fallback, sleep
        self._token, self._token_until = None, 0
        self._user_ids = {}

    @classmethod
    def from_env(cls):
        need = ["AX_GRAPH_TENANT", "AX_GRAPH_CLIENT_ID", "AX_GRAPH_CLIENT_SECRET", "AX_GRAPH_MAIL_FROM"]
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise SystemExit(f"Graph로 보내려면 {missing} 환경변수가 필요합니다.")
        graph_url, login_url = netconf.graph_urls()
        fallback = os.environ.get("AX_GRAPH_MAIL_FALLBACK", "true").strip().lower() not in ("false", "0", "no", "off")
        return cls(os.environ["AX_GRAPH_TENANT"], os.environ["AX_GRAPH_CLIENT_ID"], os.environ["AX_GRAPH_CLIENT_SECRET"],
                   os.environ["AX_GRAPH_MAIL_FROM"], os.environ.get("AX_GRAPH_TEAMS_APP_ID"), graph_url, login_url, mail_fallback=fallback)

    def token(self):
        if self._token and time.time() < self._token_until - 60:
            return self._token
        r = self.http.post(f"{self.login_url}/{self.tenant}/oauth2/v2.0/token", data={
            "grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.client_secret,
            "scope": "https://graph.microsoft.com/.default"})
        r.raise_for_status()
        body = r.json()
        self._token, self._token_until = body["access_token"], time.time() + int(body.get("expires_in", 3600))
        return self._token

    @classmethod
    def retry_wait(cls, response):
        """Retry-After(초). 없거나 날짜 형식 등 읽을 수 없으면 기본값. shortcut: HTTP-date 형식은 읽지 않는다(Graph는 초를 준다)."""
        try:
            return max(0.0, float(response.headers.get("Retry-After")))
        except (TypeError, ValueError):
            return cls.DEFAULT_RETRY_WAIT

    def _request(self, method, url, **kw):
        """429(속도 제한)는 Retry-After를 지켜 다시 시도한다. 오래 기다려야 하면 RATE_LIMITED로 끝낸다."""
        for attempt in range(self.MAX_RETRIES + 1):
            r = self.http.request(method, url, headers={"Authorization": f"Bearer {self.token()}"}, **kw)
            if r.status_code != 429:
                return r
            wait = self.retry_wait(r)
            if attempt == self.MAX_RETRIES or wait > self.MAX_INLINE_WAIT:
                raise SendError("Graph 429", code="RATE_LIMITED")
            self.sleep(wait)

    def user_id(self, email):
        """CellSure 사용자 이메일 → Entra 사용자 ID(Teams 활동 알림 대상). 메일 주소와 UPN이 달라도 찾는다."""
        if email not in self._user_ids:
            quoted = email.replace("'", "''")
            r = self._request("GET", f"{self.graph_url}/users", params={
                "$filter": f"mail eq '{quoted}' or userPrincipalName eq '{quoted}'", "$select": "id,userPrincipalName"})
            if r.status_code >= 300:
                raise SendError(f"Graph 사용자 조회 {r.status_code}")
            found = r.json().get("value") or []
            if not found:
                raise SendError("Graph에 없는 사용자", code="RECIPIENT_NOT_IN_DIRECTORY")
            self._user_ids[email] = found[0]["id"]
        return self._user_ids[email]

    def _result(self, r, channel, fallback=False):
        # Graph는 보낸 메시지의 ID를 주지 않는다(sendMail 202, 활동 알림 204). 지원 문의에 쓰는 request-id를 대신 남긴다
        return {"delivered": True, "channel": channel, "fallback": fallback,
                "provider_message_id": r.headers.get("request-id") or r.headers.get("client-request-id")}

    def send_mail(self, recipient, title, message, url):
        body = {"message": {
            "subject": f"[CellSure] {title}",
            "body": {"contentType": "Text", "content": f"{message}\n\nCellSure에서 확인: {url}"},
            "toRecipients": [{"emailAddress": {"address": recipient["app_user_email"]}}]},
            "saveToSentItems": False}
        r = self._request("POST", f"{self.graph_url}/users/{self.mail_from}/sendMail", json=body)
        if r.status_code >= 300:
            raise SendError(f"Graph {r.status_code}")
        return r

    def send_teams(self, recipient, title, message, url):
        if not self.teams_app_id:
            raise SendError("Teams 알림에는 사내 Teams 앱 ID(AX_GRAPH_TEAMS_APP_ID)가 필요합니다.", code="TEAMS_NOT_CONFIGURED")
        body = {"topic": {"source": "text", "value": "CellSure", "webUrl": url},
                "activityType": "cellsureNotice", "previewText": {"content": f"{title}: {message}"[:150]},
                "templateParameters": [{"name": "title", "value": title}],
                "teamsAppId": self.teams_app_id}
        uid = self.user_id(recipient["app_user_email"])
        r = self._request("POST", f"{self.graph_url}/users/{uid}/teamwork/sendActivityNotification", json=body)
        if r.status_code >= 300:
            raise SendError(f"Graph {r.status_code}")
        return r

    def send(self, channel, recipient, title, message, url):
        if channel == "mail":
            return self._result(self.send_mail(recipient, title, message, url), "mail")
        try:
            return self._result(self.send_teams(recipient, title, message, url), "teams")
        except SendError as teams_error:
            # 11/27 PM: Teams 활동 알림이 안 되면 메일로 보낸다(앱 미설치·사용자 없음·권한·속도 제한 모두)
            if not self.mail_fallback:
                raise
            try:
                return self._result(self.send_mail(recipient, title, message, url), "mail", fallback=True)
            except SendError as mail_error:
                raise SendError(f"Teams 실패({teams_error}) 뒤 메일도 실패({mail_error})", code=mail_error.code) from mail_error


# ---- 상태(시험에서 바꾼다) ---------------------------------------------------

DIRECTORY: Directory | None = None
SENDER = None
DEDUP = store.Dedup(store.Db(store.MEMORY), DEDUP_SECONDS)   # configure()가 운영 저장소로 바꾼다


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _audit(agent, recipient_id, kind, channel, outcome):
    entry = {"at": _now(), "agent": agent, "to": str(recipient_id), "kind": kind, "channel": channel,
             "sender": getattr(SENDER, "name", None), "outcome": outcome}
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    audit_sink.record("notify", entry)


def check_notice(kind, title, message, link_path):
    """보내기 전 검사. 문제가 있으면 {"error", "message"}."""
    if kind not in KINDS:
        return {"error": "UNKNOWN_KIND", "message": f"알림 종류는 {sorted(KINDS)} 중 하나입니다."}
    for name, text in (("title", title), ("message", message)):
        if AMOUNT_RE.search(text or ""):
            return {"error": "CONTENT_HAS_AMOUNT",
                    "message": f"{name}에 금액·증감률이 있습니다. 숫자는 빼고 CellSure에서 확인하도록 링크로 안내하세요."}
    if not link_path.startswith("/") or link_path.startswith("//") or "://" in link_path:
        return {"error": "INVALID_LINK", "message": "링크는 CellSure 안의 경로('/'로 시작)만 넣습니다."}
    return None


@server.tool(annotations=SEND)
def notify_person(
    recipient_user_id: Annotated[str, Field(description="받는 사람의 CellSure app_user_id(주소가 아니다)")],
    kind: Annotated[Literal["AGGREGATE_HOLD", "REVIEW_REQUESTED", "REVISION_DRAFT_READY", "GAP_PING", "GAP_REMINDER",
                            "REASON_REJECTED", "AGENT_PROPOSAL"], Field(description="알림 종류")],
    title: Annotated[str, Field(description="한 줄 제목", min_length=2, max_length=80)],
    message: Annotated[str, Field(description="할 일 안내. 금액·증감률은 넣지 않는다", min_length=2, max_length=500)],
    link_path: Annotated[str, Field(description="CellSure 안 경로. 예: /submissions, /versions/5001")],
    ctx: Context,
    channel: Annotated[Literal["teams", "mail"], Field(description="teams(기본) 또는 mail")] = "teams",
) -> dict:
    """CellSure 사용자 한 명에게 Teams 또는 메일로 알린다. 본문에 숫자 대신 CellSure 링크로 안내한다."""
    agent = next((v for k, v in (ctx.headers or {}).items() if k.lower() == "x-cellsure-agent"), None) or "agent"
    problem = check_notice(kind, title, message, link_path)
    if problem:
        _audit(agent, recipient_user_id, kind, channel, problem["error"])
        return problem
    try:
        recipient = DIRECTORY.get(recipient_user_id)
    except ApiError:
        _audit(agent, recipient_user_id, kind, channel, "DIRECTORY_UNAVAILABLE")
        return {"error": "DIRECTORY_UNAVAILABLE", "message": "CellSure 사용자 목록을 읽지 못했습니다."}
    if recipient is None:
        _audit(agent, recipient_user_id, kind, channel, "RECIPIENT_NOT_FOUND")
        return {"error": "RECIPIENT_NOT_FOUND", "message": "CellSure 활성 사용자가 아니라 보내지 않았습니다."}

    key_parts = [str(recipient_user_id), kind, title, channel, link_path]
    if kind == "REASON_REJECTED":
        notification_id = (ctx.request_context.meta or {}).get(NOTIFICATION_ID_META)
        if isinstance(notification_id, str) and re.fullmatch(r"[0-9]{1,19}", notification_id):
            key_parts = [str(recipient_user_id), kind, channel, notification_id]
    key = json.dumps(key_parts, ensure_ascii=False)
    if DEDUP.seen(key):
        _audit(agent, recipient_user_id, kind, channel, "DUPLICATE")
        return {"status": "DUPLICATE", "message": "같은 알림을 10분 안에 이미 보냈습니다."}
    url = WEB_URL.rstrip("/") + link_path
    try:
        result = SENDER.send(channel, recipient, title, message, url)
    except (SendError, httpx2.HTTPError) as e:
        code = getattr(e, "code", "SEND_FAILED")
        _audit(agent, recipient_user_id, kind, channel, code)
        return {"error": code, "message": f"보내지 못했습니다: {e}"}
    DEDUP.mark(key)
    DEDUP.purge()
    used = result.get("channel", channel)   # 폴백하면 요청한 경로와 다르다
    fallback = bool(result.get("fallback"))
    outcome = "SENT_FALLBACK" if fallback else "SENT" if result.get("delivered") else "QUEUED"
    _audit(agent, recipient_user_id, kind, used, outcome)
    return {"status": "SENT" if result.get("delivered") else "QUEUED", "channel": used, "fallback": fallback,
            "provider_message_id": result.get("provider_message_id"), "sender": SENDER.name,
            "to": recipient.get("app_user_display_name"), "url": url}


def configure():
    global DIRECTORY, SENDER, DEDUP
    DEDUP = store.Dedup(store.open_default(), DEDUP_SECONDS)
    lookup = os.environ.get("AX_NOTIFY_LOOKUP_USER_ID") or os.environ.get("AX_MCP_LOOKUP_USER_ID")
    if not lookup:
        raise SystemExit("AX_NOTIFY_LOOKUP_USER_ID(사용자 목록을 볼 수 있는 CellSure 계정)가 필요합니다.")
    DIRECTORY = Directory(lookup)
    kind = os.environ.get("AX_NOTIFY_SENDER", "log")
    SENDER = {"log": LogSender, "graph": GraphSender.from_env}.get(kind, lambda: None)()
    if SENDER is None:
        raise SystemExit(f"AX_NOTIFY_SENDER는 log 또는 graph입니다: {kind}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8767)
    a = p.parse_args()
    # 같은 머신의 Agent만 부른다. 사내망에 열 이유가 없다(받는 쪽은 Graph가 사내 IdP로 인증한다)
    intranet_auth.check_bind(a.host, "dev")
    configure()
    print(f"사내 알림 MCP: 보내는 곳 {SENDER.name}, 링크 {WEB_URL}")
    obs.serve_mcp(server, "notify-mcp", a.host, a.port, {"store": DEDUP.db.ping})


if __name__ == "__main__":
    main()
