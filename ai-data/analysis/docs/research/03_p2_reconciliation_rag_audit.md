## 핵심 결정 요약 & 목차(TOC)
> 참고 설계(비확정). 충돌 시 `AGENTS.md`·`contracts.py`(확정 계약) 우선 — 이 문서를 근거로 확정 계약·코드를 바꾸지 않는다. 통째로 읽지 말고 아래 라인 범위만 부분 열람한다(라인은 이 파일 기준). 코드 예시의 float·억원은 천원 `int` + 비율 `Decimal`로 바꿔 이식한다.

- **분리 원칙**: LLM은 항목별 원문 금액·단위·부호·부모 여부·결함만 추출, 단위 환산·부호 합산·잔액 판정은 Python(`Decimal`).
- **7대 예외**: 중복 계상(parent 제외, leaf만 합산) · 상쇄(부호 합산) · 단위 혼용·생략("1억 5천") · 범위·근사(min/max) · 비율(%) · M:N 셀 귀속(`target_cell_id`) · 금액 전면 누락.
- **판정 상태**: `RECONCILED`·`RECONCILED_APPROX`·`PARTIAL_UNEXPLAINED`·`OVER_EXPLAINED`·`SIGN_MISMATCH`·`NO_AMOUNT_PROVIDED`. ※ 확정 `ReconciliationStatus`는 `MATCHED`·`UNDER_EXPLAINED`·`OVER_EXPLAINED`·`NO_AMOUNT_MENTIONED`(+`SIGN_MISMATCH` 예약).
- **허용 오차(제안값)**: `max(|갭|×10%, 0.5억)`. ※ `AGENTS.md` 3장의 '천원 정수 정확 일치' 규칙과 적용 범위를 먼저 합의한다. 보완 질문은 Python 템플릿 슬롯 바인딩(숫자 환각 0%).
- **성격 5분류**: `구조적_BAU`·`시점차_이연`(회수 예정월 필수)·`일회성_비경상`·`역분개_충당정산`·`시즌_캘린더`. 논리 결함 코드 5종(동어반복·원인불명 추상·회수시점 누락·회계용어만·금액 근거 누락).
- **RAG 감사 4규칙**(Chroma `where` = 조직×계정×기간): `CHRONIC_ONE_OFF`(6개월 내 유사 일회성 2회+) · `ZOMBIE_TIMING`(직전 3개월 중 2개월+ 연속 동일 방향 이연, 회수 0) · `PHANTOM_REVERSAL`(직전 2개월 반대 부호 갭 ≥50% 없음) · `UNVERIFIED_SEASONAL`(전년 동월 패턴 없음). 유사도 small 0.55, bge-m3 0.68.
- **입력 템플릿 4필드(30초)**와 **Golden 12케이스**(TC-01~12). 합격 기준: 금액 정합 TC-01~07 100%, 잔액 탐지 재현율 100%, 결함 F1 ≥0.90, RAG 적발 100%, 질문 숫자 환각 0%.

| 섹션 | 라인 | 핵심 내용 (소절 시작 라인) |
| --- | --- | --- |
| §1 금액 정합성 | 26–296 | 추출 스키마 · `reconcile_cell_amounts` · 보완 질문 — 분리 원칙 L28 · 7대 예외 L42 · 스키마·프롬프트 L56 · 정산기·예시 L148 |
| §2 RAG 반복 감사 | 298–430 | 만성 일회성·좀비 이연 적발 — 성격 5분류 L300 · 4대 감사 규칙·코드 L312 |
| §3 입력 템플릿 | 432–463 | 30초 입력 · 실시간 잔액 미터 — 4필드 구조 L436 |
| §4 Golden 정답표 | 465–492 | TC-01~12 · pytest 체크리스트 — 12 시나리오 L469 · 합격 기준 L486 |

# 대기업 FP&A 구술/자연어 갭 소명 금액 정합성·논리 완성도 검증 및 RAG 감사 모듈 설계서

> [!IMPORTANT]
> 본 설계서는 **증빙 공문서 없는 짧은 자연어 소명 텍스트**와 **M:N(소명 1건 ↔ 다수 갭 셀)** 구조를 전제로, **LLM은 구조화 추출만 수행하고 모든 단위 환산·부호 계산·합산·이력 판정은 Python(`Decimal` + Chroma RAG)이 수행**하는 감사(Audit & Reconciliation) 파이프라인을 정리했습니다.

---

## 1. 소명 금액 정합성 검증 (Variance Amount Reconciliation)

### 1.1 핵심 분리 원칙: LLM 추출(Extraction) vs Python 정산(Reconciliation)

자연어 소명에서 금액 정합성을 검증할 때 LLM에게 *"소명 금액을 합산해서 50억과 비교해줘"*라고 시키면 **중복 계상, 상쇄(Offset) 부호 오류, 한국어 단위 생략("1억 5천")**에서 20~30% 이상 오답이 발생합니다.

