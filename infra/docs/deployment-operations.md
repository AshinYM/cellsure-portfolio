# CellSure 배포 점검과 복구 리허설

CELL-24·25·68·123 / API-AUTH-03, FR-M8-01·05, NFR-11.
배포 설정 검토와 운영자의 점검 절차를 함께 기록한다. 서비스 목표 수치와 백업 정책은 D-24에서 확정한다.

## 1. 배포 전후 점검

배포 전에는 `bash infra/scripts/eks-preflight.sh g1-3 g1-3`으로 대상과 접근을 확인하고,
아래 쿼터와 4절의 변경안을 확인한다. 기존 [제품 배포 조건](../k8s/product/README.md)에 따라
RDS 첫 기동과 Flyway 적용 범위, 업무 업로드 전 S3 연결을 검토한다.

2026-11-19부터 운영 매니페스트를 캠퍼스 네트워크에서 수동으로 적용한다.
GitHub Actions는 테스트·빌드와 Harbor 게시를 담당한다.
배포 설정 PR에 Harbor 이미지 digest를 반영하고, 승인된 `main` 커밋의 깨끗한 체크아웃에서 실행한다.
팀 계정의 적용 범위는 `g1-3`의 제품 리소스다. 쿼터나 RBAC 변경은 캠퍼스 운영진에 요청한다.

이미지를 바꾸는 경우 배포할 amd64 이미지의 digest에 대해 Harbor 취약점 보고서 또는 로컬 Trivy 결과를
확인한다. 베이스 OS 지원 종료나 Critical·High가 발견되면 패치 후보를 다시 빌드하고 검사한다.
배포 설정 PR은 작성자 외 팀원 승인과 CI 통과를 병합 전에 확인한다. 현재 `main` 브랜치 보호는
꺼져 있으므로 병합 담당자가 GitHub의 승인·검사 기록을 직접 확인한다.

먼저 적용할 커밋과 변경 내용을 확인한다. `kubectl diff`에서 의도한 변경이 맞는지 검토한다.

```sh
git rev-parse HEAD
kubectl --context g1-3 -n g1-3 diff -k infra/k8s/product/production
```

확인 후 운영 overlay를 적용하고 두 Deployment가 준비될 때까지 기다린다.

```sh
kubectl --context g1-3 -n g1-3 apply -k infra/k8s/product/production
kubectl --context g1-3 -n g1-3 rollout status deployment/cellsure-frontend --timeout=180s
kubectl --context g1-3 -n g1-3 rollout status deployment/cellsure-backend --timeout=180s
kubectl --context g1-3 -n g1-3 get pods -l 'app in (cellsure-frontend,cellsure-backend)' \
  -o 'custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[*].ready,IMAGEID:.status.containerStatuses[*].imageID'
curl --fail --silent --show-error https://g1-3.skala-gj.com/healthz
curl --silent --show-error --output /dev/null --write-out '%{http_code}\n' \
  https://g1-3.skala-gj.com/api/v1/me
```

실행 중인 이미지 digest를 배포 PR과 대조한다. `/healthz`는 `ok`, 미인증 `/api/v1/me`는 HTTP 401이 정상이다.
배포 기록에는 적용한 Git SHA, FE·BE 이미지 digest, 적용 시간, 점검 결과를 남긴다.
실제 Google 로그인과 업무 흐름은 별도로 검증한다.

이미지만 긴급히 교체할 때는
`kubectl --context g1-3 -n g1-3 set image deployment/cellsure-backend backend="$BE_IMAGE"`로
승인한 digest를 적용할 수 있다. rollout 확인 뒤 같은 digest를 Git에 반영해 다음 적용에서도 유지한다.

### 배포 전에 확인할 팀 쿼터

```sh
kubectl --context g1-3 -n g1-3 describe quota team-quota
kubectl --context g1-3 -n g1-3 get limitrange team-defaults -o yaml
kubectl --context g1-3 -n g1-3 top pods
```

2026-11-20에 조회한 쿼터와 현재 FE·BE 리소스 설정을 대조했다.
팀 사용량에는 FE·BE 외에 기존 PostgreSQL Pod 1개가 포함된다. 쿼터의 Used는 설정값 합계이며,
`kubectl top pods`는 워크로드의 실제 CPU·메모리 사용량을 확인할 때 사용한다.

| 범위 | CPU request | 메모리 request | CPU limit | 메모리 limit |
| --- | ---: | ---: | ---: | ---: |
| 팀 한도 | 2000m | 4096Mi | 4000m | 8192Mi |
| 팀 사용량 조회값 | 550m | 1344Mi | 1400m | 2176Mi |
| FE·BE 롤링 중 새 Pod가 각각 1개 붙는 경우 | 900m | 2176Mi | 2300m | 3328Mi |
| 컨테이너 기본값 `team-defaults` | 100m | 128Mi | 500m | 512Mi |

FE·BE는 각각 복제본 1개와 `maxSurge: 25%`, `maxUnavailable: 25%`로 확인됐다.
현재 조회값으로는 두 롤링 배포가 겹쳐도 팀 한도 안이다. 확인용 Pod나 AI Pod를 추가하는 날은
그 Pod 몫까지 계산하고 배포 직전 Used와 Hard를 다시 비교한다.

### 추가 서비스와 GPU

