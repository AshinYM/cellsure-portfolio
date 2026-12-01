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
    called = {"run_id": None}

    def _fake_exec(_dataset, *, max_calls: int, run_id: str) -> int:
        called["run_id"] = run_id
        return 0

    monkeypatch.setattr(harness, "_execute_live_harness", _fake_exec)
    exit_code = harness_main(["--mode", "live", "--execute", "--run-id", "run-mock"])
    assert exit_code == 0
    assert called["run_id"] == "run-mock"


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
