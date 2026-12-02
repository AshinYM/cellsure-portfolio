"""P2 F5 소명 논리 결함 탐지 모듈(`reconcile/defect_detector.py`) 단위 테스트 (담당 B, CELL-207).

100% Mock 기반 오프라인 테스트이며 `OPENAI_API_KEY` 없이 통과하고 실제 OpenAI API를 호출하지 않는다.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
import pytest

import reconcile
from contracts import ReconciliationStatus, SheetType
from llm_client import LLMBudgetExceeded, LLMClient
from reconcile import prompt_and_fewshot_sha256, reconcile_explanation
from reconcile.amount_reconciler import _DEFECT_QUESTION_MAP
from reconcile.defect_detector import (
    DEFAULT_DEFECT_MAX_TOKENS,
    DEFAULT_DEFECT_MODEL,
    DEFAULT_DEFECT_TIMEOUT_SECONDS,
    DEFECT_TAUTOLOGY,
    DEFECT_VAGUE_CAUSE,
    MAX_DEFECT_SCAN_CHARS,
    SYSTEM_PROMPT,
    DefectJudgment,
    defect_prompt_sha256,
    detect_logic_defects,
    detect_logic_defects_detail,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
EOK = 100_000


def _make_mock_llm(
    responses: list[dict[str, Any]],
    *,
    captured: list[dict[str, Any]] | None = None,
    max_calls: int = 10,
) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        if captured is not None:
            captured.append(
                {
                    "prompt": prompt,
                    "schema": schema,
                    "system_prompt": system_prompt,
                }
            )
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(
        llm_model="gpt-4o",
        max_tokens=DEFAULT_DEFECT_MAX_TOKENS,
        timeout_seconds=DEFAULT_DEFECT_TIMEOUT_SECONDS,
        max_calls=max_calls,
        use_mock=True,
        mock_structured=_handler,
    )


def test_결함_코드_상수와_권장_설정이_정산기_계약과_일치한다() -> None:
    assert DEFECT_TAUTOLOGY == "동어반복_단순재진술"
    assert DEFECT_VAGUE_CAUSE == "원인불명_추상표현"
    assert DEFECT_TAUTOLOGY in _DEFECT_QUESTION_MAP
    assert DEFECT_VAGUE_CAUSE in _DEFECT_QUESTION_MAP
    assert DEFAULT_DEFECT_MODEL == "gpt-4o-mini"
    assert DEFAULT_DEFECT_MAX_TOKENS == 256
    assert DEFAULT_DEFECT_TIMEOUT_SECONDS == 15


EXPECTED_DEFECT_PROMPT_SHA256 = (
    "e17e5306a1925958a59beeb897444772321e41b8ebfab6de244e09549debdc82"
)


def test_프롬프트_해시가_결정론적_SHA256이고_labeling_해시는_변경되지_않는다() -> None:
    digest1 = defect_prompt_sha256()
    digest2 = defect_prompt_sha256()
    assert digest1 == digest2 == EXPECTED_DEFECT_PROMPT_SHA256
    assert len(digest1) == 64
    assert all(ch in "0123456789abcdef" for ch in digest1)
    assert prompt_and_fewshot_sha256().startswith("26dc7b59")


def test_프롬프트에_합의된_상위_집계_계정과_매출원가_구분_기준이_명시되어_있다() -> None:
    for term in (
        "영업비용",
        "판관비",
        "판매관리비",
        "판매비와관리비",
        "일반관리비",
        "관리비",
        "제조원가",
        "영업외비용",
        "영업외수익",
        "매출원가",
        "관련 이슈/사항/문제",
    ):
        assert term in SYSTEM_PROMPT


def test_DefectJudgment_길이_초과_시_예외_없이_절단하고_스키마에_maxLength가_없다() -> None:
    schema = DefectJudgment.model_json_schema()
    props = schema["properties"]
    assert "maxLength" not in props["evidence_quote"]
    assert "maxLength" not in props["reasoning"]

    long_quote = "  " + ("가" * 60) + "  "
    long_reason = "  " + ("나" * 120) + "  "
    judgment = DefectJudgment.model_validate(
        {
            "evidence_quote": long_quote,
            "is_tautology": True,
            "is_vague_cause": False,
            "reasoning": long_reason,
        }
    )
    assert len(judgment.evidence_quote) == 40
    assert judgment.evidence_quote == "가" * 40
    assert len(judgment.reasoning) == 80
    assert judgment.reasoning == "나" * 80

    with pytest.raises(ValidationError):
        DefectJudgment.model_validate(
            {
                "evidence_quote": "근거",
                "is_tautology": False,
                "is_vague_cause": False,
                "reasoning": "정상",
                "unexpected": 1,
            }
        )


@pytest.mark.parametrize("blank_text", ["", "   ", "\n\t  "])
def test_빈_또는_공백_입력은_LLM_호출_0회로_단축_반환한다(blank_text: str) -> None:
    llm = _make_mock_llm([])
    assert detect_logic_defects(blank_text, llm) == ()
    assert detect_logic_defects_detail(blank_text, llm) is None
    assert llm.usage_summary().calls == 0


@pytest.mark.parametrize(
    ("is_tautology", "is_vague_cause", "expected"),
    [
        (False, False, ()),
        (True, False, (DEFECT_TAUTOLOGY,)),
        (False, True, (DEFECT_VAGUE_CAUSE,)),
        (True, True, (DEFECT_TAUTOLOGY, DEFECT_VAGUE_CAUSE)),
    ],
)
def test_판정_조합별_고정_순서_튜플을_반환하고_회수시점_코드를_생성하지_않는다(
    is_tautology: bool,
    is_vague_cause: bool,
    expected: tuple[str, ...],
) -> None:
    llm = _make_mock_llm(
        [
            {
                "evidence_quote": "테스트 근거 구절",
                "is_tautology": is_tautology,
                "is_vague_cause": is_vague_cause,
                "reasoning": "테스트 판정 이유",
            }
        ]
    )
    defects = detect_logic_defects("판관비가 2억 증가했습니다.", llm, account_name="판관비")
    assert defects == expected
    assert "MISSING_RECOVERY_MONTH" not in defects
    assert llm.usage_summary().calls == 1


def test_기본_경량_모델과_account_name_및_최대_길이_절단을_검증한다() -> None:
    captured: list[dict[str, Any]] = []
    seen_models: list[str | None] = []
    llm = _make_mock_llm(
        [
            {
                "evidence_quote": "물류비 증가로",
                "is_tautology": False,
                "is_vague_cause": False,
                "reasoning": "하위 비용 원인 명시",
            },
            {
                "evidence_quote": "긴 입력",
                "is_tautology": False,
                "is_vague_cause": False,
                "reasoning": "정상",
            },
            {
                "evidence_quote": "정상 소명",
                "is_tautology": False,
                "is_vague_cause": False,
                "reasoning": "정상",
            },
        ],
        captured=captured,
    )

    orig_call_structured = llm.call_structured

    def _spy_call_structured(*args: Any, **kwargs: Any) -> Any:
        seen_models.append(kwargs.get("model"))
        return orig_call_structured(*args, **kwargs)

    llm.call_structured = _spy_call_structured  # type: ignore[method-assign]

    llm.llm_model = "ax-default"
    detect_logic_defects("물류비 증가로 매출원가가 증가했습니다.", llm, account_name="  매출원가  ")
    assert seen_models[0] == "ax-default"
    assert "계정명: 매출원가\n" in captured[0]["prompt"]
    assert captured[0]["system_prompt"] == SYSTEM_PROMPT
    assert captured[0]["schema"] is DefectJudgment

    long_text = "가" * (MAX_DEFECT_SCAN_CHARS + 500) + "꼬리표식"
    detect_logic_defects(long_text, llm, model="gpt-4o")
    assert seen_models[1] == "gpt-4o"
    assert "계정명:" not in captured[1]["prompt"].split("---")[-1]
    assert "꼬리표식" not in captured[1]["prompt"]

    llm.llm_model = ""
    detect_logic_defects("정상 소명", llm)
    assert seen_models[2] == DEFAULT_DEFECT_MODEL


def test_잘못된_인자_타입과_LLMBudgetExceeded_전파를_검증한다() -> None:
    llm = _make_mock_llm([], max_calls=0)
    with pytest.raises(TypeError):
        detect_logic_defects(123, llm)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        detect_logic_defects("소명", llm, account_name=123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        detect_logic_defects("소명", llm, model=123)  # type: ignore[arg-type]

    with pytest.raises(LLMBudgetExceeded):
        detect_logic_defects("판관비가 2억 증가했습니다.", llm)


def test_reconcile_explanation_연동_시_보완질문_매핑과_MISSING_RECOVERY_MONTH_합산을_검증한다() -> None:
    # 1) 추상 표현 단독 소명 → extra_defects로 전달 시 보완 질문 매핑
    raw_vague = "기타 내부 이슈로 판관비가 2억 증가했습니다."
    defect_llm_vague = _make_mock_llm(
        [
            {
                "evidence_quote": "기타 내부 이슈로",
                "is_tautology": False,
                "is_vague_cause": True,
                "reasoning": "추상 표현 단독",
            }
        ]
    )
    vague_defects = detect_logic_defects(raw_vague, defect_llm_vague, account_name="판관비")
    assert vague_defects == (DEFECT_VAGUE_CAUSE,)

    labeling_llm_vague = _make_mock_llm(
        [
            {
                "items": [
                    {
                        "placeholder_id": "DOC_01:AMT_01",
                        "structural_cue": "판관비가 DOC_01:AMT_01 증가",
                        "direction": "INCREASE",
                        "is_duplicate_or_subtotal": False,
                        "parent_placeholder_id": None,
                        "impact_nature": "판단불가",
                    },
                ],
            },
        ]
    )
    _, summary_vague = reconcile_explanation(
        raw_vague,
        2 * EOK,
        labeling_llm_vague,
        account_name="판관비",
        sheet_type=SheetType.OPEX,
        extra_defects=vague_defects,
    )
    assert summary_vague.status is ReconciliationStatus.MATCHED
    assert _DEFECT_QUESTION_MAP[DEFECT_VAGUE_CAUSE] in summary_vague.followup_questions

    # 2) 논리 결함 2종 + 회수월 누락 이연(pipeline.py 담당)이 함께 합산되는지 검증
    raw_combined = "기타 내부 이슈로 매출 감소가 발생해 3억 하락했습니다."
    defect_llm_combined = _make_mock_llm(
        [
            {
                "evidence_quote": "기타 내부 이슈로 매출 감소가 발생",
                "is_tautology": True,
                "is_vague_cause": True,
                "reasoning": "추상 표현 및 증감 중복 재진술",
            }
        ]
    )
    combined_defects = detect_logic_defects(raw_combined, defect_llm_combined)
    assert combined_defects == (DEFECT_TAUTOLOGY, DEFECT_VAGUE_CAUSE)
    assert "MISSING_RECOVERY_MONTH" not in combined_defects

    labeling_llm_timing = _make_mock_llm(
        [
            {
                "items": [
                    {
                        "placeholder_id": "DOC_01:AMT_01",
                        "structural_cue": "DOC_01:AMT_01 하락",
                        "direction": "DECREASE",
                        "is_duplicate_or_subtotal": False,
                        "parent_placeholder_id": None,
                        "impact_nature": "시점차_이연",
                        "expected_reversal_month": None,
                    },
                ],
            },
        ]
    )
    _, summary_combined = reconcile_explanation(
        raw_combined,
        -3 * EOK,
        labeling_llm_timing,
        account_name="매출액",
        sheet_type=SheetType.REVENUE,
        extra_defects=combined_defects,
    )
    assert _DEFECT_QUESTION_MAP[DEFECT_TAUTOLOGY] in summary_combined.followup_questions
    assert _DEFECT_QUESTION_MAP[DEFECT_VAGUE_CAUSE] in summary_combined.followup_questions
    assert _DEFECT_QUESTION_MAP["MISSING_RECOVERY_MONTH"] in summary_combined.followup_questions


def test_패키지_경계_금지_모듈_미import와_reconcile_공개_API_유지를_검증한다() -> None:
    source = (ANALYSIS_DIR / "reconcile" / "defect_detector.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])

    forbidden = {"audit", "vector_store", "openai", "qna"}
    assert imported_roots.isdisjoint(forbidden), f"금지 모듈 import 발견: {imported_roots & forbidden}"
    assert "llm_client" in imported_roots
    assert "reconcile_explanation" in reconcile.__all__
    assert "detect_logic_defects" not in reconcile.__all__
