"""CELL-191: 경영기획의 일반 질문(ASK)을 분석 파트의 운영 QnA로 보낸다(12/2 통합 요청, 안 A + 플래그).

- 플래그 AX_ANALYSIS_QNA=on일 때만 쓴다. 꺼져 있으면 지금 ASK 경로(조회 대화 실행기)가 그대로 돈다.
- 경영기획(PLANNER)의 일반 질문만 보낸다. 조직 담당자 질문과 리포트 초안 요청(FE report.ts의 REPORT_HEADER로 시작)은
  기존 ASK 실행기가 맡는다. /aggregates가 경영기획 전용이라 조직 담당자 질문은 분석 QnA에서 403이 난다.
- BE 조회는 다른 실행기와 같이 요청자 권한(X-Service-Key + X-On-Behalf-Of)으로 한다. 회차가 없으면 FE와 같은 규칙
  (열린 회차 중 가장 늦은 것, 없으면 가장 늦은 회차)으로 고른다.
- 분석 QnA의 모델 호출도 AI Gateway를 거친다(가명화·비용 한도·호출 기록). 주소·키·모델 별칭은 다른 Agent와 같다(llm.py).
- 분석 코드(ai-data/analysis)는 실행할 때 읽는다. 없으면 기존 ASK 경로로 돌아간다(이미지에 아직 없을 때 회귀 방지).

반환은 다른 실행기와 같다: {"reply_text": …, "agent_proposal_ids": []}. QnA는 조회만 하고 제안을 만들지 않는다.
"""

import asyncio
import importlib
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

from . import llm, netconf, obs, search_index, vector_search
from .cellsure_api import ApiError, CellSureApi

FLAG = "AX_ANALYSIS_QNA"
VECTOR_FLAG = "AX_VECTOR_SEARCH"   # RAG 3단계(12/4): 분석 QnA 소명 검색을 BE 유사 검색(pgvector)으로
ANALYSIS_PATH = "AX_ANALYSIS_PATH"
DEFAULT_ANALYSIS_DIR = Path(__file__).resolve().parents[2] / "analysis"   # ai-data/analysis
REPORT_HEADER = "[CellSure 리포트 초안]"   # design-fe/src/screens/agent/report.ts와 같다
PLANNER = "PLANNER"
OPEN = "OPEN"


class QnAInputRejected(Exception):
    """BE 응답으로 QnA 입력을 만들 수 없다(회차 없음 등). 다시 해도 같다."""


def enabled(env=os.environ):
    return env.get(FLAG, "").strip().lower() in ("1", "on", "true")


def is_report(message):
    return message.lstrip().startswith(REPORT_HEADER)


# 분석 QnA가 아니라 기존 ASK(list_open_submissions·get_cycle_review·사용법 지침)가 답할 질문(12/4 분석 요청 3번 안 A).
# 분석 QnA는 원장 수치·추세·소명 분석 전용이라 회차·제출 현황 도구가 없고, 조직·연월이 없으면 되묻는다.
# '검토 대기' 단독은 넣지 않는다: 미승인 소명 검증(VERIFY_KEYWORDS, 시연 5단계 ②)은 분석 QnA가 맡는다.
WORKFLOW_QUERY = re.compile("|".join((
    r"미제출", r"제출\s*현황", r"몇\s*회차", r"회차\s*상태", r"검토\s*대기\s*현황", r"검토\s*큐", r"집계\s*현황",
)))
# 사용법·되묻기 자체를 묻는 질문. '왜 자꾸 비용이 늘어?' 같은 분석 질문은 잡지 않게 되묻기 표현과 함께만 본다
META_QUERY = re.compile("|".join((
    r"사용법", r"어떻게\s*(써|쓰|사용)", r"(뭘|무엇을)\s*물어", r"질문할\s*수\s*있",
    r"(물어|되묻|요구|지정해\s*달라).{0,15}왜", r"왜\s*자꾸.{0,15}(물어|되묻|요구)",
)))


