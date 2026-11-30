"""P2 F5 진입점(`reconcile.reconcile_explanation`) 및 부호 충돌·회수시점 규칙 단위 테스트 (담당 A, CELL-207).

100% 오프라인 Mock LLMClient로 검증하며 실제 OpenAI API를 호출하지 않는다.
`mock_data/p2_f5_eval_holdout/`의 `cases.json`·`expected.json`은 열지 않는다.
"""
from __future__ import annotations

import ast
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

import reconcile
from contracts import (
    AmountDirection,
    AmountUnit,
    MentionedAmountItem,
    ReconciliationStatus,
    ReconciliationSummary,
    SheetType,
)
from llm_client import LLMBudgetExceeded, LLMClient
from reconcile import (
    LabelingProtocolError,
    defect_prompt_sha256,
    prompt_and_fewshot_sha256,
    reconcile_explanation,
)
from reconcile.amount_reconciler import _DEFECT_QUESTION_MAP, reconcile_amounts
from reconcile.defect_detector import (
    DEFAULT_DEFECT_MAX_TOKENS,
    DEFAULT_DEFECT_TIMEOUT_SECONDS,
    DEFECT_TAUTOLOGY,
    DEFECT_VAGUE_CAUSE,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
EOK = 100_000


def _make_mock_llm(responses: list[dict[str, Any]]) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=10)


def _timing_mock(expected_reversal_month: str | None = None, *, is_subtotal: bool = False) -> LLMClient:
    return _make_mock_llm([
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "DOC_01:AMT_01",
                    "direction": "DECREASE",
                    "is_duplicate_or_subtotal": is_subtotal,
                    "parent_placeholder_id": None,
                    "impact_nature": "시점차_이연",
                    "expected_reversal_month": expected_reversal_month,
                },
            ],
        },
    ])


def test_정상_소명_마스킹_라벨링_정산_파이프라인이_끝까지_동작한다() -> None:
    llm = _make_mock_llm([
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "총 DOC_01:AMT_01 증가",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": True,
                    "parent_placeholder_id": None,
                    "impact_nature": "일회성",
                },
                {
                    "placeholder_id": "DOC_01:AMT_02",
                    "structural_cue": "전시회 DOC_01:AMT_02",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": "DOC_01:AMT_01",
                    "impact_nature": "일회성",
                },
                {
                    "placeholder_id": "DOC_01:AMT_03",
                    "structural_cue": "물류비 DOC_01:AMT_03",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": "DOC_01:AMT_01",
                    "impact_nature": "구조적_경상",
                },
            ],
        },
    ])
    items, summary = reconcile_explanation(
        "총 15억 증가(전시회 10억, 물류비 5억, 전년 대비 12.5% 상승).",
        15 * EOK,
        llm,
        account_name="판관비",
        sheet_type=SheetType.OPEX,
    )
    assert llm.usage_summary().calls == 1
    assert len(items) == 3
    assert summary.status is ReconciliationStatus.MATCHED
    assert summary.explained_sum == 15 * EOK
    assert summary.unexplained_gap == 0
    assert summary.sign_direction_conflict is False
    assert len(summary.percent_reference_items) == 1
    assert summary.followup_questions == ()


def test_유효_슬롯이_0건이면_LLM_호출_0회로_거절과_비율_참고만_전달한다() -> None:
    llm = _make_mock_llm([])
    items, summary = reconcile_explanation(
        "단위 미상 3천과 외화 3억 달러, 전년 대비 8.5% 상승으로 변동했습니다.",
        5 * EOK,
        llm,
    )
    assert llm.usage_summary().calls == 0
    assert items == ()
    assert summary.status is ReconciliationStatus.NO_AMOUNT_MENTIONED
    assert summary.sign_direction_conflict is False
    assert len(summary.unit_check_rejections) == 2
    assert len(summary.percent_reference_items) == 1
    assert any("[금액 미기재]" in q for q in summary.followup_questions)
    assert any("[단위 확인]" in q for q in summary.followup_questions)


def test_부호_방향_충돌이면_NO_AMOUNT_MENTIONED와_부호확인_질문만_내고_거절사유에_넣지_않는다() -> None:
    llm = _make_mock_llm([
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
    ])
    items, summary = reconcile_explanation(
        "신규 사업 -5억 증가 및 외화 2억 달러 반영.",
        5 * EOK,
        llm,
    )
    assert llm.usage_summary().calls == 1
    assert items == ()
    assert summary.status is ReconciliationStatus.NO_AMOUNT_MENTIONED
    assert summary.explained_sum == 0
    assert summary.unexplained_gap == 5 * EOK
    assert summary.sign_direction_conflict is True
    assert len(summary.unit_check_rejections) == 1
    assert "UNSUPPORTED_CURRENCY" in summary.unit_check_rejections[0]
    assert any("[부호 확인]" in q for q in summary.followup_questions)
    assert all("[금액 미기재]" not in q for q in summary.followup_questions)


