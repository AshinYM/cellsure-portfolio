# AGENTS.md — AI 분석 파트 (`ai-data/analysis/`) 전용 지침

이 문서는 `ai-data/analysis/` 안에서 작업하는 모든 코딩 에이전트(Claude Code, Codex, Antigravity 등)가 공통으로 따르는 하위 규칙입니다.

> **우선순위:** 루트 [`AGENTS.md`](../../AGENTS.md)가 항상 상위 기준입니다. 이 문서와 루트 문서가 충돌하면 루트 문서를 따릅니다. 루트 `AGENTS.md`·`docs/개발문서/`·`.githooks/`는 PM 전용이므로 수정하지 않습니다.

---

## 1. 보안 · 비밀값 · 데이터 취급 (절대 규칙)

1. **API 키 유출 금지:**
   - `OPENAI_API_KEY` 등 비밀값은 반드시 `.env` 또는 환경변수로만 읽습니다.
   - 코드·주석·테스트·로그·PR 본문·채팅 출력에 실제 키 값을 절대 적거나 출력하지 않습니다.
   - `.env` 파일은 절대 스테이징(`git add`)하거나 커밋하지 않습니다. 템플릿 변경은 `.env.example`에만 반영합니다.
2. **현업 원본·개인정보 금지:**
   - 현업 원본 수치, 회사명, 팀원 실명을 코드·프롬프트·로그·테스트 데이터에 넣지 않습니다.
   - 테스트/개발용 더미 데이터는 `mock_data/` 아래 **합성 `.json`**만 사용합니다. (`.csv`/`.xlsx`는 루트 pre-commit 훅이 차단합니다.)
3. **로컬 DB 커밋 금지:**
   - Chroma 영속 디렉토리(`.chroma/`, `chroma_db/`, `*.sqlite3`)는 커밋하지 않습니다.

---

## 2. LLM · 임베딩 API 호출 하네스 (유연성 + 비용 안전장치)

팀 공용 LLM 예산은 **기본 월 $350 (필요 시 $350 추가 요청 가능, 최대 월 $700)**입니다.
**억지로 "무조건 1회 호출"에 모든 로직을 욱여넣어 품질을 망치지 않되, 비용 폭주와 무한 호출은 코드 수준에서 반드시 차단합니다.**

### 허용되는 다회 호출 (과도한 경직 방지)
- 파이프라인 단계가 다른 경우(예: ① 임베딩 생성 → ② 소명 `#tagging` → ③ 클러스터 대표 요약 → ④ 리포트 서술 요약)는 **역할별로 깔끔하게 호출을 분리**합니다.
- 건당 독립 판별이 필요한 경우(예: P2 소명 금액 추출·정합성 검증)도 **아래 상한선과 배치 규칙을 지키는 선에서** 다회 호출할 수 있습니다.

### 필수 안전장치 (위반 금지)
1. **공용 래퍼 단일 진입점 & 전용 예외:**
   - 모든 OpenAI(LLM·임베딩) 호출은 공용 래퍼(`llm_client.py`) 한 곳으로만 나가도록 합니다. 각 모듈에서 `OpenAI()`를 직접 생성·호출하지 않습니다.
   - 호출 상한 또는 비용 상한 초과 시 전용 예외 `LLMBudgetExceeded(RuntimeError)`를 발생시켜 즉시 중단합니다.
2. **하드 캡(Hard Cap) & 재시도 우회 차단:**
   - 스크립트별 기본 호출 상한은 `DEFAULT_MAX_LLM_CALLS = 20`으로 둡니다. 소명 건수 증가 등으로 상향을 해야 하면 해당 스크립트 상수로 명시하고 PR 본문에 사유를 적습니다.
   - OpenAI SDK 자체 자동 재시도가 상한을 우회하지 않도록 `OpenAI(..., max_retries=0)`으로 고정합니다.
   - 재시도는 공용 래퍼에서 일시적 오류(`429`, `5xx`, 타임아웃)에 한해 최대 `MAX_LLM_RETRIES = 2`회만 허용하며, **재시도 호출과 Structured Output/JSON 검증 실패 재호출도 모두 호출 상한 카운트에 포함**합니다.
   - `while True`·종료 조건이 외부 LLM 응답에만 의존하는 무한 루프·무제한 재시도 안에서의 API 호출은 **절대 금지**합니다.
