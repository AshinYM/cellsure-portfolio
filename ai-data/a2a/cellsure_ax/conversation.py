"""20장: A2A 대화 기록(CELL-216). Agent끼리 주고받은 메시지를 BE에 남겨 사람이 앱·웹에서 근거로 본다.

A2A Task는 각 Agent 프로세스 메모리(A2AServer.tasks)에만 있어서, 재시작하면 사라지고 BE·FE가 읽을 수 없었다.
그래서 보낼 때(a2a.send_message)와 받은 쪽이 일을 끝냈을 때(A2AServer) 한 줄씩 BE에 남긴다(API-AX-12).

  보내는 Agent ──message/send──▶ 받는 Agent
       │ 보낸 말: "버전 1499에 소명을 제출했습니다"        │ 끝낸 말: Task 상태 메시지·결과 글
       └──────────────▶ BE POST /agent-messages ◀──────┘

규칙
- 서비스 키(CELLSURE_SERVICE_KEY)만, 사용자 대신 없이. 키가 없으면 기록하지 않는다(시험·로컬 단독 실행)
- 대화방은 data 부분의 document_version_id 또는 collection_cycle_id. 둘 다 없으면 기록하지 않는다
- 기록은 A2A를 막지 않는다. BE가 안 되거나 거절해도 경고만 남기고 A2A는 그대로 간다(근거 기록이 업무보다 앞서지 않게)
- 보낸 쪽 이름은 메시지 metadata.sender로 함께 보낸다. 받은 쪽이 답을 남길 때 받는 사람으로 쓴다
"""

import os
import sys

from .cellsure_api import BASE_URL, ApiError, ServiceKeyApi

MAX_TEXT = 4000


class ConversationApi(ServiceKeyApi):
    def record(self, body):
        return self._send("POST", "/agent-messages", body)


def _api():
    key = os.environ.get("CELLSURE_SERVICE_KEY")
    return ConversationApi(key, os.environ.get("CELLSURE_API", BASE_URL)) if key else None


def thread_of(parts):
    """data 부분에서 대화방(버전 또는 회차)과 종류(event)를 찾는다. 없으면 (None, None, None)."""
    for part in parts:
        if part.get("kind") != "data":
            continue
        data = part.get("data") or {}
        version, cycle = data.get("document_version_id"), data.get("collection_cycle_id")
        if version or cycle:
            return (str(version) if version else None, None if version else str(cycle),
                    str(data.get("event") or "MESSAGE"))
    return None, None, None


def text_of(parts):
    texts = [p["text"] for p in parts if p.get("kind") == "text" and p.get("text")]
    return "\n".join(texts)[:MAX_TEXT]


def proposal_of(parts):
    for part in parts:
        if part.get("kind") == "data":
            pid = (part.get("data") or {}).get("pending_id") or (part.get("data") or {}).get("agent_proposal_id")
            if pid:
                return str(pid)
    return None


def proposed_on(parts):
    """결과 data의 proposed_on(제안을 만든 버전). 반려된 버전이 아니라 다시 올린 버전에 제안했으면 그 버전이다."""
    for part in parts:
        if part.get("kind") == "data":
            value = (part.get("data") or {}).get("proposed_on")
            if value:
                return str(value)
    return None


def record(from_agent, to_agent, parts, task_id=None, kind=None, thread_parts=None, api_factory=_api, log=None,
           link_proposal=True):
    """한 줄 남긴다. 남겼으면 BE 응답, 남기지 않았으면 None. 실패해도 예외를 올리지 않는다.
    link_proposal=False면 제안과 잇지 않는다(제안이 다른 대화방에 있을 때 원래 방에 남기는 줄)."""
    version, cycle, event = thread_of(thread_parts or parts)
    text = text_of(parts)
    if not (version or cycle) or not text:
        return None
    api = api_factory()
    if api is None:
        return None
    body = {"from_agent": (from_agent or "agent")[:100], "to_agent": (to_agent or "agent")[:100],
            "message_kind": kind or event, "message_text": text, "a2a_task_id": task_id,
            **({"document_version_id": version} if version else {"collection_cycle_id": cycle})}
    proposal = proposal_of(parts) if link_proposal else None
    if proposal:
        body["agent_proposal_id"] = proposal
    try:
        return api.record(body)
    except (ApiError, OSError) as e:   # 기록 실패는 A2A를 막지 않는다
        (log or (lambda m: print(m, file=sys.stderr)))(f"A2A 대화 기록 못함({body['message_kind']}): {e}")
        return None
