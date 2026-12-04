# AGENTS.md — 코딩 에이전트 협업 규칙

이 저장소에서 일하는 모든 코딩 에이전트(Claude Code, Codex, agy 등)가 따르는 규칙입니다. 사람 팀원의 협업 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)에 있고, 이 문서는 에이전트에게 추가로 필요한 규칙만 적습니다.

## 0. 우선순위

규칙이 서로 다르면 다음 순서를 따릅니다.

1. 지금 대화에서 사람이 직접 한 지시
2. 팀 규칙: [CONTRIBUTING.md](CONTRIBUTING.md), [자료 보안 규칙](docs/security.md), [커밋 컨벤션](docs/git-commit-convention.md), 이 문서
3. 개인 에이전트 설정(전역 CLAUDE.md, ECC 규칙, 플러그인 등)

개인 설정이 팀 규칙과 다르면 팀 규칙을 따릅니다. 특히 커밋·PR 형식은 개인 설정의 기본값(영문 제목, AI 공동작성자 서명 등)을 쓰지 않습니다.

브랜치 생성 기준·PR 대상·병합 방식은 현재 적용 중인 [파트별 브랜치 안내](docs/branch-workflow.md)와 이 문서 9장을 따릅니다. `CONTRIBUTING.md`의 파트별 기준과 PR 대상도 같은 규칙을 따릅니다. `main` 최종 병합 담당자는 이 문서 9장의 전담 규칙을 따릅니다. 리뷰·보안·커밋 규칙은 계속 따릅니다.

## 1. 작업 시작 전에 읽을 것

1. 맡은 작업과 현재 브랜치를 확인하고, 9장 표에 따라 기준 브랜치와 PR 대상을 정합니다. 프론트는 `frontend`, 백엔드는 `backend`, AI/Data 공통은 `ai-data`, 분석 트랙은 `ai-analysis`, 업무 자동화 트랙은 `ai-a2a`, 모바일은 `mobile`, 인프라·공통 운영 문서는 `main`입니다.
2. `git config core.hooksPath`가 `.githooks`인지 확인합니다. 아니면 사람에게 `git config core.hooksPath .githooks` 실행을 요청합니다(9장).
3. `python3 .githooks/check-sync`를 실행해 `origin/main`, 파트 기준 브랜치, 원격 작업 브랜치의 상태를 확인합니다. 파트는 통합 브랜치명 또는 `feat/CELL-번호-frontend-작업명`처럼 파트가 들어간 작업 브랜치명에서 읽습니다. 규칙 밖 이름이면 파트 기준이 자동 선택되지 않으므로 해당 파트와도 별도로 비교합니다. 원격에 로컬에 없는 변경이 있으면 **그 응답에서 다른 작업(파일 읽기 포함)을 하지 말고 질문 하나만 하고 멈춥니다.** 로컬만 앞선 경우·미커밋 변경·내용이 같은 병합 또는 squash 커밋 차이만으로는 묻지 않습니다. 조회 실패는 확인하지 못한 사실을 알리되 차단하지 않으며, 최신이라고 기록하지 않습니다.
   - 질문: 경고 내용을 그대로 보여 주고 "맞추고 진행 / 이대로 진행" 중 고르게 합니다. Claude Code는 질문 도구(AskUserQuestion)에 header `동기화`를 붙여 묻습니다.
   - "맞추고 진행"을 고르면 **선택한 기준 브랜치와 이력 상태에 맞는 명령**을 에이전트가 실행합니다. 파트 작업 브랜치에 `origin/main`을 무조건 rebase·merge하지 않습니다. 개인 작업 브랜치는 해당 파트 또는 트랙의 최신 변경을 반영하고, `main`의 공통 변경은 9장의 동기화 PR 경로로 반영합니다. 공유·이미 push한 브랜치에는 임의 rebase·강제 push를 하지 않습니다. 커밋하지 않은 변경이 있으면 미추적 파일도 별도 백업 등으로 보존한 뒤 맞추고 복원합니다. 충돌이 나면 멈추고 사람에게 알립니다. 사람이 고르기 전에는 pull·rebase·merge하지 않습니다(4장 "이력 재작성").
   - "이대로 진행"을 고르면 맞추지 않고 작업하고, 인계서에 그 사실을 적습니다.
4. `.handoff/<현재 브랜치명>.md`가 있으면 이 파일을 먼저 읽습니다(5장).
5. [README.md](README.md)와 작업할 폴더의 README(`be/`, `ai-data/`, `design-fe/`, `mobile/`, `infra/`)를 읽습니다.
6. [개발문서 README](docs/개발문서/README.md)의 읽는 순서대로 맡은 작업의 요구사항 ID를 찾습니다.

