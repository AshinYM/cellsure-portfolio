# 백엔드

Spring Boot 기반 업무 API를 개발하는 영역입니다.

## 담당 범위

- 인증·접근 권한 처리
- 업무 로직과 API 제공
- DB·파일 저장소·파서 연동

**Java 21 + Gradle**을 사용합니다. Spring Boot 프로젝트는 `be/cellsure`에 있습니다. 자세한 [실행 조건](../infra/docs/runtime-contract.md)을 확인합니다.

Gradle Wrapper는 9.8.2 배포본의 SHA-256을 검증합니다. Wrapper 버전을 바꿀 때 `distributionSha256Sum`도 해당 배포본의 공식 값으로 갱신합니다.

## 구현과 문서 기준

첨부1 파서는 `be/cellsure/` 내부 Java 컴포넌트입니다. AI/Data의 Python 합성·평가 도구와 별도이며 FastAPI 파서 서버를 전제로 두지 않습니다. 첨부2·3은 양식 설정·업로드·정규화·적재·인식 결과까지 MVP-1 범위지만, 공통 업로드 기반만으로 양식별 구현·합성 파일 검증 완료로 판단하지 않습니다(FR-E1-01·04, CELL-80·91).

정책은 [기획서](../docs/개발문서/01_기획/CellSure_기획서_261107.md)·[OpenAPI](../docs/개발문서/05_API/cellsure-openapi.yaml)를 따릅니다. 11/16 최신 MVP 정책과 실제 구현 차이는 [갭 정의서 GD-26](../ai-data/docs/CellSure_갭정의서_v0.2_261112.md)·[오류 정의서 9장](../ai-data/docs/CellSure_오류정의서_v0.1_261112.md)에 남겼습니다.

