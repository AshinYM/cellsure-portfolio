## 핵심 결정 요약 & 목차(TOC)
> 참고 설계(비확정). 충돌 시 `AGENTS.md`·`contracts.py`(확정 계약) 우선 — 이 문서를 근거로 확정 계약·코드를 바꾸지 않는다. 통째로 읽지 말고 아래 라인 범위만 부분 열람한다(라인은 이 파일 기준). 코드 예시의 float·억원은 천원 `int` + 비율 `Decimal`로 바꿔 이식한다.

- **원칙**: 계산·집계·판별은 100% Python, LLM은 태깅·요약·문장 연결만(Deterministic-First). 5단계 = Fact Engine → 태깅 → 하이브리드 클러스터링 → 슬롯 바인딩 초안 → 사후 검증.
- **태깅**: 사유 태그 14종 + 안전밸브 `#미분류_보완필요` × 직교 속성 `ImpactNature` 4종. 소명 1건↔다수 셀은 `cell_attributions`(셀별 1:1)로 분리, 임베딩 입력은 조직명·숫자를 뺀 `normalized_cause_summary`(40자 이내). ※ 확정 계약은 `ReasonTag` 11종·소명당 1결과.
- **클러스터링(N=20~50)**: UMAP+HDBSCAN 금지 → Agglomerative(cosine, average) + 경계 구간만 LLM 검증. small 거리 임계 0.40~0.50, large 0.42~0.52, 배치 동적 보정(평균+1.2σ). ※ 구현은 평균+1.8σ, clip 0.30~0.50.
- **공통 vs 국소**: 팀이 아니라 상위 사업부(`division_id`) 기준. `ENTERPRISE_COMMON` = 사업부 ≥2 AND HHI ≤0.65 AND 최대 사업부 비중 ≤75% AND 전사 절대 갭의 ≥5%. 단일 사업부 + 전사 기여 ≥10% = `DIVISION_LOCAL_MAJOR`, 그 외 `LOCAL_MINOR`(리포트 생략).
- **환각 0% 3중 방어**: `BoundSlot`(formatted·방향·유불리·semantic_hint) → `[[SLOT_ID]]` 심볼릭 배치 → 사후 검증(`RAW_NUMBER_LEAK`·`UNKNOWN_SLOT`·`MISSING_REQUIRED_SLOT`·`DIRECTION_CONFLICT`·`UNVERIFIED_NUMBER`). 재시도 2회 뒤 결정론 템플릿 폴백(Fail-Closed).
- **비교 기준 룰(②)**: 계절성 계수 ≥1.15 또는 ≤0.85 → YoY 우선, 최근 3M 같은 방향 + 괴리 ≥10% → 3M MA·MoM 병행, 갭의 ≥50%가 이연·일회성 → YTD 병행, 그 외 당월 Plan. ※ 확정 구현은 `PLAN`/`YOY`/`MULTI_MONTH_SUM` 3종.
- **리포트 1장**: 표·수치 박스는 100% Python, LLM은 불릿 해설만. 5일 로드맵은 §5.

| 섹션 | 라인 | 핵심 내용 (소절 시작 라인) |
| --- | --- | --- |
| §0 아키텍처 | 27–43 | 5단계 파이프라인 다이어그램 |
| §1 태깅 | 45–224 | 14종 태그 · `CellAttribution` · Structured Output — 택소노미 L47 · M:N 스키마 L85 · 프롬프트 L169 |
| §2 클러스터링 | 226–412 | 임베딩 모델별 임계 · HHI 판별 — 기법 비교 L228 · 임계값 L242 · 공통/국소 L263 · 코드 L280 |
| §3 환각 방지 | 414–671 | 비교 기준 룰 · `BoundSlot` · 검증기 — 룰 엔진·슬롯 L426 · 슬롯 바인딩 L496 · 사후 검증 L542 |
| §4~5 레이아웃·로드맵 | 673–694 | 1장 리포트 구성 · 일정 — 레이아웃 L673 · 5일 로드맵 L686 |

# 대기업 FP&A 월간 손익 갭(Variance) 소명 RAG 파이프라인 딥리서치 및 구현 설계서

> [!IMPORTANT]
> 본 설계서는 **1주 내 프로토타입 구현(상용 LLM + 로컬 Chroma + Python 결정론적 계산)**을 전제로, 바로 코드와 JSON 스키마로 옮길 수 있는 구체적 기준·임계값·Python 구현 패턴을 정리한 실전 아키텍처 가이드입니다.

---

## 0. 전체 파이프라인 아키텍처 (Deterministic-First, LLM-Last)

핵심 원칙은 **"계산·집계·판별은 100% Python, 의미 분류·요약·문장 연결만 LLM"**입니다. 특히 소명 1건이 여러 갭 셀(조직×계정)에 연결되는 **M:N 구조**와 **0% 숫자 환각**을 동시에 만족하기 위해 아래와 같이 5단계 파이프라인으로 분리합니다.

```mermaid
flowchart LR
    A["1. Fact Engine (Python)"] -->|"GAP/기여도/YoY/MoM<br/>비교기준 룰 판정"| B["Fact Store &<br/>Slot Dictionary"]
    C["2. 소명 데이터 (M:N)"] -->|"Structured Output<br/>표준 태그 14종 + 성격"| D["3. Hybrid Clustering<br/>(Chroma + Agglomerative + LLM)"]
    D -->|"조직 분산도(HHI/Div 수)<br/>정량 판별"| E["전사 공통 vs 국소 이슈<br/>JSON Context"]
    B --> F["4. Slot-Bound Draft<br/>(LLM은 [[SLOT_ID]]만 배치)"]
    E --> F
    F --> G["5. Post-Check Verifier<br/>(숫자 Whitelist + 방향성 검증)"]
    G -->|"Pass"| H["전사 월간 요약 리포트 (1장)"]
    G -->|"Fail (Max 2 Retry)"| F
```

---

## 1. FP&A 표준 사유 택소노미(14종) & LLM Structured Output 패턴

### 1.1 실무 표준 사유 택소노미 (14개 태그, 3개 축 + 직교 속성)

실제 대기업 경영기획실(FP&A) 월간 손익 회의에서 임원진(CFO/CEO)이 묻는 질문은 두 가지입니다:
1. **"무엇 때문에 발생했는가?" (Driver Tag — 14종 MECE 분류)**
2. **"다음 달에도 이어지는가, 이번 달만인가?" (Impact Nature — 직교 속성)**

