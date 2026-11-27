# 결함 조치 기록 — ai-data

작성 규칙과 양식은 [README](README.md)를 따릅니다. 새 기록은 이 파일 맨 아래에 이어 붙입니다.

## 2026-11-11 · AI/Data · 임계 프로필만 원 단위로 바뀌어 갭 탐지율 0%
- 관련 ID: CELL-85, PR #25, 커밋 91576be (소급 기록, 출처: PR #25, 커밋 91576be)
- 발생 현상: 양식·합성 샘플·정답표는 천원 기준인데 임계 프로필만 원 단위로 바뀌어 판정이 조용히 틀어지고 탐지율이 0%가 됨(11/11)
- 대상: `ai-data/answer_key_columns.py`, `generate_synthetic_opex.py`, `profile_loader.py`, `threshold_profile.json`
- 목적: 정답표와 임계로 갭 탐지를 평가
- 원래 의도한 결과: 모든 값과 임계가 같은 단위(천원)로 비교됨
- 해결방법 제안: 정규값 기준 단위를 천원으로 확정(11/11 재합의)하고 환산 지점을 없앰
- 실제 해결방법: 11/11 정답표의 원 단위 열과 환산 코드 제거(I-1 32 → 28열, I-2 22 → 19열), `threshold_profile.json`은 20000 / `KRW_THOUSAND`로 복구. 11/12 임계 로더가 `KRW_THOUSAND` 외 단위를 받으면 즉시 중단하도록 바꿔 재발 방지
- 검증 결과: `python3 -m unittest discover -s ai-data/tests` 22개(11/11)·28개(11/12) 통과. 다시 만든 정답표로 v1·v2 `verify` 불일치 0건, 기존 열 값 동일

## 2026-11-25 · AI/Data · OTHER·보완필요 문서가 묶여 가짜 공통 이슈 발생
- 관련 ID: CELL-189, PR #355, 커밋 63a260c (소급 기록, 출처: PR #355, 커밋 63a260c)
- 발생 현상: P1 1차 실 API 모델 비교(탐색 세트 20건, 8조합, `mock_data/p1_eval/recorded_runs.json`)에서 8조합 모두 합격 0, 조합별 오탐 3~8건. PR #355 본문이 원인으로 `OTHER`·`needs_followup` 문서의 군집 혼입을 지목함. 같은 실행에서 `gpt-4o` 4조합은 `normalized_cause`에 조직명 또는 숫자가 들어간 문서가 5건이었고(`diag_normalized_cause_leaks`), 당시 프롬프트는 연도·월을 제거 대상으로 적지 않았음. PR #355 본문은 원인을 두 가지로 적음: 근거 불충분(`OTHER`·`needs_followup=True`) 문서가 유사한 문구로 묶여 가짜 `ENTERPRISE_COMMON`이 됨, `gpt-4o`의 `normalized_cause`에 월(10월, 11월)·숫자가 섞여 임베딩 노이즈가 생김. 1차 기록에는 문서별 `normalized_cause` 원문이 없어 두 번째 원인은 기록 파일로 직접 확인하지 못함
- 대상: `ai-data/analysis/reason_tagger_cluster.py`(`cluster_reasons`, `TAGGING_SYSTEM_PROMPT`)
- 목적: 소명 사유를 임베딩으로 군집화해 여러 조직에 걸친 공통 이슈(`ENTERPRISE_COMMON`)와 국소 이슈(`LOCAL_ISSUE`)를 가름
- 원래 의도한 결과: 원인을 알 수 없거나 보완이 필요한 소명은 공통 이슈로 묶이지 않고 각자 국소 이슈·보완 대상으로 남음. `normalized_cause`는 날짜·숫자 없는 순수 원인 문장
- 해결방법 제안: 원인 미상·보완 필요 문서는 군집 근거가 될 원인이 없으므로 군집화 대상에서 빼고, 태깅 프롬프트에 연도·월 제거를 명시
- 실제 해결방법: 제안대로 반영. `primary_tag`가 `OTHER`이거나 `needs_followup=True`인 문서는 군집화·평균 중심화·임계값 계산에서 제외해 각각 단독 `LOCAL_ISSUE`로 두고(리포트 ③ `followup_doc_ids`에는 그대로 남음), `normalized_cause` 지시에 "연도·월(10월, 11월 등 날짜)"을 추가함. 같은 규칙을 `mock_data/p1_eval/README.md` 채점 정의에 1줄 추가하고 회귀 테스트 2건(OTHER 제외, `needs_followup` 제외)을 추가함
- 검증 결과: PR #355 본문 기준 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 229 passed(외부 API 호출 0회), `gitleaks` pre-push 훅 통과. 병합 뒤 기록: 2차 탐색(PR #367, `recorded_runs_v2.json`) `diag_normalized_cause_leaks`는 조합마다 1건. 2026-11-26 재실행: `origin/ai-analysis` `04eb199`에서 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 266 passed(위 회귀 테스트 2건 포함)

