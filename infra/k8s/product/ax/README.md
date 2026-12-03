# AX(PingPong Agent) 배포 준비

PM 11/27 결정: 12/4 캠퍼스 EKS에 실제로 올린다. 대상은 `ai-data/a2a`의 업무 자동화 Agent다. 값은 적지 않고 **이름·절차**만 적는다. 파일 작성과 `kubectl kustomize` 렌더링까지만 했고 클러스터에는 적용하지 않았다.

## 구성

| 파일 | 내용 |
| --- | --- |
| `base/` | Deployment(`cellsure-ax`, 복제본 0), Service(`cellsure-ax-mcp`:8766, `cellsure-ax-analysis`:8088), ConfigMap(`cellsure-ax-config`), PVC(`cellsure-ax-var` 2Gi `ebs-sc`), NetworkPolicy |
| `production/` | `base`에 복제본 1과 캠퍼스 시연 값(`campus-config.yaml`: 조회 계정 ID 1, `gpt-5.4-mini` 단가)을 얹는 overlay. 이미지는 여전히 자리표시자라 적용 뒤 `kubectl set image`로 digest를 넣는다. 아래 "배포 순서"의 조건을 채운 뒤에만 쓴다 |
| `secret.yaml.example` | Secret `cellsure-ax-secrets`의 키 이름(값 없음) |
| `be-service-keys.secret.yaml.example` | 캠퍼스 BE가 읽는 Secret `cellsure-service-keys`의 키 이름(값 없음, CELL-211) |
| `bootstrap-job.yaml.example` | 가명 목록(`var/pseudonym_terms.json`)을 만드는 1회성 Job |
| `networkpolicy-proxy.yaml.example` | 고객사 프록시를 쓸 때 추가하는 송신 허용(주소는 고객사 IT가 정함) |

- **한 Pod, 서비스마다 컨테이너 1개**(10개: gateway, mcp-agent, mcp-intranet, notify-mcp, planner-agent, dept-agent, notify-relay, proposal-events, run-worker, explanation-audit). 서로 `127.0.0.1`로만 부른다. Service로 여는 것은 사내 AI용 MCP(8766)와 BE만 부르는 분석 서버(8088) 둘이다(`ai-data/a2a/docs/운영준비.md` 1절).
- **분석 서버(`explanation-audit`, CELL-227)**: `ai-data/analysis/explanation_audit_service.py`를 AX 이미지로 돌린다(분석 코드·의존성은 이미 이미지에 있다). 소명 검증 `/explanation-audits`와 월간 변동 원인 `/monthly-causes`를 BE가 `http://cellsure-ax-analysis:8088/<경로>`로 부른다. LLM은 Pod 안 Gateway(`127.0.0.1:8780`, `ax-default`)를 거친다. Gateway가 루프백에만 열려 있어 별도 Pod가 아니라 같은 Pod에 둔다. 서비스 키·Gateway 키는 이 서버 전용이다. `LLM_MAX_TOKENS=3000`과 임베딩 끔(Gateway에 `/v1/embeddings` 없음)은 이 컨테이너에만 둔다(공용 ConfigMap에 두면 run-worker 분석 QnA에도 걸린다).
- 이미지는 하나(`infra/containers/a2a/Dockerfile`)이고 컨테이너 인자로 서비스를 고른다(`entrypoint.py <서비스>`). 비루트 UID 10001, 읽기 전용 루트, `/app/var`(볼륨)와 `/tmp`만 쓴다.
- 상태(SQLite 저장소·감사 기록·가명 목록·부서 등록부)가 한 RWO 볼륨에 있어 **복제본은 1개, 전략은 Recreate**다. 여러 복제본이 필요하면 `AX_DB`를 PostgreSQL로 옮긴 뒤에 한다(AX 담당, 아직 실제 DB로 시험 전).
- `mcp-intranet`은 IdP가 정해질 때까지 `AX_MCP_INTRANET_ENABLED=false`로 **놀고 있는 상태(정상)**다. 켜려면 ConfigMap의 `AX_MCP_ISSUER`·`AX_MCP_JWKS_URL`·`AX_MCP_AUDIENCE`를 채우고 `true`로 바꾼다.
- 알림 중계기·확정 이벤트·실행 워커는 포트가 없어 probe가 없다. 컨테이너가 죽으면 kubelet이 다시 띄운다.

