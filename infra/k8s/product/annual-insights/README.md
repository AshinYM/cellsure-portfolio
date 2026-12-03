# 연간 인사이트 분석 서비스(FR-E4-01)

`GET /api/v1/annual-insights`를 받은 BE가 이 서비스(`ai-data/analysis/annual_plan/insights_service.py`)로 넘기고, 서비스는 같은 사용자 대신 기존 CellSure API를 다시 읽어 연간 분석을 돌려준다. LLM을 부르지 않고 상태를 남기지 않는다.

BE Pod 사이드카가 아니라 **별도 Deployment**로 둔다. 분석 서비스가 죽어도 BE는 영향을 받지 않고 인사이트 API만 503을 준다(12/2 Infra 결정).

| 리소스 | 내용 |
| --- | --- |
| `base/` | Deployment(복제 0, 자리표시 이미지)·Service(ClusterIP 8087)·NetworkPolicy |
| `production/` | 복제 1. 이미지는 적용할 때 ECR digest로 넣는다 |
| `secret.yaml.example` | Secret `cellsure-annual-insights`의 키 이름만(`CELLSURE_SERVICE_KEY`) |

- 이 서비스는 요청 본문의 `user_id` 사용자로 행동한다. 그래서 NetworkPolicy로 **BE Pod만** 8087에 들어올 수 있게 한다. 나가는 곳은 DNS와 BE(8080)뿐이다.
- 비루트·읽기 전용 루트 파일시스템. 쓰기는 `/tmp`(emptyDir 128Mi)만. 이미지의 `HOME=/tmp`.
- 리소스 requests 100m/384Mi, limits 200m/768Mi. AX와 FE·BE 롤링을 더해도 CPU limit 4000m/8000m로 팀 쿼터(12/2 조회) 안이다(`test_annual_insights_manifest.py`가 `tests/team_quota.py` 값으로 검사).
- `deploy_campus.py`의 FE·BE 배포에는 포함되지 않는다. 이미지는 수동 워크플로 `analysis-publish.yml`로 `analysis-<SHA>`를 게시하고, 매니페스트는 사람이 적용한다(AX와 같은 방식).

## 배포 전에 다른 파트에서 필요한 변경

| 담당 | 변경 | 이유 |
| --- | --- | --- |
| AI/Data(PR #651) | `insights_service.py`가 `CELLSURE_ANNUAL_ANALYSIS_HOST`(기본 `127.0.0.1`)에 바인딩 | 지금은 `127.0.0.1`로 고정이라 다른 Pod에서 닿지 않는다 |
| AI/Data(PR #651) | `ai-data/analysis/annual_plan/requirements.txt`에 이 서비스가 쓰는 패키지를 모두 `==`로 고정 | `build_analysis.py`가 고정되지 않은 의존성을 거부한다. #636 이후 `chromadb`는 소명 검색에서만 늦게 불러와 이 서비스 경로에는 필요 없다(12/2 깨끗한 환경에서 확인). openai는 `ai-data/a2a/requirements.txt` 고정본을 쓴다 |
| BE(PR #644, `backend`) | `cellsure.insights.annual-analysis-url`이 `http://cellsure-annual-insights:8087/annual-insights`를 받도록 허용 | 지금 `AnnualInsightsController`는 루프백만 받고, 다른 주소면 **BE가 시작하지 않는다** |

## 배포 순서

1. 위 변경이 모두 `main`에 들어왔는지 확인한다.
2. 서비스 키 `annual-insights`를 `cellsure-service-keys`의 `CELLSURE_SERVICE_KEYS`에만 추가한다(알림·Agent 실행 목록에는 넣지 않는다). 키 원문은 레포 밖에서 만든다.
3. Secret `cellsure-annual-insights`(`CELLSURE_SERVICE_KEY`=2의 원문)를 만든다. 값은 Git·로그에 남기지 않는다.
4. `main`에서 `analysis-publish.yml`을 수동 실행하고 요약의 `analysis-<SHA>@sha256:…`를 확인한다.
5. `production/`을 그 digest로 적용한다(`kustomize edit set image cellsure-analysis:release-required=<ECR 이미지>@<digest>` 후 `kubectl apply -k`, 또는 적용 뒤 `kubectl set image`). Pod가 Ready인지 본다.
6. BE 재시작으로 2의 키를 반영하고, 로그의 `서비스 대리 인증 켬: [...]`에 `annual-insights`가 있는지 본다.
7. BE에 `CELLSURE_INSIGHTS_ANNUAL_ANALYSIS_URL=http://cellsure-annual-insights:8087/annual-insights`를 넣는다(`../production/kustomization.yaml`). **3의 BE 변경이 배포되기 전에는 넣지 않는다.** 2026-12-02 반영 완료(#644 배포 뒤).
8. 경영기획 계정으로 인사이트 화면을 열어 200 응답을 확인한다. 분석 서비스를 멈추면 503이고 BE는 계속 동작해야 한다.
