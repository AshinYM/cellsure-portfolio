# 분석 파트 진행 현황·결정 기록 (담당 A 작성 2026-11-24, 갱신 2026-11-29)

`README.md`·`AGENTS.md`에 없는 일정, 순서, 전달·대기 상태만 적습니다. 금액 규칙·기술 스택·브랜치 흐름은 두 문서와 같아서 중복해 쓰지 않습니다.

## 일정과 순서

고도화는 **12/4**까지 연장해 12/4에 통합하고, 12/5에 기능 추가를 멈춥니다(기획서 11/24 PM 결정, CELL-181). 앞 덩어리를 끝낸 뒤 다음으로 넘어갑니다.

**P1은 11/26(목)에 완료했습니다.** 전사 월간 리포트 `R` 1장이 끝까지 생성되고, 모델·임계값은 합성 확인 세트 합격(#391)으로 확정했습니다. 마감 잔업 PR인 #392(운영 태깅 임시 ID)와 #395(모델 기본값·문서)도 병합됐습니다. 다음은 P2이고, PM이 세부 WBS `4.6.7` 소명 검증(S5, 11/30~12/4, Jira CELL-207)으로 신설했습니다. `4.6.6` 질의·대화 통합보다 뒤 순위라 밀리면 후속입니다(A1 기능 모듈 정의서 5장).

**F8(연간 반복 원인 정리·내년 계획 제언, WBS `4.16.1`·`4.16.2`, Jira CELL-208)은 구현을 마쳤습니다.** 본 구현은 #423으로 병합됐고, 리뷰 반영(LLM 입력 숫자 가림, 승인 상태 Fail-Closed, 계절 진단 회계연도 기준, 파일·함수 크기 정리)은 #425에 담겨 있습니다. 공개 함수는 `annual_plan.generate_next_year_plan_advice` 하나이고, `4.6.6` 도구 래퍼가 이 함수를 진입점으로 씁니다.

**P2(소명 검증, WBS `4.6.7`, Jira CELL-207)는 11/29 기준 `ai-analysis` `451aa9d`까지 아래가 병합됐습니다.** 계약 #414·#420, 금액 파서 #416, 리서치·경계 규칙 #422, 공용 13개월 합성 소명 데이터 #424, `4.6.2` 승인 필터 #427, 공용 역분개 어휘 게이트 `gates.py` #428, F5 확인 세트(담당 B 제작) #426, F6 확인 세트(담당 A 제작) #445, F6 `audit/`(담당 B) #446, 진행현황 갱신 #447, F5 금액 파서 보강(공백 `'5억 원'`과 비율·`%p`·`bp` 보조 추출 `extract_percent_mentions`, 담당 A) #448, F5 금액 정산기 `reconcile/amount_reconciler.py`·개발 세트 `mock_data/p2_f5_eval/`(담당 A, 입력 계약 a~e 합의 반영) #450, 금액 파서 최상위 공용 모듈 승격 `amount_parser.py`(담당 A, `reconcile/amount_parser.py`는 재노출) #451, F5 금액 마스킹·구조 라벨링 `reconcile/masking.py`·`labeling.py`(담당 B, 라벨링 프롬프트 SHA-256 `26dc7b59ac6ca28e8b704b9e81919f7fe888cc62e81202e2e04f8e2bdb266077`) #449. F6 확인 세트는 사전 고정 커밋 `1c628b0b`로 1회 실행해 20/20이고(결과 JSON은 #446 본문) 소진됐습니다. `4.6.6`은 `qna/` 스키마·사후 검증기 #440, 오케스트레이터 #442, 후속 수정 #443이 병합됐습니다.

남은 것은 담당 A가 ① F5 진입점(`reconcile/__init__.py`의 `reconcile_explanation`) PR과 병합 후 F5 확인 세트 1회 실행 ② `4.6.6` 도구 래퍼(`qna/tools.py`·`qna/auth_filter.py`)와 계층 A 오프라인 테스트 ③ P3 `plan_review/`이고, 담당 B는 `report_r_prime_builder.py`, DoD 3 논리 결함 규칙 모듈, `4.6.6` PR 3(Half-ULP 검증)입니다.

**11/29 A·B 합의 (F5 진입점 PR 전):**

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
| P2 | 사업부 소명 검증 `R'` & RAG | 소명 금액 정합성(미소명 금액 탐지), 일시적 vs 구조적 구분, 소명·이슈 RAG와 QnA |
| P3 | 경영계획 검증 + 회고 | 과거 Baseline 대비 계획 적정성 체크리스트, 부서별 챌린지 질문, 계획값 What-if |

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
