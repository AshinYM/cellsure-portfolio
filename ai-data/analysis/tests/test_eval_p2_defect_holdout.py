"""P2 논리 결함·회수시점 확인 세트 채점기(`eval_p2_defect_holdout.py`) 단위 테스트 (담당 A, CELL-207).

100% 오프라인 Mock LLMClient로 검증하며 실제 OpenAI API를 호출하지 않는다.
합성 테스트 데이터와 해시·비중복 검증만 수행하며 `p2_f5_eval_holdout/`은 열지 않는다.
"""
from __future__ import annotations

import ast
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import openai
from pydantic import BaseModel
import pytest

import eval_p2_defect_holdout as scorer
from llm_client import LLMBudgetExceeded, LLMClient
from reconcile import LabelingProtocolError, defect_prompt_sha256, prompt_and_fewshot_sha256

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
EOK = 100_000


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_synthetic_holdout(
    tmp_path: Path,
    cases: list[dict[str, Any]],
    expected: list[dict[str, Any]],
) -> dict[str, str]:
    cases_bytes = json.dumps(cases, ensure_ascii=False, indent=2).encode("utf-8")
    exp_bytes = json.dumps(expected, ensure_ascii=False, indent=2).encode("utf-8")
    (tmp_path / "cases.json").write_bytes(cases_bytes)
    (tmp_path / "expected.json").write_bytes(exp_bytes)
    hashes = {
        "cases.json": _sha256_bytes(cases_bytes),
        "expected.json": _sha256_bytes(exp_bytes),
    }
    manifest = "\n".join(f"{digest}  {name}" for name, digest in hashes.items()) + "\n"
    (tmp_path / "MANIFEST.sha256").write_text(manifest, encoding="utf-8")
    return hashes


def _mock_llm(
    responses: list[dict[str, Any]],
    *,
    max_calls: int = 30,
    max_retries: int = 2,
) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=max_calls, max_retries=max_retries)


def _sample_case(
    case_id: str,
    text: str,
    target_gap: int = 1 * EOK,
    account_name: str = "판관비",
    sheet_type: str = "OPEX",
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "account_name": account_name,
        "sheet_type": sheet_type,
        "target_gap_krw_thousand": target_gap,
        "text": text,
    }


def _sample_expected(case_id: str, defects: list[str], category: str = "syn") -> dict[str, Any]:
    return {"case_id": case_id, "expected_defects": defects, "category": category}


def _defect_resp(quote: str, *, taut: bool = False, vague: bool = False, reason: str = "근거") -> dict[str, Any]:
    return {"evidence_quote": quote, "is_tautology": taut, "is_vague_cause": vague, "reasoning": reason}


def _make_score(case_id: str, exp: tuple[str, ...], pred: tuple[str, ...]) -> scorer.DefectCaseScore:
    return scorer.DefectCaseScore(
        case_id=case_id, expected_defects=exp, predicted_defects=pred,
        exact_match=set(exp) == set(pred), labeling_calls=0, defect_calls=1,
    )


def _report_from_scores(scores: list[scorer.DefectCaseScore]) -> dict[str, Any]:
    return scorer._build_execute_report(
        scores=scores, total_cases=len(scores), aborted_reason=None,
        labeling_model="gpt-4o", defect_model="gpt-4o-mini",
        labeling_hash=scorer.EXPECTED_LABELING_PROMPT_SHA256,
        defect_hash=scorer.EXPECTED_DEFECT_PROMPT_SHA256,
        labeling_client=_mock_llm([]), defect_client=_mock_llm([]),
    )