```mermaid
flowchart LR
    A["자연어 소명 + 연결된 갭 셀 목록"] --> B["LLM Structured Output<br/>(항목별 원문금액·단위·방향·부모여부·결함만 추출)"]
    B --> C["Python Korean Unit Parser<br/>(Decimal 억원 정규화)"]
    C --> D["Python Reconciler<br/>(Leaf 필터링 + 부호 합산 + Residual 계산)"]
    D --> E["판정 상태코드 &<br/>슬롯 바인딩 보완 질문 생성"]
```

---

### 1.2 실무 필수 7대 예외처리 패턴 (Edge-Case Guardrails)

| # | 예외 유형 | 실제 현업 소명 예시 | 잘못된 naive 처리 | 올바른 설계 패턴 (LLM 스키마 + Python 로직) |
| :-: | :--- | :--- | :--- | :--- |
| 1 | **중복 계상 (Parent-Child)** | `"총 30억 초과(신규 프로모션 20억, 외주비 10억)"` | 30+20+10 = **60억** 오탐 | LLM이 `"총 30억"`에 `is_parent_subtotal=true` 마킹 → Python은 **`leaf` 항목만 합산(30억)** 후 parent와 교차 검증 |
| 2 | **상쇄 (Offset / Netting)** | `"프로모션 +35억 집행했으나 외주 이연 -15억 절감"` | 35+15 = **50억** 오탐 | LLM이 `account_delta_sign` (`+1` 증가 / `-1` 감소) 추출 → Python이 **부호 합산 `(+35)+(-15)=+20억`** 계산 |
| 3 | **단위 혼용·생략** | `"1억 5천 추가, 라이선스 500백만원, 서버 2억"` | `"5천"`을 5,000원으로 오파싱 | LLM이 문맥상 원문(`raw_amount_text`)과 `normalized_unit`(`억원`/`백만원`/`천원`) 분리 추출 → Python `Decimal` 변환 |
| 4 | **범위·근사 표현** | `"프로모션 약 18~22억 수준 발생"` | 단일값 강제 추출 시 오차 발생 | `amount_min`, `amount_max`, `is_approximate=true` 추출 → 실제 갭이 **`[min, max]` 구간**에 걸리면 `RECONCILED_APPROX` 판정 |
| 5 | **비율(%) 기재** | `"전년비 단가 10% 상승 영향"` | 금액 미기재로 오판 | `unit="PERCENT"` + `percent_base="PY"` 추출 → Python이 `PY금액 × 0.10`으로 참고 환산 (추정치 플래그 부착) |
| 6 | **M:N 다중 셀 묶음** | 1건 소명이 `[매출 -30억]`, `[외주비 -10억]` 동시 연결 | 두 셀을 한 덩어리로 합산 | 항목별 `target_cell_id` 매핑. 미지정 시 영업이익 통합 정합 체크 후 `"셀별 금액 분리 보완 요청"` 발행 |
| 7 | **금액 전면 누락** | `"신규 프로모션 확대 및 외주비 증가 영향"` | 합계 0원 → 미소명 100%와 혼동 | 추출 항목 `amount`가 모두 `null`이면 `NO_AMOUNT_PROVIDED` 코드 분리 (중요성 임계치 이상이면 금액 기재 요청) |

---

### 1.3 LLM Structured Output 스키마 & 프롬프트 핵심 지침

