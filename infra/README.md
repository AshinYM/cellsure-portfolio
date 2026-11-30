# 인프라

공통 실행 환경과 컨테이너·배포 설정을 관리하는 영역입니다.

## 담당 범위

- 로컬 실행 환경과 컨테이너 빌드 설정
- 제공 EKS 환경의 배포 설정
- 설정값 주입·상태 확인·영속 저장·복구 구성

백엔드는 **Java 21 + Gradle**, 프론트는 **TypeScript + React + Vite / Node 24.22.2 LTS + npm 11.19.1** 기준입니다. Spring Boot·Gradle Wrapper와 React·Vite 버전은 `be/cellsure/build.gradle`·Gradle Wrapper, `design-fe/package.json`·lockfile에 정의되어 있습니다. 앱 소스와 배포 설정을 구분하며 서비스 분할·운영 DB·스토리지·외부 접속 방식은 별도 확인합니다. [실행 조건·담당 경계](docs/runtime-contract.md) · [준비·검증 상태](docs/pre-monday-status.md)를 확인합니다.

## 로컬 개발 DB

저장소 루트에서 실행합니다. Docker Compose v2 이상과 Python 3이 필요합니다.

```sh
python3 infra/dev/manage.py init
python3 infra/dev/manage.py config
python3 infra/dev/manage.py up
python3 infra/dev/manage.py status
python3 infra/dev/manage.py down
```

- `init`은 로컬 `.env`와 무작위 비밀번호 파일을 만들고 기존 값은 보존합니다. 실제 비밀번호를 화면에 출력하지 않습니다.
- DB는 `127.0.0.1:15432`, DB/사용자는 `cellsure_dev`/`cellsure`입니다. 비밀번호는 `infra/dev/.secrets/postgres_password`에만 생성됩니다. 다른 장치에서 접속할 수 있도록 바인딩하지 않습니다.
- `down`은 컨테이너를 정리하지만 개발 데이터 볼륨은 유지합니다. 비밀번호 파일을 지우거나 바꾸면 기존 DB 비밀번호도 자동 변경된다고 가정하지 않습니다.
- PostgreSQL 17.11은 로컬 개발용 제안이며 운영 DB 버전·EKS 배치를 확정하지 않습니다. ERD·현업 파일·운영 스키마를 자동 적재하지 않습니다.

기동·비밀번호 인증·재시작·컨테이너 재생성·백업 복원을 검증하려면 다음을 실행합니다. **별도의 무작위 프로젝트와 합성 데이터만** 사용하고, 끝나면 그 테스트 프로젝트의 컨테이너·볼륨을 정리합니다. `cellsure-dev` 데이터는 건드리지 않습니다.

```sh
python3 infra/dev/manage.py verify --report .cache/infra/db-validation.json
```

수동 로컬 백업은 다음과 같습니다. 파일명은 매번 새 이름을 사용합니다. 기존 파일을 덮어쓰지 않습니다. 복원 검증은 위 `verify`가 별도 DB로 수행합니다.

```sh
mkdir -p infra/dev/backups
python3 infra/dev/manage.py backup --output infra/dev/backups/local-check.dump
```

## 백엔드 컨테이너와 CI

백엔드 프로젝트 `be/cellsure/`의 Wrapper로 `clean test bootJar`를 실행한 뒤 Java 21 이미지를 만듭니다. 임시 빌드 컨텍스트에는 실행 JAR과 Git으로 관리하는 `ai-data/measure_results/`의 측정 요약 JSON이 들어갑니다. 테스트는 실제 PostgreSQL에 연결하므로 `be/README.md`의 `DB_*` 환경변수를 먼저 설정합니다. 빌드 명령의 결과는 로컬 이미지입니다.

컨테이너의 `CELLSURE_VALIDATION_RESULTS_DIR` 기본값은 `/app/validation-results`입니다. API-QA-01과 검증 결과 화면(UI-08)은 이 경로의 요약을 읽습니다. 결과 JSON이 바뀌면 백엔드 이미지를 다시 빌드·배포해야 운영 화면에 반영됩니다.

```sh
python3 infra/scripts/build_backend.py --tag cellsure-backend:local
```

빌드 결과는 `be/cellsure/build/libs/`에서 찾으며 plain JAR는 제외합니다. 프로젝트 파일 누락·테스트 실패는 오류로 처리합니다. 런타임 Dockerfile 자체는 합성 JAR로 별도 확인할 수 있습니다.

```sh
python3 infra/scripts/verify_java_runtime.py
```

