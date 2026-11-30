## 핵심 결정 요약 & 목차(TOC)
> 참고 설계(비확정). 충돌 시 `AGENTS.md`·`contracts.py`(확정 계약) 우선 — 이 문서를 근거로 확정 계약·코드를 바꾸지 않는다. 통째로 읽지 말고 아래 라인 범위만 부분 열람한다(라인은 이 파일 기준). 출처: 2026-11-26 Gemini 딥리서치(별도 퍼플렉시티 리서치의 부정어 차단 규칙 보강).

- **파이프라인(§0)**: Python 금액 추출·천원 정수 정규화 → `DOC_nn:AMT_nn` 마스킹 → LLM 구조 라벨링(수치 0건) → Python 1:1 검증·부호 충돌 차단 → leaf 합산. 금액 0건이면 LLM 미호출.
- **금액 추출(§1)**: 5단계 선점 스캐너 `PERCENT`→`FOREIGN`→`NON_MONETARY`→`MONETARY`→`BARE`. 회계 괄호 `(15억)` vs 설명 괄호 `(프로모션 15억)` 분리, 한국어 조사(`3개월간`·`10월에`), 앞단위 생략 우→좌 상속(동일 절·35자).
- **라벨링(§2)**: 계정 증감 방향과 손익 유불리 분리, 숫자 없는 상위 소계 판별, `structural_cue`(30자 원문 인용)를 판정 필드 앞에 배치, Few-shot 6종.
- **후처리(§3)**: Envelope(`refusal`/`max_tokens`) 선검사, 1:1 전단사, 부모 참조·순환 차단, `△`/`(…)` 음수 vs `INCREASE` → `REJECT_SIGN_DIRECTION_CONFLICT`, 최종 부호 1회 적용.
- **역분개 어휘 게이트(§4)**: K-IFRS 3계층(일반 일회성 하드 차단 → 직결 복합구 → 시점·행위 동시 출현) + 부정어 차단. `PRIOR_MONTH_ACCRUAL_TRUEUP`은 `MISSING_RECOVERY_MONTH` 면제, 혼재 시 `CONFLICT_MIXED_ACCOUNTING_REVIEW`.
- **담당**: F5 `reconcile/` 중 금액 파서·leaf 합산·상태 판정·보완 질문은 담당 A, 마스킹·LLM 라벨링(§2)·1:1 검증·부호 충돌 차단(§3)은 담당 B(`masking.py`·`labeling.py`). §4 어휘 게이트는 공용 `gates.py`(담당 B)로 두고 F5 단계 2와 F6 `audit/`가 함께 쓴다.

**이식 시 수정 (함정)**
- P2 F5·F6은 `03_p2_reconciliation_rag_audit.md`보다 이 문서를 우선한다(03은 LLM 직접 추출·허용 오차 판정 기반의 확정 전 설계).
- 자리표시자는 `contracts.py` 형식 `DOC_nn:AMT_nn`(대괄호 없음, `PLACEHOLDER_ID_PATTERN`)을 쓴다. 본문의 `[DOC_01:AMT_01]`은 표기 예시다.
- 필드명은 `contracts.py` 확정값으로 매핑한다: `abs_min/max_th_krw` → `normalized_min/max_krw_thousand`, 성격 라벨은 `ImpactNature` 4종.
- 본문 상태명(`NO_AMOUNT_SKIP_LLM`·`UNIT_CONFIRMATION_REQUIRED`·`VERIFIED` 등)은 내부 처리 코드다. 최종 판정은 `ReconciliationStatus` 5종, 단위 거절 사유는 `ReconciliationSummary.unit_check_rejections`에 담는다.
- `DATE_01` 같은 날짜 마스킹은 쓰지 않는다. 회수 예정월은 원문에서 `MentionedAmountItem.expected_reversal_month`로 추출한다.
- `PHANTOM_REVERSAL`은 이 어휘 게이트 단독으로 트리거하고(`ONE_OFF_ACCOUNTING`은 참고 정보), 정형 `monthly_pnl`의 전월 반대 부호 갭 조회로 확인한다.