3. **토큰 · 타임아웃 · 추정 비용 상한:**
   - 모든 LLM 호출에 `max_tokens`와 `timeout`을 명시합니다.
   - 1회 실행당 추정 비용 상한(`MAX_ESTIMATED_COST_USD`)을 공용 래퍼에서 함께 검사합니다.
4. **배치 우선 (임베딩 등):**
   - `embeddings.create(input=texts)`처럼 API가 배치를 지원하면 1건씩 `for` 루프로 부르지 않고 배치로 묶어 호출합니다.
5. **대량 실호출 전 사전 확인 (Dry-run):**
   - 실제 OpenAI API를 부르는 스크립트는 실행 전에 **입력 건수와 예상 호출 횟수**를 먼저 출력합니다.
   - 1회 실행에서 **10회 초과** 실호출이 예상되거나, 기본 상한(20회)을 상향해 실행할 때는 반드시 사람에게 먼저 확인받습니다.
6. **테스트 · CI는 100% Mock (API 키 없이 통과):**
   - 저장소 기본 테스트(`pytest ai-data/analysis/tests`)와 CI에서는 절대 실제 OpenAI API를 호출하지 않습니다.
   - Mock 또는 녹화 응답(fixture)을 사용하며, **실행 환경에 `OPENAI_API_KEY`가 없어도 모든 테스트가 통과**해야 합니다.
