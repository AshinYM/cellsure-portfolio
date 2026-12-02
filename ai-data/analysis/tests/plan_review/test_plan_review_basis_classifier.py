"""4.16.3(CELL-192) P3 계획 근거 유형 LLM 분류기(`basis_classifier.py`) 단위 테스트 (오프라인·100% Mock)."""
from __future__ import annotations

import logging
import re

import pytest

from contracts import SheetType
from llm_client import LLMBudgetExceeded, LLMClient
from plan_review import (
    BasisType,
    NotEvaluatedReason,
    PlanReviewAccount,
    RedFlagCode,
    basis_prompt_sha256,
    classify_plan_bases,
    evaluate_plan_red_flags,
)
from plan_review import basis_classifier as bc
from plan_review.basis_classifier import (
    DEFAULT_BASIS_MODEL,
    FEW_SHOT_BLOCK,
    MAX_BASIS_BATCH_SIZE,
    MAX_BASIS_SENTENCE_CHARS,
    SYSTEM_PROMPT,
)


def _mock_client(handler, *, max_calls: int = 10) -> LLMClient:
    return LLMClient(use_mock=True, mock_structured=handler, max_calls=max_calls)


def _sample_account() -> PlanReviewAccount:
    history = tuple((f"2025-{m:02d}", 100) for m in range(1, 13))
    return PlanReviewAccount(
        account_code="R100",
        account_name="매출",
        sheet_type=SheetType.REVENUE,
        history=history,
        plan_monthly=(100,) * 12,
    )


def test_빈_입력과_공백만_있는_입력은_LLM을_호출하지_않고_빈_튜플을_반환한다():
    calls = 0

    def _handler(prompt, schema, system_prompt):
        nonlocal calls
        calls += 1
        raise AssertionError("호출되면 안 됩니다")

    client = _mock_client(_handler)
    assert classify_plan_bases([], client) == ()
    assert classify_plan_bases(["", "   ", "\n\t"], client) == ()
    assert calls == 0 and client.usage_summary().calls == 0