#### Pydantic v2 출력 스키마 (추출 전용 — 계산 필드 절대 금지)
```python
from enum import Enum
from typing import List, Optional, Literal
from pydantic import BaseModel, Field

class AmountUnit(str, Enum):
    KRW_100M = "억원"
    KRW_1M = "백만원"
    KRW_1K = "천원"
    KRW_1 = "원"
    PERCENT = "%"
    UNKNOWN = "미상"

class ClaimedNature(str, Enum):
    STRUCTURAL_BAU = "구조적_BAU"
    TIMING_SHIFT = "시점차_이연"
    ONE_OFF = "일회성_비경상"
    ACCRUAL_REVERSAL = "역분개_충당정산"
    SEASONAL = "시즌_캘린더"
    UNKNOWN = "미명시"

class DefectCode(str, Enum):
    TAUTOLOGY = "동어반복_단순재진술"          # 예: "비용 증가로 초과"
    BLACK_BOX = "원인불명_추상표현"            # 예: "이슈 발생", "시장 상황"
    UNBOUNDED_TIMING = "회수시점_누락_이연"     # 예: "이연됨" (언제 반영되는지 없음)
    JARGON_ONLY = "회계용어만_기재"            # 예: "정산 반영", "배부 차이"
    MISSING_AMOUNT = "금액_근거_누락"          # 금액 언급 전혀 없음

class ExtractedCauseItem(BaseModel):
    cause_summary: str = Field(description="원인 항목 요약 (15자 이내)")
    target_cell_id: Optional[str] = Field(
        default=None,
        description="입력 linked_cells 중 이 원인 항목이 귀속되는 cell_id. 특정 불가 시 null."
    )
    raw_amount_text: Optional[str] = Field(
        default=None, description="원문에 적힌 금액 표현 그대로 발췌 (예: '20억', '1억 5천', '10~15억'). 없으면 null"
    )
    numeric_min: Optional[float] = Field(
        default=None, description="raw_amount_text의 숫자(단위 적용 전 원숫자). 범위면 하한, 단일값이면 해당 값"
    )
    numeric_max: Optional[float] = Field(
        default=None, description="범위면 상한, 단일값이면 numeric_min과 동일"
    )
    unit: AmountUnit = Field(default=AmountUnit.UNKNOWN, description="문맥상 확인되는 단위")
    account_delta_sign: Literal[1, -1, 0] = Field(
        description="해당 계정 금액 자체를 늘리면 +1, 줄이면 -1, 불명확하면 0 (유불리가 아니라 계정 수치 증감 방향)"
    )
    is_parent_subtotal: bool = Field(
        default=False,
        description="'총 30억 중 A 20억, B 10억'에서 '총 30억'처럼 하위 항목의 합계/상위 표현이면 true"
    )
    is_approximate: bool = Field(default=False, description="'약', '내외', '~' 등 근사/범위 표현 여부")
    claimed_nature: ClaimedNature = Field(description="소명 텍스트에 드러난 변동 성격")
    expected_reversal_month: Optional[str] = Field(
        default=None, description="시점차/이연인 경우 명시된 회수/반영 예정 월 (예: '2026-10', '익월', '4분기'). 없으면 null"
    )
    evidence_quote: str = Field(description="원문에서 추출한 근거 구절")

class CommentaryAuditExtraction(BaseModel):
    commentary_id: str
    items: List[ExtractedCauseItem] = Field(description="소명 내 개별 원인 항목 목록")
    detected_defects: List[DefectCode] = Field(
        default_factory=list, description="소명 논리 완성도 결함 코드 목록"
    )
    is_tautological: bool = Field(
        description="실질적 비즈니스/운영 원인(물량·단가·프로젝트·이벤트·채용 등) 없이 수치 증감만 말바꿔 반복했는지 여부"
    )
    normalized_cause_for_rag: str = Field(
        description="과거 이력 RAG 검색용 순수 원인 문장 (조직명·금액·월 숫자 제거, 35자 이내)"
    )
```

#### 프롬프트 핵심 지침 (System Prompt Blueprint)
```text
[역할] 대기업 경영기획실(FP&A) 소명 감사 추출기.
[절대 금지]
1. 금액을 절대 더하거나 빼거나 단위 환산하지 마세요. 원문의 숫자와 단위만 분리 추출하세요.
2. "총 30억 초과(A 20억, B 10억)"처럼 전체와 세부가 함께 나오면, 전체 항목에 `is_parent_subtotal=true`를 반드시 지정하세요.
3. "1억 5천"처럼 뒷단위가 생략된 경우 `numeric_min=1.5, unit="억원"`으로, "프로모션 20, 외주 10억"처럼 앞단위가 생략된 경우 문맥상 둘 다 `unit="억원"`으로 추출하세요.
4. `account_delta_sign`은 영업이익 유불리가 아니라 **해당 계정 숫자 자체의 증감(+1 증가 / -1 감소)**입니다.
   - 예: 외주비(비용 계정) "10억 이연 절감" → 비용 숫자가 줄어들었으므로 `account_delta_sign = -1`.
5. [동어반복/모호 판별 기준] 아래 중 하나라도 해당하면 `detected_defects`에 체크하세요:
   - 계정명/증감 표현만 반복 ("광고비 초과 집행", "매출 부진", "전년비 상승") → `동어반복_단순재진술`
   - 구체 대상·행위 없는 추상어 ("내부 이슈", "영업 환경 변화", "기타 요인") → `원인불명_추상표현`
   - "이연/이월/선집행"을 언급했으나 언제 해소되는지(익월/4분기 등) 미기재 → `회수시점_누락_이연`
```

---

### 1.4 실제 적용 가능한 JSON 입출력 예시 & Python 정산/보완 질문 생성기

#### 입력 JSON (1건 소명, 1개 갭 셀: 외주/마케팅 복합 비용 `+50.0억` 초과 사례)
```json
{
  "commentary_id": "CMT-202609-014",
  "org_id": "DIV_MEDIA",
  "linked_cells": [
    {
      "cell_id": "CELL-OPEX-MKT-01",
      "account_id": "OPEX_MKT_OUT",
      "account_name": "마케팅·외주비",
      "actual_gap_krw_100m": 50.0,
      "gap_direction": "계정증가(+50.0억, 비용초과/불리)"
    }
  ],
  "raw_text": "신규 프로모션 20억 집행, 외주비 이연 10억 발생 및 기타 내부 이슈로 비용 초과됨"
}
```