| 섹션 | 라인 | 핵심 내용 |
| --- | --- | --- |
| §0 5단계 하이브리드 검증 파이프라인 아키텍처 요약 | 29–61 | 5단계 파이프라인 도식 |
| §1 한국어 재무 텍스트 금액 추출·정규화 Python 정규식 (5단계 선점 스캐너) | 63–160 | 5단계 선점 스캐너 정규식(F5) |
| §2 LLM 프롬프트 핵심 기법 & 6종 Few-Shot 요약 | 162–169 | 프롬프트 기법·Few-shot 6종(F5) |
| §3 1:1 전단사 검증 + 부호·소계 정합성 후처리 핵심 규칙 | 171–181 | 1:1 전단사·부호 충돌 후처리 규칙(F5) |
| §4 K-IFRS 3계층 전월 추정 충당금 역분개·정산 Python 어휘 게이트 | 183–243 | K-IFRS 역분개 어휘 게이트 + 부정어 차단(F6) |

# 월별 손익 갭 자연어 소명 검증 Python-LLM 하이브리드 파이프라인 설계 (P2 `CELL-207` F5·F6)

## 0. 5단계 하이브리드 검증 파이프라인 아키텍처 요약

```text
[원문 한국어 소명 텍스트]
   │
   ▼
[STAGE 01 | PYTHON] 비금액 보호 · 금액 추출 · Decimal 천원 정수 정규화
   ├─ 금액 0건 ────────────────────────▶ NO_AMOUNT_SKIP_LLM (LLM 미호출 즉시 종료)
   └─ 비정수 천원 / 단위 미상 / 외화 ──▶ UNIT_CONFIRMATION_REQUIRED (반올림 금지 · 거절)
   │
   ▼
[STAGE 02 | PYTHON] 자리표시자 마스킹([DOC_01:AMT_01]) · 전월 추정 어휘 게이트
   └─ 전월 추정 + 장기/일회성 혼재 ────▶ CONFLICT_MIXED_ACCOUNTING_REVIEW 플래그
   │
   ═══════════ ZERO-NUMBER SECURITY BOUNDARY (원문 수치 차단선) ═══════════
   (원문 숫자·Decimal 천원 정수는 Python 메모리 격리 / 마스킹 문장만 외부 API 전송)
   │
   ▼
[STAGE 03 | MASKED LLM] 상용 LLM Structured Output 문맥 라벨링 (수치 0건)
   └─ HTTP 200 refusal / max_tokens ──▶ 스키마 미보장 · 부분 출력 폐기
   │
   ▼
[STAGE 04 | PYTHON] HTTP 200 거절·절단 체크 · 1:1 전단사 검증 · 부호 충돌 차단
   ├─ 누락·중복·변형·환각 ─────────────▶ REJECT_PLACEHOLDER_MISMATCH / DUPLICATE
   ├─ △/- 음수 vs INCREASE 충돌 ───────▶ REJECT_SIGN_DIRECTION_CONFLICT
   └─ 재시도 실패 / 정책 거절 ─────────▶ QUARANTINE_HUMAN_REVIEW
   │
   ▼
[STAGE 05 | PYTHON] 소계 제외 리프(leaf) 합산 · 계정유형(REVENUE/EXPENSE) 손익 영향 산출
   └─ 검증 통과 ───────────────────────▶ VERIFIED (리프 계정 증감액 + 최종 P&L 영향)
```

---

## 1. 한국어 재무 텍스트 금액 추출·정규화 Python 정규식 (5단계 선점 스캐너)

1. **비율 표현 선점(`PERCENT_RE`)**: `10%`, `+10.5%p`, `(3.5%)`, `10~15%`, `50bp` → 합산 제외, `reference_percentages` 분리
2. **외화 표현 감지·거절(`FOREIGN_CURR_RE`)**: `USD 50만`, `$100K`, `100만달러` → `UNSUPPORTED_CURRENCY` 거절
3. **비금액 숫자·날짜·코드 보호(`NON_MONETARY_RE`)**: 2자리 월/일 분기 우선 + 한국어 조사(`3개월간`, `10월에`, `15명이`, `2차로`) 허용
4. **명시적 원화 금액 추출(`MONETARY_RE`)**: 회계 음수 괄호 `(15억)` vs 설명 괄호 `(프로모션 15억)` 분리, 범위 1개 묶음, 복합 단위, `Decimal` 천원 정수 판정
5. **앞단위 생략 우→좌 상속(`BARE_NUM_RE`)**: 동일 절 내 병렬 구분자(`, / · + 및 와 과`) + 35자 이내 + 우측 단일 명시 단위일 때만 상속, 문장 경계 넘으면 `MISSING_UNIT` 거절

