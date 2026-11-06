# 월요일 전 인프라 준비 상태

2026-11-06 검증 기준입니다. 인프라 준비는 [PR #3](https://github.com/SKALA4-YS/CELLSURE/pull/3)으로 병합됐고 병합 커밋은 `27fb86e`입니다. 로컬 검증·GitHub CI 실행·EKS 배포 결과를 구분합니다.

## 확정한 개발 기준

- 프론트: React + Vite, Node **24.22.2 LTS**, npm **11.19.1**, package-lock.json.
- 백엔드: Spring Boot, **Java 21 + Gradle**. Boot·Wrapper 버전은 초기 코드 생성 때 확인.
- 역할: PM 메인 FE, 사용자 인프라 주담당·보조 FE.

## 실제 확인한 것

| 항목 | 결과 | 범위 |
| --- | --- | --- |
| Compose 설정 | 통과 | 비밀값은 출력하지 않고 구성 검증 |
| PostgreSQL 기동·인증 | 통과 | 독립 테스트 프로젝트, 비밀번호를 사용한 TCP 조회 |
| DB 재시작·재생성 | 통과 | 컨테이너 재시작 및 down/up 뒤 동일 합성 값 확인 |
| DB 백업·복원 | 통과 | custom dump를 별도 DB에 복원한 뒤 값 일치 |
| Java 런타임 Dockerfile | 통과 | 합성 JAR, Java 21, UID 10001, read-only rootfs, 네트워크 차단 |
| 프론트 빌드 도우미 | 통과 | 고정 Node/npm으로 의존성 없는 합성 프로젝트의 npm ci·build 실행 |
| 앱 코드 누락 처리 | 통과 | 실제 FE/BE가 없으면 빌드 도우미 exit 2. CI는 명시적 SKIPPED |
| 인프라 CI | GitHub 실행 통과 | 합성 DB 인증·영속성·백업 복원, Java 21 런타임, 스크립트 검사 |
| FE·BE CI | 앱 감지 통과 · 빌드 SKIPPED | 실제 앱 코드가 없어 프론트 빌드·Gradle 테스트·앱 이미지 빌드를 실행하지 않음 |
| CI 문법 | 로컬 검사 통과 | actionlint 1.7.12, 3개 파일 |
| EKS 점검 스크립트 | 로컬 점검 통과 | bash 문법·가짜 kubectl로 15개 호출의 context/namespace와 읽기 전용 동작 확인 |
| Kubernetes 예시 | YAML 파싱만 확인 | 실제 API 스키마·RBAC·quota·배포 검증 전 |
| 문서·제외 규칙 | 확인 | 내부 링크, 로컬 .env·비밀번호·검증 기록 Git 제외 |

상세 기계 판독 결과는 Git에서 제외된 `.cache/infra/`에 있습니다. 독립 검증용 컨테이너·볼륨·임시 이미지는 테스트 후 정리합니다. 개발용 `cellsure-dev` 스택은 자동으로 상시 구동하지 않습니다.

## 앱 코드가 들어오면 연결할 것

1. PM: React/Vite 프로젝트와 package-lock.json, 실제 빌드·lint/test:ci 스크립트 제공. [프론트 설정](../../design-fe/README.md) 적용.
2. BE: Java 21 Gradle 프로젝트·Wrapper·기본 테스트·bootJar 제공. [실행 조건](runtime-contract.md) 확인.
3. FE/BE: API 주소·오류 응답·로그인 쿠키/CORS·포트·헬스체크·종료 동작 합의.
4. CORE/AI: 파서·모델 실행 방식, 상태 확인, 동시성, 임시/영속 파일 경로, CPU/GPU/RAM 요구 제공.
5. 실제 빌드 산출물로 앱 기동·이미지·상태 확인을 검증하고 프론트 정적 파일 서빙·서비스 연결을 구성. 현재 합성 검증을 제품 통합 성공으로 간주하지 않음.

## 월요일에만 완료할 수 있는 것

[EKS 확인 목록](monday-checklist.md)의 접속·namespace·RBAC·quota·PVC·registry·외부 접속·S3 IAM·GPU 조건을 받은 뒤 최소 배포부터 확인합니다. 운영 DB 배치와 백업 저장소, TLS·도메인·OAuth callback을 지금 확정하지 않습니다.

GitHub 실행 근거: [인프라](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151068942), [프론트](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151069033), [백엔드](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151068951). Jira 작업은 [등록 초안](jira-tasks.md)만 작성했으며 실제 생성하지 않았습니다.
