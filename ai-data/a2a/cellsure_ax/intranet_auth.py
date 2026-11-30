"""13장: 사내 MCP. 사내망에 올릴 때 MCP 서버 입구에서 "누가 부르는가"를 확인한다.

개발 모드(3장)는 X-CellSure-User 헤더를 그대로 믿는다. 사내망에 열면 누구나 아무 사용자로 행세할 수 있다.
사내 모드(AX_MCP_AUTH=oidc)에서는
1. 사내 IdP(OIDC)가 발급한 접근 토큰(JWT)만 받는다. 서명(JWKS)·발급자·대상(이 MCP 서버)·만료·scope를 검사한다.
   MCP 표준(OAuth 2.1 보호 자원)대로 토큰이 없으면 401과 보호 자원 메타데이터 위치를 돌려준다(SDK가 처리).
2. 토큰의 이메일 → CellSure 활성 사용자. 모르는 사람·비활성 사용자는 거절한다. 헤더의 사용자는 무시한다.
3. 도구 호출마다 감사 기록을 남긴다(누가·어느 클라이언트로·무슨 도구·결과). 인자·결과 내용은 남기지 않는다(5장 Gateway와 같은 원칙).

MCP → BE 구간은 BE 서비스 대리 인증(CELL-198, 15장)으로 부른다: X-Service-Key + X-On-Behalf-Of(조회만).
"""

import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import jwt
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from . import audit_sink, netconf
from .cellsure_api import CellSureApi

log = logging.getLogger(__name__)
AUDIT_PATH = Path(__file__).resolve().parent.parent / "var" / "mcp_audit.jsonl"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@dataclass
class OidcConfig:
    issuer: str                     # 사내 IdP 발급자(iss)
    audience: str                   # 이 MCP 서버의 주소(aud, RFC 8707 resource)
    jwks_url: str | None = None     # 서명 키 목록. 시험에서는 jwks로 직접 준다
    jwks: dict | None = None
    required_scope: str = "cellsure.mcp"
    email_claim: str = "email"
    algorithms: tuple = ("RS256", "ES256")
    leeway: int = 30                # 서버 간 시계 차이(초)

    @classmethod
    def from_env(cls):
        missing = [k for k in ("AX_MCP_ISSUER", "AX_MCP_AUDIENCE", "AX_MCP_JWKS_URL") if not os.environ.get(k)]
        if missing:
            raise SystemExit(f"사내 모드(AX_MCP_AUTH=oidc)에는 {missing} 환경변수가 필요합니다.")
        return cls(issuer=os.environ["AX_MCP_ISSUER"], audience=os.environ["AX_MCP_AUDIENCE"],
                   jwks_url=os.environ["AX_MCP_JWKS_URL"],
                   required_scope=os.environ.get("AX_MCP_REQUIRED_SCOPE", "cellsure.mcp"),
                   email_claim=os.environ.get("AX_MCP_EMAIL_CLAIM", "email"))


def _scopes(claims):
    raw = claims.get("scope", claims.get("scp", []))
    return raw.split() if isinstance(raw, str) else list(raw)


class JwtVerifier:
    """MCP SDK의 TokenVerifier. 통과하면 AccessToken, 아니면 None(→ SDK가 401)."""

    def __init__(self, cfg: OidcConfig):
        self.cfg = cfg
        self._jwk_client = jwt.PyJWKClient(cfg.jwks_url, cache_keys=True, ssl_context=netconf.ssl_context()) \
            if cfg.jwks_url else None   # 서명 키 주소도 사내 CA 번들을 따른다(C8)
        self._jwks = jwt.PyJWKSet.from_dict(cfg.jwks) if cfg.jwks else None

    def _key(self, token):
        if self._jwk_client:
            return self._jwk_client.get_signing_key_from_jwt(token).key
        kid = jwt.get_unverified_header(token).get("kid")
        return next(k.key for k in self._jwks.keys if k.key_id == kid)

    def decode(self, token):
        claims = jwt.decode(token, self._key(token), algorithms=list(self.cfg.algorithms),
                            audience=self.cfg.audience, issuer=self.cfg.issuer, leeway=self.cfg.leeway,
                            options={"require": ["exp", "iss", "aud", "sub"]})
        # scope는 여기서 막지 않는다. SDK가 required_scopes로 403 insufficient_scope를 돌려준다(MCP 표준 응답)
        return claims

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = self.decode(token)
        except (jwt.PyJWTError, StopIteration) as e:
            log.info("MCP 토큰 거절: %s", type(e).__name__)   # 토큰 내용은 남기지 않는다
            return None
        return AccessToken(token=token, client_id=str(claims.get("azp") or claims.get("client_id") or "unknown"),
                           scopes=_scopes(claims), expires_at=claims.get("exp"), subject=str(claims["sub"]),
                           resource=self.cfg.audience, claims=claims)


