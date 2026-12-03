# 분석 파트 진행 현황·결정 기록 (담당 A 작성 2026-11-24, 갱신 2026-12-01)

`README.md`·`AGENTS.md`에 없는 일정, 순서, 전달·대기 상태만 적습니다. 금액 규칙·기술 스택·브랜치 흐름은 두 문서와 같아서 중복해 쓰지 않습니다.

## 일정과 순서

고도화는 **12/4**까지 연장해 12/4에 통합하고, 12/5에 기능 추가를 멈춥니다(기획서 11/24 PM 결정, CELL-181). 앞 덩어리를 끝낸 뒤 다음으로 넘어갑니다.

**P1은 11/26(목)에 완료했습니다.** 전사 월간 리포트 `R` 1장이 끝까지 생성되고, 모델·임계값은 합성 확인 세트 합격(#391)으로 확정했습니다. 마감 잔업 PR인 #392(운영 태깅 임시 ID)와 #395(모델 기본값·문서)도 병합됐습니다.

**F8(연간 반복 원인 정리·내년 계획 제언, WBS `4.16.1`·`4.16.2`, Jira CELL-208)은 구현을 마쳤습니다.** 본 구현은 #423으로 병합됐고, 리뷰 반영은 #425에 담겨 있습니다. 11/30에는 P3 공용화를 위해 임계 상수·경고 분류 함수를 `plan_thresholds.py`로 분리(#518, 담당 B)했습니다. 공개 함수는 `annual_plan.generate_next_year_plan_advice` 하나이고, `4.6.6` 도구 래퍼가 이 함수를 진입점으로 씁니다.

**P2(소명 검증, WBS `4.6.7`, Jira CELL-207)는 11/30 기준 전면 완료했습니다 (`ai-analysis` 병합 완료).**
- 선행·코어: 계약 #414·#420, 금액 파서 #416·#448·공용 승격 `amount_parser.py` #451, 리서치·경계 규칙 #422, 공용 13개월 합성 소명 데이터 #424, `4.6.2` 승인 필터 #427, 공용 역분개 어휘 게이트 `gates.py` #428, 진행현황 #447.
- F5 금액 정합성: 확인 세트(담당 B 제작) #426, 마스킹·라벨링 #449(프롬프트 SHA `26dc7b59…`), 정산기·개발셋 #450, 진입점·채점기 #452 + 회수 시점 보완 #458 → 커밋 `8311d94` 기준 **1회 실행(소진) `17/18`**(호출 17회·추정 `$0.118673`, 결과 기록 #470).
- F6 반복 감사: 확인 세트(담당 A 제작) #445, `audit/` #446 + 공개 경계 정리 #484 → 사전 고정 커밋 `1c628b0b` 기준 **1회 실행(소진) `20/20`**(결과 JSON은 #446 본문).
- DoD 3 논리 결함 탐지: 11/30 A·B 합의로 LLM 독립 판정기(`gpt-4o-mini`) 전환 #474(구 규칙 #480 종료) → F5 연결 #490 → 블라인드 확인 세트 24건·채점기(담당 A 제작, B 미열람) #493 → 커밋 `13aac13` 기준 **1회 실행(소진) PASS**(`Micro-F1 0.9189 >= 0.90`, 논리 2종 `0.9032`, `21/24`, `error_count=0`, 35회·추정 `$0.079100`, 결과 기록 #501; 알려진 약점 `동어반복_단순재진술` 재현율 `0.7500` `DEF-H13`·`DEF-H21`).
- 통합 리포트 R': R' 빌더 #494 + 논리 결함 기본 연결 #503 병합 완료.

**`4.6.6` 대화형 QnA(Jira CELL-191)는 12/1 기준 `ai-analysis` `30714ff`까지 구현·평가·운영 진입 헬퍼를 완료했습니다.**
- 스키마·검증기·오케스트레이터 #440·#442·#443(B), 도구 래퍼·권한 필터 #486(A), Half-ULP 대조 #489(B), 28문항 평가 하네스·메타 테스트 #498(B), QnA↔실제 R' E2E 시나리오·테스트 #506(A), Tier-2 예산 예외 재전파 #514(A), live 1차 기록 #516(B), 도구 인자 오류 안내 #535(A), 하네스 진단·프롬프트 보강 #531(B, `run-6a`/`6b` 모두 **24/27**, 환각 0·조직 유출 0 마감, 개발 전용 `requirements-dev.txt` LangSmith opt-in 분리), 검증기 숫자 분할·`N개월` 자릿수 제한 #564(B), 운영 진입 헬퍼 `run_qna_request` #573(B, `30714ff`) 병합 완료. BE 응답 QnA 입력 변환은 **#588 Draft**(12/2 실행기 결정 대기)로 진행 중.

**P3(경영계획 검증 · What-if, WBS `4.16.3`, Jira CELL-192, 여유 범위)는 12/1 기준 1차 MVP + RF-10 lite 병합과 2차 근거 분류기·확인셋 검증을 마쳤습니다.**
- 11/29 A·B 3차 합의 확정: 담당 A 주도 `plan_review/` 신설, 외부 시계열 오픈소스(`statsmodels`·Prophet 등) 미채택 → `numpy` + `scipy.stats.t.ppf` 사용(`requirements.txt` 명시), OLS 내부(`baseline.py` 비공개 함수)만 `float` 허용·외부 천원 `StrictInt`/비율 `Decimal`, 1차 MVP는 100% Python(LLM 호출 0회), 타입은 `plan_review/schemas.py` 선고정(연동 확정 시 `contracts.py` 승격).
- 병합 완료: PR 1 Baseline #517(A) · 공용 임계 `plan_thresholds.py` #518(B) · PR 2 Red Flags 9종 #532(A) · PR 3 What-if + 합성 개발셋(`mock_data/p3_plan_review_dev/`) #536(A) (`plan_review` 162 / 전체 1,476 = 회귀 1,430 + 신규 46) · **RF-10 lite #570(A, `9e31b06`)**(부서 단위 `account_code=None`, `BasisType` 7종, LLM 0회, `plan_review` 174 / 전체 1,520, 최신 base 1,522).
- 12/1 합의(2차 근거 분류기 + 블라인드 확인셋): 자연어 근거 → `BasisType` 7종 분류 어댑터 `plan_review/basis_classifier.py` **#576 병합(`286525d`)**(A 구현, `gpt-4o-mini` Structured Output, 프롬프트 SHA `e7dcf35bbd90567e4288c8711287f6fe7b87f23695ddb1af4c6fdfe0d274c76e`, 이 파일 1개만 `llm_client` 허용·`openai` 직접 import 금지·실패 시 `MISSING_INPUT`·`LLMBudgetExceeded` 전파) + 블라인드 확인셋 `mock_data/p3_basis_eval_holdout/` **#574 병합(`e1142f3`)**(B 제작, 24문장, A 미열람, 문장 1:1 라벨, `FACT`/`ASSUMPTION` 경계 규칙) → 커밋 `286525d` 기준 담당 B **1회 실행(소진) PASS**(#577 병합 `2167279`, `FACT` 이진 `1.0000` 24/24 · 7종 `0.9583` 23/24 · `error_count=0`, 전체 1,552 passed).
- 동기화 현황: `main → ai-data` #511·#529·#540, `ai-data → ai-analysis` #515·#578, `ai-analysis → main` #580, `ai-analysis → ai-data` #581 병합 완료.

**11/29~12/1 A·B 주요 합의 기록:**

| 항목 | 합의 |
| --- | --- |
| F5 진입점 결함 인자 | `extra_defects: Sequence[str] = ()`, `doc_index: int = 1`. 진입점이 `MISSING_RECOVERY_MONTH` 규칙 결과와 합쳐 정산기 `detected_defects`로 넘긴다. 거절 사유(`unit_check_rejections`)·비율 참고(`percent_reference_items`)는 그대로 전달 |
| 부호-방향 충돌 | 진입점이 `SignDirectionConflictError`를 잡아 `items=()`, `NO_AMOUNT_MENTIONED`, `ReconciliationSummary.sign_direction_conflict=True`(기본값 필드, 담당 A 추가)로 반환. 보완 질문은 고정 문구 `[부호 확인]` 하나만 내고 `[금액 미기재]`는 내지 않는다. `e.reasons`에는 `DOC_nn:AMT_nn`이 있어 질문에 쓰지 않고 로그·디버그에만 쓴다. 충돌 사유는 `unit_check_rejections`에 넣지 않는다. 확인 세트 `expect_sign_direction_conflict`는 이 플래그로 채점한다 |
| 진입점 예외 | `LabelingProtocolError`·`LLMBudgetExceeded`는 잡지 않고 전파한다(Fail-Closed) |
| F5 확인 세트 1회 실행 | 담당 A, 진입점 PR 병합 후(병합 전 담당 B가 진입점 PR 확인). 기준 프롬프트 해시는 채점 스크립트 상수 `EXPECTED_LABELING_PROMPT_SHA256`으로 고정, 실행 직전 담당 B에게 알림 |
| R' 빌더 인자 | `vector_store.py`와 같은 이름·값: `include_unapproved: bool = False`, `unapproved_reason: UnapprovedReason = "NONE"`. 조직 권한은 `qna/tools.py`·`qna/auth_filter.py`가 R' 호출 전에 Fail-Closed로 확인하고 `org_ids` 인자는 두지 않는다 |
| DoD 3 논리 결함 판별 | 담당 B가 `reconcile/` 안 LLM 독립 판정기(`llm_client.py` Structured Output, `gpt-4o-mini`, 공백 입력 0회 단축)로 구현해 진입점 `extra_defects`로 넘긴다(11/30 A·B 합의로 기존 Python 규칙 모듈에서 전환). F1 소규모 합성 세트(동어반복·원인불명·회수시점 중심)는 교차 원칙대로 담당 A가 제작(`qna/tools.py` 뒤)해 결함 판정기 구현자인 담당 B가 열지 않는 확인 세트(`MANIFEST.sha256` 고정)로 둔다. 담당 B의 개발용 문장은 테스트 안에 따로 둔다. `AGENTS.md` 4장 4번 경로 추가는 담당 A가 F1 세트 PR에 함께 넣는다 |
| R' E2E (12/2~12/3) | 기존 확인 세트와 겹치지 않는 통합 시나리오 데이터는 담당 A가 `mock_data/`에 초안 제작 |
| 열람 사유 | `4.6.6`에서는 vector_store 직접 조회 도구에만 연결. F8 `annual_plan`은 승인본 전용 |

**담당 B 후속 진척 (11/28):** 공용 역분개 어휘 게이트 `gates.py`(#428), `4.6.6` `qna/` 경계·사후 검증기·오케스트레이터(#440·#442·#443) 병합 완료. P2 F6 `audit/` 패키지(`audit_explanation`, 임베딩 코사인 유사도 단일 방식, `UNVERIFIED_SEASONAL` 1차 제외) + 개발셋(`mock_data/p2_f6_eval/`) + 사전 고정 채점 스크립트(`eval_p2_f6_holdout.py`) 구현 완료.

| 순서 | 덩어리 | 내용 |
| --- | --- | --- |
| P1 (완료) | 전사 월간 요약 리포트 `R` | 상위 N개 갭과 비교 기준 제안, 조직×계정 기여도(건수·액수), 소명 `#tagging`과 타조직 공통 패턴 감지, 3단 레이아웃 조립 |
| P2 (완료) | 사업부 소명 검증 `R'` & RAG | 소명 금액 정합성(F5)·반복 감사(F6)·논리 결함 LLM 판정·통합 리포트 `R'` 및 확인 세트 3종(F5·F6·결함) 소진 완료 |
| `4.6.6` (완료) | 대화형 QnA | 권한·승인본 필터 도구 래퍼, Half-ULP 사후 검증, 28문항 평가 하네스(`run-6` 24/27 마감), 실제 R' 종단 E2E·운영 진입 헬퍼(#573) 병합 완료, BE 입력 변환(#588 Draft) 진행 중 |
| P3 (1차 MVP + RF-10 lite + 2차 근거 분류기 완료) | 경영계획 검증 + What-if | 경량 Baseline(#517)·Red Flags 9종(#532)·What-if(#536)·RF-10 lite(#570, `9e31b06`)·2차 근거 분류기 `basis_classifier.py`(#576, `286525d`) 병합 완료, 블라인드 확인셋(#574, `e1142f3`) 1회 실행 PASS(#577, 7종 23/24) |

## 추가로 확정한 원칙

- 리포트 탭과 챗봇 탭은 분리합니다. 리포트는 초안 생성 후 화면에서 수치만 고치고 내려받습니다.
- 소명에는 증빙 문서가 없고, 현업이 짧은 자연어로 씁니다.
- 구현·검증은 합성 시나리오 데이터로만 합니다. 검증 기준은 수치 환각 0%와 심어 둔 시나리오 탐지율입니다.
- LLM은 OpenAI로 통일합니다. 프로젝트에서 주는 키가 OpenAI 키라 벤더는 확정이고, 모델은 합성 확인 세트 합격(#391)으로 `gpt-4o` + `text-embedding-3-large`로 확정했습니다(임베딩 입력은 `cause_only`, 군집 거리 0.45). 실데이터 단계는 아래 미결의 보안 검토 뒤에 다시 정합니다.

## 전달·대기 상태

| 대상 | 전달한 내용 | 상태 |
| --- | --- | --- |
| PM | 로컬 모델 원칙(NFR-05·FR-M6-09·IF-04, WBS 6.1, 루트 `AGENTS.md` "LLM API 사용") 폐기 제안, 새 분석 트랙(P1·P2·P3)의 WBS 반영 요청 | 답변 받음(11/25·11/26 PM). 기획서 M6-7이 로컬 모델 폐기와 LLM 호출의 AI Gateway 경유 OpenAI를 확정함. WBS는 `4.6.4`(P1, CELL-189), `4.6.7` 소명 검증(P2, CELL-207), `4.16.1`·`4.16.2`(F8, 본 범위 복구, CELL-208), `4.16.3`(P3, 여유 범위, CELL-192)로 반영되고 Jira도 발급됨(CELL-207·208은 11/26 발급). 소명 검증은 `FR-M6-14`로 등록됨. 금액 표현은 Python 정규식이 추출하고 LLM은 구조 라벨링만 하는 설계는 `FR-M6-14`와 같은 방향으로 A1 정의서(#404·#406) F5에 기재함 |
| PM | AI Gateway 경유 범위 확인: WBS `4.6.6`(`AI/Data2·3`, FE1, 11/30~12/4)이 실적 분석 질의의 AI Gateway 통합을 포함하는데, 기획서는 M6-7(261행)·265행에서 LLM 호출 전체를 Gateway 경유로 적은 반면 `FR-M6-09`는 호출 주체를 Agent로 적었고, Jira CELL-191(4.6.6) 본문에는 Gateway 언급이 없으며 4.6.6 근거도 `FR-M6-04·08`이라 분석 도구(F1~F6)의 LLM·임베딩 호출이 포함되는지 모호함. 현 Gateway(`ai-a2a`의 `cellsure_ax/gateway.py`)는 `/v1/chat/completions` 한 경로뿐이라 임베딩 경로가 없고, 모델은 별칭 `ax-default`(기본 `gpt-5.4-mini`)만 허용해 확정 모델(`gpt-4o`·`text-embedding-3-large`)이 이 경로로 나갈 수 없음. 답이 나올 때까지 `llm_client.py` 직접 호출 유지를 제안 | 2026-11-26 담당 A가 PM에게 Slack으로 전달함(A1 정의서 5장 확인 요청 4번에도 기재, #406·#410). 같은 메시지에 WBS v4 162행과 WBS 세부 `4.16.1`·`4.16.2`의 "새 Jira 발급 예정"이 CELL-208 발급으로 낡았다는 갱신 요청도 포함함. 답변 요청 기한은 11/27(금)이고, 4.6.6이 11/30(월)에 시작하므로 그 전에 필요함. 답변 대기. 포함으로 답이 오면 Gateway 쪽 임베딩 경로·별칭 추가가 필요하고, 그때 A2A 쪽과 협의가 필요한지 정함 |
| Infra | `.env.example`을 저장소에 두는 요청, 키 등급(Q-O3) 확인 | 답변 대기. `.env.example`은 이미 이 폴더에 있음 |
| 담당 B | `4.6.6`(`CELL-191`) PR 1(스키마 + 사후 검증기) 착수 전 경계 3건에 대한 답신: 경계 타입은 `qna/` 안 공동 파일 `qna/schemas.py`(최종 응답 타입은 BE·FE가 쓰기로 정해질 때 `contracts.py`로 승격), `BoundSlot`은 확장하지 않고 감싸 쓰며 QnA 전용 자리표시자를 새로 정함, 인용 발췌는 서버가 그 턴의 `EvidenceStore` 원문에서 바인딩(권한·승인본 필터를 통과한 결과만 등록하고 없는 `doc_id`는 `CITATION_GAP`, LLM은 `sentence_idx`만 선택, `doc_id`는 요청별 `REF-nn` 별칭, `UNBOUND_NUMERAL`은 LLM 본문에만 적용하고 `[미승인]`·`[반려]` 라벨 강제). 이 분석 파트 `AGENTS.md` 4장에 `qna/` 항목 추가를 요청했고, 담당 A는 수치 파서 공용화를 정해 B의 PR 2 전에 알리기로 함 | 2026-11-27 담당 A가 B에게 전달함. 이후 PR 1·2·후속(#440·#442·#443) 병합으로 `qna/schemas.py` 경계, 마스킹 본문(`MaskedEvidenceItem`), 요청 단위 `REF-nn` 발급이 확정됐고 `AGENTS.md` 4장의 `qna/` 분담도 #440에 반영됨. 남은 약속은 담당 A가 수치 파서 공용 모듈 위치를 정해 담당 B의 PR 3(Half-ULP) 전에 알리는 것 |

## 미결

- F6 임계값 0.62는 다른 사건 쌍 근거가 2쌍뿐이라 실데이터 전 재점검이 필요함.
- 실데이터 전환 전 보안 검토: ③ 정성 요약 입력의 `title`·`common_cause` 안 숫자 유출률(확인 세트 기준 1/20)을 재측정하고 입력 단계 차단 여부를 정함. `org_names`를 그대로 전달하는 설계의 유지·가명화 여부도 다시 정함. 기획서 M6-8에도 같은 두 가지(조직명 가명화, 자유 텍스트 숫자 필터)가 실데이터 전환 전 검토 대상으로 적혀 있음.
- AI Gateway 경유 범위·시점: WBS `4.6.6`(11/30~12/4)이 Gateway 통합을 포함하므로 위 PM 확인(11/26 Slack 전달, 11/27 금 답변 요청)의 답이 11/30 전에 필요함. 답이 나올 때까지 `llm_client.py` 직접 호출을 유지함. 분석 도구 호출도 포함한다는 답이면 임베딩 경로·모델 별칭 추가(Gateway 쪽)와 `OPENAI_BASE_URL` 지원(`llm_client.py`)이 4.6.6 안에 들어가야 하고, 포함하지 않는다는 답이면 직접 호출을 유지함.
- Jira: P1은 CELL-189(4.6.4 A2 실적(갭) 분석)에 연결됨. P2는 CELL-207(4.6.7 소명 검증), F8은 CELL-208(4.16.1·4.16.2)로 11/26 발급됨. P2 브랜치는 `feat/CELL-207-analysis-p2-작업명`(예: `feat/CELL-207-analysis-p2-reconcile`)으로 시작하고, 번호 없는 `feat/analysis-p2-...`는 쓰지 않음.
- F8 승인 상태: `4.6.2`로 `vector_store.py`가 `approval_status`를 저장해, Chroma 소명도 저장된 상태가 반영되고 기본 조회에는 승인본만 포함됨. 다만 F8의 `include_unapproved=True`는 Chroma 조회에 열람 사유를 넘기지 않아 Chroma에 저장된 미승인·반려 소명은 열리지 않음(`explanations`로 직접 넘긴 소명에는 상태가 반영됨). 11/29 A·B 합의로 이번 `4.6.6`에서는 F8에 열람 사유를 연결하지 않고 F8은 승인본 전용으로 둠. 기존 Chroma 영속 데이터(구 메타 9키)는 기본 조회에서 보이지 않으므로 재색인이 필요함. `4.6.6` 주의(#427 B 검토): 계약 기본값이 `APPROVED`라 상태를 명시하지 않은 원본은 승인본으로 저장되므로 적재 경로에서 상태를 명시해야 하고, 출처 각주(`citation`)에 소명 원문의 금액이 그대로 들어가므로 LLM 입력 전에 마스킹이 필요함.
- `contracts.py`: P2 확장 합의 안건 중 ① 근사 사용 플래그(`has_approximate_item`) ② 금액 항목 범위 최소·최대 ③ 항목 단위 변동 성격(`impact_nature`)은 #414·#420으로 병합됐음. ⑤ `ClaimedNature` 타입은 도입하지 않았고 F6 `audit/`는 `ImpactNature`를 씀. 필요해지면 다시 합의함. `llm_client.py` 기본값은 #395에서 확정 모델로 맞춤.
- 수치 파서 공용화(설계 문서 08 §3 "수치 파서 이중 구현" 함정, #447 담당 B 제안 반영·11/29 합의): **공용 범위 = 금액·비율 표현 → 숫자 변환**(`ai-data/analysis/amount_parser.py`: `extract_amounts`·`extract_percent_mentions`·`ExtractedAmount`·`ExtractedPercent`)으로 한정해 분석 폴더 최상위 공용 모듈로 옮기고(기존 `reconcile/amount_parser.py`는 호환용 재노출 유지), `AGENTS.md` 4장 3번 공용 모듈 목록에 추가함. 반면 마스킹·유출 검사 정규식 4곳(`annual_plan/advisor.py`의 `mask_numbers`, `qna/verifier.py`의 `METRIC_NUMERAL_RE`, `qna/orchestrator.py`의 `_MASKED_TOKEN_RE`, `report_r_builder.py`의 `RAW_NUMBER`)은 목적(재현율 우선·누락 0)이 금액 파서(정확성 우선)와 반대이므로 **통합 대상에서 제외하고 각자 유지**함. 담당 B의 `4.6.6` PR 3(Half-ULP)와 F5 `masking.py`는 `from amount_parser import ...`를 기본으로 쓴다(기존 `reconcile.amount_parser` 경로도 같은 객체를 재노출해 동작한다).
- `gates.py`(#428) 후속: F5·F6이 호출할 때 입력 길이 제한·공백 정규화(권장). `미지급`+비목명 변형 앵커 확장은 F6 확인 세트에 그 변형 문장이 없어 판단 근거가 되지 못했으므로 필요하면 담당 B의 개발셋(`mock_data/p2_f6_eval/`)에서 다룸.
- `4.6.6` QnA 통합·후속(#531·#573·#588 기록): `qna.catalog.build_qna_catalog` 대응표 주입과 운영 QnA 클라이언트 `max_tokens=4000`은 `#573`(`run_qna_request`)으로 반영 완료, 다중 조직 preflight(`not requested_org_ids and len(allowed_org_ids) > 1` → `CLARIFY`)는 BE가 권한 조직 전체를 보내므로 수정 불필요(12/2 통합 반영), BE 응답 QnA 입력 변환은 `#588`(Draft, 12/2 실행기 결정 대기)로 진행 중. 비차단 후속: `QNA-28`(미승인 조회 시 기준 버전 병행 조회 코드 강제 여부 A·B 협의), `QNA-18`(중복 호출 시 강제 답변 전환), `QNA-19`(되묻기 슬롯 정렬).
- P3 후속·운영 연동 제약(#536·#570·#574·#576·#577 기록):
  - **2차 백로그: `SNAP_BAU` 캘린더 보정** (`#536` 리뷰 기록 — Baseline에 캘린더 항이 없어 `SNAP_BAU` 후 2026 이동 월 RF-05 발생).
  - **RF-10 운영 연동은 PM 변경요청 필요:** 현재 개발문서·OpenAPI·양식에 근거 유형(`BasisType`) 및 근거 문장 필드가 없음.
  - `plan_review/basis_classifier.py`(#576 병합 `286525d`, 프롬프트 SHA `e7dcf35b…`)에 대한 블라인드 확인셋(`mock_data/p3_basis_eval_holdout/`, #574 병합) 1회 교차 검증은 담당 B 실행으로 **PASS 소진 완료**(#577 병합 `2167279`, `FACT` 이진 `1.0000` 24/24 · 7종 `0.9583` 23/24 · `error_count=0`).


## 12/2 통합 코드 대조

- 소명 검증의 별도 HTTP 진입점과 제외 사유별 건수가 `main`에 반영됐다(CELL-227, #664·680·681). API-GP-08의 실서버 및 UI-18 연결 검증은 남았다.

- BE 응답 변환(`qna/be_inputs.py`)과 AX 실행 브리지(`ai-data/a2a/cellsure_ax/qna_bridge.py`)가 `main`에 반영됐다. AX의 경영기획 일반 질의는 `AX_ANALYSIS_QNA`를 켜면 분석 QnA와 Gateway를 사용한다. 추적 배포 설정의 기본은 기존 ASK 경로다. 독립 분석 모듈의 기본 클라이언트와는 구분한다.
- 기본 답변은 승인 데이터에서 조회하고 소명은 키워드로 검색한다. 경영기획 AX 브리지는 검토 대기 버전과 제출 격자도 준비한다(#674·677). 분석 입력 어댑터는 소명 검증을 명시한 호출에서만 미승인 소명을 답변 범위에 포함하며, 현행 일반 ASK 브리지는 해당 옵션을 지정하지 않는다(#669·680). 각주는 텍스트로 반환한다. 벡터 검색·지정 버전 비교·정확한 원천 링크와 실서버 검증은 후속이다(FR-M6-02~04·06·07, WBS 4.6.6).

## 12/3 통합·시연 준비 기록

- 통합: QnA 출처 보강·운영 모델 비교 기록 #715(`ai-analysis`)가 `ai-data → main` #730으로 `main`에 들어갔고, `ai-data → ai-analysis` #736·`ai-data → ai-a2a` #737로 동기화했다. 이후 분석 트랙 변경 #725·#746·#759는 `ai-analysis → ai-data` #767로 통합했다(`main` 통합은 다음 단계).
- P1 확인 세트 v2: 세트와 1회 실행 고정을 #725로 넣고, 담당 A가 사전 고정 조합(`gpt-5.4-mini` + `text-embedding-3-large`, 거리 임계 0.45)으로 1회 실행(소진)한 결과를 #746에 기록했다. 실행 커밋 `d8ab998` 기준 공통 F1 `1.00`·오탐 0·오병합 0으로 합격했고, 같은 태깅을 태그만으로 묶으면 공통 F1 `0.63`·오탐 7건이었다.
- F8 승인 소명 판본 조회 수정(#759): BE는 소명 판본(`review_reasons`)을 검토 요청(SUBMIT) 때만 저장하는데, F8은 마지막 승인(APPROVE) 사건의 판본을 찾아 실제 BE 데이터에서 승인 소명을 0건 읽었다. 마지막 APPROVE 직전의 마지막 SUBMIT 판본을 읽도록 고쳤다.
- Gateway 임베딩: `/v1/embeddings` 추가(#749, `ai-a2a`) → `ai-a2a → ai-data` #750 → `ai-data → main` #752 → 소명 검증(`explanation-audit`) 임베딩 켜기와 `text-embedding-3-large` 단가 추가(#753, Infra)로 이어졌다. F6 좀비 이연(`ZOMBIE_TIMING`)·만성 일회성(`CHRONIC_ONE_OFF`)은 임베딩을 켜면 계산되지만, FE 배지 목록(`design-fe/src/screens/insights/auditModel.ts`의 `DEFECTS`)에 두 코드가 없어 시연에서는 제외한다(12/3 결정).
- #768(Draft, 진행 중): 월간 변동 원인 전용 프롬프트에 소명에 적힌 상위 사업 사건으로 원인구를 시작하라는 지시를 붙였다. 끄는 스위치는 `CELLSURE_MONTHLY_CAUSE_EVENT_HINT=off`이고, 모델 비교 평가(`eval_model_compare.run_model`)는 지시를 끈다. 실제 LLM 군집 결과는 담당 A의 5회 실행 판정 대기다.
- 시연 범위(12/3 결정): 6단계는 2026-10 회차만 보여 주고, F8 반복 원인 제언은 시연 데이터에 반복 원인이 0건이라 시연에서 제외한다.
