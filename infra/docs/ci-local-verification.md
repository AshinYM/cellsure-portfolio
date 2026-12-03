# GitHub Actions 중단 기간의 PR 검사 안내 (임시)

적용 기간: 2026-12-04 ~ 2027-01-01(GitHub Actions 무료 사용량이 다시 채워질 때까지). 작성: Infra.

## 1. 상황

- 조직 요금제가 Free이고 사용 한도(spending limit)가 0원이다. 12월 무료 사용량 2,000분을 12/4에 모두 써서 **GitHub 호스트 러너(`ubuntu-24.04`)의 작업이 시작되지 않는다.**
- PR·`main`에서 `Backend Java 21 Gradle`, `Frontend React Vite`, `Infrastructure checks`, `Mobile`, `Secret Security Scan`이 "실패"로 보이지만, **코드 실패가 아니라 작업이 시작되지 않은 것**이다. 작업 화면에 "recent account payments have failed or your spending limit needs to be increased"가 보인다.
- 캠퍼스 셀프호스팅 러너를 쓰는 워크플로(`campus-deploy.yml`, `ax-publish.yml`, `analysis-publish.yml`, `campus-db-*.yml`)는 정상 동작한다. `campus-deploy.yml`은 배포 전에 BE 테스트(`build_backend.py --with-test-postgres`)와 FE `test:ci`·빌드를 돌리고, 실패하면 배포하지 않는다.
- 다만 그 검사는 **`main`에 병합된 뒤에야** 돈다. 실패하면 캠퍼스는 이전 버전으로 남지만 `main`에는 깨진 코드가 들어간 상태가 된다.
- 그래서 이 기간에는 **`Campus PR checks`(`.github/workflows/campus-pr-checks.yml`)가 PR 검사를 캠퍼스 러너에서 대신 돌린다**(2장). 로컬에서도 같은 스크립트로 같은 검사를 돌릴 수 있다(3장).
- 호스트 러너 작업은 시작되지 않고 캠퍼스 러너는 GitHub 분을 쓰지 않으므로, 이 기간의 push·PR은 Actions 분을 쓰지 않는다. AGENTS.md 4장의 사용량 고지는 "호스트 러너 중단 중, 캠퍼스 PR 검사만 실행"으로 한 줄 적으면 된다.

## 2. 캠퍼스 PR 검사(`Campus PR checks`)

- 실행: 모든 PR(열기·push마다)과 수동 실행. 같은 저장소 브랜치의 PR만 돈다.
- 러너: 캠퍼스 셀프호스팅 러너 1대(`campus-deploy.yml`과 같은 러너). **한 번에 하나만 돌아서 PR 검사와 배포가 줄을 선다.** 같은 PR에 새로 push하면 이전 검사는 취소된다.
- 내용: `python3 infra/scripts/verify_local.py --base origin/<PR 대상>`. PR 대상 대비 바뀐 영역만 검사하고, 비밀값 검사는 항상 한다. 이미지 빌드와 CELL-148 메모리 측정(amd64 전용)은 하지 않는다. 결과 표는 작업 요약(Summary)에 남는다.
- 권한: 읽기 전용 토큰, 비밀값·OIDC 없음. 다만 **러너 맥에서 PR 코드가 그대로 실행된다.** 러너에는 캠퍼스 배포 도구가 있으므로, 팀 외부 기여자를 받지 않고 PR 코드를 리뷰하는 지금 규칙을 유지한다.
- 이 검사가 실패하면 병합하지 않는다. 러너가 꺼져 있어 대기 중이면 3장의 로컬 검증 결과로 대신한다.

## 3. 커밋·푸시 전에 할 일

1. 훅이 켜져 있는지 확인한다: `git config core.hooksPath` → `.githooks`. 아니면 `git config core.hooksPath .githooks`.
2. `pre-push` 훅이 푸시할 커밋을 Gitleaks로 검사한다. **이것이 Secret Security Scan을 대신한다.** Gitleaks가 PATH에 없으면 푸시가 막히니 설치해 둔다(예: `brew install gitleaks`). `--no-verify`로 우회하지 않는다.
3. 저장소 루트에서 `python3 infra/scripts/verify_local.py --base origin/<PR 대상>`을 돌리고(예: `--base origin/frontend`), 통과한 커밋을 푸시한다. 모든 영역을 돌리려면 `--all`. 끝에 PR에 붙일 결과 표가 나온다. 준비물은 아래 표.

## 4. 영역별 검사 명령