Claude Code는 `.claude/settings.json`의 SessionStart 훅으로 시작·재개·새 대화(`/clear`)·압축·분기 때 3번을 확인합니다. 원격에 로컬에 없는 변경이 있으면 PreToolUse 훅이 `동기화` 질문에 답을 받을 때까지 질문 도구 말고는 모든 도구를 막습니다. 답변은 확인한 원격 ref·커밋별로 같은 세션의 재개·압축 후에도 유지되며, 원격에 새 변경이 생기면 다시 묻습니다. PreToolUse에서는 10분마다 원격을 다시 조회합니다. 조회·입력·상태 확인 실패는 알리되 도구를 막지 않습니다. 브랜치명 규칙 밖 파트의 추가 비교는 Claude Code도 직접 합니다. `--claude-gate`는 Claude Code의 `AskUserQuestion` 전용이므로 Codex(`.codex/hooks.json`)·agy 등 다른 도구는 게이트 훅을 이관·복사하지 말고, `python3 .githooks/check-sync`를 직접 실행해(또는 `SessionStart` 경고만 두고) 위 질문 규칙을 스스로 지킵니다.

## 2. 기준 문서와 변경 범위

- **기획서가 단일 기준입니다.** 문서끼리 다르면 [기획서](docs/개발문서/01_기획/CellSure_기획서_261107.md)를 따릅니다. 기획서를 바꿔야 할 것 같으면 직접 고치지 말고 사람에게 묻습니다.
- **요청하지 않은 변경은 하지 않습니다.** 요청에 없는 컬럼·테이블·API 필드·화면 요소·구조·설정·의존성은 추가하지 말고 제안만 합니다. 반영하는 변경에는 요구사항 ID(FR-/FN-/API-/UI-)를 근거로 댑니다.

### 작업 영역 경계

- 맡은 영역 폴더(`be/`, `ai-data/`, `design-fe/`, `mobile/`, `infra/`) 안에서만 수정합니다.
- 다른 영역을 고쳐야 하면 먼저 사람에게 알리고, PR 본문 "영향 및 주의사항"에 그 영역과 이유를 따로 적습니다.
- 예외: 결함 조치 기록(`docs/결함조치/<파트>.md`)은 영역 폴더 밖이지만 자기 파트 파일에 씁니다(10장).
- DB 스키마는 `docs/개발문서/04_ERD/`를 직접 고치지 않고 BE의 마이그레이션 파일로만 바꿉니다. ERD 반영이 필요하면 PM에게 전달하고 필요시 Notion의 변경요청에 업데이트합니다.
- API 요청·응답은 [OpenAPI](docs/개발문서/05_API/cellsure-openapi.yaml)가 기준입니다. 명세와 다르게 구현해야 하면 구현을 바꾸기 전에 PM에게 전달하고 필요시 Notion의 변경요청에 업데이트합니다.

### 공통 문서는 PM만 수정

다음 파일은 PM만 수정합니다.

