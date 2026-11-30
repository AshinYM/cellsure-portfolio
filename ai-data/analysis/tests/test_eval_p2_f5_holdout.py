"""P2 F5 확인 세트 채점 스크립트(`eval_p2_f5_holdout.py`) 오프라인 단위 테스트 (담당 A, CELL-207).

실제 `mock_data/p2_f5_eval_holdout/cases.json`·`expected.json`은 절대 열지 않고,
MANIFEST 해시 일치 확인과 `tmp_path` 합성 픽스처·Mock LLMClient로만 검증한다.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest
from pydantic import BaseModel, ValidationError

import eval_p2_f5_holdout as scorer
from eval_p1_models import parse_sha256_manifest
from llm_client import LLMBudgetExceeded, LLMClient
from reconcile import LabelingProtocolError, prompt_and_fewshot_sha256

EOK = 100_000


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
        "cases.json": hashlib.sha256(cases_bytes).hexdigest(),
        "expected.json": hashlib.sha256(exp_bytes).hexdigest(),
    }
    manifest_text = "".join(f"{digest}  {name}\n" for name, digest in hashes.items())
    (tmp_path / "MANIFEST.sha256").write_text(manifest_text, encoding="utf-8")
    return hashes


def _sample_case(case_id: str, text: str, target_gap: int) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "category": "SYNTHETIC_TEST",
        "org_id": "ORG-SYN-01",
        "org_name": "합성사업부",
        "account_code": "ACC-SYN-01",
        "account_name": "판관비",
        "sheet_type": "OPEX",
        "year_month": "2026-10",
        "target_gap_krw_thousand": target_gap,
        "text": text,
    }


def _sample_expected(
    case_id: str,
    *,
    status: str,
    explained_sum: int,
    unexplained_gap: int,
    is_range_match: bool = False,
    has_approximate_item: bool = False,
    explained_min: int | None = None,
    explained_max: int | None = None,
    leaf_count: int = 0,
    subtotal_count: int = 0,
    unit_rej_count: int = 0,
    pct_ref_count: int = 0,
    sign_conflict: bool = False,
    llm_calls_zero: bool = False,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "status": status,
        "explained_sum": explained_sum,
        "unexplained_gap": unexplained_gap,
        "is_range_match": is_range_match,
        "has_approximate_item": has_approximate_item,
        "explained_min_krw_thousand": explained_min,
        "explained_max_krw_thousand": explained_max,
        "expected_leaf_count": leaf_count,
        "expected_subtotal_count": subtotal_count,
        "expected_unit_rejection_count": unit_rej_count,
        "expected_percent_reference_count": pct_ref_count,
        "expect_sign_direction_conflict": sign_conflict,
        "expect_llm_calls_zero": llm_calls_zero,
    }


def _mock_llm(responses: list[dict[str, Any]], *, max_calls: int = 20, max_retries: int = 2) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        return schema.model_validate(queue.pop(0))

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=max_calls, max_retries=max_retries)


def test_사전_고정_해시와_프롬프트_해시_및_호출_상한_상수가_일치한다() -> None:
    manifest = parse_sha256_manifest(scorer.HOLDOUT_DIR / "MANIFEST.sha256")
    assert manifest == dict(scorer.HOLDOUT_EXPECTED_SHA256)
    assert scorer.EXPECTED_LABELING_PROMPT_SHA256 == prompt_and_fewshot_sha256()
    assert scorer.HOLDOUT_MAX_LLM_CALLS == 54


def test_드라이런은_해시와_프롬프트_SHA를_검증하고_원문을_출력하지_않는다(tmp_path: Path) -> None:
    cases = [_sample_case("SYN-01", "비밀 원문 5억 증가", 5 * EOK)]
    expected = [_sample_expected("SYN-01", status="MATCHED", explained_sum=5 * EOK, unexplained_gap=0, leaf_count=1)]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    result = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=False)
    serialized = json.dumps(result, ensure_ascii=False)
    assert result["mode"] == "dry-run"
    assert result["hash_verified"] is True
    assert result["cases_count"] == 1
    assert result["min_api_calls_upper_bound"] == 1
    assert result["max_llm_calls_cap"] == 54
    assert result["prompt_sha256"] == prompt_and_fewshot_sha256()
    assert result["prompt_sha256_matches"] is True
    assert "비밀 원문" not in serialized

    mismatch = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, expected_prompt_sha256="0" * 64, execute=False,
    )
    assert mismatch["prompt_sha256_matches"] is False


@pytest.mark.parametrize(
    ("field_name", "wrong_value"),
    [
        ("status", "UNDER_EXPLAINED"),
        ("explained_sum", 19 * EOK),
        ("unexplained_gap", 1 * EOK),
        ("is_range_match", False),
        ("has_approximate_item", False),
        ("explained_min_krw_thousand", 17 * EOK),
        ("explained_max_krw_thousand", 23 * EOK),
        ("expected_unit_rejection_count", 0),
        ("expected_percent_reference_count", 0),
        ("expect_sign_direction_conflict", True),
        ("expect_llm_calls_zero", True),
    ],
)
def test_정확_일치_필수_11개_필드_각각의_단독_불일치를_정확히_잡는다(
    tmp_path: Path,
    field_name: str,
    wrong_value: Any,
) -> None:
    cases = [_sample_case("SYN-R1", "약 18~22억 증가, 단위 미상 3천, 전년 대비 5% 상승.", 20 * EOK)]
    base_exp = _sample_expected(
        "SYN-R1",
        status="MATCHED",
        explained_sum=20 * EOK,
        unexplained_gap=0,
        is_range_match=True,
        has_approximate_item=True,
        explained_min=18 * EOK,
        explained_max=22 * EOK,
        leaf_count=1,
        unit_rej_count=1,
        pct_ref_count=1,
        sign_conflict=False,
        llm_calls_zero=False,
    )
    wrong_exp = {**base_exp, field_name: wrong_value}
    hashes = _write_synthetic_holdout(tmp_path, cases, [wrong_exp])
    llm = _mock_llm([
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "약 DOC_01:AMT_01 증가",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": None,
                    "impact_nature": "일회성",
                },
            ],
        },
    ])

    report = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=llm)
    assert report["accuracy"] == "0/1"
    assert list(report["failed_cases"][0]["mismatched_fields"]) == [field_name]


def test_실행_모드는_정상_0호출_부호충돌_프로토콜오류를_정확히_채점한다(tmp_path: Path) -> None:
    cases = [
        _sample_case("SYN-01", "비용 5억 증가 반영.", 5 * EOK),
        _sample_case("SYN-02", "전년 대비 10% 상승, 단위 미상 3천.", 5 * EOK),
        _sample_case("SYN-03", "비용 -5억 증가 반영.", 5 * EOK),
        _sample_case("SYN-04", "비용 2억 증가 반영.", 2 * EOK),
    ]
    expected = [
        _sample_expected("SYN-01", status="MATCHED", explained_sum=5 * EOK, unexplained_gap=0, leaf_count=1),
        _sample_expected(
            "SYN-02", status="NO_AMOUNT_MENTIONED", explained_sum=0, unexplained_gap=5 * EOK,
            unit_rej_count=1, pct_ref_count=1, llm_calls_zero=True,
        ),
        _sample_expected(
            "SYN-03", status="NO_AMOUNT_MENTIONED", explained_sum=0, unexplained_gap=5 * EOK,
            sign_conflict=True,
        ),
        _sample_expected("SYN-04", status="MATCHED", explained_sum=2 * EOK, unexplained_gap=0, leaf_count=1),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    llm = _mock_llm([
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "비용 DOC_01:AMT_01 증가",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": None,
                    "impact_nature": "일회성",
                },
            ],
        },
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "-DOC_01:AMT_01 증가",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": None,
                    "impact_nature": "일회성",
                },
            ],
        },
        {"refusal": "model refused"},
    ])

    report = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=llm)
    serialized = json.dumps(report, ensure_ascii=False)
    assert report["mode"] == "execute"
    assert report["aborted_reason"] is None
    assert report["accuracy"] == "3/4"
    assert report["llm_calls_zero_ok"] == "1/1"
    assert report["usage"]["calls"] == 3
    assert len(report["failed_cases"]) == 1
    assert report["failed_cases"][0]["case_id"] == "SYN-04"
    assert list(report["failed_cases"][0]["mismatched_fields"]) == ["protocol_error:ENVELOPE_REFUSAL"]
    assert "비용 5억" not in serialized


def test_상한_부족과_프롬프트_SHA_불일치는_API_호출_전에_거부한다(tmp_path: Path) -> None:
    cases = [_sample_case("SYN-01", "비용 1억 증가", 1 * EOK), _sample_case("SYN-02", "비용 2억 증가", 2 * EOK)]
    expected = [
        _sample_expected("SYN-01", status="MATCHED", explained_sum=1 * EOK, unexplained_gap=0, leaf_count=1),
        _sample_expected("SYN-02", status="MATCHED", explained_sum=2 * EOK, unexplained_gap=0, leaf_count=1),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    # 2건 * (1 + max_retries=2) = 6 > max_calls=5 → 호출 전 거부
    small_llm = _mock_llm([], max_calls=5, max_retries=2)
    with pytest.raises(ValueError, match="호출 상한"):
        scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=small_llm)
    assert small_llm.usage_summary().calls == 0

    # 프롬프트 SHA 불일치 → 호출 전 거부
    ok_llm = _mock_llm([], max_calls=10, max_retries=2)
    with pytest.raises(ValueError, match="SHA-256"):
        scorer.evaluate_holdout(
            tmp_path, expected_sha256=hashes, expected_prompt_sha256="0" * 64, execute=True, llm_client=ok_llm,
        )
    assert ok_llm.usage_summary().calls == 0


def test_예산_초과_중단_시_부분_리포트를_반환하고_기타_예외는_클래스명만_기록후_계속한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [
        _sample_case("SYN-01", "비용 1억 증가", 1 * EOK),
        _sample_case("SYN-02", "비용 2억 증가", 2 * EOK),
        _sample_case("SYN-03", "비용 3억 증가", 3 * EOK),
    ]
    expected = [
        _sample_expected("SYN-01", status="MATCHED", explained_sum=1 * EOK, unexplained_gap=0, leaf_count=1),
        _sample_expected("SYN-02", status="MATCHED", explained_sum=2 * EOK, unexplained_gap=0, leaf_count=1),
        _sample_expected("SYN-03", status="MATCHED", explained_sum=3 * EOK, unexplained_gap=0, leaf_count=1),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    # 1) 기타 예외: 메시지("민감한 원문 2억") 비노출, "error:RuntimeError"만 기록하고 다음 케이스 진행
    orig = scorer.reconcile_explanation

    def _boom_on_second(raw_text: str, target_gap: int, client: LLMClient, **kwargs: Any) -> Any:
        if target_gap == 2 * EOK:
            raise RuntimeError("민감한 원문 2억 노출 금지")
        return orig(raw_text, target_gap, client, **kwargs)

    monkeypatch.setattr(scorer, "reconcile_explanation", _boom_on_second)
    llm = _mock_llm([
        {"items": [{"placeholder_id": "DOC_01:AMT_01", "structural_cue": "1억", "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False, "parent_placeholder_id": None, "impact_nature": "일회성"}]},
        {"items": [{"placeholder_id": "DOC_01:AMT_01", "structural_cue": "3억", "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False, "parent_placeholder_id": None, "impact_nature": "일회성"}]},
    ], max_calls=20, max_retries=2)
    report = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=llm)
    serialized = json.dumps(report, ensure_ascii=False)
    assert report["aborted_reason"] is None
    assert report["evaluated_cases"] == 3
    assert report["accuracy"] == "2/3"
    assert list(report["failed_cases"][0]["mismatched_fields"]) == ["error:RuntimeError"]
    assert "민감한 원문" not in serialized

    # 2) LLMBudgetExceeded: 즉시 중단 + 채점 결과 키 전면 숨김(scores_withheld=True)
    def _budget_on_second(raw_text: str, target_gap: int, client: LLMClient, **kwargs: Any) -> Any:
        if target_gap == 2 * EOK:
            raise LLMBudgetExceeded("secret budget detail")
        return orig(raw_text, target_gap, client, **kwargs)

    monkeypatch.setattr(scorer, "reconcile_explanation", _budget_on_second)
    llm2 = _mock_llm([
        {"items": [{"placeholder_id": "DOC_01:AMT_01", "structural_cue": "1억", "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False, "parent_placeholder_id": None, "impact_nature": "일회성"}]},
    ], max_calls=20, max_retries=2)
    partial = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=llm2)
    partial_str = json.dumps(partial, ensure_ascii=False)
    assert partial["aborted_reason"] == "LLMBudgetExceeded"
    assert partial["scores_withheld"] is True
    assert partial["evaluated_cases"] == 1
    assert partial["total_cases"] == 3
    for hidden_key in (
        "passed_cases", "accuracy", "llm_calls_zero_ok",
        "leaf_count_exact_match", "subtotal_count_exact_match", "failed_cases",
    ):
        assert hidden_key not in partial, hidden_key
    assert "secret budget detail" not in partial_str


def test_키_미설정은_로드전_거부하고_APIError는_점수숨김_중단_응답오류는_계속한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 7-1) OPENAI_API_KEY 미설정 시 확인 세트 로드 전에 거부 (없는 경로를 넘겨도 키 오류가 먼저 발생)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        scorer.evaluate_holdout(tmp_path / "nonexistent", execute=True, llm_client=None)

    cases = [
        _sample_case("SYN-01", "비용 1억 증가", 1 * EOK),
        _sample_case("SYN-02", "비용 2억 증가", 2 * EOK),
    ]
    expected = [
        _sample_expected("SYN-01", status="MATCHED", explained_sum=1 * EOK, unexplained_gap=0, leaf_count=1),
        _sample_expected("SYN-02", status="MATCHED", explained_sum=2 * EOK, unexplained_gap=0, leaf_count=1),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    orig = scorer.reconcile_explanation

    # 7-2) LabelingProtocolError.__cause__가 openai.APIError이면 즉시 중단 + 점수 숨김
    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    resp = httpx.Response(401, request=req)
    api_err = openai.AuthenticationError("invalid api key secret", response=resp, body=None)

    def _api_error_on_first(raw_text: str, target_gap: int, client: LLMClient, **kwargs: Any) -> Any:
        try:
            raise api_err
        except openai.APIError as exc:
            raise LabelingProtocolError("ENVELOPE_ERROR", "auth fail") from exc

    monkeypatch.setattr(scorer, "reconcile_explanation", _api_error_on_first)
    aborted = scorer.evaluate_holdout(
        tmp_path, expected_sha256=hashes, execute=True, llm_client=_mock_llm([], max_calls=20),
    )
    assert aborted["aborted_reason"] == "api_error:AuthenticationError"
    assert aborted["scores_withheld"] is True
    assert aborted["evaluated_cases"] == 0
    assert "accuracy" not in aborted and "failed_cases" not in aborted
    assert "invalid api key secret" not in json.dumps(aborted, ensure_ascii=False)

    # 7-2b) 응답 내용 오류(ValidationError 원인)는 중단하지 않고 케이스 실패 기록 후 다음 케이스 진행
    class _Dummy(BaseModel):
        x: int

    def _validation_error_on_first(raw_text: str, target_gap: int, client: LLMClient, **kwargs: Any) -> Any:
        if target_gap == 1 * EOK:
            try:
                _Dummy.model_validate({"x": "not-an-int"})
            except ValidationError as exc:
                raise LabelingProtocolError("ENVELOPE_ERROR", "bad schema") from exc
        return orig(raw_text, target_gap, client, **kwargs)

    monkeypatch.setattr(scorer, "reconcile_explanation", _validation_error_on_first)
    llm = _mock_llm([
        {"items": [{"placeholder_id": "DOC_01:AMT_01", "structural_cue": "2억", "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False, "parent_placeholder_id": None, "impact_nature": "일회성"}]},
    ], max_calls=20)
    continued = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=llm)
    assert continued["aborted_reason"] is None
    assert continued["evaluated_cases"] == 2
    assert continued["accuracy"] == "1/2"
    assert list(continued["failed_cases"][0]["mismatched_fields"]) == ["protocol_error:ENVELOPE_ERROR"]


def test_llm_client_미주입_경로에서_기본_생성_클라이언트의_max_calls가_54다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cases = [_sample_case("SYN-01", "전년 대비 5% 상승.", 1 * EOK)]
    expected = [
        _sample_expected(
            "SYN-01", status="NO_AMOUNT_MENTIONED", explained_sum=0, unexplained_gap=1 * EOK,
            pct_ref_count=1, llm_calls_zero=True,
        ),
    ]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder-not-real")
    captured: dict[str, Any] = {}

    def _fake_llm_ctor(*, llm_model: str | None = None, max_calls: int | None = None, **kwargs: Any) -> LLMClient:
        captured["llm_model"] = llm_model
        captured["max_calls"] = max_calls
        client = LLMClient(use_mock=True, max_calls=max_calls, max_retries=2)
        orig_check = client.check_dry_run

        def _spy_check(input_count: int, expected_calls: int, *, confirm_over_threshold: bool = False) -> dict[str, int | bool]:
            captured["check_dry_run"] = (input_count, expected_calls, confirm_over_threshold)
            return orig_check(input_count, expected_calls, confirm_over_threshold=confirm_over_threshold)

        monkeypatch.setattr(client, "check_dry_run", _spy_check)
        return client

    monkeypatch.setattr(scorer, "LLMClient", _fake_llm_ctor)
    report = scorer.evaluate_holdout(tmp_path, expected_sha256=hashes, execute=True, llm_client=None)
    assert captured["max_calls"] == 54
    assert captured["check_dry_run"] == (1, 3, True)
    assert report["accuracy"] == "1/1"
    assert report["usage"]["calls"] == 0


def test_채점기는_reconcile_내부_서브모듈을_직접_임포트하지_않는다() -> None:
    src = Path(scorer.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("reconcile."), node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("reconcile."), alias.name


def test_해시_불일치나_case_id_순서_및_건수_불일치는_즉시_거부한다(tmp_path: Path) -> None:
    cases = [_sample_case("SYN-01", "비용 1억 증가", 1 * EOK)]
    expected = [_sample_expected("SYN-01", status="MATCHED", explained_sum=1 * EOK, unexplained_gap=0)]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)

    with pytest.raises(ValueError, match="MANIFEST"):
        scorer.evaluate_holdout(
            tmp_path, expected_sha256={**hashes, "cases.json": "0" * 64}, execute=False,
        )

    bad_exp = [_sample_expected("SYN-99", status="MATCHED", explained_sum=1 * EOK, unexplained_gap=0)]
    bad_hashes = _write_synthetic_holdout(tmp_path, cases, bad_exp)
    llm = _mock_llm([])
    with pytest.raises(ValueError, match="case_id"):
        scorer.evaluate_holdout(tmp_path, expected_sha256=bad_hashes, execute=True, llm_client=llm)

    mismatch_hashes = _write_synthetic_holdout(tmp_path, cases, [])
    with pytest.raises(ValueError, match="건수"):
        scorer.evaluate_holdout(tmp_path, expected_sha256=mismatch_hashes, execute=False)


def test_CLI_기본_드라이런이_JSON_요약을_출력한다(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = [_sample_case("SYN-01", "비용 1억 증가", 1 * EOK)]
    expected = [_sample_expected("SYN-01", status="MATCHED", explained_sum=1 * EOK, unexplained_gap=0)]
    hashes = _write_synthetic_holdout(tmp_path, cases, expected)
    monkeypatch.setattr(scorer, "HOLDOUT_DIR", tmp_path)
    monkeypatch.setattr(scorer, "HOLDOUT_EXPECTED_SHA256", hashes)

    assert scorer.main([]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "dry-run"
    assert payload["hash_verified"] is True
    assert payload["cases_count"] == 1
    assert payload["prompt_sha256_matches"] is True


def test_기록된_F5_확인세트_1회_실행_결과_JSON의_무결성을_검증한다() -> None:
    record_path = Path(__file__).resolve().parents[1] / "mock_data" / "p2_f5_eval" / "recorded_runs_f5_holdout.json"
    raw = record_path.read_text(encoding="utf-8")
    data = json.loads(raw)

    pre = data["pre_registration"]
    run = data["holdout_run"]
    summary = data["result_summary"]

    assert pre["execution_commit"] == "8311d94fa6d1b4ce30318c8de144a0aa1a0478e3"
    assert pre["labeling_prompt_sha256"] == scorer.EXPECTED_LABELING_PROMPT_SHA256
    assert pre["holdout_verification"]["expected_files_sha256"] == scorer.HOLDOUT_EXPECTED_SHA256
    assert (
        pre["holdout_verification"]["post_consumption_inspection"]
        == "담당 B는 1회 소진 후 원인 분석을 위해 F5-H16 1건(문장·정답)만 열람했고, labeling.py 수정은 이 열람 후에 이뤄짐"
    )
    assert pre["limitation_note"] == scorer.LIMITATION_NOTE
    assert pre["pass_criteria"] == "사전 고정 합격 기준 없음"

    assert run["mode"] == "execute"
    assert run["hash_verified"] is True
    assert run["prompt_sha256_matches"] is True
    assert run["aborted_reason"] is None
    assert run["accuracy"] == "17/18"
    assert run["llm_calls_zero_ok"] == "1/1"
    assert run["leaf_count_exact_match"] == "17/18"
    assert run["subtotal_count_exact_match"] == "18/18"
    assert len(run["failed_cases"]) == 1
    assert run["failed_cases"][0]["case_id"] == "F5-H16"
    assert run["usage"]["calls"] == 17
    assert run["usage"]["estimated_cost_usd"] == "0.118673"

    assert summary["accuracy_label"] == "17/18 (사전 고정 합격 기준 없음)"
    assert summary["holdout_consumed"] is True
    assert summary["reverification_limitation"] == "H16 원인 수정 후 확인 세트 미재검증(개발 테스트로만 확인)"
    assert "F5-H16" in summary["failed_case_notes"]
    assert "OPENAI_API_KEY" not in raw and "sk-" not in raw