def is_ask_query(message):
    """기존 ASK 경로가 답할 운영·사용법 질문인가."""
    text = (message or "").strip()
    return bool(WORKFLOW_QUERY.search(text) or META_QUERY.search(text))


def pick_cycle(cycles, requested_id=None):
    """요청한 회차, 없으면 FE useCurrentCycle과 같은 규칙. 고를 수 없으면 None."""
    if requested_id not in (None, ""):
        return next((c for c in cycles if str(c.get("collection_cycle_id")) == str(requested_id)), None)
    ordered = sorted(cycles, key=lambda c: (str(c.get("collection_cycle_collection_month") or ""),
                                            int(str(c.get("collection_cycle_id") or 0))))
    opened = [c for c in ordered if c.get("collection_cycle_status") == OPEN]
    return (opened or ordered or [None])[-1]


PENDING_REVIEW = "PENDING_REVIEW"


def collect(api, requested_cycle_id=None):
    """build_qna_request의 be 입력. 모두 요청자 권한으로 부른다. 페이지 크기를 주지 않으면 BE가 전체를 준다.
    경영기획 질문만 여기로 오므로 검토 대기(PENDING_REVIEW) 입력도 넣는다(분석 #669: 승인 전 소명 검증).
    - submissions: 제출 현황(API-SY-02) 원문. 검토 대기 상태·권한 조직 판별은 분석 be_inputs가 한다.
    - gap_analysis_plan: 회차 수집월의 계획 대비 갭. 검토 대기 소명 금액은 분석 쪽이 여기서 읽는다
      (account_amounts.amount는 직전 승인본 대비만 합산해 계획 대비 소명은 null이다).
    - grids: 승인본 + 검토 대기 버전의 마지막 제출(SUBMIT) parse_run.
    검토 대기 소명을 실제로 읽을지는 verify_target이 정한다(build_qna_request의 verify_unapproved_explanations)."""
    cycle = pick_cycle(api.get("/cycles"), requested_cycle_id)
    if cycle is None:
        raise QnAInputRejected("질문할 회차를 찾지 못했습니다. 회차를 골라 다시 질문해 주세요.")
    cycle_id = cycle["collection_cycle_id"]
    query = "?" + urlencode({"collection_cycle_id": cycle_id})
    aggregates = api.get("/aggregates" + query)
    approved_runs = {str(u["review_event"]["parse_run_id"]) for u in aggregates.get("used_versions", [])
                     if u.get("review_event") and u["review_event"].get("parse_run_id")}
    submissions = api.get("/submissions" + query)
    parse_runs = sorted(approved_runs | pending_parse_runs(submissions), key=int)
    plan_query = "?" + urlencode({"collection_cycle_id": cycle_id, "period_month": collection_month(cycle),
                                  "comparison_basis": "PLAN"})
    return {
        "organizations": api.get("/organizations"),   # 분석 쪽은 봉투가 있든 없든 받는다(#588 7d59ad6)
        "cycle": cycle,
        "aggregates": aggregates,
        "grids": [api.get(f"/parse-runs/{run_id}/grid") for run_id in parse_runs],
        "gap_analysis_reasons": api.get("/gap-analysis/reasons" + query),
        "can_view_unapproved": True,   # 경영기획 요청만 collect까지 온다(try_answer가 역할을 먼저 본다)
        "submissions": submissions,
        "gap_analysis_plan": api.get("/gap-analysis" + plan_query),
    }


def collection_month(cycle):
    """회차 수집월 YYYY-MM(BE는 YYYY-MM-DD로 준다)."""
    return str(cycle.get("collection_cycle_collection_month") or "")[:7]


