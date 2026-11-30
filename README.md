# CellSure

고정 양식 엑셀의 숫자를 읽고, 갭 소명·파일 승인·전사 추정 관리를 연결하는 CellSure 팀 개발 저장소입니다.

## 처음 참여하는 팀원

1. 아래 작업 영역과 [서비스 실행 조건](infra/docs/runtime-contract.md)을 확인합니다.
2. Git, Docker Compose v2 이상, Python 3을 준비합니다. 프론트 작업은 Node 24.22.2·npm 11.19.1, 백엔드 작업은 JDK 21이 필요합니다.
3. 저장소 루트에서 로컬 DB를 준비합니다. 초기화는 Git에서 제외되는 로컬 설정·비밀번호를 생성하고, 기존 값은 유지합니다.

```sh
python3 infra/dev/manage.py init
python3 infra/dev/manage.py config
python3 infra/dev/manage.py up
```

DB는 `127.0.0.1:15432`에서 실행됩니다. 작업 후 `python3 infra/dev/manage.py down`으로 정지하면 데이터 볼륨은 유지됩니다. 상세 연결·백업·복구 절차는 [인프라 실행 안내](infra/README.md)를 따릅니다.

프론트 앱(`design-fe/`)과 백엔드 앱(`be/cellsure/`)이 구현되어 있습니다. 위 명령은 개발용 DB만 실행합니다. 앱 실행은 [프론트 안내](design-fe/README.md)와 [백엔드 안내](be/README.md)를 따릅니다. 프론트 개발 서버는 기본으로 실제 백엔드 API에 연결합니다. 목 API는 테스트에서 사용합니다.

## 작업 영역

| 폴더 | 역할 | 현재 기술 기준 |
| --- | --- | --- |
| [design-fe](design-fe/README.md) | 디자인 시스템·사용자 화면 | TypeScript + React + Vite · Node 24.22.2 · npm 11.19.1 |
| [be](be/README.md) | 업무 API·양식 파서 | Spring Boot · Java 21 · Gradle |
| [ai-data](ai-data/README.md) | 합성 데이터·정답표·갭 임계 프로파일 | Python · unittest |
| [infra](infra/README.md) | 공통 실행 환경·컨테이너·배포 | 제공 EKS 기준 |
| [docs](docs/) | 협업·기술 문서 | 커밋·보안 규칙 |

라이브러리 버전은 `design-fe/package.json`·`package-lock.json`, `be/cellsure/build.gradle`·Gradle Wrapper에 정의되어 있습니다. 폴더 구분이 별도 서버나 배포 단위를 의미하지는 않습니다. 화면 개발은 PM이 주관하고, 인프라 담당은 주 인프라·보조 FE를 맡습니다.

## 현재 구현 범위와 검증 방법