- `docs/개발문서/` 아래 전체(기획서·WBS·명세·ERD·API·화면)
- `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `docs/security.md`, `docs/git-commit-convention.md`
- `.githooks/`, `.claude/settings.json`

작업 중인 사람이 PM인지 모르면 묻습니다. PM이 아니면 위 파일을 직접 고치지 않고 변경이 필요한 내용을 PM에게 전달합니다. PM은 요청을 검토해 반영하거나 반려합니다.

**변경요청은 Git에 올리지 않으며, 필요시 Notion에 업데이트합니다.** 변경요청 대장을 커밋하거나 같은 PR에 추가하지 않습니다. 기존 문서의 `변경요청.md` 등록 안내도 이 규칙으로 대체합니다. Notion에 실제로 쓰는 작업은 4장의 사람 확인 규칙과 대화에서 지정한 담당을 따릅니다.

## 3. 보안: 자료를 읽기 전에 묻기

다음 자료는 **열기 전에** 사람에게 두 가지를 묻고, 답을 받은 뒤에 읽습니다.

- 대상: `[보안주의] 멘토링 및 현업 자료/`, `참고자료/`, 현업에서 받은 것으로 보이는 엑셀·PPT·문서·회의 자료, 개인정보가 있을 수 있는 파일
- 질문: ① 이 파일을 읽어도 되나요? ② 마스킹(개인정보·실명·민감 숫자 제거)을 마친 검수 사본인가요?

추가 규칙:

- 한 파일을 허락받았다고 다른 파일이나 폴더 전체를 허락받은 것으로 보지 않습니다.
- 읽어도 된다는 허락과 저장소에 올려도 된다는 허락은 따로 확인합니다([자료 보안 규칙](docs/security.md) 2·4장).
- 실명 대신 팀원 코드나 역할(PM, FE1~2, BE1~3, AI/Data1~3, Infra)을 씁니다.
- 비밀값(`.env` 실설정, 비밀번호, API 키, 토큰, 접속 정보)은 출력하거나 커밋하거나 프롬프트에 붙이지 않습니다.

자동 장치(규칙을 대신하지 않고 보조합니다):

- Claude Code는 `.claude/settings.json`에 따라 위 폴더를 읽기 전에 확인 창을 띄웁니다. 확인 창이 뜨지 않는 도구(Codex, agy 등)나 셸 명령(`cat` 등)으로 읽을 때도 위 질문은 똑같이 합니다.
- `.githooks/pre-commit`이 비밀값 패턴, `.env`, 현업 자료 경로, `.handoff/`, `fixtures/synthetic/` 밖의 업무 파일 형식(엑셀·CSV·PPT·워드), 개인 에이전트 설정·작업 사본(`.claude/settings.local.json`, `.claude/worktrees/`, `CLAUDE.local.md`, `AGENTS.local.md`, `.codex/`, `.gemini/`) 커밋을 막습니다. 팀 공유 설정 `.claude/settings.json`은 커밋합니다. 오탐이면 훅을 우회하지 말고 사람에게 확인받습니다.

## 4. 사람 확인이 필요한 작업

### 서브 에이전트·외부 CLI

서브 에이전트나 다른 CLI 세션(Codex, agy 등)을 새로 띄우기 전에 **목적·모델·추론 강도**를 제안값과 함께 한 번에 묻고, 답을 받은 뒤 띄웁니다.

- 예: "목적: 파서 단위 테스트 검수 / 모델: sonnet / 강도: high로 띄울까요?"
- 비용은 각자 부담하므로, 직접 할 수 있는 일이면 "직접 할까요, 띄울까요"로 선택지를 줍니다.
- 이미 허락받아 띄운 세션에 후속 지시를 보낼 때는 다시 묻지 않습니다.
- 사람이 "알아서 해"라고 하면 그때만 에이전트가 정하고, 무엇으로 정했는지 한 줄로 알립니다.

### GitHub Actions 사용 전 고지

이 저장소는 Private이라 Actions 사용량과 artifact·캐시 저장 용량(무료 0.5GB)을 팀이 함께 씁니다. 다음 작업은 **하기 전에** 알립니다.

- 워크플로를 실행시키는 push·PR
- 수동 워크플로 실행(`workflow_dispatch`)
- 워크플로 파일의 추가·수정
- artifact 업로드나 캐시 추가

알릴 내용은 세 가지입니다. ① 어떤 워크플로가 어떤 트리거로 실행되는지 ② 무엇을 얼마나 저장하는지(artifact 크기 × 보관 기간, 캐시) ③ 현재 사용량입니다. 현재 사용량은 다음 명령으로 조회해 함께 보여 줍니다.

```sh
gh api repos/SKALA4-YS/CELLSURE/actions/artifacts --jq '{count: .total_count, bytes: ([.artifacts[].size_in_bytes] | add) // 0}'
gh api repos/SKALA4-YS/CELLSURE/actions/cache/usage
```

현재 워크플로와 실행 경로는 다음과 같습니다(`.github/workflows/`).

| 워크플로 | 실행 조건 |
| --- | --- |
| `backend.yml` | 모든 PR(대상 브랜치 무관)·`main` push 중 `be/**`, `infra/containers/backend.Dockerfile`, `infra/scripts/build_backend.py`, `infra/scripts/tests/test_build_backend.py`, `.github/workflows/backend.yml` 변경 |
| `frontend.yml` | 모든 PR(대상 브랜치 무관)·`main` push 중 `design-fe/**`, `infra/scripts/build_frontend.py`, `.github/workflows/frontend.yml` 변경 |
| `infra.yml` | 모든 PR(대상 브랜치 무관)·`main` push 중 `infra/**`, `.github/workflows/infra.yml`, `.gitignore` 변경 |
| `mobile.yml` | 모든 PR(대상 브랜치 무관)·`main` push 중 `mobile/**`, `.github/workflows/mobile.yml` 변경 |
| `ax-publish.yml` | 수동 실행(`workflow_dispatch`)만, `main`에서. 캠퍼스 셀프호스팅 러너에서 AX 이미지를 빌드해 ECR에 `ax-<SHA>`로 게시(쿠버네티스 변경 없음, GitHub 분 사용 없음) |
| `campus-db-preflight.yml` | 수동 실행(`workflow_dispatch`)만, `main`에서. 캠퍼스 셀프호스팅 러너에서 읽기 전용 Job으로 PostgreSQL·Flyway 버전 확인(GitHub 분 사용 없음) |
| `campus-db-registration.yml` | 수동 실행만, `main`에서. 캠퍼스 셀프호스팅 러너. `check`는 읽기 전용 개수 점검, `apply`·`reset`은 S3 백업(`pg_dump`) 후 `campus_registration.sql` 적용(`reset`은 2026 회차·업로드 초기화 후 재등록), `backup`은 DB와 AX 저장소 스냅숏을 S3에 저장(AX 1~2분 중지), `restore`는 직전 상태를 자동 백업한 뒤 스냅숏으로 복원(BE·AX 5~10분 중지). 조직 키·이름 파일은 러너 로컬에서만 읽음(GitHub 분 사용 없음) |
| `campus-deploy.yml` | `main` push 중 `be/**`, `design-fe/**`, 배포 매니페스트·빌드 스크립트 등 변경. 캠퍼스 셀프호스팅 러너에서 BE·FE 테스트·이미지 빌드 후 ECR 게시·EKS 배포(GitHub 분 사용 없음). 수동 실행 없음 |
| `analysis-publish.yml` | 수동 실행만, `main`에서. 캠퍼스 셀프호스팅 러너에서 연간 인사이트 분석 이미지를 ECR에 게시(쿠버네티스 변경 없음, GitHub 분 사용 없음) |
| `campus-pr-checks.yml` | 모든 PR(열기·push마다)·수동 실행. 캠퍼스 셀프호스팅 러너에서 PR 대상 대비 바뀐 영역(BE·FE·모바일·인프라·훅)의 테스트와 Gitleaks를 실행(`infra/scripts/verify_local.py`, 이미지 빌드 제외). GitHub 분 사용 없음. **Actions 한도 소진 기간(~2027-01-01) 임시**, 이후 삭제 |
| `hello-deploy.yml` | `chore/CELL-23-cloud-onboarding` push 중 `infra/containers/hello/**`, `.github/workflows/hello-deploy.yml` 변경 |
| `secret-scan.yml` | 모든 PR·merge queue(변경 경로 무관), 또는 수동 실행. 코드와 Git 이력을 검사하며 artifact·캐시를 새로 올리지 않음 |

`campus-deploy.yml`을 뺀 표의 워크플로는 모두 `workflow_dispatch` 수동 실행을 지원합니다. `hello-deploy.yml`의 배포 job은 수동 실행도 `chore/CELL-23-cloud-onboarding` 브랜치에서만 실행됩니다. 실행 전 사용량·저장량 고지는 수동 실행에도 적용합니다.

CI가 필요 없는 변경이면 커밋 메시지 **본문**에 `[skip ci]`를 넣을지 제안합니다(제목 50자 규칙 때문에 제목에는 넣지 않습니다).

### Actions 한도 소진 시 PR 전 로컬 검증

Actions가 사용량·결제 한도로 시작되지 않으면, **PR에 올릴 최종 변경을 로컬에서 먼저 검증**합니다. 코드 변경의 검증 범위는 파일 경로뿐 아니라 영향받는 파트와 연동까지 포함하며, 정확한 명령·버전·필수 서비스는 최신 `.github/workflows/`와 파트 README를 기준으로 삼습니다.

| 변경 범위 | 로컬에서 먼저 확인 |
| --- | --- |
| FE | `python3 infra/scripts/build_frontend.py` (버전·lockfile, 의존성 설치, 정의된 lint·시험·빌드). 이미지·실행 설정 변경은 `--image-tag cellsure-frontend:local --platform linux/amd64`를 추가해 이미지도 빌드하고, `python3 infra/scripts/verify_frontend_runtime.py`로 합성 파일 기반 런타임 검사 |
| BE | Java 21 + 격리된 시험용 PostgreSQL에서 `python3 infra/scripts/build_backend.py --with-test-postgres --tag cellsure-backend:local --platform linux/amd64` (Gradle 시험·bootJar·이미지). 빌드 스크립트를 바꿨으면 `backend.yml`의 스크립트 단위 시험도 실행 |
| AI/Data | 공통은 `python3 -m unittest discover -s ai-data/tests`, 분석은 README 환경에서 `python -m pytest ai-data/analysis/tests`, AX는 `ai-data/a2a`에서 `python -m unittest discover -s tests`. 이미지 변경은 해당 빌드 스크립트의 로컬 빌드까지 확인 |
| 모바일 | `mobile`에서 잠금 버전으로 `npm ci --no-audit --no-fund`, `npm run test:ci`, `npm run build`. 네이티브·실기기 영향은 별도 검증 |
| 인프라 | `infra.yml`에서 변경에 해당하는 스크립트 단위 시험·매니페스트·런타임/백업 복구 검증을 선택. Compose·DB는 격리된 로컬 시험 환경에서만 실행 |
| 문서만 | PR 범위와 참조·명령·경로를 대조하고 `git diff --check`. 코드 빌드가 해당하지 않더라도 커밋 훅과 비밀값 검사는 생략하지 않음 |

- 실제 서비스 DB·클라우드 자격증명·현업 데이터·실제 LLM 호출을 검증에 사용하지 않습니다. 필요한 로컬 서비스가 꺼져 있거나 없으면 PM과 확인하며, 자동으로 환경이나 배포 상태를 바꾸지 않습니다.
- PR의 **검증 결과**에 검증한 커밋, 명령, 환경(OS·아키텍처와 필요 시 런타임/DB), 결과를 적고 **미실행 항목과 이유**도 분리합니다. 검증한 코드가 바뀌면 영향받는 시험을 다시 실행합니다. 필요한 로컬 시험이 실패하면 고쳐서 재시험하고, 실행할 수 없으면 사유를 기록해 Draft로만 공유합니다.
- 로컬 통과가 GitHub 체크의 성공을 뜻하지 않습니다. 원격 비밀값 스캔, ARM 맥과 다른 네이티브 amd64 계측, ECR/EKS 배포·캠퍼스 검증 등은 실제로 실행한 환경의 증거가 없으면 미검증으로 둡니다. 기존 브랜치 보호·필수 체크·병합 권한은 유지하며, 한도 부족을 이유로 `[skip ci]`나 보호 규칙 우회를 사용하지 않습니다. 필수 원격 체크가 막혀 있으면 병합하지 않고, 한도 복구 후 재실행합니다. 단, 한도 소진 기간에는 캠퍼스 러너의 `Campus PR checks`(`campus-pr-checks.yml`) 통과를 필수 체크로 보며, 호스트 러너 워크플로(Backend·Frontend·Infrastructure·Mobile·Secret Scan)가 시작되지 않아 생긴 "실패"만으로는 병합을 막지 않습니다. 상세는 [CI 중단 기간 안내](infra/docs/ci-local-verification.md)를 따릅니다.

### 그 밖에 묻고 할 작업

- 강제 푸시, 다른 사람 브랜치 삭제, 이력 재작성
- 데이터나 파일 삭제·덮어쓰기, DB 볼륨 초기화
- 의존성 추가, 외부 서비스(Jira·Notion·Slack 등)에 쓰기

## 5. 인계서

작업을 이어받을 다음 세션이나 다른 에이전트를 위해 인계서를 **계속** 기록합니다. 사용량 한도가 임박했을 때만 쓰는 것이 아닙니다.

- 위치: `.handoff/<브랜치명>.md`. 브랜치명의 `/`는 `-`로 바꿉니다(예: `feat/upload` → `.handoff/feat-upload.md`).
- `.handoff/`는 Git에서 제외되며, 커밋하거나 외부에 올리지 않습니다. 작업 중에 본 자료 경로나 미검수 내용이 섞일 수 있기 때문입니다([자료 보안 규칙](docs/security.md) 4장의 "개인 인수인계 문서").
- 큰 단계가 끝날 때마다 아래에 이어서 적습니다. 기존 기록을 덮어쓰지 않습니다.
- PR을 올릴 때 공유해도 되는 핵심만 PR 본문의 "검증 결과"·"영향 및 주의사항"에 옮깁니다.

```markdown
## YYYY-MM-DD HH:MM · <에이전트/모델>
- 지시 원문: (사람이 한 지시를 그대로)
- 한 일: (변경 파일, 요구사항 ID)
- 확인 방법과 결과: (실행한 명령과 결과. 실행하지 않았으면 그렇다고 적기)
- 남은 일:
- 막힌 점·사람에게 물을 것:
```

## 6. 코딩 규칙

ECC 공통 규칙을 요약한 것입니다. 형식·도구 설정은 각 영역을 처음 만들 때 정하는 설정을 따릅니다.

- **불변성**: 객체를 그 자리에서 고치지 말고 새 값을 만들어 반환합니다.
- **작게 유지**: 함수는 50줄 미만, 파일은 800줄 미만(테스트·생성 파일 제외), 중첩은 4단계 이하로 둡니다. 조건이 쌓이면 이른 반환을 씁니다.
- **단순하게**: 실제로 필요하기 전에는 추상화·옵션·"나중을 위한" 코드를 만들지 않습니다. 표준 라이브러리와 이미 설치된 의존성을 먼저 씁니다.
- **입력 검증**: 시스템 경계(사용자 입력, 업로드 파일, 외부 API 응답)에서 스키마로 검증하고, 실패는 명확한 메시지로 빨리 알립니다.
- **오류 처리**: 오류를 조용히 삼키지 않습니다. 화면에는 이해할 수 있는 메시지를, 서버 로그에는 상세 맥락을 남기되 비밀값과 개인정보는 남기지 않습니다.
- **상수**: 의미 있는 기준값·한도·지연 시간은 이름 붙은 상수나 설정으로 둡니다.
- **디버그 코드**: 지금은 개발 단계라 `console.log`·`System.out.println` 같은 디버그 출력을 커밋해도 됩니다(11/17 PM 결정). 비밀값·개인정보·현업 원본 값은 출력하지 않습니다. 운영 배포 전에 다시 금지하고 정리합니다.
- **보안**: SQL은 파라미터 바인딩으로 작성하고, 화면 출력은 이스케이프하며, 비밀값은 환경변수나 비밀 저장소에서 읽습니다.

### 영역별

- **BE (`be/`, Java 21 + Spring Boot + Gradle)**: 값 타입과 DTO는 `record`를 쓰고 필드는 기본적으로 `final`로 둡니다. 공개 API는 `List.copyOf()` 같은 방어 복사본을 반환합니다. 금액·수치는 `double`이 아니라 `BigDecimal`로 다룹니다.
- **FE (`design-fe/`, TypeScript + React + Vite, Node 24.22.2)**: 브라우저 코드와 환경변수에 비밀값을 넣지 않습니다. 세부 설정·Astryx 기준·`npm run test:ci` 커버리지 기준은 `design-fe/README.md`를 따릅니다.
- **AI/Data (`ai-data/`, Python)**: 현재 합성 데이터·임계 프로필 등 Python 스크립트와 `unittest` 테스트(`python3 -m unittest discover -s ai-data/tests`)가 있습니다. 구성·자료 취급은 `ai-data/README.md`를 따릅니다. 첨부1 양식 파서는 `be/cellsure/`의 Java 코드이며, AI/Data 폴더를 별도 API 서버로 정한 것은 아닙니다.

### LLM API 사용

팀 LLM API 예산은 **월 $350**입니다(코딩 에이전트 비용과 별개).

- MVP의 엑셀 구조 인식·값 판독·정규화·갭·승인 업무는 LLM 없이 양식 설정과 코드로 구현합니다(기획서 GR-4·5, 11.1).
- LLM은 기획서 8·9장의 허용 범위인 개발용 합성 데이터의 산출근거·사유 문구(M7-1), 고도화 Agent의 질문 해석·조회·글 검색·요약과 소명·반려 사유·집계 검토 요약의 초안 작성(사람이 확정, M6), 연간 갭 분석·제언(E4)에 씁니다. 셀 값·금액을 LLM이 만들거나 고치게 하지 않으며, Agent가 답하는 숫자는 DB 조회 결과만 씁니다. 개발·시연·고객사 운영의 LLM 호출은 OpenAI API를 사용합니다. 운영 입력은 기획서 9.2와 자료 보안 규칙에 따라 승인 범위 안에서 최소화·가명화하고 검수합니다.
- 테스트와 CI에서는 실제 LLM API를 부르지 않습니다. 녹화한 응답이나 목(mock)을 씁니다.
- 모델을 바꾸거나 LLM 호출을 새로 추가하면 PR 본문에 호출 위치, 모델, 호출 1회 예상 토큰·비용을 적습니다.
- API 키는 환경변수로만 받고, 프롬프트·응답 로그에 현업 원본이나 개인정보를 남기지 않습니다.

## 7. 테스트(TDD)

새 기능과 버그 수정은 테스트를 먼저 씁니다.

1. 원하는 동작을 테스트로 먼저 쓰고, 실행해서 **실패하는 것을 확인**합니다(RED).
2. 그 테스트가 통과할 만큼만 구현합니다(GREEN).
3. 테스트가 통과하는 상태를 유지하며 정리합니다(REFACTOR).
4. 커버리지를 확인합니다. 목표는 **80% 이상**입니다.

- 테스트 이름은 검사하는 동작을 설명하게 짓습니다(예: `△ 표기를 음수로 변환한다`).
- 테스트는 준비(Arrange) → 실행(Act) → 확인(Assert) 순서로 씁니다.
- 테스트가 실패하면 테스트가 아니라 구현을 고칩니다. 테스트가 틀렸다면 왜 틀렸는지 PR에 적습니다.
- 파서·정규화·버전 계보·Gap 규칙은 [개발문서](docs/개발문서/README.md)의 정답 표와 명세의 예시를 테스트 케이스로 씁니다. 실제 현업 값은 테스트 데이터로 쓰지 않습니다(3장).
- 실행하지 않은 테스트는 통과했다고 쓰지 않습니다.

### 테스트 데이터(합성 픽스처)

- 엑셀·CSV 등 업무 파일 형식의 테스트 데이터는 `fixtures/synthetic/` 아래에만 둡니다. 다른 위치는 `.gitignore`와 pre-commit 훅이 막습니다.
- 픽스처는 DART 공시 재무제표나 직접 만든 가상 값으로만 만듭니다. 현업 원본을 복사하거나 일부만 바꿔 쓰지 않습니다.
- 픽스처를 추가하면 `fixtures/synthetic/README.md`에 파일명, 생성 방법(출처·스크립트), 검수자(역할 슬롯)를 적습니다.
- `.gitignore`는 아직 이 폴더를 예외로 열지 않았습니다. 첫 픽스처를 올릴 때 PM 승인을 받고 `.gitignore` 예외를 같은 PR에 추가합니다.

## 8. 문서 작성 규칙

개발 문서는 다음 에이전트가 읽고 작업하는 기반입니다.

- 표, enum 목록, OpenAPI YAML처럼 기계가 읽을 수 있는 형식을 우선합니다.
- 고정 ID(FR-, FN-, API-, UI-)로 서로 참조합니다. 이미 붙은 ID는 바꾸거나 다시 쓰지 않습니다.
- 모호한 서술 대신 필드·상태·오류를 명시합니다. 미결 사항은 `TBD(Q-xx)`로 표시합니다.

## 9. Git·PR

[파트별 브랜치 안내](docs/branch-workflow.md)에 따라 브랜치를 운영하고, 리뷰·보안은 [CONTRIBUTING.md](CONTRIBUTING.md), 커밋 형식은 [커밋 컨벤션](docs/git-commit-convention.md)을 따릅니다.

### 작업 브랜치와 PR 대상

| 작업 | 새 작업 브랜치의 기준 | 개인 작업 PR 대상 | 최종 통합 |
| --- | --- | --- | --- |
| 프론트 (`design-fe/`) | `origin/frontend` | `frontend` | `frontend → main` PR |
| 백엔드 (`be/`) | `origin/backend` | `backend` | `backend → main` PR |
| AI/Data 공통 (`ai-data/`) | `origin/ai-data` | `ai-data` | `ai-data → main` PR |
| AI/Data 분석 트랙 (`ai-data/analysis/`) | `origin/ai-analysis` | `ai-analysis` | `ai-analysis → ai-data → main` PR |
| AI/Data 업무 자동화 트랙 (`ai-data/a2a/`) | `origin/ai-a2a` | `ai-a2a` | `ai-a2a → ai-data → main` PR |
| 모바일 (`mobile/`) | `origin/mobile` | `mobile` | `mobile → main` PR |
| 인프라 (`infra/`) | `origin/main` | `main` | 작업 브랜치 → `main` PR |
| 공통 운영 문서·에이전트 지침 | `origin/main` | `main` | 작업 브랜치 → `main` PR |

- **개인 개발은 별도 작업 브랜치에서 합니다.** `main`·`frontend`·`backend`·`ai-data`·`ai-analysis`·`ai-a2a`·`mobile`에 직접 커밋하거나 push하지 않습니다. 이 브랜치들에 변경을 반영할 때는 PR을 사용합니다.
- 새 작업은 최신 원격 기준에서 만듭니다. 예를 들어 백엔드는 `git fetch origin` 후 `git switch --no-track -c feat/CELL-번호-backend-작업명 origin/backend`를 사용합니다. 프론트·AI/Data·인프라·공통 문서는 위 표에 맞춰 기준과 작업명을 바꿉니다. 기존 작업 브랜치는 새로 만들거나 강제로 초기화하지 않고, 기존 변경과 기준 브랜치의 차이를 먼저 확인합니다.
- AI/Data 트랙 개인 브랜치는 `feat/CELL-번호-analysis-작업명`, `feat/CELL-번호-a2a-작업명` 형식으로 만듭니다. Jira 키가 아직 없으면 `feat/analysis-작업명`, `feat/a2a-작업명`을 사용합니다. 기존 `feat/ai-data-analysis-…` 이름은 `ai-data` 파트로 읽히므로 Jira 키 발급 후 새 형식으로 바꿉니다. 트랙 브랜치에도 직접 push하지 않고 PR로만 반영하며, 트랙별 `requirements.txt`는 각 폴더에 둡니다.
- 모바일 개인 브랜치는 `feat/CELL-번호-mobile-작업명` 형식으로 만들고 `mobile`을 대상으로 PR을 제출합니다.
- **PR 생성 시 base를 명시합니다.** 예를 들어 백엔드 개인 PR은 `gh pr create --base backend`입니다. GitHub 기본 브랜치가 `main`이라는 이유로 개인 파트 작업 PR을 `main`으로 보내지 않습니다. 기존 PR의 base 변경은 작성자와 조율합니다.
- PR의 변경 내용과 해당 테스트·빌드 결과를 확인한 뒤 병합합니다. 작성자가 직접 확인할 수 있으며, 팀원 리뷰는 필요할 때 요청합니다. 개인 작업 → 파트는 작업 목적이 하나인 경우 squash를 권장하고, 파트 → `main` 통합 PR은 브랜치 간 이력을 보존하도록 merge commit을 사용합니다.
- AI/Data 파트 담당자가 `ai-analysis → ai-data`, `ai-a2a → ai-data` 통합 PR을 만들고 merge commit으로 병합합니다.
- 파트 담당자가 `frontend → main`, `backend → main`, `ai-data → main`, `mobile → main` 통합 PR을 만듭니다. 해당 파트의 의도한 변경만 포함되는지 확인하고 다른 파트와의 연결도 검증합니다. PR 생성만으로 `main`에 반영되는 것은 아닙니다.
- `main` 반영 후 공통 기준을 맞출 때는 `main → frontend/backend/ai-data/mobile` 동기화 PR을 사용합니다. `ai-data`에 공통 변경을 반영한 뒤 `ai-data → ai-analysis`, `ai-data → ai-a2a` 동기화 PR로 트랙 기준을 맞춥니다. 통합 브랜치를 강제 push·reset하지 않습니다.
- **`main → ai-data` 동기화 PR은 merge commit으로 병합합니다.** GitHub에서는 `Create a merge commit`, CLI에서는 `gh pr merge --merge`를 사용해 두 브랜치의 이력을 연결합니다.
- 커밋·push·PR 생성·병합은 사람이 요청한 범위에서만 합니다. 문서·코드 수정 요청을 받았다는 이유로 자동 병합하지 않습니다. Actions를 실행시키는 push·PR은 4장에 따라 먼저 알립니다.

### main 최종 병합 담당자

- **`main`으로 들어오는 모든 PR의 최종 병합은 Infra 담당자 `@AshinYM` 한 명만 수행합니다.** `frontend/backend/ai-data/mobile → main` 통합 PR과 인프라·공통 문서 작업 브랜치 → `main` PR에 모두 적용합니다.
- 그 전의 개인 작업 브랜치 생성·커밋·push·PR 작성·리뷰와 작업 브랜치 → 파트 통합 브랜치 병합은 기존 역할 분담대로 진행합니다. 파트 담당자는 통합 PR을 준비하고 변경 내용과 검증 결과를 정리해 최종 병합 담당자에게 넘깁니다.
- 다른 팀원의 에이전트는 `main` 대상 PR을 준비하고 검증할 수 있지만 병합을 실행하지 않습니다. `main` 대상 auto-merge나 병합용 봇·워크플로를 활성화해 전담 절차를 대신하지 않습니다. `@AshinYM`의 에이전트도 본인이 해당 병합을 명시적으로 요청한 경우에만 실행합니다.
- 최종 병합 담당자가 PR 작성자인 경우에는 변경 내용과 해당 테스트·빌드 결과를 직접 확인한 뒤 병합할 수 있습니다. `main → 파트` 동기화 PR은 대상이 파트 브랜치이므로 기존 담당 절차를 유지합니다.
- 이 항목은 팀과 에이전트의 운영 규칙입니다. 현재 비공개 저장소의 요금제 제한으로 GitHub 브랜치 보호·Ruleset을 사용할 수 없어, 다른 계정의 `main` 병합 권한을 서버에서 차단한 상태는 아닙니다. 팀원의 기존 작업·파트 병합 권한은 유지합니다.

### 커밋·PR 작성 규칙

- 작업 브랜치는 `feat/`, `fix/`, `docs/`, `chore/` 접두사를 사용합니다.
- Jira 작업이 있으면 브랜치명과 PR 제목 또는 본문에 키를 넣습니다(예: `feat/CELL-31-upload`). 인계서 첫 기록에도 같은 키를 적습니다.
- 커밋 제목은 `타입(범위): 한글 명사형 설명` 형식으로, 50자 이내에 마침표 없이 씁니다.
- **AI 공동작성자 서명(`Co-Authored-By`)과 "Generated with ..." 같은 홍보 문구를 넣지 않습니다.**
- 사람이 요청했을 때만 커밋·푸시합니다. 푸시나 PR이 Actions를 실행시키면 먼저 알립니다(4장).
- 변경 파일만 골라 스테이징합니다(`git add -A` 금지). 커밋 전에 `.handoff/`, 비밀값, 현업 자료가 섞이지 않았는지 확인합니다.
- PR 본문은 [PR 템플릿](.github/pull_request_template.md)을 채웁니다.

### 공유 git 훅

`.githooks/`의 훅이 위 규칙 일부를 강제합니다. GitHub Free라 서버 쪽 브랜치 보호가 없기 때문입니다. **현재 `pre-commit`·`pre-push`가 직접 커밋·push를 막는 브랜치는 `main`뿐**입니다. 파트·트랙 통합 브랜치에 직접 커밋·push하지 않는 규칙은 에이전트가 직접 지킵니다. `check-sync`는 `main`·브랜치명에서 읽은 파트 또는 트랙 기준(작업 브랜치명의 `analysis`→`ai-analysis`, `a2a`→`ai-a2a`)·추적 중인 원격 작업 브랜치를 비교하며, 이름 규칙 밖 파트는 1장에 따라 별도로 확인합니다. 클론마다 한 번 설치합니다.

```sh
git config core.hooksPath .githooks
```

| 훅 | 막는 것 |
| --- | --- |
| `commit-msg` | 커밋 형식 위반(타입·범위 목록, 한글 설명, 50자, 마침표), AI 공동작성자 서명·"Generated with" 문구 |
| `pre-commit` | `main` 직접 커밋, 비밀값·현업 자료·인계서·업무 파일 커밋(3장) |
| `pre-push` | `main` 직접 push 차단, 작업 브랜치의 푸시 대상 커밋을 Gitleaks로 검사 |
| `post-checkout` | 막지 않음. 브랜치를 바꾸거나 만들 때 원격에 로컬에 없는 변경이 있으면 `[sync]` 경고를 보여 줌(`check-sync` 호출). 내용이 같은 커밋 차이는 제외 |
| `check-sync --claude-gate` | Claude Code 전용(`.claude/settings.json`의 PreToolUse·PostToolUse). 원격의 새 변경에 `동기화` 답변을 받기 전까지 질문 도구 말고는 모두 막음. 답변은 ref·커밋별 유지, 10분마다 원격 재조회. 확인 실패는 안내만 함 |

- `--no-verify`로 훅을 우회하지 않습니다. 막히면 원인을 고치고, 오탐이면 사람에게 알립니다.
- 훅 테스트: `python3 -m unittest discover -s .githooks/tests`

## 10. 결함 조치 기록

WBS 6.2.1 결함 조치 결과서의 원자료를 파트별로 쌓습니다. 양식과 예시는 [결함 조치 기록 README](docs/결함조치/README.md)에 있습니다.

- **언제**: 테스트·빌드 실패, 기대와 다른 동작, 배포·실행 환경 문제 중 원인을 찾아 고쳤을 때마다 기록합니다. 바로 고친 오타와 TDD RED 단계 실패는 기록하지 않습니다.
- **어디에**: 자기 파트 파일 `docs/결함조치/<frontend|backend|ai-data|infra>.md` 맨 아래에 이어 붙입니다. 기존 기록은 고치거나 지우지 않습니다.
- **함께 올리기**: 고친 커밋과 같은 커밋 또는 같은 PR에 넣습니다. 사람이 따로 요청하지 않아도 에이전트가 기록합니다. 커밋·push는 9장대로 사람이 요청한 범위에서만 합니다.
- **항목**(순서 고정): 날짜·역할 슬롯·제목, 관련 ID, 발생 현상, 대상, 목적, 원래 의도한 결과, 해결방법 제안, 실제 해결방법, 검증 결과
- **보안**: 3장을 따릅니다. 실명 대신 역할 슬롯을 쓰고, 현업 원본 값·개인정보·비밀값은 적지 않습니다. 실행하지 않은 검증은 통과했다고 쓰지 않습니다.
- 병합 충돌이 나면 양쪽 기록을 모두 남기고 날짜순으로 둡니다.
