# 서비스 실행 조건과 연결 계약

2026-11-06 준비 기준입니다. 인프라 담당은 주 인프라·보조 FE, PM은 메인 FE입니다. 확인되지 않은 항목을 임의로 팀 확정으로 올리지 않습니다.

| 항목 | 현재 기준 | 완료에 필요한 정보·담당 |
| --- | --- | --- |
| 백엔드 | **Java 21 + Gradle 확정** | Spring Boot 버전·Gradle Wrapper 버전은 BE 확인 |
| 백엔드 빌드 | `be/`의 Wrapper로 `clean test bootJar` | BE가 초기 프로젝트와 Wrapper 4개 파일 제공 |
| 실행 JAR | `be/cellsure/build/libs/`의 실행 JAR 1개. plain JAR 제외 | 백엔드 프로젝트 경로는 `be/cellsure/` |
| 백엔드 런타임 | Temurin Java 21 JRE, 비루트 UID 10001 | 실제 앱 기동·종료·상태 확인은 앱 코드 도착 후 검증 |
| 백엔드 포트 | 예시 8080 | BE 확인 후 앱·Compose·Service·probe 통일 |
| 프론트 | **React + Vite / Node 24.22.2 LTS / npm 11.19.1 확정** | TypeScript·React/Vite 버전·실제 앱 초기 생성은 PM과 진행. package-lock.json 관리 |
| 파서 | 언어·호출 방식·동시성 미정 | CORE/BE가 라이브러리 호출·별도 프로세스/API 여부 결정 |
| 모델 | 11/25 갱신. 개발·시연·고객사 운영의 LLM 호출은 AI Gateway를 거쳐 OpenAI API로 연결 | AI/Data와 Infra가 모델 ID, 외부 연결, Secret 주입, 운영 입력 검수와 오류·한도 동작을 확인 |
| 로컬 DB | PostgreSQL 17.11 개발용 제안, 공식 이미지 digest 고정 | 운영 버전·배치·pgvector 도입은 별도 결정 |
| 운영 DB | EKS 내부/PVC 또는 허용 외부 DB 미정 | 월요일 PVC·데이터 유지·외부 DB 허용 확인 후 결정 |
| 이미지 | 로컬 빌드만, Push 없음 | 제공 registry·빌드 환경·CPU 아키텍처·Pull 권한 확인 |
| 파일 저장 | S3 원본 보관 방향 | 버킷·리전·IAM 연결·암호화·권한은 제공 정보 확인 |

## 담당 경계

- PM: 화면 설계·프론트 개발 주관, Node·프론트 빌드 조건 합의.
- BE: 서버 인증·권한, DB 연결, Gmail/S3 연동 로직, 상태 확인과 안전한 종료, 마이그레이션.
- CORE/AI: 파서·모델 실행 조건·자원 요구·출처/오류 계약 정의.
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

| 설정 | 로컬 연결 기준 | 구현 책임 |
| --- | --- | --- |
| DB 주소 | 호스트에서 `127.0.0.1:15432`, 같은 Compose 네트워크에 앱을 추가하면 `db:5432` | BE·인프라 |
| DB 인증 | 비밀번호는 로컬 `.secrets/postgres_password`에만 생성 | BE가 서버 설정/Secret 주입을 연결. 브라우저에 전달하지 않음 |
| 프론트 API 주소 | 미정. API 경로·프록시·CORS·쿠키 정책을 함께 확인 | PM·BE |
| OAuth | callback 도메인·TLS·세션/쿠키 정책 미정 | BE·PM·인프라 |
| AWS·Gmail·모델 | 현재 Compose와 CI는 연결하지 않음 | 유료 API·메일 실호출은 기본 OFF/mock 방향을 앱에서 실제 구현·검증 |

필수 환경변수의 실제 이름은 앱 코드와 맞춰 확정합니다. 설정 이름만 추가해 놓고 실호출 차단이나 암호화를 구현했다고 보고하지 않습니다. 로컬 DB의 초기 사용자 권한은 개발 전용이며 운영 DB의 앱·마이그레이션·조회 Agent 권한 분리를 대체하지 않습니다.