따라서 단일 태그 목록에 `일회성`이나 `이연`만 섞어 넣지 말고, **① 사유 태그(14종)**와 **② 재무적 성격(`Recurring` / `Timing` / `One-off`)**을 분리해 태깅해야 전사 요약 리포트의 품질이 극대화됩니다.

#### ① 표준 사유 택소노미 (총 14개)

| 대분류 | 표준 태그 (`#태그`) | 영문 코드 (`Enum`) | 적용 계정 | 실무 분류 기준 및 대표 소명 표현 |
| :--- | :--- | :--- | :--- | :--- |
| **매출 (Rev)** | `#물량_수요변동` | `REV_VOLUME` | 매출, 변동비 | 판매량·가입자·트래픽·수주 건수 증감 ("거래처 발주 축소", "MAU 급증") |
| **매출 (Rev)** | `#단가_할인변동` | `REV_PRICE` | 매출 | 판가 인상/인하, 프로모션 할인율 확대, 리베이트 ("경쟁 대응 할인 확대") |
| **매출 (Rev)** | `#상품_채널믹스` | `REV_MIX` | 매출, OP | 고마진/저마진 제품·고객군·채널 비중 변화 ("엔터프라이즈 비중 상승") |
| **매출 (Rev)** | `#수주_매출인식시점` | `REV_TIMING` | 매출 | 납품·검수 지연, 계약 체결 이연/조기 인식 ("검수 익월 이월", "조기 선적") |
| **비용 (OpEx)** | `#인건비_채용변동` | `OPEX_HEADCOUNT` | 인건비 | 채용 지연/조기 입사, 퇴사, 임금 인상·성과급 충당 ("경력직 채용 지연") |
| **비용 (OpEx)** | `#외주_용역비변동` | `OPEX_OUTSOURCING` | 외주/지급수수료 | SI·개발·컨설팅 외주 투입 공수 증감, 프로젝트 범위 변경 ("외주 인력 추가") |
| **비용 (OpEx)** | `#마케팅_프로모션` | `OPEX_MARKETING` | 광고선전/판촉 | 캠페인 집행 확대/축소, 매체비 단가(CPC/CPM) 상승 ("신제품 런칭 광고") |
| **비용 (OpEx)** | `#IT_인프라클라우드` | `OPEX_IT_INFRA` | 전산/임차/유지보수 | AWS/GCP 등 클라우드 사용량, SaaS 라이선스 갱신/단가 인상 ("GPU 서버 증설") |
| **비용 (OpEx)** | `#비용집행_시점차` | `OPEX_TIMING` | OpEx 전반 | 세금계산서 조기/지연 발행, 프로젝트 검수·집행 이월 ("4분기 집행분 선집행") |
| **비용 (OpEx)** | `#일반경비_물가상승` | `OPEX_OVERHEAD` | 복리후생/여비/임차 | 출장비, 임차료, 공공요금, 일반 공급사 단가 인상 ("해외출장 증가", "물가 연동") |
| **공통/거시** | `#환율_원자재거시` | `MACRO_FX_COMMODITY` | 매출, 원가, OpEx | 환율 변동(USD/EUR 등), 원자재·물류비·금리 등 외부 거시 변수 ("환율 상승 효과") |
| **공통/회계** | `#회계처리_배부조정` | `ACCT_ALLOCATION` | 매출, OpEx, OP | 공통비 배부 기준 변경, 자산 자산화/비용화, 충당금 환입·설정 ("공통비 배부율 변경") |
| **공통/기획** | `#예산편성_기준오차` | `PLAN_ASSUMPTION_GAP` | 전체 | 애초 예산/계획 수립 시 가정 오류, 조직 개편 미반영 ("연초 예산 미반영 조직 이관") |
| **공통/예외** | `#일회성_비경상이슈` | `NON_RECURRING_EVENT` | 전체 | 소송·과징금·보상금, 구조조정, 긴급 장애 복구, 매각 손익 ("장애 보상금 지급") |

> [!TIP]
> **Fallback 태그 필수 운영**: 담당자가 *"실적 부진"*, *"확인 중"* 등 원인을 알 수 없는 무의미 텍스트를 올릴 때 LLM이 억지로 위 14개 중 하나를 찍지 않도록 15번째 안전밸브인 `#미분류_보완필요` (`UNCLASSIFIED_NEEDS_CLARIFICATION`)를 Enum에 반드시 포함하세요. 이 태그가 붙은 건은 리포트 하단 "소명 보완 요청 대상"으로 자동 라우팅됩니다.

#### ② 직교 속성 (Impact Nature & Recurrence)
- `RECURRING` (구조적/경상): 향후 월 실적에도 런레이트(Run-rate)로 지속 영향
- `TIMING` (시점차/이연): 분기·연간 기준으로는 상쇄(Neutralize)되는 월간 타이밍 이슈
- `ONE_OFF` (일회성): 당월 한정 비경상 이벤트
- `UNKNOWN` (판단 불가)

---

### 1.2 M:N 구조(소명 1건 ↔ 다수 갭 셀) 대응 Pydantic v2 스키마 & JSON Schema

소명 1건이 여러 갭 셀에 연결된 경우(예: *"신규 AI 솔루션 검수 지연으로 매출 이연 및 관련 외주 검수비도 익월 이월"* → `[AI사업부 × 매출액(-8.0억)]`, `[AI사업부 × 외주용역비(-2.5억)]` 2개 셀에 동시 매핑), 소명 전체에 태그를 뭉뚱그려 붙이면 **"어떤 태그가 어떤 셀을 설명하는지"** 깨집니다.

따라서 **① 소명 공통 요약 + ② 연결된 각 `cell_id`별 매핑 리스트(`cell_attributions`)**로 분리하는 스키마를 사용합니다.