def pending_parse_runs(submissions):
    """제출 현황(API-SY-02)에서 검토 대기 버전을 제출한 parse_run.
    parse_run은 그 버전의 마지막 제출(SUBMIT) 사건에 적힌 것이다. 없으면 그 버전의 grid는 넣지 않는다."""
    runs = set()
    for submission in submissions or []:
        events = submission.get("review_events") or []
        for version in submission.get("versions") or []:
            if version.get("document_version_workflow_status") != PENDING_REVIEW:
                continue
            version_id = str(version["document_version_id"])
            submits = [e for e in events if str(e.get("document_version_id")) == version_id
                       and e.get("review_event_action") == "SUBMIT" and e.get("parse_run_id")]
            if submits:
                runs.add(str(max(submits, key=lambda e: int(e["review_event_id"]))["parse_run_id"]))
    return runs


VERIFY_KEYWORDS_FLAG = "AX_QNA_VERIFY_KEYWORDS"   # 시연(12/4) 전 임시 2안. 시연 뒤 지운다
VERIFY_KEYWORDS = ("검토 대기", "미승인", "승인 전", "소명 검증")
UNAPPROVED_NOTICE = "※ 검토 대기(미승인) 소명 기준 답변입니다. 승인되면 내용이 달라질 수 있습니다."


def pending_version_ids(submissions):
    return {str(v["document_version_id"]) for s in submissions or [] for v in s.get("versions") or []
            if v.get("document_version_workflow_status") == PENDING_REVIEW}


def verify_target(run, submissions, env=os.environ):
    """검토 대기 소명을 열지(12/2 분석 B 제안 1안 + 임시 2안). 역할(PLANNER)은 try_answer가 먼저 본다.

    1안: 실행에 붙은 버전이 이 회차에서 PENDING_REVIEW면 그 버전 하나만 연다 → (True, 버전).
         버전이 붙었는데 검토 대기가 아니면 열지 않는다(키워드로도 열지 않는다).
    2안(임시, 플래그 켤 때만): 질문에 키워드가 있고 회차에 PENDING_REVIEW 버전이 있으면 연다 → (True, None).
    그 밖에는 승인본만 → (False, None). REJECTED·SUPERSEDED·상태 없는 버전은 어느 경우에도 열리지 않는다.
    """
    pending = pending_version_ids(submissions)
    version = run.get("document_version_id")
    if version not in (None, ""):
        return (True, str(version)) if str(version) in pending else (False, None)
    keywords_on = env.get(VERIFY_KEYWORDS_FLAG, "").strip().lower() in ("1", "on", "true")
    if keywords_on and pending and any(k in run["message"] for k in VERIFY_KEYWORDS):
        return True, None
    return False, None


def load_analysis(env=os.environ):
    """분석 QnA 모듈(qna.be_inputs·qna.service·llm_client). 분석 코드는 패키지 이름 없이(qna, contracts) 읽힌다."""
    path = str(Path(env.get(ANALYSIS_PATH) or DEFAULT_ANALYSIS_DIR))
    if path not in sys.path:
        sys.path.append(path)
    be_inputs = importlib.import_module("qna.be_inputs")
    service = importlib.import_module("qna.service")
    return be_inputs, service, importlib.import_module("llm_client")


def gateway_llm(llm_client_module, max_tokens, env=os.environ):
    """분석 LLMClient를 다른 Agent와 같은 Gateway 설정으로. 분석 쪽은 동기 클라이언트(OpenAI)를 쓴다.

    비용: 분석 가격표에 별칭(ax-default)이 없어 분석 쪽 추정 비용은 0이다. 그래서 분석 쪽 달러 상한은 걸리지 않고,
    질문당 호출 상한(분석 LLMClient)과 Gateway 비용 한도(spend.py, 실제 모델 가격 기준)가 막는다.
    """
    import openai
    url = llm.base_url(env)
    if env.get("AX_REQUIRE_GATEWAY", "").lower() == "true" and (not url or llm.DIRECT_HOST in url):
        raise SystemExit("AX_REQUIRE_GATEWAY=true: 분석 QnA도 AI Gateway를 거쳐야 합니다.")
    proxy = netconf.httpx_kwargs(env)
    client = openai.OpenAI(**({"base_url": url} if url else {}), api_key=env.get("OPENAI_API_KEY"), max_retries=0,
                           **({"http_client": openai.DefaultHttpxClient(**proxy)} if proxy else {}))
    # 질문 임베딩(분석 Tier-2 검색)도 같은 Gateway 별칭으로. 색인 작업(search_index)과 같은 모델이어야 비교가 맞다
    return llm_client_module.LLMClient(llm_model=llm.model_name(env), openai_client=client, max_tokens=max_tokens,
                                       embedding_model=search_index.embedding_model(env))