7. **요약 로깅 범위 한정 (보안 준수):**
   - 공용 래퍼는 실행 종료 시 `model`, `calls`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`(단가표 상수 기반 **추정치**) 요약만 로깅해 PR 본문 기재(루트 `AGENTS.md` 6장)에 활용합니다.
   - **프롬프트 원문과 LLM 응답 본문은 로그에 남기지 않습니다.**

---

## 3. 수치 정확성 & 도메인 가드레일 (환각 0%)

1. **숫자 계산은 100% Python (천원 `int` + 비율 `Decimal`):**
   - 덧셈·뺄셈·합계·비중(%)·증감률 계산을 LLM에 맡기지 않습니다. (`float` 금지)
   - **예외(`CELL-192` P3):** `plan_review`의 OLS 내부 계산(`baseline.py`의 비공개 함수)에 한해 `float`을 허용한다. 공개 함수 시그니처·반환 모델·`schemas.py`·What-if/갭 계산에는 `float`을 쓰지 않는다(float → 천원 `int` 변환은 반올림 위로 `ROUND_HALF_UP`).
   - **금액 저장·계산은 천원(`KRW_THOUSAND`) 정수(`int`)로만** 수행합니다. `contracts.py`의 모든 금액 필드는 `int`(천원)로 고정하고, `Decimal`은 **비율·증감률 계산에만** 사용합니다.
   - **억원은 리포트 표시 단계에서만 Python으로 변환**합니다(`1억 = 100,000천원`). 저장·계산에는 사용하지 않습니다.
   - **소명 텍스트 금액 추출·합산:** `"30억"` 등은 추출 단계에서 천원 정수(`3,000,000`)로 변환한 뒤 **Python이 합산**합니다(LLM 합산 금지).
   - **대조·검증 기준:** 천원 정수끼리의 검증은 **정확히 일치**해야 합니다. 답안지(억원)와 대조할 때만 소수 둘째 자리까지 반올림해 비교하며, 허용 오차는 **`±0.01억원`(= `±1,000천원`)**입니다.
   - 리포트에 들어가는 모든 수치는 Python 계산/DB 조회 결과를 슬롯 바인딩합니다.
2. **손익 3단 구조 & 용어 통일:**
   - `매출액 → 영업비용(OpEx) → 영업이익` 3단 구조를 유지합니다. (`매출 총이익`, `KPI` 용어 미사용 → `주요 경영 지표`)
   - P1 전사 리포트 `R` 기본 갭 축은 **`PLAN_VS_CURRENT` (연초 계획 대비)** 메인 고정입니다(이중 집계 방지).
3. **제외 / 보류 범위 (구현 금지):**
   - ❌ 모델 학습(파인튜닝)
   - ❌ 목표 미달 보완 계획
   - ❌ PQ(가격·수량) 분해 분석
   - ⏸️ 외부 거시 시그널(환율·금리·연준 등) — 단, 공휴일·영업일수·명절 이동 등 경량 한국 캘린더(`holidays`)만 선택 활용

---

## 4. 2인 병렬 작업 · 충돌 방지 규칙

1. **작업 영역 분리:**
   - **담당 A:** `mock_data/`, `data_adapter.py`, `gap_ranker_contrib.py`, 수치 정합성 테스트, **공용 `amount_parser.py`**, **P2 F5 `reconcile/` 패키지 소유**(금액 정산기·leaf 합산·상태 판정·보완 질문)·`tests/reconcile/`
   - **담당 B:** `vector_store.py`, `reason_tagger_cluster.py`, `report_r_builder.py`, **F8 `annual_plan/`**, **P2 `reconcile/masking.py`·`reconcile/labeling.py`**(금액 마스킹, LLM 프롬프트·응답 스키마, 1:1 검증·부호 충돌 차단) 및 **`reconcile/` 안 B 결함 탐지 모듈**(`동어반복_단순재진술`·`원인불명_추상표현` 2종, LLM Structured Output(`llm_client.py`, 독립 호출), pipeline이 `enable_logic_defects`로 직접 호출 — `reconcile/` 안에 PR로 추가), **P2 F6 `audit/`·`tests/audit/`, 공용 `gates.py`, `report_r_prime_builder.py`**, **공용 `plan_thresholds.py`**(F8·P3 계획 진단 임계)
   - **`4.6.6`(`CELL-191`) `qna/` 분담:** 공동 경계 파일 = `qna/schemas.py`(`FactLedger`·`EvidenceStore`·`LedgerFact`·`Provenance`, 최종 응답 타입은 BE·FE 연동 확정 시 `contracts.py` 승격) / 담당 A = `qna/tools.py`·`qna/auth_filter.py`(도구 래퍼·권한·승인본 연동 + 계층 A 오프라인 테스트) / 담당 B = `qna/verifier.py`·`qna/orchestrator.py`(단일 Agent 라우팅 `DEFERRED_DEPENDENCY` + Placeholder·사후 검증기 + 25~28문항 평가)
   - **`4.16.3`(`CELL-192`) `plan_review/` 소유:** 담당 A 주도(Baseline → Red Flags → What-if → RF-10 lite, 1차 MVP는 LLM 호출 0회). 공개 정책: 유스케이스별 공개 함수(`validate_plan_baseline`·`evaluate_plan_red_flags`·`simulate_plan_whatif` + 2차 선택 어댑터 `classify_plan_bases`·`basis_prompt_sha256`)와 각 반환 타입, `InsufficientHistoryError`를 `__init__.py`의 `__all__`에 노출합니다(유스케이스가 독립이라 P2 패키지의 "공개 함수 1개" 규칙과 다름). `contracts.py`는 연동 확정 전까지 수정하지 않고 `plan_review/schemas.py`에 둡니다. `plan_review/` 중 **`basis_classifier.py` 1개 파일에만 `llm_client` import를 허용**(AST 가드 파일명 정확 일치, `openai` 직접 import는 이 파일도 금지)하며, `baseline`·`red_flags`·`whatif`·`schemas`는 `basis_classifier`와 `llm_client`를 import하지 않습니다(`evaluate_plan_red_flags` 0-호출 유지). `openai`·`chromadb`·`vector_store`·`annual_plan`·`reconcile`·`audit`·`qna`는 전 파일에서 금지합니다.
   - **예외:** 4번의 `mock_data/p2_*_eval/`·`mock_data/p2_*_eval_holdout/`·`mock_data/p3_basis_eval_holdout/` 폴더는 각 세트 제작자가 소유합니다.
   - **공동 합의 파일:** `contracts.py`, `llm_client.py`, `qna/schemas.py` (변경 시 상대방과 먼저 합의, `contracts.py`는 아래 3번 예외 참고)
2. **브랜치 · PR · 결함 기록:**
   - 개인 작업은 `origin/ai-analysis`에서 `feat/CELL-번호-analysis-작업명`(Jira 티켓 미지정 시 `feat/analysis-작업명`) 브랜치를 따서 작업하고 `ai-analysis`로 PR합니다. (`feat/ai-data-analysis-...` 형식은 훅이 `ai-data` 파트로 읽으므로 사용하지 않습니다.)
   - `ai-analysis`·`ai-data`·`main`에 직접 커밋·푸시하지 않습니다.
   - 테스트·빌드 실패나 실행 환경/동작 오류를 찾아 고쳤을 때는 루트 `AGENTS.md` 10장에 따라 `docs/결함조치/ai-data.md`에 기록하고 같은 PR에 올립니다.
   - 커밋·푸시·PR 생성은 사람이 요청했을 때만 실행합니다.
3. **P2 패키지 경계 (`CELL-207`, 서로 기다리지 않기 위한 규칙):**
   - `reconcile/`(F5)와 `audit/`(F6)는 서로 import하지 않습니다. 공용 모듈(`contracts.py`·`llm_client.py`·`data_adapter.py`·`vector_store.py`·`gates.py`·`amount_parser.py`·`plan_thresholds.py`)만 참조하고, 두 패키지를 함께 import하는 곳은 `report_r_prime_builder.py` 하나뿐입니다.
   - `gates.py`에는 F5·F6이 함께 쓰는 순수 함수(전월 추정 역분개 어휘 게이트 등)만 둡니다. 다른 분석 모듈을 import하지 않습니다.
   - `amount_parser.py`에는 F5·`4.6.6` `qna/`가 함께 쓰는 **금액·비율 표현 → 숫자 변환**(`extract_amounts`·`extract_percent_mentions`·`ExtractedAmount`·`ExtractedPercent`)만 둡니다. 다른 분석 모듈을 import하지 않으며, 마스킹·유출 검사 정규식(`annual_plan/advisor.py`·`qna/verifier.py`·`qna/orchestrator.py`·`report_r_builder.py`)은 목적(재현율 우선)이 달라 각자 유지합니다. 기존 `reconcile/amount_parser.py`는 호환용 재노출만 남깁니다.
   - `plan_thresholds.py`에는 F8 `annual_plan/diagnostics.py`와 P3 `plan_review/`가 함께 쓰는 **2단(AMBER/RED) 임계 상수·판정 함수**(`HOCKEY_*`·`DEC_FLUSH_*`·`JAN_CLIFF_*`·`AlertLevel`·`alert_level`)만 둡니다. 다른 분석 모듈을 import하지 않으며, 지표 계산은 각 패키지가 따로 합니다. `plan_review/`는 `annual_plan/` 대신 이 모듈을 참조합니다.
   - P3 계획 근거 유형 분류 경계 규칙(`plan_review/basis_classifier.py`, 12/1 A·B 합의): 판정 기준은 아래 4장 4번을 따르며, 구현 경계는 1:1 키 검증(숫자·자유 문장 출력 금지), LLM 오류·응답 검증 실패·키 불일치 시 `()` 반환(`RF-10 MISSING_INPUT`, 경보 오판 금지), `LLMBudgetExceeded` 전파로 고정합니다.
   - 각 패키지 `__init__.py`는 공개 함수 1개와 그 함수의 반환 타입·전파 예외 타입, 채점기용 프롬프트 해시 함수와 채점 기본값 상수만 `__all__`에 노출하고, 공개 함수 docstring에 전파 예외를 적습니다(`LLMBudgetExceeded`는 `llm_client`에서 import). 패키지 밖에서는 `__init__.py`의 `__all__`과 `contracts.py` 타입만 사용합니다.
   - F5 → F6·R' 경계 타입은 `MentionedAmountItem`·`ReconciliationSummary`입니다. 상대 구현을 기다리지 말고 이 타입으로 만든 fixture로 개발·테스트합니다.
   - F5 안의 `labeling.py`(B) → 정산(A) 경계도 `tuple[MentionedAmountItem, ...]`로 고정합니다. `labeling.py`는 Envelope 선검사·1:1 전단사·부모 참조·순환·부호 충돌 검사를 마친 항목만 돌려주고, 담당 A는 이 타입 fixture로 정산을 개발합니다.
   - F5 정산 경계 규칙(확인 세트 채점 기준):
     - 합산 대상(leaf)이 0건(금액 미기재·비교 기준 금액(`NEUTRAL`) 또는 소계(`is_duplicate_or_subtotal=True`)만 존재·모든 항목 거절)이면 상태는 `ReconciliationStatus.NO_AMOUNT_MENTIONED`로 판정합니다.
     - `ReconciliationSummary.unit_check_rejections`에는 정산 단계의 금액 항목 거절 사유(단위 미상·비정수 천원 등)만 담습니다. 부호-방향 충돌은 정산 전에 `labeling.py`가 차단하므로 여기에 담지 않고, 확인 세트에서는 `expect_sign_direction_conflict`로만 채점합니다.
     - 범위 구간 내 일치(`is_range_match=True`)이면 `explained_sum = target_gap`으로 두고 `unexplained_gap = 0`으로 산출합니다.
   - P2 논리 결함·회수시점 경계 규칙(확인 세트 채점 기준, 11/30 A·B 합의):
     - `동어반복_단순재진술`: 구체적 운영·외부 원인 없이 계정명(띄어 쓴 계정명 포함)·수치·증감 방향·비교 기준·단순 부사만 재진술하거나, 상위 집계 계정 9종(`영업비용`·`판관비`·`판매관리비`·`판매비와관리비`·`일반관리비`·`관리비`·`제조원가`·`영업외비용`·`영업외수익`)의 증감만 원인으로 댄 경우. `매출원가`는 하위 비용 원인으로 설명되면 정상, 영업이익 설명의 상위 집계 자리에만 쓰이면 동어반복. `원인불명_추상표현=True` 문장에서 증감 표현이 1회뿐이면 원인불명 단독(`동어반복` 제외)이며, 추상 표현 밖에서 증감/결과가 중복 재진술될 때만 동시 발동.
     - `원인불명_추상표현`: 구체적 이벤트·대상 없이 추상·회피성 표현(`기타 내부 이슈`·`내부 사정`·`시장 상황 변화`·`업황 부진`·`제반 여건`·`~ 관련 이슈/사항/문제`·`원인 확인 중` 등)에만 의존한 경우(주어 선행 어순·단순 계정 수식어 포함). 구체적 운영·외부 원인이 병기되거나 `"통관/납품 지연 관련 문제"`처럼 구체 이벤트가 포함되면 정상.
     - `MISSING_RECOVERY_MONTH`: `시점차_이연` leaf 항목에 회수 시점 표현이 없고 전월 추정 역분개 면제 대상도 아닌 경우(회수 일정 미정 등 부정어 포함 시 미면제).
   - F6 감사 경계 규칙(확인 세트 채점 기준, `03` 문서보다 우선):
     - 당월 발동 조건: `CHRONIC_ONE_OFF`는 당월 `claimed_impact_nature`가 `일회성`, `ZOMBIE_TIMING`은 `시점차_이연`일 때만 평가합니다. 당월 `tags`는 발동 조건에 쓰지 않습니다(`03` §2 320–321행, A·B 11/28 합의).
     - 조회 창은 당월(`t`)을 제외한 직전 N개월(`CHRONIC_ONE_OFF`: `t-6~t-1`, `ZOMBIE_TIMING`: `t-3~t-1`, `PHANTOM_REVERSAL`: `t-2~t-1`)만 집계하며, 셀 키는 `(org_id, account_code)` 쌍, 이력 소명은 `APPROVED`만 사용합니다.
     - `CHRONIC_ONE_OFF`의 유사 원인 판정 방식(유사도 등)은 구현 재량이며, 확인 세트 정답표는 `#일회성` 태그 이력 중 같은 사건 유형이 반복되는 경우만 유사로 봅니다.
     - `ZOMBIE_TIMING`은 `t-3~t-1`에서 달력상 인접한 2개월 이상 동일 부호 이연 소명(`#매출이연`·`#집행이연`·`#선집행이연`)이 있고, 같은 창에 반대 부호(`prev_gap * curr_gap < 0`, 0원 제외) 회수 이력(`#이연회수` 태그)이 없을 때 발동합니다.
     - `PHANTOM_REVERSAL`은 소명 `text`가 `gates.evaluate_reversal_gate`에서 `PRIOR_MONTH_ACCRUAL_TRUEUP`으로 판정될 때만 평가합니다. **과거 소명 유무와 무관하게 `MonthlyPnl`만으로 판정**하며, `t-1` 또는 `t-2` 중 어느 한 달이라도 당월과 반대 부호(`prev_gap * curr_gap < 0`)이면서 `abs(prev_gap) * 2 >= abs(curr_gap)`이면 정상 역분개(경고 없음), 아니면 발동합니다(`MonthlyPnl` 행이 없으면 갭 0). `PHANTOM_REVERSAL` 단독 발동은 감사 후 지속성(`audited_nature`)을 재분류하지 않고 기존 소명 성격을 유지하며(`expect_reclassified_to_structural=False`), 근거 이력 목록은 빈 목록(`[]`)으로 둡니다(`CHRONIC_ONE_OFF`·`ZOMBIE_TIMING` 발동 시에만 `구조적_경상` 재분류).
   - 패키지 안에서만 쓰는 타입(LLM 응답 스키마, 내부 거절 코드 등)은 패키지 안에 둡니다. `contracts.py`에는 패키지 밖으로 나가는 타입만 둡니다.
   - `contracts.py`에 **기본값 있는 필드를 추가만** 하는 변경은 상대에게 알리고 바로 진행합니다(승인 대기 없음). 기존 필드 삭제·이름·의미 변경은 먼저 합의합니다.
   - 패키지 안의 PR 리뷰는 경계(계약·import)와 1·2장 보안·비용 규칙만 확인합니다. 리뷰를 기다리는 동안 자기 브랜치에서 다음 작업을 이어 갑니다.
