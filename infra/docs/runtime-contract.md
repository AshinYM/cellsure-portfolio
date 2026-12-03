# 서비스 실행 조건과 연결 계약

2026-11-06 최초 작성, 2026-11-27 현재 코드·문서 기준으로 갱신했습니다. 인프라 담당은 주 인프라·보조 FE, PM은 메인 FE입니다. 확인되지 않은 항목을 임의로 팀 확정으로 올리지 않습니다.

| 항목 | 현재 기준 | 남은 확인·담당 |
| --- | --- | --- |
| 백엔드 | **Java 21 + Gradle + Spring Boot 4.1.2** (`be/cellsure/build.gradle`) | Gradle Wrapper 배포 체크섬 고정(`gradle/wrapper/gradle-wrapper.properties`, BE) |
| 백엔드 빌드 | `be/cellsure/`의 Wrapper로 `clean test bootJar`(`build_backend.py`, `backend.yml`) | 없음 |
| 실행 JAR | `be/cellsure/build/libs/`의 실행 JAR 1개. plain JAR 제외 | 없음 |
| 백엔드 런타임 | Temurin Java 21 JRE, 비루트 UID 10001, 읽기 전용 루트 | 없음 |
| 백엔드 포트·상태 확인 | **8080 확정**. Service·Ingress `/api`·probe가 같은 포트. `/actuator/health/readiness`(기동+DB)·`liveness`(앱만) | 없음 |
| 프론트 | `design-fe/`의 React 19.3.1 + Vite 8.3.8 + TypeScript 7.0.2. **Node 24.22.2 LTS / npm 11.19.1**, `package-lock.json` 관리 | 없음 |
| 파서 | 첨부1 양식 파서는 BE 안의 Java 코드다. 별도 프로세스·API 서버가 아님(AGENTS.md 6장) | 없음 |
| 모델(LLM) | BE는 LLM을 호출하지 않는다. LLM 호출은 OpenAI API(AGENTS.md 6장). AX 업무 자동화(ai-data/a2a)는 AI Gateway를 거친다. AX의 분석 QnA 브리지도 Gateway를 사용한다. 독립 분석 모듈의 기본 `llm_client.py` 경로와는 구분하며, 분석 QnA 활성화·통합 검증은 세부 WBS 4.6.6에서 확인 | AX 배포물(이미지·Deployment·ConfigMap·Secret 이름·NetworkPolicy)은 [`k8s/product/ax/`](../k8s/product/ax/README.md)에 준비(11/27, 미적용). OpenAI 키·Gateway 키는 Secret `cellsure-ax-secrets`로 주입하며 실제 값 주입·외부 연결은 12/3 캠퍼스 반영 때 확인. AI/Data와 Infra가 모델 ID·오류·한도 동작과 함께 확인 |
| 알림 | Gmail은 쓰지 않는다(11/25). AX 알림 중계기가 `API-NT-04`로 보낼 알림을 가져가고 `API-NT-05`로 결과를 기록한다(pull, 실패 3회까지 5분 뒤 재시도). 알림 전용 서비스 키만 허용 | `CELLSURE_SERVICE_KEYS`·`CELLSURE_NOTIFICATION_SERVICES`·`CELLSURE_AGENT_RUN_SERVICES`는 BE 매니페스트가 Secret `cellsure-service-keys`를 `optional`로 참조(11/27, CELL-211). Secret 값 생성·주입은 캠퍼스 절차(Infra). 리마인드 스케줄러는 운영 Kustomize의 `CELLSURE_REMINDER_ENABLED=true`로 켬 |
| 로컬·CI DB | PostgreSQL 17.11 공식 이미지, digest 고정. 개발·CI 전용 | 없음 |
| 운영 DB | 캠퍼스 제공 RDS PostgreSQL 18.3. Secret `rds-credentials`를 `SPRING_DATASOURCE_*`로 주입. 11/26 읽기 전용 점검에서 Flyway V1~V3 성공(#382) | 팀 DB 백업·복원 검증과 최초 등록은 미실행([cloud-connections.md](cloud-connections.md)) |
| 이미지 | 캠퍼스 러너의 `campus-deploy.yml`이 ECR에 `backend-<SHA>`·`frontend-<SHA>`를 게시하고 EKS에 롤아웃([product-images.md](product-images.md)) | 없음 |
| 파일 저장 | S3 원본 보관. `S3_BUCKET`을 지정하면 `S3FileStorage`, 비우면 로컬 디렉터리. ConfigMap `s3-config`·ServiceAccount `s3-access`(IRSA) | 운영 Pod에서 IRSA 주입·S3 권한과 Pod 교체 뒤 다운로드는 미확인(CELL-149·170) |

## 담당 경계

- PM: 화면 설계·프론트 개발 주관, Node·프론트 빌드 조건 합의.
- BE: 서버 인증·권한, DB 연결, S3 연동 로직, 알림 중계 API(`API-NT-04`·`05`), 상태 확인과 안전한 종료, 마이그레이션.
- AI/Data: 모델 실행 조건·자원 요구·출처/오류 계약, 고도화 Agent의 AI Gateway·OpenAI 호출.
- 인프라: 공통 로컬 실행·컨테이너·CI, 배포·설정/Secret 주입·네트워크·영속 저장 연결과 복구 검증. 프론트는 배정된 범위 보조.

## 백엔드가 제공할 파일

- `be/cellsure/build.gradle` 또는 `be/cellsure/build.gradle.kts`, `settings.gradle(.kts)`
- `be/cellsure/gradlew`, `be/cellsure/gradlew.bat`, `be/cellsure/gradle/wrapper/gradle-wrapper.jar`, `gradle-wrapper.properties`
- Java toolchain 21 설정과 선택한 Gradle/Boot 버전의 호환성 확인. 가능하면 Wrapper 배포 checksum 고정.
- 기본 테스트·상태 확인 경로·실행 포트·필수 설정 목록. 샘플에는 비밀값을 넣지 않음.

현재 `build_backend.py`는 `be/cellsure/`의 단일 Gradle 프로젝트를 빌드합니다. 파일 누락·테스트 실패는 오류로 처리하며 CI가 조용히 SKIPPED하지 않습니다. 테스트의 `DB_HOST`·`DB_PORT`·`DB_NAME`·`DB_USERNAME`·`DB_PASSWORD`는 CI 임시 PostgreSQL을 가리킵니다. 앱 코드·업무 스키마를 이 설정 변경으로 수정하지 않습니다.

## 프론트 실행 기준

Node는 React/Vite 개발·빌드용이고 Java는 Spring Boot 실행용입니다. 버전 숫자를 맞추는 것이 아니라 API·로그인·환경변수·포트·배포 경로를 연결합니다. Node는 24.22.2, npm은 이 배포판에 포함된 11.19.1로 고정합니다. 초기 package.json의 `packageManager`·`engines`는 `infra/templates/frontend-package.fragment.json`을 참고합니다.

공식 근거: [Node 24.22.2 LTS](https://nodejs.org/en/blog/release/v24.22.2), [포함된 npm 버전](https://github.com/nodejs/node/blob/v24.22.2/deps/npm/package.json), [Vite 요구 버전](https://vite.dev/guide/).

## 설정 연결 시 확인할 것

| 설정 | 로컬·운영 연결 기준 | 구현 책임 |
| --- | --- | --- |
| DB 주소 | 로컬: 호스트에서 `127.0.0.1:15432`, 같은 Compose 네트워크는 `db:5432`(`DB_*`). 운영: `SPRING_DATASOURCE_*`를 Secret `rds-credentials`에서 주입 | BE·인프라 |
| DB 인증 | 로컬 비밀번호는 `.secrets/postgres_password`에만 생성. 운영은 Secret만 사용하며 브라우저에 전달하지 않음 | BE가 서버 설정/Secret 주입을 연결 |
| 프론트 API 주소 | 같은 도메인. Ingress가 `/api`는 백엔드(8080), `/`는 프론트(80)로 보내므로 CORS가 필요 없음. 세션 쿠키는 HttpOnly·Secure·SameSite=Lax | PM·BE·인프라 |
| OAuth | Google 로그인. callback은 `{baseUrl}/api/v1/auth/google/callback`이며 Ingress TLS 뒤 `X-Forwarded-*`를 따름. Secret `cellsure-google-oauth`([google-oauth.md](google-oauth.md)) | BE·PM·인프라 |
| AWS | S3는 `S3_BUCKET`·`AWS_REGION`과 IRSA. 장기 Access Key를 쓰지 않음 | BE·인프라 |
| 알림·모델 | Gmail 실발송 없음. 알림은 AX 중계기 pull, LLM은 AI/Data Agent가 OpenAI API 호출. CI·테스트는 실제 LLM API를 부르지 않음 | BE·AI/Data·인프라 |

환경변수의 실제 이름은 `be/cellsure/src/main/resources/application.yaml`이 기준입니다. 설정 이름만 추가해 놓고 실호출 차단이나 암호화를 구현했다고 보고하지 않습니다. 로컬 DB의 초기 사용자 권한은 개발 전용이며 운영 DB의 앱·마이그레이션·조회 Agent 권한 분리를 대체하지 않습니다.

## AX 배포(PingPong, 11/27)

- 이미지: `python3 infra/scripts/build_a2a.py --tag cellsure-ax:local`(AX 단위 시험 후 빌드, 푸시 없음). 한 이미지에 서비스 9종 + 1회성 `pseudonym-build`, 컨테이너 인자로 선택. 비루트 UID 10001, 읽기 전용 루트.
- 배포물: [`k8s/product/ax/`](../k8s/product/ax/README.md). 한 Pod 안 컨테이너 9개(루프백 통신), 복제본 1·Recreate, 상태는 RWO 볼륨 `/app/var`. 사내 MCP(8766)만 Service로 연다.
- Secret 이름: `cellsure-ax-secrets`(10개 키), `cellsure-service-keys`(BE용 3개 키). 값은 Git에 없다.
- 설정값: 프록시·사내 CA·IdP·Graph 주소·비용 상한·바인드 주소는 ConfigMap `cellsure-ax-config`. PoC 네트워크가 정해지면 값만 바꾼다.
- 아직 자동 배포가 아니다: `deploy_campus.py`와 `campus-deploy.yml`은 FE·BE만 다룬다. AX 이미지 게시·적용은 12/3 수동 절차이며 자동화는 PM·Infra 결정 사항(Actions 사용 전 고지 대상).
- 운영 Runbook(장애·비용 초과·롤백)은 [`k8s/product/ax/README.md`](../k8s/product/ax/README.md#운영-runbook).
