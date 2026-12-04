"""RAG 3단계(12/4): 분석 QnA의 reason_searcher 자리에 BE 유사 소명 검색(POST /search-documents/search)을 붙인다.

분석 QnA Tier-2 검색(`qna/tier2_tools._search_via_reason_searcher`)이 이 모듈의 검색 함수를 부른다.
Chroma는 운영에서 뺐고(12/2) 저장·거리 계산은 BE(pgvector)가 한다. R′·F6가 쓰는 vector_store와는 따로 연결한다
(예전 vector_store 어댑터는 F6 이력을 비웠다).
- 조직(organization_ids)·계정(account_keys)·기간은 BE가 SQL에서 거른다(BE #847). 받은 결과에도 한 번 더 건다
  (한 소명에 여러 계정이 묶여 있어 펼친 행 중 조건 밖 계정은 뺀다)
- BE 결과(소명 단위, ReasonView)를 분석과 같은 계정 단위 문서로 펼친다: id `reason-{gap_reason_id}-{계정}`
  (qna/be_inputs._build_single_reason_doc와 같은 모양). 본문은 최신 제출 원문 개정
- 질문 벡터는 분석 LLMClient가 차원 지정 없이 만든다(3,072). text-embedding-3는 앞부분을 자르고 길이를 1로 맞추면
  dimensions 지정과 같다(OpenAI 안내). 그래서 1,536으로 잘라 보낸다
- BE 검색은 승인본만 준다. 브리지는 미승인을 여는 질문(소명 검증)에 이 함수를 넘기지 않는다
- 오류(503 pgvector 없음, 권한, 연결)는 삼키지 않고 올린다. 인메모리 단어 검색으로의 폴백과 로그는 분석 쪽이 한다
"""

import math

from . import obs
from .cellsure_api import ApiError

SEARCH_PATH = "/search-documents/search"
DIMENSIONS = 1536
LONG_MAX = (1 << 63) - 1  # BE 조직 ID(Java Long) 상한
MAX_RESULTS = 20          # BE SearchDocumentService.MAX_RESULTS
APPROVED = "APPROVED"
ORIGINAL = "ORIGINAL"


def shorten(vector, dims=DIMENSIONS):
    head = [float(x) for x in vector[:dims]]
    norm = math.sqrt(sum(x * x for x in head))
    return [x / norm for x in head] if norm else head


def latest_original(revisions):
    """최신 제출 원문 개정 본문(분석 be_inputs._pick_latest_submitted_original_content와 같은 규칙)."""
    submitted = [r for r in revisions or [] if r.get("reason_revision_reason_kind") == ORIGINAL
                 and r.get("reason_revision_submitted_at") and r.get("reason_revision_content")]
    if not submitted:
        return None
    return max(submitted, key=lambda r: int(r["reason_revision_revision_no"]))["reason_revision_content"]


def expand(found):
    """BE 결과 → 분석 reason_searcher 레코드(계정 단위). BE 순위를 유지한다."""
    records = []
    for item in found or []:
        view = item.get("reason") or {}
        reason_id = str((view.get("reason") or {}).get("gap_reason_id") or "")
        text = latest_original(view.get("revisions"))
        month = item.get("collection_month")
        if not reason_id or not text or not month:
            continue
        for amount in view.get("account_amounts") or []:
            account = str(amount.get("data_row_account_key") or "").strip()
            if not account:
                continue
            records.append({
                "id": f"reason-{reason_id}-{account}",
                "document": text,
                "similarity": float(item.get("score") or 0.0),
                "metadata": {"org_id": str(item.get("organization_id")), "org_name": item.get("organization_name"),
                             "account_code": account, "year_month": month,
                             "approval_status": APPROVED},
            })
    return records


def _organization_ids(org_ids):
    """분석 조직 ID(문자열) → BE 조직 ID(long). 숫자가 아닌 값은 버린다. 순서를 지키고 중복을 뺀다."""
    ids = (str(o).strip() for o in org_ids)
    return list(dict.fromkeys(int(o) for o in ids if o.isascii() and o.isdigit() and 0 < int(o) <= LONG_MAX))


def make_searcher(api, embedding_version):
    """분석 ReasonSearcher(qna/tool_common.py) 모양의 검색 함수. api는 요청자(경영기획) 대리 CellSureApi.

    BE는 빈 배열(organization_ids·account_keys)을 400으로 거절하므로, 조건이 없으면 필드를 뺀다.
    숫자 조직이 하나도 없거나 영벡터면 BE를 부르지 않고 빈 결과를 낸다(분석이 인메모리로 폴백)."""

    def search(*, query_embedding, org_ids, year_month_from, year_month_to, account_codes, top_k):
        if int(top_k) < 1:
            return []
        body = {"embedding": shorten(query_embedding), "embedding_version": embedding_version,
                "period_from": year_month_from, "period_to": year_month_to,
                "limit": min(int(top_k), MAX_RESULTS)}
        orgs = _organization_ids(org_ids)
        if (org_ids and not orgs) or not any(body["embedding"]):
            return []
        if orgs:
            body["organization_ids"] = orgs
        accounts = None if account_codes is None else sorted({a.strip() for a in account_codes if a.strip()})
        if accounts:
            body["account_keys"] = accounts
        keep_orgs = set(map(str, orgs))
        try:
            found = api.post(SEARCH_PATH, body)
        except (ApiError, OSError, TimeoutError) as error:   # 분석은 예외 종류만 남기므로 BE 상태·코드는 여기서
            obs.log("run-worker", "vector_search_failed", level="warning", status=getattr(error, "status", None),
                    code=getattr(error, "code", None), error=type(error).__name__)
            raise
        records = [r for r in expand(found)
                   if (not orgs or r["metadata"]["org_id"] in keep_orgs)
                   and (not accounts or r["metadata"]["account_code"] in accounts)]
        return records[:top_k]

    return search
