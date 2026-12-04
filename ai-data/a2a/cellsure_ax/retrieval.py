"""소명 검색 기본기(12/4, RAG 2단계). 키워드 점수·벡터(코사인) 순위·RRF 하이브리드와 검색 지표.

- keyword: 분석 QnA의 지금 검색과 같게 둔다(ai-data/analysis/qna/tier2_tools.py `_keyword_score`, 동점은 증감액 큰 순).
  질문을 공백으로 나눠 본문에 그대로 든 말의 수를 센다. 조사가 붙은 말('추석에')이나 바꿔 말한 질문은 못 찾는다.
- vector: 질문·소명 임베딩의 코사인 유사도 순. 같은 뜻 다른 말을 찾는다.
- rrf(Reciprocal Rank Fusion): 여러 순위를 1/(k + 순위) 합으로 합친다. 점수 척도가 다른 키워드·벡터를 섞을 때
  점수 정규화 없이 순위만 쓰므로 흔히 쓰는 기본값이다(k=60, Cormack et al. 2009).
"""

import math

RRF_K = 60


def keyword_score(query, text):
    tokens = [token for token in query.split() if token]
    return sum(1 for token in tokens if token in text)


def keyword_rank(query, docs):
    """docs: [{"id", "text", "gap"}]. 점수 큰 순, 동점은 |증감액| 큰 순, 그다음 ID."""
    ordered = sorted(docs, key=lambda d: (-keyword_score(query, d["text"]), -abs(d.get("gap") or 0), d["id"]))
    return [d["id"] for d in ordered]


def keyword_hits(query, docs):
    """키워드가 하나라도 맞은 소명만 keyword_rank 순서로. 하이브리드에 넣는 키워드 순위는 이것이다.
    0점 소명까지 넣으면 증감액 순 순위가 RRF 점수를 받아 잡음이 된다(평가 base)."""
    hit = {d["id"] for d in docs if keyword_score(query, d["text"]) > 0}
    return [doc_id for doc_id in keyword_rank(query, docs) if doc_id in hit]


def hybrid_rank(query, docs, query_vector, vectors):
    return rrf([keyword_hits(query, docs), vector_rank(query_vector, vectors)])


def cosine(a, b):
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else -1.0


def vector_rank(query_vector, vectors):
    """vectors: {id: 임베딩}. 유사도 큰 순, 동점은 ID."""
    return sorted(vectors, key=lambda doc_id: (-cosine(query_vector, vectors[doc_id]), doc_id))


def rrf(rankings, k=RRF_K):
    scores = {}
    for ranking in rankings:
        for position, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + position)
    return sorted(scores, key=lambda doc_id: (-scores[doc_id], doc_id))


def recall_at(ranked, relevant, k):
    return len(set(ranked[:k]) & set(relevant)) / len(relevant)


def reciprocal_rank(ranked, relevant):
    return next((1.0 / position for position, doc_id in enumerate(ranked, start=1) if doc_id in relevant), 0.0)