## 설정 표(ConfigMap `cellsure-ax-config`)

| 묶음 | 키 | 기본 |
| --- | --- | --- |
| BE·주변 | `CELLSURE_API`, `AX_WEB_URL`, `AX_PLANNER_USER_ID`, `AX_MCP_LOOKUP_USER_ID`, `AX_NOTIFY_LOOKUP_USER_ID`, `AX_BOOTSTRAP_USER_ID` | 앞 둘만 채움. ID는 환경마다 overlay에서 채운다(캠퍼스는 `production/campus-config.yaml`) |
| 바인드 | `AX_A2A_HOST`(127.0.0.1), `AX_GATEWAY_PORT`, `AX_PLANNER_PORT`, `AX_DEPT_PORT`, `AX_MCP_INTRANET_HOST`(0.0.0.0), `AX_MCP_INTRANET_PORT` | 루프백, 사내 MCP만 0.0.0.0 |
| 데이터 등급 | `AX_DATA_CLASS=REAL`, `AX_REAL_EXTERNAL=masked` | 실데이터는 가명화 뒤에만 외부로 |
| 비용 상한(USD) | `AX_BUDGET_DAILY_USD`, `AX_BUDGET_MONTHLY_USD`, `AX_BUDGET_WARN_RATIO` | 10 / 250 / 0.8 (팀 LLM 예산 월 $350 안에서 AX 몫) |
| 네트워크(PoC 미정) | `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`, `AX_CA_BUNDLE`, `AX_GRAPH_URL`, `AX_GRAPH_LOGIN_URL` | 프록시·CA 비움, Graph 공용 주소 |
| IdP(미정) | `AX_MCP_ISSUER`, `AX_MCP_JWKS_URL`, `AX_MCP_AUDIENCE`, `AX_MCP_REQUIRED_SCOPE`, `AX_MCP_EMAIL_CLAIM` | 발급자·키 주소·대상은 비움 |
| 알림 | `AX_NOTIFY_SENDER`(log), `AX_GRAPH_MAIL_FALLBACK`, `AX_GRAPH_TENANT`, `AX_GRAPH_CLIENT_ID`, `AX_GRAPH_MAIL_FROM`, `AX_GRAPH_TEAMS_APP_ID` | 처음엔 `log`(보내지 않음) |
| 모델 단가·토큰 | `AX_MODEL_PRICES_USD`, `AX_GATEWAY_TPM` | 백만 토큰당 입력·출력 계약 단가 JSON, 분당 토큰 한도(0은 미설정) |
| 저장 경로 | `AX_DB`, `AX_GATEWAY_LOG`, `AX_PSEUDONYM_TERMS`, `AX_DEPARTMENTS` | `/app/var/…` |
| probe | `AX_HEALTH_MODE`(http) | 서비스가 `/healthz`·`/readyz`를 못 내면 `tcp`로 낮출 수 있다 |

사내 CA를 쓰려면 CA 번들(PEM)로 ConfigMap `cellsure-ax-ca`(키 `ca.pem`)를 만들고 `AX_CA_BUNDLE=/etc/ax/ca/ca.pem`으로 바꾼다. 없는 파일을 가리키면 AX가 시작하지 않는다.

## Secret 목록(이름만)

`cellsure-ax-secrets`(AX가 읽음): `OPENAI_API_KEY`(gateway만), `AX_GATEWAY_KEYS`(gateway만), `AX_GATEWAY_KEY_PLANNER`, `AX_GATEWAY_KEY_DEPT`, `AX_GATEWAY_KEY_ANALYSIS`(explanation-audit, `AX_GATEWAY_KEYS`에 rpm 120으로 등록), `CELLSURE_SERVICE_KEY`, `AX_RELAY_SERVICE_KEY`, `AX_RUN_SERVICE_KEY`, `AX_ANALYSIS_SERVICE_KEY`(explanation-audit, BE에는 `ax-analysis:<SHA-256>`), `AX_A2A_TOKEN`, `AX_A2A_TOKEN_SHA256`, `AX_GRAPH_CLIENT_SECRET`(notify-mcp만).