```python
import re
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

UNIT_KRW: Dict[str, Decimal] = {
    "조": Decimal("1000000000000"),
    "억": Decimal("100000000"),
    "천만": Decimal("10000000"),
    "백만": Decimal("1000000"),
    "십만": Decimal("100000"),
    "만": Decimal("10000"),
    "천": Decimal("1000"),
    "백": Decimal("100"),
    "원": Decimal("1"),
}

NUM = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
EXPLICIT_UNIT = r"(?:조원?|억원?|천만원?|백만원?|십만원?|만원?|천원|원)"
NEG_SIGN_CHARS = set("△▲▽-−–")

PERCENT_RE = re.compile(
    rf"(?P<paren>[(（])?(?:(?P<sign>[△▲▽\-−–+])\s*)?(?P<v1>{NUM})"
    rf"(?:\s*[~～]\s*(?P<v2>{NUM}))?\s*(?P<unit>%p|%|bp|퍼센트(?:포인트)?|비피)(?(paren)[)）])"
)

FOREIGN_CURR_RE = re.compile(
    rf"(?:(?:USD|EUR|JPY|CNY|GBP|US\$|\$|€|¥|£)\s*{NUM}(?:\s*[KMBkmb]|(?:조|억|천만|백만|만|천))?"
    rf"|{NUM}(?:\s*[~～]\s*{NUM})?\s*(?:조|억|천만|백만|만|천)?\s*"
    rf"(?:달러|불|센트|엔|유로|위안|파운드|USD|EUR|JPY|CNY|GBP)(?![가-힣A-Za-z]))"
)

PARTICLE_OR_BOUNDARY = (
    r"(?=$|[\s,.;:!?()（）\[\]{}/·~～\-]"
    r"|(?:은|는|이|가|을|를|에|에서|에게|의|로|으로|와|과|도|만|부터|까지|간|중|내|치|별|대비|기준|이상|이하|미만|전후|가량|정도|내외)"
    r"(?:$|[\s,.;:!?()（）\[\]{}/·]))"
)

NON_MONETARY_RE = re.compile(
    r"(?:"
    r"(?:(?:19|20)\d{2}[-./](?:1[0-2]|0?[1-9])(?:[-./](?:3[01]|[12]\d|0?[1-9]))?(?:일|월)?)"
    r"(?!\s*(?:조|억|천만|백만|십만|만|천|원|%))"
    r"|(?:'\d{2}[-./](?:1[0-2]|0?[1-9])(?:[-./](?:3[01]|[12]\d|0?[1-9]))?(?:월|일)?)"
    r"|(?:\b(?:1[0-2]|0?[1-9])[./](?:3[01]|[12]\d|0?[1-9])일|\b\d{2}[./](?:1[0-2]|0?[1-9])월)"
    r"|(?:\b(?:FY\d{2,4}|[1-4]Q(?:\d{2,4})?|Q[1-4](?:\d{2,4})?|[12]H(?:\d{2,4})?)\b|'\d{2}년(?:도|말|초)?)"
    r"|(?:K-IFRS\s*제?\d+호?|IFRS\s*\d+|제\s*\d+\s*(?:공장|사업부|본부|차|호|조|항|기|단계)|No\.?\s*\d+|#\d+|(?:Ver\.?|v)\s*\d+(?:\.\d+)?)"
    rf"|(?:(?:[△▲▽\-−–+]\s*)?{NUM}(?:\s*[~～\-]\s*{NUM})?\s*(?:"
    r"년(?:도|말|초|차)?|개월|월(?:말|초|분|차)?|주(?:간|차)?|일(?:자|차)?|시간|분기(?:말)?|반기(?:말)?"
    r"|차(?:수|분)?|건(?:수)?|명|인(?:원|분)?|개(?:사|소|점|국|처|팀|본부|법인)?|곳|팀|부서|본부|법인|지점|점포|매장"
    r"|위|배|호(?:기|선)?|층|대|톤|kg|g|mg|L|mL|m|km|㎡|평|kW|MW|kWh|MWh|회(?:차)?|단계|등급|종|좌|석|박스|팔레트|TEU|FEU|EA|ea|pcs|SET|set"
    rf")){PARTICLE_OR_BOUNDARY})"
)

COMPOUND_CORE = (
    r"(?:"
    r"(?:\d{1,3}(?:,\d{3})*|\d+)\s*조(?:\s*(?:\d+\s*천\s*)?(?:\d+\s*백\s*)?(?:\d+\s*십\s*)?(?:\d{1,3}(?:,\d{3})*|\d+)?\s*억)?"
    r"(?:\s*(?:\d+\s*천\s*)?(?:\d+\s*백\s*)?(?:\d+\s*십\s*)?(?:\d{1,3}(?:,\d{3})*|\d+)?\s*만)?(?:\s*원)?"
    r"|(?:\d{1,3}(?:,\d{3})*|\d+)\s*억\s*(?:(?:\d+\s*천(?:\s*\d+\s*백)?(?:\s*\d+\s*십)?(?:\s*\d+)?"
    r"|\d+\s*백(?:\s*\d+\s*십)?(?:\s*\d+)?|\d+\s*십(?:\s*\d+)?|\d{1,3}(?:,\d{3})*|\d+)\s*만(?:원)?"
    r"|(?:\d+\s*천(?:\s*\d+\s*백)?|\d+\s*백)(?:\s*원)?)"
    r"|(?:\d+\s*천(?:\s*\d+\s*백)?(?:\s*\d+\s*십)?|\d+\s*백(?:\s*\d+\s*십)?)\s*(?:만원?|원)"
    rf"|{NUM}\s*(?:여\s*)?{EXPLICIT_UNIT})"
)

RANGE_SEP = r"\s*(?:[~～]|내지)\s*"

MONETARY_RE = re.compile(
    rf"(?P<paren_neg>[(（]\s*(?:(?P<pn_sign>[△▲▽\-−–+])\s*)?"
    rf"(?:(?P<pn_r1_lo>{COMPOUND_CORE}){RANGE_SEP}(?P<pn_r1_hi>{COMPOUND_CORE})"
    rf"|(?P<pn_r2_lo>{NUM}){RANGE_SEP}(?P<pn_r2_hi>{COMPOUND_CORE})"
    rf"|(?P<pn_single>{COMPOUND_CORE}))\s*[)）])"
    rf"|(?P<range>(?:(?P<r_sign>[△▲▽\-−–+])\s*)?"
    rf"(?:(?P<r1_lo>{COMPOUND_CORE}){RANGE_SEP}(?P<r1_hi>{COMPOUND_CORE})"
    rf"|(?P<r2_lo>{NUM}){RANGE_SEP}(?P<r2_hi>{COMPOUND_CORE})))"
    rf"|(?P<single>(?:(?P<s_sign>[△▲▽\-−–+])\s*)?(?P<s_body>{COMPOUND_CORE}))"
)

BARE_NUM_RE = re.compile(
    rf"(?P<b_paren>[(（])?(?:(?P<b_sign>[△▲▽\-−–+])\s*)?(?P<b_val>{NUM}(?:\s*[천백])?)(?(b_paren)[)）])"
)

APPROX_LEFT_RE = re.compile(r"(?:약|대략|대충|거의|추정|예상|최대|최소)\s*$")
APPROX_RIGHT_RE = re.compile(r"^\s*(?:내외|수준|가량|정도|전후|남짓|가까이|안팎)")
SIBLING_BREAKER_RE = re.compile(r"[.;!?\n()（）\[\]]")
SIBLING_SEP_RE = re.compile(r"(?:,|/|·|\+|및|와|과)")
```

