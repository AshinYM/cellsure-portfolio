"""P2 F5 소명 논리 결함 탐지 LLM 독립 판정기 모듈 (담당 B, CELL-207).

공용 래퍼(`llm_client.LLMClient`)의 Structured Output 단일 진입점으로
다음 2종의 논리 결함을 독립 판정한다.
결함 코드 키는 `reconcile/amount_reconciler.py`의 `_DEFECT_QUESTION_MAP`과 정확히 일치한다.

- `"동어반복_단순재진술"`: 구체적 운영·외부 원인 없이 계정명·수치·증감 방향·비교 기준 또는
  상위 집계 계정의 증감만 반복하는 단순 재진술
- `"원인불명_추상표현"`: 구체적 이벤트·대상 없이 추상적·회피성 표현에 의존하는 소명
  (추상 표현과 함께 구체적 원인이 병기되어 있으면 정상으로 판정한다.)

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `llm_client`와 표준 라이브러리·`pydantic`만 참조하며 `audit/`·`vector_store`·`qna/`·`openai`를 직접 import하지 않는다.
- `MISSING_RECOVERY_MONTH`는 `reconcile/pipeline.py`(담당 A)가 담당하므로 여기서 생성하지 않는다.
- 공백/빈 입력은 LLM 호출 0회로 단축 반환한다.
- 호출 측 `LLMClient`는 `max_tokens=DEFAULT_DEFECT_MAX_TOKENS`, `timeout_seconds=DEFAULT_DEFECT_TIMEOUT_SECONDS`를
  명시해 생성하는 것을 권장하며, `LLMClient.call_structured`가 API 호출 시 `max_tokens`·`timeout`을 전달한다.
"""
from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, field_validator

from llm_client import LLMClient

DEFECT_TAUTOLOGY = "동어반복_단순재진술"
DEFECT_VAGUE_CAUSE = "원인불명_추상표현"

DEFAULT_DEFECT_MODEL = "gpt-4o-mini"
DEFAULT_DEFECT_MAX_TOKENS = 256
DEFAULT_DEFECT_TIMEOUT_SECONDS = 15
MAX_DEFECT_SCAN_CHARS = 4_000

_EVIDENCE_QUOTE_MAX_CHARS = 40
_REASONING_MAX_CHARS = 80

SYSTEM_PROMPT = """당신은 한국어 재무 실적 소명 문장의 논리 결함을 판정하는 감사 분석기입니다.

입력 소명 본문(선택적으로 계정명 포함)을 읽고 다음 2가지 결함 여부를 독립적으로 판정합니다.

1. `is_tautology` (`동어반복_단순재진술`):
   - 구체적인 운영·외부 원인(물량·단가·수주·계약·채용·캠페인·설비·이연·역분개 등) 없이
     계정명·수치·증감 방향·비교 기준(계획 대비, 전년 대비 등)·단순 부사(일시적으로, 전반적으로, 크게 등)만
     반복 재진술한 경우 `true`입니다.
   - **상위 집계 계정**(영업비용·판관비·판매관리비·판매비와관리비·일반관리비·관리비·제조원가·영업외비용·영업외수익)의
     증감만 원인으로 댄 경우도 동어반복(`true`)입니다 (예: "영업비용 증가로 영업이익 감소", "판관비 증가로 비용 증가").
   - **`매출원가` 구분:** "물류비 증가로 매출원가 증가"처럼 하위 비용 항목이 원인 자리에 온 경우는 **정상(`false`)**,
     "매출원가 증가로 영업이익 감소"처럼 영업이익 설명에서 상위 집계 계정만 댄 경우는 **동어반복(`true`)**입니다.
   - 띄어 쓴 계정 표현("서버 비용 증가", "클라우드 사용료 증가")도 구체 원인 없이 증감만 말하면 `true`입니다.
   - 단, `is_vague_cause=true`인 문장에서 증감 표현이 1회뿐이고 추상 사유가 원인으로 제시된 경우
     (예: "기타 내부 이슈로 판관비가 2억 증가했습니다")는 동어반복(`false`)이 아니라 원인불명 단독입니다.
     추상 표현 밖에서도 증감/결과 표현이 중복 재진술될 때만 둘 다 `true`로 둡니다.

2. `is_vague_cause` (`원인불명_추상표현`):
   - 구체적인 이벤트·대상 없이 추상적·회피성 표현("기타 내부 이슈", "내부 사정", "시장 상황 변화",
     "제반 여건", "복합적 요인", "원인 미파악", "추후 확인 필요", "~ 관련 이슈/사항/문제" 등)에만
     의존한 경우 `true`입니다.
   - 추상 표현과 함께 쓰인 주어 선행 어순(예: "운반비가 기타 내부 이슈로 증가")이나
     단순 계정 수식어(예: "기타 내부 이슈로 온라인 매출이 감소")는 구체 원인이 아니므로 `true`입니다.
   - 추상 표현과 함께 구체적인 운영·외부 원인(예: 원자재 단가 상승, 신규 인력 충원, 납품 지연 등)이
     병기되어 있으면 `false`(정상)입니다.

3. 정상(`is_tautology=false, is_vague_cause=false`) 기준:
   - 구체적 운영·외부 원인이 명시된 경우(계약종료, 작업완료, 공장설비 노후, 원재료 투입 증가, 수요 위축 등).
   - 구체적 **하위 계정/비용 항목**이 상위 계정의 원인으로 제시된 경우(예: "물류비 증가로 매출원가 증가", "인건비 증가로 판관비 증가").
   - "납품 지연 관련 문제"처럼 구체적 이벤트가 포함된 경우.

4. Evidence-First 출력 규칙:
   - `evidence_quote`에 판정 근거가 되는 원문 구절을 40자 이내로 먼저 인용합니다.
   - `reasoning`에 판정 이유를 1문장(80자 이내)으로 간결하게 적습니다."""

