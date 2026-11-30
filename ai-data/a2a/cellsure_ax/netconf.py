"""C8: 사내망 설정. 프록시·사내 CA·Microsoft Graph 주소를 환경변수로만 정한다(코드에 주소를 박지 않는다).

PoC 네트워크(프록시 유무, 허용 도메인, 사내 CA)가 아직 정해지지 않아(PM 11/27) 전부 설정값으로 둔다.

| 환경변수 | 뜻 |
|---|---|
| HTTPS_PROXY / HTTP_PROXY / NO_PROXY | 표준 이름. 외부(OpenAI·Graph·IdP)로 나가는 호출에 쓴다. 루프백(127.0.0.1,localhost)은 NO_PROXY에 넣는다 |
| AX_CA_BUNDLE (없으면 SSL_CERT_FILE, REQUESTS_CA_BUNDLE) | 사내 CA 번들(PEM). 없는 파일이면 시작하지 않는다 |
| AX_GRAPH_URL, AX_GRAPH_LOGIN_URL | Graph·로그인 주소(기본 공용 클라우드). 사내 프록시·주권 클라우드면 바꾼다 |
| AX_MCP_ISSUER, AX_MCP_JWKS_URL | 사내 IdP 발급자·서명 키 주소(intranet_auth) |
"""

import os
import ssl
from urllib.parse import urlparse
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

CA_ENVS = ("AX_CA_BUNDLE", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")
GRAPH_URL = "https://graph.microsoft.com/v1.0"
LOGIN_URL = "https://login.microsoftonline.com"


def ca_bundle(env=os.environ):
    return next((env[k] for k in CA_ENVS if env.get(k)), None)


def ssl_context(env=os.environ):
    """사내 CA 번들이 있으면 그것을 믿는 컨텍스트, 없으면 None(기본 인증서). 없는 파일은 시작을 거부한다."""
    path = ca_bundle(env)
    if not path:
        return None
    if not os.path.isfile(path):
        raise SystemExit(f"사내 CA 번들 파일이 없습니다: {path}")
    return ssl.create_default_context(cafile=path)


def httpx_kwargs(env=os.environ):
    """httpx2 클라이언트에 넘길 인자. 프록시는 httpx가 표준 환경변수(trust_env)로 읽는다."""
    ctx = ssl_context(env)
    return {"verify": ctx} if ctx else {}


def openai_kwargs(env=os.environ):
    """AsyncOpenAI(**…) 인자. 사내 CA가 있을 때만 http_client를 바꾼다."""
    kwargs = httpx_kwargs(env)
    if not kwargs:
        return {}
    import openai
    return {"http_client": openai.DefaultAsyncHttpxClient(**kwargs)}


def proxy_for(url, env=os.environ):
    """이 주소를 부를 때 쓸 프록시. NO_PROXY에 걸리면 None."""
    parsed = urlparse(url)
    proxies = getproxies_from(env)
    proxy = proxies.get(parsed.scheme)
    if not proxy or _bypass(parsed.hostname or "", env):
        return None
    return proxy


def getproxies_from(env):
    out = {}
    for scheme in ("http", "https"):
        value = env.get(f"{scheme.upper()}_PROXY") or env.get(f"{scheme}_proxy") or env.get("ALL_PROXY")
        if value:
            out[scheme] = value
    return out


def _bypass(host, env):
    no_proxy = env.get("NO_PROXY") or env.get("no_proxy") or ""
    entries = [e.strip().lstrip(".") for e in no_proxy.split(",") if e.strip()]
    return any(host == e or host.endswith("." + e) or e == "*" for e in entries)


def url_handlers(env=os.environ):
    """urllib opener용 핸들러(프록시 + 사내 CA). 표준 라이브러리 호출(A2A·BE 클라이언트)이 쓴다."""
    ctx = ssl_context(env)
    return [ProxyHandler(getproxies_from(env)), HTTPSHandler(context=ctx) if ctx else HTTPSHandler()]


def open_url(request, timeout):
    """urllib.request.urlopen 대신. 프록시·사내 CA를 환경변수대로 적용한다."""
    return build_opener(*url_handlers()).open(request, timeout=timeout)


def graph_urls(env=os.environ):
    return (env.get("AX_GRAPH_URL", GRAPH_URL).rstrip("/"), env.get("AX_GRAPH_LOGIN_URL", LOGIN_URL).rstrip("/"))
