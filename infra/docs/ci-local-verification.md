# GitHub Actions 중단 기간의 로컬 검증 안내 (임시)

적용 기간: 2026-12-04 ~ 2027-01-01(GitHub Actions 무료 사용량이 다시 채워질 때까지). 작성: Infra.

## 1. 상황

- 조직 요금제가 Free이고 사용 한도(spending limit)가 0원이다. 12월 무료 사용량 2,000분을 12/4에 모두 써서 **GitHub 호스트 러너(`ubuntu-24.04`)의 작업이 시작되지 않는다.**
- PR·`main`에서 `Backend Java 21 Gradle`, `Frontend React Vite`, `Infrastructure checks`, `Mobile`, `Secret Security Scan`이 "실패"로 보이지만, **코드 실패가 아니라 작업이 시작되지 않은 것**이다. 작업 화면에 "recent account payments have failed or your spending limit needs to be increased"가 보인다.
- 캠퍼스 셀프호스팅 러너를 쓰는 워크플로(`campus-deploy.yml`, `ax-publish.yml`, `analysis-publish.yml`, `campus-db-*.yml`)는 정상 동작한다. `campus-deploy.yml`은 배포 전에 BE 테스트(`build_backend.py --with-test-postgres`)와 FE `test:ci`·빌드를 돌리고, 실패하면 배포하지 않는다.
- 다만 그 검사는 **`main`에 병합된 뒤에야** 돈다. 실패하면 캠퍼스는 이전 버전으로 남지만 `main`에는 깨진 코드가 들어간 상태가 된다. PR 단계의 검사(모바일·인프라·Secret Scan 포함)는 아래 로컬 검증으로 대신한다.
- 막혀 있는 동안 push·PR은 Actions 분을 쓰지 않는다. AGENTS.md 4장의 사용량 고지는 이 기간에는 "Actions 중단 중"으로 한 줄 적으면 된다.

## 2. 커밋·푸시 전에 할 일

1. 훅이 켜져 있는지 확인한다: `git config core.hooksPath` → `.githooks`. 아니면 `git config core.hooksPath .githooks`.
2. `pre-push` 훅이 푸시할 커밋을 Gitleaks로 검사한다. **이것이 Secret Security Scan을 대신한다.** Gitleaks가 PATH에 없으면 푸시가 막히니 설치해 둔다(예: `brew install gitleaks`). `--no-verify`로 우회하지 않는다.
3. 바꾼 영역의 검증 명령(3장)을 돌리고, 통과한 커밋을 푸시한다.

## 3. 영역별 로컬 검증 명령

CI 워크플로와 같은 명령이다. 저장소 루트에서 실행한다.

| 영역 | 바뀐 경로 | 명령 | 준비물 |
| --- | --- | --- | --- |
| FE | `design-fe/**` | `cd design-fe && npm ci && npm run test:ci && npm run build` | Node `design-fe/.node-version`(24.22.2) |
| BE | `be/**` | `python3 infra/scripts/build_backend.py --with-test-postgres` (테스트 + bootJar + 이미지) <br> 빠르게 테스트만: `cd be/cellsure && ./gradlew test` (DB 접속 정보 필요, `be/README.md`) | Java 21, Docker |
| 모바일 | `mobile/**` | `cd mobile && npm ci --no-audit --no-fund && npm run test:ci && npm run build` | Node 24.22.2 |
| 인프라 | `infra/**` | `python3 -m compileall -q infra/dev infra/scripts && python3 -m unittest discover -s infra/scripts/tests && git diff --check` <br> PyYAML·kubectl이 없으면 AX·인사이트 매니페스트 테스트는 건너뛴다(skipped). 매니페스트를 고쳤으면 `python3 -m venv /tmp/ax && /tmp/ax/bin/pip install pyyaml==6.0.2` 뒤 `/tmp/ax/bin/python -m unittest discover -s infra/scripts/tests -p 'test_*manifest.py'` | Python 3, (매니페스트) kubectl |
| AI/Data | `ai-data/**` | `python3 -m unittest discover -s ai-data/tests` (트랙별 테스트가 있으면 함께) | Python 3 |
| 훅 | `.githooks/**` | `python3 -m unittest discover -s .githooks/tests` | Python 3 |
| 문서만 | `docs/**`, `*.md` | 검증 생략 가능. OpenAPI를 고쳤으면 YAML 파싱만 확인 | - |

## 4. PR 작성 규칙

PR 본문 "검증 결과"에 다음을 적는다. 실행하지 않은 검증은 통과했다고 쓰지 않는다.

```markdown
- GitHub Actions 중단 중(무료 사용량 소진, ~1/1). 아래는 로컬 검증 결과
- 실행 커밋: <SHA 7자리>
- `npm run test:ci`: 78개 파일 845건 통과, 줄 커버리지 96.9%
- `npm run build`: 통과
- pre-push Gitleaks: 통과
```

## 5. 병합 기준

| PR | 병합 전 확인 |
| --- | --- |
| 개인 작업 → 파트·트랙 브랜치 | 작성자의 로컬 검증 결과(4장)가 PR에 있다. 검토자는 결과의 커밋 SHA가 PR head와 같은지 본다 |
| `main → 파트` 동기화 | 충돌이 없고 `main`에 이미 검증된 변경만 들어오면 결과 생략 가능 |
| 파트 → `main`, 인프라·공통 → `main` | 최종 병합 담당자(AGENTS.md 9장)가 결과를 확인하고, BE·FE 변경이면 필요할 때 직접 다시 돌린다. 병합 뒤 `campus-deploy.yml`이 BE·FE 테스트를 한 번 더 돌리므로 그 결과도 확인한다 |

GitHub의 "실패" 표시만으로 병합을 막지 않는다. 대신 로컬 검증 결과가 없으면 병합하지 않는다.

## 6. 끝나면

- 무료 사용량이 다시 채워지면(2027-01-01 예정) 원래대로 CI 결과를 기준으로 한다.
- 그 전에 사용 한도를 올리기로 팀이 정하면 이 안내를 그날로 끝낸다.
- 끝난 뒤 이 문서는 지우거나 "종료"로 표시한다.