#### Python 정산 엔진 + 보완 질문 생성기 (Zero-Hallucination 슬롯 바인딩)
```python
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List

UNIT_TO_100M = {
    "억원": Decimal("1"),
    "백만원": Decimal("0.01"),
    "천원": Decimal("0.00001"),
    "원": Decimal("0.00000001"),
}

def reconcile_cell_amounts(
    actual_gap_100m: Decimal,
    extracted_items: List[Dict[str, Any]],
    detected_defects: List[str],
    tolerance_pct: Decimal = Decimal("0.10"),   # 10% 허용 오차
    tolerance_abs: Decimal = Decimal("0.5"),    # 또는 절대 0.5억(5천만원) 이내
) -> Dict[str, Any]:
    q = lambda x: x.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    # 1) 중복 계상 방지: parent/subtotal 제외하고 leaf 항목만 필터링
    leaf_items = [it for it in extracted_items if not it.get("is_parent_subtotal", False)]
    quantified = [it for it in leaf_items if it.get("numeric_min") is not None and it.get("unit") in UNIT_TO_100M]

    if not quantified:
        return {
            "status": "NO_AMOUNT_PROVIDED",
            "actual_gap_100m": float(q(actual_gap_100m)),
            "explained_min_100m": 0.0,
            "explained_max_100m": 0.0,
            "unexplained_residual_100m": float(q(actual_gap_100m)),
            "coverage_pct": 0.0,
            "followup_questions": [
                f"실제 갭({actual_gap_100m:+.1f}억원)에 대한 원인별 금액 내역이 기재되지 않았습니다. 주요 원인별 금액(억원 기준)을 기입해 주세요."
            ],
        }

    # 2) Python Decimal 부호 합산 (상쇄/범위 모두 처리)
    sum_min, sum_max = Decimal("0"), Decimal("0")
    for it in quantified:
        mult = UNIT_TO_100M[it["unit"]]
        sign = Decimal(str(it["account_delta_sign"] or 1))
        v_min = Decimal(str(it["numeric_min"])) * mult * sign
        v_max = Decimal(str(it.get("numeric_max", it["numeric_min"]))) * mult * sign
        sum_min += min(v_min, v_max)
        sum_max += max(v_min, v_max)

    # 기준 잔액 계산 (구간이 actual_gap을 포함하면 잔액 0)
    if sum_min <= actual_gap_100m <= sum_max:
        residual = Decimal("0")
        explained_mid = actual_gap_100m
    else:
        explained_mid = (sum_min + sum_max) / Decimal("2")
        residual = actual_gap_100m - explained_mid

    abs_gap = abs(actual_gap_100m)
    allowed_tol = max(abs_gap * tolerance_pct, tolerance_abs)
    coverage = (explained_mid / actual_gap_100m * Decimal("100")) if actual_gap_100m != 0 else Decimal("100")

    # 3) 정합 상태 판정
    if actual_gap_100m * explained_mid < 0:
        status = "SIGN_MISMATCH"
    elif abs(residual) <= allowed_tol:
        status = "RECONCILED_APPROX" if any(it.get("is_approximate") for it in quantified) else "RECONCILED"
    elif abs(explained_mid) < abs_gap:
        status = "PARTIAL_UNEXPLAINED"
    else:
        status = "OVER_EXPLAINED"

    # 4) 결정론적 보완 질문 자동 생성 (숫자 환각 0%)
    questions: List[str] = []
    if status == "PARTIAL_UNEXPLAINED":
        questions.append(
            f"[금액 미소명] 실제 갭 {actual_gap_100m:+.1f}억원 중 {explained_mid:+.1f}억원({q(coverage)}%)만 소명되어 "
            f"미소명 잔액 {residual:+.1f}억원이 남아 있습니다. 잔액의 주요 원인 항목과 금액을 회신해 주세요."
        )
    elif status == "OVER_EXPLAINED":
        questions.append(
            f"[금액 초과] 소명 합계({explained_mid:+.1f}억원)가 실제 갭({actual_gap_100m:+.1f}억원)을 초과합니다. "
            f"중복 기재, 단위 오기 또는 상쇄(절감/감소) 요인 누락 여부를 확인해 주세요."
        )
    elif status == "SIGN_MISMATCH":
        questions.append(
            f"[방향 불일치] 실제 갭은 {actual_gap_100m:+.1f}억원이나 소명 내역은 반대 방향({explained_mid:+.1f}억원)으로 기재되었습니다."
        )

    # 논리 결함별 보완 질문 추가
    defect_q_map = {
        "동어반복_단순재진술": "[원인 보완] 단순 수치 증감 표현 외에 구체적인 운영 원인(물량·단가·프로젝트·채용 등)을 명시해 주세요.",
        "원인불명_추상표현": "[구체화 요청] '기타 내부 이슈/시장 상황' 등 추상 표현의 구체적 이벤트명과 영향 금액을 보완해 주세요.",
        "회수시점_누락_이연": "[이연 시점] '이연/이월'로 기재한 항목이 어느 월/분기에 실제 반영(해소)될 예정인지 명시해 주세요.",
    }
    for d in detected_defects:
        if d in defect_q_map:
            questions.append(defect_q_map[d])

    return {
        "status": status,
        "actual_gap_100m": float(q(actual_gap_100m)),
        "explained_mid_100m": float(q(explained_mid)),
        "unexplained_residual_100m": float(q(residual)),
        "coverage_pct": float(q(coverage)),
        "followup_questions": questions,
    }
```

