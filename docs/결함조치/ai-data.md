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
- 발생 현상: P1 1차 실 API 모델 비교(탐색 세트 20건, 8조합, `mock_data/p1_eval/recorded_runs.json`)에서 합격 0/8. 정답이 `OTHER`·`needs_followup=True`인 문서 2건이 8조합 모두 `ENTERPRISE_COMMON` 클러스터에 들어가 가짜 공통 이슈가 됨(조합별 오탐 3~8건). 같은 실행에서 `gpt-4o` 4조합은 `normalized_cause`에 조직명 또는 숫자가 들어간 문서가 5건이었고(`diag_normalized_cause_leaks`), 당시 프롬프트는 연도·월을 제거 대상으로 적지 않았음. PR #355 본문은 원인을 두 가지로 적음: 근거 불충분(`OTHER`·`needs_followup=True`) 문서가 유사한 문구로 묶여 가짜 `ENTERPRISE_COMMON`이 됨, `gpt-4o`의 `normalized_cause`에 월(10월, 11월)·숫자가 섞여 임베딩 노이즈가 생김. 1차 기록에는 문서별 `normalized_cause` 원문이 없어 두 번째 원인은 기록 파일로 직접 확인하지 못함
- 대상: `ai-data/analysis/reason_tagger_cluster.py`(`cluster_reasons`, `TAGGING_SYSTEM_PROMPT`)
- 목적: 소명 사유를 임베딩으로 군집화해 여러 조직에 걸친 공통 이슈(`ENTERPRISE_COMMON`)와 국소 이슈(`LOCAL_ISSUE`)를 가름
- 원래 의도한 결과: 원인을 알 수 없거나 보완이 필요한 소명은 공통 이슈로 묶이지 않고 각자 국소 이슈·보완 대상으로 남음. `normalized_cause`는 날짜·숫자 없는 순수 원인 문장
- 해결방법 제안: 원인 미상·보완 필요 문서는 군집 근거가 될 원인이 없으므로 군집화 대상에서 빼고, 태깅 프롬프트에 연도·월 제거를 명시
- 실제 해결방법: 제안대로 반영. `primary_tag`가 `OTHER`이거나 `needs_followup=True`인 문서는 군집화·평균 중심화·임계값 계산에서 제외해 각각 단독 `LOCAL_ISSUE`로 두고(리포트 ③ `followup_doc_ids`에는 그대로 남음), `normalized_cause` 지시에 "연도·월(10월, 11월 등 날짜)"을 추가함. 같은 규칙을 `mock_data/p1_eval/README.md` 채점 정의에 1줄 추가하고 회귀 테스트 2건(OTHER 제외, `needs_followup` 제외)을 추가함
- 검증 결과: PR #355 본문 기준 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 229 passed(외부 API 호출 0회), `gitleaks` pre-push 훅 통과. 병합 뒤 기록: 2차 탐색(PR #367, `recorded_runs_v2.json`) 6조합과 안 C(PR #384, `recorded_runs_v2c.json`) 4결과 모두 위 2건이 `ENTERPRISE_COMMON`에 들어가지 않았고, 2차 `diag_normalized_cause_leaks`는 조합마다 1건. 2026-11-26 재실행: `origin/ai-analysis` `04eb199`에서 `env -u OPENAI_API_KEY .venv/bin/pytest ai-data/analysis/tests -q` 266 passed(위 회귀 테스트 2건 포함)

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
