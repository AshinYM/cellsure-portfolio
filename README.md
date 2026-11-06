# CellSure

팀 공동 개발 저장소입니다.

## 작업 영역

| 폴더 | 역할 | 현재 기술 기준 |
| --- | --- | --- |
| [design-fe](design-fe/README.md) | 디자인 시스템·사용자 화면 | React + Vite |
| [be](be/README.md) | 업무 API | Spring Boot |
| [ai-data](ai-data/README.md) | 엑셀 파싱·정규화·AI/Data 처리 | 구현 방식 미정 |
| [infra](infra/README.md) | 공통 실행 환경·컨테이너·배포 | 제공 EKS 기준 |
| [docs](docs/) | 협업·기술 문서 | 커밋·보안 규칙 |

실제 앱 코드는 아직 초기 생성 전입니다. 백엔드는 **Java 21 + Gradle**, 프론트는 **React + Vite / Node 24.22.2 LTS + npm 11.19.1** 기준입니다. Spring Boot·Gradle Wrapper 및 React/Vite 버전은 초기 생성 때 확정합니다. [인프라 안내](infra/README.md)에 로컬 DB 실행·복구 검증, Java 런타임 이미지, CI와 EKS 준비 절차를 정리했습니다. 폴더 구분이 별도 서버나 배포 단위를 의미하지는 않습니다.

## 자료 보안

- 현업 원본과 개인정보를 외부 AI 도구에 입력하지 않습니다.
- AI에는 실명·숫자·민감정보를 제거하거나 가상 데이터로 바꾼 검수 사본만 사용합니다.
- 팀원은 사용하는 AI 서비스의 학습 거부 설정을 확인합니다.
- 현업 원본·개인정보·자격증명은 Private 저장소에도 커밋하지 않습니다.
- 자세한 기준은 [보안 규칙](docs/security.md)을 확인합니다.

## 협업 규칙

[협업 방법](CONTRIBUTING.md)에 따라 작업 브랜치 → PR → 다른 팀원 1명 이상 승인 → `main` 병합 순서로 진행합니다.

커밋 전 [Git 커밋 컨벤션](docs/git-commit-convention.md)을 확인합니다.

PR을 작성할 때는 [PR 템플릿](.github/pull_request_template.md)에 변경 목적·내용·검증 결과·호환성 영향을 적습니다.
