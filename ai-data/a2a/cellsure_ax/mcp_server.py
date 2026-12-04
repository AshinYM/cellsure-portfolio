"""3장: CellSure MCP 서버. 2장의 조회 도구를 MCP 표준 도구로 노출한다.

2장과 달라진 점
- 도구 설명(JSON Schema)을 손으로 쓰지 않는다. 함수의 타입 힌트와 docstring에서 SDK가 만든다.
- 도구가 Agent 코드 밖(별도 프로세스)에 있다. 어떤 Agent·모델이든 MCP 클라이언트면 같은 도구를 쓴다.
- 누구 권한으로 부를지(사용자)를 요청마다 받는다.

사용자 식별
- 개발 모드(기본)
  - HTTP: 요청 헤더 X-CellSure-User → BE의 X-User-Id로 그대로 넘긴다. BE의 개발용 헤더와 같은 수준의 신뢰다.
  - stdio: 환경변수 CELLSURE_USER_ID (MCP Inspector·데스크톱 앱에서 띄울 때).
  - 루프백(127.0.0.1)에서만 열 수 있다.
- 사내 모드(AX_MCP_AUTH=oidc, 13장): 사내 IdP 토큰의 이메일 → CellSure 사용자. 헤더는 무시한다.
  도구 호출마다 감사 기록(var/mcp_audit.jsonl)을 남긴다. 자세한 내용은 intranet_auth.py.

실행
  python -m cellsure_ax.mcp_server              # streamable HTTP, http://127.0.0.1:8765/mcp
  python -m cellsure_ax.mcp_server --stdio      # stdio
  AX_MCP_AUTH=oidc AX_MCP_ISSUER=… AX_MCP_AUDIENCE=https://…/mcp AX_MCP_JWKS_URL=… AX_MCP_LOOKUP_USER_ID=… \
    python -m cellsure_ax.mcp_server --host 0.0.0.0   # 사내망
"""

import argparse
import contextlib
import contextvars
import functools
import os
import re
import time
from typing import Annotated, Literal

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import intranet_auth, obs, pending, tools
from .cellsure_api import BASE_URL, ApiError, CellSureApi
from .guardrails import ITEM_CUES, missing_gap_amounts, squash, wrong_gap_directions

USER_HEADER = "x-cellsure-user"
AGENT_HEADER = "x-cellsure-agent"
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
# 제안 도구는 확인 대기 행을 만들 뿐 CellSure 상태를 바꾸지 않는다. 그래서 destructive가 아니다.
PROPOSE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
MAX_REASON_CHARS = 2000  # FR-M3-11 · BE ReasonService
DocumentVersionId = Annotated[str, Field(pattern=tools.DOCUMENT_VERSION_ID_PATTERN,
                                        description="조회 또는 요청에서 확인한 숫자 버전 ID")]

server = MCPServer(
    name="cellsure",
    title="CellSure",
    instructions="CellSure 갭·소명 조회 도구. 금액 단위는 천원이며, 숫자는 도구 결과를 그대로 쓴다. "
                 "부른 사용자의 권한으로 조회되므로 볼 수 없는 원장은 FORBIDDEN이 된다.",
)


def _header(ctx: Context, name):
    return next((v for k, v in (ctx.headers or {}).items() if k.lower() == name), None)


# 사내 모드면 IntranetAuth, 개발 모드면 None. main()이 실행 전에 정한다(시험은 직접 바꾼다).
AUTH: intranet_auth.IntranetAuth | None = None
AUDIT = False


# 같은 프로세스에서 이 서버에 붙는 실행 요청 워커가 지금 대신하는 사람(PingPong F1). 네트워크로 열린 서버에는 쓰지 않는다
_ACTING_USER: contextvars.ContextVar[str | None] = contextvars.ContextVar("cellsure_acting_user", default=None)


