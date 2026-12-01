"""4.6.6(CELL-191) QnA 평가 하네스 LangSmith 합성 데이터 가드 및 기록 템플릿 테스트(실 API 호출 0회)."""
from __future__ import annotations

from pathlib import Path
import shutil

import pytest

import eval_qna_harness as harness
from eval_qna_harness import (
    DEFAULT_EVAL_DIR,
    DEFAULT_MANIFEST_SHA256,
    build_live_run_config_template,
    main as harness_main,
)


def test_langsmith_guard_blocks_non_default_eval_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """(a) LANGSMITH_TRACING=true + 다른 eval_dir이면 즉시 거부·종료(exit 1)한다."""
    other_dir = tmp_path / "other_eval"
    shutil.copytree(DEFAULT_EVAL_DIR, other_dir)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    executed = {"called": False}
    monkeypatch.setattr(harness, "_execute_live_harness", lambda *a, **kw: executed.update(called=True) or 0)

    exit_code = harness_main(["--mode", "live", "--eval-dir", str(other_dir), "--execute"])
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "[BLOCKED]" in out
    assert executed["called"] is False


def test_langsmith_guard_blocks_mismatched_manifest_sha256(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """기본 폴더여도 MANIFEST.sha256 파일 자체의 해시가 고정 상수와 다르면 거부한다."""
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(harness, "_manifest_file_sha256", lambda _d: "0" * 64)
    executed = {"called": False}
    monkeypatch.setattr(harness, "_execute_live_harness", lambda *a, **kw: executed.update(called=True) or 0)

    exit_code = harness_main(["--mode", "live", "--execute"])
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "[BLOCKED]" in out
    assert executed["called"] is False


def test_langsmith_guard_allows_default_eval_dir_when_tracing_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(b) 기본 폴더(qna_eval_v1) + 고정 MANIFEST 해시 + 추적 켜짐이면 가드를 통과한다."""
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    called: dict[str, object] = {"run_id": None, "eval_dir": None}

    def _fake_exec(_dataset, *, max_calls: int, run_id: str, eval_dir: Path = DEFAULT_EVAL_DIR) -> int:
        called["run_id"] = run_id
        called["eval_dir"] = eval_dir
        return 0

    monkeypatch.setattr(harness, "_execute_live_harness", _fake_exec)
    exit_code = harness_main(["--mode", "live", "--execute", "--run-id", "run-mock"])
    assert exit_code == 0
    assert called["run_id"] == "run-mock"
    assert called["eval_dir"] == DEFAULT_EVAL_DIR


def test_langsmith_guard_not_applied_when_tracing_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """(c) LANGSMITH_TRACING 꺼짐이면 다른 eval_dir이어도 가드가 적용되지 않는다."""
    other_dir = tmp_path / "other_eval"
    shutil.copytree(DEFAULT_EVAL_DIR, other_dir)
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)

    exit_code = harness_main(["--mode", "live", "--eval-dir", str(other_dir)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "[DRY-RUN]" in out
    assert "[BLOCKED]" not in out


def test_build_live_run_config_template_includes_eval_dir_and_manifest_hash() -> None:
    """향후 실행 기록 템플릿은 eval_dir(상대 경로)과 MANIFEST 파일 SHA-256을 포함한다."""
    tpl = build_live_run_config_template(run_id="run-next")
    assert tpl["run_id"] == "run-next"
    assert tpl["eval_dir"] == "ai-data/analysis/mock_data/qna_eval_v1"
    assert tpl["manifest_file_sha256"] == DEFAULT_MANIFEST_SHA256
    assert "/Users/" not in str(tpl)


def test_build_live_run_config_template_records_actual_eval_dir(tmp_path: Path) -> None:
    """--eval-dir가 저장소 안이면 실제 상대 경로, 밖이면 절대 경로 없이 external:<폴더명>으로 기록한다."""
    in_repo = DEFAULT_EVAL_DIR.parent.parent / "tests" / "qna"
    assert harness._describe_eval_dir(in_repo) == "ai-data/analysis/tests/qna"
    outside = tmp_path / "qna_eval_v1"
    shutil.copytree(DEFAULT_EVAL_DIR, outside)
    tpl = build_live_run_config_template(run_id="run-ext", eval_dir=outside)
    assert tpl["eval_dir"] == "external:qna_eval_v1"
    assert str(tmp_path) not in str(tpl)
    assert tpl["manifest_file_sha256"] == DEFAULT_MANIFEST_SHA256


def test_execute_live_harness_prints_run_config_before_llm_client(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """_execute_live_harness는 LLMClient 생성 직전에 [RUN_CONFIG] JSON 한 줄을 출력한다."""
    import json
    from unittest.mock import MagicMock

    events: list[str] = []
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    orig_build = harness.build_live_run_config_template

    def _spy_build(*, run_id: str, eval_dir: Path = DEFAULT_EVAL_DIR) -> dict[str, object]:
        events.append("run_config")
        return orig_build(run_id=run_id, eval_dir=eval_dir)

    class _FakeLLMClient:
        def __init__(self, *args, **kwargs) -> None:
            events.append("llm_client")

        def usage_summary(self):
            return MagicMock(llm_model="gpt-4o", embedding_model="text-embedding-3-large", calls=0, prompt_tokens=0, completion_tokens=0, estimated_cost_usd="0")

    monkeypatch.setattr(harness, "build_live_run_config_template", _spy_build)
    monkeypatch.setattr(harness, "LLMClient", _FakeLLMClient)
    monkeypatch.setattr(harness, "build_eval_vector_store", lambda *a, **kw: MagicMock())
    fake_report = MagicMock(all_gates_passed=True)
    monkeypatch.setattr(harness, "run_qna_eval_suite", lambda *a, **kw: (fake_report, {}))
    monkeypatch.setattr(harness, "format_report_summary", lambda *a, **kw: "SUMMARY")

    dataset = harness.load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    exit_code = harness._execute_live_harness(dataset, max_calls=10, run_id="run-test", eval_dir=DEFAULT_EVAL_DIR)
    out = capsys.readouterr().out
    assert exit_code == 0
    assert events == ["run_config", "llm_client"]
    cfg_line = next(line for line in out.splitlines() if line.startswith("[RUN_CONFIG] "))
    parsed = json.loads(cfg_line.removeprefix("[RUN_CONFIG] "))
    assert parsed == {
        "eval_dir": "ai-data/analysis/mock_data/qna_eval_v1",
        "manifest_file_sha256": DEFAULT_MANIFEST_SHA256,
        "run_id": "run-test",
    }
    assert "/Users/" not in cfg_line and "OPENAI_API_KEY" not in cfg_line


def test_guard_failure_blocks_both_run_config_and_llm_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """가드 실패 시 [RUN_CONFIG] 출력과 LLMClient 생성이 모두 발생하지 않는다."""
    other_dir = tmp_path / "other_eval"
    shutil.copytree(DEFAULT_EVAL_DIR, other_dir)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    llm_created = {"called": False}

    def _boom_client(*args, **kwargs):
        llm_created["called"] = True
        raise AssertionError("LLMClient must not be created when guard blocks")

    monkeypatch.setattr(harness, "LLMClient", _boom_client)
    exit_code = harness_main(["--mode", "live", "--eval-dir", str(other_dir), "--execute"])
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "[BLOCKED]" in out
    assert "[RUN_CONFIG]" not in out
    assert llm_created["called"] is False
