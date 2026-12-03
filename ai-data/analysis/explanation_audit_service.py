"""CELL-227 B안: BE 전용 월간 분석 HTTP 입구(`POST /explanation-audits`, `POST /monthly-causes`).

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `reconcile/`·`audit/`·`openai`·`chromadb`를 직접 import하지 않고
  `explanation_audits.build_explanation_audits`와 `monthly_causes.build_monthly_causes`만 호출한다.
- 기본 바인딩은 루프백(`127.0.0.1:8088`)이며, 클러스터 배포에서만 환경변수로 주소를 연다.
- 모든 요청은 `user_id` 대리 권한으로 BE를 조회해 `/me`가 활성 `PLANNER`인지 확인한 뒤 처리한다.
- LLM 클라이언트는 요청마다 새로 생성하며(전역 공유 금지), 로그·오류 응답에 소명 원문·금액·비밀값을 남기지 않는다.
- 동시에 처리하는 요청 수를 제한한다(기본 2). 가득 차면 대기시키지 않고 즉시 503(`*_BUSY`)이다.

BE 데이터 로드(원천·제외 사유)는 `explanation_audit_inputs.py`가 맡는다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import re
import threading
import time
from typing import Any

from analysis_result_cache import NullResultCache, ResultStore, cache_from_env, fingerprint
from contracts import YEAR_MONTH_PATTERN, ApprovalStatus, ExplanationDoc
from explanation_audit_inputs import (
    SHEET_TYPES,
    AuditInputs,
    BeApiClient,
    CycleNotFound,
    MonthMismatch,
    load_audit_inputs,
    load_audit_inputs_with_stats,
    load_monthly_cause_inputs_with_stats,
    map_be_approval_status,
)
from explanation_audits import build_explanation_audits
from llm_client import DEFAULT_LLM_MODEL, LLMClient
from monthly_causes import build_monthly_causes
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
# 경로별 동시 실행 슬롯: 소명 검증은 한 번에 LLM 호출이 약 2N회라 Gateway rpm(120)을 아끼려고 1건만 돌린다.
DEFAULT_AUDIT_SLOTS: int = 1
DEFAULT_MONTHLY_SLOTS: int = 2
DEFAULT_AUDIT_WORKERS: int = 4  # 소명 검증 한 건 안에서 소명을 병렬로 검증하는 작업자 수(서비스 기동 때만 적용)
# 병렬 검증에서 소명 1건용 독립 클라이언트의 호출 상한(첫 호출 + 재시도 2 + 여유 1 / 결함 판정은 여유 없이)
PER_DOC_PRIMARY_CALLS: int = 4
PER_DOC_DEFECT_CALLS: int = 3
# 운영 모델(ax-default)은 단가표 미등록으로 비용 상한이 0 추정될 수 있어 요청당 대상 소명 절대 상한을 둔다.
DEFAULT_MAX_TARGET_DOCS: int = 30
MAX_BODY_BYTES: int = 512
SOCKET_TIMEOUT_SECONDS: int = 10
AUDIT_PATH: str = "/explanation-audits"
MONTHLY_CAUSES_PATH: str = "/monthly-causes"

ENV_HOST: str = "CELLSURE_EXPLANATION_AUDIT_HOST"
ENV_PORT: str = "CELLSURE_EXPLANATION_AUDIT_PORT"
ENV_USE_EMBEDDINGS: str = "CELLSURE_EXPLANATION_AUDIT_USE_EMBEDDINGS"
ENV_MAX_CONCURRENT: str = "CELLSURE_EXPLANATION_AUDIT_MAX_CONCURRENT"
ENV_AUDIT_SLOTS: str = "CELLSURE_EXPLANATION_AUDIT_SLOTS_AUDIT"
ENV_MONTHLY_SLOTS: str = "CELLSURE_EXPLANATION_AUDIT_SLOTS_MONTHLY"
ENV_AUDIT_WORKERS: str = "CELLSURE_EXPLANATION_AUDIT_WORKERS"
ENV_MAX_TARGET_DOCS: str = "CELLSURE_EXPLANATION_AUDIT_MAX_DOCS"
ENV_DEFECT_MODEL: str = "CELLSURE_EXPLANATION_AUDIT_DEFECT_MODEL"

_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)


class _Forbidden(Exception):
    """`/me`가 활성 PLANNER가 아님(403)."""


class _Busy(Exception):
    """동시 실행 슬롯이 모두 사용 중(503)."""


class _TooManyDocs(Exception):
    """검증 대상 소명 수가 절대 상한을 초과(503, LLM 호출 0회)."""

    def __init__(self, count: int, limit: int) -> None:
        super().__init__("대상 소명 수 상한 초과")
        self.count = count
        self.limit = limit


def _default_api_factory(user_id: str) -> BeApiClient:
    from cellsure_ax.cellsure_api import CellSureApi
    return CellSureApi(user_id)


def resolve_llm_model(env: Mapping[str, str]) -> str | None:
    """주 LLM 모델명을 환경변수에서 읽는다(OPENAI_LLM_MODEL → AX_MODEL 순, 미설정 시 None)."""
    for key in ("OPENAI_LLM_MODEL", "AX_MODEL"):
        value = str(env.get(key, "")).strip()
        if value:
            return value
    return None


def resolve_defect_model(env: Mapping[str, str]) -> str:
    """결함 판정 모델명을 결정한다(전용 환경변수 → 주 모델 → AX_MODEL → 기본 모델 순).

    `reconcile/defect_detector.py`의 고정 `gpt-4o-mini`가 운영 AI Gateway(`ax-default` 별칭 전용)에서
    `400 model_not_allowed`로 거절되는 문제를 막기 위해 항상 명시적 모델명을 전달한다.
    """
    explicit = str(env.get(ENV_DEFECT_MODEL, "")).strip()
    if explicit:
        return explicit
    return resolve_llm_model(env) or DEFAULT_LLM_MODEL


def _default_llm_client_factory(max_calls: int) -> LLMClient:
    return LLMClient(max_calls=max_calls, llm_model=resolve_llm_model(os.environ))


def _default_defect_llm_client_factory(max_calls: int) -> LLMClient:
    return LLMClient(
        max_calls=max_calls,
        llm_model=resolve_defect_model(os.environ),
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


def _positive_env(env: Mapping[str, str], name: str, default: int) -> int:
    value = int(env.get(name) or default)
    if value < 1:
        raise ValueError(f"{name}는 1 이상이어야 합니다: {value}")
    return value


def _slot_count(env: Mapping[str, str], name: str, default: int) -> int:
    """전용 env → 레거시 `ENV_MAX_CONCURRENT` → 기본값 순으로 슬롯 수를 정한다."""
    return _positive_env(env, name, _positive_env(env, ENV_MAX_CONCURRENT, default))


def audit_slot_count(env: Mapping[str, str]) -> int:
    """`/explanation-audits` 동시 실행 수(기본 1)."""
    return _slot_count(env, ENV_AUDIT_SLOTS, DEFAULT_AUDIT_SLOTS)


def monthly_slot_count(env: Mapping[str, str]) -> int:
    """`/monthly-causes` 동시 실행 수(기본 2)."""
    return _slot_count(env, ENV_MONTHLY_SLOTS, DEFAULT_MONTHLY_SLOTS)


def audit_workers(env: Mapping[str, str]) -> int:
    """소명 검증 한 건 안의 병렬 작업자 수(기본 4, 1이면 직렬)."""
    return _positive_env(env, ENV_AUDIT_WORKERS, DEFAULT_AUDIT_WORKERS)


def max_target_docs(env: Mapping[str, str]) -> int:
    """요청 1건당 허용할 최대 대상 소명 수(기본 30). 1 이상이어야 한다."""
    value = int(env.get(ENV_MAX_TARGET_DOCS) or DEFAULT_MAX_TARGET_DOCS)
    if value < 1:
        raise ValueError(f"{ENV_MAX_TARGET_DOCS}는 1 이상이어야 합니다: {value}")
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


@dataclass(frozen=True)
class _ServiceConfig:
    api_factory: Callable[[str], BeApiClient]
    primary_factory: Callable[[int], LLMClient]
    defect_factory: Callable[[int], LLMClient]
    use_embeddings: bool
    audit_slots: threading.BoundedSemaphore
    monthly_slots: threading.BoundedSemaphore
    audit_workers: int
    max_docs: int
    defect_model: str
    cache: ResultStore
    llm_model: str | None


def _compute_audit(
    loaded: AuditInputs,
    *,
    year_month: str,
    target_count: int,
    config: _ServiceConfig,
) -> dict[str, Any]:
    """로드한 입력으로 새 LLM 클라이언트를 만들어 소명을 검증하고 JSON 응답 객체를 만든다."""
    primary_calls, defect_calls = _call_budgets(target_count)
    parallel: dict[str, Any] = {}
    if config.audit_workers > 1:  # 소명마다 독립 LLMClient(공유 금지). 기본 1은 기존 직렬 그대로
        parallel = {
            "max_workers": config.audit_workers,
            "worker_llm_factory": lambda: config.primary_factory(PER_DOC_PRIMARY_CALLS),
            "worker_defect_llm_factory": lambda: config.defect_factory(PER_DOC_DEFECT_CALLS),
        }
    report = build_explanation_audits(
        loaded.monthly_pnl,
        loaded.explanations,
        config.primary_factory(primary_calls),  # 요청마다 새 LLMClient 생성(전역 공유 금지)
        year_month=year_month,
        include_unapproved=AUDIT_INCLUDE_UNAPPROVED,
        unapproved_reason=AUDIT_UNAPPROVED_REASON,
        exclude_rejected=AUDIT_EXCLUDE_REJECTED,
        use_embeddings=config.use_embeddings,
        enable_logic_defects=AUDIT_ENABLE_LOGIC_DEFECTS,
        defect_llm_client=config.defect_factory(defect_calls),
        defect_model=config.defect_model,
        confirm_over_threshold=AUDIT_CONFIRM_OVER_THRESHOLD,
        excluded_counts=loaded.excluded_counts,
        **parallel,
    )
    return report.model_dump(mode="json")


def _causes_call_budget(target_count: int, *, use_embeddings: bool) -> int:
    """월간 변동 원인 LLM 호출 상한(태깅 ceil(N/10) + 선택 임베딩 1 + 재시도 여유)."""
    batches = (target_count + 9) // 10
    embed_calls = 2 if use_embeddings and target_count > 0 else 0
    return max(1, batches * 2 + embed_calls + LLM_CALL_MARGIN)


def _count_monthly_docs(explanations: Sequence[ExplanationDoc], year_month: str) -> int:
    return sum(
        1 for doc in explanations
        if doc.metadata.year_month == year_month and doc.metadata.approval_status is not ApprovalStatus.REJECTED
    )


def _compute_monthly(
    loaded: AuditInputs,
    *,
    year_month: str,
    target_count: int,
    config: _ServiceConfig,
) -> dict[str, Any]:
    """로드한 입력으로 월간 변동 원인 응답을 만든다."""
    budget = _causes_call_budget(target_count, use_embeddings=config.use_embeddings)
    report = build_monthly_causes(
        loaded.monthly_pnl,
        loaded.explanations,
        config.primary_factory(budget),  # 요청마다 새 LLMClient 생성(전역 공유 금지)
        year_month=year_month,
        use_embeddings=config.use_embeddings,
    )
    # 영업이익이 어떤 입력(승인 집계·승인 전 제출본 갭)으로 계산됐는지 알려 부분합을 화면이 구분하게 한다.
    coverage = {**loaded.cell_sources, "excluded_counts": loaded.excluded_counts}
    return {**report.model_dump(mode="json"), "input_coverage": coverage}


@dataclass(frozen=True)
class _RouteSpec:
    path: str
    slots_attr: str
    label: str
    busy_code: str
    too_many_code: str
    unavailable_code: str
    loader: Callable[..., AuditInputs]
    count_docs: Callable[[Sequence[ExplanationDoc], str], int]
    compute: Callable[..., dict[str, Any]]
    count_field: Callable[[Mapping[str, Any]], tuple[str, int]]


_POST_ROUTES: dict[str, _RouteSpec] = {
    AUDIT_PATH: _RouteSpec(
        path=AUDIT_PATH,
        slots_attr="audit_slots",
        label="소명 검증",
        busy_code="EXPLANATION_AUDIT_BUSY",
        too_many_code="EXPLANATION_AUDIT_TOO_MANY_DOCS",
        unavailable_code="EXPLANATION_AUDIT_UNAVAILABLE",
        loader=load_audit_inputs_with_stats,
        count_docs=_count_target_docs,
        compute=_compute_audit,
        count_field=lambda data: ("items", int(data["total_count"])),
    ),
    MONTHLY_CAUSES_PATH: _RouteSpec(
        path=MONTHLY_CAUSES_PATH,
        slots_attr="monthly_slots",
        label="월간 변동 원인",
        busy_code="MONTHLY_CAUSES_BUSY",
        too_many_code="MONTHLY_CAUSES_TOO_MANY_DOCS",
        unavailable_code="MONTHLY_CAUSES_UNAVAILABLE",
        loader=load_monthly_cause_inputs_with_stats,
        count_docs=_count_monthly_docs,
        compute=_compute_monthly,
        count_field=lambda data: ("causes", len(data["causes"])),
    ),
}


def _cache_key(spec: _RouteSpec, year_month: str, loaded: AuditInputs, config: _ServiceConfig) -> str:
    """입력 지문 키. 응답은 입력·모델·옵션의 함수이므로 사용자 ID는 넣지 않는다(입력은 요청자 권한으로 읽었다)."""
    options = {
        "use_embeddings": config.use_embeddings, "llm_model": config.llm_model, "defect_model": config.defect_model,
        "include_unapproved": AUDIT_INCLUDE_UNAPPROVED, "exclude_rejected": AUDIT_EXCLUDE_REJECTED,
        "logic_defects": AUDIT_ENABLE_LOGIC_DEFECTS,
    }
    return fingerprint(spec.path, year_month, loaded, options)


class _AuditHandler(BaseHTTPRequestHandler):
    timeout = SOCKET_TIMEOUT_SECONDS  # 본문을 보내지 않고 매달리는 연결이 스레드를 잡지 않게 한다
    config: _ServiceConfig

    def do_GET(self) -> None:
        if self.path in {"/healthz", "/readyz"}:
            self._respond(200, {"status": "ok"})
            return
        self._respond(404, {"error": "NOT_FOUND"})

    def do_POST(self) -> None:
        spec = _POST_ROUTES.get(self.path)
        if spec is None:
            self._respond(404, {"error": "NOT_FOUND"})
            return
        try:
            user_id, cycle_id, year_month = _parse_request_payload(self._read_body())
        except (ValueError, KeyError, TypeError):
            self._respond(400, {"error": "INVALID_REQUEST"})
            return
        self._handle_route_post(spec, user_id, cycle_id, year_month)

    def _handle_route_post(self, spec: _RouteSpec, user_id: str, cycle_id: str, year_month: str) -> None:
        started = time.monotonic()
        try:
            data = self._execute(spec, user_id, cycle_id, year_month)
        except _Forbidden:
            self._respond(403, {"error": "FORBIDDEN"})
        except CycleNotFound:
            self._respond(404, {"error": "NOT_FOUND"})
        except MonthMismatch:
            self._respond(400, {"error": "INVALID_REQUEST"})
        except _Busy:
            logger.warning("%s 동시 실행 한도 초과: cycle_id=%s year_month=%s", spec.label, cycle_id, year_month)
            self._respond(503, {"error": spec.busy_code})
        except _TooManyDocs as exc:
            logger.warning(
                "%s 대상 건수 상한 초과: cycle_id=%s year_month=%s count=%d limit=%d",
                spec.label, cycle_id, year_month, exc.count, exc.limit,
            )
            self._respond(503, {"error": spec.too_many_code})
        except Exception as exc:  # noqa: BLE001 - 어떤 실패든 구조화된 응답을 돌려주고 원문 없이 타입만 남긴다
            self._respond_failure(spec, exc, cycle_id, year_month)
        else:
            metric, count = spec.count_field(data)
            logger.info(
                "%s 완료: cycle_id=%s year_month=%s %s=%d elapsed=%.1fs",
                spec.label, cycle_id, year_month, metric, count, time.monotonic() - started,
            )
            self._respond(200, data)

    def _read_body(self) -> bytes:
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_BODY_BYTES:
            raise ValueError("invalid body size")
        return self.rfile.read(size)

    def _execute(self, spec: _RouteSpec, user_id: str, cycle_id: str, year_month: str) -> dict[str, Any]:
        config = self.config
        api = config.api_factory(user_id)
        identity = api.get("/me")["user"]
        if identity.get("app_user_role") != "PLANNER" or not identity.get("app_user_active"):
            raise _Forbidden
        loaded = spec.loader(api, cycle_id=cycle_id, year_month=year_month)
        target_count = spec.count_docs(loaded.explanations, year_month)
        if target_count > config.max_docs:
            raise _TooManyDocs(target_count, config.max_docs)
        key = _cache_key(spec, year_month, loaded, config)
        cached = config.cache.get(key)
        if cached is not None:
            logger.info("%s 캐시 적중: cycle_id=%s year_month=%s", spec.label, cycle_id, year_month)
            return json.loads(cached)
        slots: threading.BoundedSemaphore = getattr(config, spec.slots_attr)
        if not slots.acquire(blocking=False):
            raise _Busy
        try:
            data = spec.compute(loaded, year_month=year_month, target_count=target_count, config=config)
            config.cache.put(key, json.dumps(data, ensure_ascii=False).encode("utf-8"))
            return data
        finally:
            slots.release()

    def _respond_failure(self, spec: _RouteSpec, exc: Exception, cycle_id: str, year_month: str) -> None:
        if getattr(exc, "status", None) in (401, 403):  # BE가 위임한 사용자를 거부했다
            logger.warning("BE가 위임 사용자를 거부했습니다: cycle_id=%s", cycle_id)
            self._respond(403, {"error": "FORBIDDEN"})
            return
        logger.warning(
            "%s 처리 실패(%s): cycle_id=%s year_month=%s", spec.label, type(exc).__name__, cycle_id, year_month,
        )
        self._respond(503, {"error": spec.unavailable_code})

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


def create_handler(
    *,
    api_factory: Callable[[str], BeApiClient] = _default_api_factory,
    llm_client_factory: Callable[[int], LLMClient] | None = None,
    defect_llm_client_factory: Callable[[int], LLMClient] | None = None,
    use_embeddings: bool | None = None,
    max_concurrent: int | None = None,
    max_docs: int | None = None,
    defect_model: str | None = None,
    cache: ResultStore | None = None,
    audit_workers: int | None = None,
) -> type[BaseHTTPRequestHandler]:
    slot_env = os.environ if max_concurrent is None else {ENV_MAX_CONCURRENT: str(max_concurrent)}
    docs_env = os.environ if max_docs is None else {ENV_MAX_TARGET_DOCS: str(max_docs)}
    service_config = _ServiceConfig(
        api_factory=api_factory,
        primary_factory=llm_client_factory or _default_llm_client_factory,
        defect_factory=defect_llm_client_factory or _default_defect_llm_client_factory,
        use_embeddings=parse_use_embeddings(os.environ) if use_embeddings is None else use_embeddings,
        audit_slots=threading.BoundedSemaphore(audit_slot_count(slot_env)),
        monthly_slots=threading.BoundedSemaphore(monthly_slot_count(slot_env)),
        audit_workers=1 if audit_workers is None else audit_workers,
        max_docs=max_target_docs(docs_env),
        defect_model=resolve_defect_model(os.environ) if defect_model is None else defect_model,
        cache=NullResultCache() if cache is None else cache,
        llm_model=resolve_llm_model(os.environ),
    )
    return type("Handler", (_AuditHandler,), {"config": service_config})


def create_server(
    address: tuple[str, int] | None = None,
    *,
    api_factory: Callable[[str], BeApiClient] = _default_api_factory,
    llm_client_factory: Callable[[int], LLMClient] | None = None,
    defect_llm_client_factory: Callable[[int], LLMClient] | None = None,
    use_embeddings: bool | None = None,
    max_concurrent: int | None = None,
    max_docs: int | None = None,
    defect_model: str | None = None,
    cache: ResultStore | None = None,
    audit_workers: int | None = None,
) -> ThreadingHTTPServer:
    resolved_address = bind_address(os.environ) if address is None else address
    handler = create_handler(
        api_factory=api_factory,
        llm_client_factory=llm_client_factory,
        defect_llm_client_factory=defect_llm_client_factory,
        use_embeddings=use_embeddings,
        max_concurrent=max_concurrent,
        max_docs=max_docs,
        defect_model=defect_model,
        cache=cache,
        audit_workers=audit_workers,
    )
    return ThreadingHTTPServer(resolved_address, handler)


def main() -> None:
    import cellsure_ax.cellsure_api  # noqa: F401 - 실행 의존성이 없으면 요청 때가 아니라 시작할 때 실패시킨다
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    workers = audit_workers(os.environ)
    with create_server(cache=cache_from_env(os.environ), audit_workers=workers) as server:
        server.serve_forever()


__all__ = [
    "AUDIT_CONFIRM_OVER_THRESHOLD",
    "AUDIT_ENABLE_LOGIC_DEFECTS",
    "AUDIT_EXCLUDE_REJECTED",
    "AUDIT_INCLUDE_UNAPPROVED",
    "AUDIT_PATH",
    "AUDIT_UNAPPROVED_REASON",
    "DEFECT_LLM_MAX_TOKENS",
    "DEFECT_LLM_TIMEOUT_SECONDS",
    "DEFAULT_HOST",
    "DEFAULT_MAX_CONCURRENT",
    "DEFAULT_MAX_TARGET_DOCS",
    "DEFAULT_PORT",
    "ENV_DEFECT_MODEL",
    "ENV_HOST",
    "ENV_MAX_CONCURRENT",
    "ENV_MAX_TARGET_DOCS",
    "ENV_PORT",
    "ENV_USE_EMBEDDINGS",
    "LLM_CALL_MARGIN",
    "MONTHLY_CAUSES_PATH",
    "SHEET_TYPES",
    "SOCKET_TIMEOUT_SECONDS",
    "AuditInputs",
    "CycleNotFound",
    "MonthMismatch",
    "bind_address",
    "create_handler",
    "create_server",
    "load_audit_inputs",
    "load_audit_inputs_with_stats",
    "load_monthly_cause_inputs_with_stats",
    "main",
    "map_be_approval_status",
    "max_concurrent_audits",
    "max_target_docs",
    "parse_use_embeddings",
    "resolve_defect_model",
    "resolve_llm_model",
]


if __name__ == "__main__":
    main()