@contextlib.contextmanager
def acting_as(user_id):
    """이 블록 안에서 도구를 부르면 user_id의 권한으로 BE를 부른다(개발 모드 서버, 프로세스 안 연결 전용).
    사내 모드(AUTH)에서는 무시된다. 토큰이 말하는 사람만 믿는 규칙은 그대로다."""
    token = _ACTING_USER.set(str(user_id))
    try:
        yield
    finally:
        _ACTING_USER.reset(token)


def _user_id(ctx: Context):
    if AUTH is None:
        return _header(ctx, USER_HEADER) or _ACTING_USER.get() or os.environ.get("CELLSURE_USER_ID")
    token = get_access_token()
    if token is None:
        raise ToolError("인증되지 않은 요청입니다.")
    try:
        user = AUTH.user_of(token)   # 헤더의 사용자는 보지 않는다. 토큰이 말하는 사람만 믿는다
    except ApiError:
        raise ToolError("사용자 확인 중 CellSure에 연결하지 못했습니다.")
    if user is None:
        raise ToolError("CellSure에 등록된 활성 사용자가 아닙니다.")
    return user


def _agent(ctx: Context):
    """제안을 만든 쪽. 사내 모드에서는 헤더가 아니라 토큰의 클라이언트(azp)다."""
    if AUTH is None:
        return _header(ctx, AGENT_HEADER) or "agent"
    token = get_access_token()
    return f"client:{token.client_id}" if token else "unknown"


def _api(ctx: Context) -> CellSureApi:
    user = _user_id(ctx)
    if not user:
        # ToolError만 메시지가 클라이언트에 전달된다. 다른 예외는 SDK가 내용을 숨긴다(내부 정보 유출 방지).
        raise ToolError(f"사용자를 알 수 없습니다. {USER_HEADER} 헤더나 CELLSURE_USER_ID를 주세요.")
    return CellSureApi(user)


