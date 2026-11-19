# 제품 FE·BE 배포 준비

이미지 변경안 생성, 배포 후 상태 확인, 헬스체크 연결, 감시와 롤백은
[배포 점검과 복구 리허설](../../docs/deployment-operations.md)을 참고한다.

CELL-24·CELL-123 / FR-M8-01·05의 제품 배포 설정이다.

## Argo CD 첫 동기화

[Application 설정 예시](application.first-release.yaml.example)의 프로젝트와 대상 네임스페이스는 `g1-3`이며
소스는 `main`의 [`infra/k8s/product/first-release`](first-release/) 경로다.
등록 시 Argo CD 관리 네임스페이스와 프로젝트 권한을 확인한다. 이 경로가 병합된 뒤
검토한 커밋 SHA로 수동 Sync한다. 이 revision은 FE·BE Deployment와 내부 Service를 만들며
복제본은 각각 0개다. 외부 라우팅은 별도 변경으로 반영한다.

FE·BE의 Linux amd64 이미지는 Harbor digest로 고정했다.
[FE 이미지 CI](https://github.com/SKALA4-YS/CELLSURE/actions/runs/44045185466)와
[BE 이미지 CI](https://github.com/SKALA4-YS/CELLSURE/actions/runs/44258002547)의 게시 결과를 사용한다.
저장소 루트에서 `kubectl kustomize infra/k8s/product/first-release`로 첫 revision을 확인할 수 있다.

초기 기동은 동일한 앱에서 `spec.source.kustomize.replicas`로 FE·BE를 각각 1개씩 올리고
내부 Service 응답과 rollout을 확인한다. 이후 운영 전환 revision을 `main`에 반영하고
앱 소스를 [`infra/k8s/product/production`](production/)으로 전환한다. 운영 경로가 두 복제본 수를
선언하므로 앱의 임시 복제본 설정을 함께 제거한다. 동기화 차이에서 Ingress 생성만 남았는지
확인하고 수동 Sync한다. 공개 주소에서 FE, `/api`, 운영 Google 로그인 흐름을 확인한다.

## 구성

- `/` → `cellsure-frontend:80` → Nginx 컨테이너8080. SPA 새로고침을 지원한다.
- `/api` → `cellsure-backend:8080`. `/api`를 떼거나 callback 경로를 rewrite하지 않는다.
- `g1-3.skala-gj.com`, 기존 인증서 Secret `team-tls`를 사용한다.
- 백엔드는 [기존 템플릿](../backend.yaml.example)의 RDS·OAuth Secret 및 S3 ConfigMap·IRSA 참조를 재사용한다.
- FE requests50m/64Mi·limits200m/128Mi, BE requests300m/768Mi·limits700m/1Gi가 검토 시작값이다.
  실제 사용량·동시 기동·롤링 업데이트와 기존 DB를 포함해 쿼터를 확인한다.
- 프론트 probe는 `/healthz`다. 백엔드는 같은 8080 포트에서 `/actuator/health/readiness`와
  `/actuator/health/liveness`를 사용한다. 이 설정은 [헬스체크가 main에 반영된 버전](https://github.com/SKALA4-YS/CELLSURE/pull/156) 이상의 백엔드 이미지와 함께 사용한다.
  Ingress의 백엔드 경로는 `/api`를 유지하고, Kubernetes가 Pod에 직접 헬스를 확인한다.

## 프론트 이미지 로컬 검증

프로젝트 기준 Node24.22.2/npm11.19.1·Docker를 사용한다. 저장소 루트에서 실행한다.

```sh
python3 -m unittest discover -s infra/scripts/tests
python3 infra/scripts/verify_frontend_runtime.py
python3 infra/scripts/build_frontend.py --image-tag cellsure-frontend:local --platform linux/amd64
```

빌드 도구는 테스트·타입 검사·운영 빌드 후 `dist/`와 Nginx 설정만 임시 context에
복사한다. 운영 빌드는 `VITE_API_MOCK=0`으로 고정한다. 소스·node_modules·로컬.env를
context에 넣지 않으며 `.dockerignore`가 dotenv·source map도 제외한다.
이미지는 비루트 UID101, 읽기 전용 루트, 쓰기 가능한 `/tmp`를 전제로 한다.
이 명령은 Harbor push나 클러스터 배포를 수행하지 않는다.

Nginx 검증은 별도의 합성 HTML·JS와 무작위 테스트 이미지·컨테이너를 쓰고 종료 시
그 테스트 자원만 정리한다. 포트는 `127.0.0.1`에만 연다. 프론트 앱의 API는 Ingress가
백엔드로 보내므로 Nginx 자체의 `/api`는404를 반환한다.

## 매니페스트 검토용 렌더링

기존 리소스를 변경하지 않는 로컬 준비 단계다. 저장소 루트에서 실행한다.

```sh
mkdir -p .cache/infra/product-review
cp infra/k8s/product/kustomization.yaml.example .cache/infra/product-review/kustomization.yaml
cp infra/k8s/product/frontend.yaml.example .cache/infra/product-review/frontend.yaml.example
cp infra/k8s/product/ingress.yaml.example .cache/infra/product-review/ingress.yaml.example
cp infra/k8s/backend.yaml.example .cache/infra/product-review/backend.yaml.example
kubectl kustomize .cache/infra/product-review
kubectl --context g1-3 --namespace g1-3 apply --dry-run=server -k .cache/infra/product-review
```

dry-run 결과는 스키마·admission 검증이며 실제 이미지 pull·앱 기동·IRSA 인증을 증명하지 않는다.
렌더링한 Service·Ingress도 실제 적용하지 않는다. 0개 replica의 앱을 가리키는 Ingress를
먼저 적용하면503이 날 수 있다. 실제 배포 revision은 아래 조건을 충족한 뒤 검토한다.

## 실제 기동 전 조건

1. [제품 이미지 CI](../../docs/product-images.md)의 성공한 main 실행에서 FE·BE amd64 이미지의
   Harbor 게시와 Summary의 digest를 확인한다.
   첫 동기화 경로에는 확인한 digest를 고정한다. 이미지가 바뀌면 새 digest와 CI를 확인한다.
2. 별도 테스트 DB에서 PostgreSQL18·Flyway·앱 기동을 검증하고, 운영 RDS의 기존 데이터·
   백업/복구·스키마 초기화 및 마이그레이션 적용 절차를 확정한다. Secret만 연결하고
   앱을 기동해도 Flyway가 DB를 변경할 수 있으므로 사전 확인 없이 기동하지 않는다.
3. 현재 백엔드의 원본 저장은 LocalFileStorage다. 업무 업로드를 받기 전 S3 구현 이미지로
   전환하고, IRSA·버킷 접근과 DB 버전 연결을 합성 파일로 확인한다. 실제 업무 데이터 수용 전
   운영 RDS의 팀 단위 복구 조건도 확정한다.
4. Google callback·운영 세션·CSRF·초기 역할 설정을 확인한다. 비밀값은 기존 Secret에서 주입한다.
5. `hello` 앱·Ingress 제거를 확인하고 위 조건을 충족한 revision에서 복제본을 각각 1로 바꾼다.
   제품 FE·BE rollout·로그·probe·내부 API 응답을 확인하고 Ingress와 로그인을 검증한다.
   S3 연동 이미지를 배포한 뒤 합성 파일 업로드부터 S3 원본·RDS 버전·파싱·갭·소명·승인·전사 집계까지 검증한다.

기존 PostgreSQL·PVC와 TLS·Secret·ConfigMap은 유지한다. 이 예시는 Namespace·RBAC·IAM·
RDS·버킷·인증서를 만들거나 삭제하지 않는다. 현재 준비 단계는 CELL-24 전체 완료가 아니다.

## 운영과 종료

실제 앱 등록 시 처음에는 수동 Sync로 검증한다. 포털에서 일반 자원을 끄기 전에
ArgoCD 자동 동기화·selfHeal이 replica를 복구하지 않는지 확인한다. GPU는 별도로 끈다.
변경한 이미지·설정은 Git에 남기고 롤백은 검증된 이전 revision으로 한다. 이전 이미지로
되돌리는 것만으로 DB 마이그레이션까지 되돌려졌다고 가정하지 않는다.

참고: [RDS·S3 연결](../../docs/cloud-connections.md) · [Google 설정](../../docs/google-oauth.md) ·
[Nginx try_files](https://nginx.org/en/docs/http/ngx_http_core_module.html#try_files) ·
[Docker build context](https://docs.docker.com/build/concepts/context/)