2026-11-26 기준입니다. 캠퍼스 Flyway V1~V3 적용과 리마인드 스케줄러 배포를 확인했습니다(#382·393). 실제 캠퍼스 초기 등록, 조건 충족 리마인드 기록, 운영 전체 사이클(CELL-170)은 검증이 남았습니다.

| 영역 | 저장소에 있는 구현 | 검증 방법과 남은 범위 |
| --- | --- | --- |
| 프론트 | MVP 화면·읽기 전용 격자·실제 백엔드 연결, 테스트용 목 API | `design-fe/`에서 `npm run test:ci`, `npm run build`. 시나리오 Contingency·Ping 안내 수정은 frontend에 병합(#378). UI-13 조직별 금액 연동(#379)과 리마인드 설정 화면 수정(#397, CELL-204)도 frontend에 병합 |
| 백엔드 | 첨부1 양식 해석, 버전·갭·소명·검토·알림·권한 API, DB 마이그레이션 | `be/cellsure/`에서 `./gradlew test`. UI-13 조직별 금액 API는 main 병합(#386·388). Agent 제안 API 시제품 계약을 확인했으며 UI-16 연결과 운영 채택은 미결(CELL-200) |
| AI/Data | 공통 합성 샘플·정답표·임계 로더, 업무 자동화(A2A·MCP) 및 분석(RAG) 트랙(#394) | `python3 -m unittest discover -s ai-data/tests`. 템플릿을 읽는 생성·대조는 자료별 허용 범위 확인 필요 |
| CI | 백엔드 테스트·JAR·컨테이너 빌드, 프론트 테스트·빌드, 인프라 검사 | 경로가 맞는 PR·`main` push 또는 수동 실행. 실행별 결과는 해당 Actions run 확인 |

문서의 최신 정책과 남은 미결은 [개발문서 정렬 기록](docs/개발문서/README.md)을 확인합니다. AI/Data 최신 결정은 공통 문서에 반영했고, 파트 문서 본문은 [AI/Data 문서 PR #99](https://github.com/SKALA4-YS/CELLSURE/pull/99)로 분리했습니다. 파트의 main 통합·산출물 생성 완료와는 구분합니다. 파트 통합 브랜치의 추가 구현은 해당 브랜치의 README·PR을 확인합니다. 실제 API를 연결한 MVP 시연 흐름과 EKS의 현재 배포 상태는 별도 점검 대상입니다.

## 초기 CI 검증 기록

다음은 2026-11-06, PR #3 병합 커밋 `27fb86e`의 과거 기록입니다. 현재 앱 구현·빌드 상태를 뜻하지 않습니다.

| 검사 | 결과 | 의미 |
| --- | --- | --- |
| [인프라 CI](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151068942) | 통과 | 합성 데이터 DB 인증·영속성·백업 복원 및 Java 21 런타임 검증 |
| [프론트 CI](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151069033) | 앱 감지 통과 · 빌드 SKIPPED | 실제 프론트 코드가 없어 빌드하지 않음 |
| [백엔드 CI](https://github.com/SKALA4-YS/CELLSURE/actions/runs/42151068951) | 앱 감지 통과 · 빌드 SKIPPED | 실제 백엔드 코드가 없어 Gradle 테스트·이미지 빌드하지 않음 |

현재 프론트·백엔드 CI는 앱 코드의 테스트·빌드를 실행하도록 구성되어 있습니다. 아래 11/6 준비 문서는 당시 기록으로 읽고, 실행 조건은 각 영역 README를 확인합니다.

- [준비·검증 상태와 남은 작업](infra/docs/pre-monday-status.md)
- [월요일 EKS 확인 목록](infra/docs/monday-checklist.md)
- [담당별 실행 조건·연결 계약](infra/docs/runtime-contract.md)

## 자료 보안

- 현업 원본과 개인정보를 외부 AI 도구에 입력하지 않습니다.
- AI에는 실명·숫자·민감정보를 제거하거나 가상 데이터로 바꾼 검수 사본만 사용합니다.
- 팀원은 사용하는 AI 서비스의 학습 거부 설정을 확인합니다.
- 현업 원본·개인정보·자격증명은 Private 저장소에도 커밋하지 않습니다.
- 자세한 기준은 [보안 규칙](docs/security.md)을 확인합니다.

## 협업 규칙

[파트별 브랜치 안내](docs/branch-workflow.md)에 따라 프론트·AI/Data·백엔드·모바일은 작업 브랜치 → 파트 통합 브랜치(`frontend`·`ai-data`·`backend`·`mobile`) → `main` 순서로 PR을 작성합니다. 인프라 작업 브랜치의 PR 대상은 `main`입니다. 리뷰·보안 기준은 [협업 방법](CONTRIBUTING.md)을 따릅니다.

커밋 전 [Git 커밋 컨벤션](docs/git-commit-convention.md)을 확인합니다.

PR을 작성할 때는 [PR 템플릿](.github/pull_request_template.md)에 변경 목적·내용·검증 결과·호환성 영향을 적습니다.