# 100% 신규 가상 합성 예시 7종 (개발/확인 세트 및 단위 테스트 문장 미사용)
FEW_SHOT_BLOCK = """예시 1 (정상 — 하위 비용 항목이 상위 계정의 원인):
계정명: 판관비
소명 본문: "복리후생비 증가로 판관비가 8,000만원 초과 집행되었습니다."
출력: {"evidence_quote": "복리후생비 증가로 판관비가", "is_tautology": false, "is_vague_cause": false, "reasoning": "하위 비용 항목(복리후생비)이 상위 계정(판관비)의 원인으로 제시되어 정상입니다."}

예시 2 (정상 — 추상 표현과 구체 원인이 병기):
계정명: 매출액
소명 본문: "대외 환경 변화 속에서도 동남아 총판 신규 출하 확대로 매출이 2.4억 늘었습니다."
출력: {"evidence_quote": "동남아 총판 신규 출하 확대로", "is_tautology": false, "is_vague_cause": false, "reasoning": "추상 표현이 있으나 신규 출하 확대라는 구체적 운영 원인이 병기되어 정상입니다."}

예시 3 (동어반복 — 상위 집계 계정으로 영업이익 설명):
계정명: 영업이익
소명 본문: "영업비용 증가로 영업이익이 계획 대비 5억 줄었습니다."
출력: {"evidence_quote": "영업비용 증가로 영업이익이", "is_tautology": true, "is_vague_cause": false, "reasoning": "상위 집계 계정(영업비용)의 증감만으로 영업이익 변동을 설명한 동어반복입니다."}

예시 4 (동어반복 — 부사 포함 단순 재진술):
계정명: 통신비
소명 본문: "통신비가 계획 대비 일시적으로 1,200만원 증가했습니다."
출력: {"evidence_quote": "통신비가 계획 대비 일시적으로", "is_tautology": true, "is_vague_cause": false, "reasoning": "구체적 원인 없이 비교 기준과 부사·증감 방향만 재진술한 동어반복입니다."}

예시 5 (원인불명 — 주어 선행 어순 + 추상 표현):
계정명: 지급임차료
소명 본문: "지급임차료가 내부 운영 사정으로 6,000만원 증가했습니다."
출력: {"evidence_quote": "내부 운영 사정으로", "is_tautology": false, "is_vague_cause": true, "reasoning": "주어 계정 외에 추상적 사유(내부 운영 사정)만 기재된 원인불명 소명입니다."}

예시 6 (원인불명 — '~ 관련 이슈/사항/문제' 단독):
계정명: 매출액
소명 본문: "기타 정산 관련 사항으로 온라인 매출이 1.1억 감소했습니다."
출력: {"evidence_quote": "기타 정산 관련 사항으로", "is_tautology": false, "is_vague_cause": true, "reasoning": "구체 이벤트 없이 '~ 관련 사항'에만 의존하며 수식어(온라인)는 원인이 아닙니다."}

예시 7 (동시 발동 — 추상 표현 + 증감 중복 재진술):
계정명: 영업비용
소명 본문: "제반 여건 변동으로 비용 증가가 확대되어 3억 초과되었습니다."
출력: {"evidence_quote": "제반 여건 변동으로 비용 증가가 확대", "is_tautology": true, "is_vague_cause": true, "reasoning": "추상 표현에 의존하면서 증감·초과 표현을 중복 재진술해 2종 결함이 모두 해당합니다."}"""