## 2026-11-26 · AI/Data · 안 C 태깅 캐시 검증이 예측 라벨 형식을 잘못 비교
- 관련 ID: CELL-189, PR #384, 커밋 6143b43 (소급 기록, 출처: PR #384, 커밋 6143b43). 양성 대조 테스트는 후속 PR #385, 커밋 dea4ed3 (소급 기록, 출처: PR #385, 커밋 dea4ed3)
- 발생 현상: `verify_v2c_tagging_cache`가 `recorded_runs_v2.json`의 문서별 예측 라벨(Enum `.name`으로 저장, 예: `TIMING_DEFER`)을 캐시 태깅의 `.value`(한글 값, 예: `ImpactNature.TIMING`은 `시점차_이연`)와 비교해, 같은 태깅이어도 "문서별 예측 라벨과 일치하지 않습니다"로 어긋남. 실 API 호출 전에 발견함. `run_v2c_execute`는 이 검증을 임베딩 호출보다 먼저 실행하므로 불일치 상태에서는 API 호출 전에 중단되는 구조임
- 대상: `ai-data/analysis/eval_p1_models.py`(`verify_v2c_tagging_cache`), `ai-data/analysis/tests/test_eval_p1_models.py`
- 목적: 안 C가 2차 태깅 결과(로컬 캐시)를 재사용할 때, 캐시가 2차 기록과 같은 태깅인지 확인해 다른 태깅으로 평가하는 것을 막음
- 원래 의도한 결과: 2차 기록과 같은 캐시는 통과하고, 변조되거나 다른 캐시는 거부됨
- 해결방법 제안: 비교 형식을 기록 파일의 저장 형식(`.name`)에 맞춤
- 실제 해결방법: 비교 쪽 `primary_tag`·`impact_nature`를 `.value`에서 `.name`으로 바꾸고, 거부 테스트의 변조 예측도 `.name` 형식으로 맞춤(#384). 거부 테스트만 있어 정상 캐시가 통과하는지는 검사하지 못했으므로, #385에서 `.name` 형식의 정상 기록이 통과하는 양성 대조를 같은 테스트에 추가함(`.value`로 되돌리면 실패)
- 검증 결과: PR #384 본문 기준 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 261 passed(외부 API 호출 0회), `gitleaks` pre-push 훅 통과. 수정 후 캐시 SHA-256과 문서별 예측 라벨이 모두 일치함을 검증한 뒤 안 C를 실행했고, 실호출 2회(추정 비용 $0.000163)로 `recorded_runs_v2c.json`에 4결과를 남김. 2026-11-26 재실행: `origin/ai-analysis` `04eb199`에서 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 266 passed(양성 대조 포함)

## 2026-11-26 · AI/Data · 운영 태깅 프롬프트에 원본 doc_id로 계정 코드 노출
- 관련 ID: CELL-189, PR #392, 커밋 d5edf1e (소급 기록, 출처: PR #392, 커밋 d5edf1e)
- 발생 현상: 운영 `tag_explanations`가 원본 `doc_id`를 태깅 프롬프트에 그대로 넣음. 합성 평가셋의 `doc_id`에는 조직·계정 코드가 들어 있어, "계정 코드는 프롬프트에 넣지 않는다"는 원칙이 `doc_id` 경로로 우회됨. 임시 ID 치환은 평가 러너(`eval_p1_models.tag_with_temporary_ids`)에만 있었음
- 대상: `ai-data/analysis/reason_tagger_cluster.py`(`tag_explanations`), `ai-data/analysis/tests/test_reason_tagger_cluster.py`
- 목적: 소명을 배치로 태깅하되, 정답의 지름길이 되는 계정 코드와 금액·수치는 프롬프트에 넣지 않음
- 원래 의도한 결과: 운영 프롬프트에도 계정 코드가 어떤 경로로도 들어가지 않고, 평가에서 검증한 프롬프트와 운영 프롬프트가 같음
- 해결방법 제안: 평가 러너의 임시 ID 방식을 운영 함수로 옮김
- 실제 해결방법: 배치마다 원본 `doc_id`를 임시 ID(`DOC_01..NN`, 배치 간 전역 번호)로 치환해 보내고 응답을 원본 ID로 복원함. 응답 ID가 입력 임시 ID와 1:1로 맞지 않으면 거부함. 테스트 보강 3건(불일치 거부 케이스 `("a","b")` 추가, 프롬프트 미노출 검사에 원본 `doc_id` 미포함 단정 추가, 복원된 `doc_id` 순서 단정 추가)
- 검증 결과: 변경 후 운영 프롬프트가 평가 러너가 실호출한 프롬프트와 바이트 동일하고, 변경 전 운영 프롬프트는 원본 `doc_id`를 포함했다. PR #392 본문의 "변경 전/후 태깅 프롬프트가 바이트 단위로 동일"은 정확하지 않아 이 문장으로 바로잡음. PR #392 본문 기준 `env -u OPENAI_API_KEY pytest ai-data/analysis -q` 265 passed(기준 `1a87136`은 264, #395와 함께 적용 시 266), 실 API 호출 0회. 2026-11-26 재실행: 실 API 없이 가짜 클라이언트로 프롬프트만 캡처해 탐색·확인 세트(각 20건, 2배치)에서 대조함. 변경 후 운영 프롬프트(시스템+사용자)는 #391 시점 러너 경로(변경 전 함수 + 임시 ID 문서)와 바이트 동일했고, 변경 전 운영 프롬프트에는 원본 `doc_id` 20건이 모두 들어 있었으며, 변경 후에는 0건. `TAGGING_SYSTEM_PROMPT` 해시는 `recorded_runs_v2d.json` 사전 고정 값과 같음. `origin/ai-analysis` `04eb199`에서 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 266 passed

## 2026-11-26 · AI/Data · F8이 소명 원문 숫자를 LLM에 그대로 전달
- 관련 ID: CELL-208, PR #423(결함 유입, 커밋 b5768ae), PR #425
- 발생 현상: F8 정성 제언 생성 시 Chroma에서 읽은 소명 원문(예: "…5억 증가했습니다")이 `cause_summaries`와 각주 요약(`allowed_citations[].summary`)에 그대로 들어가 LLM 입력으로 전달됨. "LLM에 숫자·금액 미전달"이라는 설계·PR #423 본문과 달랐고, 숫자 유출 검사 실패 → 재시도 → 안전 템플릿 폴백으로 이어질 수 있었음. 실 API 호출 전 셀프 리뷰에서 발견함
- 대상: `ai-data/analysis/annual_plan/advisor.py`(LLM 입력 생성 `_advice_payload`), `ai-data/analysis/tests/test_annual_plan_advisor.py`
- 목적: 정성 제언 생성에 숫자·금액을 일절 보내지 않음
- 원래 의도한 결과: LLM 입력에 금액·비율·월 표현이 없음
- 해결방법 제안: 모든 경로가 지나는 입력 생성 한 곳에서 숫자를 가림
- 실제 해결방법: `mask_numbers`로 `cause_summaries`와 각주 요약의 금액·비율·월 표현을 `[수치]`로 바꿈. 각주 원문 표시(리포트 5절)는 Python이 그대로 렌더링함. 숫자 가림 단위 테스트 1건과 Chroma 원문 금액이 LLM 입력에서 가려지는지 확인하는 테스트 1건 추가
- 검증 결과: PR #425 기준 `env -u OPENAI_API_KEY .venv/bin/python -m pytest ai-data/analysis/tests -q` 406 passed(외부 API 호출 0회). 담당 A 리뷰에서 #425 수정을 하나씩 되돌린 변이 6건을 테스트가 모두 잡음을 확인함

## 2026-11-26 · AI/Data · 승인 상태가 없는 Chroma 소명이 승인본으로 간주됨
- 관련 ID: CELL-208, PR #423(결함 유입, 커밋 b5768ae), PR #425
- 발생 현상: `vector_store.py` 메타데이터에는 아직 `approval_status`가 없는데(`4.6.2` 전), F8의 Chroma 조회가 값이 없으면 `APPROVED`로 간주해 미승인·반려 소명이 기본 조회(승인본 전용)를 통과할 수 있었음
- 대상: `ai-data/analysis/annual_plan/advisor.py`(`_load_from_vector_store`), `ai-data/analysis/annual_plan/report.py`(각주 렌더링), `ai-data/analysis/tests/test_annual_plan_advisor.py`
- 목적: 승인본만 기본으로 집계하고, 미승인·반려는 `include_unapproved=True`일 때만 표시
- 원래 의도한 결과: 승인 상태를 알 수 없는 소명은 기본 조회에서 제외됨
- 해결방법 제안: 값이 없으면 미승인으로 보는 Fail-Closed
- 실제 해결방법: 기본값을 `UNAPPROVED`로 바꾸고, 포함 조회 시 각주에 `[미승인]`/`[반려]`를 표시함. Chroma 의미 군집 테스트에 "기본 조회 제외"와 `[미승인]` 표시 단정을 추가함
- 검증 결과: 위와 같음(PR #425 기준 406 passed, 외부 API 호출 0회)

## 2026-11-26 · AI/Data · 계절 진단이 12개월 롤링 창에서 서로 다른 회계연도를 섞어 계산
- 관련 ID: CELL-208, PR #423(결함 유입, 커밋 b5768ae), PR #425
- 발생 현상: `end_month=2026-10` 창(2025-11~2026-10)에서 연말 분기 쏠림의 4분기가 2025-11·2025-12·2026-10으로 섞이고, 1월 급감이 그보다 뒤인 2026-10을 포함한 평균과 비교됨. 12월 집중 집행도 같은 창의 다른 회계연도 월을 함께 평균함
- 대상: `ai-data/analysis/annual_plan/diagnostics.py`(`diagnose_account_bias`), `ai-data/analysis/tests/test_annual_plan_advisor.py`
- 목적: 연말 분기 쏠림·12월 집중 집행·1월 급감을 같은 회계연도 기준으로 진단
- 원래 의도한 결과: 한 회계연도 안의 값끼리만 비교됨
- 해결방법 제안: 창 안에 1~12월이 모두 있을 때만 쏠림·집중 집행을 계산하고, 1월 급감은 직전 회계연도 10~12월과 비교
- 실제 해결방법: 위 기준으로 변경. 직전 회계연도 10~12월은 창 밖이어도 그 계정의 전체 이력에서 찾고, 조건이 안 맞으면 `None`(판단 불가)으로 둠. 롤링 창에서 연도를 섞어 진단하지 않는지 확인하는 테스트 1건 추가, 기존 계절 진단 테스트는 회계연도 전체 창(2025-10~2026-12 데이터, `end_month=2026-12`)으로 변경
- 검증 결과: 위와 같음(PR #425 기준 406 passed). 회계연도 전체 창에서 Q4 비중 +9.1%p, 12월/1~11월 평균 1.86, 1월/직전 10~12월 평균 0.45를 손계산과 대조함

## 2026-11-25 · AI/Data · 사내 MCP 사용자 찾기가 BE /users 응답 모양을 잘못 읽음
- 관련 ID: CELL-180, API-AUTH-04, 커밋 c6abdb5 (소급 기록, 출처: 커밋 c6abdb5)
- 발생 현상: BE `/users`는 항목마다 `{user, memberships}`를 돌려주는데 `UserDirectory`가 평평한 사용자 목록으로 읽음. 그대로 쓰면 이메일 키가 하나도 만들어지지 않아 모든 사람이 '활성 사용자가 아님'으로 판정될 수 있었음. 시험의 가짜 BE도 같은 잘못된 모양이라 시험이 통과해 놓침
- 대상: `ai-data/a2a/cellsure_ax/intranet_auth.py`(`UserDirectory._refresh`), `ai-data/a2a/tests/test_intranet_mcp.py`(`FakeApi.get`)
- 목적: 사내 MCP가 요청자 이메일로 BE 사용자를 찾아 활성 여부를 확인
- 원래 의도한 결과: BE 실제 응답에서 활성 사용자가 이메일로 조회됨
- 해결방법 제안: 실제 응답 모양에 맞춰 항목의 `user`를 꺼내 읽고, 시험의 가짜도 실제 모양으로 바꿈
- 실제 해결방법: 제안대로 `[item["user"] for item in ...]`로 읽고, `FakeApi.get`이 `{"user": u, "memberships": []}`를 돌려주게 바꿈
- 검증 결과: 커밋 메시지·diff 기준 소급 기록이며 이번에 재실행하지 않음. a2a 의존성(`ai-data/a2a/requirements.txt`) 미설치 환경에서 `tests.test_gateway tests.test_intranet_mcp` 일부 모듈이 import 오류라 통과로 적지 않음

## 2026-11-25 · AI/Data · Gateway가 로컬 모델 없음 거절(503)을 클라이언트가 세 번 재시도
- 관련 ID: CELL-180, 커밋 60f6020 (소급 기록, 출처: 커밋 60f6020)
- 발생 현상: 실데이터 요청인데 로컬 모델이 설정되지 않으면 Gateway가 503으로 거절함. OpenAI 클라이언트가 5xx를 자동으로 두 번 더 보내 같은 거절을 세 번 받았고 호출 기록도 세 줄 남음
- 대상: `ai-data/a2a/cellsure_ax/gateway.py`(`Gateway._error`와 로컬 모델 없음 분기), `ai-data/a2a/tests/test_gateway.py`
- 목적: 실데이터는 로컬 모델로만 보내고, 없으면 거절
- 원래 의도한 결과: 설정이 바뀌기 전에는 결과가 같으므로 거절을 한 번만 받고 기록도 한 줄
- 해결방법 제안: 응답에 `x-should-retry: false` 헤더를 붙여 클라이언트 자동 재시도를 끔
- 실제 해결방법: `_error`에 `headers` 인자를 더하고 로컬 모델 없음 거절에만 `x-should-retry: false`를 붙임. 테스트에 헤더 단정 1건 추가
- 검증 결과: 커밋 메시지 기준 실제 클라이언트로 요청 수 3 → 1을 확인했다고 기록됨. 이번에 재실행하지 않음(a2a 의존성 미설치로 위 항목과 같은 이유)

## 2026-11-27 · PM · CELL-180 소급 기록(60f6020)의 대상 분기와 검증 보완
- 관련 ID: CELL-180, 커밋 60f6020, PR #383·#432 (정정 기록)
- 발생 현상: 11/27 #432로 추가한 60f6020 소급 기록이 "로컬 모델 없음 분기"를 대상으로 적었으나, #383(11/25 OpenAI 통일)에서 로컬 모델 경로가 없어져 지금 코드의 해당 분기는 "가명화 외부 허용이 꺼진 실데이터 거절(503 real_data_not_allowed)"이다. 검증 결과도 커밋 메시지를 옮긴 것이었다
- 대상: `ai-data/a2a/cellsure_ax/gateway.py`(`real_data_not_allowed`·`mask_incomplete` 거절), `ai-data/a2a/tests/test_gateway.py`
- 목적: 소급 기록이 현재 코드와 맞고, 검증 결과가 실제 실행에 근거하게 한다
- 원래 의도한 결과: 클라이언트가 같은 거절을 자동 재시도하지 않는다(`x-should-retry: false`)
- 해결방법 제안: 기존 기록은 두고 정정 기록을 덧붙이며, 현재 테스트를 다시 실행한다
- 실제 해결방법: 현재 `gateway.py`에서 두 거절 분기 모두 `x-should-retry: false`를 붙이는 것을 확인했다. 코드 변경 없음
- 검증 결과: 2026-11-27 `ai-data/a2a`에서 `python -m unittest tests.test_gateway` 6건 통과(헤더 단정 포함). 실제 OpenAI 클라이언트로 요청 수를 다시 세지는 않았다

## 2026-11-27 · AI/Data · 집계 보류 알림의 링크가 FE에 없는 주소(/cycles/{회차})를 가리킴
- 관련 ID: UI-16 계열 알림, 알림 MCP `AGGREGATE_HOLD`(16장), PingPong F2
- 발생 현상: 부서 Agent가 집계 보류를 부서 담당자에게 알릴 때 링크를 `/cycles/{회차}`로 보냈는데 `design-fe/src/app/App.tsx`에 이 라우트가 없어 "없는 화면입니다"가 뜸. 대신 `/aggregates`로 바꾸려 했으나 그 화면은 경영기획 전용(`PlanningOnly`)이라 받는 사람인 부서 담당자는 "볼 수 없는 화면입니다"를 보게 됨
- 대상: `ai-data/a2a/cellsure_ax/dept_agent.py`(`notify_hold`), `ai-data/a2a/tests/test_notify_mcp.py`
- 목적: 알림을 누른 부서 담당자가 할 일을 하는 화면에 도착
- 원래 의도한 결과: 부서가 열 수 있는 화면으로 연결
- 해결방법 제안: 받는 사람이 부서 담당자이므로 부서도 여는 제출 현황 `/submissions`로 보낸다
- 실제 해결방법: 링크를 상수 `HOLD_NOTICE_PATH = "/submissions"`로 두고 시험 단정을 같은 값으로 바꿈
- 검증 결과: 2026-11-27 `ai-data/a2a`에서 `python -m unittest tests.test_notify_mcp tests.test_notify_relay` 통과. 실제 FE 화면 열기는 하지 않았고 라우트·가드는 `App.tsx` 코드로만 확인

## 2026-11-27 · PM · PingPong 실행 워커와 Gateway 준비 상태
- 관련 ID: CELL-200, API-AX-10·11, API-NT-04, UI-16
- 발생 현상: 실행 큐를 소비할 모듈이 없었고 Gateway가 배포 프로브에 404를 반환했다.
- 대상: AX 실행 워커, 사내 알림 MCP, Gateway
- 목적: 실행 요청을 사용자 권한으로 처리하고 상태를 BE에 반환한다.
- 원래 의도한 결과: API 계약대로 요청이 소비되고 준비 상태가 확인된다.
- 해결방법 제안: 실행 전용 큐 API와 요청자 대리 조회를 분리하고 공통 프로브를 연결한다.
- 실제 해결방법: 실행 모듈을 추가하고 Gateway 공통 프로브를 사용한다. 알림 저장소와 폴백 변경을 통합했다.
- 검증 결과: AX 로컬 테스트 336건 통과.