def test_실제_결함_확인세트_해시_일치와_드라이런_및_기존_코퍼스_비중복을_검증한다() -> None:
    report = scorer.evaluate_holdout(execute=False)
    assert report["mode"] == "dry-run"
    assert report["hash_verified"] is True
    assert report["cases_count"] == 24
    assert report["defect_prompt_sha256"] == defect_prompt_sha256()
    assert report["defect_prompt_sha256_matches"] is True
    assert report["labeling_prompt_sha256"] == prompt_and_fewshot_sha256()
    assert report["labeling_prompt_sha256_matches"] is True
    assert report["pass_criteria_min_micro_f1"] == "0.90"

    # B 테스트 문장·Few-shot·기존 개발셋·history_13m·F6 세트와 문장 중복 0건
    cases = json.loads((scorer.HOLDOUT_DIR / "cases.json").read_text(encoding="utf-8"))
    expected = json.loads((scorer.HOLDOUT_DIR / "expected.json").read_text(encoding="utf-8"))
    assert len(cases) == len(expected) == 24
    assert [c["case_id"] for c in cases] == [e["case_id"] for e in expected]
    assert len({c["text"] for c in cases}) == 24
    for exp in expected:
        assert set(exp["expected_defects"]).issubset(set(scorer.ALL_DEFECT_CODES))

    reference_corpora = [
        (ANALYSIS_DIR / "tests" / "reconcile" / "test_reconcile_defect_detector.py").read_text(encoding="utf-8"),
        (ANALYSIS_DIR / "reconcile" / "defect_detector.py").read_text(encoding="utf-8"),
        (ANALYSIS_DIR / "mock_data" / "p2_f5_eval" / "cases.json").read_text(encoding="utf-8"),
        (ANALYSIS_DIR / "mock_data" / "history_13m" / "explanations.json").read_text(encoding="utf-8"),
        (ANALYSIS_DIR / "mock_data" / "p2_f6_eval" / "cases.json").read_text(encoding="utf-8"),
        (ANALYSIS_DIR / "mock_data" / "p2_f6_eval_holdout" / "cases.json").read_text(encoding="utf-8"),
        (ANALYSIS_DIR / "docs" / "research" / "03_p2_reconciliation_rag_audit.md").read_text(encoding="utf-8"),
    ]
    for case in cases:
        for corpus in reference_corpora:
            assert case["text"] not in corpus, f"문장 중복 발견: {case['case_id']}"


def test_합성_세트로_Micro_F1_2종_F1_결함별_지표와_원문_비노출을_검증한다(tmp_path: Path) -> None:
    cases = [
        _sample_case("SYN-01", "신규 설비 증설로 감가상각비가 증가했습니다.", 1 * EOK),
        _sample_case("SYN-02", "광고비가 연초 계획 대비 증가했습니다.", 1 * EOK),
        _sample_case("SYN-03", "기타 내부 사정으로 비용이 늘었습니다.", 1 * EOK),
        _sample_case("SYN-04", "장비 지연으로 2억 집행 이연됨.", -2 * EOK),
    ]
    expected = [
        _sample_expected("SYN-01", []),
        _sample_expected("SYN-02", ["동어반복_단순재진술"]),
        _sample_expected("SYN-03", ["원인불명_추상표현"]),
        _sample_expected("SYN-04", ["MISSING_RECOVERY_MONTH"]),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    labeling_llm = _mock_llm([{
        "items": [{
            "placeholder_id": "DOC_01:AMT_01", "structural_cue": "DOC_01:AMT_01 집행 이연됨",
            "direction": "DECREASE", "is_duplicate_or_subtotal": False,
            "parent_placeholder_id": None, "impact_nature": "시점차_이연", "expected_reversal_month": None,
        }],
    }])
    defect_llm = _mock_llm([
        _defect_resp("신규 설비 증설로", reason="구체 원인"),
        _defect_resp("광고비가 연초 계획 대비", taut=True, reason="동어반복"),
        _defect_resp("기타 내부 사정으로", vague=True, reason="원인불명"),
        _defect_resp("장비 지연으로", reason="구체 원인"),
    ])
    report = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=labeling_llm, defect_llm_client=defect_llm,
    )
    serialized = json.dumps(report, ensure_ascii=False)
    assert report["mode"] == "execute" and report["aborted_reason"] is None and report["passed"] is True
    assert report["overall_micro_f1"] == "1.0000" and report["logic_2_micro_f1"] == "1.0000"
    assert report["exact_match"] == "4/4" and report["failed_cases"] == []
    assert report["usage"]["labeling"]["calls"] == 1 and report["usage"]["defect"]["calls"] == 4
    assert "신규 설비 증설" not in serialized and "기타 내부 사정" not in serialized


