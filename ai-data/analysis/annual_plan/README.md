# 인사이트 차년도 계획 조회

FR-E4-01의 읽기 전용 통합 경로입니다. 팀 API 명세 반영과 운영 서비스 배치는 별도 검토 대상입니다.

브라우저는 `GET /api/v1/annual-insights?collection_cycle_id=<회차 ID>`를 호출합니다. BE가 경영기획 권한을 확인하고 같은 호스트의 분석 프로세스로 요청을 전달합니다. 분석 프로세스는 같은 사용자 권한으로 기존 회차·집계·갭·소명·판단 이력·원장·격자 API를 읽습니다.

| 응답 | 출처 |
| --- | --- |
| `start_month`, `end_month`, `plan_year` | 요청 회차의 실적 종료월, 최근 12개월 시작월, 다음 계획 연도 |
| `analysis` | F8 반복 소명·출처·계획 반영 제안과 검산 결과. 승인 이력에 연결된 소명 원문을 사용하며 원문이 같은 항목을 묶습니다. |
| `accounts[].history` | 현재 적용된 조직·계정의 승인 집계에서 실적 종료월까지의 월별 `ACTUAL`과 `PLAN`. 원장에 값이 없는 월은 `null`입니다. |
| `accounts[].submitted`, `submitted_versions` | 차년도 원장에서 승인 사건 또는 검토 제출 사건이 가리키는 파싱 실행의 월별 계획과 버전 상태 |
| `accounts[].baseline`, `baseline_status` | F9 참고 기준선과 범위. 제출 계획 12개월과 직전 12월까지 6개월 이상의 연속 확정 실적이 필요합니다. 입력이 부족하면 기준선은 `null`이고 사유를 반환합니다. |
| `excluded_accounts` | 매출·비용으로 매핑하지 못해 F8·F9에서 뺀 계정과 사유(`SHEET_UNMAPPED`). BE 응답에 매출·비용 유형 값이 없어 첨부1 양식의 데이터 시트 이름(`OpEx_세부_IFRS15後`→OPEX, `매출_세부_IFRS15後`→REVENUE)과 정확히 같을 때만 매핑합니다. 여기 든 계정은 `accounts`에도 넣지 않습니다(차년도 계획에만 있는 매핑된 새 계정은 남김). |

분석 내부 금액은 천원 정수로 계산하고 API 응답에서는 공통 규칙에 맞춰 십진 문자열로 전송합니다. 없는 회차는 404, 접근 권한이 없는 계정은 403, 분석 서비스 연결 또는 집계 검산 실패는 503입니다. 합성 예시는 화면의 별도 보기로 제공합니다.

## 로컬 실행

저장소 루트에서 Python 3.11 환경에 분석·A2A의 기존 의존성을 설치합니다.

```sh
python -m pip install -r ai-data/analysis/requirements.txt -r ai-data/a2a/requirements.txt
PYTHONPATH=ai-data/analysis:ai-data/a2a \
  CELLSURE_API=http://127.0.0.1:8080/api/v1 \
  python -m annual_plan.insights_service
```

BE 시작 인자에 `--cellsure.insights.annual-analysis-url=http://127.0.0.1:8087/annual-insights`를 지정합니다. 분석 포트를 바꿀 때는 `CELLSURE_ANNUAL_ANALYSIS_PORT`와 BE 설정을 함께 바꿉니다. 로컬 개발은 기존 BE 개발 인증을, 배포 시에는 기존 대리 조회용 서비스 인증을 사용합니다. 분석 서비스는 기본으로 루프백에 바인딩하고, 클러스터 배포에서만 `CELLSURE_ANNUAL_ANALYSIS_HOST`(배포 구성은 `0.0.0.0`, NetworkPolicy가 BE만 허용)로 주소를 엽니다. LLM API는 호출하지 않습니다. 배포 이미지의 의존성은 `annual_plan/requirements.txt`(모두 `==` 고정)와 `ai-data/a2a/requirements.txt`입니다.
