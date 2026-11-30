"""C9: 관측성 기본선. stdout 한 줄 JSON 로그, trace_id 전파, /healthz·/readyz.

로그에는 소명 본문·프롬프트·금액·이메일을 싣지 않는다(ID·종류·결과·시간만). trace_id는 X-Trace-Id 헤더
(없으면 W3C traceparent의 trace-id)로 이어받아 proposal_events → A2A → MCP → Gateway로 따라간다.
"""

import contextlib
import contextvars
import json
import re
import socket
import sys
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from starlette.responses import JSONResponse
from starlette.routing import Route

_trace = contextvars.ContextVar("ax_trace_id", default=None)
TRACE_HEADER = "X-Trace-Id"
VALID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
TRACEPARENT = re.compile(r"^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")
QUIET_PATHS = {"/healthz", "/readyz"}


def current_trace_id():
    return _trace.get()


@contextlib.contextmanager
def trace(trace_id=None):
    token = _trace.set(trace_id or uuid.uuid4().hex)
    try:
        yield _trace.get()
    finally:
        _trace.reset(token)


def clean_trace_id(value):
    """헤더로 받은 trace_id가 안전한 문자열이면 그대로, 아니면 None(로그 주입 방지)."""
    return value if value and VALID.match(value) else None


def outgoing_headers():
    tid = _trace.get()
    return {TRACE_HEADER: tid} if tid else {}


def log(service, event, level="info", **fields):
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "level": level,
             "service": service, "trace_id": _trace.get(), "event": event, **fields}
    print(json.dumps(entry, ensure_ascii=False, default=str), file=sys.stdout, flush=True)


def _incoming_trace(headers):
    value = clean_trace_id(headers.get(TRACE_HEADER.lower(), ""))
    if value:
        return value
    m = TRACEPARENT.match(headers.get("traceparent", ""))
    return m.group(1) if m else uuid.uuid4().hex


class TraceMiddleware:
    """순수 ASGI. 요청마다 trace_id를 정하고 응답 헤더에 돌려준다. 접근 로그는 probe 경로를 뺀다."""

    def __init__(self, app, service):
        self.app, self.service = app, service

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        tid = _incoming_trace(headers)
        status = []

        async def send_with_trace(message):
            if message["type"] == "http.response.start":
                status.append(message["status"])
                message = {**message, "headers": [*message.get("headers", []), (b"x-trace-id", tid.encode())]}
            await send(message)

        with trace(tid):
            await self.app(scope, receive, send_with_trace)
            if scope["path"] not in QUIET_PATHS:
                log(self.service, "http_request", method=scope["method"], path=scope["path"], status=status[0] if status else None)


def wrap(app, service):
    return TraceMiddleware(app, service)


def health_routes(service, checks):
    """checks: {이름: 함수}. 함수가 예외 없이 끝나면 준비됨. 외부 모델·Graph를 부르는 확인은 넣지 않는다."""

    async def healthz(request):
        return JSONResponse({"status": "ok", "service": service})

    async def readyz(request):
        results = {}
        for name, check in checks.items():
            try:
                check()
                results[name] = "ok"
            except Exception as e:   # 이유는 로그에만. 응답에는 이름과 결과만(비밀·주소가 새지 않게)
                results[name] = "fail"
                log(service, "readiness_failed", level="warn", check=name, error=type(e).__name__)
        ready = all(v == "ok" for v in results.values())
        return JSONResponse({"status": "ready" if ready else "not_ready", "service": service, "checks": results},
                            status_code=200 if ready else 503)

    return [Route("/healthz", healthz), Route("/readyz", readyz)]


def tcp_check(url, timeout=1.0):
    """/readyz용: 그 주소의 호스트·포트에 TCP로 닿는지만 본다(BE에 요청을 보내지 않는다)."""
    parsed = urlparse(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    def check():
        socket.create_connection((parsed.hostname, port), timeout=timeout).close()
    return check


def mcp_app(server, service, checks=None):
    """MCP 서버(SDK)의 streamable-http 앱에 /healthz·/readyz와 trace_id를 붙인다. server.run 대신 uvicorn으로 띄운다."""
    for route in health_routes(service, checks or {}):
        server.custom_route(route.path, ["GET"])(route.endpoint)
    return wrap(server.streamable_http_app(), service)


def serve_mcp(server, service, host, port, checks=None):
    import uvicorn
    uvicorn.run(mcp_app(server, service, checks), host=host, port=port)
