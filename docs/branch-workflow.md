# 파트별 통합 브랜치 사용 안내

2026-11-12부터 프론트·AI/Data·백엔드에 파트별 통합 브랜치를 적용했다. 모바일도 파트 통합 브랜치에서 먼저 확인한 뒤 `main`으로 통합한다. 인프라 작업 브랜치의 PR 대상은 `main`이다.

## PR 대상

| 작업 | 개인 작업 브랜치 예시 | PR 대상 | 기본 수정 영역 |
| --- | --- | --- | --- |
| 프론트 | `feat/CELL-번호-frontend-작업명` | `frontend` | `design-fe/` |
| AI/Data 공통 | `feat/CELL-번호-ai-data-작업명` | `ai-data` | `ai-data/` |
| AI/Data 분석 트랙 | `feat/CELL-번호-analysis-작업명` | `ai-analysis` | `ai-data/analysis/` |
| AI/Data 업무 자동화 트랙 | `feat/CELL-번호-a2a-작업명` | `ai-a2a` | `ai-data/a2a/` |
| 백엔드 | `feat/CELL-번호-backend-작업명` | `backend` | `be/` |
| 모바일 | `feat/CELL-번호-mobile-작업명` | `mobile` | `mobile/` |
| 인프라 | `chore/CELL-25-infra-db-restore` | `main` | `infra/` |
| 공통 운영 문서 | `docs/작업명` | `main` | 요청한 공통 문서 |

`frontend`, `ai-data`, `backend`는 `78f1680` main에서 생성했다. `ai-analysis`와 `ai-a2a`는 `ai-data`에서 생성했다. `mobile`은 CELL-216 작업을 위해 `main`에서 생성했다. 기존 개인 브랜치를 삭제하거나 진행 중인 코드를 옮기지 않았다. GitHub 기본 브랜치는 main이므로 개인 PR 생성 시 base를 위 표에 맞게 직접 선택한다.

## 새 작업 시작

예시는 백엔드다. `backend` 대신 위 표의 PR 대상 브랜치를 쓰고, CELL-번호는 실제 Jira 키로 바꾼다. 커밋하지 않은 변경이 있다면 현재 작업을 먼저 보존한다.

```sh
git fetch origin
git switch --no-track -c feat/CELL-번호-backend-작업명 origin/backend
```

분석 트랙은 `origin/ai-analysis`에서 분기해 `gh pr create --base ai-analysis`로 제출한다. 업무 자동화 트랙은 `origin/ai-a2a`에서 분기해 `gh pr create --base ai-a2a`로 제출한다. Jira 키가 아직 없으면 `feat/analysis-작업명`이나 `feat/a2a-작업명`을 사용한다. 기존 `feat/ai-data-analysis-…` 이름은 키 발급 후 새 형식으로 바꾼다.

기존 개인 작업 브랜치는 새로 만들거나 초기화하지 않고 차이·변경을 보존한 뒤 기준을 반영한다. 개인 작업은 통합 브랜치에 직접 커밋하지 않고 별도 작업 브랜치에서 한다.

```sh
git push -u origin feat/CELL-번호-backend-작업명
gh pr create --base backend
```

기존 개인 작업 브랜치는 강제 초기화하거나 다시 클론할 필요가 없다. 먼저 작업 내용을 보존하고, 파트 통합 브랜치와 차이·의존성을 확인한 뒤 PR 대상을 정한다. 다른 사람의 PR 대상은 작성자와 조율한다.

## 파트에서 main으로 통합

1. 한 개인 PR에는 한 작업만 담고 변경 파일 목록에서 다른 파트 파일이 섞이지 않았는지 확인한다.
2. 파트 담당자가 검토하고 해당 테스트·빌드를 확인한 뒤 개인 PR을 파트 또는 트랙 통합 브랜치로 병합한다. 기존 FE/BE CI는 PR 대상 브랜치와 관계없이 해당 변경 경로에 실행된다. AI/Data는 현재 정의된 테스트를 별도로 실행하고 근거를 PR에 적는다.
3. 연결 규격을 바꾸는 작업은 상대 파트와 API·필드·자료형·오류 형식을 먼저 합의한다. DB 스키마 변경은 BE 마이그레이션에서 관리한다.
4. AI/Data 파트 담당자는 `ai-analysis → ai-data`, `ai-a2a → ai-data` 통합 PR을 만들어 merge commit으로 병합한다. 파트 담당자가 `frontend → main`, `ai-data → main`, `backend → main`, `mobile → main` 통합 PR을 만든다. PR이 해당 파트에서 의도한 변경만 포함하는지 확인하고, main과 다른 파트의 최신 변경도 함께 검증한다.
5. 통합 PR도 되돌리기 쉬운 크기로 유지한다. 브랜치 간 이력을 유지하려면 파트 → main 통합은 merge commit을 사용한다. 개인 작업 → 파트는 기존 squash 권장안을 사용할 수 있다.
6. main 최종 병합은 전담 Infra @AshinYM이 변경 내용과 검증 결과를 확인한 뒤 수행한다. 담당자가 PR 작성자여도 직접 확인할 수 있으며, 팀원 리뷰는 필요할 때 요청한다. 에이전트는 담당자가 해당 병합을 명시적으로 요청한 경우에만 실행한다. auto-merge로 대신하지 않는다.
7. main 반영 후 `main → frontend/ai-data/backend/mobile` 동기화 PR로 공통 기준을 맞춘다. `ai-data`에 공통 변경을 반영한 뒤 `ai-data → ai-analysis`, `ai-data → ai-a2a` 동기화 PR로 트랙 기준을 맞춘다. 강제 push·reset으로 기존 작업을 지우지 않는다.

## 변경 범위와 되돌리기

- 브랜치는 폴더 접근 권한을 제한하지 않는다. 상대 파트 수정이 필요하면 담당자와 조율하고 별도 PR 또는 영향 설명을 남긴다.
- 공용 DB·Secret·Ingress는 브랜치와 무관하게 공유된다. 브랜치를 만들었다고 별도 실행 환경이 생기지는 않는다.
- 문제가 생기면 해당 PR을 revert하는 새 커밋/PR을 만든다. merge commit을 취소할 때는 어떤 부모를 기준으로 되돌릴지 확인하고, 이후 재통합 방법도 함께 기록한다.
- DB 마이그레이션과 데이터 변경은 코드 revert만으로 복구되지 않는다. BE와 데이터 보존·복구 절차를 따로 확인한다.
- 인프라 배포 경로·설정과 GitHub 기본 브랜치는 변경하지 않았다. 서버 보호 설정의 요금제 제한도 그대로이며, 브랜치 생성만으로 리뷰·직접 push 제한이 강제된다고 가정하지 않는다.

## 공통 규칙 반영

CONTRIBUTING.md·AGENTS.md·공유 훅은 PM 관리 대상이다. 파트 통합 경로·merge 방식·동기화 기준과 통합 브랜치 직접 커밋·push 방지의 변경요청은 Git에 올리지 않으며 필요시 Notion에 업데이트한다. 현재 공유 pre-commit·pre-push 훅이 직접 커밋·push를 막는 대상은 main뿐이다. 문서 경로·동기화 안내 정렬은 반영했고, 파트 통합 브랜치의 직접 커밋·push 자동 차단은 미구현인 잔여 요청이다.