USER_PROMPT_TEMPLATE = (
    "{few_shot}\n\n"
    "---\n"
    "{context_header}"
    "소명 본문:\n{raw_text}"
)


class DefectJudgment(BaseModel):
    """LLM Structured Output 논리 결함 판정 결과."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_quote: str
    is_tautology: bool
    is_vague_cause: bool
    reasoning: str

    @field_validator("evidence_quote", mode="before")
    @classmethod
    def _truncate_evidence_quote(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()[:_EVIDENCE_QUOTE_MAX_CHARS]
        return value

    @field_validator("reasoning", mode="before")
    @classmethod
    def _truncate_reasoning(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()[:_REASONING_MAX_CHARS]
        return value


def defect_prompt_sha256() -> str:
    """결함 탐지 시스템 프롬프트 + Few-shot + 사용자 프롬프트 틀의 결정론적 SHA-256 해시를 반환한다."""
    payload = f"{SYSTEM_PROMPT}\n---\n{FEW_SHOT_BLOCK}\n---\n{USER_PROMPT_TEMPLATE}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _build_user_prompt(raw_text: str, account_name: str | None) -> str:
    cleaned_account = account_name.strip() if account_name else ""
    context_header = f"계정명: {cleaned_account}\n" if cleaned_account else ""
    return USER_PROMPT_TEMPLATE.format(
        few_shot=FEW_SHOT_BLOCK,
        context_header=context_header,
        raw_text=raw_text,
    )


def detect_logic_defects_detail(
    raw_text: str,
    llm_client: LLMClient,
    *,
    account_name: str | None = None,
    model: str | None = None,
) -> DefectJudgment | None:
    """소명 원문에서 논리 결함 상세 판정(`DefectJudgment`)을 반환한다.

    공백/빈 입력은 LLM을 호출하지 않고 `None`을 반환한다.
    전파 예외: `LLMBudgetExceeded`(예산·호출 상한 초과), `RuntimeError`(LLM 안전 거부),
    `ValueError`(Structured Output 파싱 실패), `TypeError`(입력 인자 타입 오류).
    """
    if not isinstance(raw_text, str):
        raise TypeError(f"raw_text는 문자열이어야 합니다: {raw_text!r}")
    if account_name is not None and not isinstance(account_name, str):
        raise TypeError(f"account_name은 문자열 또는 None이어야 합니다: {account_name!r}")
    if model is not None and not isinstance(model, str):
        raise TypeError(f"model은 문자열 또는 None이어야 합니다: {model!r}")

    scanned = raw_text[:MAX_DEFECT_SCAN_CHARS].strip()
    if not scanned:
        return None

    user_prompt = _build_user_prompt(scanned, account_name)
    target_model = model or getattr(llm_client, "llm_model", None) or DEFAULT_DEFECT_MODEL
    return llm_client.call_structured(
        user_prompt,
        DefectJudgment,
        system_prompt=SYSTEM_PROMPT,
        model=target_model,
        temperature=0.0,
    )


def detect_logic_defects(
    raw_text: str,
    llm_client: LLMClient,
    *,
    account_name: str | None = None,
    model: str | None = None,
) -> tuple[str, ...]:
    """소명 원문에서 논리 결함 코드(`동어반복_단순재진술`, `원인불명_추상표현`)를 탐지한다.

    반환값은 `reconcile_explanation(..., extra_defects=...)`에 바로 전달할 수 있는
    불변 `tuple[str, ...]`이며, 중복 없이 고정 순서로 반환한다.
    공백/빈 입력은 LLM 호출 0회로 즉시 `()`를 반환한다.
    전파 예외: `LLMBudgetExceeded`, `RuntimeError`, `ValueError`, `TypeError`.
    """
    judgment = detect_logic_defects_detail(
        raw_text,
        llm_client,
        account_name=account_name,
        model=model,
    )
    if judgment is None:
        return ()

    defects: list[str] = []
    if judgment.is_tautology:
        defects.append(DEFECT_TAUTOLOGY)
    if judgment.is_vague_cause:
        defects.append(DEFECT_VAGUE_CAUSE)
    return tuple(defects)