class UserDirectory:
    """토큰 이메일 → CellSure 활성 사용자 ID. BE /users를 조회 권한이 있는 계정으로 읽어 잠시 캐시한다."""

    def __init__(self, lookup_user_id, api_factory=CellSureApi, ttl=300, min_refresh=30, clock=time.monotonic):
        self.lookup_user_id, self.api_factory, self.ttl, self.clock = lookup_user_id, api_factory, ttl, clock
        self.min_refresh = min_refresh
        self._by_email, self._loaded_at = {}, None

    def _refresh(self):
        # BE /users(API-AUTH-04)는 항목마다 {"user": {...}, "memberships": [...]}다. page_size를 빼면 전체가 온다
        users = [item["user"] for item in self.api_factory(self.lookup_user_id).get("/users")]
        self._by_email = {u["app_user_email"].strip().lower(): u for u in users if u.get("app_user_email")}
        self._loaded_at = self.clock()

    def resolve(self, email):
        if not email:
            return None
        key = email.strip().lower()
        age = None if self._loaded_at is None else self.clock() - self._loaded_at
        # 새로 등록된 사람은 캐시에 없을 수 있어 다시 읽는다. 모르는 토큰이 몰려도 BE를 두드리지 않게 간격을 둔다
        if age is None or age > self.ttl or (key not in self._by_email and age > self.min_refresh):
            self._refresh()
        user = self._by_email.get(key)
        return str(user["app_user_id"]) if user and user.get("app_user_active") else None


@dataclass
class IntranetAuth:
    cfg: OidcConfig
    directory: UserDirectory
    verifier: JwtVerifier = field(init=False)

    def __post_init__(self):
        self.verifier = JwtVerifier(self.cfg)

    def settings(self):
        return AuthSettings(issuer_url=self.cfg.issuer, resource_server_url=self.cfg.audience,
                            required_scopes=[self.cfg.required_scope],
                            validate_token_resource=False)   # 대상(aud)은 JwtVerifier가 직접 검사한다

    def user_of(self, token: AccessToken):
        return self.directory.resolve((token.claims or {}).get(self.cfg.email_claim))


def enable(server, auth: IntranetAuth):
    """이미 도구가 등록된 MCP 서버에 사내 인증을 켠다. SDK는 생성자에서만 받으므로 실행 전에 같은 자리를 채운다."""
    server.settings.auth = auth.settings()
    server._token_verifier = auth.verifier


def check_bind(host, auth_mode):
    """개발 모드(헤더를 믿음)로 루프백 밖에 열면 누구나 아무 사용자가 된다. 시작하지 않는다."""
    if auth_mode != "oidc" and host not in LOOPBACK:
        raise SystemExit(f"개발 모드로는 {host}에 열 수 없습니다. 사내망에 열려면 AX_MCP_AUTH=oidc로 실행하세요.")


def audit(user_id, client, tool, outcome, seconds, path=None):
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "user_id": user_id,
             "client": client, "tool": tool, "outcome": outcome, "seconds": round(seconds, 3)}
    path = path or AUDIT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    audit_sink.record("mcp", entry)

