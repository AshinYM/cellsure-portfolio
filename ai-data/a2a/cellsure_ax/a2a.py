"""7장: A2A(Agent-to-Agent) 최소 구현. 공식 규격의 핵심만 starlette로 직접 만든다(새 의존성 없음).

구현한 규격 범위
- Agent Card: GET /.well-known/agent-card.json — 이름·설명·주소·할 수 있는 일(skills)
- JSON-RPC 2.0: POST / 의 method
    message/send  메시지를 보내면 Task를 만들어 돌려준다(바로 끝나지 않으면 state=working)
    tasks/get     Task 상태·결과(artifacts) 조회
- Message: {role, parts:[{kind:"text",text} | {kind:"data",data}], messageId, contextId?}
- Task: {kind:"task", id, contextId, status:{state, timestamp, message?}, artifacts:[{artifactId, name, parts}]}
- 상태: submitted → working → completed | failed | rejected
구현하지 않은 것: 스트리밍(message/stream, SSE), 푸시 알림, tasks/cancel

11/27 신뢰성·보안(C2·C7·C9)
- Task는 저장소(store.TaskStore, AX_DB)에 둔다. 재시작하면 끝내지 못한 Task는 failed로 닫는다(recover).
- 입구 인증: AX_A2A_TOKEN_SHA256(서비스 토큰의 SHA-256, 쉼표로 여럿 = 교체 중 겹침)이 있으면 JSON-RPC는 Bearer 토큰이 맞아야 한다.
  Agent Card와 /healthz·/readyz는 공개(A2A는 Card로 상대를 찾는다). Card에 securitySchemes를 선언한다.
  호출하는 쪽은 AX_A2A_TOKEN(평문)을 Authorization: Bearer로 보낸다.
- 바인드: AX_A2A_HOST(기본 127.0.0.1). 루프백 밖에 열려면 인증이 있어야 시작한다.

A2A와 MCP의 차이: MCP는 'Agent ↔ 도구', A2A는 'Agent ↔ Agent'. 상대 Agent는 스스로 판단하고 오래 걸릴 수 있어서
요청-응답 한 번이 아니라 Task(상태가 바뀌는 작업 단위)로 주고받는다.
"""

import asyncio
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone
from urllib.request import Request

from starlette.applications import Starlette
from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import obs, store
from .netconf import open_url as urlopen

TERMINAL = store.TERMINAL
SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
RESTART_NOTE = "서버가 다시 시작되어 이 작업을 끝내지 못했습니다. 다시 요청해 주세요."


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def text_part(text):
    return {"kind": "text", "text": text}


def data_part(data):
    return {"kind": "data", "data": data}


def message(parts, role="user", context_id=None, sender=None):
    return {"kind": "message", "role": role, "parts": parts, "messageId": uuid.uuid4().hex,
            **({"contextId": context_id} if context_id else {}),
            **({"metadata": {"sender": sender}} if sender else {})}


def agent_card(name, description, url, skills):
    return {
        "protocolVersion": "0.3.0",
        "name": name,
        "description": description,
        "url": url,
        "version": "0.1.0",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["application/json", "text/plain"],
        "defaultOutputModes": ["application/json", "text/plain"],
        "skills": skills,
    }


class TokenAuth:
    """서비스 토큰 검사. 토큰 원문은 설정에 두지 않고 SHA-256만 둔다(BE 서비스 키와 같은 방식). 비교는 시간 일정하게."""

    def __init__(self, hashes):
        self.hashes = tuple(hashes)

    @classmethod
    def from_env(cls, env=os.environ):
        raw = [h.strip().lower() for h in env.get("AX_A2A_TOKEN_SHA256", "").split(",") if h.strip()]
        if not raw:
            return None
        bad = [h for h in raw if not SHA256_HEX.match(h)]
        if bad:
            raise SystemExit("AX_A2A_TOKEN_SHA256은 토큰의 SHA-256(소문자 16진수 64자)만 받습니다. "
                             "평문 토큰을 넣지 마세요. 예: printf '%s' \"$TOKEN\" | shasum -a 256")
        return cls(raw)

    def ok(self, token):
        digest = hashlib.sha256((token or "").encode()).hexdigest()
        # 하나라도 맞는지 전부 비교한다(어느 해시에서 틀렸는지 시간으로 새지 않게)
        return any([hmac.compare_digest(digest, h) for h in self.hashes])

    def allows(self, header):
        scheme, _, token = (header or "").partition(" ")
        return scheme.lower() == "bearer" and bool(token.strip()) and self.ok(token.strip())