def test_일부_오탐_미탐_시_Decimal_F1과_합격_여부를_정확히_계산한다(tmp_path: Path) -> None:
    cases = [
        _sample_case("SYN-01", "비용이 증가했습니다."),
        _sample_case("SYN-02", "기타 사정으로 변동."),
    ]
    expected = [
        _sample_expected("SYN-01", ["동어반복_단순재진술"]),
        _sample_expected("SYN-02", ["원인불명_추상표현"]),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    labeling_llm = _mock_llm([])
    defect_llm = _mock_llm([
        {"evidence_quote": "비용이 증가", "is_tautology": True, "is_vague_cause": True, "reasoning": "오탐 1"},
        {"evidence_quote": "기타 사정", "is_tautology": False, "is_vague_cause": False, "reasoning": "미탐 1"},
    ])
    report = scorer.evaluate_holdout(
        tmp_path,
        expected_sha256=hashes,
        execute=True,
        labeling_llm_client=labeling_llm,
        defect_llm_client=defect_llm,
    )
    # TP=1, FP=1, FN=1 → P=0.5, R=0.5, F1=0.5000 < 0.90 → passed=False
    assert report["passed"] is False
    assert report["overall_micro_f1"] == "0.5000"
    assert report["logic_2_micro_f1"] == "0.5000"
    assert report["exact_match"] == "0/2"
    assert len(report["failed_cases"]) == 2
    assert report["per_defect"]["동어반복_단순재진술"]["f1"] == "1.0000"
    assert report["per_defect"]["원인불명_추상표현"]["f1"] == "0.0000"
    assert report["per_defect"]["MISSING_RECOVERY_MONTH"]["f1"] == "1.0000"


def test_해시_SHA_상한_키_미설정은_API_호출_전에_거부한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        scorer.evaluate_holdout(tmp_path / "missing", execute=True)

    cases = [_sample_case("SYN-01", "비용이 증가했습니다.")]
    expected = [_sample_expected("SYN-01", ["동어반복_단순재진술"])]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    with pytest.raises(ValueError, match="MANIFEST"):
        scorer.evaluate_holdout(tmp_path, expected_sha256={**hashes, "cases.json": "0" * 64}, execute=False)

    with pytest.raises(ValueError, match="결함 프롬프트 SHA-256"):
        scorer.evaluate_holdout(
            tmp_path,
            expected_sha256=hashes,
            expected_defect_prompt_sha256="0" * 64,
            execute=True,
            labeling_llm_client=_mock_llm([]),
            defect_llm_client=_mock_llm([]),
        )

    with pytest.raises(ValueError, match="라벨링 프롬프트 SHA-256"):
        scorer.evaluate_holdout(
            tmp_path,
            expected_sha256=hashes,
            expected_labeling_prompt_sha256="0" * 64,
            execute=True,
            labeling_llm_client=_mock_llm([]),
            defect_llm_client=_mock_llm([]),
        )

    small_defect = _mock_llm([], max_calls=2, max_retries=2)
    with pytest.raises(ValueError, match="호출 상한"):
        scorer.evaluate_holdout(
            tmp_path,
            expected_sha256=hashes,
            execute=True,
            labeling_llm_client=_mock_llm([]),
            defect_llm_client=small_defect,
        )
    assert small_defect.usage_summary().calls == 0


def test_예산_초과와_APIError는_점수숨김으로_중단한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [_sample_case("SYN-01", "비용 1억 증가."), _sample_case("SYN-02", "기타 사정으로 비용 증가.")]
    expected = [_sample_expected("SYN-01", ["동어반복_단순재진술"]), _sample_expected("SYN-02", ["원인불명_추상표현"])]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    def _budget_boom(*args: Any, **kwargs: Any) -> Any:
        raise LLMBudgetExceeded("secret budget")

    monkeypatch.setattr(scorer, "reconcile_explanation", _budget_boom)
    aborted = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=_mock_llm([]), defect_llm_client=_mock_llm([]),
    )
    assert aborted["aborted_reason"] == "LLMBudgetExceeded" and aborted["scores_withheld"] is True
    assert "overall_micro_f1" not in aborted and "failed_cases" not in aborted
    assert "secret budget" not in json.dumps(aborted, ensure_ascii=False)

    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    api_err = openai.AuthenticationError("secret api key", response=httpx.Response(401, request=req), body=None)

    def _api_boom(*args: Any, **kwargs: Any) -> Any:
        try:
            raise api_err
        except openai.APIError as exc:
            raise LabelingProtocolError("ENVELOPE_ERROR", "auth fail") from exc

    monkeypatch.setattr(scorer, "reconcile_explanation", _api_boom)
    aborted_api = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=_mock_llm([]), defect_llm_client=_mock_llm([]),
    )
    assert aborted_api["aborted_reason"] == "api_error:AuthenticationError"
    assert aborted_api["scores_withheld"] is True
    assert "secret api key" not in json.dumps(aborted_api, ensure_ascii=False)