`cellsure-service-keys`(캠퍼스 BE가 읽음, `optional`이라 없어도 BE는 뜬다): `CELLSURE_SERVICE_KEYS`(이름:SHA-256 쉼표 목록), `CELLSURE_NOTIFICATION_SERVICES`, `CELLSURE_AGENT_RUN_SERVICES`. 뒤 두 설정의 이름은 모두 `CELLSURE_SERVICE_KEYS`에 있어야 한다(없으면 BE가 시작하지 않는다).

`cellsure-fcm-service-account`(AX의 `notify-relay`만 읽음): `fcm-service-account.json`(Firebase 서비스 계정, 앱 푸시). `/etc/ax/fcm`에 읽기 전용으로 마운트하고 `FCM_SERVICE_ACCOUNT`가 그 파일을 가리킨다. 없으면 Pod가 시작하지 않는다.

**분석 서버를 처음 켤 때 순서**: Secret 키는 `optional`이 아니라서 `AX_GATEWAY_KEY_ANALYSIS`·`AX_ANALYSIS_SERVICE_KEY`가 없으면 그 컨테이너가 만들어지지 않고 Pod 전체가 Ready가 되지 않는다(Recreate라 AX 전체가 멈춘다). ① 두 키를 만들어 `cellsure-ax-secrets`에 넣고 Gateway 키를 `AX_GATEWAY_KEYS`에 등록 → ② BE `cellsure-service-keys`의 `CELLSURE_SERVICE_KEYS`에 `ax-analysis:<SHA-256>` 추가 후 BE 재시작(로그 `서비스 대리 인증 켬`에 `ax-analysis`) → ③ 이 매니페스트와 새 AX 이미지 적용 → ④ BE Pod에서 `http://cellsure-ax-analysis:8088/healthz` 200, BE 아닌 Pod에서는 막히는지 확인 → ⑤ BE에 `CELLSURE_INSIGHTS_EXPLANATION_AUDIT_URL=http://cellsure-ax-analysis:8088/explanation-audits`(월간 경로가 이미지에 들어온 뒤 `CELLSURE_INSIGHTS_MONTHLY_CAUSES_URL=…/monthly-causes`)를 넣는다.

키 만들기와 교체 방법은 `ai-data/a2a/docs/운영준비.md` 3절. 값은 레포 밖에서 만들어 캠퍼스 승인 절차로 넣는다.

## 리소스

