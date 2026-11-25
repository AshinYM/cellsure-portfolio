"""5장: AI Gateway. Agent의 모든 LLM 호출이 지나가는 단일 출입구.

OpenAI 호환 주소(/v1/chat/completions)를 열어 두므로, Agent는 코드를 고치지 않고 환경변수만 바꾼다.
  OPENAI_BASE_URL=http://127.0.0.1:8780/v1   OPENAI_API_KEY=<Gateway가 발급한 Agent 키>   AX_MODEL=ax-default

Gateway가 하는 일
1. 인증: Agent별 Gateway 키로 누가 부르는지 안다. 진짜 OpenAI 키는 Gateway만 갖는다.
2. 데이터 등급 라우팅(기획서 9장): 실데이터(REAL)는 로컬 모델로만. 로컬이 없으면 거절하고 외부로 대신 보내지 않는다.
   - 등급은 Gateway 환경(AX_DATA_CLASS)이 정한다. 기본값 REAL(모르면 안전한 쪽).
   - 요청 헤더 X-Data-Class로는 더 엄격하게(SYNTHETIC → REAL)만 바꿀 수 있다. Agent가 등급을 낮출 수 없다.
3. 모델 별칭: Agent는 'ax-default' 같은 별칭만 쓰고 실제 모델은 경로별 설정이 정한다(모델 교체 = 설정 변경).
4. 호출 기록: 누가·언제·어느 경로·모델·토큰·지연·결과를 JSONL로. 프롬프트 내용은 남기지 않는다(실데이터 유출 방지).
5. 호출량 제한: 키별 분당 요청 수.

설정(환경변수)
  AX_GATEWAY_KEYS     '{"<키>": {"agent": "dept-agent", "rpm": 60}, ...}'
  AX_DATA_CLASS       SYNTHETIC | REAL (기본 REAL)
  OPENAI_API_KEY      외부 경로(OpenAI)용 진짜 키 — Gateway 프로세스에만
  AX_LOCAL_BASE_URL   로컬 모델 OpenAI 호환 주소(예: Ollama http://127.0.0.1:11434/v1). 없으면 REAL 요청은 거절
  AX_MODEL_EXTERNAL   기본 gpt-5.4-mini      AX_MODEL_LOCAL   기본 qwen2.5:7b

실행: python -m cellsure_ax.gateway   (http://127.0.0.1:8780)
"""

import json
import os
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx2
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

ALIASES = {"ax-default"}
LOG_PATH = Path(os.environ.get("AX_GATEWAY_LOG", Path(__file__).resolve().parent.parent / "var" / "gateway.jsonl"))


@dataclass(frozen=True)
class Upstream:
    name: str          # EXTERNAL | LOCAL
    base_url: str
    api_key: str
    model: str


class Gateway:
    def __init__(self, keys, data_class, external, local, forward=None, clock=time.monotonic):
        self.keys = keys
        self.data_class = data_class
        self.external = external
        self.local = local
        self.forward = forward or self._forward_http
        self.clock = clock
        self.calls = defaultdict(deque)   # 키별 최근 1분 호출 시각

    @classmethod
    def from_env(cls):
        return cls(
            keys=json.loads(os.environ.get("AX_GATEWAY_KEYS", "{}")),
            data_class=os.environ.get("AX_DATA_CLASS", "REAL").upper(),
            external=Upstream("EXTERNAL", "https://api.openai.com/v1", os.environ.get("OPENAI_API_KEY", ""),
                              os.environ.get("AX_MODEL_EXTERNAL", "gpt-5.4-mini")),
            local=Upstream("LOCAL", os.environ["AX_LOCAL_BASE_URL"], "local",
                           os.environ.get("AX_MODEL_LOCAL", "qwen2.5:7b")) if os.environ.get("AX_LOCAL_BASE_URL") else None,
        )

    # ---- 정책 -------------------------------------------------------------
    def effective_class(self, header_value):
        """환경 등급과 요청 등급 중 더 엄격한 쪽. 요청으로 등급을 낮출 수는 없다."""
        requested = (header_value or "").upper()
        return "REAL" if "REAL" in (self.data_class, requested) else "SYNTHETIC"

    def route(self, data_class):
        if data_class == "REAL":
            return self.local      # 없으면 None → 거절. 외부로 대신 보내지 않는다.
        return self.external

    def allow(self, key, rpm):
        now, window = self.clock(), self.calls[key]
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= rpm:
            return False
        window.append(now)
        return True

    # ---- 처리 -------------------------------------------------------------
    async def chat_completions(self, request: Request):
        started = self.clock()
        key = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        client = self.keys.get(key)
        if client is None:
            return self._error(401, "invalid_api_key", "Gateway 키가 없거나 틀렸습니다.")
        if not self.allow(key, client.get("rpm", 60)):
            return self._error(429, "rate_limited", "분당 호출 한도를 넘었습니다.", client)

        body = await request.json()
        if body.get("stream"):
            return self._error(400, "stream_unsupported", "스트리밍은 아직 지원하지 않습니다.", client)
        if body.get("model") not in ALIASES:
            return self._error(400, "model_not_allowed", f"모델은 별칭만 씁니다: {sorted(ALIASES)}", client)

        data_class = self.effective_class(request.headers.get("x-data-class"))
        upstream = self.route(data_class)
        if upstream is None:
            # 설정이 바뀌기 전에는 다시 보내도 같은 거절이다. OpenAI 클라이언트의 5xx 자동 재시도를 끈다.
            return self._error(503, "local_model_unavailable",
                               "실데이터는 로컬 모델로만 보냅니다. 로컬 모델이 설정되지 않아 거절합니다.", client,
                               data_class=data_class, headers={"x-should-retry": "false"})

        payload = {**body, "model": upstream.model}
        status, response = await self.forward(upstream, payload)
        usage = response.get("usage") or {}
        self._log(client, data_class, upstream, status, started, usage)
        if status == 200:
            response["model"] = body["model"]   # Agent에게는 별칭으로 돌려준다
        return JSONResponse(response, status_code=status)

    async def _forward_http(self, upstream: Upstream, payload):
        async with httpx2.AsyncClient(timeout=120) as http:
            r = await http.post(f"{upstream.base_url}/chat/completions", json=payload,
                                headers={"Authorization": f"Bearer {upstream.api_key}"})
            return r.status_code, r.json()

    def _error(self, status, code, message, client=None, data_class=None, headers=None):
        if client is not None:
            self._log(client, data_class, None, status, self.clock(), {}, code)
        return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)

    def _log(self, client, data_class, upstream, status, started, usage, error=None):
        entry = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "agent": client.get("agent"),
            "data_class": data_class,
            "route": upstream and upstream.name,
            "model": upstream and upstream.model,
            "status": status,
            "error": error,
            "latency_ms": round((self.clock() - started) * 1000),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        }
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def create_app(gateway: Gateway):
    return Starlette(routes=[Route("/v1/chat/completions", gateway.chat_completions, methods=["POST"])])


def main():
    gateway = Gateway.from_env()
    print(f"AI Gateway: 데이터 등급 {gateway.data_class}, 외부 {gateway.external.model}, "
          f"로컬 {gateway.local.model if gateway.local else '없음(REAL 요청 거절)'}, Agent 키 {len(gateway.keys)}개")
    uvicorn.run(create_app(gateway), host="127.0.0.1", port=int(os.environ.get("AX_GATEWAY_PORT", 8780)))


if __name__ == "__main__":
    main()