def test_일반_예외는_에러태그만_기록후_계속한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [_sample_case("SYN-01", "비용 1억 증가."), _sample_case("SYN-02", "기타 사정으로 비용 증가.")]
    expected = [_sample_expected("SYN-01", ["동어반복_단순재진술"]), _sample_expected("SYN-02", ["원인불명_추상표현"])]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    orig = scorer.reconcile_explanation

    def _runtime_on_first(raw_text: str, *args: Any, **kwargs: Any) -> Any:
        if "1억" in raw_text:
            raise RuntimeError("민감한 에러 원문")
        return orig(raw_text, *args, **kwargs)

    monkeypatch.setattr(scorer, "reconcile_explanation", _runtime_on_first)
    continued = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=_mock_llm([]),
        defect_llm_client=_mock_llm([_defect_resp("기타 사정", vague=True, reason="추상")]),
    )
    assert continued["aborted_reason"] is None and continued["evaluated_cases"] == 2
    assert continued["error_count"] == 1
    assert continued["passed"] is False
    assert continued["failed_cases"][0]["error"] == "error:RuntimeError"
    assert continued["failed_cases"][0]["predicted_defects"] == ()
    assert continued["failed_cases"][0]["exact_match"] is False
    assert "민감한 에러 원문" not in json.dumps(continued, ensure_ascii=False)

    errored_high_f1 = _report_from_scores([
        scorer.DefectCaseScore("E1", (), (), False, 0, 0, error="error:RuntimeError"),
        scorer.DefectCaseScore("E2", ("원인불명_추상표현",), ("원인불명_추상표현",), True, 0, 1),
    ])
    assert errored_high_f1["overall_micro_f1"] == "1.0000"
    assert errored_high_f1["error_count"] == 1
    assert errored_high_f1["passed"] is False