#### 최종 출력 JSON 예시 (위 입력에 대한 결과)
```json
{
  "commentary_id": "CMT-202609-014",
  "cell_id": "CELL-OPEX-MKT-01",
  "reconciliation": {
    "status": "PARTIAL_UNEXPLAINED",
    "actual_gap_100m": 50.0,
    "explained_mid_100m": 30.0,
    "unexplained_residual_100m": 20.0,
    "coverage_pct": 60.0
  },
  "detected_defects": ["원인불명_추상표현", "회수시점_누락_이연"],
  "followup_questions": [
    "[금액 미소명] 실제 갭 +50.0억원 중 +30.0억원(60.0%)만 소명되어 미소명 잔액 +20.0억원이 남아 있습니다. 잔액의 주요 원인 항목과 금액을 회신해 주세요.",
    "[구체화 요청] '기타 내부 이슈/시장 상황' 등 추상 표현의 구체적 이벤트명과 영향 금액을 보완해 주세요.",
    "[이연 시점] '이연/이월'로 기재한 항목이 어느 월/분기에 실제 반영(해소)될 예정인지 명시해 주세요."
  ]
}
```

---

## 2. 일시적 vs 구조적(BAU) 판별 기준 & 벡터 RAG 기반 "반복적 일시 사유" 적발 로직

### 2.1 FP&A 5대 성격 분류 및 판별 매트릭스

| 대분류 | 세부 성격 (`ClaimedNature`) | 실무 판별 기준 | 차월/연간 전망(Forecast) 영향 |
| :--- | :--- | :--- | :--- |
| **일시적** | `ONE_OFF` (비경상 일회성) | 장애 보상금, 소송·과징금, 희망퇴직, 1회성 행사비 | 당월 한정, 향후 런레이트 불변 |
| **일시적** | `TIMING_SHIFT` (이연/선집행) | 납품·검수 지연, 세금계산서 Cut-off, 캠페인 일정 이동 | **회수 예정월 필수**, 분기/연간 기준 상쇄(Zero-sum) |
| **일시적** | `ACCRUAL_REVERSAL` (역분개/정산) | 전월 과대/과소 추정 충당금 환입·정산(True-up) | 직전월 반대 갭과 짝을 이룸, 영업 실체 변동 없음 |
| **일시적** | `SEASONAL` (시즌/캘린더) | 설·추석 이동, 영업일수 증감, 계절 성수기·비수기 | 전년 동월(YoY) 또는 2개월 합산 시 동일 패턴 반복 |
| **구조적** | `STRUCTURAL_BAU` (런레이트 변화) | 단가/요금제 개편, 고정 인력 증원, IDC/GPU 증설, 계약조건 영구 변경 | **향후 월간 기본선(Baseline) 영구 상향/하향 수정 필수** |

---

### 2.2 벡터 RAG(Chroma)로 "반복되는 일시적 사유(=실질적 구조 이슈)" 잡아내기

실무에서 사업부가 가장 흔히 쓰는 방어 논리는 **"이번 달만 일회성 프로모션"**, **"다음 달로 이연됨"**입니다. 하지만 **과거 6개월 이력을 메타데이터 필터링된 Chroma 벡터 DB에서 조회**하면 4가지 패턴의 '가짜 일시 이슈'를 자동으로 적발할 수 있습니다.

#### 4대 RAG 감사 규칙 (Chronic Temporary Audit Rules)

