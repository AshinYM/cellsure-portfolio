"""16장: 사내 알림 MCP. CellSure Agent가 사람에게 Teams·메일로 알린다("사내 MCP" B).

13장(A)은 사내 AI가 CellSure를 쓰는 방향, 이 서버는 반대로 CellSure Agent가 사내 시스템을 쓰는 방향이다.
알림은 회사 밖·사람에게 닿는 행동이라 CellSure 도구 서버(mcp_server)와 나눠 권한·기록을 따로 둔다.

규칙(도구 입구에서 코드로 검사 — 8장)
- 받는 사람은 CellSure 활성 사용자만. 주소를 직접 받지 않고 app_user_id를 받아 BE에서 찾는다(아무 주소로나 보내지 못하게)
- 알림 종류는 정해진 것만(KINDS)
- 본문에 금액·증감률을 넣지 않는다. 숫자는 로그인 후 CellSure 안에서만 본다(기획서 9.2). 링크는 CellSure 안 경로만
- 같은 사람에게 같은 알림(종류·제목·링크가 같음)을 10분 안에 다시 보내지 않는다(Agent 재시도·중복 이벤트)
- 감사 기록(var/notify_audit.jsonl): 누가·누구에게·종류·경로·결과. 본문은 남기지 않는다

보내는 곳(AX_NOTIFY_SENDER)
- log(기본): 보내지 않고 var/notify_outbox.jsonl에 쌓는다(개발·시연)
- graph: Microsoft Graph(사내 IdP를 Entra ID로 가정, 11/25)
  - 메일: POST /users/{보내는 계정}/sendMail (애플리케이션 권한 Mail.Send — 보내는 사서함 하나로 제한하는 정책을 함께 건다)
  - Teams: POST /users/{받는 사람}/teamwork/sendActivityNotification (TeamsActivity.Send, 사내 Teams 앱 설치 필요)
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

from . import intranet_auth
from .cellsure_api import ApiError, CellSureApi

VAR = Path(__file__).resolve().parent.parent / "var"
AUDIT_PATH = VAR / "notify_audit.jsonl"
OUTBOX_PATH = VAR / "notify_outbox.jsonl"
WEB_URL = os.environ.get("AX_WEB_URL", "http://localhost:5173")
KINDS = {
    "AGGREGATE_HOLD": "집계 보류 — 부서가 할 일",
    "REVIEW_REQUESTED": "소명 검토 요청",
    # 부서 Agent가 반려를 받아 보완 초안을 만들었다(확인 대기). 반려 사실은 BE가 알린다(11/26 PM)
    "REVISION_DRAFT_READY": "보완 초안 준비됨",
    # BE 발송 요청을 알림 중계기(notify_relay, CELL-205)가 보낼 때. BE notification_kind PING·REMINDER·REJECTED
    "GAP_PING": "갭 소명 요청",
    "GAP_REMINDER": "갭 소명 리마인드",
    "REASON_REJECTED": "소명 반려 — 보완 필요",
    # BE notification_kind AGENT_PROPOSAL(PingPong 계약 D): 확정할 사람에게 Agent 제안이 왔다(20장)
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


class GraphSender:
    name = "graph"

    def __init__(self, tenant, client_id, client_secret, mail_from, teams_app_id=None,
                 graph_url="https://graph.microsoft.com/v1.0", login_url="https://login.microsoftonline.com",
                 http=None):
        self.tenant, self.client_id, self.client_secret = tenant, client_id, client_secret
        self.mail_from, self.teams_app_id = mail_from, teams_app_id
        self.graph_url, self.login_url = graph_url.rstrip("/"), login_url.rstrip("/")
        self.http = http or httpx2.Client(timeout=20)
        self._token, self._token_until = None, 0

    @classmethod
    def from_env(cls):
        need = ["AX_GRAPH_TENANT", "AX_GRAPH_CLIENT_ID", "AX_GRAPH_CLIENT_SECRET", "AX_GRAPH_MAIL_FROM"]
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise SystemExit(f"Graph로 보내려면 {missing} 환경변수가 필요합니다.")
        return cls(os.environ["AX_GRAPH_TENANT"], os.environ["AX_GRAPH_CLIENT_ID"], os.environ["AX_GRAPH_CLIENT_SECRET"],
                   os.environ["AX_GRAPH_MAIL_FROM"], os.environ.get("AX_GRAPH_TEAMS_APP_ID"))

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

    def send(self, channel, recipient, title, message, url):
        headers = {"Authorization": f"Bearer {self.token()}"}
        email = recipient["app_user_email"]
        if channel == "mail":
            body = {"message": {
                "subject": f"[CellSure] {title}",
                "body": {"contentType": "Text", "content": f"{message}\n\nCellSure에서 확인: {url}"},
                "toRecipients": [{"emailAddress": {"address": email}}]},
                "saveToSentItems": False}
            r = self.http.post(f"{self.graph_url}/users/{self.mail_from}/sendMail", json=body, headers=headers)
        else:
            if not self.teams_app_id:
                raise SendError("Teams 알림에는 사내 Teams 앱 ID(AX_GRAPH_TEAMS_APP_ID)가 필요합니다.")
            body = {"topic": {"source": "text", "value": "CellSure", "webUrl": url},
                    "activityType": "cellsureNotice", "previewText": {"content": f"{title}: {message}"[:150]},
                    "templateParameters": [{"name": "title", "value": title}],
                    "teamsAppId": self.teams_app_id}
            r = self.http.post(f"{self.graph_url}/users/{email}/teamwork/sendActivityNotification",
                               json=body, headers=headers)
        if r.status_code >= 300:
            raise SendError(f"Graph {r.status_code}")
        return {"delivered": True}


class SendError(Exception):
    pass


# ---- 상태(시험에서 바꾼다) ---------------------------------------------------

DIRECTORY: Directory | None = None
SENDER = None
_recent: dict = {}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _audit(agent, recipient_id, kind, channel, outcome):
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": _now(), "agent": agent, "to": str(recipient_id), "kind": kind, "channel": channel,
                            "sender": getattr(SENDER, "name", None), "outcome": outcome}, ensure_ascii=False) + "\n")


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
    link_path: Annotated[str, Field(description="CellSure 안 경로. 예: /cycles/788")],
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

    # 링크까지 같아야 같은 알림이다. 같은 원장에 새 버전을 올리면 제목이 같아도 다른 알림이다(CELL-205 중계 시 발견)
    key = (str(recipient_user_id), kind, title, channel, link_path)
    last = _recent.get(key)
    if last and time.monotonic() - last < DEDUP_SECONDS:
        _audit(agent, recipient_user_id, kind, channel, "DUPLICATE")
        return {"status": "DUPLICATE", "message": "같은 알림을 10분 안에 이미 보냈습니다."}
    url = WEB_URL.rstrip("/") + link_path
    try:
        result = SENDER.send(channel, recipient, title, message, url)
    except (SendError, httpx2.HTTPError) as e:
        _audit(agent, recipient_user_id, kind, channel, "SEND_FAILED")
        return {"error": "SEND_FAILED", "message": f"보내지 못했습니다: {e}"}
    _recent[key] = time.monotonic()
    _audit(agent, recipient_user_id, kind, channel, "SENT" if result.get("delivered") else "QUEUED")
    return {"status": "SENT" if result.get("delivered") else "QUEUED", "channel": channel, "sender": SENDER.name,
            "to": recipient.get("app_user_display_name"), "url": url}


def configure():
    global DIRECTORY, SENDER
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
    server.run("streamable-http", host=a.host, port=a.port)


if __name__ == "__main__":
    main()