def reason_searcher_for(api, opened_unapproved, env=os.environ):
    """분석 QnA 소명 검색 함수(reason_searcher) 또는 None(지금 키워드 검색). 플래그가 꺼졌거나, 미승인 소명을 여는
    검증 질문이면(BE 검색은 승인본만) None. 미리 BE를 찔러 보지 않는다: 503(pgvector 없음) 등은 질문 중 검색 때
    분석이 받아 인메모리 검색으로 폴백한다. R′·F6 이력(vector_store)과는 따로 연결한다."""
    if env.get(VECTOR_FLAG, "").strip().lower() not in ("1", "on", "true") or opened_unapproved:
        return None
    return vector_search.make_searcher(api, search_index.embedding_version(env))


def _log(event, **fields):
    obs.log("run-worker", event, **fields)


async def try_answer(run, history, *, api_factory=CellSureApi, loader=load_analysis, env=os.environ):
    """분석 QnA가 맡을 질문이면 답을, 아니면 None(기존 ASK 경로로)."""
    if not enabled(env) or is_report(run["message"]) or is_ask_query(run["message"]):
        return None
    user = str(run["requester_app_user_id"])
    api = api_factory(user)
    me = await asyncio.to_thread(api.get, "/me")
    if (me.get("user") or {}).get("app_user_role") != PLANNER:
        return None
    try:
        be_inputs, service, llm_client_module = loader(env)
    except ImportError as error:
        _log("analysis_qna_unavailable", error=type(error).__name__)
        return None
    be = await asyncio.to_thread(collect, api, run.get("collection_cycle_id"))
    verify, version = verify_target(run, be["submissions"], env)
    if version:
        be["verify_document_version_id"] = version   # 분석 쪽이 이 버전 하나만 열도록 좁힌다
    turns = [{"message": m, "reply_text": r} for m, r in history]
    try:
        ctx, kwargs = be_inputs.build_qna_request(be, run["message"], turns, user,
                                                  verify_unapproved_explanations=verify)
    except ValueError as error:
        _log("analysis_qna_input_rejected", error=str(error)[:200])
        raise QnAInputRejected("이 회차의 승인 데이터로는 질문에 답할 입력을 만들 수 없습니다.") from None
    # 안내는 요청(verify)이 아니라 분석이 실제로 미승인 소명을 열었을 때만. 소명이 없거나 계획 대비 갭과 맞지 않거나
    # 권한 밖이면 분석은 verify=True여도 승인본만 쓴다(include_unapproved=False).
    opened = getattr(ctx, "include_unapproved", False) is True
    searcher = reason_searcher_for(api, opened, env)
    if searcher is not None:
        kwargs = {**kwargs, "reason_searcher": searcher}
    client = gateway_llm(llm_client_module, service.QNA_DEFAULT_MAX_TOKENS, env)
    result = await asyncio.to_thread(service.run_qna_request, ctx, llm_client=client, **kwargs)
    _log("analysis_qna_done", response_type=str(result.response.response_type.value), steps=result.steps_used,
         vector_search=searcher is not None,
         fallback=result.used_fallback, llm_error=bool(result.llm_error), verify_unapproved=verify, unapproved_opened=opened)
    reply = service.render_reply_text(result.response)
    return {"reply_text": f"{UNAPPROVED_NOTICE}\n\n{reply}" if opened else reply, "agent_proposal_ids": []}