Google 세션 로그아웃(API-AUTH-08)은 `POST /api/v1/auth/logout`으로 요청합니다. 브라우저는 `XSRF-TOKEN` 쿠키 값을 `X-XSRF-TOKEN` 헤더로 보냅니다. BE는 세션을 무효화하고 `JSESSIONID` 삭제 헤더와 HTTP 200 JSON을 반환합니다. CSRF 검증에 실패하면 403을 반환하고 세션을 유지합니다. [로그아웃 API 명세](../docs/개발문서/05_API/CellSure_API명세_v0.1.md#api-auth-08-로그아웃)

## 로컬 PostgreSQL 연결

기본값은 `localhost:5432/cellsure`이며, DB 사용자명은 실행 중인 OS 사용자명, 비밀번호는 빈 값입니다. DBeaver에서 만든 DB의 접속 정보가 다르면 다음 환경변수를 지정합니다.

| 변수 | 기본값 |
| --- | --- |
| `DB_HOST` | `localhost` |
| `DB_PORT` | `5432` |
| `DB_NAME` | `cellsure` |
| `DB_USERNAME` | OS 사용자명 |
| `DB_PASSWORD` | 빈 값 |

```sh
cd be/cellsure
./gradlew bootRun
```

비밀번호를 사용하는 DB라면 실행 환경에 `DB_PASSWORD`를 설정합니다. 저장소에 비밀번호를 기록하지 않습니다. `./gradlew test`도 실제 DB에 접속하므로 같은 접속 정보가 필요합니다.

합성 샘플 대조 시험(`Attachment1Sample*`, 정답표와 칸 단위 비교)은 세트 폴더를 지정해야 실행되고, 지정하지 않으면 건너뜁니다. 세트는 현업 코드가 들어 있어 저장소에 넣지 않으므로 로컬에서만 돌립니다(S02 5건 약 2~3분). 60개 파일 파싱 결과를 함께 들고 비교하므로 시험 작업자 힙은 `build.gradle`에서 2GB로 둡니다.

```sh
CELLSURE_SAMPLE_DIR=<S02_연간60 폴더 경로> ./gradlew test --tests '*Attachment1Sample*'
```

파일 단위 차단은 오류 변형 세트 `E02_차단7`로 따로 확인합니다(파일마다 차단·확인 필요가 manifest의 기대 처리와 같은지, 오류 위치가 정답표와 같은지).

```sh
CELLSURE_ERROR_SET_DIR=<E02_차단7 폴더 경로> ./gradlew test --tests '*Attachment1ErrorSetTest'
```

첫 실행 때 Flyway가 `src/main/resources/db/migration/V1__initial_schema.sql`을 적용해 32개 업무 테이블과 제약조건·인덱스를 생성합니다. 이후에는 `flyway_schema_history`를 확인해 재실행하지 않습니다. 이미 테이블이 있는 DB에는 이 초기 마이그레이션을 바로 적용할 수 없으므로 먼저 기존 스키마와 이 DDL의 차이를 확인해야 합니다. JPA는 스키마를 자동 변경하지 않고 검증만 합니다.

## 시연용 합성 시드(로컬·개발 DB 전용)

업로드는 원장·확인된 양식 개정이 있어야 받고, 갭 계산은 회차·갭 기준이 있어야 합니다. 이 데이터를 만드는 API는 명세에 없으므로 `cellsure/db/seed/dev_seed.sql`로 넣습니다. Flyway 경로 밖이라 앱이 자동으로 적용하지 않습니다. 운영 DB에는 넣지 않습니다.

```sh
cd be/cellsure
psql -h localhost -d cellsure \
  -v layout="$(cat src/main/resources/template-layouts/attachment1.json)" \
  -f db/seed/.env.org-keys.psql \
  -f db/seed/.env.org-names.psql \
  -f db/seed/dev_seed.sql
```

- 경영기획 2명, 조직 담당자 5명(조직 A~E), 첨부1 양식과 CONFIRMED 개정, 갭 기준(합성 프로필 SYN-01), 2026 원장 5개, 2026-01~12 회차와 원장마다 제출 대상을 넣습니다
- 회차 월은 합성 세트 manifest의 기준월입니다. 업로드할 때 그 월 회차의 `cycle_target_id`를 넘깁니다. 원장의 첫 파일은 회차 없이 올려 승인합니다(첫 승인 = 연초 계획 기준선)
- 열린 회차(`OPEN`)는 `open_month` 하나입니다. 기본값은 `2026-09-01`입니다. FE는 열린 회차 가운데 가장 늦은 것을 지금 회차로 봅니다
- **마감된(닫힌) 회차의 제출 대상으로는 업로드할 수 없습니다(409 `CONFLICT` "마감된 회차입니다", `error.details[0].reason=CYCLE_CLOSED`, PingPong 계약 B. CELL-143 때는 400).** 소명·검토 요청·승인·반려·조정·갭 기준·Ping도 같은 이유로 막힙니다. 다른 달을 올리려면 `-v open_month=2026-02-01`처럼 넘겨 시드를 다시 실행합니다. 그 달만 열리고 나머지는 닫힙니다. 리마인드도 열린 회차에만 갑니다
- 사용자는 개발용 X-User-Id 인증(`CELLSURE_DEV_USER_HEADER=true`)으로 씁니다. 마지막에 출력되는 `app_user_id`를 헤더에 넣습니다
- 다시 실행해도 이미 있는 행은 건너뜁니다
- 첨부1 양식 설정(`attachment1.json`)이 바뀐 뒤 다시 실행하면 다음 번호의 CONFIRMED 개정을 더하고, 업로드는 가장 최근 개정을 씁니다. 이미 올린 버전은 그때의 개정으로 읽힌 그대로입니다. 줄 키가 바뀐 개정(11/18 GD-9)과 예전 개정의 버전끼리는 같은 줄로 짝지어지지 않으므로, 원장의 첫 파일부터 다시 올리거나 DB를 새로 만들어 시드부터 넣습니다
- **조직 키는 올릴 합성 첨부1의 사업부코드와 같아야 합니다.** 다르면 갭은 계산되지만 모든 칸이 확인 필요가 되어 인식률이 0입니다
- 사업부코드는 현업 코드라 git에 넣지 않습니다. AI/Data가 직접 전달한 조직 A~E 코드를 `db/seed/.env.org-keys.psql`(git 제외)에 `\set org_a <코드>`부터 `\set org_e <코드>`까지 다섯 줄로 적습니다. 이 파일을 빼고 실행하면 자리표시 `ORG-A`~`ORG-E`가 들어가고, 나중에 파일과 함께 다시 실행하면 키가 바뀝니다
- 조직 이름을 지정하려면 git에서 빠지는 `db/seed/.env.org-names.psql`(`.gitignore`의 `.env.*`)에 `\set org_a_name '<이름>'`부터 `\set org_e_name '<이름>'`까지 적고 시드보다 먼저 읽힙니다. 이름을 생략하면 기존 이름을 유지하고 신규 조직에 `'조직A'`~`'조직E'`를 씁니다. 지정한 이름이 기존과 다르면 `organization_name`을 갱신하고, 원장 이름이 `'<옛 조직명> 첨부1 2026'` 형식이면 함께 갱신합니다.

### S02 월별 연속 시연

합성 세트 `S02_연간60`은 5개 조직 × 2026년 1~12월 파일입니다. 한 조직의 12개 파일이 한 원장의 월별 업로드 12번이며, 업로드 순서는 세트의 `manifest.csv`를 따릅니다.

1. 2월 회차를 열고 시드를 넣습니다: `-v open_month=2026-02-01`
2. 조직마다 1월 파일을 **회차 없이** 올리고 경영기획이 승인합니다. 이 첫 승인이 연초 계획 기준선입니다
3. 2월 파일을 2월 회차의 `cycle_target_id`로 올립니다. 업로드 뒤 갭이 계산됩니다
   - 기준 초과 갭이 있으면 제출 상태가 **소명 전**입니다. 조직 담당자가 기준 초과 갭을 모두 소명에 연결하고 검토를 요청합니다. 빠진 갭이 있으면 409 `REASON_INCOMPLETE`와 누락 `gap_cell_id`가 옵니다
   - 검토를 요청했거나 기준 초과 갭이 0건이면 검토 큐에 들어가고, 경영기획이 승인합니다. 소명 전 버전의 승인·반려는 409입니다
4. 다음 달은 `-v open_month=2026-03-01`로 시드를 다시 실행한 뒤 3월 파일로 3을 반복합니다. 12월까지 같은 방식입니다
   - 직전 달 파일을 승인하지 않고 다음 달을 올리면 더 오래된 승인과 비교되어 같은 갭이 다시 나옵니다

## 캠퍼스 등록(CELL-142)

캠퍼스(공유 개발·시연) DB의 최초 등록은 `cellsure/db/seed/campus_registration.sql`로 합니다. 개발 시드(`dev_seed.sql`)와 별개이며 개발 계정을 만들지 않습니다.

- 넣는 것: 조직 5곳, 첨부1·2·3 확정 양식 개정(`template-layouts`), 조직별 첨부1 원장(2026), 첫 갭 기준(SYN-01, 예외 규칙 JSON에 `"profile_note": "합성 검증용"`), 2026-01~12 회차(2026-09만 OPEN)와 제출 대상 60개
- 넣지 않는 것: 사용자 계정, 역할 배정, 조직 담당자 배정
- 먼저 첫 경영기획(`CELLSURE_INITIAL_PLANNER_EMAILS`)이 Google로 한 번 로그인해야 합니다. 양식 개정 작성·확인자와 갭 기준 설정자는 `planner_email`의 활성 경영기획 계정이며, 없으면 전체가 실패합니다

```sh
cd be/cellsure
psql -h <호스트> -d <DB> \
  -v planner_email=<첫 경영기획 이메일> \
  -v layout="$(cat src/main/resources/template-layouts/attachment1.json)" \
  -v layout2="$(cat src/main/resources/template-layouts/attachment2.json)" \
  -v layout3="$(cat src/main/resources/template-layouts/attachment3.json)" \
  -f db/seed/.env.org-keys.psql \
  -f db/seed/.env.org-names.psql \
  -f db/seed/campus_registration.sql
```

- 캠퍼스는 AI/Data가 별도 전달한 S02 조직 키 파일을 받아야 등록합니다. 조직 이름 변수(`org_a_name`~`org_e_name`)는 선택 사항이며 git에서 빠지는 `db/seed/.env.org-names.psql`(`.gitignore`의 `.env.*`)에서 읽습니다. 이름을 생략하면 기존 이름을 유지하고 신규 조직에 `'조직A'`~`'조직E'`를 씁니다. 지정한 이름이 기존과 다르면 `organization_name`과 `'<옛 조직명> 첨부1 2026'` 형식의 원장 이름을 갱신합니다. 첫 경영기획 로그인과 키 파일을 확인한 뒤 Infra가 DB를 백업하고 일회성 Pod 또는 Job에서 위 SQL을 적용합니다. 키·이름 파일은 실행 환경에만 임시로 두고 적용 직후 삭제합니다(CELL-137·140·149). 자리표시 조직 키는 로컬 개발용입니다.
- 한 트랜잭션이며 `ON_ERROR_STOP`입니다. 변수가 빠지면 종료 코드 3으로 끝납니다. 등록 결과가 기대와 다르면 빠진 항목을 오류에 표시하고 전체를 되돌린 뒤 종료 코드 3으로 끝납니다(CELL-142, #465).
- 다시 실행해도 결과가 같습니다(기존 고유 제약으로 건너뜀). 이미 있는 회차의 상태는 바꾸지 않고, 갭 기준이 하나라도 있으면 새로 넣지 않습니다

11/30 일회용 PostgreSQL에서 최초 등록 건수(조직 5·회차 12·제출 대상 60), 재실행 시 신규 행 0건, 검증 실패 시 롤백을 확인했습니다. 실제 캠퍼스 최초 등록은 CELL-149에서 확인합니다. [BE 결함 조치 기록](../docs/결함조치/backend.md)

## 회차 마감·재개(PingPong 계약 B, V4)

- 경영기획이 `POST /api/v1/cycles/{id}/close`·`/reopen`(API-SY-05·06, 본문 `collection_cycle_row_version`·`reason` 1~500자)으로 회차를 마감·재개합니다. Agent의 집계 확정(AGGREGATE_DECISION, `decision=CONFIRM`) 제안을 확정해도 마감됩니다
- 마감된 회차에는 마감 시각(`collection_cycle_closed_at`)이 꼭 있어야 합니다(V4 제약). 시드는 닫는 달에 실행 시각을 넣습니다. SQL로 직접 `CLOSED`로 바꿀 때도 마감 시각을 함께 넣습니다

## 서비스 키(사내 AX)

| 환경변수 | 하는 일 |
| --- | --- |
| `CELLSURE_SERVICE_KEYS` | `이름:키의 sha256hex`를 쉼표로. 등록된 서비스는 `X-On-Behalf-Of` 사용자 대신 조회와 Agent 제안 만들기를 합니다(CELL-198·200) |
| `CELLSURE_NOTIFICATION_SERVICES` | 알림 전용 키 이름. 알림 중계(API-NT-04·05)만 합니다(CELL-205) |
| `CELLSURE_AGENT_RUN_SERVICES` | Agent 실행 전용 키 이름. 실행 요청 큐 읽기·결과 기록(API-AX-10·11)만 하고 사용자를 대신하지 않습니다(PingPong 계약 C). 알림 전용 키와 같은 이름은 쓸 수 없습니다 |

- 키 자체는 설정에 넣지 않고 해시만 둡니다. 이름이 `CELLSURE_SERVICE_KEYS`에 없거나 형식이 틀리면 앱이 시작하지 않습니다

실제 접속 정보와 비밀값은 소스에 넣지 않습니다. 연동 방식과 API 계약은 관련 담당자와 맞춥니다.

[자료 보안 규칙](../docs/security.md) · [커밋 규칙](../docs/git-commit-convention.md)