4. **P2 평가 세트 (구현자 미열람 원칙):**
   - 개발 세트는 각자 자기 기능용으로 만듭니다: 담당 A → `mock_data/p2_f5_eval/`, 담당 B → `mock_data/p2_f6_eval/`.
   - 확인 세트는 상대 기능용으로 만들어 줍니다: 담당 A → `mock_data/p2_f6_eval_holdout/`·`mock_data/p2_defect_eval_holdout/`, 담당 B → `mock_data/p2_f5_eval_holdout/` (각각 `MANIFEST.sha256` 포함).
   - P3 근거 유형 분류(`plan_review/basis_classifier.py`, 담당 A)의 확인 세트는 담당 B가 `mock_data/p3_basis_eval_holdout/`(`MANIFEST.sha256` 포함)에 만듭니다. 판정 기준(12/1 A·B 합의): 문장 1개 → `BasisType` 7종 중 1개("분류 불가" 없음), 체결·확정·고시 완료·기집행 = FACT, 예정·전망·목표·가정 = ASSUMPTION, 세부 유형은 문장이 기대는 전제 기준으로 `docs/research/04` §2.1 정의를 따릅니다.
   - 구현자는 자기 기능의 확인 세트 내용을 열지 않고 해시만 확인합니다. 확인 세트는 사전 고정 후 1회만 실행합니다.
   - F5는 담당 B도 `masking.py`·`labeling.py`를 구현하므로 F5 확인 세트(B 제작)는 완전 미열람이 아닙니다. 담당 B는 확인 세트를 해시 고정 후 수정하지 않고, 확인 세트 문장을 프롬프트·Few-shot에 쓰지 않습니다.
   - 라벨링 프롬프트·Few-shot의 SHA-256을 확인 세트 실행 전에 실행 기록에 남기며, 결과를 본 뒤 고치면 새 실행으로 구분합니다.
   - F5 확인 세트 1회 실행은 `labeling.py` 구현자가 아니라 담당 A가 합니다.
   - 결과 기록에 "확인 세트 제작자와 라벨링 구현자가 같음"을 한계로 적습니다.
