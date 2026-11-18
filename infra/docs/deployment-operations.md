# CellSure 배포 점검과 복구 리허설

CELL-24·25·68·123 / API-AUTH-03, FR-M8-01·05, NFR-11.
배포 설정 검토와 운영자의 점검 절차를 함께 기록한다. 서비스 목표 수치와 백업 정책은 D-24에서 확정한다.

## 1. 배포 전후 점검

배포 전에는 `bash infra/scripts/eks-preflight.sh g1-3 g1-3`으로 대상과 접근을 확인하고,
4절의 변경안을 렌더링한다. 기존 [제품 배포 조건](../k8s/product/README.md)에 따라
RDS 첫 기동과 Flyway 적용 범위, 업무 업로드 전 S3 연결을 검토한다.

배포 후에는 아래 인자에 실제 확인한 불변 이미지 참조, Argo 앱 이름, 배포 설정 커밋 SHA를 넣는다.
URL은 HTTPS origin으로 지정한다. 보고서는 새 경로로 생성한다.

```sh
python3 infra/scripts/deployment_check.py \
  --context g1-3 --namespace g1-3 --base-url https://g1-3.skala-gj.com \
  --frontend-image "$FE_IMAGE" --backend-image "$BE_IMAGE" \
  --argo-app "$ARGO_APP" --gitops-revision "$GITOPS_SHA" \
  --output .cache/infra/deployment-verification.json
```

이 도구는 kubeconfig에서 명시한 context와 Argo CLI의 기존 세션을 사용한다.
Kubernetes에서 배포 세대와 Ready 개수, 선언 및 실행 중인 이미지 digest, Service와 Ingress를 읽는다.
HTTP GET은 프론트 `/healthz`의 200/ok와 미인증 `/api/v1/me`의 401/UNAUTHENTICATED를 확인한다.
비밀값과 HTTP 응답 원문은 보고서에 포함하지 않는다.
Argo 세션, 배포 설정 SHA, 외부에서 접근 가능한 BE 헬스 경로가 없으면 해당 확인은 `UNKNOWN`으로 남는다.
실패 또는 미확인이 하나라도 있으면 `NOT_READY`와 종료 코드 2를 반환한다.
`/api/v1/me` 점검 범위는 API 라우팅과 미인증 처리다. 실제 Google 로그인과 업무 흐름은 별도로 검증한다.

## 2. BE 헬스체크 연결

[백엔드 배포 예시](../k8s/backend.yaml.example)는 8080 포트에서 두 Actuator 경로를 사용한다.

| 프로브 | GET 경로 | 판정 |
| --- | --- | --- |
| Readiness | `/actuator/health/readiness` | 앱과 DB가 준비되면 200. 준비되지 않으면 503으로 트래픽을 중단 |
| Startup·liveness | `/actuator/health/liveness` | 앱 자체 상태 확인. DB 연결 일시 장애는 재시작 조건에서 제외 |

정상 응답은 `{"status":"UP"}`이며 상세 정보는 노출하지 않는다. Kubernetes는 Pod에 직접 GET을 요청한다.
제품 Ingress는 기존 `/api` 라우팅을 유지한다. 배포 후 Pod Ready 상태와 이벤트로 내부 probe를 확인한다.
외부 배포 점검의 `--readiness-path`에는 공개 주소에서 접근 가능한 별도 계약이 있을 때만 그 경로를 지정한다.

이 설정은 헬스 API가 포함된 승인 이미지와 짝을 이룬다.
롤백할 때는 이전 이미지 digest와 당시의 배포 설정을 함께 선택한다.
다른 헬스 계약의 검토용 패치가 필요하면 `infra/scripts/probe_patch.py`를 사용한다.

## 3. 상태 감시

`ops_watch.py`에 1절의 대상 인자와 `--state .cache/infra/watch.json`을 넘긴다.
`--watch --interval 60`을 추가하면 반복 실행한다. 기본 출력은 로컬 JSON 이벤트이며
문제/복구 전이와 새 Pod 재시작·OOM을 기록한다. 같은 상태를 재전송하지 않고,
대상 응답 시간은 점검 보고서에서 확인한다. 팀에서 응답 시간 기준을 정하면
`--latency-ms`로 정상 HTTP 응답의 지연 알림 기준을 지정한다.
이는 샘플 요청 기준이며 전체 서비스의 오류율이나 응답 시간 분포는 플랫폼 지표가 필요하다.
하나의 상태 파일은 한 프로세스가 사용한다.

상시 실행 검토본은 [감시 매니페스트](../k8s/ops/watch.yaml.example)에 있다.
제품 배포와 별개이며 replicas 0으로 제공한다. 네임스페이스에 제한된 ServiceAccount로
Deployment·Pod·Service·Ingress를 읽는다. 감시 이미지 로컬 빌드는
`python3 infra/scripts/build_ops_watch.py --tag cellsure-ops-watch:local`로 실행한다.
실행 위치·팀 권한·쿼터·이미지 게시·대상 digest·알림 수신처를 합의한 뒤 활성화한다.
Pod 교체 후에는 emptyDir 상태가 초기화된다. 보존이 필요하면 플랫폼 로그 보관과 알림 중복 방지를 검토한다.
기본 예시처럼 Argo와 BE 헬스 점검 인자를 생략하면 감시 이벤트에는 그 항목을 포함하지 않는다.

외부 전송은 승인된 수신처가 있을 때 `--webhook-env`에 HTTPS URL을 담은 환경변수 **이름**을 명시한다.
보내는 내용은 이벤트 ID, 시각, 대상 범위, 점검 항목과 상태다.
재시도 시 동일 이벤트 ID를 수신 측에서 중복 제거할 수 있다.

## 4. 배포 변경안 생성

```sh
python3 infra/scripts/release_review.py \
  --frontend-run "$FE_RUN_ID" --backend-run "$BE_RUN_ID" \
  --output .cache/infra/release-review
```

두 실행의 성공한 main 게시 단계, 현재 main의 서비스별 빌드 입력, Harbor manifest를 확인한다.
현재 main 커밋이 로컬에 없으면 동기화 절차로 가져온다.
출력은 `rendered.yaml`, 실행과 이미지 근거를 담은 `release.json`, 검토용 `PR_BODY.md`다.
복제본은 0이고 이미지가 digest에 고정된다. 제품 설정 경로와 승인된 배포 변경을 검토하는 데 사용한다.

## 5. 롤백 리허설

```sh
python3 infra/scripts/rollback_rehearsal.py --previous-image "$OLD_FE_IMAGE" \
  --candidate-image "$FE_IMAGE" --confirm-isolated \
  --output .cache/infra/frontend-rollback.json
```

로컬 Docker에서 정상 이전 버전, 정상 후보, 의도한 종료 실패, 이전 버전 복귀를 순서대로 검증한다.
내부 네트워크의 전용 컨테이너에서만 HTTP를 호출하고 실행 종료 때 소유권을 확인해 정리한다.
복구 판정에는 정상 HTTP 응답과 이전 프론트 HTML 해시의 일치를 사용한다.
결과의 복귀 시간은 로컬 컨테이너 측정치다.

실제 제품 버전이 마련되면 승인된 격리 GitOps 환경에서 이전 배포 설정 커밋과 이미지 digest,
DB 호환 여부를 확인하고 배포 설정을 되돌린다. 1절 도구로 이전 버전의 Sync/Health와
실행 digest, 서비스 응답을 확인하고 복구 시간을 기록한다. DB 복구는 별도 절차를 따른다.