def _tool(annotations):
    """server.tool + 감사 기록. 기록에는 누가·어느 클라이언트로·무슨 도구·결과만 남긴다(인자·결과 내용은 남기지 않음)."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            ctx = next((v for v in (*args, *kwargs.values()) if isinstance(v, Context)), None)
            # 호출한 Agent의 trace_id를 이어받는다(C9). BE 호출 헤더와 로그에 같은 ID가 남는다
            with obs.trace(obs.clean_trace_id(_header(ctx, "x-trace-id")) if ctx else None):
                return _audited(fn, ctx, args, kwargs)
        return server.tool(annotations=annotations)(wrapped)
    return deco


def _audited(fn, ctx, args, kwargs):
    if not AUDIT:
        return fn(*args, **kwargs)
    started, outcome, user = time.monotonic(), "ok", None
    try:
        user = _user_id(ctx)
        result = fn(*args, **kwargs)
        if isinstance(result, dict) and "error" in result:
            outcome = result["error"]
        return result
    except ToolError:
        outcome = "REFUSED"
        raise
    except Exception:
        outcome = "FAILED"
        raise
    finally:
        intranet_auth.audit(user, _agent(ctx), fn.__name__, outcome, time.monotonic() - started)


def _call(fn, ctx, **kwargs):
    # BE 오류(권한 등)는 예외로 던지지 않고 보통 결과로 돌려준다. 모델이 {"error": ...}를 읽고 사용자에게 설명한다.
    try:
        return fn(_api(ctx), **kwargs)
    except ApiError as e:
        return {"error": e.code, "message": e.message}


@_tool(READ_ONLY)
def list_open_submissions(ctx: Context) -> list[dict] | dict:
    """열린 수집 회차에서 내 조직의 제출 현황을 본다. 최신 버전 ID·상태, 임계 초과 갭 수, 대기 중인 Ping(소명 요청) 수.
    어떤 버전을 봐야 할지 모를 때 가장 먼저 부른다."""
    return _call(tools.list_open_submissions, ctx)


@_tool(READ_ONLY)
def get_gaps(
    document_version_id: DocumentVersionId,
    ctx: Context,
) -> dict:
    """한 버전에서 임계를 넘어 소명이 필요한 갭 목록. 시트·계정·기간·비교 종류와 뜻·증감액(천원)·증감률(%).
    갭이 많으면 증감액이 큰 것부터 일부만 주고 total_gaps에 전체 건수를 적는다."""
    return tools.limit_gaps(_call(tools.get_gaps, ctx, document_version_id=document_version_id))


@_tool(READ_ONLY)
def get_reasons(
    document_version_id: DocumentVersionId,
    ctx: Context,
) -> list[dict] | dict:
    """한 버전에 이미 작성된 소명 목록과 연결된 갭 ID."""
    return _call(tools.get_reasons, ctx, document_version_id=document_version_id)


@_tool(READ_ONLY)
def get_review_history(
    document_version_id: DocumentVersionId,
    ctx: Context,
) -> list[dict] | dict:
    """한 버전의 검토 이력: 제출·승인·반려와 반려 사유(comment)."""
    return _call(tools.get_review_history, ctx, document_version_id=document_version_id)


# "연초 계획 기준선 대비 47,599천원", "직전 승인본 대비 39,385천원" 같은 비교 금액 문구
COMPARISON_AMOUNT = re.compile(r"(연초\s*계획\s*기준선|계획\s*기준선|계획|직전\s*승인본|승인본)\s*대비\s*[+\-−△]?\s*([\d,]+)\s*천원")


def _wrong_comparison_amounts(content, gaps):
    """소명의 비교 금액이 이 버전 갭에 없는 금액이면 그 목록. QA A-2(12/4): 추정 변경 갭이 없는 v7 초안에
    앞 버전 소명의 '직전 승인본 대비 39,385천원'이 그대로 들어가 경영기획 Agent가 금액 불일치로 반려했다."""
    allowed = {"PLAN_VS_CURRENT": set(), "PREVIOUS_VS_CURRENT": set()}
    for g in gaps:
        try:
            allowed.setdefault(g.get("comparison"), set()).add(abs(int(float(g.get("delta_thousand_krw")))))
        except (TypeError, ValueError):
            continue
    wrong = []
    for match in COMPARISON_AMOUNT.finditer(content):
        kind = "PLAN_VS_CURRENT" if "계획" in match.group(1) else "PREVIOUS_VS_CURRENT"
        if int(match.group(2).replace(",", "")) not in allowed.get(kind, set()):
            wrong.append(match.group(0))
    return wrong


def _check_reason_text(content):
    if len(content) > MAX_REASON_CHARS:
        return {"error": "REASON_CONTENT_TOO_LONG",
                "message": f"소명은 {MAX_REASON_CHARS}자까지 쓸 수 있습니다. 중복 표현을 줄여 다시 제안하세요. "
                           "갭을 모두 설명할 수 없으면 제안 대신 담당자에게 여러 소명으로 작성하도록 안내하세요."}
    if "[확인 필요" in content:
        return {"error": "UNRESOLVED_PLACEHOLDER",
                "message": "초안에 [확인 필요]가 남아 있어 제안할 수 없습니다. 담당자에게 먼저 물어보세요."}
    return None


def _amount_not_in_gaps_error(wrong, gaps, kinds):
    has_previous = "PREVIOUS_VS_CURRENT" in kinds
    return {"error": "AMOUNT_NOT_IN_GAPS",
            "message": f"이 버전 갭에 없는 비교 금액입니다: {wrong}. 금액은 이번 get_gaps의 delta_thousand_krw만 쓰고 "
                       "앞 버전 소명의 금액을 옮기지 마세요."
                       + ("" if has_previous else " 이 버전에는 직전 승인본 대비 갭이 없으니 그 문구와 금액은 빼세요."),
            "valid_amounts": [{"gap_cell_id": g["gap_cell_id"], "account_code": g.get("account_code"),
                               "comparison_meaning": g.get("comparison_meaning"),
                               "delta_thousand_krw": g.get("delta_thousand_krw")} for g in gaps]}


def _check_reason_proposal(api, document_version_id, gap_cell_ids, content):
    text_problem = _check_reason_text(content)
    if text_problem:
        return text_problem
    try:
        gaps = tools.get_gaps(api, document_version_id)
    except ApiError as e:
        return {"error": e.code, "message": e.message}
    if gaps["status"] != "PENDING_REVIEW":
        return {"error": "VERSION_NOT_PENDING",
                "message": f"버전 {document_version_id}는 {gaps['status']} 상태라 소명을 받을 수 없습니다. "
                           "다시 올린 검토 대기 버전에 제안하세요."}
    kinds = {g.get("comparison") for g in gaps["gaps"]}
    if kinds & {"PREVIOUS_VS_CURRENT", "PLAN_VS_CURRENT"} and re.search(r"전월\s*(대비|보다)", content):
        # 10장 평가: '직전 승인본 대비'를 '전월 대비'로 쓴 초안이 나왔다. 비교 기준이 틀리면 소명 전체가 틀린 말이 된다.
        meanings = sorted({g.get("comparison_meaning") for g in gaps["gaps"] if g.get("comparison_meaning")})
        return {"error": "WRONG_COMPARISON_WORDING",
                "message": f"이 갭은 전월 대비가 아닙니다. 비교 기준을 {meanings}로 고쳐 쓰세요."}
    wrong = _wrong_comparison_amounts(content, gaps["gaps"])
    if wrong:
        return _amount_not_in_gaps_error(wrong, gaps["gaps"], kinds)
    included = set(map(str, gap_cell_ids))
    unknown = included - {g["gap_cell_id"] for g in gaps["gaps"]}
    if unknown:
        # 10장: 맞는 ID를 같이 돌려준다. 평가에서 이전 버전의 갭 ID로 제안했다가 거절되면 포기하는 일이 반복됐다.
        valid = [{"gap_cell_id": g["gap_cell_id"], "account_code": g.get("account_code")} for g in gaps["gaps"]]
        return {"error": "UNKNOWN_GAP_CELL",
                "message": f"이 버전의 소명 대상 갭이 아닙니다: {sorted(unknown)}. 아래 gap_cell_id로 다시 제안하세요.",
                "valid_gaps": valid}
    # BE는 제안으로 새로 만든 개정 한 건만 검토에 올린다.
    missing = [g for g in gaps["gaps"] if g["gap_cell_id"] not in included]
    if missing:
        return {"error": "REASON_INCOMPLETE",
                "message": f"이번 제안에 기준 초과 갭 {len(missing)}건이 빠졌습니다. "
                           "기존 소명으로 설명한 갭이 있으면 담당자가 기존·추가 소명을 함께 검토 요청하도록 안내하세요. "
                           "원인을 모르는 갭은 [확인 필요]로 남겨 담당자에게 물어보세요.",
                "missing_gaps": [{"gap_cell_id": g["gap_cell_id"], "account_code": g.get("account_code"),
                                  "delta_thousand_krw": g.get("delta_thousand_krw")} for g in missing]}
    try:
        linked = {str(c) for reason in tools.get_reasons(api, document_version_id) for c in reason["gap_cell_ids"]}
    except ApiError as error:
        return {"error": error.code, "message": error.message}
    overlap = included & linked
    if overlap:
        return {"error": "REASON_GAPS_ALREADY_LINKED", "linked_gap_cell_ids": sorted(overlap),
                "message": "이미 소명이 연결된 갭이 있어 새 제안을 만들 수 없습니다. "
                           "담당자가 기존 소명을 확인하고 필요한 소명을 추가한 뒤 함께 검토 요청하도록 안내하세요."}
    return None


class BasisItem(BaseModel):
    item: Literal["cause", "persistence", "plan_impact"] = Field(description="원인 | 지속성 | 계획 영향")
    quote: str = Field(description="근거 구절(담당자가 준 사실·이전 소명에서 그대로)")
    account: str | None = Field(default=None, description="이 근거가 설명하는 계정(갭이 여럿일 때). quote에는 붙이지 않는다")


def _propose(api, kind, agent, summary, payload):
    """확인 대기를 BE에 만든다(CELL-200). BE가 거절하면(서비스 키 없음·권한 밖) 예외 대신 오류로 돌려준다."""
    try:
        return pending.propose(api, kind, agent, summary, payload)
    except ApiError as e:
        return {"error": e.code, "message": e.message}


@_tool(PROPOSE)
def propose_reason_submission(
    document_version_id: DocumentVersionId,
    gap_cell_ids: Annotated[list[str], Field(description="이 소명으로 설명할 갭 셀 ID(get_gaps의 gap_cell_id)", min_length=1)],
    content: Annotated[str, Field(description="소명 본문 초안(최대 2,000자). 갭의 원인과 근거를 담당자가 확인할 수 있게 쓴다", min_length=10)],
    ctx: Context,
    basis: Annotated[list[BasisItem], Field(
        description="본문의 원인·지속성·계획 영향이 어디서 왔는지. item마다 담당자가 준 사실·이전 소명의 구절을 그대로")] = [],
) -> dict:
    """소명 제출을 '제안'한다. 바로 제출되지 않고 담당자 확인 대기로 들어간다.
    담당자가 확인(필요하면 고쳐서)하면 그때 소명 작성과 경영기획 검토 요청이 실행된다.
    제안한 뒤에는 pending_id와 함께 '담당자 확인이 필요하다'고 사용자에게 알린다."""
    api = _api(ctx)
    # 가드레일(8장): 지침이 아니라 도구 입구에서 막는다. 7장에서 Agent가 반려된 버전에, 빈칸이 남은 초안을 제안했다.
    problem = _check_reason_proposal(api, document_version_id, gap_cell_ids, content)
    if problem:
        return problem
    action = _propose(api, "SUBMIT_REASON", _agent(ctx),
        f"버전 {document_version_id} 갭 {len(gap_cell_ids)}건 소명 제출",
        {"document_version_id": document_version_id, "gap_cell_ids": gap_cell_ids, "content": content,
         "basis": [b.model_dump() for b in basis]})   # 담당자가 확인할 때 문장별 근거를 같이 본다
    if "error" in action:
        return action
    return {"pending_id": action["pending_id"], "status": action["status"],
            "next": "담당자 확인 대기. 확인 전에는 CellSure에 제출되지 않습니다."}


class Criterion(BaseModel):
    met: bool = Field(description="소명 본문에 적혀 있으면 true. 추론해서 채우지 않는다")
    evidence: list[str] = Field(default_factory=list,
                                description="met=true면 근거가 되는 소명 본문 구절들. 구절 하나씩 원문 그대로(이어 붙이지 않는다)")


class ReviewCriteria(BaseModel):
    """검토 기준별 판단. 충족(met=true)이면 소명 본문에서 근거 구절을 그대로 인용해야 한다(코드가 원문과 대조)."""
    amount_match: Criterion = Field(description="소명에 적힌 금액·방향(증가/감소)이 갭과 맞는가")
    cause_specific: Criterion = Field(description="무엇이 왜 바뀌었는지 구체적으로 적혀 있는가")
    persistence_stated: Criterion = Field(description="일시적인지 계속되는지 소명에 적혀 있는가")
    plan_impact_stated: Criterion = Field(description="이후 월·연간 계획 영향(영향 없음 포함)이 소명에 적혀 있는가")
    all_gaps_linked: bool = Field(description="임계 초과 갭이 모두 소명에 연결됐는가")

    def unmet(self):
        return [k for k, v in self if (v is False if isinstance(v, bool) else not v.met)]


_squash = squash
CRITERION_CUES = {"persistence_stated": ITEM_CUES["persistence"], "plan_impact_stated": ITEM_CUES["plan_impact"]}


def _check_approval_amounts(gaps, reasons):
    # 10장 엔진 비교(5회 반복)에서 금액이 틀린 소명(32,000 ↔ 갭 22,949)을 승인한 일이 한 번 나왔다.
    # 금액이 맞는지는 사실이므로 코드가 본다: 갭마다 증감액이 소명 본문에 그대로 있어야 승인할 수 있다.
    missing = missing_gap_amounts(gaps, " ".join(r.get("content") or "" for r in reasons))
    if missing:
        return {"error": "AMOUNT_NOT_IN_REASON",
                "message": f"소명 본문에 갭 증감액이 그대로 적혀 있지 않습니다: {missing}. 금액 정합 미충족이므로 승인할 수 없습니다. "
                           "반려를 제안하고 맞는 금액을 쓰라고 안내하세요."}
    wrong = wrong_gap_directions(gaps, " ".join(r.get("content") or "" for r in reasons))
    if wrong:
        return {"error": "AMOUNT_DIRECTION_MISMATCH",
                "message": f"소명 본문의 증감 방향이 갭과 반대입니다: {wrong}. 금액 정합 미충족이므로 승인할 수 없습니다. "
                           "반려를 제안하고 방향(증가/감소)을 바로 쓰라고 안내하세요."}
    return None


def _check_review_decision(api, document_version_id, decision, criteria: ReviewCriteria):
    """10장 가드레일: 기준 판단(LLM)과 결정이 어긋나면 받지 않는다.
    갭 연결은 코드가 직접 세고, 충족 근거는 소명 원문에 실제로 있는 구절인지 코드가 대조한다."""
    try:
        gaps = tools.get_gaps(api, document_version_id)["gaps"]
        gap_ids = {g["gap_cell_id"] for g in gaps}
        reasons = tools.get_reasons(api, document_version_id)
    except ApiError as e:
        return {"error": e.code, "message": e.message}
    linked = {str(i) for r in reasons for i in r["gap_cell_ids"]}
    body = _squash(" ".join(r.get("content") or "" for r in reasons))
    if decision == "APPROVE":
        amount_problem = _check_approval_amounts(gaps, reasons)
        if amount_problem:
            return amount_problem
    # 인용 검사는 위험한 쪽(승인)에만 한다. 반려는 보수적 결정이라 막으면 오히려 안전한 결정을 방해한다
    # (10장 평가: 반려가 맞는데 충족 기준의 인용이 검사에 걸려 제안을 못 한 경우가 나왔다).
    for name, c in (criteria if decision == "APPROVE" else []):
        if not isinstance(c, Criterion) or not c.met:
            continue
        missing = [q for q in c.evidence if _squash(q) not in body]
        cue = CRITERION_CUES.get(name)
        if cue and c.evidence and not missing and not any(cue.search(q) for q in c.evidence):
            # 10장 평가(5회 반복에서 드물게): 원문에는 있지만 그 기준을 말하지 않는 구절로 충족 처리했다
            # (예: 계획 영향 근거로 "3월에 청구될 예정이라"). 부서 쪽 R04와 같은 꼼수다.
            return {"error": "EVIDENCE_OFF_TOPIC",
                    "message": f"{name}: 인용 {c.evidence}는 이 기준을 말하는 구절이 아닙니다. 이 기준을 직접 말하는 구절이 "
                               "소명에 없으면 met=false입니다."}
        if not c.evidence or missing:
            # 10장 평가: 이 오류를 받은 Agent가 인용을 고치는 대신 결론을 반려로 뒤집었다. 그래서 무엇을 고칠지 분명히 말한다.
            return {"error": "EVIDENCE_NOT_FOUND",
                    "message": f"{name}: 원문에서 찾지 못한 인용 {missing or '(없음)'}. 판단을 바꾸지 말고, 소명 본문에서 "
                               "구절 하나씩 그대로 복사해 evidence 목록에 넣어 다시 부르세요. 정말 적혀 있지 않을 때만 met=false입니다."}
    unlinked = sorted(gap_ids - linked)
    if unlinked and criteria.all_gaps_linked:
        return {"error": "GAP_NOT_LINKED", "message": f"소명이 연결되지 않은 갭이 있습니다: {unlinked}. 기준을 다시 판단하세요."}
    unmet = criteria.unmet()
    if decision == "APPROVE" and unmet:
        return {"error": "CRITERIA_NOT_MET",
                "message": f"충족하지 않은 기준이 있어 승인을 제안할 수 없습니다: {unmet}. 반려를 제안하고 보완할 점을 쓰세요."}
    if decision == "REJECT" and not unmet:
        return {"error": "NO_UNMET_CRITERIA",
                "message": "모든 기준을 충족했다고 판단했는데 반려를 제안했습니다. 반려 이유가 되는 기준을 false로 표시하세요."}
    return None


@_tool(PROPOSE)
def propose_review_decision(
    document_version_id: DocumentVersionId,
    decision: Annotated[Literal["APPROVE", "REJECT"], Field(description="승인 또는 반려 제안")],
    criteria: Annotated[ReviewCriteria, Field(description="기준별 판단. 모두 true여야 승인, 하나라도 false면 반려")],
    content: Annotated[str, Field(description="승인이면 검토 의견, 반려면 부서에 보낼 반려 사유(무엇을 보완해야 하는지)",
                                  min_length=10)],
    ctx: Context,
) -> dict:
    """경영기획의 승인·반려를 '제안'한다. 바로 실행되지 않고 경영기획 담당자 확인 대기로 들어간다.
    담당자가 확인하면 그때 승인 또는 반려가 실행된다. 기준별 판단과 결정이 맞아야 받는다."""
    api = _api(ctx)
    problem = _check_review_decision(api, document_version_id, decision, criteria)
    if problem:
        return problem
    label = "승인" if decision == "APPROVE" else "반려"
    action = _propose(api, "REVIEW_DECISION", _agent(ctx),
        f"버전 {document_version_id} {label} 제안",
        {"document_version_id": document_version_id, "decision": decision, "content": content,
         "criteria": criteria.model_dump()})   # 담당자가 확인할 때 기준별 판단도 같이 본다
    if "error" in action:
        return action
    return {"pending_id": action["pending_id"], "status": action["status"],
            "next": f"경영기획 담당자 확인 대기. 확인 전에는 {label}되지 않습니다."}


@_tool(READ_ONLY)
def get_cycle_review(
    collection_cycle_id: Annotated[str, Field(description="수집 회차 ID")],
    ctx: Context,
) -> dict:
    """한 회차의 집계를 확정해도 되는지 판단할 사실: 원장별 상태, 확정을 막는 대상(blockers), 집계 요약.
    blockers는 코드가 정한다. 비어 있지 않으면 집계를 확정할 수 없다."""
    return _call(tools.get_cycle_review, ctx, collection_cycle_id=collection_cycle_id)


@_tool(PROPOSE)
def propose_aggregate_decision(
    collection_cycle_id: Annotated[str, Field(description="수집 회차 ID")],
    decision: Annotated[Literal["CONFIRM", "HOLD"], Field(description="집계 확정 또는 보류 제안")],
    content: Annotated[str, Field(description="확정이면 검토 의견, 보류면 대상별로 무엇이 남았는지", min_length=10)],
    ctx: Context,
) -> dict:
    """경영기획의 집계 확정·보류를 '제안'한다. 경영기획 담당자 확인 대기로 들어간다.
    확정을 막는 대상(blockers)이 있으면 확정 제안을 받지 않는다."""
    api = _api(ctx)
    try:
        review = tools.get_cycle_review(api, collection_cycle_id)
    except ApiError as e:
        return {"error": e.code, "message": e.message}
    names = [b["ledger_name"] for b in review["blockers"]]
    if decision == "CONFIRM" and names:
        return {"error": "AGGREGATE_BLOCKED", "message": f"확정을 막는 대상이 있어 확정을 제안할 수 없습니다: {names}. 보류를 제안하세요."}
    if decision == "HOLD":
        missing = [n for n in names if n not in content]
        if missing:   # 보류 사유가 대상을 빠뜨리면 부서가 무엇을 해야 할지 모른다
            return {"error": "HOLD_REASON_INCOMPLETE", "message": f"보류 사유에 다음 대상이 빠졌습니다: {missing}. 대상별로 남은 일을 쓰세요."}
    label = "확정" if decision == "CONFIRM" else "보류"
    action = _propose(api, "AGGREGATE_DECISION", _agent(ctx),
        f"회차 {collection_cycle_id}({review['collection_month']}) 집계 {label} 제안",
        {"collection_cycle_id": str(collection_cycle_id), "decision": decision, "content": content,
         "blockers": review["blockers"]})
    if "error" in action:
        return action
    next_step = ("담당자가 확인하면 마감 조건을 다시 확인한 뒤 회차 마감을 시도합니다." if decision == "CONFIRM"
                 else "담당자가 확인하면 보류 결정이 기록되고 후속 부서 알림이 진행됩니다.")
    return {"pending_id": action["pending_id"], "status": action["status"],
            "next": f"경영기획 담당자 확인 대기. {next_step}"}


@_tool(READ_ONLY)
def list_my_pending(ctx: Context) -> list[dict]:
    """내가 확인해야 할 제안 목록(확인 대기). 같은 소명을 두 번 제안하지 않도록 제안 전에 본다."""
    try:
        rows = pending.list_for(_api(ctx))
    except ApiError as e:
        return [{"error": e.code, "message": e.message}]
    return [{k: a[k] for k in ("pending_id", "kind", "summary", "created_at", "proposed_by")} for a in rows]


# 확정(confirm) 도구는 일부러 MCP에 두지 않는다. Agent가 스스로 확정할 길을 막는다(4장).
# 확정은 사람이 쓰는 별도 경로(confirm_cli, 이후 FE 화면)로만 한다.


def configure(mode):
    """개발(dev) / 사내(oidc). 사내 모드는 토큰 인증을 켜고 감사 기록을 남긴다."""
    global AUTH, AUDIT
    if mode == "oidc":
        lookup = os.environ.get("AX_MCP_LOOKUP_USER_ID")
        if not lookup:
            raise SystemExit("사내 모드에는 AX_MCP_LOOKUP_USER_ID(사용자 목록을 볼 수 있는 CellSure 계정)가 필요합니다.")
        if not os.environ.get("CELLSURE_SERVICE_KEY"):
            # 없으면 개발용 헤더로 BE를 부른다. 운영 BE는 받지 않고, 개발 BE라면 아무나 대신할 수 있게 된다
            raise SystemExit("사내 모드에는 CELLSURE_SERVICE_KEY(BE 서비스 대리 인증 키, CELL-198)가 필요합니다.")
        AUTH = intranet_auth.IntranetAuth(intranet_auth.OidcConfig.from_env(), intranet_auth.UserDirectory(lookup))
        intranet_auth.enable(server, AUTH)
        AUDIT = True
    elif mode != "dev":
        raise SystemExit(f"AX_MCP_AUTH는 dev 또는 oidc입니다: {mode}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stdio", action="store_true")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    mode = os.environ.get("AX_MCP_AUTH", "dev")
    if a.stdio:
        if mode != "dev":
            raise SystemExit("stdio는 로컬 개발용입니다. 사내 모드는 HTTP로 실행하세요.")
        server.run("stdio")
        return
    intranet_auth.check_bind(a.host, mode)
    configure(mode)
    # 준비 확인은 BE에 TCP로 닿는지만 본다(요청을 보내지 않는다). /healthz·/readyz는 인증 없이 열린다
    obs.serve_mcp(server, "cellsure-mcp", a.host, a.port, {"be": obs.tcp_check(os.environ.get("CELLSURE_API", BASE_URL))})


if __name__ == "__main__":
    main()