| 감사 경고 코드 | 적발 대상 패턴 | Chroma 조회 조건 (`where` 필터 + 유사도) | Python 결정론적 판정 룰 |
| :--- | :--- | :--- | :--- |
| **`CHRONIC_ONE_OFF`** *(만성 일회성 → BAU 재분류)* | 매달 다른 이름으로 "일회성" 프로모션·외주비 청구 | `org_id` + `account_id` + 최근 6개월(`t-6 ~ t-1`) + `claimed_nature == "일회성_비경상"` | 최근 6개월 내 **유사도 `>= τ`**(또는 동일 표준 태그) 일회성 소명이 **2회 이상(당월 포함 3회+)** 반복 |
| **`ZOMBIE_TIMING`** *(좀비 이연 → 영구 미달 의심)* | "검수 지연으로 익월 이연"을 3개월째 연속 반복 | `org_id` + `account_id` + 직전 3개월(`t-3 ~ t-1`) + `claimed_nature == "시점차_이연"` | **2개월 이상 연속** 동일 방향(`same sign`)의 이연 소명이 등장하고, 반대 방향 회수(Reversal) 이력이 0건 |
| **`PHANTOM_REVERSAL`** *(유령 역분개 모순)* | "전월 과대 계상 역분개"라는데 전월에 과대 계상 기록 없음 | `org_id` + `account_id` + 직전 2개월(`t-2 ~ t-1`) 실적 갭 조회 | 직전 2개월 내 **반대 부호의 유의미한 갭(`>= 당월 갭의 50%`)** 또는 추정 계상 소명이 전혀 존재하지 않음 |
| **`UNVERIFIED_SEASONAL`** *(미확인 시즌 주장)* | "계절적 성수기/비수기" 주장이나 전년 동월엔 패턴 없음 | `org_id` + `account_id` + **전년 동월(`t-12`)** 이력 조회 | 전년 동월에 동일 방향 갭 또는 `SEASONAL` 소명 유사 매치(`>= τ`)가 없음 |

#### 바로 실행 가능한 Python + Chroma 감사 코드
```python
from typing import Dict, Any, List
import chromadb

def audit_temporary_vs_structural_with_rag(
    collection: chromadb.Collection,
    current_record: Dict[str, Any],  # {"org_id", "account_id", "month", "claimed_nature", "gap_sign", "norm_cause", "embedding"}
    recent_6m_months: List[str],     # 예: ["2026-03", ..., "2026-08"]
    prev_3m_months: List[str],       # 예: ["2026-06", "2026-07", "2026-08"]
    py_same_month: str,              # 예: "2025-09"
    sim_threshold: float = 0.55,     # text-embedding-3-small=0.55, bge-m3=0.68
) -> Dict[str, Any]:
    nature = current_record["claimed_nature"]
    alerts: List[Dict[str, Any]] = []
    reclassified_nature = nature

    # 1) 동일 조직×계정의 최근 6개월 유사 소명 벡터 검색 (Chroma cosine distance = 1 - sim)
    res_6m = collection.query(
        query_embeddings=[current_record["embedding"]],
        n_results=10,
        where={
            "$and": [
                {"org_id": {"$eq": current_record["org_id"]}},
                {"account_id": {"$eq": current_record["account_id"]}},
                {"month": {"$in": recent_6m_months}},
            ]
        },
        include=["metadatas", "documents", "distances"],
    )
    hits_6m = [
        {"meta": m, "doc": d, "sim": round(1.0 - dist, 3)}
        for m, d, dist in zip(res_6m["metadatas"][0], res_6m["documents"][0], res_6m["distances"][0])
        if (1.0 - dist) >= sim_threshold
    ]

    # Rule A: CHRONIC_ONE_OFF (최근 6개월 내 유사 일회성 사유 2회 이상 → 당월 포함 3회+ 반복)
    if nature == "일회성_비경상":
        one_off_hits = [h for h in hits_6m if h["meta"].get("claimed_nature") == "일회성_비경상"]
        if len(one_off_hits) >= 2:
            reclassified_nature = "구조적_BAU"
            months_cited = sorted({h["meta"]["month"] for h in one_off_hits})
            alerts.append({
                "code": "CHRONIC_ONE_OFF",
                "severity": "HIGH",
                "message": (
                    f"최근 6개월 중 {len(one_off_hits)}회({', '.join(months_cited)}) 동일/유사 '일회성' 사유가 반복되었습니다. "
                    f"비경상 이벤트가 아닌 구조적 BAU 런레이트 비용으로 재분류 검토가 필요합니다."
                ),
                "matched_history": [{"month": h["meta"]["month"], "sim": h["sim"], "doc": h["doc"]} for h in one_off_hits],
            })

    # Rule B: ZOMBIE_TIMING (직전 3개월 내 동일 방향 이연 2회+ 반복 & 반대 방향 회수 0건)
    if nature == "시점차_이연":
        same_sign_deferrals = [
            h for h in hits_6m
            if h["meta"]["month"] in prev_3m_months
            and h["meta"].get("claimed_nature") == "시점차_이연"
            and h["meta"].get("gap_sign") == current_record["gap_sign"]
        ]
        reversals = [
            h for h in hits_6m
            if h["meta"]["month"] in prev_3m_months
            and h["meta"].get("gap_sign") == -current_record["gap_sign"]
        ]
        if len(same_sign_deferrals) >= 2 and len(reversals) == 0:
            reclassified_nature = "구조적_BAU"
            alerts.append({
                "code": "ZOMBIE_TIMING",
                "severity": "HIGH",
                "message": (
                    f"직전 3개월 내 동일 방향 '이연' 소명이 {len(same_sign_deferrals)}회 반복되었으나 회수 이력이 없습니다. "
                    f"단순 시점차가 아닌 구조적 미달/지연 리스크로 에스컬레이션이 필요합니다."
                ),
                "matched_history": [{"month": h["meta"]["month"], "sim": h["sim"], "doc": h["doc"]} for h in same_sign_deferrals],
            })

    # Rule C: PHANTOM_REVERSAL (역분개 주장 시 직전 2개월 반대 방향 갭 존재 여부 확인)
    if nature == "역분개_충당정산":
        prev_2m = prev_3m_months[-2:]
        opp_res = collection.get(
            where={
                "$and": [
                    {"org_id": {"$eq": current_record["org_id"]}},
                    {"account_id": {"$eq": current_record["account_id"]}},
                    {"month": {"$in": prev_2m}},
                    {"gap_sign": {"$eq": -current_record["gap_sign"]}},
                ]
            }
        )
        if not opp_res["ids"]:
            alerts.append({
                "code": "PHANTOM_REVERSAL",
                "severity": "MEDIUM",
                "message": f"당월 '역분개/정산'으로 소명했으나 직전 2개월({', '.join(prev_2m)}) 내 반대 방향 추정/충당 갭 이력이 확인되지 않습니다.",
            })

    return {
        "claimed_nature": nature,
        "audited_nature": reclassified_nature,
        "is_reclassified_to_structural": (reclassified_nature == "구조적_BAU" and nature != "구조적_BAU"),
        "rag_alerts": alerts,
    }
```

