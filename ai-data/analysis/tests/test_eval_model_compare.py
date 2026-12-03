"""운영 모델 비교 측정 스크립트 오프라인 테스트(실제 API 0회)."""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import eval_model_compare as compare
from contracts import ImpactNature, ReasonTag
from eval_p1_models import load_eval_dataset


class _FakeOpenAI:
    """정답표대로 태깅을 돌려주는 가짜 OpenAI 클라이언트. 받은 인자를 기록한다."""

    def __init__(self, expected: list[dict[str, Any]], *, fail_with: Exception | None = None) -> None:
        self.expected = expected
        self.fail_with = fail_with
        self.kwargs: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=self._parse)))

    def _parse(self, **kwargs: Any) -> Any:
        self.kwargs.append(kwargs)
        if self.fail_with is not None:
            raise self.fail_with
        batch = json.loads(kwargs["messages"][-1]["content"])
        items = [self._item(row["doc_id"]) for row in batch]
        parsed = kwargs["response_format"].model_validate({"items": items})
        usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=500,
                                completion_tokens_details=SimpleNamespace(reasoning_tokens=7))
        return SimpleNamespace(usage=usage, choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(parsed=parsed, refusal=None))])

    def _item(self, temp_id: str) -> dict[str, Any]:
        exp = self.expected[int(temp_id.removeprefix("DOC_")) - 1]
        followup = exp["expected_needs_followup"]
        return {
            "doc_id": temp_id, "evidence_quote": "근거", "normalized_cause": exp["expected_cluster_group"] or exp["doc_id"],
            "primary_tag": ReasonTag[exp["expected_primary_tag"]],
            "impact_nature": ImpactNature[exp["expected_impact_nature"]],
            "needs_followup": followup, "followup_reason": "근거 부족" if followup else None,
            "short_title": "원인",
        }


def _ordered_expected() -> tuple[list, list[dict[str, Any]]]:
    _, docs, expected = load_eval_dataset()
    by_id = {row["doc_id"]: row for row in expected}
    return docs, [by_id[doc.doc_id] for doc in docs]


def test_운영과_같은_토큰_이름으로_보내고_지연_추론토큰_비용을_남긴다() -> None:
    docs, expected = _ordered_expected()
    fake = _FakeOpenAI(expected)

    run = compare.run_model("gpt-5.4-mini", docs, expected, fake)

    assert len(fake.kwargs) == 2
    assert all("max_tokens" not in kw and kw["max_completion_tokens"] == 3000 for kw in fake.kwargs)
    assert all(kw["temperature"] == 0.0 for kw in fake.kwargs)
    assert run["score"]["primary_tag_accuracy"] == 1.0
    assert run["primary_tag_misses"] == []
    assert run["timing"]["max_reasoning_tokens"] == 7
    # 2회 × (1000 × 0.75 + 500 × 4.50) / 1M
    assert run["estimated_cost_usd"] == "0.006000"


def test_모델_실패는_본문_없이_종류만_기록하고_예외를_삼킨다() -> None:
    docs, expected = _ordered_expected()
    error = ValueError("응답 본문이 섞인 메시지")
    error.status_code = 400

    run = compare.run_model("gpt-4o", docs, expected, _FakeOpenAI(expected, fail_with=error))

    assert run["error"] == {"type": "ValueError", "status_code": 400, "code": None, "param": None}
    assert "score" not in run
    assert "응답 본문" not in json.dumps(run, ensure_ascii=False)


def test_드라이런은_API를_부르지_않고_10회_초과면_확인을_요구한다(monkeypatch, capsys) -> None:
    monkeypatch.setattr(compare, "_openai_client", lambda: (_ for _ in ()).throw(AssertionError("API 호출")))

    assert compare.main([]) == 0
    plan = compare.dry_run_plan(20, compare.MODELS, 2)

    assert "드라이런" in capsys.readouterr().out
    assert plan["expected_calls_total"] == 12 and plan["requires_confirmation"]
    assert not compare.dry_run_plan(20, compare.MODELS, 1)["requires_confirmation"]


class _FakeOpenAIWithEmbeddings(_FakeOpenAI):
    """정답 그룹이 같으면 같은 벡터를 돌려주는 가짜 임베딩. 입력 순서 = 문서 순서."""

    def __init__(self, expected: list[dict[str, Any]]) -> None:
        super().__init__(expected)
        self.embedding_inputs: list[list[str]] = []
        self.embeddings = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any) -> Any:
        self.embedding_inputs.append(kwargs["input"])
        keys = [row["expected_cluster_group"] or row["doc_id"] for row in self.expected]
        slots = {key: i for i, key in enumerate(dict.fromkeys(keys))}
        vectors = [[1.0 if j == slots[key] else 0.0 for j in range(len(slots))] for key in keys]
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=200),
                               data=[SimpleNamespace(index=i, embedding=v) for i, v in enumerate(vectors)])


def test_임베딩_켬은_같은_태깅을_태그만으로도_묶어_두_점수를_남긴다() -> None:
    docs, expected = _ordered_expected()
    fake = _FakeOpenAIWithEmbeddings(expected)

    run = compare.run_model("gpt-4o-mini", docs, expected, fake, use_embeddings=True)

    assert len(fake.kwargs) == 2 and len(fake.embedding_inputs) == 1
    assert run["use_embeddings"] and run["embedding_tokens"] == 200
    assert run["score"]["false_merges"] == 0
    # 함정쌍은 태그가 같아 태그만으로 묶으면 잘못 묶인다
    assert run["score_tag_only_same_tags"]["false_merges"] > 0
    # 2회 × (1000 × 0.15 + 500 × 0.60) / 1M + 200 × 0.13 / 1M
    assert run["estimated_cost_usd"] == "0.000926"
    assert compare.dry_run_plan(20, compare.MODELS, 1, use_embeddings=True)["expected_calls_total"] == 9
