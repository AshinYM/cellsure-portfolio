# 첫 배포 경로 확인

> 2026-11-19 이전 초기 실험 기록입니다. GitHub의 `Hello deployment check`는 비활성화했습니다. 현재 제품 배포는 [캠퍼스 kubectl 절차](../../docs/deployment-operations.md)를 따릅니다.

CELL-23/24의 사전 점검용 nginx입니다. 제품 앱·DB·S3·Harbor 이미지 Push 검증을 대신하지 않습니다.

- ArgoCD project: `g1-3`
- App 이름: `g1-3-hello`
- Repository: `https://github.com/SKALA4-YS/CELLSURE.git`
- Path: `infra/k8s/hello`
- Destination server: `https://kubernetes.default.svc`
- Destination namespace: `g1-3`
- Revision: hello 파일이 포함된 Git revision을 명시합니다. 작업 브랜치 시험과 main 반영을 구분합니다.

Kustomize는 Deployment·ClusterIP Service·Ingress만 생성합니다. Namespace·RBAC·Quota·Secret을 생성하지 않습니다. `team-tls`는 제공된 Secret을 이름으로 참조합니다. 이미지는 `infra/containers/hello`의 합성 페이지만 포함합니다. Harbor `g1-3/hello:smoke-20261109-01`에 Push한 digest를 Deployment에 고정하고, 제공된 `harbor-cred`로 Pull합니다. nginx 기반 이미지는 운영진 가이드의 1.27-alpine이며 Dockerfile에 digest를 고정합니다. 컨테이너 request 50m/64Mi, limit 200m/128Mi입니다.

## 확인

```sh
kubectl kustomize infra/k8s/hello
kubectl --context g1-3 --namespace g1-3 apply --dry-run=server -k infra/k8s/hello
kubectl --context g1-3 --namespace g1-3 rollout status deployment/hello --timeout=180s
kubectl --context g1-3 --namespace g1-3 get deployment/hello service/hello ingress/hello
curl --fail --show-error https://g1-3.skala-gj.com/
```

실제 생성은 ArgoCD로 수행합니다. Git 밖에서 `kubectl apply`로 별도 배포하지 않습니다. 검증 시 ArgoCD의 Sync/Health와 nginx 응답을 함께 확인합니다.

## 본 서비스 배포 전 제거

hello와 본 서비스가 같은 도메인의 `/`를 동시에 소유하지 않도록 합니다.

1. Git에서 hello 리소스를 제거한 revision을 ArgoCD에 반영하고 prune합니다. 또는 hello 전용 앱을 리소스와 함께 삭제합니다. 앱만 삭제하고 리소스를 남기는 non-cascade 삭제를 사용하지 않습니다.
2. 명시적인 context/namespace로 `kubectl get ingress`를 실행해 `hello`가 없어지고 도메인의 `/`가 비었는지 확인합니다. Deployment·Service도 정리됐는지 확인합니다.
3. 그 후 본 서비스 Ingress를 배포합니다. 인증서 Secret `team-tls` 등 제공 공용 리소스는 삭제하지 않습니다.

자동 prune으로 Git 디렉터리 자체를 없애면 ArgoCD가 경로 오류로 렌더링하지 못할 수 있습니다. Git에서 제거할 때는 먼저 이 경로에 `resources: []`인 빈 Kustomization을 유지하고, 전체 제거에는 앱 설정의 allowEmpty 정책도 확인합니다. 리소스 제거 완료 후 앱/경로를 정리합니다.

## Harbor 확인

```sh
docker build --platform linux/amd64 --tag harbor.skala-gj.com/g1-3/hello:NEW_UNIQUE_TAG infra/containers/hello
docker push harbor.skala-gj.com/g1-3/hello:NEW_UNIQUE_TAG
```

Push가 출력한 digest로 Deployment 이미지를 변경하고 Git 커밋을 ArgoCD에서 Sync합니다. 기존 태그를 덮어쓰지 않습니다. `CELLSURE_HARBOR_SMOKE_V1`이 HTTPS 응답에 포함되는지와 실제 Pod imageID를 함께 확인합니다. 이 로컬 Push 검증은 GitHub Actions 로봇 계정 인증·자동 배포 검증을 대신하지 않습니다. `.dockerignore`가 Dockerfile·합성 HTML 외 파일을 제외합니다.

## GitHub Actions 배포 경로 검증

11/9 [검증 실행](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42581429010)에서 로봇 로그인 → amd64 이미지 빌드·Push → 이미지 digest Git 커밋 → ArgoCD Sync·Healthy → HTTPS 합성 페이지 응답을 확인했습니다. 제품 프론트엔드·백엔드의 배포 검증은 별도입니다.

`.github/workflows/hello-deploy.yml`은 `chore/CELL-23-cloud-onboarding` 브랜치의 hello 소스 또는 해당 워크플로 변경으로 실행합니다. ArgoCD 테스트 앱도 이 브랜치를 추적하며 Sync 정책은 Manual입니다. Actions가 `HARBOR_USERNAME`, `HARBOR_PASSWORD`, `ARGOCD_CI_TOKEN`을 사용하고, 같은 저장소의 배포 설정 커밋에는 `GITHUB_TOKEN`을 사용합니다. 비밀값은 파일에 넣지 않습니다. 이미지 참조만 바꾸는 CI 커밋은 빌드 대상 경로에 포함하지 않습니다.

평일 운영 시간에만 실행합니다. 이 워크플로는 main 배포를 활성화하지 않으며, 본 서비스 전환 시 hello 제거와 함께 정리합니다. ArgoCD CLI는 공식 v3.6.1 릴리스 자산을 GitHub API로 내려받아 SHA256을 검증합니다.