def bind_host(env=os.environ):
    return env.get("AX_A2A_HOST", "127.0.0.1")


def check_bind(host, auth):
    """인증 없이 루프백 밖에 열지 않는다(모르면 안전한 쪽)."""
    if host not in LOOPBACK and auth is None:
        raise SystemExit(f"{host}에 열려면 AX_A2A_TOKEN_SHA256(입구 인증)이 필요합니다. 인증 없이는 127.0.0.1만 씁니다.")


class A2AServer:
    """Task 저장소 + JSON-RPC 처리. handler(task, message)는 비동기로 실제 일을 하고 Task를 갱신한다.
    db가 없으면 메모리(시험용). 운영 진입점은 store.open_default()를 넘긴다."""

    def __init__(self, card, handler, auth=None, db=None):
        self.card = {**card, **({"securitySchemes": {"serviceToken": {"type": "http", "scheme": "bearer"}},
                                "security": [{"serviceToken": []}]} if auth else {})}
        self.handler = handler
        self.auth = auth
        self.tasks = store.TaskStore(db or store.Db(store.MEMORY), card["url"])
        self.live = {}   # 지금 돌고 있는 Task(핸들러가 직접 고친다). 끝나면 저장소로
        self.background = set()

    def recover(self):
        """시작할 때 한 번. 이전 프로세스가 끝내지 못한 Task를 failed로 닫는다."""
        return self.tasks.interrupt_unfinished(RESTART_NOTE)

    def app(self):
        routes = [Route("/.well-known/agent-card.json", lambda r: JSONResponse(self.card)),
                  Route("/", self.rpc, methods=["POST"]),
                  *obs.health_routes("a2a-" + re.sub(r"\W+", "-", self.card["name"]).strip("-").lower(),
                                     {"task-store": lambda: self.tasks.ping()})]
        return obs.wrap(Starlette(routes=routes), "a2a")

    async def rpc(self, request: HttpRequest):
        if self.auth and not self.auth.allows(request.headers.get("authorization")):
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Unauthorized"}},
                                status_code=401, headers={"WWW-Authenticate": 'Bearer realm="a2a"'})
        body = await request.json()
        rid, method, params = body.get("id"), body.get("method"), body.get("params") or {}
        if method == "message/send":
            return self._ok(rid, self.send(params["message"]))
        if method == "tasks/get":
            task = self.get(params.get("id"))
            return self._ok(rid, task) if task else self._err(rid, -32001, "Task not found")
        return self._err(rid, -32601, f"Method not found: {method}")

    def get(self, task_id):
        return self.live.get(task_id) or self.tasks.get(task_id)

    def send(self, msg):
        task = {"kind": "task", "id": uuid.uuid4().hex, "contextId": msg.get("contextId") or uuid.uuid4().hex,
                "status": {"state": "submitted", "timestamp": now()}, "artifacts": [], "history": [msg]}
        self.tasks.put(task)
        self.live[task["id"]] = task
        job = asyncio.create_task(self._run(task, msg, obs.current_trace_id()))   # 응답은 바로 돌려주고 일은 뒤에서 한다
        self.background.add(job)
        job.add_done_callback(self.background.discard)
        return task

    async def _run(self, task, msg, trace_id=None):
        try:
            with obs.trace(trace_id):
                set_state(task, "working")
                self.tasks.put(task)
                try:
                    await self.handler(task, msg)
                except Exception as e:  # 상대 Agent가 원인을 볼 수 있게 failed 상태와 메시지로 남긴다
                    set_state(task, "failed", f"{type(e).__name__}: {e}")
                    obs.log("a2a", "task_failed", level="warn", task=task["id"], error=type(e).__name__)
                else:
                    if task["status"]["state"] not in TERMINAL:
                        set_state(task, "completed")
                self.tasks.put(task)
                await asyncio.to_thread(self._record_reply, task, msg)
        finally:
            self.live.pop(task["id"], None)

    def _record_reply(self, task, msg):
        """끝낸 말을 BE 대화에 남긴다. 대화방은 받은 메시지의 버전·회차다."""
        from . import conversation
        parts = [p for art in task["artifacts"] for p in art["parts"]]
        status_message = task["status"].get("message")
        if status_message:
            parts = status_message["parts"] + parts
        _, _, event = conversation.thread_of(msg["parts"])
        state = task["status"]["state"]
        kind = f"{event}_{'DONE' if state == 'completed' else state.upper()}" if event else None
        sender = (msg.get("metadata") or {}).get("sender")
        received, _, _ = conversation.thread_of(msg["parts"])
        target = conversation.proposed_on(parts)
        if target and target != received:
            # 반려된 버전(받은 메시지)이 아니라 다시 올린 버전에 제안했다. 제안이 있는 방에 제안과 이어 남기고,
            # 받은 방에도 이어지는 대화로 남긴다(제안과는 잇지 않는다: BE는 다른 방의 제안을 거절한다)
            conversation.record(self.card["name"], sender, parts, task_id=task["id"], kind=kind,
                                thread_parts=[data_part({"event": event, "document_version_id": target})])
            conversation.record(self.card["name"], sender, parts, task_id=task["id"], kind=kind,
                                thread_parts=msg["parts"], link_proposal=False)
            return
        conversation.record(self.card["name"], sender, parts, task_id=task["id"], kind=kind,
                            thread_parts=msg["parts"])

    @staticmethod
    def _ok(rid, result):
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})

    @staticmethod
    def _err(rid, code, text):
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": text}})


