"""운영 모델 비교 측정 스크립트 오프라인 테스트(실제 API 0회)."""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from typing import Any

import pytest

import eval_model_compare as compare
from contracts import ImpactNature, ReasonTag
from eval_p1_models import load_eval_dataset
from reason_tagger_cluster import ENV_MONTHLY_EVENT_HINT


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


def test_모델_비교는_월간_상위_사건_지시와_무관하게_기록한_해시의_프롬프트를_쓴다(monkeypatch) -> None:
    monkeypatch.delenv(ENV_MONTHLY_EVENT_HINT, raising=False)
    docs, expected = _ordered_expected()
    fake = _FakeOpenAI(expected)

    compare.run_model("gpt-4o-mini", docs, expected, fake)

    systems = {msg["content"] for kw in fake.kwargs for msg in kw["messages"] if msg["role"] == "system"}
    assert systems == {compare.TITLED_TAGGING_SYSTEM_PROMPT}
    assert compare._prompt_sha256() == hashlib.sha256(systems.pop().encode("utf-8")).hexdigest()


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


# ---------- P1 확인 세트 v2 (12/2 결정 조합 1회 확인) ----------
def _holdout_fake() -> _FakeOpenAIWithEmbeddings:
    _, docs, expected = load_eval_dataset(compare.HOLDOUT_DIR)
    by_id = {row["doc_id"]: row for row in expected}
    return _FakeOpenAIWithEmbeddings([by_id[doc.doc_id] for doc in docs])


def test_확인_세트_사전_고정은_현재_코드_설정과_세트_해시가_같다(tmp_path) -> None:
    manifest = (compare.HOLDOUT_DIR / "MANIFEST.sha256").read_text(encoding="utf-8").split()

    compare.check_holdout_registration(tmp_path / "없는파일.json")

    assert dict(zip(manifest[1::2], manifest[0::2])) == compare.HOLDOUT_REGISTRATION["files_sha256"]


def test_확인_세트는_설정이_바뀌거나_이미_실행했으면_호출_전에_멈춘다(monkeypatch, tmp_path) -> None:
    done = tmp_path / "done.json"
    done.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="이미"):
        compare.check_holdout_registration(done)

    monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    with pytest.raises(ValueError, match="embedding_model"):
        compare.check_holdout_registration(tmp_path / "new.json")

    monkeypatch.delenv("OPENAI_EMBEDDING_MODEL")
    monkeypatch.setattr(compare, "TITLED_TAGGING_SYSTEM_PROMPT", "바뀐 프롬프트")
    with pytest.raises(ValueError, match="prompt_sha256"):
        compare.check_holdout_registration(tmp_path / "new.json")


def test_확인_세트_드라이런은_고정_조합만_3회_계획하고_다른_모델은_막는다(monkeypatch, capsys, tmp_path) -> None:
    monkeypatch.setattr(compare, "_openai_client", lambda: (_ for _ in ()).throw(AssertionError("API 호출")))
    monkeypatch.setattr(compare, "HOLDOUT_OUTPUT_PATH", tmp_path / "holdout.json")   # 커밋된 실제 결과와 분리

    assert compare.main(["--holdout"]) == 0
    plan = json.loads(capsys.readouterr().out.split("드라이런")[0])

    assert plan["models"] == ["gpt-5.4-mini"] and plan["use_embeddings"]
    assert plan["expected_calls_total"] == 3
    with pytest.raises(SystemExit):
        compare.main(["--holdout", "--models", "gpt-4o"])


def test_확인_세트_실행은_공식_경로에_사전_고정과_커밋을_남기고_두_번째_실행을_막는다(monkeypatch, tmp_path) -> None:
    fake = _holdout_fake()
    monkeypatch.setattr(compare, "_openai_client", lambda: fake)
    output = tmp_path / "holdout.json"
    monkeypatch.setattr(compare, "HOLDOUT_OUTPUT_PATH", output)

    assert compare.main(["--holdout", "--execute"]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))

    assert report["eval_dir"] == "p1_eval_holdout_v2"
    assert report["pre_registration"] == compare.HOLDOUT_REGISTRATION
    assert len(report["git"]["commit"]) == 40 and isinstance(report["git"]["analysis_dirty"], bool)
    assert [run["model"] for run in report["runs"]] == ["gpt-5.4-mini"]
    assert report["runs"][0]["score"]["passed"]
    with pytest.raises(ValueError, match="이미"):
        compare.main(["--holdout", "--execute"])


def test_확인_세트는_다른_결과_경로를_받지_않아_1회_고정을_우회할_수_없다(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(compare, "_openai_client", lambda: (_ for _ in ()).throw(AssertionError("API 호출")))
    monkeypatch.setattr(compare, "HOLDOUT_OUTPUT_PATH", tmp_path / "holdout.json")
    compare.HOLDOUT_OUTPUT_PATH.write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit):
        compare.main(["--holdout", "--execute", "--output", str(tmp_path / "other.json")])

    assert not (tmp_path / "other.json").exists()


def test_확인_세트는_API_오류로_채점_전에_멈추면_기록하지_않아_세트를_소진하지_않는다(monkeypatch, tmp_path) -> None:
    error = TimeoutError("일시 오류")
    _, docs, expected = load_eval_dataset(compare.HOLDOUT_DIR)
    monkeypatch.setattr(compare, "_openai_client", lambda: _FakeOpenAI(expected, fail_with=error))
    output = tmp_path / "holdout.json"
    monkeypatch.setattr(compare, "HOLDOUT_OUTPUT_PATH", output)

    assert compare.main(["--holdout", "--execute"]) == 1

    assert not output.exists()
    compare.check_holdout_registration(output)   # 다시 실행할 수 있다
