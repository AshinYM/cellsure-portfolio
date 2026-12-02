"""4.16.3(CELL-192) P3 계획 근거 유형 LLM 분류기 어댑터 (담당 A, 2차 선택 모듈).

자연어 계획 근거 문장을 공용 래퍼(`llm_client.LLMClient`)의 Structured Output으로
04 문서 §2.1 `BasisType` 7종(`FACT_*` 3 · `ASSUMPTION_*` 4)으로 1:1 분류한다.

판정 경계 규칙(12/1 A·B 합의):
- 입력 단위: 문장 1개 → `BasisType` 라벨 1개 (`"분류 불가"` 값 없음, 1:1 키 `SENT_nn` 검증).
- FACT vs ASSUMPTION 경계:
  - **체결·확정·고시 완료·기집행 = `FACT_*`**
  - **예정·전망·목표·가정·예상·계획 = `ASSUMPTION_*`**
    (예: "계약 체결 예정" → `ASSUMPTION_DEMAND`, "임금 인상률 3% 예상" → `ASSUMPTION_COST`)
- 세부 유형: 문장이 기대는 **전제 기준**으로 04 §2.1 정의를 따른다
  (예: 요율 변경은 비용에 반영돼도 `FACT_CALENDAR`, 경쟁사 움직임은 매출에 반영돼도 `ASSUMPTION_MACRO`).

패키지 경계 · 안전 규칙(`AGENTS.md` 4장 1·3번):
- `plan_review/` 중 이 파일(`basis_classifier.py`)만 `llm_client`를 import하며 `openai` 직접 import는 금지한다.
- `baseline.py`·`red_flags.py`·`whatif.py`는 이 모듈을 import하지 않으며 `evaluate_plan_red_flags`는 0-호출을 유지한다.
- 출력은 `BasisType` Enum만 허용하며 숫자·자유 문장을 출력하지 않는다.
- 실패 처리: LLM 오류·응답 검증 실패·1:1 키 불일치 시 빈 튜플 `()`을 반환해 `RF-10`이 `MISSING_INPUT`으로
  기록되게 한다(경보 오판 차단). 단, `LLMBudgetExceeded`는 삼키지 않고 전파한다.
- 원문 문장과 LLM 응답 본문은 로그에 남기지 않는다.
"""
from __future__ import annotations

from collections.abc import Sequence
import hashlib
import logging

from pydantic import BaseModel, ConfigDict

from llm_client import LLMBudgetExceeded, LLMClient
from plan_review.schemas import BasisType

logger = logging.getLogger(__name__)

DEFAULT_BASIS_MODEL = "gpt-4o-mini"
MAX_BASIS_SENTENCE_CHARS = 500
MAX_BASIS_BATCH_SIZE = 24