def set_state(task, state, text=None):
    task["status"] = {"state": state, "timestamp": now(),
                      **({"message": message([text_part(text)], role="agent")} if text else {})}


def add_artifact(task, name, parts):
    task["artifacts"].append({"artifactId": uuid.uuid4().hex, "name": name, "parts": parts})


# ---- 클라이언트 -------------------------------------------------------------

def _headers():
    """호출 헤더: 서비스 토큰(AX_A2A_TOKEN)과 trace_id. 상대 Agent 입구 인증과 로그 추적용."""
    token = os.environ.get("AX_A2A_TOKEN")
    return {**({"Authorization": f"Bearer {token}"} if token else {}), **obs.outgoing_headers()}


def _rpc(url, method, params):
    req = Request(url, data=json.dumps({"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": method,
                                        "params": params}).encode(),
                  headers={"Content-Type": "application/json", **_headers()}, method="POST")
    with urlopen(req, timeout=30) as r:
        body = json.load(r)
    if "error" in body:
        raise RuntimeError(body["error"]["message"])
    return body["result"]


def fetch_card(base_url):
    req = Request(base_url.rstrip("/") + "/.well-known/agent-card.json", headers=obs.outgoing_headers())
    with urlopen(req, timeout=10) as r:
        return json.load(r)


def send_message(card_url, parts, context_id=None, sender=None):
    """상대 Agent에 메시지를 보내고 BE에 대화를 기록한다. Task를 돌려준다."""
    from . import conversation
    card = fetch_card(card_url)
    task = _rpc(card["url"], "message/send", {"message": message(parts, context_id=context_id, sender=sender)})
    conversation.record(sender, card.get("name"), parts, task_id=task.get("id"))
    return task


def get_task(card_url, task_id):
    return _rpc(fetch_card(card_url)["url"], "tasks/get", {"id": task_id})


def wait_task(card_url, task_id, timeout=180, interval=2):
    """끝날 때까지 tasks/get으로 확인(폴링). 스트리밍·푸시 알림을 구현하지 않았으므로."""
    import time
    deadline = time.monotonic() + timeout
    while True:
        task = get_task(card_url, task_id)
        if task["status"]["state"] in TERMINAL or time.monotonic() > deadline:
            return task
        time.sleep(interval)