`.github/workflows/infra.yml`은 로컬 DB·복구·Java 런타임을 검사합니다. `backend.yml`은 실제 프로젝트 `be/cellsure/`에서 Java 21/Gradle 테스트·bootJar·컨테이너 빌드를 실행합니다. CI 실행마다 임시 PostgreSQL을 만들고 실제 앱의 `DB_*` 계약에 연결합니다. 이 DB는 작업 종료 시 폐기됩니다. PR 검증은 읽기 권한·고정 SHA 액션을 사용합니다. ECR 게시와 EKS 배포는 캠퍼스 러너의 `campus-deploy.yml`에서 실행합니다.

`frontend.yml`은 앱 생성 후 Node 버전·npm/lockfile 계약을 확인하고 `npm ci`, 정의된 lint·test:ci, Vite build를 실행합니다. 앱이 없으면 빌드를 명시적으로 SKIPPED로 표시합니다. 실제 프론트 코드가 없는 상태에서 React/Vite 빌드 성공으로 보고하지 않습니다.

11/6 PR #3 병합 커밋 `27fb86e`에서 [인프라 CI](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151068942)는 실제 통과했습니다. [프론트](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151069033)·[백엔드](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151068951)는 앱 감지만 통과하고 build job은 SKIPPED였습니다. 워크플로우 전체의 초록색 표시와 실제 앱 빌드 성공을 구분합니다.

## 월요일 제공 후

[EKS 확인 목록·순서](docs/monday-checklist.md) · [Jira 등록 초안](docs/jira-tasks.md)

`infra/k8s/backend.yaml.example`은 검토용이며 실제 클러스터에 적용하지 않았습니다. namespace/image와 제공 환경의 quota·네트워크·서비스 계정 정책을 확인한 뒤 사용합니다.

11/16에 RDS·S3 설정과 Google OAuth Secret 참조를 준비했습니다. 11/25 GitHub Actions의 ECR 게시와 EKS 롤아웃, RDS 읽기 전용 점검의 Flyway V1·V2 적용을 확인했습니다. 11/26 같은 읽기 전용 점검([run 45730478368](https://github.com/SKALA4-YS/CELLSURE/actions/runs/45730478368), #382)에서 V3(Agent 제안 저장, CELL-200)까지 V1~V3 적용 성공을 확인했습니다. 첫 로그인·조직 키 수령 뒤의 캠퍼스 백업·별도 최초 등록, 합성 원본 업로드와 Pod 교체 뒤 다운로드는 CELL-149·170에서 확인합니다. [RDS·S3 연결 안내](docs/cloud-connections.md) · [Google 로그인 설정](docs/google-oauth.md)을 확인합니다.

원본 파일은 S3 보관 방향입니다. 실제 클러스터 접속 파일·클라우드 키·비밀값은 저장소에 넣지 않습니다. 비밀값이 없는 설정 예시와 실제 설정을 구분합니다.

## 제품 배포 준비

[FE·BE 배포 검토 예시](k8s/product/README.md)에 프론트 Nginx 런타임, `/`·`/api` 경로와 기존 Secret 연결, 이미지·RDS·S3 검증 후 기동할 순서를 정리했습니다. 예시의 복제본 수는0이며 실제 기동 전에 이미지 digest·마이그레이션·원본 저장 조건을 확인합니다. 로컬에서 실제 API용 프론트 이미지를 만들려면 `python3 infra/scripts/build_frontend.py --image-tag cellsure-frontend:local`을 실행합니다. 이 명령은 테스트·운영 빌드·로컬 이미지 생성까지 수행합니다.

AX(PingPong Agent) 이미지와 EKS 배포물은 [AX 배포 준비](k8s/product/ax/README.md)에 있고 `python3 infra/scripts/build_a2a.py --tag cellsure-ax:local`로 로컬 이미지를 만든다(푸시·적용 없음, 11/27).

[제품 이미지 CI·ECR 안내](docs/product-images.md)에서 캠퍼스 러너 설정과 태그·digest 확인 방법을 볼 수 있습니다. 적용과 운영 확인은 [배포 점검 절차](docs/deployment-operations.md)를 따릅니다.

[자료 보안 규칙](../docs/security.md) · [커밋 규칙](../docs/git-commit-convention.md)

공식 참고: [Compose secrets](https://docs.docker.com/reference/compose-file/secrets/), [PostgreSQL 공식 이미지](https://hub.docker.com/_/postgres), [GitHub Actions 보안](https://docs.github.com/en/actions/reference/security/secure-use), [kubectl](https://kubernetes.io/docs/reference/generated/kubectl/kubectl-commands).