def test_이연_항목에_회수월과_시점_표현이_모두_없으면_MISSING_RECOVERY_MONTH_질문이_생성되고_중복되지_않는다() -> None:
    _, summary = reconcile_explanation(
        "장비 유지보수 일정 지연으로 1억 집행 이연됨.",
        -1 * EOK,
        _timing_mock(None),
        extra_defects=("MISSING_RECOVERY_MONTH",),
    )
    assert summary.status is ReconciliationStatus.MATCHED
    assert sum("[이연 시점]" in q for q in summary.followup_questions) == 1

    _, summary2 = reconcile_explanation(
        "장비 유지보수 일정 지연으로 1억 집행 이연됨.",
        -1 * EOK,
        _timing_mock(None),
    )
    assert sum("[이연 시점]" in q for q in summary2.followup_questions) == 1


@pytest.mark.parametrize(
    "text",
    [
        "3월 집행 예정 비용 1억이 이연됨",
        "상반기 실적 부진으로 1억 집행이 밀림",
        "11월 매출 일부 1억이 이연됨",
        "차기 사업 준비 비용 1억 이연",
        "수익월별 배분 차이로 1억 이연",
        "2025-13 기준 1억 이연",
        "1분기 대비 감소분 1억 이연",
        "수익월 회수 현황 1억 이연",
        "2025-13 회수 예정 1억 이연",
        "3월 이연분 1억은 회수 불가",
        "3월 매출 1억 이연, 회수 일정 미정",
        "신규 기획 인력 입사 일정 연기로 인건비가 1,323만원 하회했습니다.",
        "(회수 일정 미정). 지난 5월 미수금 1억은 입금 완료",
        "입금 지연으로 3월 매출 1억 이연",
        "회수 지연으로 11월 실적 1억 이연",
        "정상화가 늦어져 3월 비용 1억 이연",
        "상환 일정 변경으로 3월 집행 1억 이연",
        "지난 5월 회수분 1억 반영",
        "작년 12월 입금분 1억 반영",
        "3월 회수 완료, 1억 이연",
        "3월 실적 확정. 회수 계획 수립, 1억 이연",
        "매출 1억 3월로 이연 불가",
        "12월 회수 지연으로 1억 이연",
        "3월 입금 지연, 1억 이연",
        "3월 회수 실패로 1억 이연",
        "익월 회수 무산, 1억 이연",
        "3월 회수 못함, 1억 이연",
        "회수 지연 3월 경과, 1억 이연",
        "회수 시점 3월 경과, 1억 이연",
        "1억 이연, 12월 " + ("가" * 14) + " 회수",
        "1억 이연, 회수 " + ("가" * 14) + " 12월 예정",
    ],
)
def test_회수_단서가_없거나_경계에_걸린_시점표현은_이연시점_질문을_면제하지_않는다(text: str) -> None:
    _, summary = reconcile_explanation(text, -1 * EOK, _timing_mock(None))
    assert any("[이연 시점]" in q for q in summary.followup_questions), text


