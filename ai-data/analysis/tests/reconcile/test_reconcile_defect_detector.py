"""P2 F5 소명 논리 결함 탐지 모듈(`reconcile/defect_detector.py`) 단위 테스트 (담당 B, CELL-207).

100% 순수 Python 오프라인 테스트이며 실제 OpenAI API를 호출하지 않는다.
개발용 테스트 문장은 `mock_data/`에 추가하지 않고 본 파일 안에 직접 작성한다.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import time
from typing import Any

from pydantic import BaseModel
import pytest

import reconcile
from contracts import ReconciliationStatus, SheetType
from llm_client import LLMClient
from reconcile import reconcile_explanation
from reconcile.amount_reconciler import _DEFECT_QUESTION_MAP
from reconcile.defect_detector import (
    DEFECT_TAUTOLOGY,
    DEFECT_VAGUE_CAUSE,
    MAX_DEFECT_SCAN_CHARS,
    detect_logic_defects,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
HISTORY_13M_EXPLANATIONS = ANALYSIS_DIR / "mock_data" / "history_13m" / "explanations.json"
EOK = 100_000


def _make_mock_llm(responses: list[dict[str, Any]]) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=10)


def test_결함_코드_상수가_정산기_질문_맵_키와_정확히_일치한다() -> None:
    assert DEFECT_TAUTOLOGY == "동어반복_단순재진술"
    assert DEFECT_VAGUE_CAUSE == "원인불명_추상표현"
    assert DEFECT_TAUTOLOGY in _DEFECT_QUESTION_MAP
    assert DEFECT_VAGUE_CAUSE in _DEFECT_QUESTION_MAP


@pytest.mark.parametrize(
    "text",
    [
        # 구체적 운영 원인이 있는 정상 소명
        "대형 고객사 신규 계약 체결 및 출고 물량 확대로 제품매출이 4.5억 증가했습니다.",
        "물류 센터 야간 교대 인력 상시 증원으로 인건비가 계획 대비 3,000만원 초과했습니다.",
        "신규 요금제 런칭 검색 광고 캠페인 집행으로 광고선전비가 1.8억 증가했습니다.",
        # 정상 소명에 '비용 증가'·'매출 감소'·'차이 발생' 등 흔한 표현이 섞여도 오탐 금지
        "신규 프로젝트 수주에 따른 외주 개발 인력 투입으로 비용 증가가 3억 발생했습니다.",
        "전시회 참가 및 판촉물 제작 확대로 계획 대비 비용 증가와 차이 발생이 있었습니다.",
        "비수기 신규 가입자 유입 둔화로 매출 감소가 2억 발생했습니다.",
        # 방향어가 2회 이상 등장하더라도 구체적 운영 원인이 있는 정상 소명은 오탐 금지
        "고객 수요 감소로 매출이 2억 감소했습니다.",
        "경쟁사 신규 진입에 따른 점유율 하락으로 매출이 감소했습니다.",
        "코로나 재확산으로 방문객이 줄어 매출이 감소했습니다.",
        "외주 비중 확대로 외주용역비가 증가했습니다.",
        # 금액 0건이지만 운영 원인이 명확한 소명
        "신규 요금제 런칭 캠페인 진행 및 대형 거래처 재계약 체결에 따른 영향입니다.",
        "경력 개발자 채용 지연과 오프라인 행사 축소로 집행이 줄었습니다.",
        # 역분개·이연 소명 (MISSING_RECOVERY_MONTH는 pipeline.py 담당)
        "전월 가결산 추정 미지급비용 역분개 정산으로 판관비가 1억 감소했습니다.",
        "거래처 최종 검수 지연으로 제품매출 3억 인식이 이연되었습니다.",
    ],
)
def test_정상_소명은_논리_결함으로_오탐하지_않는다(text: str) -> None:
    defects = detect_logic_defects(text)
    assert defects == ()
    assert "MISSING_RECOVERY_MONTH" not in defects


@pytest.mark.parametrize(
    "text",
    [
        "매출 증가로 실적 상승",
        "판관비가 계획 대비 3억 증가함",
        "판관비가 계획대비 3억 증가함",
        "비용 확대에 따른 차이 발생",
        "단순 집행 감소로 판매촉진비가 153만원 하회했습니다.",
        "매출 부진으로 영업이익이 전년 대비 2억 감소했습니다.",
        "전년 대비 판관비가 12% 상승했습니다.",
        "매출 3억 증가",
        # 계정명 꼬리 단어(관리비·수수료·급여) 및 '~비/~료' 일반 규칙 미탐 방지
        "판매관리비가 전년 대비 증가했습니다.",
        "지급수수료가 전년 대비 1억 증가했습니다.",
        "급여가 전년 대비 증가했습니다.",
        "이전보다 매출이 3억 감소했습니다.",
        "경상연구개발비가 전년 대비 증가했습니다.",
        "유지보수비가 계획 대비 증가했습니다.",
        "택배비가 전년 대비 증가했습니다.",
        "제작비가 전년 대비 증가했습니다.",
        "행사비가 계획 대비 증가했습니다.",
        "채용비가 계획 대비 증가했습니다.",
        "일반관리비가 계획 대비 2억 증가했습니다.",
        "당초 예상보다 작년 대비 매출이 상당히 감소했습니다.",
        # 트레이드오프 고정: 하위 비용 증가만으로 설명하는 문장은 재진술(동어반복)로 판정
        "물류비 증가로 매출원가가 증가했습니다.",
    ],
)
def test_동어반복_단순재진술_단독을_탐지한다(text: str) -> None:
    assert detect_logic_defects(text) == (DEFECT_TAUTOLOGY,)


def test_account_name_전달_시_계정명_자체의_구체_어휘를_원인으로_오인하지_않는다() -> None:
    # 계정명("외주용역비", "물류운반비") 자체에 '외주'/'물류'가 포함되어 있어도
    # 운영 원인 없이 단순 증감만 재진술하면 동어반복으로 탐지한다.
    assert detect_logic_defects("외주용역비가 계획 대비 2억 증가함", account_name="외주용역비") == (
        DEFECT_TAUTOLOGY,
    )
    assert detect_logic_defects("물류운반비가 전년 대비 1억 초과했습니다.", account_name="물류운반비") == (
        DEFECT_TAUTOLOGY,
    )
    assert detect_logic_defects("서버 비용이 증가했습니다.", account_name="서버 비용") == (
        DEFECT_TAUTOLOGY,
    )
    # 계정명 외에 실제 운영 원인이 함께 있으면 정상 소명으로 유지한다.
    assert (
        detect_logic_defects(
            "신규 고객사 출고 물량 확대로 물류운반비가 1억 증가했습니다.",
            account_name="물류운반비",
        )
        == ()
    )


@pytest.mark.parametrize(
    "text",
    [
        "기타 내부 이슈로 판관비가 2억 증가했습니다.",
        "내부 이슈로 광고선전비 집행이 감소했습니다.",
        "시장 상황 변화로 매출이 3억 감소했습니다.",
        "제반 여건 변동으로 비용이 1억 증가했습니다.",
        "다수의 요인으로 영업이익이 감소했습니다.",
        "전반적 영업 환경 악화로 매출이 5억 하회했습니다.",
        "여러 복합적 사유로 판관비가 2억 초과했습니다.",
        "여러 가지 요인으로 실적이 부진합니다.",
        "원인 불명 및 추후 확인 필요",
        # 단어 안쪽 부분매치(특'이사'항) 및 모호한 '시스템'·계정 꼬리('~비/~사용료/~비용') 미탐 방지
        "특이사항 없음",
        "기타 내부 이슈로 시스템 비용이 증가했습니다.",
        "기타 내부 이슈로 서버 비용이 증가했습니다.",
        "기타 내부 이슈로 유지보수비가 1억 증가했습니다.",
        "기타 내부 이슈로 클라우드 사용료가 증가했습니다.",
    ],
)
def test_원인불명_추상표현_단독을_탐지한다(text: str) -> None:
    assert detect_logic_defects(text) == (DEFECT_VAGUE_CAUSE,)


@pytest.mark.parametrize(
    "text",
    [
        "기타 내부 이슈로 비용 증가에 따른 차이 발생",
        "시장 상황 변화에 따른 매출 감소로 실적이 하락했습니다.",
        "여러 복합적 사유로 판관비가 확대되어 계획 대비 초과 발생",
    ],
)
def test_동어반복과_원인불명_2종이_동시에_고정_순서로_발동한다(text: str) -> None:
    defects = detect_logic_defects(text)
    assert defects == (DEFECT_TAUTOLOGY, DEFECT_VAGUE_CAUSE)
    assert isinstance(defects, tuple)
    assert len(defects) == len(set(defects))


@pytest.mark.parametrize(
    "text",
    [
        "전반적 영업 환경 악화에도 대형 고객사 계약 해지로 매출이 5억 감소했습니다.",
        "시장 상황 변화로 원자재 단가가 15% 상승해 비용 증가가 2억 발생했습니다.",
        "기타 내부 이슈 외에도 신규 거점 인력 충원으로 인건비가 1.5억 초과했습니다.",
        "제반 여건 변화 속에서 추석 프로모션 캠페인 집행으로 판촉비가 1억 증가했습니다.",
    ],
)
def test_추상표현과_구체원인이_병기되면_오탐하지_않는다(text: str) -> None:
    assert detect_logic_defects(text) == ()


@pytest.mark.parametrize("text", ["", "   ", "\n\t  ", "--- !!! ??? 12345"])
def test_공백_빈문자열_특수문자_경계케이스는_빈_튜플을_반환한다(text: str) -> None:
    assert detect_logic_defects(text) == ()


def test_잘못된_인자_타입은_TypeError를_발생시킨다() -> None:
    with pytest.raises(TypeError):
        detect_logic_defects(123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        detect_logic_defects("매출 증가", account_name=123)  # type: ignore[arg-type]


def test_공개_합성소명_history_13m_전체_오탐_0건과_반려건_탐지를_검증한다() -> None:
    rows = json.loads(HISTORY_13M_EXPLANATIONS.read_text(encoding="utf-8"))
    assert len(rows) == 52

    flagged: dict[str, tuple[str, ...]] = {}
    for row in rows:
        defects = detect_logic_defects(row["text"])
        if defects:
            flagged[row["doc_id"]] = defects

    # APPROVED/UNAPPROVED 50건은 오탐 0건, REJECTED 2건만 정확히 결함 판정
    assert flagged == {
        "EXP_202606_ORG_SALES_OPEX_02": (DEFECT_VAGUE_CAUSE,),
        "EXP_202609_ORG_OPS_OPEX_01": (DEFECT_TAUTOLOGY,),
    }


def test_긴_입력_공백없는_한글_2만자_및_5만자_반복도_1초_이내에_완료한다() -> None:
    assert MAX_DEFECT_SCAN_CHARS == 4_000
    cases = [
        "매출증가비용확대기타내부이슈시장상황변화" * 1_000,   # 공백 없는 한글 20,000자
        "기타 내부 이슈 " * 6_000,                             # 54,000자 반복
        "증가 " * 17_000,                                      # 51,000자 방향어 반복
        "가" * 50_000,                                         # 공백 없는 단일 한글 50,000자
    ]
    for payload in cases:
        t0 = time.perf_counter()
        result = detect_logic_defects(payload)
        elapsed = time.perf_counter() - t0
        assert isinstance(result, tuple)
        assert elapsed < 1.0, f"입력 길이 {len(payload)}자 처리 시간 초과: {elapsed:.3f}s"


def test_reconcile_explanation_연동_시_보완질문_매핑과_MISSING_RECOVERY_MONTH_합산을_검증한다() -> None:
    # 1) 추상 표현 단독 소명 → extra_defects로 전달 시 보완 질문 매핑
    raw_vague = "기타 내부 이슈로 판관비가 2억 증가했습니다."
    vague_defects = detect_logic_defects(raw_vague, account_name="판관비")
    assert vague_defects == (DEFECT_VAGUE_CAUSE,)

    llm_vague = _make_mock_llm([
        {
            "items": [
                {
                    "placeholder_id": "DOC_01:AMT_01",
                    "structural_cue": "판관비가 DOC_01:AMT_01 증가",
                    "direction": "INCREASE",
                    "is_duplicate_or_subtotal": False,
                    "parent_placeholder_id": None,
                    "impact_nature": "일회성",
                },
            ],
        },
    ])
    _, summary_vague = reconcile_explanation(
        raw_vague,
        2 * EOK,
        llm_vague,
        account_name="판관비",
        sheet_type=SheetType.OPEX,
        extra_defects=vague_defects,
    )
    assert summary_vague.status is ReconciliationStatus.MATCHED
    assert _DEFECT_QUESTION_MAP[DEFECT_VAGUE_CAUSE] in summary_vague.followup_questions

    # 2) 논리 결함 + 회수월 누락 이연(pipeline.py 담당)이 함께 합산되는지 검증
    raw_combined = "기타 내부 이슈로 매출 감소가 발생해 3억 하락했습니다."
    combined_defects = detect_logic_defects(raw_combined)
    assert combined_defects == (DEFECT_TAUTOLOGY, DEFECT_VAGUE_CAUSE)
    assert "MISSING_RECOVERY_MONTH" not in combined_defects

    llm_timing = _make_mock_llm([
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
    ])
    _, summary_combined = reconcile_explanation(
        raw_combined,
        -3 * EOK,
        llm_timing,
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

    forbidden = {"audit", "llm_client", "vector_store", "openai", "qna"}
    assert imported_roots.isdisjoint(forbidden), f"금지 모듈 import 발견: {imported_roots & forbidden}"
    assert "reconcile_explanation" in reconcile.__all__
    assert "detect_logic_defects" not in reconcile.__all__