*(전체 `parse_core_to_th_krw`·`extract_and_mask` 구현은 이 문서에 없다. 금액 추출은 저장소 `reconcile/amount_parser.py`(#416)가 이미 구현했으므로 위 5단계 중 누락된 엣지케이스만 선별 보강한다. `keep_sign_outside=True`(부호를 자리표시자 바깥에 보존)는 마스킹 단계에서 적용한다.)*

---

## 2. LLM 프롬프트 핵심 기법 & 6종 Few-Shot 요약

1. **계정 수치 증감(`INCREASE`/`DECREASE`/`NEUTRAL`)과 손익 유불리 분리**: 비용 절감·이연·환입은 `DECREASE`(손익 유리여도).
2. **숫자 없는 상위 소계 판별**: 선행 총괄 + 괄호(`총 [AMT_01] 초과(A [AMT_02], B [AMT_03])`), 후행 요약(`...합계 [AMT_03]`), 병렬 열거(모두 `false`), 기준 모수(`연간 예산 [AMT_01] 중` → `NEUTRAL` + `is_duplicate_or_subtotal=true`).
3. **Evidence-First Ordering (`structural_cue`)**: 판정 필드 앞에 30자 이내 원문 인용 배치(Claude `reasoning_extraction` 거절 회피).
4. **Few-shot 6종 커버리지**: FS1(상위소계 괄호내역), FS2(비용절감 `DECREASE` + `MISSING_RECOVERY_MONTH`), FS3(시점차 이연 + 근사범위 + 회수월 명시), FS4(후행 합계 재진술 + 혼합 방향), FS5(동어반복·추상표현 → `판단불가`), FS6(연간 예산 기준치 `NEUTRAL`).

---

## 3. 1:1 전단사 검증 + 부호·소계 정합성 후처리 핵심 규칙

- **HTTP 200 Envelope 선검사**: `refusal` / `max_tokens`(`incomplete`) 먼저 차단.
- **1:1 전단사(Bijection) 검증**: 중복·누락·변형·환각 시 전면 거절(`REJECT_DUPLICATE_PLACEHOLDER` / `REJECT_PLACEHOLDER_MISMATCH`).
- **부모 참조 무결성 & 순환(Cycle) 차단**: `REJECT_INVALID_PARENT_REF` / `REJECT_CYCLIC_PARENT_REF`, 자식이 연결된 노드는 자동 소계 승격.
- **부호-방향 충돌 차단 & 이중 부호 반전 방지**:
  - 원문 `△15억` / `(15억)`(`explicit_sign == -1`)인데 LLM이 `INCREASE` 반환 → `REJECT_SIGN_DIRECTION_CONFLICT`!
  - 절댓값(`abs_min/max_th_krw`)에 최종 유효 부호(`eff_sign`) 1회만 적용.
- **5단계 사후 검산 (`SUBTOTAL_ARITHMETIC_MISMATCH`)**: 비근사 상위 소계와 직계 자식 합계 불일치 시 담당자 보완 경고.

---

## 4. K-IFRS 3계층 전월 추정 충당금 역분개·정산 Python 어휘 게이트

> **CellSure 보강(별도 퍼플렉시티 리서치 반영):** 아래 3계층 게이트 끝에 **부정어 차단**(`NEGATION_RE`)을 추가했다. `역분개 없음`·`환입 예정` 같은 부정·미래 문장을 역분개로 오탐하지 않기 위함이다.

```python
import re
from typing import Any, Dict

# Tier 1-A: 일반 일회성 회계조정 하드 차단 (장기 충당부채, 손상/평가/대손, 전기오류/세무/법무)
ONEOFF_EXCLUSION_RE = re.compile(
    r"(?:하자\s*보증|판매\s*보증|복구\s*충당|소송\s*충당|구조\s*조정\s*충당|온실가스"
    r"|퇴직\s*급여\s*충당|장기\s*충당|장기\s*미지급|우발\s*부채|보증\s*충당"
    r"|손상\s*차손|영업권\s*손상|대손\s*충당금|재고(?:자산)?\s*평가\s*(?:충당금|손실)"
    r"|자산\s*(?:처분|폐기|매각)|투자\s*주식\s*처분"
    r"|전기\s*오류|과거\s*(?:연도|년도|사업연도)|전\s*년도|전년(?:도|말|기)\s*(?:추정|충당|결산|세무|법인세)"
    r"|경정\s*청구|세무\s*(?:조정|조사|추징|환급)"
    r"|과징금|벌금|과태료|합의금|배상금|위약금|명예\s*퇴직|희망\s*퇴직|구조\s*조정|사업\s*철수|공장\s*폐쇄|일회성\s*회계\s*조정)"
)

# Tier 1-B: 역분개/정산 없는 충당금 신규·일괄 설정 차단
NEW_PROVISION_ONLY_RE = re.compile(
    r"(?:충당(?:금|부채)\s*(?:신규|추가|일괄)\s*(?:설정|적립|계상)"
    r"|(?:신규|추가)\s*충당(?:금|부채)\s*(?:설정|적립|반영))"
)

# Tier 2: 고신뢰 직결 복합구
DIRECT_ACCRUAL_TRUEUP_RE = re.compile(
    r"(?:미지급\s*비용\s*(?:역\s*분개|역\s*기표|환입|정산|대체)"
    r"|전월\s*추정(?:치|액|분|비용|충당금)?\s*(?:역\s*분개|역\s*기표|환입|정산|취소|차액)"
    r"|가결산\s*(?:추정)?\s*(?:역\s*분개|환입|정산|차액)"
    r"|(?:과대|과소|초과)\s*추정(?:분|액)?\s*(?:환입|정산|조정)"
    r"|추정\s*대\s*실적\s*(?:차액|정산))"
)

# Tier 3-A: 단기/전월 시점 또는 미지급·추정 앵커
PRIOR_TEMPORAL_OR_EST_RE = re.compile(
    r"(?:(?:전월|직전월|전분기|월말|가결산)\s*(?:말|분|치)?"
    r"|(?:미지급\s*비용|미청구\s*비용|미확정\s*비용|추정\s*비용|추정\s*충당금|추정치|추정액|추정분|추정\s*계상|추정\s*반영)"
    r"|(?:과대\s*(?:추정|계상)|과소\s*(?:추정|계상)|초과\s*(?:추정|계상)|월\s*마감\s*추정))"
)

# Tier 3-B: 역분개·환입·정산 행위 어휘
ACCRUAL_ACTION_RE = re.compile(
    r"(?:역\s*분개|역\s*기표|자동\s*역분개|취소\s*분개"
    r"|환입(?:되|됨|된|하|함|액|분|처리)?"
    r"|(?:실적|확정|차액|인보이스|청구서|정산)?\s*정산(?:되|됨|된|하|함|차액|분|환입|반영)?"
    r"|추정\s*차이|직접\s*대체|정산\s*대사|상계\s*처리)"
)

# CellSure 보강: 행위 어휘(ACCRUAL_ACTION_RE) 매치 끝에서 8자 안에 부정어가 있으면 게이트를 적용하지 않는다
# 예: "역분개 없음", "환입 미발생", "정산하지 않음", "정산 검토 중", "환입 예정"
NEGATION_RE = re.compile(r"(?:없|미발생|아니|않|검토\s*중|예정)")


def has_negated_action(text: str, action_match: re.Match) -> bool:
    return bool(NEGATION_RE.search(text[action_match.end():action_match.end() + 8]))
```

- **핵심 결합 규칙:** `PRIOR_MONTH_ACCRUAL_TRUEUP`으로 판정된 항목은 이미 전월 추정액이 당월 청산된 것이므로 **`MISSING_RECOVERY_MONTH` 결함 면제**!
- **부정어 차단:** `has_negated_action(...)`이 참이면 그 행위 어휘는 없는 것으로 본다(게이트 미적용).
- **혼재 안전밸브:** 한 문장에 `전월 추정 역분개` + `하자보증충당부채 환입`이 같이 나오면 `CONFLICT_MIXED_ACCOUNTING_REVIEW` 플래그로 절 단위 분리 또는 검토 라우팅.