def test_채점기_AST_가드_및_CLI_드라이런을_검증한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    src = Path(scorer.__file__).read_text(encoding="utf-8")
    assert len(src.splitlines()) < 800
    tree = ast.parse(src)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.While)
        if isinstance(node, ast.FunctionDef):
            assert node.end_lineno is not None
            assert (node.end_lineno - node.lineno + 1) < 50, node.name
        elif isinstance(node, ast.Constant) and isinstance(node.value, float):
            pytest.fail(f"float 리터럴 금지: {node.value!r}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("reconcile."), node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("reconcile."), alias.name

    cases = [_sample_case("SYN-01", "비용이 증가했습니다.")]
    expected = [_sample_expected("SYN-01", ["동어반복_단순재진술"])]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    monkeypatch.setattr(scorer, "HOLDOUT_DIR", tmp_path)
    monkeypatch.setattr(scorer, "HOLDOUT_EXPECTED_SHA256", hashes)
    assert scorer.main([]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "dry-run"
    assert payload["hash_verified"] is True
    assert payload["cases_count"] == 1


def test_건수_순서_불일치와_라벨링상한_부족을_거부한다(tmp_path: Path) -> None:
    cases = [_sample_case("SYN-01", "비용이 증가했습니다.")]
    bad_count_hashes = _write_synthetic_holdout(tmp_path, cases, [])
    with pytest.raises(ValueError, match="건수"):
        scorer.evaluate_holdout(tmp_path, expected_sha256=bad_count_hashes, execute=False)

    bad_id_hashes = _write_synthetic_holdout(tmp_path, cases, [_sample_expected("SYN-99", [])])
    with pytest.raises(ValueError, match="case_id"):
        scorer.evaluate_holdout(
            tmp_path, expected_sha256=bad_id_hashes, execute=True,
            labeling_llm_client=_mock_llm([]), defect_llm_client=_mock_llm([]),
        )

    hashes = _write_synthetic_holdout(tmp_path, cases, [_sample_expected("SYN-01", ["동어반복_단순재진술"])])
    small_lbl = _mock_llm([], max_calls=2, max_retries=2)
    with pytest.raises(ValueError, match="라벨링 LLM 호출 상한"):
        scorer.evaluate_holdout(
            tmp_path, expected_sha256=hashes, execute=True,
            labeling_llm_client=small_lbl, defect_llm_client=_mock_llm([]),
        )


def test_프로토콜오류_직접APIError와_기본클라이언트_설정을_검증한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [_sample_case("SYN-01", "비용이 증가했습니다.")]
    hashes = _write_synthetic_holdout(tmp_path, cases, [_sample_expected("SYN-01", ["동어반복_단순재진술"])])

    monkeypatch.setattr(
        scorer, "reconcile_explanation",
        lambda *a, **kw: (_ for _ in ()).throw(LabelingProtocolError("ENVELOPE_REFUSAL", "refused")),
    )
    proto_rep = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=_mock_llm([]), defect_llm_client=_mock_llm([]),
    )
    assert proto_rep["aborted_reason"] is None
    assert proto_rep["failed_cases"][0]["error"] == "protocol_error:ENVELOPE_REFUSAL"

    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    rate_err = openai.RateLimitError("rate limited", response=httpx.Response(429, request=req), body=None)
    monkeypatch.setattr(scorer, "reconcile_explanation", lambda *a, **kw: (_ for _ in ()).throw(rate_err))
    api_rep = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=_mock_llm([]), defect_llm_client=_mock_llm([]),
    )
    assert api_rep["aborted_reason"] == "api_error:RateLimitError" and api_rep["scores_withheld"] is True

    monkeypatch.undo()
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder-not-real")
    created: list[dict[str, Any]] = []

    def _fake_ctor(**kwargs: Any) -> LLMClient:
        created.append(kwargs)
        return _mock_llm([_defect_resp("비용이 증가", taut=True, reason="동어반복")], max_calls=kwargs["max_calls"])

    monkeypatch.setattr(scorer, "LLMClient", _fake_ctor)
    rep = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True)
    assert rep["passed"] is True
    assert created[0]["max_calls"] == 72 and created[1]["max_calls"] == 72
    assert created[1]["max_tokens"] == 256 and created[1]["timeout_seconds"] == 15


def test_합격선_정확히_0점9000은_통과하고_미만은_불합격한다() -> None:
    code = "동어반복_단순재진술"
    # 19 positives: TP=18, FN=1, FP=3 → F1 = 36/40 = 0.9000 → passed=True
    pass_scores = (
        [_make_score(f"TP-{i}", (code,), (code,)) for i in range(18)]
        + [_make_score("FN-0", (code,), ())]
        + [_make_score(f"FP-{i}", (), (code,)) for i in range(3)]
    )
    rep_pass = _report_from_scores(pass_scores)
    assert rep_pass["overall_micro_f1"] == "0.9000"
    assert rep_pass["passed"] is True

    # 19 positives: TP=17, FN=2, FP=3 → F1 < 0.9000 → passed=False
    fail_scores = (
        [_make_score(f"TP-{i}", (code,), (code,)) for i in range(17)]
        + [_make_score(f"FN-{i}", (code,), ()) for i in range(2)]
        + [_make_score(f"FP-{i}", (), (code,)) for i in range(3)]
    )
    rep_fail = _report_from_scores(fail_scores)
    assert Decimal(rep_fail["overall_micro_f1"]) < Decimal("0.9000")
    assert rep_fail["passed"] is False


