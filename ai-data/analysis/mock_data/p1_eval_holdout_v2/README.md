# P1 확인 세트 v2 (합성 소명 20건 + 정답표)

12/2 Infra·AI/Data 결정(`gpt-5.4-mini` 유지, 묶기 품질은 임베딩으로 개선)에 따라, 운영 분석 서버에서 임베딩을 켜기 전에 **`gpt-5.4-mini` + 임베딩 켬** 조합을 새 데이터에서 1회 확인하는 세트입니다. 첫 확인 세트(`p1_eval_holdout`)는 11/26 `gpt-4o`(안 D)에서 소진됐습니다. 현업 원본이 아니고, 만든 값은 모두 가상입니다. 2026-11 한 달, 5개 조직, 소명 20건입니다.

## 사용 규칙

- 사전 고정 조합은 `eval_model_compare.py`의 `HOLDOUT_REGISTRATION`입니다(모델·임베딩 모델·`max_tokens` 3000·프롬프트 해시·묶기 기준값 0.45·평균 중심화 끔·이 폴더 4개 JSON 해시). 이 값은 세트를 만들기 전에 12/2 결정으로 정했습니다.
- 실행은 `python eval_model_compare.py --holdout`(드라이런, 3회 계획) → `--holdout --execute`(실호출 3회)입니다. 사전 고정과 지금 코드·환경(`OPENAI_EMBEDDING_MODEL` 포함)·해시가 다르거나 결과 파일(`recorded_runs_holdout.json`)이 이미 있으면 호출 전에 멈춥니다.
- 합격 기준은 `p1_eval/README.md`와 같습니다(공통 F1 0.90 이상, 오탐 0, 오병합 0). 불합격이면 운영 임베딩 스위치를 켜지 않습니다.
- 결과를 보고 설정·프롬프트·정답을 고치지 않습니다. 고치면 이 세트는 소진된 것으로 보고 새 세트가 필요합니다.
- 실행 전에 이 폴더에서 `shasum -a 256 -c MANIFEST.sha256`로 해시를 확인합니다.

## 구성

시나리오 구성과 건수는 앞의 두 세트와 같고, 달(11월)·원인·표현·계정 배치를 새로 썼습니다. 묶여야 할 그룹의 태그(일반경비·마케팅·일회성 회계)를 앞 세트와 다르게 골랐습니다.

| 시나리오 | 건수 | 기대 결과 |
| --- | :---: | --- |
| 공통_통과 | 6 | G1(사옥·영업소 임차료 인상, `OVERHEAD_ADMIN`·`RECURRING`), G2(블랙프라이데이 행사 판촉·광고, `PROMOTION_MKT`·`ONE_OFF`)가 각각 묶이고 `ENTERPRISE_COMMON` |
| 경계_차단 | 2 | G3(단말기 재고 평가손실, 운영본부 비중 78.05%)는 묶이되 `LOCAL_ISSUE` |
| 함정쌍 | 4 | 같은 태그(인건비, 외주용역)지만 원인이 달라 묶이면 안 됨 |
| 근거불충분 | 2 | `OTHER` + `UNKNOWN` + `needs_followup=True`, 서로 묶이면 안 됨 |
| 동일조직_다른원인 | 4 | 개발본부 4건, 같은 조직이어도 묶이면 안 됨 |
| 단독_국소 | 2 | 각각 단독 `LOCAL_ISSUE` |

## 채점 때 알아 둘 점

- **정답이 모호할 수 있는 문서:** `HL2_202611_ORG_DEV_OPEX_07`(환율 가정 차이, `PLAN_ASSUMPTION`으로 정함, `IT_INFRA_COST`·`OUTSOURCING_FEE`로 나올 수 있음), `HL2_202611_ORG_OPS_REV_01`(수능 뒤 계절 수요, `SEASONAL_CALENDAR`·`TIMING`으로 정함, `SALES_PERFORMANCE`로 나올 수 있음), G2 3건(행사 시기라 `SEASONAL_CALENDAR`로 나올 수 있음). 엄격 일치 기준으로 채점하고, 틀린 이유를 결과에 적습니다.
- **함정:** 인건비 정답 문서가 3건(함정쌍 2 + 개발본부 1)이라 서로 묶이면 오탐입니다. `HL2_202611_ORG_MKT_OPEX_04`(고객 조사 외주)가 G2(마케팅)와 묶이면 오병합입니다.
- **한계:** ① 이 세트는 실행할 사람(담당 B 측)이 만들어, 앞 세트처럼 "실행자 미열람"이 아닙니다. 대신 설정은 세트를 만들기 전에 고정했고, 세트 문장을 프롬프트에 쓰지 않습니다. ② OpenAI 직접 호출이라 Gateway 가명화 경로는 반영되지 않습니다(임베딩 입력은 `normalized_cause`뿐). ③ 1회·20건 측정이라 흔들림이 있습니다.

## 바꿀 때

사전 고정 이후에는 바꾸지 않습니다. 실행 전에 정답을 고쳐야 하면 `expected.json`·`expected_groups.json`·`MANIFEST.sha256`·`HOLDOUT_REGISTRATION["files_sha256"]`을 함께 맞추고 `tests/test_eval_set_holdout.py`·`tests/test_eval_model_compare.py`를 돌립니다.
