# P1 평가셋 (합성 소명 20건 + 정답표)

태깅·클러스터링·공통 이슈 판별(담당 B)과 모델 비교 시험(`small`/`large`, `4o-mini`/`4o`)에 쓰는 **합성 데이터**입니다. 현업 원본이 아니고, 만든 값은 모두 가상입니다. 2026-10 한 달, 5개 조직, 소명 20건입니다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `monthly_pnl.json` | 소명이 달린 20개 셀의 월별 손익(`MonthlyPnl`). 소명 1건당 셀 1개이고, 소명의 `gap_amount`는 이 셀의 갭과 같다 |
| `explanations.json` | 소명 20건(`ExplanationDoc`). `tags`는 현업이 쓴 자유 해시태그이며 정답이 아니다 |
| `expected.json` | 소명별 정답표 20줄 |
| `expected_groups.json` | 정답 그룹 3개(G1~G3)와 데이터에서 계산한 수치(조직 수·합계·최대 조직 비중) |

읽는 법: `LocalJsonSource("ai-data/analysis/mock_data/p1_eval")`로 `monthly_pnl()`과 `explanations()`를 읽는다. 정답표는 일반 JSON이다.

## 정답표 필드 (`expected.json`)

- `doc_id`, `expected_primary_tag`, `expected_impact_nature`, `expected_needs_followup`, `expected_cluster_group`(단독이면 `null`), `expected_scope`.
- `scenario`: 시나리오 이름(아래 표). 시나리오별로 지표를 나눠 볼 때 쓴다.
- 태그·지속성은 **열거형 이름**이다(`ReasonTag["PROMOTION_MKT"]`, `ImpactNature["TIMING"]`). 표시 값(`#마케팅_프로모션` 등)이 아니다.
- `expected_scope`는 `ClusterScope` 값이다. 그룹에 묶이지 않는 소명은 `LOCAL_ISSUE`다.

## 시나리오

| 시나리오 | 건수 | 구성 | 기대 결과 |
| --- | :---: | --- | --- |
| 공통_통과 | 6 | G1 추석 프로모션(마케팅·영업·운영), G2 IT·클라우드 단가 상승(개발·운영·영업, 표현이 서로 다름) | 각각 한 그룹으로 묶이고 `ENTERPRISE_COMMON` |
| 경계_차단 | 2 | G3 위탁 물량 증가로 수수료 상승(영업 78%, 운영 22%) | 같은 그룹으로 묶이되 한 조직 비중 > 75%라 `LOCAL_ISSUE` |
| 함정쌍 | 4 | 인건비 2건(신규 채용 vs 성과급), 일반경비 2건(공공요금 vs 출장비) | 같은 태그지만 원인이 달라 묶이면 안 됨 |
| 근거불충분 | 2 | "확인 중입니다." / "실적 부진입니다." | `OTHER` + `UNKNOWN` + `needs_followup=True` |
| 동일조직_다른원인 | 4 | 경영지원본부 4건(채용 지연, ERP 유지보수, 사무실 이전, 소송 합의금) | 같은 조직이어도 묶이면 안 됨 |
| 단독_국소 | 2 | 납품 이연(영업), 신규 요금제 가입자(마케팅) | 각각 단독 `LOCAL_ISSUE` |

그룹 수치(천원): G1 합계 750,000·최대 조직 비중 0.6667, G2 합계 500,000·0.6000, G3 합계 500,000·0.7800.

## 채점 때 알아 둘 점

- **오탐이 가장 크다:** 정답 공통 이슈는 G1·G2뿐이다. G3(경계), 함정쌍, 같은 조직 4건이 `ENTERPRISE_COMMON`으로 나오면 오탐이다.
- **G1 태그 모호성:** 추석 프로모션 3건은 `PROMOTION_MKT`를 정답으로 했다. `SEASONAL_CALENDAR`나 `TIMING_DEFER`가 주 태그로 나왔을 때 틀림으로 볼지는 채점 쪽에서 정한다(보조 태그로 허용할 수도 있다).
- **G2와 ERP:** 경영지원본부의 ERP 유지보수도 `IT_INFRA_COST`이지만 원인이 달라(연간 계약 갱신 vs 이용 단가 인상) G2에 들어가면 안 된다.
- **한계:** 한 달 분량이라 전년 동월·전분기 비교는 할 수 없고, 3단 손익 합계는 의미가 없다(소명이 달린 셀만 있음).

## 바꿀 때

정답이나 금액을 바꾸면 `expected.json`, `expected_groups.json`, `tests/test_eval_set.py`를 함께 맞춘다. 시험이 소명 금액과 셀 갭, 소명 글의 억원 표기, 그룹 수치를 다시 계산해 대조한다.