def test_결함별_Precision과_Recall을_FP와_FN으로_분리_검증한다() -> None:
    taut = "동어반복_단순재진술"
    vague = "원인불명_추상표현"
    scores = [
        _make_score("S-01", (taut,), (taut,)),
        _make_score("S-02", (), (taut,)),       # taut FP only
        _make_score("S-03", (vague,), (vague,)),
        _make_score("S-04", (vague,), ()),      # vague FN only
    ]
    rep = _report_from_scores(scores)
    taut_m = rep["per_defect"][taut]
    vague_m = rep["per_defect"][vague]
    assert taut_m["fp"] == 1 and taut_m["fn"] == 0
    assert Decimal(taut_m["precision"]) < Decimal("1") and taut_m["recall"] == "1.0000"
    assert vague_m["fp"] == 0 and vague_m["fn"] == 1
    assert vague_m["precision"] == "1.0000" and Decimal(vague_m["recall"]) < Decimal("1")


def test_회수시점_누락만_오답이면_논리2종_F1은_1이고_전체_F1은_1미만이다() -> None:
    scores = [
        _make_score("S-01", ("동어반복_단순재진술",), ("동어반복_단순재진술",)),
        _make_score("S-02", ("원인불명_추상표현",), ("원인불명_추상표현",)),
        _make_score("S-03", ("MISSING_RECOVERY_MONTH",), ()),
    ]
    rep = _report_from_scores(scores)
    assert rep["logic_2_micro_f1"] == "1.0000"
    assert Decimal(rep["overall_micro_f1"]) < Decimal("1")


def test_결함_클라이언트_호출상한_부족_거부와_check_dry_run_사전호출을_검증한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [_sample_case("SYN-01", "비용이 증가했습니다."), _sample_case("SYN-02", "기타 사정으로 변동.")]
    expected = [_sample_expected("SYN-01", ["동어반복_단순재진술"]), _sample_expected("SYN-02", ["원인불명_추상표현"])]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    # n_cases=2, max_retries=2 → 필요 상한 6 > max_calls=5 → ValueError
    short_dfc = _mock_llm([], max_calls=5, max_retries=2)
    with pytest.raises(ValueError, match="결함 판정 LLM 호출 상한"):
        scorer.evaluate_holdout(
            tmp_path, expected_sha256=hashes, execute=True,
            labeling_llm_client=_mock_llm([], max_calls=6, max_retries=2),
            defect_llm_client=short_dfc,
        )

    valid_dfc = _mock_llm(
        [_defect_resp("비용이 증가", taut=True), _defect_resp("기타 사정", vague=True)],
        max_calls=6, max_retries=2,
    )
    dry_run_calls: list[tuple[int, int, bool]] = []
    orig_check = valid_dfc.check_dry_run

    def _spy_check(total_cases: int, max_calls: int, *, confirm_over_threshold: bool = False) -> Any:
        dry_run_calls.append((total_cases, max_calls, confirm_over_threshold))
        return orig_check(total_cases, max_calls, confirm_over_threshold=confirm_over_threshold)

    monkeypatch.setattr(valid_dfc, "check_dry_run", _spy_check)
    scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True,
        labeling_llm_client=_mock_llm([], max_calls=6, max_retries=2),
        defect_llm_client=valid_dfc,
    )
    assert dry_run_calls == [(2, 6, True)]


def test_evaluate_holdout이_defect_model과_defect_llm_client를_전달한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [_sample_case("SYN-01", "신규 설비 증설로 비용이 증가했습니다.")]
    expected = [_sample_expected("SYN-01", [])]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    lbl = _mock_llm([])
    dfc = _mock_llm([])
    captured_kwargs: list[dict[str, Any]] = []

    def _spy_reconcile(*args: Any, **kwargs: Any) -> tuple[Any, Any]:
        captured_kwargs.append(kwargs)
        return None, SimpleNamespace(followup_questions=())

    monkeypatch.setattr(scorer, "reconcile_explanation", _spy_reconcile)
    rep = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, defect_model="custom-defect-model",
        execute=True, labeling_llm_client=lbl, defect_llm_client=dfc,
    )
    assert rep["passed"] is True and len(captured_kwargs) == 1
    assert captured_kwargs[0]["defect_model"] == "custom-defect-model"
    assert captured_kwargs[0]["defect_llm_client"] is dfc
    assert captured_kwargs[0]["defect_llm_client"] is not lbl