SYSTEM_PROMPT = """당신은 한국어 차년도 경영계획 근거 문장을 7종 `BasisType`으로 분류하는 재무 분석 분류기입니다.

입력으로 주어지는 각 문장(`SENT_01`, `SENT_02`, ...)에 대해 정확히 1개의 `basis_type`을 선택해 1:1로 매핑하세요.
"분류 불가"는 없으며 반드시 아래 7종 값 중 하나를 선택해야 합니다.

1. FACT(확정 사실) vs ASSUMPTION(가정·전제) 핵심 경계:
   - **이미 체결·확정·고시 완료·기집행된 사실**만 `확정사실_*`로 분류합니다.
   - **예정·전망·목표·가정·예상·계획·추진 중**인 미확정 내용은 모두 `가정_*`으로 분류합니다.
     - 예: "계약 체결 예정", "수주 추진 중" → 아직 미체결이므로 `가정_수요물량` (`확정사실_계약수주` 아님)
     - 예: "임금 인상률 3% 예상", "하반기 채용 예정" → 미확정이므로 `가정_비용집행` (`확정사실_고정비감가` 아님)

2. 세부 유형 7종 (문장이 기대는 **전제 기준**으로 분류):
   - `확정사실_계약수주` (FACT_CONTRACT): 이미 체결·확정된 공급·구독·유지보수 계약, 약정 물량, 확정 수주 잔고.
   - `확정사실_고정비감가` (FACT_FIXED_COST): 기집행 설비/CAPEX의 확정 감가상각비, 이미 체결·확정된 임단협 인건비·임대차·고정 유지비.
   - `확정사실_캘린더제도` (FACT_CALENDAR): 공휴일·영업일수 변동·설/추석 명절 이동, 선거·국제 행사 일정, 고시·공포 완료된 법정 요율·세율·규제·요금제 변경(비용 계정에 반영돼도 요율·제도 변경이 전제면 `확정사실_캘린더제도`).
   - `가정_수요물량` (ASSUMPTION_DEMAND): 미체결 신규 수주, 계약 체결 예정, 가입자·판매량·트래픽 순증 및 회복 목표·전망.
   - `가정_단가할인` (ASSUMPTION_PRICE): 판가 인상·인하, 프로모션·할인율 조정, 제품 믹스 개선에 따른 단가·ARPU 변동 가정.
   - `가정_비용집행` (ASSUMPTION_COST): 미확정 신규 채용, 임금 인상률 예상, 마케팅·광고 캠페인 예산, 외주·운영비 집행 및 절감 가정.
   - `가정_거시외부` (ASSUMPTION_MACRO): 환율·금리·물가·경기 전망, 산업 업황, 경쟁사 신제품·가격 대응 등 외부 시장 환경 전제(매출 계정에 반영돼도 경쟁사·환율·경기 전제면 `가정_거시외부`).

3. 출력 규칙:
   - 입력의 모든 `sentence_id`를 누락·중복·변경 없이 정확히 1번씩 반환하세요.
   - `sentence_id`와 `basis_type` 외의 숫자나 설명 문장은 출력하지 마세요."""

# 100% 신규 가상 합성 예시 9종 (7종 각 1건 + 경계 사례 2건, 기존 개발·확인 세트 문장 미사용)
FEW_SHOT_BLOCK = """예시 입력:
SENT_01: 지난해 11월 서명 완료한 B2B 3년 장기 유지보수 약정 물량을 매출에 반영했습니다.
SENT_02: 2025년 도입을 마친 신규 생산라인 설비의 월별 확정 감가상각비를 반영했습니다.
SENT_03: 내년 추석 연휴가 9월로 앞당겨져 9월 영업일수가 3일 줄어드는 일정을 반영했습니다.
SENT_04: 정부 고시가 완료된 내년 산업용 전력 요율 인상분을 공장 운영비에 반영했습니다.
SENT_05: 상반기 중 신규 엔터프라이즈 고객사 4곳과 계약 체결 예정으로 매출 성장을 목표했습니다.
SENT_06: 프리미엄 요금제 비중 확대와 연초 정가 4% 인상을 전제로 객단가 상승을 가정했습니다.
SENT_07: 내년 임금 인상률 3% 예상과 2분기 개발 인력 신규 채용 계획을 인건비에 반영했습니다.
SENT_08: 주요 경쟁사의 공격적 할인 공세에 따른 점유율 방어 부담을 매출 전망에 반영했습니다.
SENT_09: 하반기 플랫폼 월간 활성 사용자 15% 순증 목표를 기준으로 거래 물량을 산정했습니다.

예시 출력:
{"items": [
  {"sentence_id": "SENT_01", "basis_type": "확정사실_계약수주"},
  {"sentence_id": "SENT_02", "basis_type": "확정사실_고정비감가"},
  {"sentence_id": "SENT_03", "basis_type": "확정사실_캘린더제도"},
  {"sentence_id": "SENT_04", "basis_type": "확정사실_캘린더제도"},
  {"sentence_id": "SENT_05", "basis_type": "가정_수요물량"},
  {"sentence_id": "SENT_06", "basis_type": "가정_단가할인"},
  {"sentence_id": "SENT_07", "basis_type": "가정_비용집행"},
  {"sentence_id": "SENT_08", "basis_type": "가정_거시외부"},
  {"sentence_id": "SENT_09", "basis_type": "가정_수요물량"}
]}"""

USER_PROMPT_TEMPLATE = (
    "{few_shot}\n\n"
    "---\n"
    "아래 각 문장을 7종 `BasisType`으로 분류하세요:\n"
    "{numbered_sentences}"
)


class _BasisItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sentence_id: str
    basis_type: BasisType


class _BasisClassificationEnvelope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: tuple[_BasisItem, ...]