@pytest.mark.parametrize(
    ("text", "expected_reversal_month"),
    [
        ("신규 프로젝트 검수 지연으로 1억 매출 이연, 2026-10 회수 예정.", "2026-10"),
        ("검수 지연으로 1억 매출 이연, 12월 회수 예정.", None),
        ("검수 지연으로 1억 매출 이연, 12월 경 회수 예정.", None),
        ("검수 지연으로 1억 매출 이연, 회수는 12월 경.", None),
        ("검수 지연으로 1억 매출 이연, 익월 회수.", None),
        ("검수 지연으로 1억 매출 이연, 익월\n회수 예정.", None),
        ("제휴사 정산 검수 지연으로 제품매출 3,120만원 인식이 8월로 이연되었습니다.", None),
        ("대형 거래처 납품 일정이 11월로 이연되어 4억 감소했습니다.", None),
        ("검수 지연으로 매출 1억 익월로 이연되었습니다.", None),
        ("검수 지연으로 매출 1억 이연, 회수는 12월 예정.", None),
        ("검수 지연으로 매출 1억 이연, 회수는 12월에 예정.", None),
        ("검수 지연으로 매출 1억 이연, 회수 목표는 내년 상반기까지.", None),
        ("1억 이연, 12월 " + ("가" * 13) + " 회수", None),
        ("1억 이연, 회수 " + ("가" * 13) + " 12월 예정", None),
        ("검수 지연으로 1억 매출 이연, 3Q 회수.", None),
        ("검수 지연으로 1억 매출 이연, 다음 분기 회수 예정.", None),
        ("검수 지연으로 1억 매출 이연, 내달 회수 예정.", None),
        ("검수 지연으로 1억 매출 이연, 연내 회수 예정.", None),
        ("검수 지연으로 1억 매출 이연, 연말 회수 예정.", None),
        ("검수 지연으로 1억 매출 이연, 다음해 회수.", None),
        ("검수 지연으로 1억 매출 이연, 익분기 회수.", None),
        ("검수 지연으로 1억 매출 이연, 내년1Q 해소 예정.", None),
        ("검수 지연으로 1억 매출 이연, 하반기 재집행 예정.", None),
        ("전월 추정 비용 과대 계상분 환입으로 비용 1억 감소.", None),
    ],
)
def test_회수월_또는_회수단서_결합_시점표현_또는_전월추정_역분개이면_이연시점_질문을_생략한다(
    text: str,
    expected_reversal_month: str | None,
) -> None:
    _, summary = reconcile_explanation(text, -1 * EOK, _timing_mock(expected_reversal_month))
    assert all("[이연 시점]" not in q for q in summary.followup_questions), text


def test_소계인_TIMING_항목은_회수월이_없어도_MISSING_RECOVERY_MONTH를_붙이지_않는다() -> None:
    _, summary = reconcile_explanation(
        "장비 유지보수 일정 지연으로 총 1억 집행 이연됨.",
        -1 * EOK,
        _timing_mock(None, is_subtotal=True),
    )
    assert summary.status is ReconciliationStatus.NO_AMOUNT_MENTIONED
    assert all("[이연 시점]" not in q for q in summary.followup_questions)


def test_프로토콜_오류는_삼키지_않고_전파하고_긴_입력도_지연_없이_처리한다() -> None:
    bad_llm = _make_mock_llm([{"refusal": "unable to parse"}])
    with pytest.raises(LabelingProtocolError):
        reconcile_explanation("비용 1억 증가.", 1 * EOK, bad_llm)

    long_text = ("매출 이연 지연 " * 7000) + "1억 집행 이연됨."
    started = time.perf_counter()
    _, summary = reconcile_explanation(long_text, -1 * EOK, _timing_mock(None))
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0
    assert any("[이연 시점]" in q for q in summary.followup_questions)


def test_sign_direction_conflict_불변식과_정산기_입력_검증을_지킨다() -> None:
    with pytest.raises(ValidationError):
        ReconciliationSummary(
            target_gap=1 * EOK,
            explained_sum=1 * EOK,
            unexplained_gap=0,
            status=ReconciliationStatus.MATCHED,
            sign_direction_conflict=True,
        )

    item = MentionedAmountItem(
        raw_text="1억",
        amount_str="1억",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        normalized_krw_thousand=1 * EOK,
    )
    neutral_item = MentionedAmountItem(
        raw_text="10억",
        amount_str="10억",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.NEUTRAL,
        is_duplicate_or_subtotal=True,
        normalized_krw_thousand=10 * EOK,
    )
    with pytest.raises(ValueError):
        reconcile_amounts(1 * EOK, (item,), sign_direction_conflict=True)
    with pytest.raises(ValueError):
        reconcile_amounts(1 * EOK, (neutral_item,), sign_direction_conflict=True)
    with pytest.raises(TypeError):
        reconcile_amounts(1 * EOK, (), sign_direction_conflict="yes")  # type: ignore[arg-type]


def test_reconcile_진입점은_패키지_경계와_함수_길이_제한을_지킨다() -> None:
    assert reconcile.__all__ == [
        "LabelingProtocolError",
        "defect_prompt_sha256",
        "prompt_and_fewshot_sha256",
        "reconcile_explanation",
    ]
    assert "detect_logic_defects" not in reconcile.__all__
    assert callable(prompt_and_fewshot_sha256)
    assert callable(defect_prompt_sha256)
    assert len(defect_prompt_sha256()) == 64
    assert issubclass(LabelingProtocolError, RuntimeError)

    forbidden = {"audit", "qna", "annual_plan", "vector_store", "data_adapter", "openai"}
    for rel_path in ("reconcile/__init__.py", "reconcile/pipeline.py"):
        src = (ANALYSIS_DIR / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] not in forbidden for a in node.names), rel_path
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden, (rel_path, node.module)
            elif isinstance(node, ast.While):
                raise AssertionError(f"{rel_path}에 while 루프를 두지 않는다")
            elif isinstance(node, ast.FunctionDef):
                assert (node.end_lineno - node.lineno + 1) < 50, (rel_path, node.name)