def test_결함_확인세트_1회_실행_결과_기록_JSON과_README_무결성_및_원문_비노출을_검증한다() -> None:
    record_path = scorer.HOLDOUT_DIR / "recorded_runs_defect_holdout.json"
    readme_raw = (scorer.HOLDOUT_DIR / "README.md").read_text(encoding="utf-8")
    raw = record_path.read_text(encoding="utf-8")
    data = json.loads(raw)

    pre, run, summary = data["pre_registration"], data["holdout_run"], data["result_summary"]
    assert pre["execution_commit"] == "13aac13db1bd657caccd5a006b22fc8ca547324e"
    assert pre["executed_at_kst"] and pre["approved_by"]
    assert pre["labeling_prompt_sha256"] == scorer.EXPECTED_LABELING_PROMPT_SHA256
    assert pre["defect_prompt_sha256"] == scorer.EXPECTED_DEFECT_PROMPT_SHA256
    assert pre["holdout_verification"]["expected_files_sha256"] == dict(scorer.HOLDOUT_EXPECTED_SHA256)
    assert len(pre["limitations"]) == 3

    assert run["mode"] == "execute" and run["hash_verified"] is True and run["passed"] is True
    assert run["error_count"] == 0 and run["aborted_reason"] is None
    assert run["overall_micro_f1"] == "0.9189" and run["logic_2_micro_f1"] == "0.9032"
    assert run["exact_match"] == "21/24"
    assert [c["case_id"] for c in run["failed_cases"]] == ["DEF-H06", "DEF-H13", "DEF-H21"]
    assert run["usage"]["labeling"]["calls"] == 11 and run["usage"]["labeling"]["prompt_tokens"] == 24605
    assert run["usage"]["defect"]["calls"] == 24 and run["usage"]["defect"]["prompt_tokens"] == 48348
    assert run["usage"]["total_estimated_cost_usd"] == "0.079100"

    assert summary["holdout_consumed"] is True
    assert summary["contamination_sensitivity_check"]["overall_3_micro"]["f1"] == "0.9231"
    assert summary["contamination_sensitivity_check"]["logic_2_micro"]["f1"] == "0.9000"
    assert "DEF-H13" in summary["known_weaknesses"]["tautology_recall"]
    assert "OPENAI_API_KEY" not in raw and "sk-" not in raw
    assert "OPENAI_API_KEY" not in readme_raw and "sk-" not in readme_raw

    # cases.json 원문 문장이 기록 JSON·README에 유출되지 않았는지 검증
    cases = json.loads((scorer.HOLDOUT_DIR / "cases.json").read_text(encoding="utf-8"))
    for case in cases:
        text = case["text"].strip()
        assert text not in raw and text not in readme_raw


def test_README_4장_수치가_기록_JSON과_일치한다() -> None:
    data = json.loads((scorer.HOLDOUT_DIR / "recorded_runs_defect_holdout.json").read_text(encoding="utf-8"))
    readme_raw = (scorer.HOLDOUT_DIR / "README.md").read_text(encoding="utf-8")
    assert "## 4." in readme_raw
    sec4 = readme_raw.split("## 4.", 1)[1]

    pre, run, summary = data["pre_registration"], data["holdout_run"], data["result_summary"]
    contam = summary["contamination_sensitivity_check"]
    lbl_u, def_u = run["usage"]["labeling"], run["usage"]["defect"]
    total_calls = lbl_u["calls"] + def_u["calls"]
    total_prompt = f"{lbl_u['prompt_tokens'] + def_u['prompt_tokens']:,}"
    total_comp = f"{lbl_u['completion_tokens'] + def_u['completion_tokens']:,}"

    required_tokens = [
        run["overall_micro_f1"],
        run["logic_2_micro_f1"],
        run["exact_match"],
        contam["overall_3_micro"]["f1"],
        contam["logic_2_micro"]["f1"],
        str(total_calls),
        total_prompt,
        total_comp,
        run["usage"]["total_estimated_cost_usd"],
        pre["execution_commit"],
        pre["executed_at_kst"],
        pre["completed_at_kst"],
    ]
    for code in scorer.ALL_DEFECT_CODES:
        metrics = run["per_defect"][code]
        required_tokens.extend([metrics["precision"], metrics["recall"], metrics["f1"]])

    for token in required_tokens:
        assert token in sec4, f"README 4장에 기록 JSON 수치 누락: {token}"