```python
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field, model_validator

class StandardReasonTag(str, Enum):
    REV_VOLUME = "#물량_수요변동"
    REV_PRICE = "#단가_할인변동"
    REV_MIX = "#상품_채널믹스"
    REV_TIMING = "#수주_매출인식시점"
    OPEX_HEADCOUNT = "#인건비_채용변동"
    OPEX_OUTSOURCING = "#외주_용역비변동"
    OPEX_MARKETING = "#마케팅_프로모션"
    OPEX_IT_INFRA = "#IT_인프라클라우드"
    OPEX_TIMING = "#비용집행_시점차"
    OPEX_OVERHEAD = "#일반경비_물가상승"
    MACRO_FX_COMMODITY = "#환율_원자재거시"
    ACCT_ALLOCATION = "#회계처리_배부조정"
    PLAN_ASSUMPTION_GAP = "#예산편성_기준오차"
    NON_RECURRING_EVENT = "#일회성_비경상이슈"
    UNCLASSIFIED = "#미분류_보완필요"

class ImpactNature(str, Enum):
    RECURRING = "구조적_경상"
    TIMING = "시점차_이연"
    ONE_OFF = "일회성"
    UNKNOWN = "판단불가"

class CellAttribution(BaseModel):
    cell_id: str = Field(
        description="입력으로 주어진 연결 갭 셀 ID (반드시 입력 목록의 ID만 그대로 반환)"
    )
    primary_tag: StandardReasonTag = Field(
        description="해당 갭 셀을 설명하는 가장 핵심적인 표준 사유 태그 1개"
    )
    secondary_tags: List[StandardReasonTag] = Field(
        default_factory=list,
        max_length=2,
        description="보조 원인 태그 (최대 2개, primary_tag와 중복 금지)"
    )
    impact_nature: ImpactNature = Field(
        description="재무 영향의 지속성 성격 (구조적_경상 / 시점차_이연 / 일회성 / 판단불가)"
    )
    evidence_quote: str = Field(
        description="소명 원문에서 해당 태그를 부여한 근거 구절을 원문 그대로 발췌 (임의 생성 금지)"
    )
    is_explained_in_text: bool = Field(
        description="소명 텍스트에 해당 갭 셀에 대한 실질적 원인이 언급되어 있는지 여부"
    )

    @model_validator(mode="after")
    def deduplicate_tags(self):
        self.secondary_tags = [t for t in self.secondary_tags if t != self.primary_tag]
        return self

class CommentaryTaggingResult(BaseModel):
    commentary_id: str = Field(description="소명 건 고유 ID")
    normalized_cause_summary: str = Field(
        description=(
            "클러스터링/임베딩용 원인 정규화 문장 (1문장, 40자 이내). "
            "반드시 조직명·팀명·구체적 금액·% 숫자를 제거하고 순수 원인 메커니즘만 서술할 것."
        )
    )
    overall_confidence: float = Field(ge=0.0, le=1.0, description="분류 확신도 (0.0~1.0)")
    needs_followup: bool = Field(
        description="원인이 모호하거나 연결된 셀 중 설명 누락이 있어 담당자 확인이 필요한지 여부"
    )
    cell_attributions: List[CellAttribution] = Field(
        min_length=1,
        description="입력으로 주어진 모든 linked_cells 각각에 대한 1:1 태깅 결과"
    )
```

> [!NOTE]
> **`normalized_cause_summary` 필드의 전략적 가치**: 섹션 2(클러스터링)의 품질을 결정짓는 핵심 장치입니다. 원본 소명 *"클라우드사업부 인프라팀 GPU 증설로 전산비 3.2억 초과"*를 그대로 임베딩하면 조직명(`클라우드사업부`)과 숫자(`3.2억`) 노이즈 때문에 다른 사업부의 GPU 증설 이슈와 떨어집니다. 태깅 단계에서 동시에 **조직명·숫자를 탈거한 순수 원인 문장**(*"AI 인프라 확충을 위한 GPU 서버 증설로 클라우드 비용 증가"*)을 함께 뽑아 임베딩에 쓰면 클러스터링 정확도가 획기적으로 상승합니다.

---

### 1.3 LLM Structured Output 프롬프트 패턴 (Python + OpenAI / Gemini 호환)

```python
SYSTEM_PROMPT_TAGGING = """
당신은 대기업 경영기획실(FP&A) 수석 애널리스트입니다.
각 사업부 담당자가 작성한 짧은 비정형 손익 갭(Variance) 소명 텍스트와, 해당 소명이 연결된 갭 셀(조직×계정×유불리 방향) 목록을 보고 표준 사유 태그를 분류합니다.

[엄격한 규칙]
1. 숫자 계산이나 금액 합산은 절대 수행하지 마세요.
2. 입력의 `linked_cells`에 포함된 모든 `cell_id`에 대해 빠짐없이 `cell_attributions` 항목을 생성하세요.
3. 소명 1건이 매출과 비용 셀에 동시에 묶여 있다면, 각 셀의 계정 성격에 맞는 태그를 따로 부여하세요.
   - 예: "프로젝트 검수 지연으로 매출 이연 및 외주비 집행 이월"
     → 매출 셀: `#수주_매출인식시점` (시점차_이연)
     → 외주비 셀: `#비용집행_시점차` (시점차_이연) + secondary `#외주_용역비변동`
4. 원문에 근거 없는 추측은 금지합니다. 원인이 모호하면 `#미분류_보완필요`를 부여하고 `needs_followup=true`로 설정하세요.
5. `normalized_cause_summary`에는 부서명, 조직명, 사람 이름, 금액, 퍼센트(%) 등 숫자를 절대 포함하지 마세요. 순수 비즈니스/재무 원인만 1문장으로 정제하세요.

[Few-shot 예시]
입력:
- commentary_id: "CMT-001"
- text: "B2B 대형 고객사 검수가 10월로 밀리면서 매출 미달 발생, 연동된 구축 외주비도 같이 이월되어 비용 절감됨"
- linked_cells:
  - {cell_id: "CELL-101", org: "엔터프라이즈사업부", account: "매출액", impact_direction: "불리(계획미달)"}
  - {cell_id: "CELL-102", org: "엔터프라이즈사업부", account: "외주용역비", impact_direction: "유리(비용절감)"}