def test_enable_logic_defects_연결_시_account_name_전달_중복제거_및_회수시점_합산을_검증한다() -> None:
    captured_prompts: list[str] = []
    responses: list[dict[str, Any]] = [
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "DOC_01:AMT_01 감소",
                    "direction": "DECREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": None,
                    "impact_nature": "시점차_이연",
                    "expected_reversal_month": None,
                },
            ],
        },
        {
            "evidence_quote": "기타 내부 이슈로 매출 감소",
            "is_tautology": True,
            "is_vague_cause": True,
            "reasoning": "추상 표현 및 증감 중복 재진술",
        },
    ]

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        captured_prompts.append(prompt)
        return schema.model_validate(responses.pop(0))

    llm = LLMClient(use_mock=True, mock_structured=_handler, max_calls=10)
    _, summary = reconcile_explanation(
        "기타 내부 이슈로 서버 비용 2억 감소 이연됨.",
        -2 * EOK,
        llm,
        account_name="서버 비용",
        sheet_type=SheetType.OPEX,
        extra_defects=(DEFECT_VAGUE_CAUSE,),
        enable_logic_defects=True,
    )
    assert llm.usage_summary().calls == 2
    assert "계정명: 서버 비용\n" in captured_prompts[1]
    assert summary.followup_questions.count(_DEFECT_QUESTION_MAP[DEFECT_TAUTOLOGY]) == 1
    assert summary.followup_questions.count(_DEFECT_QUESTION_MAP[DEFECT_VAGUE_CAUSE]) == 1
    assert sum("[이연 시점]" in q for q in summary.followup_questions) == 1
    assert summary.detected_defects == (DEFECT_VAGUE_CAUSE, DEFECT_TAUTOLOGY, "MISSING_RECOVERY_MONTH")


def test_enable_logic_defects_금액0건_소명_호출1회_및_공백_입력_호출0회를_검증한다() -> None:
    llm_vague = _make_mock_llm([
        {
            "evidence_quote": "기타 내부 이슈로",
            "is_tautology": False,
            "is_vague_cause": True,
            "reasoning": "구체적 원인 없는 추상 표현",
        },
    ])
    items, summary = reconcile_explanation(
        "기타 내부 이슈로 판관비가 증가했습니다.",
        3 * EOK,
        llm_vague,
        account_name="판관비",
        enable_logic_defects=True,
    )
    assert llm_vague.usage_summary().calls == 1
    assert items == ()
    assert summary.status is ReconciliationStatus.NO_AMOUNT_MENTIONED
    assert any("[금액 미기재]" in q for q in summary.followup_questions)
    assert _DEFECT_QUESTION_MAP[DEFECT_VAGUE_CAUSE] in summary.followup_questions

    llm_blank = _make_mock_llm([])
    _, blank_summary = reconcile_explanation("   \n\t ", 1 * EOK, llm_blank, enable_logic_defects=True)
    assert llm_blank.usage_summary().calls == 0
    assert blank_summary.status is ReconciliationStatus.NO_AMOUNT_MENTIONED