AX 전체 requests는 450m/1,056Mi, limits는 1750m/2,496Mi다(run-worker는 분석 QnA를 프로세스 안에서 돌려 128Mi/512Mi, 분석 서버는 128Mi/384Mi). 팀 쿼터(12/2 조회 requests 4000m/16Gi, limits 8000m/32Gi)에서 FE·BE 롤링 중 사용량(900m/2176Mi, 2300m/3328Mi)을 더해도 넘지 않는다(`test_ax_manifest.py`가 `tests/team_quota.py` 값으로 검사). 배포 전에는 [팀 쿼터 확인](../../../docs/deployment-operations.md#배포-전에-확인할-팀-쿼터)을 다시 한다.

## 이미지

```sh
python3 infra/scripts/build_a2a.py --tag cellsure-ax:local     # AX 단위 시험 → 이미지. 푸시하지 않음
docker run --rm cellsure-ax:local gateway                       # 서비스 하나 실행(설정은 환경변수)
```

이미지 게시는 아직 자동화하지 않았다(`deploy_campus.py`는 FE·BE만 다룬다). 12/3 반영은 아래 "배포 순서"의 수동 게시를 따르고, 자동화는 PM·Infra 결정 뒤에 `deploy_campus.py`의 `SERVICES`와 워크플로를 고친다(Actions 사용 전 고지 대상).

## 배포 순서(12/3)

1. **BE 먼저**: BE의 CELL-200 PingPong 계약과 실행 시도 번호·대화 이력 후속 계약이 캠퍼스 BE에 올라 있어야 한다. 백업 → Flyway V4 → BE 배포 → Secret 순서(BE 담당 PR 본문).
2. **Secret 세 개**를 만든다(`cellsure-ax-secrets`, `cellsure-service-keys`, `cellsure-fcm-service-account`). 캠퍼스에는 `cellsure-service-keys`·`cellsure-fcm-service-account`가 2026-11-30에 만들어져 있다. BE Pod를 한 번 재시작하고 로그의 `서비스 대리 인증 켬: [...]`를 확인한다.
3. **이미지**를 ECR에 `ax-<SHA>`로 게시하고 digest를 얻는다(`publish_image`·`deploy_campus`와 같은 방식, 수동).
4. 복제본 0인 채로 `base`를 적용(PVC·ConfigMap·Service·NetworkPolicy·Deployment)한다.
5. **가명 목록**: `bootstrap-job.yaml.example`의 이미지·`AX_BOOTSTRAP_USER_ID`를 채워 Job을 돌리고 완료를 확인한다. 부서 등록부는 엑셀(민감)이 필요해 Pod에서 직접 만든다(`kubectl cp`로 `/tmp`에 올려 `python -m cellsure_ax.departments`, 끝나면 삭제).
6. `production` overlay로 복제본을 1로 올린다. 컨테이너 10개가 Ready인지(`mcp-intranet`은 놀고 있어도 Ready) 본다.
7. 확인: `운영준비.md` 7절 표(서비스 키 범위·Gateway 가명화·알림 `log`). 알림을 `graph`로 바꾸는 것은 고객사 Entra 앱 등록 뒤다.

## 운영 Runbook

| 상황 | 확인 | 조치 |
| --- | --- | --- |
| Pod가 Ready가 아님 | `kubectl -n g1-3 get pod -l app=cellsure-ax`, `describe pod`, 컨테이너별 `logs -c <서비스>` | gateway가 `가명 목록이 없습니다`면 5단계 Job. `AX_CA_BUNDLE` 파일 없음·`AX_MCP_ISSUER` 비어 있음이면 ConfigMap 수정 |
| 특정 서비스만 재시작 반복 | `logs -c <서비스> --previous` | Secret 키 이름 누락(`CreateContainerConfigError`)이면 Secret 보완. probe만 실패하면 `AX_HEALTH_MODE=tcp`로 임시 낮추고 AX 담당에 알린다 |
| 알림이 안 나감 | `logs -c notify-relay`, BE `notifications` 상태 | 알림 MCP·Graph 오류는 BE가 3회까지 5분 뒤 다시 내준다. 급하면 `AX_NOTIFY_SENDER=log`로 두고 사람이 안내 |
| 비용 상한 접근·초과 | Gateway 로그의 80% 경고·100% 차단, `AX_BUDGET_*` | 80%: PM·AI/Data에 알림. 100%: Gateway가 새 호출을 막는다(Agent 응답 실패는 정상 동작). 원인(반복 호출·큰 입력)을 찾은 뒤 일일 한도만 임시로 올릴지 PM이 정한다. 월 한도는 팀 예산 $350를 넘기지 않는다 |
| 비밀값 유출 의심 | - | 해당 Secret 키를 새로 만들고(BE에는 해시 추가 → AX 교체 → 옛 항목 삭제), Pod 재시작. OpenAI 키는 발급처에서 폐기 |
| 롤백 | `kubectl -n g1-3 rollout history deploy/cellsure-ax` | `kubectl rollout undo deploy/cellsure-ax`로 이전 이미지. 급하면 `scale --replicas=0`으로 AX만 끈다(FE·BE는 영향 없음, 알림·제안 후속만 멈추고 BE 대기열에 쌓였다가 복구 뒤 이어진다). 볼륨의 `var/`는 롤백으로 되돌지 않는다 |
| 볼륨 가득 참 | `kubectl exec -c gateway … df /app/var` | 호출 기록(`gateway.jsonl`)·감사 기록 보존 기간을 보안 담당과 정해 보관 후 정리. PVC 확장은 포털 신청 |

NetworkPolicy는 사내 MCP(8766)로 들어오는 곳을 아직 제한하지 않는다(고객사 네트워크 미정). 분석 서버(8088)는 BE Pod(`app: cellsure-backend`)에서만 들어온다. 외부 노출(Ingress)은 이 폴더에 없다.
