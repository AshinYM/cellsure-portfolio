"""RAG 3단계(12/4): 분석 QnA의 vector_store 자리에 BE 유사 소명 검색(POST /search-documents/search)을 붙인다.

분석 QnA Tier-2 검색(`qna/tier2_tools._search_via_vector_store`)은 Chroma `ReasonVectorStore`의 query_similar를 부른다.
운영에서 Chroma를 뺐으므로(12/2) 같은 이름의 메서드를 가진 이 어댑터를 넘기고, 실제 저장·거리 계산은 BE(pgvector)가 한다.
- where(Chroma 조건) → BE 기간(period_from·to). 조직·계정 조건은 받은 결과에서 거른다(BE는 상위 20건까지 준다)
- BE 결과(소명 단위, ReasonView)를 분석과 같은 계정 단위 문서로 펼친다: id `reason-{gap_reason_id}-{계정}`
  (qna/be_inputs._build_single_reason_doc와 같은 모양). 본문은 최신 제출 원문 개정
- 질문 벡터는 분석 LLMClient가 차원 지정 없이 만든다(3,072). text-embedding-3는 앞부분을 자르고 길이를 1로 맞추면
  dimensions 지정과 같다(OpenAI 안내). 그래서 1,536으로 잘라 보낸다
- BE 검색은 승인본만 준다. 미승인을 열어 달라는 호출(소명 검증)에는 빈 결과를 돌려주고, 브리지는 그런 질문에 이 어댑터를
  넘기지 않는다(분석 쪽 메모리 검색이 미승인을 다룬다)
- 다른 조회(get_by_year_month·get_by_month_range)는 비워 둔다. 소명 검증(R′)은 메모리 문서를 먼저 찾고 이것은 보충일 뿐이다
"""

import math

from . import obs
from .cellsure_api import ApiError

SEARCH_PATH = "/search-documents/search"
DIMENSIONS = 1536
MAX_RESULTS = 20          # BE SearchDocumentService.MAX_RESULTS
NOMINAL_COUNT = 1_000_000  # Tier-2는 min(top_k, count)만 쓴다. BE가 건수를 주지 않으므로 넉넉한 값
APPROVED = "APPROVED"
ORIGINAL = "ORIGINAL"


def shorten(vector, dims=DIMENSIONS):
    head = [float(x) for x in vector[:dims]]
    norm = math.sqrt(sum(x * x for x in head))
    return [x / norm for x in head] if norm else head


def _month(yyyymm):
    value = int(yyyymm)
    return f"{value // 100:04d}-{value % 100:02d}"


def parse_where(where):
    """Chroma 조건(qna/auth_filter.build_chroma_where_filter) → (기간 시작, 기간 끝, 조직 집합, 계정 집합)."""
    start = end = orgs = accounts = None
    for condition in (where or {}).get("$and", [where] if where else []):
        for field, op in condition.items():
            if field == "yyyymm_int" and "$gte" in op:
                start = _month(op["$gte"])
            elif field == "yyyymm_int" and "$lte" in op:
                end = _month(op["$lte"])
            elif field == "org_id":
                orgs = set(map(str, op.get("$in", [])))
            elif field == "account_code":
                accounts = set(map(str, op.get("$in", [])))
    return start, end, orgs, accounts


def latest_original(revisions):
    """최신 제출 원문 개정 본문(분석 be_inputs._pick_latest_submitted_original_content와 같은 규칙)."""
    submitted = [r for r in revisions or [] if r.get("reason_revision_reason_kind") == ORIGINAL
                 and r.get("reason_revision_submitted_at") and r.get("reason_revision_content")]
    if not submitted:
        return None
    return max(submitted, key=lambda r: int(r["reason_revision_revision_no"]))["reason_revision_content"]


def expand(found):
    """BE 결과 → 분석 vector_store 레코드(계정 단위). BE 순위를 유지한다."""
    records = []
    for item in found or []:
        view = item.get("reason") or {}
        reason_id = str((view.get("reason") or {}).get("gap_reason_id") or "")
        text = latest_original(view.get("revisions"))
        if not reason_id or not text:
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
                             "account_code": account, "year_month": item.get("collection_month"),
                             "approval_status": APPROVED},
            })
    return records


class BeVectorStore:
    """분석 ReasonVectorStore와 같은 이름의 메서드. api는 요청자(경영기획) 대리 CellSureApi."""

    def __init__(self, api, embedding_version):
        self.api, self.embedding_version = api, embedding_version

    def count(self):
        return NOMINAL_COUNT

    def query_similar(self, query_embedding, *, top_k=5, where=None, allowed_org_ids=None,
                      include_unapproved=False, unapproved_reason="NONE"):
        if include_unapproved:
            return []
        start, end, orgs, accounts = parse_where(where)
        allowed = set(map(str, allowed_org_ids)) if allowed_org_ids is not None else None
        body = {"embedding": shorten(query_embedding), "embedding_version": self.embedding_version,
                "period_from": start, "period_to": end, "limit": MAX_RESULTS}
        records = [r for r in expand(self.api.post(SEARCH_PATH, body))
                   if (orgs is None or r["metadata"]["org_id"] in orgs)
                   and (allowed is None or r["metadata"]["org_id"] in allowed)
                   and (accounts is None or r["metadata"]["account_code"] in accounts)]
        return records[:top_k]

    def get_by_year_month(self, *args, **kwargs):
        return []

    def get_by_month_range(self, *args, **kwargs):
        return []


def available(api, embedding_version):
    """BE 유사 검색을 지금 쓸 수 있는가(질문마다 한 번, 모델 호출 없음). 503·권한·연결 오류면 False → 키워드 검색."""
    probe = [1.0] + [0.0] * (DIMENSIONS - 1)
    try:
        api.post(SEARCH_PATH, {"embedding": probe, "embedding_version": embedding_version, "limit": 1})
        return True
    except (ApiError, OSError, TimeoutError) as error:
        obs.log("run-worker", "vector_search_unavailable", status=getattr(error, "status", None),
                error=type(error).__name__)
        return False