def basis_prompt_sha256() -> str:
    """근거 분류 시스템 프롬프트 + Few-shot + 사용자 프롬프트 틀의 결정론적 SHA-256 해시를 반환한다."""
    payload = f"{SYSTEM_PROMPT}\n---\n{FEW_SHOT_BLOCK}\n---\n{USER_PROMPT_TEMPLATE}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_inputs(texts: Sequence[str], llm_client: LLMClient, model: str | None) -> list[str]:
    if isinstance(texts, (str, bytes)) or not isinstance(texts, Sequence):
        raise TypeError("texts는 문자열 시퀀스여야 합니다")
    if not isinstance(llm_client, LLMClient):
        raise TypeError("llm_client는 LLMClient 인스턴스여야 합니다")
    if model is not None and not isinstance(model, str):
        raise TypeError("model은 문자열 또는 None이어야 합니다")
    cleaned: list[str] = []
    for item in texts:
        if not isinstance(item, str):
            raise TypeError("texts의 각 원소는 문자열이어야 합니다")
        trimmed = item.strip()[:MAX_BASIS_SENTENCE_CHARS]
        if trimmed:
            cleaned.append(trimmed)
    return cleaned


def _classify_batch(
    batch: Sequence[str],
    llm_client: LLMClient,
    target_model: str,
) -> tuple[BasisType, ...] | None:
    expected_ids = tuple(f"SENT_{idx:02d}" for idx in range(1, len(batch) + 1))
    numbered = "\n".join(f"{sid}: {text}" for sid, text in zip(expected_ids, batch))
    user_prompt = USER_PROMPT_TEMPLATE.format(few_shot=FEW_SHOT_BLOCK, numbered_sentences=numbered)
    try:
        envelope = llm_client.call_structured(
            user_prompt,
            _BasisClassificationEnvelope,
            system_prompt=SYSTEM_PROMPT,
            model=target_model,
            temperature=0,
        )
    except LLMBudgetExceeded:
        raise
    except Exception as exc:
        logger.warning(
            "basis_classifier failed: kind=call_failed batch_size=%d error_type=%s",
            len(batch),
            type(exc).__name__,
        )
        return None
    if len(envelope.items) != len(expected_ids):
        logger.warning(
            "basis_classifier failed: kind=length_mismatch batch_size=%d error_type=none",
            len(batch),
        )
        return None
    by_id = {item.sentence_id: item.basis_type for item in envelope.items}
    if set(by_id.keys()) != set(expected_ids):
        logger.warning(
            "basis_classifier failed: kind=key_mismatch batch_size=%d error_type=none",
            len(batch),
        )
        return None
    return tuple(by_id[sid] for sid in expected_ids)


def classify_plan_bases(
    texts: Sequence[str],
    llm_client: LLMClient,
    *,
    model: str | None = None,
) -> tuple[BasisType, ...]:
    """자연어 계획 근거 문장 시퀀스를 `BasisType` 7종으로 1:1 분류한다.

    공백/빈 문장은 제외하고 유효 문장만 분류하므로 반환 길이가 입력 `texts` 길이보다 짧을 수 있으며,
    유효 문장이 없으면 LLM 호출 0회로 `()`을 반환한다.
    LLM 오류·응답 검증 실패·1:1 키 불일치 시 warning 로그(원문·응답 미포함)를 남기고 빈 튜플 `()`을
    반환해 호출부가 `RF-10 MISSING_INPUT`으로 처리할 수 있게 한다(부분 실패 시에도 원자적으로 `()` 반환).

    Raises:
        TypeError: 입력 인자 타입 오류(LLM 호출 전 차단).
        LLMBudgetExceeded: 호출 상한 또는 추정 비용 상한 초과(삼키지 않고 전파).
    """
    cleaned = _validate_inputs(texts, llm_client, model)
    target_model = model or getattr(llm_client, "llm_model", None) or DEFAULT_BASIS_MODEL
    classified: list[BasisType] = []
    for start in range(0, len(cleaned), MAX_BASIS_BATCH_SIZE):
        batch_result = _classify_batch(cleaned[start : start + MAX_BASIS_BATCH_SIZE], llm_client, target_model)
        if batch_result is None:
            return ()
        classified.extend(batch_result)
    return tuple(classified)
