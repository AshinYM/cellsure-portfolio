"""C1: LLM 호출의 공통 설정 한 곳. 클라이언트·모델·엔진 기본값을 여기서만 정한다.

- async 경로(step03·sdk_agent)는 AsyncOpenAI만 쓴다. 동기 OpenAI()를 async def 안에서 부르면 모델이 답하는 동안
  이벤트 루프가 멈춰 A2A 서버가 다른 요청(tasks/get, /healthz)을 받지 못했다(11/27 확인).
- 주소: OPENAI_BASE_URL(없으면 AX_GATEWAY_URL). 운영은 AI Gateway를 거친다. AX_REQUIRE_GATEWAY=true면
  Gateway 주소 없이는(또는 api.openai.com을 직접 가리키면) 시작하지 않는다(Gateway 우회 방지).
- 프록시·사내 CA는 netconf(C8)가 정한다.
- 모델: AX_MODEL, 없으면 Gateway를 쓸 때 별칭 ax-default, 직접이면 gpt-5.4-mini.
- 엔진: AX_ENGINE=handmade(기본, 직접 구현) | sdk(OpenAI Agents SDK, 평가·비교용).
"""

import os

from openai import AsyncOpenAI

from . import netconf

ENGINES = ("handmade", "sdk")
DEFAULT_ENGINE = "handmade"
GATEWAY_ALIAS = "ax-default"
DIRECT_MODEL = "gpt-5.4-mini"
DIRECT_HOST = "api.openai.com"


def base_url(env=os.environ):
    return env.get("OPENAI_BASE_URL") or env.get("AX_GATEWAY_URL") or None


def model_name(env=os.environ):
    return env.get("AX_MODEL") or (GATEWAY_ALIAS if base_url(env) else DIRECT_MODEL)


def engine_name(env=os.environ):
    name = env.get("AX_ENGINE", DEFAULT_ENGINE)
    if name not in ENGINES:
        raise SystemExit(f"AX_ENGINE은 {' | '.join(ENGINES)}입니다: {name}")
    return name


def make_client(env=os.environ):
    """AsyncOpenAI. Gateway 필수 설정이면 Gateway를 거치지 않는 설정은 거절한다."""
    url = base_url(env)
    if env.get("AX_REQUIRE_GATEWAY", "").lower() == "true" and (not url or DIRECT_HOST in url):
        raise SystemExit("AX_REQUIRE_GATEWAY=true: OPENAI_BASE_URL(또는 AX_GATEWAY_URL)에 AI Gateway 주소가 필요합니다. "
                         "OpenAI에 직접 보내지 않습니다.")
    return AsyncOpenAI(**({"base_url": url} if url else {}), api_key=env.get("OPENAI_API_KEY"), max_retries=2,
                       **netconf.openai_kwargs(env))


MODEL = model_name()