def test_전용_defect_llm_client와_defect_model_주입_및_예외_전파와_타입검증을_확인한다() -> None:
    labeling_llm = _make_mock_llm([
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "DOC_01:AMT_01 증가",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": None,
                    "impact_nature": "판단불가",
                },
            ],
        },
    ])
    seen_models: list[str | None] = []

    def _defect_handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        return schema.model_validate({
            "evidence_quote": "영업비용 증가로 영업이익 감소",
            "is_tautology": True,
            "is_vague_cause": False,
            "reasoning": "상위 집계 계정 동어반복",
        })

    defect_llm = LLMClient(
        max_tokens=DEFAULT_DEFECT_MAX_TOKENS,
        timeout_seconds=DEFAULT_DEFECT_TIMEOUT_SECONDS,
        max_calls=5,
        use_mock=True,
        mock_structured=_defect_handler,
    )
    orig_call = defect_llm.call_structured

    def _spy(*args: Any, **kwargs: Any) -> Any:
        seen_models.append(kwargs.get("model"))
        return orig_call(*args, **kwargs)

    defect_llm.call_structured = _spy  # type: ignore[method-assign]

    _, summary = reconcile_explanation(
        "영업비용 5억 증가로 영업이익 감소.",
        5 * EOK,
        labeling_llm,
        account_name="영업이익",
        enable_logic_defects=True,
        defect_llm_client=defect_llm,
        defect_model="gpt-4o",
    )
    assert labeling_llm.usage_summary().calls == 1
    assert defect_llm.usage_summary().calls == 1
    assert seen_models == ["gpt-4o"]
    assert _DEFECT_QUESTION_MAP[DEFECT_TAUTOLOGY] in summary.followup_questions

    # LLMBudgetExceeded & RuntimeError 전파 (Fail-Closed)
    exhausted = LLMClient(use_mock=True, mock_structured=_defect_handler, max_calls=0)
    with pytest.raises(LLMBudgetExceeded):
        reconcile_explanation("기타 내부 이슈로 감소.", -1 * EOK, exhausted, enable_logic_defects=True)

    def _refuse_handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        raise RuntimeError("safety refusal")

    refusing = LLMClient(use_mock=True, mock_structured=_refuse_handler, max_calls=5)
    with pytest.raises(RuntimeError, match="safety refusal"):
        reconcile_explanation("기타 내부 이슈로 감소.", -1 * EOK, refusing, enable_logic_defects=True)

    # enable_logic_defects 비bool 거부 (LLM 호출 0회)
    unused = _make_mock_llm([])
    with pytest.raises(TypeError, match="enable_logic_defects"):
        reconcile_explanation("매출 1억 증가.", 1 * EOK, unused, enable_logic_defects="yes")  # type: ignore[arg-type]
    assert unused.usage_summary().calls == 0


def test_extra_defects가_결함_판정_결과보다_보완질문_앞에_정렬된다() -> None:
    q_taut = _DEFECT_QUESTION_MAP[DEFECT_TAUTOLOGY]
    q_vague = _DEFECT_QUESTION_MAP[DEFECT_VAGUE_CAUSE]

    # 1) extra=동어반복, 판정=원인불명 → 동어반복 질문이 원인불명 질문보다 앞
    llm1 = _make_mock_llm([
        {
            "evidence_quote": "기타 내부 이슈로",
            "is_tautology": False,
            "is_vague_cause": True,
            "reasoning": "추상 표현 단독",
        },
    ])
    _, summary1 = reconcile_explanation(
        "기타 내부 이슈로 비용이 증가했습니다.",
        1 * EOK,
        llm1,
        extra_defects=(DEFECT_TAUTOLOGY,),
        enable_logic_defects=True,
    )
    assert summary1.followup_questions.index(q_taut) < summary1.followup_questions.index(q_vague)

    # 2) 반대 조합: extra=원인불명, 판정=동어반복 → 원인불명 질문이 동어반복 질문보다 앞
    llm2 = _make_mock_llm([
        {
            "evidence_quote": "비용이 증가했습니다",
            "is_tautology": True,
            "is_vague_cause": False,
            "reasoning": "단순 재진술",
        },
    ])
    _, summary2 = reconcile_explanation(
        "비용이 증가했습니다.",
        1 * EOK,
        llm2,
        extra_defects=(DEFECT_VAGUE_CAUSE,),
        enable_logic_defects=True,
    )
    assert summary2.followup_questions.index(q_vague) < summary2.followup_questions.index(q_taut)
    assert summary1.detected_defects == (DEFECT_TAUTOLOGY, DEFECT_VAGUE_CAUSE)
    assert summary2.detected_defects == (DEFECT_VAGUE_CAUSE, DEFECT_TAUTOLOGY)


def test_ReconciliationSummary_detected_defects는_역분개_면제와_중복제거를_반영하고_기본값은_빈튜플이다() -> None:
    default_summary = ReconciliationSummary(
        target_gap=0,
        explained_sum=0,
        unexplained_gap=0,
        status=ReconciliationStatus.MATCHED,
    )
    assert default_summary.detected_defects == ()

    # 전월 추정 역분개 면제 시 MISSING_RECOVERY_MONTH는 detected_defects에서도 제거되고 논리 결함은 중복 제거 유지
    exempt_summary = reconcile_amounts(
        -1 * EOK,
        (),
        raw_text="전월 추정 비용 과대 계상분 환입으로 비용 1억 감소.",
        detected_defects=(DEFECT_TAUTOLOGY, "MISSING_RECOVERY_MONTH", DEFECT_TAUTOLOGY),
    )
    assert exempt_summary.detected_defects == (DEFECT_TAUTOLOGY,)
    assert all("[이연 시점]" not in q for q in exempt_summary.followup_questions)