운영 overlay에는 FE·BE가 있다. 별도 AI 서비스를 논의할 때는 캠퍼스 예시인
requests `200m/384Mi`, limits `500m/768Mi`에서 시작해 실제 측정값으로 조정한다.
팀 도메인의 외부 노출은 Ingress를 사용하고, 같은 네임스페이스의 내부 호출은 Service 이름을 사용한다.
Secret 값은 캠퍼스에서 승인된 절차로 주입하고 매니페스트에는 이름만 남긴다.

`ebs-sc`의 팀 한도는 5개·20Gi이고 11/20 현재 기존 PostgreSQL이 PVC 1개·8Gi를 사용한다.
GPU는 별도 `team-gpu` 쿼터로 조회한다. GPU 노드에서 학습을 이어가려면 체크포인트를
운영진이 제공한 공유 EFS 또는 S3에 저장한다. 예시의 `emptyDir`는 Pod 교체 후 학습 재개에 쓸 수 없다.

```sh
kubectl --context g1-3 -n g1-3 describe quota team-storage
kubectl --context g1-3 -n g1-3 describe quota team-gpu
```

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

### 환경변수 설정 갱신과 백엔드 재시작

운영 `cellsure-backend`는 `cellsure-google-oauth`와 `rds-credentials` Secret,
`s3-config` ConfigMap의 값을 환경변수로 읽는다. 이 리소스의 값을 바꿔도 기존 Pod의
환경변수에는 반영되지 않는다. 설정을 실제로 바꾼 경우에만 아래 절차로 새 Pod를 띄운다.

1. 캠퍼스 네트워크에서 작업한다. 업로드가 없는 시간대를 잡고 사용 중인 팀원에게
   작업 시간과 재로그인 가능성을 알린다. 격리 리허설에서는 Pod 교체 후 기존 Google 세션으로
   호출한 `/api/v1/me`가 401을 반환했다. 실행 중인 업로드가 있으면 완료된 뒤 진행한다.
   변경 담당자는 대상 리소스와 복구 가능한 이전 설정을 확인한다. 실제 값은 승인된 비밀 관리
   경로에서 관리하며, 작업 기록에는 리소스 이름과 변경 시각만 적는다.
2. 승인된 설정을 반영한 뒤 `g1-3`의 백엔드만 재시작한다. 새 Pod가 Ready가 되고
   기존에 승인한 이미지 digest로 기동했는지 확인한다.

   ```sh
   kubectl --context g1-3 -n g1-3 rollout restart deployment/cellsure-backend
   kubectl --context g1-3 -n g1-3 rollout status deployment/cellsure-backend --timeout=180s
   kubectl --context g1-3 -n g1-3 get pods -l app=cellsure-backend \
     -o 'custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[*].ready,IMAGEID:.status.containerStatuses[*].imageID'
   ```

3. 교체가 끝나면 변경한 설정에 맞는 기능을 확인한다. 미인증 `/api/v1/me`의 HTTP 401은 라우팅을
   확인하는 결과이며 로그인 성공은 브라우저에서 별도로 확인한다.

   | 변경 대상 | 정상 기준 |
   | --- | --- |
   | Google OAuth | 실제 Google 로그인 후 `/api/v1/me`가 HTTP 200이고 예상 역할로 화면에 접근할 수 있다. |
   | RDS | 새 Pod의 readiness가 정상이며, 읽기 전용 업무 조회가 성공한다. 접속 대상 자체도 바꿨다면 사전에 승인한 DB와 마이그레이션 상태를 대조한다. |
   | S3 | 변경된 설정을 적용한 승인된 검증 환경에서 합성 파일을 같은 문서 버전에서 내려받아 원본과 SHA-256을 비교한다. |

4. rollout이 시간 내 끝나지 않거나 기능 확인이 실패하면 Pod 이벤트와 변경한 설정의 참조를 확인한다.
   설정을 되돌릴 때는 리소스 담당자가 유효한 이전 Secret·ConfigMap 값을 복구한 뒤
   같은 재시작·검증 절차를 반복한다. `kubectl rollout undo`로 Deployment를 되돌려도
   별도 리소스인 Secret·ConfigMap 값은 복구되지 않는다. 이미 폐기한 OAuth 키라면 유효한 키로 복구한다.

## 3. 상태 감시

`ops_watch.py`에 context, namespace, HTTPS origin, FE·BE 이미지 digest와
`--state .cache/infra/watch.json`을 넘긴다.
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
현재 배포 방식에서는 감시 도구에 GitOps 인자를 넘기지 않는다. 공개 BE 헬스 경로가 없으면
Pod Ready와 미인증 API 응답을 점검한다.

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

운영 롤백은 이전 배포의 이미지 digest·매니페스트와 DB 호환 여부를 확인하고, 되돌린 배포 설정을
`main`에 반영해 1절과 같은 방법으로 적용한다. 긴급 시 승인된 범위에서
`kubectl --context g1-3 -n g1-3 rollout undo deployment/cellsure-backend`처럼 대상 Deployment만
되돌릴 수 있다. 이 경우 복구한 이미지 digest를 Git 설정에도 반영한다.
복구 후 실행 digest와 서비스 응답, 복구 시간을 기록한다. DB 복구는 별도 절차를 따른다.