5. **테스트 폴더:** `tests/reconcile/`·`tests/audit/`·`tests/qna/`·`tests/plan_review/` 하위 폴더에는 `__init__.py` 없이 파일명 접두사를 붙입니다(`test_reconcile_*.py`, `test_audit_*.py`, `test_qna_*.py`, `test_plan_review_*.py`). 같은 파일명이 생기면 pytest 수집이 충돌하기 때문입니다. 신규 파일부터 적용하고, 기존 `tests/test_*.py` 이동은 별도로 합니다.

---

## 5. 설계 참고 리서치 (On-Demand — 필요 시 해당 1편만 부분 열람)

**충돌 시 우선순위: `AGENTS.md` · `contracts.py`(확정 계약) > `docs/research/*`(참고 설계).** 리서치 문서를 근거로 이미 확정된 계약·코드를 임의로 되돌리거나 변경하지 않습니다. 계약과 다른 내용을 제안하려면 코드를 바꾸지 말고, 근거 섹션과 함께 담당자에게 먼저 알립니다(`contracts.py`는 4장의 공동 합의 파일).

| 문서 | 경로 | 열람 시점 |
| --- | --- | --- |
| 01 | `docs/research/01_p1_report_tagging_clustering.md` | P1 태깅·클러스터링·전사/국소 판별·리포트 R(슬롯 바인딩·사후 검증)을 새로 설계하거나 크게 바꿀 때 |
| 02 | `docs/research/02_calendar_baseline_synthetic.md` | 비교 기준 제안 룰, 한국형 캘린더(명절 이동·영업일수), 일평균 보정, 합성 소명 데이터를 다룰 때 |
| 03 | `docs/research/03_p2_reconciliation_rag_audit.md` | P2 RAG 반복 감사 규칙, 소명 입력 템플릿, Golden 정답표(`TC-01`~`TC-12`)를 작업할 때 (금액 추출·마스킹·라벨링·역분개 게이트는 05 우선) |
| 04 | `docs/research/04_p3_plan_challenge_whatif.md` | P3 차년도 계획 적정성 검증, 챌린지 Red Flags, What-if 시뮬레이터를 작업할 때 |
| 05 | `docs/research/05_p2_amount_masking_reversal_gate.md` | P2 금액 추출·`DOC_nn:AMT_nn` 마스킹·LLM 구조 라벨링·1:1 검증(§0~§3, F5)이나 역분개 어휘 게이트(§4, F6)를 작업할 때 |
| 06 | `docs/research/06_4.6.6_qna_orchestration_verifier.md` | `4.6.6` 대화형 QnA 오케스트레이션, Chroma 권한·승인본 필터(`4.6.2` 포함), 수치 사후 검증기, 2계층 평가를 작업할 때 (`4.6.6` 메인) |
| 07 | `docs/research/07_4.6.6_qna_option_a_placeholder.md` | `4.6.6` Placeholder 치환·Fact-only fallback·`test_harness_has_teeth` 메타 테스트를 작업할 때 (06 보조) |
| 08 | `docs/research/08_4.6.6_qna_option_b_phaseguard.md` | `4.6.6` `PhaseGuard` 런타임 가드나 Evidence Ledger 검증 함정을 확인할 때 (06 보조) |

열람 규칙:
- 작업 범위가 위 표의 한 행과 직접 일치할 때만 해당 문서 **1편**을 엽니다. 먼저 파일 맨 위의 `핵심 결정 요약 & 목차(TOC)`(약 20줄)를 보고, 필요한 섹션만 표의 라인 범위로 부분 열람합니다(`offset`/`limit`). 통째로 읽지 않습니다.
- 단순 버그 수정·리팩터링·기존 테스트 수정에는 열람하지 않습니다.
- 토큰 폭증을 막기 위해 `AGENTS.md`·`CLAUDE.md`에 이 문서들을 `@` 가져오기(import)로 연결하지 않습니다. 경로는 위 표처럼 일반 텍스트로만 적습니다.
