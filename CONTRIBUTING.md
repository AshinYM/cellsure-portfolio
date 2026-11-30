# 협업 방법

## 기본 흐름

프론트·백엔드·AI/Data·모바일은 해당 파트 원격 브랜치에서 작업 브랜치를 만들고 파트로 PR을 제출합니다. 인프라·공통 문서는 main 기준·main 대상입니다. 변경 내용과 테스트·빌드 결과를 확인한 뒤 병합하며, 파트 통합은 파트 → main PR로 진행합니다. 상세는 [파트별 브랜치 안내](docs/branch-workflow.md)를 따릅니다.

## 1. 작업 시작

작업 중인 변경을 정리한 뒤 맡은 파트의 최신 원격 기준에서 새 브랜치를 만듭니다. 아래는 백엔드 예시입니다. 프론트는 `frontend`, AI/Data 공통은 `ai-data`, 분석 트랙은 `ai-analysis`, 업무 자동화 트랙은 `ai-a2a`, 모바일은 `mobile`, 인프라·공통 문서는 `main`을 기준으로 합니다.

```bash
git fetch origin
git switch --no-track -c feat/CELL-번호-backend-작업명 origin/backend
```

위 브랜치명은 이름 예시입니다. 작업 목적에 맞게 바꿉니다. Jira 작업이 있으면 `feat/CELL-31-upload`처럼 키를 넣습니다.

클론한 뒤 한 번은 공유 git 훅을 설치합니다. 커밋 형식, AI 서명, 비밀값·현업 자료 커밋, `main` 직접 커밋·push를 막습니다. 코딩 에이전트 규칙은 [AGENTS.md](AGENTS.md)에 있습니다.

```bash
git config core.hooksPath .githooks
```

작업 브랜치 푸시 전에는 Gitleaks로 원격에 나가는 커밋을 검사합니다. macOS에서는 `brew install gitleaks`로 설치하고, 다른 환경에서는 [Gitleaks 설치 안내](https://github.com/gitleaks/gitleaks#installing)를 따릅니다. 검사에 실패하거나 Gitleaks를 찾을 수 없으면 푸시가 중단됩니다. 훅은 검사 결과에 비밀값을 출력하지 않습니다.

| 접두사 | 용도 | 예시 |
| --- | --- | --- |
| `feat/` | 기능 추가 | `feat/upload` |
| `fix/` | 오류 수정 | `fix/login` |
| `docs/` | 문서 변경 | `docs/api-guide` |
| `chore/` | 설정·유지보수 | `chore/docker` |

원본 자료는 개발 폴더에 복사하지 않고, 맡은 작업의 변경 파일만 선택해 스테이징합니다. 하나의 커밋에는 하나의 목적을 담고 [커밋 규칙](docs/git-commit-convention.md)을 따릅니다.

## 2. 작업 브랜치 푸시와 PR

커밋한 뒤 해당 작업 브랜치를 푸시합니다.

```bash
git push -u origin feat/CELL-번호-backend-작업명
gh pr create --base backend
```

PR base를 명시합니다. 개인 프론트 → `frontend`, 백엔드 → `backend`, AI/Data 공통 → `ai-data`, 인프라·공통 문서 → `main`입니다. AI/Data 분석 트랙은 `ai-analysis`, 업무 자동화 트랙은 `ai-a2a`로 개인 PR을 제출하고, 각 트랙은 `ai-data`로 통합합니다. main 최종 통합은 별도 PR로 준비하며, 전담 Infra 담당자 @AshinYM만 변경 내용과 검증 결과를 확인한 뒤 병합합니다. 에이전트는 담당자가 해당 병합을 명시적으로 요청한 경우에만 실행합니다. 파트 → main은 merge commit을 사용합니다.

- PR 제목은 팀 커밋 규칙에 맞춥니다.
- [PR 템플릿](.github/pull_request_template.md)에 변경 목적·내용·검증 결과·호환성 영향을 적습니다.
- 실행하지 않은 검증은 통과했다고 쓰지 않고 이유를 적습니다.
- 실제 관련 이슈만 연결합니다. 팀원 검토가 필요하면 리뷰어를 지정합니다.
- 현업 원본·개인정보·비밀값이 코드·문서·화면 첨부에 포함되지 않았는지 확인합니다.

## 3. 리뷰와 수정

- PR 작성자가 변경 내용과 검증 결과를 직접 확인할 수 있습니다. 팀원 리뷰는 필요에 따라 요청합니다.
- 리뷰어는 목적에 맞는 변경인지, 검증 결과와 호환성 영향이 적혔는지 확인합니다.
- 수정 요청이 있으면 같은 작업 브랜치에 새 커밋을 추가해 푸시합니다. 기존 커밋을 임의로 덮어쓰거나 강제 푸시하지 않습니다.
- 리뷰 뒤 변경이 추가되면 최신 변경과 검증 결과를 확인합니다. 추가 확인이 필요하면 리뷰어에게 변경 내용을 공유합니다.

## 4. 병합

변경 내용과 검증 결과를 확인한 뒤 전담 Infra 담당자 @AshinYM이 `main`으로 병합합니다. 담당자가 PR 작성자인 경우에도 직접 확인한 뒤 병합할 수 있습니다.

- 작업 목적이 하나인 PR은 `Squash and merge`를 권장합니다. 저장소의 다른 병합 방식을 기술적으로 비활성화한 것은 아닙니다.
- 최종 커밋 제목도 50자 이내·한글 설명·명사형·마침표 없음 규칙을 확인합니다. GitHub가 붙이는 PR 번호 등으로 길이가 달라지면 병합 화면에서 조정합니다.
- 이슈 연결과 필요한 `BREAKING CHANGE:` 설명은 최종 커밋에 유지합니다.
- AI 도구를 대상으로 하는 공동작성자 서명과 홍보 문구는 추가하지 않습니다.
- 다른 사람의 브랜치 삭제나 강제 푸시는 하지 않습니다. 작업 브랜치 정리는 작성자와 확인한 뒤 진행합니다.

## 5. 현재 보호 기능의 범위

2026-11-05 확인 결과, 현재 조직은 GitHub Free이며 이 Private 저장소의 브랜치 보호·Ruleset API는 403으로 제한됩니다. PR을 통한 반영과 병합 전 검증은 팀이 지키는 운영 원칙입니다. 로컬 훅의 직접 커밋·push 차단은 main에만 적용되며, 파트 통합 브랜치에도 직접 커밋·push하지 않는 팀 규칙은 별도로 지킵니다.

저장소는 Private으로 유지합니다. 유료 플랜 전환과 공개 전환은 하지 않았습니다. 이후 지원 환경이 바뀌면 다음을 확인해 보호 규칙으로 적용합니다.

- `main` 변경은 PR을 통해 반영
- 대화 해결 여부 확인
- 강제 푸시와 브랜치 삭제 제한
- 실제 CI가 생긴 뒤 통과한 검사 이름을 필수 조건에 추가

인프라·프론트엔드·백엔드 CI 워크플로우를 준비했습니다. 현재 앱이 있는 프론트·백엔드는 테스트·빌드를 실행하며, 앱 초기 생성 전의 SKIPPED 기록과 구분합니다. 실행 결과는 해당 PR의 Checks에서 확인합니다. 필수 상태 검사와 브랜치 보호 강제는 별도 설정 사항입니다.

참고: [GitHub 브랜치 보호 지원 범위](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches).

## 관련 문서

- [자료 보안 규칙](docs/security.md)
- [Git 커밋 컨벤션](docs/git-commit-convention.md)
- [PR 템플릿](.github/pull_request_template.md)