`verify_local.py`가 바뀐 영역에 따라 돌리는 명령과 같다. 하나만 따로 돌릴 때 쓴다.

| 영역 | 바뀐 경로 | 명령 | 준비물 |
| --- | --- | --- | --- |
| FE | `design-fe/**` | `cd design-fe && npm ci && npm run test:ci && npm run build` | Node `design-fe/.node-version`(24.22.2) |
| BE | `be/**` | `python3 infra/scripts/build_backend.py --with-test-postgres` (테스트 + bootJar + 이미지) <br> 빠르게 테스트만: `cd be/cellsure && ./gradlew test` (DB 접속 정보 필요, `be/README.md`) | Java 21, Docker |
| 모바일 | `mobile/**` | `cd mobile && npm ci --no-audit --no-fund && npm run test:ci && npm run build` | Node 24.22.2 |
| 인프라 | `infra/**` | `python3 -m compileall -q infra/dev infra/scripts && python3 -m unittest discover -s infra/scripts/tests && git diff --check` <br> PyYAML·kubectl이 없으면 AX·인사이트 매니페스트 테스트는 건너뛴다(skipped). 매니페스트를 고쳤으면 `python3 -m venv /tmp/ax && /tmp/ax/bin/pip install pyyaml==6.0.2` 뒤 `/tmp/ax/bin/python -m unittest discover -s infra/scripts/tests -p 'test_*manifest.py'` | Python 3, (매니페스트) kubectl |
| AI/Data | `ai-data/**` | `python3 -m unittest discover -s ai-data/tests` (트랙별 테스트가 있으면 함께). 원래 CI가 없어 `verify_local.py`·캠퍼스 검사에는 넣지 않았다 | Python 3, openpyxl |
| 훅 | `.githooks/**` | `python3 -m unittest discover -s .githooks/tests` | Python 3 |
| 문서만 | `docs/**`, `*.md` | 검증 생략 가능. OpenAPI를 고쳤으면 YAML 파싱만 확인 | - |

## 5. PR 작성 규칙

PR 본문 "검증 결과"에 `Campus PR checks` 결과 또는 `verify_local.py`가 마지막에 찍는 표를 붙인다. 실행하지 않은 검증은 통과했다고 쓰지 않는다.

```markdown
- GitHub 호스트 러너 중단 중(무료 사용량 소진, ~1/1). Campus PR checks 통과 / 아래는 로컬 검증 결과
- 검증: `python3 infra/scripts/verify_local.py`
- 실행 커밋: <SHA 7자리> (기준 origin/frontend)
- 바뀐 영역: frontend

| 검사 | 결과 | 시간 |
| --- | --- | --- |
| FE · `npm run test:ci` | 통과 | 95초 |
```

## 6. 병합 기준

| PR | 병합 전 확인 |
| --- | --- |
| 개인 작업 → 파트·트랙 브랜치 | `Campus PR checks`가 통과했거나, 작성자의 로컬 검증 결과(5장)가 PR에 있다. 로컬 결과면 검토자는 커밋 SHA가 PR head와 같은지 본다 |
| `main → 파트` 동기화 | 충돌이 없고 `main`에 이미 검증된 변경만 들어오면 결과 생략 가능 |
| 파트 → `main`, 인프라·공통 → `main` | `Campus PR checks` 통과가 기본이다. 최종 병합 담당자(AGENTS.md 9장)가 결과를 확인하고, BE·FE 변경이면 필요할 때 직접 다시 돌린다. 병합 뒤 `campus-deploy.yml`이 BE·FE 테스트를 한 번 더 돌리므로 그 결과도 확인한다 |

호스트 러너 워크플로(Backend·Frontend·Infrastructure·Mobile·Secret Scan)의 "실패" 표시만으로 병합을 막지 않는다. 대신 `Campus PR checks`나 로컬 검증 결과가 없으면 병합하지 않는다.

## 7. 끝나면

- 무료 사용량이 다시 채워지면(2027-01-01 예정) 원래대로 CI 결과를 기준으로 한다.
- 그 전에 사용 한도를 올리기로 팀이 정하면 이 안내를 그날로 끝낸다.
- 끝나면 `.github/workflows/campus-pr-checks.yml`을 지워 PR 검사가 두 번 돌지 않게 한다. `infra/scripts/verify_local.py`는 로컬 사전 검사용으로 남겨도 된다.
- 끝난 뒤 이 문서는 지우거나 "종료"로 표시한다.
