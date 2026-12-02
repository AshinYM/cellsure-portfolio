"""CELL-227 B안: BE 전용 월간 소명 검증(R') HTTP 입구 (`POST /explanation-audits`).

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `reconcile/`·`audit/`·`openai`·`chromadb`를 직접 import하지 않고 `explanation_audits.build_explanation_audits`만 호출한다.
- 기본 바인딩은 루프백(`127.0.0.1:8088`)이며, 클러스터 배포에서만 환경변수로 주소를 연다.
- 모든 요청은 `user_id` 대리 권한으로 BE를 조회해 `/me`가 활성 `PLANNER`인지 확인한 뒤 처리한다.
- LLM 클라이언트는 요청마다 새로 생성하며(전역 공유 금지), 로그·오류 응답에 소명 원문·금액·비밀값을 남기지 않는다.
- 동시에 처리하는 요청 수를 제한한다(기본 2). 가득 차면 대기시키지 않고 즉시 503(`EXPLANATION_AUDIT_BUSY`)이다.

BE 데이터 로드(원천·제외 사유)는 `explanation_audit_inputs.py`가 맡는다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import re
import threading
import time
from typing import Any

from contracts import YEAR_MONTH_PATTERN, ApprovalStatus, ExplanationDoc
from explanation_audit_inputs import (
    SHEET_TYPES,
    BeApiClient,
    CycleNotFound,
    MonthMismatch,
    load_audit_inputs,
    map_be_approval_status,
)
from explanation_audits import build_explanation_audits
from llm_client import LLMClient
from vector_store import UnapprovedReason

logger = logging.getLogger(__name__)

# ---------- 입구 정책 상수 (요청 파라미터로 열지 않고 한 곳에서 관리) ----------

AUDIT_INCLUDE_UNAPPROVED: bool = True
AUDIT_UNAPPROVED_REASON: UnapprovedReason = "EXPLANATION_VERIFICATION"
AUDIT_EXCLUDE_REJECTED: bool = True
# 서버 입구가 요청마다 `max_calls`로 한도를 정하므로 실호출 10회 초과 사전 확인(AGENTS.md 2장)을 이 값으로 대신한다.
# 운영 적용 전에 사람(담당 B·PM)의 승인을 PR 본문에 남겨야 한다.
AUDIT_CONFIRM_OVER_THRESHOLD: bool = True
AUDIT_ENABLE_LOGIC_DEFECTS: bool = True

# 건당 재시도 1회 여유 외에 더하는 고정 호출 여유(재시도 최대 2회/건, 임베딩 재시도 포함)
LLM_CALL_MARGIN: int = 10
DEFECT_LLM_MAX_TOKENS: int = 256
DEFECT_LLM_TIMEOUT_SECONDS: int = 15

DEFAULT_HOST: str = "127.0.0.1"
DEFAULT_PORT: int = 8088
DEFAULT_MAX_CONCURRENT: int = 2
MAX_BODY_BYTES: int = 512
SOCKET_TIMEOUT_SECONDS: int = 10
AUDIT_PATH: str = "/explanation-audits"

ENV_HOST: str = "CELLSURE_EXPLANATION_AUDIT_HOST"
ENV_PORT: str = "CELLSURE_EXPLANATION_AUDIT_PORT"
ENV_USE_EMBEDDINGS: str = "CELLSURE_EXPLANATION_AUDIT_USE_EMBEDDINGS"
ENV_MAX_CONCURRENT: str = "CELLSURE_EXPLANATION_AUDIT_MAX_CONCURRENT"

_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)


class _Forbidden(Exception):
    """`/me`가 활성 PLANNER가 아님(403)."""


class _Busy(Exception):
    """동시 실행 슬롯이 모두 사용 중(503)."""


def _default_api_factory(user_id: str) -> BeApiClient:
    from cellsure_ax.cellsure_api import CellSureApi
    return CellSureApi(user_id)


def _default_llm_client_factory(max_calls: int) -> LLMClient:
    return LLMClient(max_calls=max_calls)


def _default_defect_llm_client_factory(max_calls: int) -> LLMClient:
    return LLMClient(
        max_calls=max_calls,
        max_tokens=DEFECT_LLM_MAX_TOKENS,
        timeout_seconds=DEFECT_LLM_TIMEOUT_SECONDS,
    )


def parse_use_embeddings(env: Mapping[str, str]) -> bool:
    """환경변수에서 임베딩 사용 여부를 읽는다(기본 False — Gateway `/v1/embeddings` 오픈 전 폴백)."""
    raw = str(env.get(ENV_USE_EMBEDDINGS, "")).strip().lower()
    return raw in {"1", "true", "yes"}


def max_concurrent_audits(env: Mapping[str, str]) -> int:
    """동시에 처리할 검증 요청 수(기본 2). 1 이상이어야 한다."""
    value = int(env.get(ENV_MAX_CONCURRENT) or DEFAULT_MAX_CONCURRENT)
    if value < 1:
        raise ValueError(f"{ENV_MAX_CONCURRENT}는 1 이상이어야 합니다: {value}")
    return value


def bind_address(env: Mapping[str, str]) -> tuple[str, int]:
    """기본은 루프백. 클러스터 배포에서만 환경변수로 주소를 연다."""
    host = env.get(ENV_HOST) or DEFAULT_HOST
    return host, int(env.get(ENV_PORT) or DEFAULT_PORT)


def _count_target_docs(explanations: Sequence[ExplanationDoc], year_month: str) -> int:
    allowed = {ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED}
    if not AUDIT_EXCLUDE_REJECTED:
        allowed.add(ApprovalStatus.REJECTED)
    return sum(
        1 for doc in explanations
        if doc.metadata.year_month == year_month and doc.metadata.approval_status in allowed
    )


def _call_budgets(target_count: int) -> tuple[int, int]:
    """(주 클라이언트, 결함 판정 클라이언트) 호출 상한. 소명 N건이면 라벨링 N + 임베딩 1, 결함 판정 N이 예상 호출이다.

    둘 다 건당 재시도 1회(N)와 고정 여유(`LLM_CALL_MARGIN`)를 더한다.
    """
    headroom = target_count + LLM_CALL_MARGIN
    return target_count + 1 + headroom, max(1, target_count + headroom)


def _parse_request_payload(raw_body: bytes) -> tuple[str, str, str]:
    payload = json.loads(raw_body)
    if not isinstance(payload, dict):
        raise ValueError("요청 본문은 JSON 객체여야 합니다.")
    user_id = payload["user_id"]
    cycle_id = payload["cycle_id"]
    year_month = payload["year_month"]
    if not all(isinstance(v, str) for v in (user_id, cycle_id, year_month)):
        raise ValueError("모든 필드는 문자열이어야 합니다.")
    if not (user_id.isascii() and user_id.isdecimal() and cycle_id.isascii() and cycle_id.isdecimal()):
        raise ValueError("user_id와 cycle_id는 숫자 문자열이어야 합니다.")
    if not _YEAR_MONTH_RE.fullmatch(year_month):
        raise ValueError("year_month는 YYYY-MM 형식이어야 합니다.")
    return user_id, cycle_id, year_month


def _run_audit(
    api: BeApiClient,
    *,
    cycle_id: str,
    year_month: str,
    primary_factory: Callable[[int], LLMClient],
    defect_factory: Callable[[int], LLMClient],
    use_embeddings: bool,
) -> dict[str, Any]:
    """BE에서 입력을 읽고, 소명 건수에 맞춘 새 LLM 클라이언트로 검증해 JSON 응답 객체를 만든다."""
    monthly_pnl, explanations = load_audit_inputs(api, cycle_id=cycle_id, year_month=year_month)
    primary_calls, defect_calls = _call_budgets(_count_target_docs(explanations, year_month))
    report = build_explanation_audits(
        monthly_pnl,
        explanations,
        primary_factory(primary_calls),  # 요청마다 새 LLMClient 생성(전역 공유 금지)
        year_month=year_month,
        include_unapproved=AUDIT_INCLUDE_UNAPPROVED,
        unapproved_reason=AUDIT_UNAPPROVED_REASON,
        exclude_rejected=AUDIT_EXCLUDE_REJECTED,
        use_embeddings=use_embeddings,
        enable_logic_defects=AUDIT_ENABLE_LOGIC_DEFECTS,
        defect_llm_client=defect_factory(defect_calls),
        confirm_over_threshold=AUDIT_CONFIRM_OVER_THRESHOLD,
    )
    return report.model_dump(mode="json")


def create_handler(
    *,
    api_factory: Callable[[str], BeApiClient] = _default_api_factory,
    llm_client_factory: Callable[[int], LLMClient] | None = None,
    defect_llm_client_factory: Callable[[int], LLMClient] | None = None,
    use_embeddings: bool | None = None,
    max_concurrent: int | None = None,
) -> type[BaseHTTPRequestHandler]:
    primary_factory = llm_client_factory or _default_llm_client_factory
    defect_factory = defect_llm_client_factory or _default_defect_llm_client_factory
    resolved_use_embeddings = parse_use_embeddings(os.environ) if use_embeddings is None else use_embeddings
    slot_env = os.environ if max_concurrent is None else {ENV_MAX_CONCURRENT: str(max_concurrent)}
    slots = threading.BoundedSemaphore(max_concurrent_audits(slot_env))

    class Handler(BaseHTTPRequestHandler):
        timeout = SOCKET_TIMEOUT_SECONDS  # 본문을 보내지 않고 매달리는 연결이 스레드를 잡지 않게 한다

        def do_GET(self) -> None:
            if self.path in {"/healthz", "/readyz"}:
                self._respond(200, {"status": "ok"})
                return
            self._respond(404, {"error": "NOT_FOUND"})

        def do_POST(self) -> None:
            if self.path != AUDIT_PATH:
                self._respond(404, {"error": "NOT_FOUND"})
                return
            try:
                user_id, cycle_id, year_month = _parse_request_payload(self._read_body())
            except (ValueError, KeyError, TypeError):
                self._respond(400, {"error": "INVALID_REQUEST"})
                return

            started = time.monotonic()
            try:
                data = self._audit(user_id, cycle_id, year_month)
            except _Forbidden:
                self._respond(403, {"error": "FORBIDDEN"})
            except CycleNotFound:
                self._respond(404, {"error": "NOT_FOUND"})
            except MonthMismatch:
                self._respond(400, {"error": "INVALID_REQUEST"})
            except _Busy:
                logger.warning("소명 검증 동시 실행 한도 초과: cycle_id=%s year_month=%s", cycle_id, year_month)
                self._respond(503, {"error": "EXPLANATION_AUDIT_BUSY"})
            except Exception as exc:  # noqa: BLE001 - 어떤 실패든 구조화된 응답을 돌려주고 원문 없이 타입만 남긴다
                self._respond_failure(exc, cycle_id, year_month)
            else:
                logger.info(
                    "소명 검증 완료: cycle_id=%s year_month=%s items=%d elapsed=%.1fs",
                    cycle_id, year_month, data["total_count"], time.monotonic() - started,
                )
                self._respond(200, data)

        def _read_body(self) -> bytes:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY_BYTES:
                raise ValueError("invalid body size")
            return self.rfile.read(size)

        def _audit(self, user_id: str, cycle_id: str, year_month: str) -> dict[str, Any]:
            api = api_factory(user_id)
            identity = api.get("/me")["user"]
            if identity.get("app_user_role") != "PLANNER" or not identity.get("app_user_active"):
                raise _Forbidden
            if not slots.acquire(blocking=False):
                raise _Busy
            try:
                return _run_audit(
                    api, cycle_id=cycle_id, year_month=year_month, primary_factory=primary_factory,
                    defect_factory=defect_factory, use_embeddings=resolved_use_embeddings,
                )
            finally:
                slots.release()

        def _respond_failure(self, exc: Exception, cycle_id: str, year_month: str) -> None:
            if getattr(exc, "status", None) in (401, 403):  # BE가 위임한 사용자를 거부했다
                logger.warning("BE가 위임 사용자를 거부했습니다: cycle_id=%s", cycle_id)
                self._respond(403, {"error": "FORBIDDEN"})
                return
            logger.warning(
                "소명 검증 처리 실패(%s): cycle_id=%s year_month=%s", type(exc).__name__, cycle_id, year_month,
            )
            self._respond(503, {"error": "EXPLANATION_AUDIT_UNAVAILABLE"})

        def _respond(self, status: int, data: Mapping[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            # 기본 stderr access log 억제(민감 경로/헤더 노출 방지). 처리 결과는 위 logger로 남긴다.
            return

    return Handler


def create_server(
    address: tuple[str, int] | None = None,
    *,
    api_factory: Callable[[str], BeApiClient] = _default_api_factory,
    llm_client_factory: Callable[[int], LLMClient] | None = None,
    defect_llm_client_factory: Callable[[int], LLMClient] | None = None,
    use_embeddings: bool | None = None,
    max_concurrent: int | None = None,
) -> ThreadingHTTPServer:
    resolved_address = bind_address(os.environ) if address is None else address
    handler = create_handler(
        api_factory=api_factory,
        llm_client_factory=llm_client_factory,
        defect_llm_client_factory=defect_llm_client_factory,
        use_embeddings=use_embeddings,
        max_concurrent=max_concurrent,
    )
    return ThreadingHTTPServer(resolved_address, handler)


def main() -> None:
    import cellsure_ax.cellsure_api  # noqa: F401 - 실행 의존성이 없으면 요청 때가 아니라 시작할 때 실패시킨다
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with create_server() as server:
        server.serve_forever()


__all__ = [
    "AUDIT_CONFIRM_OVER_THRESHOLD",
    "AUDIT_ENABLE_LOGIC_DEFECTS",
    "AUDIT_EXCLUDE_REJECTED",
    "AUDIT_INCLUDE_UNAPPROVED",
    "AUDIT_UNAPPROVED_REASON",
    "DEFECT_LLM_MAX_TOKENS",
    "DEFECT_LLM_TIMEOUT_SECONDS",
    "DEFAULT_HOST",
    "DEFAULT_MAX_CONCURRENT",
    "DEFAULT_PORT",
    "ENV_HOST",
    "ENV_MAX_CONCURRENT",
    "ENV_PORT",
    "ENV_USE_EMBEDDINGS",
    "LLM_CALL_MARGIN",
    "SHEET_TYPES",
    "SOCKET_TIMEOUT_SECONDS",
    "CycleNotFound",
    "MonthMismatch",
    "bind_address",
    "create_handler",
    "create_server",
    "load_audit_inputs",
    "main",
    "map_be_approval_status",
    "max_concurrent_audits",
    "parse_use_embeddings",
]


if __name__ == "__main__":
    main()
