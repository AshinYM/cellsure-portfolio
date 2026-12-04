"""소명 검색 평가(12/4, RAG 2단계). 키워드(지금) · 벡터 · 하이브리드(RRF)를 같은 사례로 비교한다.

  OPENAI_BASE_URL=http://127.0.0.1:8781/v1 OPENAI_API_KEY=<Gateway 키> python -m evals.run_retrieval_eval --label base
  python -m evals.run_retrieval_eval --keyword-only     # 임베딩 없이 키워드만

범위 두 가지
- 전체: 권한 안 소명 전부(경영기획이 기간만 정해 묻는 경우)
- 조직 필터: 정답 소명의 조직만 남긴 뒤 검색(메타데이터 필터를 먼저 거는 경우). 후보가 줄어 차이가 작아진다
지표: Recall@3·Recall@5(정답 중 상위 k 안에 든 비율), MRR(첫 정답 순위의 역수 평균)
임베딩은 Gateway /v1/embeddings(ax-embedding)로 한 번 만들고 var/evals/embeddings-cache.json에 둔다(같은 글은 다시 안 부른다).
"""

import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from cellsure_ax import retrieval as rt

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases_retrieval.json"
OUT_DIR = HERE.parent / "var" / "evals"
CACHE = OUT_DIR / "embeddings-cache.json"
EMBED_MODEL = os.environ.get("AX_EMBEDDING_MODEL", "ax-embedding")
KS = (3, 5)


def _key(text):
    return hashlib.sha256(f"{EMBED_MODEL}\n{text}".encode()).hexdigest()


def embed_all(texts):
    """없는 글만 Gateway로 한 번에 임베딩한다. 반환 {글: 벡터}, 새로 부른 토큰 수."""
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    missing = [t for t in dict.fromkeys(texts) if _key(t) not in cache]
    tokens = 0
    if missing:
        from openai import OpenAI
        response = OpenAI(base_url=os.environ.get("OPENAI_BASE_URL"), max_retries=0).embeddings.create(
            model=EMBED_MODEL, input=missing)
        for text, item in zip(missing, response.data):
            cache[_key(text)] = item.embedding
        tokens = getattr(response.usage, "prompt_tokens", 0)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache))
    return {t: cache[_key(t)] for t in texts}, tokens


def rankings(query, docs, vectors):
    out = {"keyword": rt.keyword_rank(query["query"], docs)}
    if vectors is not None:
        out["vector"] = rt.vector_rank(vectors[query["query"]], {d["id"]: vectors[d["text"]] for d in docs})
        out["hybrid_all"] = rt.rrf([out["keyword"], out["vector"]])   # base: 0점 문서도 키워드 순위에 넣음
        out["hybrid"] = rt.rrf([rt.keyword_hits(query["query"], docs), out["vector"]])
    return out


def score(cases, vectors):
    docs = cases["docs"]
    org_of = {d["id"]: d["org"] for d in docs}
    rows = []
    for query in cases["queries"]:
        relevant = set(query["relevant"])
        orgs = {org_of[d] for d in relevant}
        for scope, pool in (("전체", docs), ("조직 필터", [d for d in docs if d["org"] in orgs])):
            for method, ranked in rankings(query, pool, vectors).items():
                row = {"id": query["id"], "kind": query["kind"], "scope": scope, "method": method,
                       "mrr": rt.reciprocal_rank(ranked, relevant), "top5": ranked[:5]}
                row.update({f"r@{k}": rt.recall_at(ranked, relevant, k) for k in KS})
                rows.append(row)
    return rows


def summarize(rows):
    table = {}
    for row in rows:
        for group in (row["scope"], f"{row['scope']}·{row['kind']}"):
            bucket = table.setdefault(group, {}).setdefault(row["method"], [])
            bucket.append(row)
    return {group: {method: {metric: round(sum(r[metric] for r in rs) / len(rs), 3)
                             for metric in ("r@3", "r@5", "mrr")} | {"n": len(rs)}
                    for method, rs in methods.items()}
            for group, methods in table.items()}


def print_summary(summary):
    print(f"{'범위':<16}{'방법':<9}{'R@3':>7}{'R@5':>7}{'MRR':>7}{'질문':>5}")
    for group, methods in summary.items():
        for method, m in methods.items():
            print(f"{group:<16}{method:<9}{m['r@3']:>7.3f}{m['r@5']:>7.3f}{m['mrr']:>7.3f}{m['n']:>5}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--keyword-only", action="store_true")
    p.add_argument("--label", default="run")
    args = p.parse_args()
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    vectors, tokens = None, 0
    if not args.keyword_only:
        vectors, tokens = embed_all([d["text"] for d in cases["docs"]] + [q["query"] for q in cases["queries"]])
    rows = score(cases, vectors)
    summary = summarize(rows)
    print_summary(summary)
    print(f"\n임베딩 모델 {EMBED_MODEL if vectors else '-'} · 새로 부른 토큰 {tokens}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"retrieval-{args.label}-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