출력 핵심:
- normalized_cause_summary: "대형 고객사 프로젝트 검수 일정 지연으로 매출 인식 및 연동 외주비 집행이 익월로 이연됨"
- CELL-101: primary_tag="#수주_매출인식시점", impact_nature="시점차_이연", evidence_quote="대형 고객사 검수가 10월로 밀리면서 매출 미달"
- CELL-102: primary_tag="#비용집행_시점차", secondary_tags=["#외주_용역비변동"], impact_nature="시점차_이연", evidence_quote="연동된 구축 외주비도 같이 이월되어 비용 절감"
"""

# OpenAI Python SDK (Structured Outputs: Constrained Decoding) 호출 예시
from openai import OpenAI
import json

def tag_commentary(client: OpenAI, commentary_payload: dict) -> CommentaryTaggingResult:
    response = client.beta.chat.completions.parse(
        model="gpt-4o-mini",  # 분류/구조화 태스크는 gpt-4o-mini 또는 gemini-2.5-flash로 충분 (저비용·고속)
        temperature=0.0,      # 재현성 극대화
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT_TAGGING},
            {"role": "user", "content": json.dumps(commentary_payload, ensure_ascii=False)},
        ],
        response_format=CommentaryTaggingResult,
    )
    parsed: CommentaryTaggingResult = response.choices[0].message.parsed

    # 사후 정합성 검증: 입력된 cell_id가 누락되거나 변조되지 않았는지 Python으로 100% 검증
    expected_ids = {c["cell_id"] for c in commentary_payload["linked_cells"]}
    returned_ids = {a.cell_id for a in parsed.cell_attributions}
    if expected_ids != returned_ids:
        raise ValueError(f"Cell ID mismatch: expected={expected_ids}, returned={returned_ids}")
    return parsed
```

---

## 2. 소규모(20~50건) Chroma 임베딩 클러스터링 & 국소 vs 전사 공통 이슈 판별

### 2.1 소규모 데이터(N = 20~50건) 클러스터링 기법 정밀 비교

월간 경영기획실로 취합되는 핵심 갭 소명은 보통 **20~50건** 규모입니다. 수천 건 코퍼스용 표준 파이프라인(BERTopic = UMAP + HDBSCAN)을 그대로 적용하면 **100% 실패**합니다.

| 기법 | N=20~50 적합도 | 장점 | 치명적 한계 (소규모 환경) | 실전 판정 |
| :--- | :---: | :--- | :--- | :---: |
| **UMAP + HDBSCAN** | ❌ 매우 낮음 | 대용량에서 자동 노이즈 분리 | 50건 미만 고차원 공간에서 밀도 추정 불가 → 70~90%가 Noise(`-1`)로 버려지거나 1개 덩어리로 뭉침. UMAP은 소규모 거리 왜곡 심각 | **사용 금지** |
| **Agglomerative Clustering** (`cosine`, `average`/`complete`) | ⭕ 높음 | 결정론적, 재현성 100%, 밀도 가정 불필요, `distance_threshold`로 직관적 컷오프 | 임베딩 Anisotropy(편향) 영향, 경계선 케이스에서 표현이 다른 동일 원인(예: "AWS 요금" vs "클라우드 단가") 누락 가능 | **1단계 후보 생성용 최적** |
| **Cosine Graph (Connected Components)** | ⭕ 높음 | 1건짜리 단독 이슈(Outlier) 자연 분리, 구현 10줄 | Single-linkage 체이닝(Chaining) 효과 발생 (A-B 유사, B-C 유사 → 무관한 A-C가 한 묶음됨) | **Threshold 높게 잡을 때만 유효** |
| **Pure LLM Direct Grouping** | ⭕ 높음 | N=50은 ~4K 토큰이라 1회 프롬프트로 최고 의미 품질 | 비결정적(실행마다 묶음 변동), 전월/작년 Chroma 벡터 DB와 연계한 시계열 이슈 추적 불가 | **단독 사용 비권장** |
| **2-Stage Hybrid (Chroma + Agglomerative + LLM Verification)** | ✅ **최적** | 결정론적 벡터 군집 + 경계 구간만 LLM 검증/병합 + Chroma 과거 이슈 RAG 연계 가능 | LLM 호출 1~2회 추가 (~1~2초 소요) | **1주 프로토타입 강력 추천** |

---

### 2.2 임베딩 모델별 적정 코사인 유사도 임계값 및 동적 캘리브레이션

임베딩 모델마다 벡터 공간의 **Anisotropy(이방성)**와 스케일이 완전히 다릅니다. 구형 모델(`ada-002`) 기준인 `0.80`을 최신 모델(`text-embedding-3-small`)에 쓰면 **단 1건도 클러스터링되지 않습니다.**

| 임베딩 모델 | 한국어 성능 | 무관한 문장 쌍 평균 유사도 (Noise Floor) | 경계 구간 (LLM 검증 대상) | 동일 이슈 강결합 기준 (`sim >= τ_high`) | Agglomerative `distance_threshold` (`1 - τ`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `text-embedding-3-small` (OpenAI) | 중상 | `0.25 ~ 0.35` | **`0.46 ~ 0.60`** | **`>= 0.60`** | `0.40 ~ 0.50` |
| `text-embedding-3-large` (OpenAI) | 상 | `0.22 ~ 0.33` | **`0.45 ~ 0.58`** | **`>= 0.58`** | `0.42 ~ 0.52` |
| `BAAI/bge-m3` (로컬/오픈소스) | 최상 | `0.40 ~ 0.50` | **`0.62 ~ 0.74`** | **`>= 0.74`** | `0.26 ~ 0.36` |
| `nlpai-lab/KURE-v1` (한국어 특화) | 최상 | `0.38 ~ 0.48` | **`0.60 ~ 0.72`** | **`>= 0.72`** | `0.28 ~ 0.38` |

> [!TIP]
> **임베딩 입력 구성 공식 (Clustering Quality Booster)**:
> 원문을 그대로 임베딩하지 말고, 1단계 Structured Output에서 추출한 **정규화 원인 문장 + 표준 태그**를 결합해 임베딩하세요.
> ```text
> "[태그: #IT_인프라클라우드 | 성격: 구조적_경상] AI 인프라 확충을 위한 GPU 서버 증설로 클라우드 비용 증가"
> ```
> 이렇게 하면 조직명·금액 노이즈가 제거되고, 태그 신호가 벡터 공간의 기하학적 축을 정렬(Perspective Alignment)해 주어 **소규모 데이터(20~50건)에서도 군집 분리도(Silhouette Score)가 대폭 개선**됩니다.

---

### 2.3 "단일 부서 국소 이슈" vs "복수 사업부 전사 공통 이슈" 정량 판별 기준

클러스터링이 끝나면 **"이게 전사 공통 이슈인가, 특정 사업부의 국소 이슈인가?"**를 LLM의 감에 맡기지 말고 **Python의 정량 지표 4가지**로 명확히 판별해야 합니다.

> [!CAUTION]
> **실무 함정 (팀 단위 vs 사업부 단위)**: 클러스터 안에 소명이 5건 들어있더라도, 그 5건이 모두 `DX사업부` 산하의 5개 팀(`DX영업1팀`, `DX영업2팀`, ...)이라면 이는 **"전사 공통 이슈"가 아니라 "DX사업부 국소 이슈"**입니다. 반드시 조직 마스터의 상위 단위인 **`division_id` (사업부/본부 레벨)** 기준으로 분산도를 계산해야 합니다.

#### 정량 판별 매트릭스 (4-Factor Decision Rule)

| 판별 등급 (`issue_scope`) | 필수 조건 (Python 결정론적 룰) | 리포트 배치 위치 |
| :--- | :--- | :--- |
| **`ENTERPRISE_COMMON`** (전사 공통 이슈) | 1. 고유 사업부 수 `unique_divisions >= 2` (전사 사업부 수가 6개 이상이면 `>= 3` 또는 `>= 30%`)<br>2. **사업부 집중도(HHI) `<= 0.65`** (또는 최대 단일 사업부 금액 비중 `<= 75%` — 한 사업부가 90% 차지하고 다른 사업부가 10%만 걸친 '가짜 공통 이슈' 차단)<br>3. 클러스터 합산 절대 갭이 전사 총 절대 갭의 `>= 5%` (또는 `>= 1억 원` 등 중요성 기준 충족) | **③ 핵심 전사 공통 패턴 (메인 강조)** |
| **`DIVISION_LOCAL_MAJOR`** (특정 사업부 핵심 국소 이슈) | `unique_divisions == 1` (또는 1개 사업부 금액 비중 `> 75%`) **AND** 전사 갭 기여도 `>= 10%` | **① GAP·기여도 Top N / ③ 주요 국소 이슈** |
| **`LOCAL_MINOR`** (기타 개별 이슈) | 위 조건 미충족 (단독 소명 또는 소액 국소 이슈) | **요약 생략 (부록/백데이터 유지)** |

---

### 2.4 바로 실행 가능한 Python 코드 (Chroma + 2-Stage Hybrid Clustering + Scope 판별)

```python
import numpy as np
import chromadb
from collections import defaultdict
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics.pairwise import cosine_similarity
from typing import List, Dict, Any
from pydantic import BaseModel, Field

# 1) Chroma 저장 및 임베딩 벡터 추출 (조직명/숫자 제거된 normalized_cause_summary 사용)
def upsert_and_fetch_embeddings(
    collection: chromadb.Collection,
    items: List[Dict[str, Any]],  # [{"id", "division_id", "org_name", "tag", "nature", "norm_cause", "abs_gap_krw", "raw_text"}]
    embeddings: List[List[float]],
) -> np.ndarray:
    collection.upsert(
        ids=[x["id"] for x in items],
        embeddings=embeddings,
        documents=[f"[{x['tag']}|{x['nature']}] {x['norm_cause']}" for x in items],
        metadatas=[
            {
                "division_id": x["division_id"],
                "tag": x["tag"],
                "nature": x["nature"],
                "abs_gap_krw": float(x["abs_gap_krw"]),
            }
            for x in items
        ],
    )
    # L2 정규화 보장
    mat = np.array(embeddings, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    return mat / np.clip(norms, 1e-12, None)


# 2) Stage 1: 동적 캘리브레이션 기반 Agglomerative Clustering (N=20~50 최적화)
def stage1_agglomerative_cluster(
    norm_embeddings: np.ndarray,
    model_floor_sim: float = 0.50,  # text-embedding-3-small=0.50, bge-m3=0.66
    z_sigma: float = 1.2,
) -> Dict[int, List[int]]:
    n = len(norm_embeddings)
    if n <= 1:
        return {0: list(range(n))}

    sim_matrix = cosine_similarity(norm_embeddings)
    # 상삼각 행렬의 분포로 배치 내 동적 임계값 산출 (Anisotropy 보정)
    upper_tri = sim_matrix[np.triu_indices(n, k=1)]
    dynamic_sim_threshold = max(
        model_floor_sim,
        float(np.mean(upper_tri) + z_sigma * np.std(upper_tri)),
    )
    # 상한선 캡(과도한 분할 방지): small=0.65, bge-m3=0.78
    dynamic_sim_threshold = min(dynamic_sim_threshold, model_floor_sim + 0.15)
    distance_threshold = 1.0 - dynamic_sim_threshold

    clustering = AgglomerativeClustering(
        n_clusters=None,
        metric="cosine",
        linkage="average",  # complete은 과분할, single은 체이닝 발생 → average가 소규모 최적
        distance_threshold=distance_threshold,
    )
    labels = clustering.fit_predict(norm_embeddings)

    clusters = defaultdict(list)
    for idx, label in enumerate(labels):
        clusters[int(label)].append(idx)
    return dict(clusters)


# 3) Stage 2: 경계선 클러스터 LLM 검증/병합 스키마 (1회 LLM 호출)
class ClusterMergeGroup(BaseModel):
    merged_cluster_ids: List[int] = Field(description="동일한 비즈니스 근본 원인으로 병합할 Stage1 클러스터 ID 목록")
    issue_title: str = Field(description="임원 보고용 이슈 제목 (20자 이내, 숫자·조직명 금지)")
    common_mechanism: str = Field(description="공통 원인 메커니즘 요약 (1문장, 숫자 금지)")

class Stage2MergeResponse(BaseModel):
    groups: List[ClusterMergeGroup]


# 4) 최종 국소 vs 전사 공통 이슈 정량 판별기 (100% Python)
def classify_cluster_scope(
    cluster_items: List[Dict[str, Any]],
    total_abs_gap_krw: float,
    total_divisions_count: int,
) -> Dict[str, Any]:
    div_gaps = defaultdict(float)
    for item in cluster_items:
        div_gaps[item["division_id"]] += abs(item["abs_gap_krw"])

    cluster_abs_gap = sum(div_gaps.values())
    unique_divisions = len(div_gaps)

    # 금액 기준 사업부별 비중 및 HHI (Herfindahl-Hirschman Index: 1.0이면 완전 단일 사업부 집중)
    if cluster_abs_gap > 0:
        shares = [g / cluster_abs_gap for g in div_gaps.values()]
        hhi = sum(s ** 2 for s in shares)
        max_div_share = max(shares)
        gap_share_of_company = cluster_abs_gap / total_abs_gap_krw if total_abs_gap_krw > 0 else 0.0
    else:
        hhi, max_div_share, gap_share_of_company = 1.0, 1.0, 0.0

    min_common_divs = 2 if total_divisions_count <= 5 else max(2, int(np.ceil(total_divisions_count * 0.3)))

    if (
        unique_divisions >= min_common_divs
        and hhi <= 0.65
        and max_div_share <= 0.75
        and gap_share_of_company >= 0.05
    ):
        scope = "ENTERPRISE_COMMON"
    elif gap_share_of_company >= 0.10:
        scope = "DIVISION_LOCAL_MAJOR"
    else:
        scope = "LOCAL_MINOR"

    return {
        "scope": scope,
        "unique_divisions": unique_divisions,
        "divisions": sorted(div_gaps.keys()),
        "hhi": round(hhi, 3),
        "max_div_share_pct": round(max_div_share * 100, 1),
        "company_abs_gap_share_pct": round(gap_share_of_company * 100, 1),
        "item_count": len(cluster_items),
    }
```

> [!TIP]
> **Chroma RAG의 진짜 효용 (시계열 연결)**: 당월 클러스터의 대표 문장(`common_mechanism`)으로 Chroma에서 **과거 3개월 및 전년 동월(`where={"month": {"$in": [...]}}`)** 컬렉션을 쿼리하면, *"이 전사 공통 이슈(GPU 서버 증설)는 3개월 연속 반복 중"* 또는 *"작년 동월에도 동일 패턴 발생(계절성)"*이라는 경영기획실 최상위 인사이트를 자동으로 붙여줄 수 있습니다.

---

## 3. 전사 월간 리포트(1장) 숫자 환각 0% 보장: 슬롯 바인딩 & 사후 검증 패턴

리포트 초안 생성 시 LLM에게 숫자 표를 주고 *"요약해줘"*라고 하면 **반드시 다음 4가지 환각 중 하나가 발생**합니다.
1. **단위/반올림 왜곡**: `1,247백만원`을 `약 12.5억원`으로 자의적 변환 후 다시 `13억원`으로 재인용
2. **부호 반전(Sign Inversion Trap)**: 영업비용이 계획 대비 `-3.2억원`(절감)인데 LLM이 *"비용이 3.2억원 악화/미달"*로 서술 (매출 감소와 비용 절감의 방향성 혼동)
3. **기여도 합산/비교 오류**: Top 3 기여도를 LLM이 암산해서 "전체의 약 80% 차지"라고 지어냄
4. **비교 기준 임의 생성**: YoY와 Plan 대비 숫자를 뒤섞어 서술

이를 **0.0%로 원천 차단**하기 위해 **3중 방어선(Fact Engine → Symbolic Slot Binding → Post-Check Verifier)**을 구현합니다.

---

### 3.1 Layer 1: Python Fact Store & 비교 기준 자동 제안 룰 엔진

리포트 ②번 섹션(**작년/추세 비교 및 비교 기준 제안**)조차 LLM이 숫자를 보고 판단하지 않고, **Python이 먼저 통계 룰로 비교 기준을 결정**하여 구조화된 Fact로 내려줍니다.

#### 비교 기준 자동 제안 룰 (Python Rule Engine)
| 데이터 패턴 (Python 계산) | 추천 비교 기준 (`recommended_baseline`) | 자동 생성 근거 코드 |
| :--- | :--- | :--- |
| 전년 동월 대비 변동성 높음 & 과거 3년 동월 계절성 계수 `>= 1.15` 또는 `<= 0.85` | **`YoY (전년 동월 대비)` 우선** | 계절성 업종/월(명절·결산월)이라 MoM 비교 시 착시 발생 |
| 최근 3개월 연속 동일 방향 추세 & `|Actual - 3M_MA| / 3M_MA >= 10%` | **`3M 이동평균 / MoM` 병행** | 연초 Plan이 이미 시장 변화와 괴리되어 최근 런레이트 추세가 중요 |
| 당월 갭의 `>= 50%`가 `#시점차_이연` 또는 `#일회성` 태그 | **`YTD (누적 Plan 대비)` 병행** | 단월 타이밍 왜곡이 커서 누적 기준 진도율 확인 필수 |
| 그 외 정상 구간 | **`당월 Plan (예산 대비)` 기준** | 표준 경영계획 달성 관리 |

#### 부호/방향성 명시적 Slot 객체 설계 (Sign Inversion 원천 차단)

모든 숫자 슬롯은 단순 문자열이 아니라 **`formatted_value` + `direction_ko` + `favorability_ko` + `allowed_verbs` / `forbidden_verbs`**를 메타데이터로 함께 들고 있습니다.

```python
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Dict, List, Literal
from pydantic import BaseModel

class AccountType(str, Enum):
    REVENUE = "REVENUE"          # Actual > Plan 이면 유리(+)
    OPEX = "OPEX"                # Actual < Plan 이면 유리(비용 절감, OP에 +기여)
    OPERATING_PROFIT = "OP"      # Actual > Plan 이면 유리(+)

class BoundSlot(BaseModel):
    slot_id: str                 # 예: "OPEX_GAP_PLAN"
    formatted: str               # 예: "-3.2억원" (리포트에 찍힐 유일한 확정 문자열)
    raw_value: str               # 예: "-3.2" (Decimal 직렬화)
    unit: str                    # "억원" | "%" | "%p" | "건"
    numeric_direction: Literal["UP", "DOWN", "FLAT"]      # 수치 자체의 증감
    business_favorability: Literal["FAVORABLE", "UNFAVORABLE", "NEUTRAL"]  # 손익 관점 유불리
    semantic_hint: str           # LLM에게 주는 해석 가이드 (예: "계획 대비 비용 3.2억원 절감, 영업이익에 유리")

def build_variance_slot(
    slot_id: str,
    actual_krw_100m: Decimal,
    baseline_krw_100m: Decimal,
    account_type: AccountType,
) -> BoundSlot:
    diff = (actual_krw_100m - baseline_krw_100m).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    sign = "+" if diff > 0 else ""
    formatted = f"{sign}{diff:,.1f}억원"

    if diff > 0:
        num_dir = "UP"
        fav = "UNFAVORABLE" if account_type == AccountType.OPEX else "FAVORABLE"
        hint = "계획 초과 집행(손익 불리)" if account_type == AccountType.OPEX else "계획 초과 달성(손익 유리)"
    elif diff < 0:
        num_dir = "DOWN"
        fav = "FAVORABLE" if account_type == AccountType.OPEX else "UNFAVORABLE"
        hint = "계획 대비 비용 절감(손익 유리)" if account_type == AccountType.OPEX else "계획 미달(손익 불리)"
    else:
        num_dir, fav, hint = "FLAT", "NEUTRAL", "계획 수준 부합"

    return BoundSlot(
        slot_id=slot_id,
        formatted=formatted,
        raw_value=str(diff),
        unit="억원",
        numeric_direction=num_dir,
        business_favorability=fav,
        semantic_hint=hint,
    )
```

---

### 3.2 Layer 2: Symbolic Placeholder Slot Binding (`[[SLOT_ID]]` 생성 패턴)

LLM에게 숫자를 직접 출력시키지 않습니다. LLM은 **`[[SLOT_ID]]` 형태의 심볼릭 토큰만 문장 안에 배치**하고, Python이 최종 렌더링 시 치환합니다.

#### LLM에게 넘기는 프롬프트 구조 & JSON Output Schema

```python
class OnePageReportDraft(BaseModel):
    headline: str = Field(
        description="전사 월간 실적 1줄 헤드라인. 모든 숫자는 반드시 [[SLOT_ID]] 형식으로만 표기."
    )
    section1_gap_and_contribution: List[str] = Field(
        min_length=2, max_length=4,
        description="① GAP·기여도 핵심 불릿 (2~4개). 제공된 [[SLOT_ID]]만 사용하고 아라비아 숫자 직접 작성 금지."
    )
    section2_trend_and_baseline: List[str] = Field(
        min_length=2, max_length=3,
        description="② 작년/추세 비교 및 Python이 제안한 비교 기준(recommended_baseline) 근거 설명 불릿."
    )
    section3_common_patterns_and_tags: List[str] = Field(
        min_length=2, max_length=4,
        description="③ 표준 태그 분포, 전사 공통 이슈 및 주요 국소 이슈 요약 불릿."
    )
    management_watchpoints: List[str] = Field(
        min_length=1, max_length=3,
        description="경영진 확인 필요 사항 (구조적/경상 이슈 및 소명 보완 필요 항목)."
    )

SYSTEM_PROMPT_REPORT = """
당신은 대기업 경영기획실(FP&A) 월간 경영보고서 작성 전문가입니다.
주어진 `slots` 딕셔너리와 `qualitative_context`를 바탕으로 1장 분량의 전사 월간 요약 리포트 초안을 작성하세요.

