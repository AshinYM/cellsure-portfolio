"""7장: A2A(Agent-to-Agent) 최소 구현. 공식 규격의 핵심만 starlette로 직접 만든다(새 의존성 없음).

구현한 규격 범위
- Agent Card: GET /.well-known/agent-card.json — 이름·설명·주소·할 수 있는 일(skills)
- JSON-RPC 2.0: POST / 의 method
    message/send  메시지를 보내면 Task를 만들어 돌려준다(바로 끝나지 않으면 state=working)
    tasks/get     Task 상태·결과(artifacts) 조회
- Message: {role, parts:[{kind:"text",text} | {kind:"data",data}], messageId, contextId?}
- Task: {kind:"task", id, contextId, status:{state, timestamp, message?}, artifacts:[{artifactId, name, parts}]}
- 상태: submitted → working → completed | failed | rejected
구현하지 않은 것: 스트리밍(message/stream, SSE), 푸시 알림, tasks/cancel, 인증 스킴 선언(6절 참고)
대화 기록(20장, CELL-216): 보낼 때와 받은 쪽이 끝냈을 때 BE에 한 줄씩 남긴다(conversation.py). 기록 실패는 A2A를 막지 않는다.

A2A와 MCP의 차이: MCP는 'Agent ↔ 도구', A2A는 'Agent ↔ Agent'. 상대 Agent는 스스로 판단하고 오래 걸릴 수 있어서
요청-응답 한 번이 아니라 Task(상태가 바뀌는 작업 단위)로 주고받는다.
"""

import asyncio
import json
import uuid
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from starlette.applications import Starlette
from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse
from starlette.routing import Route

TERMINAL = {"completed", "failed", "rejected", "canceled"}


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


class A2AServer:
    """Task 저장소(메모리) + JSON-RPC 처리. handler(task, message)는 비동기로 실제 일을 하고 Task를 갱신한다."""

    def __init__(self, card, handler):
        self.card = card
        self.handler = handler
        self.tasks = {}
        self.background = set()

    def app(self):
        return Starlette(routes=[
            Route("/.well-known/agent-card.json", lambda r: JSONResponse(self.card)),
            Route("/", self.rpc, methods=["POST"]),
        ])

    async def rpc(self, request: HttpRequest):
        body = await request.json()
        rid, method, params = body.get("id"), body.get("method"), body.get("params") or {}
        if method == "message/send":
            return self._ok(rid, self.send(params["message"]))
        if method == "tasks/get":
            task = self.tasks.get(params.get("id"))
            return self._ok(rid, task) if task else self._err(rid, -32001, "Task not found")
        return self._err(rid, -32601, f"Method not found: {method}")

    def send(self, msg):
        task = {"kind": "task", "id": uuid.uuid4().hex, "contextId": msg.get("contextId") or uuid.uuid4().hex,
                "status": {"state": "submitted", "timestamp": now()}, "artifacts": [], "history": [msg]}
        self.tasks[task["id"]] = task
        job = asyncio.create_task(self._run(task, msg))   # 응답은 바로 돌려주고 일은 뒤에서 한다
        self.background.add(job)
        job.add_done_callback(self.background.discard)
        return task

    async def _run(self, task, msg):
        set_state(task, "working")
        try:
            await self.handler(task, msg)
        except Exception as e:  # 상대 Agent가 원인을 볼 수 있게 failed 상태와 메시지로 남긴다
            set_state(task, "failed", f"{type(e).__name__}: {e}")
        else:
            if task["status"]["state"] not in TERMINAL:
                set_state(task, "completed")
        await asyncio.to_thread(self._record_reply, task, msg)

    def _record_reply(self, task, msg):
        """끝낸 말을 대화에 남긴다(20장). 상태 메시지와 결과의 글 부분. 대화방은 받은 메시지의 data로 정한다."""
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

def _rpc(url, method, params):
    req = Request(url, data=json.dumps({"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": method,
                                        "params": params}).encode(),
                  headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=30) as r:
        body = json.load(r)
    if "error" in body:
        raise RuntimeError(body["error"]["message"])
    return body["result"]


def fetch_card(base_url):
    with urlopen(base_url.rstrip("/") + "/.well-known/agent-card.json", timeout=10) as r:
        return json.load(r)


def send_message(card_url, parts, context_id=None, sender=None):
    """상대 Agent Card를 읽어 그 주소로 message/send. Task를 돌려준다. 보낸 말을 대화에 남긴다(20장)."""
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