---

## 3. 현업 저부담 최소 "소명 입력 템플릿" 설계안 (30초 입력)

완전 자유서술(1칸)은 동어반복과 금액 누락을 유발하고, 10개 컬럼의 ERP 폼은 현업이 복붙으로 때우게 만듭니다. 검증 정확도를 95% 이상으로 끌어올리면서 현업 부담을 최소화하는 **4-필드 반구조화 템플릿**을 권장합니다.

### 3.1 UI/Excel 입력 템플릿 구조 (중요성 임계치 초과 셀만 활성화)

| # | 필드명 | 입력 방식 | 필수 여부 | 현업 소요 시간 | 자동 검증에서의 역할 |
| :-: | :--- | :--- | :---: | :---: | :--- |
| 1 | **대상 갭 셀** | 자동 바인딩 (M:N 체크박스) | 자동 | 2초 | `actual_gap` 및 `account_id` 확정, M:N 연결 명시 |
| 2 | **변동 성격** | 5지선다 드롭다운 *(일시/이연/역분개/시즌/구조적)* | 필수 | 3초 | `claimed_nature` 100% 구조화 + RAG 반복 감사 트리거 |
| 2-1 | *(조건부)* **회수 예정월** | `이연` 선택 시만 팝업 (`익월 / Q4 / 내년1Q`) | 조건부 | 2초 | `회수시점_누락_이연` 결함 원천 차단 |
| 3 | **원인 및 금액 내역** | 짧은 자유텍스트 1칸 *(플레이스홀더 힌트 제공)* | 필수 | 20초 | LLM 추출 → Python `Decimal` 합산 & 미소명 잔액 실시간 표시! |
| 4 | **연간 전망 영향** | 2지선다 토글 (`연간 유지` / `연간 수정 필요`) | 선택 | 2초 | 전사 월간 리포트 "경영진 확인 필요(Watchpoint)" 자동 분류 |

> [!TIP]
> **현업 수용성을 높이는 실시간 보조 UX (Real-time Residual Meter)**:
> 3번 텍스트 칸 아래에 **"실제 갭: `+50.0억` | 입력 인식 합계: `+30.0억` | 잔액: `+20.0억`"** 바(Bar)를 제출 전 실시간으로 보여주면, 경영기획실이 나중에 이메일로 보완 요청을 돌리는 핑퐁의 80%가 제출 단계에서 즉시 사라집니다.

#### 최소 입력 템플릿 JSON 예시 (현업 제출 페이로드)
```json
{
  "org_id": "DIV_ENTERPRISE",
  "month": "2026-09",
  "linked_cell_ids": ["CELL-REV-B2B-01", "CELL-OPEX-OUT-02"],
  "claimed_nature": "시점차_이연",
  "expected_reversal_month": "2026-10",
  "commentary_text": "A금융사 차세대 구축 검수 지연으로 매출 -30억 10월 이연, 연동 외주 검수비 -10억도 함께 이월",
  "full_year_impact": "MAINTAIN_FULL_YEAR_PLAN"
}
```

---