[절대 규칙 - 위반 시 시스템이 자동 거부함]
1. 출력 텍스트에 아라비아 숫자(0~9), 금액, 퍼센트(%), 배수, 한글 수사(예: 세 개, 절반, 두 배)를 절대 직접 쓰지 마세요.
   - 예외: 섹션 번호나 고유명사(예: B2B, 3M, Q3) 중 `allowed_literals`에 명시된 토큰만 허용.
2. 모든 수치는 반드시 `slots`에 정의된 `[[SLOT_ID]]` 플레이스홀더로만 삽입하세요.
   - 올바른 예: "전사 영업이익은 [[OP_ACT]]으로 계획 대비 [[OP_GAP_PLAN]] 기록하며 [[OP_GAP_PLAN_PCT]] 하회함."
   - 금지된 예: "전사 영업이익은 412.5억원으로 약 12억 미달함." (숫자 직접 작성 금지!)
3. 각 슬롯의 `semantic_hint`와 문장의 방향성(증가/감소, 유리/불리, 절감/초과)을 100% 일치시키세요.
   - 특히 비용(OpEx) 슬롯이 '절감(유리)'일 때 '미달', '악화' 등의 부정 표현을 쓰지 마세요.
4. `slots`에 없는 숫자를 추론·합산·반올림하여 언급하지 마세요.
"""
```

---

### 3.3 Layer 3: Post-Check Verification Engine (숫자 0% 환각 + 방향성 검증기)

이 검증기는 **① 치환 전(Pre-render) 검사**와 **② 치환 후(Post-render) 방향성·화이트리스트 검사** 두 단계를 수행하며, 단 1건의 위반이라도 발생하면 **Fail-Closed(출고 차단 → 에러 사유 피드백 후 재시도 → 최종 실패 시 결정론적 템플릿 Fallback)**로 동작합니다.

```python
import re
from dataclasses import dataclass
from typing import Set, Tuple

@dataclass
class VerificationError:
    code: str       # "RAW_NUMBER_LEAK" | "UNKNOWN_SLOT" | "MISSING_REQUIRED_SLOT" | "DIRECTION_CONFLICT" | "UNVERIFIED_NUMBER"
    detail: str

# 한국어 금융 방향성 충돌 검증 사전
FAVORABLE_WORDS = ("개선", "호조", "초과 달성", "절감", "유리", "상회", "방어", "기여")
UNFAVORABLE_WORDS = ("악화", "부진", "미달", "초과 집행", "불리", "하회", "부담", "잠식")
KOREAN_NUMERAL_PATTERN = re.compile(r"(약\s*)?(두|세|네|다섯|열|백|천|만|억|조)\s*(배|건|곳|개|억|만|%|퍼센트)|절반|과반")
SLOT_TOKEN_PATTERN = re.compile(r"\[\[([A-Z0-9_]+)\]\]")
RAW_NUMBER_PATTERN = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?(?:\s*(?:억원|백만원|만원|원|%p|%|배|건|개|개월))?")

class ReportPostCheckVerifier:
    def __init__(
        self,
        slots: Dict[str, BoundSlot],
        required_slot_ids: Set[str],
        allowed_literals: Set[str] = None,
    ):
        self.slots = slots
        self.required_slot_ids = required_slot_ids
        # 고유명사에 포함된 숫자 예외 (예: "B2B", "3M", "Q4", "2026년", "10월")
        self.allowed_literals = allowed_literals or {"B2B", "B2C", "3M", "Q1", "Q2", "Q3", "Q4"}

    def verify_pre_render(self, draft_text: str) -> List[VerificationError]:
        errors: List[VerificationError] = []

        # 1) 슬롯 ID 유효성 및 필수 슬롯 누락 검사
        used_slots = set(SLOT_TOKEN_PATTERN.findall(draft_text))
        unknown_slots = used_slots - set(self.slots.keys())
        if unknown_slots:
            errors.append(VerificationError("UNKNOWN_SLOT", f"미등록 슬롯 사용: {sorted(unknown_slots)}"))

        missing_required = self.required_slot_ids - used_slots
        if missing_required:
            errors.append(VerificationError("MISSING_REQUIRED_SLOT", f"필수 슬롯 누락: {sorted(missing_required)}"))

        # 2) 슬롯 외부의 Raw 숫자 / 한글 수사 유출 검사
        text_without_slots = SLOT_TOKEN_PATTERN.sub(" ", draft_text)
        for lit in self.allowed_literals:
            text_without_slots = text_without_slots.replace(lit, " ")

        leaked_nums = [m.group(0) for m in RAW_NUMBER_PATTERN.finditer(text_without_slots)]
        if leaked_nums:
            errors.append(VerificationError("RAW_NUMBER_LEAK", f"슬롯 외 숫자 직접 작성 탐지: {leaked_nums}"))

        leaked_kor_nums = [m.group(0) for m in KOREAN_NUMERAL_PATTERN.finditer(text_without_slots)]
        if leaked_kor_nums:
            errors.append(VerificationError("RAW_NUMBER_LEAK", f"비검증 한글 수치 표현 탐지: {leaked_kor_nums}"))

        # 3) 슬롯 주변 문맥(±22자) 방향성 충돌 검사 (Sign Inversion 방지)
        for match in SLOT_TOKEN_PATTERN.finditer(draft_text):
            slot_id = match.group(1)
            if slot_id not in self.slots:
                continue
            slot = self.slots[slot_id]
            start = max(0, match.start() - 10)
            end = min(len(draft_text), match.end() + 25)
            window = draft_text[start:end]

            if slot.business_favorability == "FAVORABLE":
                conflicts = [w for w in UNFAVORABLE_WORDS if w in window]
                if conflicts:
                    errors.append(VerificationError(
                        "DIRECTION_CONFLICT",
                        f"슬롯 [[{slot_id}]]({slot.formatted}, 유리) 주변에 불리 표현 {conflicts} 사용: '...{window}...'"
                    ))
            elif slot.business_favorability == "UNFAVORABLE":
                conflicts = [w for w in FAVORABLE_WORDS if w in window]
                if conflicts:
                    errors.append(VerificationError(
                        "DIRECTION_CONFLICT",
                        f"슬롯 [[{slot_id}]]({slot.formatted}, 불리) 주변에 유리 표현 {conflicts} 사용: '...{window}...'"
                    ))
        return errors

    def render_and_verify_post(self, draft_text: str) -> Tuple[str, List[VerificationError]]:
        pre_errors = self.verify_pre_render(draft_text)
        if pre_errors:
            return "", pre_errors

        # Python 결정론적 슬롯 치환
        rendered = SLOT_TOKEN_PATTERN.sub(lambda m: self.slots[m.group(1)].formatted, draft_text)

        # 최종 렌더링 텍스트에 대해 2차 Numeric Whitelist 전수 감사
        allowed_formatted_numbers = {s.formatted for s in self.slots.values()}
        cleaned = rendered
        for lit in self.allowed_literals:
            cleaned = cleaned.replace(lit, " ")
        for val in sorted(allowed_formatted_numbers, key=len, reverse=True):
            cleaned = cleaned.replace(val, " ")

        residual_nums = [m.group(0) for m in RAW_NUMBER_PATTERN.finditer(cleaned)]
        if residual_nums:
            return "", [VerificationError("UNVERIFIED_NUMBER", f"최종본 미검증 숫자 잔존: {residual_nums}")]

        return rendered, []
```

#### Retry & Fail-Closed 실행 흐름 (의사코드)
```python
def generate_verified_report(client, fact_slots, required_slots, context, max_retries=2) -> str:
    verifier = ReportPostCheckVerifier(fact_slots, required_slots, allowed_literals={"2026년", "10월", "3M", "B2B"})
    feedback = ""

    for attempt in range(max_retries + 1):
        draft_obj = call_llm_report_draft(client, fact_slots, context, retry_feedback=feedback)
        full_markdown = render_markdown_skeleton(draft_obj)  # 1장짜리 마크다운 조립
        rendered, errors = verifier.render_and_verify_post(full_markdown)

        if not errors:
            return rendered  # ✅ 숫자 환각 0%, 방향성 충돌 0% 보장

        # 실패 시 구체적 위반 내역을 다음 호출 프롬프트에 주입
        feedback = "\n".join(f"- [{e.code}] {e.detail}" for e in errors)

    # 최종 실패 시 Fail-Closed: Python 정적 템플릿으로 안전하게 1장 요약 생성 (서비스 중단 방지)
    return render_deterministic_fallback_report(fact_slots, context)
```

---

## 4. 전사 월간 요약 리포트(1장) 표준 레이아웃 예시

최종 출력물은 아래 1장 구조로 고정되며, **표(Table)와 수치 박스는 100% Python이 직접 렌더링**하고, **LLM은 불릿 해설과 소명 종합 문장(`[[SLOT_ID]]` 바인딩)만 채웁니다.**

| 리포트 영역 | 담당 주체 | 핵심 내용 |
| :--- | :--- | :--- |
| **헤더 & Executive KPI 표** | 100% Python | 매출·OpEx·영업이익의 `Actual / Plan / GAP / YoY / MoM / 기여도` 표 |
| **① GAP 및 기여도 분석** | Python(슬롯) + LLM(산문) | Top N 조직×계정 기여도(`[[TOP1_ORG_NAME]]`, `[[TOP1_CONTRIB_PCT]]`) + 핵심 원인 태그 요약 |
| **② 작년/추세 비교 및 기준 제안** | Python(룰 판정) + LLM(해설) | `YoY` vs `MoM` vs `3M 이동평균` 비교 및 이번 달 최적 해석 기준 제안 |
| **③ 세부 소명 태깅·공통 패턴** | Hybrid Clustering + Python(Scope) + LLM(요약) | 태그별 갭 분포 + **전사 공통 이슈** (사업부 수·HHI 검증 통과분) + **주요 국소 이슈** + 미분류 보완 대상 |

---

## 5. 1주 프로토타입 구현 로드맵 (5-Day Sprint)

| 일차 | 구현 목표 | 핵심 산출물 (모듈) |
| :--- | :--- | :--- |
| **Day 1** | 데이터 로더 & Python Fact Engine | `fact_engine.py` (M:N 소명-셀 조인, `Decimal` 기반 Top N·기여도·YoY/MoM·비교기준 룰 엔진, `BoundSlot` 생성기) |
| **Day 2** | 표준 태그 14종 Structured Output 파이프라인 | `tagger.py` (Pydantic 스키마, Few-shot 프롬프트, `normalized_cause_summary` 추출 및 셀 ID 정합성 검사) |
| **Day 3** | Chroma + 2-Stage Hybrid 클러스터링 & Scope 판별 | `clusterer.py` (Chroma 저장, 동적 임계값 Agglomerative, Stage2 LLM 병합, HHI 기반 공통/국소 판별) |
| **Day 4** | Slot-Bound 리포트 생성기 & Post-Check 검증기 | `report_generator.py`, `verifier.py` (`[[SLOT_ID]]` 치환, 숫자 Whitelist + 방향성 검증 + Retry/Fallback) |
| **Day 5** | 샘플 데이터(30~50건) End-to-End 검증 및 튜닝 | 임계값(`model_floor_sim`) 튜닝, 부호 반전 엣지 케이스 단위 테스트 20종, Markdown/HTML 1장 리포트 출력 |