def test_정상_다문장_분류는_응답_순서가_뒤섞여도_입력_키_순서대로_BasisType만_반환한다():
    seen_prompts: list[str] = []

    def _handler(prompt, schema, system_prompt):
        seen_prompts.append(prompt)
        return schema.model_validate(
            {
                "items": [
                    {"sentence_id": "SENT_02", "basis_type": BasisType.ASSUMPTION_DEMAND.value},
                    {"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value},
                    {"sentence_id": "SENT_03", "basis_type": BasisType.FACT_CALENDAR.value},
                ]
            }
        )

    client = _mock_client(_handler)
    result = classify_plan_bases(
        ["기체결 장기 공급 계약 물량 반영", "   ", "신규 수주 목표 반영", "고시 완료된 법정 요율 인상 반영"],
        client,
    )
    assert result == (BasisType.FACT_CONTRACT, BasisType.ASSUMPTION_DEMAND, BasisType.FACT_CALENDAR)
    assert all(isinstance(item, BasisType) for item in result)
    assert client.usage_summary().calls == 1
    body = seen_prompts[0].split("---\n", 1)[1]
    assert "SENT_01:" in body and "SENT_03:" in body and "SENT_04:" not in body


def test_7종_BasisType을_모두_분류할_수_있다():
    all_types = tuple(BasisType)

    def _handler(prompt, schema, system_prompt):
        return schema.model_validate(
            {"items": [{"sentence_id": f"SENT_{i:02d}", "basis_type": bt.value} for i, bt in enumerate(all_types, 1)]}
        )

    result = classify_plan_bases([f"가상 문장 {i}" for i in range(len(all_types))], _mock_client(_handler))
    assert result == all_types


@pytest.mark.parametrize(
    "bad_items",
    [
        [{"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value}],  # 누락(2개 중 1개)
        [
            {"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value},
            {"sentence_id": "SENT_01", "basis_type": BasisType.ASSUMPTION_COST.value},
        ],  # 중복 키
        [
            {"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value},
            {"sentence_id": "SENT_99", "basis_type": BasisType.ASSUMPTION_COST.value},
        ],  # 엉뚱한 키
        [
            {"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value},
            {"sentence_id": "SENT_02", "basis_type": BasisType.ASSUMPTION_COST.value},
            {"sentence_id": "SENT_03", "basis_type": BasisType.FACT_CALENDAR.value},
        ],  # 초과 키
        [
            {"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value},
            {"sentence_id": "SENT_02", "basis_type": BasisType.ASSUMPTION_COST.value},
            {"sentence_id": "SENT_01", "basis_type": BasisType.ASSUMPTION_DEMAND.value},
        ],  # 모든 키 존재 + 중복 키(길이 불일치)
    ],
)
def test_1대1_키_불일치_응답은_빈_튜플로_안전_실패해_RF10_MISSING_INPUT으로_이어진다(bad_items):
    client = _mock_client(lambda prompt, schema, system_prompt: schema.model_validate({"items": bad_items}))
    bases = classify_plan_bases(["문장1", "문장2"], client)
    assert bases == ()
    rf = evaluate_plan_red_flags([_sample_account()], basis_types=bases)
    assert not any(f.code is RedFlagCode.RF_10_NO_FACT_BASIS for f in rf.findings)
    assert any(
        n.code is RedFlagCode.RF_10_NO_FACT_BASIS and n.reason is NotEvaluatedReason.MISSING_INPUT
        for n in rf.not_evaluated
    )


@pytest.mark.parametrize("exc", [ValueError("파싱 실패"), RuntimeError("안전 거부")])
def test_LLM_오류와_검증_실패는_빈_튜플을_반환한다(exc):
    def _handler(prompt, schema, system_prompt):
        raise exc

    assert classify_plan_bases(["가상 근거 문장"], _mock_client(_handler)) == ()


def test_LLMBudgetExceeded는_삼키지_않고_그대로_전파한다():
    client = _mock_client(lambda prompt, schema, system_prompt: None, max_calls=0)
    with pytest.raises(LLMBudgetExceeded):
        classify_plan_bases(["가상 근거 문장"], client)


def test_배치_상한을_초과하면_분할_호출하고_부분_실패시_전체_빈_튜플을_반환한다():
    total = MAX_BASIS_BATCH_SIZE + 2
    texts = [f"근거 문장 {i}" for i in range(total)]

    def _ok_handler(prompt, schema, system_prompt):
        body = prompt.split("---\n", 1)[1]
        ids = re.findall(r"(SENT_\d+):", body)
        return schema.model_validate(
            {"items": [{"sentence_id": sid, "basis_type": BasisType.FACT_FIXED_COST.value} for sid in ids]}
        )

    ok_client = _mock_client(_ok_handler, max_calls=5)
    assert classify_plan_bases(texts, ok_client) == (BasisType.FACT_FIXED_COST,) * total
    assert ok_client.usage_summary().calls == 2

    chunk_idx = 0

    def _fail_second(prompt, schema, system_prompt):
        nonlocal chunk_idx
        chunk_idx += 1
        if chunk_idx == 2:
            raise ValueError("두 번째 청크 실패")
        return _ok_handler(prompt, schema, system_prompt)

    assert classify_plan_bases(texts, _mock_client(_fail_second, max_calls=5)) == ()


def test_잘못된_입력_타입은_LLM_호출_전에_TypeError를_낸다():
    client = _mock_client(lambda prompt, schema, system_prompt: None)
    with pytest.raises(TypeError):
        classify_plan_bases("문자열을_직접_전달", client)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        classify_plan_bases([123], client)  # type: ignore[list-item]
    with pytest.raises(TypeError):
        classify_plan_bases([b"bytes_item"], client)  # type: ignore[list-item]
    with pytest.raises(TypeError):
        classify_plan_bases(["문장"], "not_a_client")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        classify_plan_bases(["문장"], client, model=123)  # type: ignore[arg-type]
    assert client.usage_summary().calls == 0


def test_배치_경계_24건은_1회_25건은_2회_호출한다():
    def _ok_handler(prompt, schema, system_prompt):
        body = prompt.split("---\n", 1)[1]
        ids = re.findall(r"(SENT_\d+):", body)
        return schema.model_validate(
            {"items": [{"sentence_id": sid, "basis_type": BasisType.FACT_FIXED_COST.value} for sid in ids]}
        )

    c24 = _mock_client(_ok_handler, max_calls=5)
    assert len(classify_plan_bases([f"문장 {i}" for i in range(24)], c24)) == 24
    assert c24.usage_summary().calls == 1

    c25 = _mock_client(_ok_handler, max_calls=5)
    assert len(classify_plan_bases([f"문장 {i}" for i in range(25)], c25)) == 25
    assert c25.usage_summary().calls == 2


def test_실패_경로_3종은_원문_없이_warning_로그를_각각_1건씩_남긴다(caplog):
    secret_sent = "민감원문_SENTINEL_SECRET_98765"

    def _raise_with_input(prompt, schema, system_prompt):
        raise ValueError(f"입력 포함 오류: {secret_sent}")

    with caplog.at_level(logging.WARNING, logger=bc.__name__):
        caplog.clear()
        assert classify_plan_bases([secret_sent], _mock_client(_raise_with_input)) == ()
        assert len(caplog.records) == 1
        assert "call_failed" in caplog.text and "ValueError" in caplog.text and "batch_size=1" in caplog.text
        assert secret_sent not in caplog.text

        caplog.clear()
        len_bad = _mock_client(
            lambda p, s, sp: s.model_validate({"items": [{"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value}]})
        )
        assert classify_plan_bases([secret_sent, "둘째 문장"], len_bad) == ()
        assert len(caplog.records) == 1
        assert "length_mismatch" in caplog.text and "batch_size=2" in caplog.text
        assert secret_sent not in caplog.text

        caplog.clear()
        key_bad = _mock_client(
            lambda p, s, sp: s.model_validate({"items": [{"sentence_id": "SENT_99", "basis_type": BasisType.FACT_CONTRACT.value}]})
        )
        assert classify_plan_bases([secret_sent], key_bad) == ()
        assert len(caplog.records) == 1
        assert "key_mismatch" in caplog.text and "batch_size=1" in caplog.text
        assert secret_sent not in caplog.text


def test_프롬프트_배선_system_prompt_fewshot_temperature_model을_정확히_전달한다(monkeypatch):
    calls: list[dict[str, object]] = []
    client = _mock_client(lambda prompt, schema, system_prompt: None)

    def _spy(prompt, response_model, *, system_prompt=None, model=None, temperature=None):
        calls.append({"prompt": prompt, "system_prompt": system_prompt, "model": model, "temperature": temperature})
        return response_model.model_validate(
            {"items": [{"sentence_id": "SENT_01", "basis_type": BasisType.ASSUMPTION_MACRO.value}]}
        )

    monkeypatch.setattr(client, "call_structured", _spy)
    client.llm_model = "ax-default"
    long_text = "가" * (MAX_BASIS_SENTENCE_CHARS + 200)
    assert classify_plan_bases([long_text], client) == (BasisType.ASSUMPTION_MACRO,)
    assert classify_plan_bases(["둘째"], client, model="custom-model-x") == (BasisType.ASSUMPTION_MACRO,)
    client.llm_model = ""
    assert classify_plan_bases(["셋째"], client) == (BasisType.ASSUMPTION_MACRO,)

    assert len(calls) == 3
    assert calls[0]["system_prompt"] == SYSTEM_PROMPT
    assert FEW_SHOT_BLOCK in str(calls[0]["prompt"])
    assert calls[0]["temperature"] == 0
    assert calls[0]["model"] == "ax-default"
    assert ("가" * (MAX_BASIS_SENTENCE_CHARS + 1)) not in str(calls[0]["prompt"])
    assert calls[1]["model"] == "custom-model-x"
    assert calls[2]["model"] == DEFAULT_BASIS_MODEL


def test_basis_prompt_sha256은_시스템_fewshot_템플릿_변경에_모두_민감하다(monkeypatch):
    base = basis_prompt_sha256()
    assert len(base) == 64 and re.fullmatch(r"[0-9a-f]{64}", base)
    assert base == basis_prompt_sha256()

    for attr in ("SYSTEM_PROMPT", "FEW_SHOT_BLOCK", "USER_PROMPT_TEMPLATE"):
        with monkeypatch.context() as mp:
            mp.setattr(bc, attr, getattr(bc, attr) + "\n변경")
            assert basis_prompt_sha256() != base, attr


def test_공유된_프롬프트_SHA와_기본_모델이_고정돼_있다():
    # B 확인셋(PR #574) 1회 실행 기준값. 프롬프트를 의도적으로 변경할 때는 이 값과 B 공유값을 함께 갱신해야 한다.
    assert basis_prompt_sha256() == "e7dcf35bbd90567e4288c8711287f6fe7b87f23695ddb1af4c6fdfe0d274c76e"
    assert DEFAULT_BASIS_MODEL == "gpt-4o-mini"


def test_앞공백_500자_이상도_strip_후_리터럴_500자로_자른다():
    captured_prompts: list[str] = []

    def _handler(prompt, schema, system_prompt):
        captured_prompts.append(prompt)
        return schema.model_validate(
            {"items": [{"sentence_id": "SENT_01", "basis_type": BasisType.FACT_CONTRACT.value}]}
        )

    client = _mock_client(_handler)
    raw = (" " * 500) + ("가" * 505) + "   "
    assert classify_plan_bases([raw], client) == (BasisType.FACT_CONTRACT,)
    assert len(captured_prompts) == 1
    body = captured_prompts[0].split("---\n", 1)[1]
    assert f"SENT_01: {'가' * 500}" in body
    assert ("가" * 501) not in body