## 4. 검증 테스트 케이스(Golden Evaluation Dataset / 정답표) 설계법

프로토타입의 검증 신뢰도를 객관적으로 증명하려면, **최소 15~20건의 Golden 정답표(`golden_audit_cases.json`)**를 먼저 정의하고 `pytest`로 자동 채점해야 합니다.

### 4.1 12대 핵심 검증 시나리오 정답표 (Golden Test Matrix)

| Case ID | 테스트 유형 | 실제 갭 (억) | 입력 소명 텍스트 (요약) | 기대 추출 금액 (Leaf) | 기대 정합 상태 | 기대 결함 / RAG 경고 |
| :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| **TC-01** | 정상 단건 정합 | `+50.0` | `"신규 프로모션 32억, 매체 단가 상승 18억"` | `+32.0`, `+18.0` | `RECONCILED` | 없음 |
| **TC-02** | 미소명 잔액 탐지 | `+50.0` | `"신규 프로모션 20억, 외주비 이연 10억"` | `+20.0`, `+10.0` | `PARTIAL_UNEXPLAINED` (`잔액 +20.0`) | `회수시점_누락_이연` |
| **TC-03** | 중복 계상 방지 | `+30.0` | `"총 30억 초과(프로모션 20억, 외주 10억)"` | `+20.0`, `+10.0` (`30억=parent`) | `RECONCILED` (60억 오탐 금지!) | 없음 |
| **TC-04** | 상쇄(Offset) 정합 | `+20.0` | `"프로모션 +35억 집행, 외주 이연으로 -15억 절감(10월 집행)"` | `+35.0`, `-15.0` | `RECONCILED` (50억 오탐 금지!) | 없음 |
| **TC-05** | 한국어 단위 혼용/생략 | `+17.5` | `"GPU 서버 1억 5천, 라이선스 600백만원, 클라우드 10억"` | `+1.5`, `+6.0`, `+10.0` | `RECONCILED` | 없음 |
| **TC-06** | 범위·근사 허용 | `+20.0` | `"가을 캠페인 약 18~22억 수준 집행"` | `[18.0, 22.0]` | `RECONCILED_APPROX` | 없음 |
| **TC-07** | 방향(부호) 불일치 | `+40.0` | `"채용 지연으로 인건비 35억 절감"` | `-35.0` | `SIGN_MISMATCH` | 방향 불일치 질문 생성 |
| **TC-08** | 금액 전면 누락 | `+45.0` | `"신규 서비스 런칭에 따른 마케팅 확대"` | `null` | `NO_AMOUNT_PROVIDED` | `금액_근거_누락` |
| **TC-09** | 동어반복 & 블랙박스 | `+25.0` | `"내부 이슈로 전년 대비 비용 단순 증가"` | `null` | `NO_AMOUNT_PROVIDED` | `동어반복_단순재진술`, `원인불명_추상표현` |
| **TC-10** | M:N 다중 셀 매핑 | 매출 `-30`<br>외주 `-10` | `"고객사 검수 10월 지연으로 매출 -30억, 외주비 -10억 이월"` | 매출 `-30`, 외주 `-10` | 두 셀 모두 `RECONCILED` | 없음 |
| **TC-11** | RAG 만성 일회성 | `+15.0` | *(당월)* `"일회성 판촉 행사 15억"` + *(과거 6M 내 유사 일회성 2회)* | `+15.0` | `RECONCILED` | **`CHRONIC_ONE_OFF`** (`구조적_BAU` 재분류) |
| **TC-12** | RAG 좀비 이연 | `-25.0` | *(당월)* `"B2B 검수 지연 -25억 이연"` + *(직전 2M 연속 동일 이연, 회수 0)* | `-25.0` | `RECONCILED` | **`ZOMBIE_TIMING`** (`구조적_BAU` 재분류) |

### 4.2 프로토타입 합격 기준 (Evaluation Metrics & Pytest 체크리스트)

1. **금액 추출·합산 정확도 (`Amount Reconciliation Accuracy`)**: TC-01~TC-07 기준 **100% 일치** (특히 `TC-03 중복 계상`과 `TC-04 상쇄` 오답 0건 필수)
2. **미소명 잔액 탐지 재현율 (`Residual Recall`)**: 잔액 > 허용오차 케이스 **100% 탐지** (`False Negative = 0`)
3. **동어반복·결함 판별 정밀도/재현율 (`Defect F1`)**: `F1 >= 0.90` (정상 소명에 불필요한 보완 질문을 남발하지 않는 것이 현업 피로도 관리의 핵심!)
4. **RAG 만성 일시 사유 적발률 (`Chronic Audit Recall`)**: TC-11, TC-12 및 유령 역분개 케이스 **100% 경고 발생**
5. **보완 질문 환각률 (`Question Numeric Hallucination`)**: Python 템플릿 슬롯 바인딩 적용으로 **0.0% 보장**
