# BE 작업 지시: PingPong 실사용 계약 4건 (2026-11-27, PM)

> 이 문서는 BE 담당(BE2)이 코딩 에이전트에 그대로 넣어 구현하도록 쓴 지시서다. PM이 계약을 승인했다. OpenAPI(`docs/개발문서/05_API/cellsure-openapi.yaml`)는 PM 전용 문서지만, **이 문서의 3장 계약은 PM 승인분이므로 같은 PR에서 OpenAPI·API명세에 반영해도 된다.** 기한: 12/1(월) 머지, 12/3 캠퍼스 배포, 12/4 통합.

## 0. 에이전트에게: 시작 전에

1. `AGENTS.md`(특히 6·7·9·10장)와 `be/README.md`를 읽는다. TDD로 한다(테스트 먼저 RED → 구현 GREEN). 커버리지 80% 이상.
2. 기준 브랜치: `origin/backend`에서 `feat/CELL-200-backend-pingpong-contracts`를 만든다. PR 대상은 `backend`. (참고 통합본: `origin/fix/debug-20261127`)
3. 테스트 DB: 일회용 PostgreSQL을 쓴다. `docker run -d --rm --name be-pp-pg -e POSTGRES_DB=cellsure -e POSTGRES_USER=cellsure -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:25440:5432 postgres:17.11-bookworm` 후 `DB_HOST=localhost DB_PORT=25440 DB_NAME=cellsure DB_USERNAME=cellsure DB_PASSWORD= ./gradlew test`.
4. **배포 기준으로 만든다.** 운영은 `CELLSURE_DEV_USER_HEADER=false`이고 사람은 세션 로그인, AX는 서비스 키(`CELLSURE_SERVICE_KEYS`, 해시)로 들어온다. 개발용 헤더에 기대는 경로를 만들지 않는다.
5. 범위 밖: `ai-data/`, `design-fe/`, `infra/`는 고치지 않는다(PM이 직접 한다). 이 문서 밖 API·컬럼을 추가하지 않는다.

## 1. 왜 바꾸나 (PM 결정 11/27)

PingPong Agent를 **고객사 실사용 수준**으로 12/4 캠퍼스 EKS에 배포한다. 결정 중 BE에 걸리는 것:

| # | 결정 | BE 작업 |
|---|---|---|
| A | 제안 확정은 **정·부 2인**(1인 고정이면 부재 시 멈춤) | 제안 조회·확정·버리기 권한을 담당 조직의 활성 PRIMARY·BACKUP(부서 제안), 경영기획 역할 활성 사용자(기획 제안)로 넓힌다 |
| B | **집계 확정 = 실제 회차 마감·잠금** | 회차 마감·재개 API, 마감 회차의 쓰기 차단, AGGREGATE_DECISION 확정 시 마감 실행 |
| C | UI-16에서 **대화형 소명 작성·집계 검토 실행** | FE → BE → AX 실행 요청 대기열(pull). 알림 중계(API-NT-04·05)와 같은 방식 |
| D | 제안이 생기면 **확정할 사람에게 알림** | 알림에 수신자 사용자·제안 연결, 새 종류 `AGENT_PROPOSAL` |

## 2. 지금 코드 (확인한 사실)

- `AgentProposalService.requireOwner`: 소유자 1명만 조회·확정·버리기(남의 것은 404).
- `AgentProposalService.execute` AGGREGATE_DECISION: `recorded_only=true`만 남김(마감 API 없음).
- 회차 `collection_cycles.collection_cycle_status`는 `OPEN`/`CLOSED` 주석만 있고 CHECK 없음. **Java 어디에서도 상태를 검사하지 않는다**(`grep CLOSED` 0건). 회차 생성·마감 API 없음(D-14).
- `notifications.document_version_id`, `organization_member_id`가 NOT NULL. 경영기획(조직 배정 없음)이나 회차 단위 알림을 담을 수 없다. `NotificationKind` = PING, REMINDER, REJECTED.
- 마지막 마이그레이션은 `V3__agent_proposals.sql`.

## 3. 계약 (PM 승인)

공통: 응답은 기존 `ApiResponse` 봉투. 오류 코드는 기존 `ErrorCode`(INVALID_REQUEST 400, FORBIDDEN 403, NOT_FOUND 404, CONFLICT 409). 회차 마감으로 막힌 쓰기는 **409 CONFLICT, message "마감된 회차입니다"**, `error.detail.reason = "CYCLE_CLOSED"`.

### 3.1 A. 제안 확정 2인 (API-AX-01~05 권한 변경, 경로·필드 그대로)

| 제안 종류 | 볼 수 있고 확정·버릴 수 있는 사람 |
|---|---|
| SUBMIT_REASON | 그 버전 원장의 조직에 **활성** 배정된 PRIMARY·BACKUP(`organization_members.active=true`) |
| REVIEW_DECISION, AGGREGATE_DECISION | 경영기획 역할 활성 사용자(`userQueryService.requirePlanner`와 같은 기준) |

- `owner_app_user_id`는 "Agent가 처음 보낸 사람"으로 남긴다(감사). 권한 판정에 쓰지 않는다.
- `GET /agent-proposals`에 `scope` 쿼리 추가: `mine`(기본, 지금과 같음) | `team`(위 표 기준 내가 확정할 수 있는 전체). `status` 필터 유지.
- 확정·버리기 경합은 기존 `agent_proposal_row_version` 낙관 잠금 그대로(409).
- 자기 승인 금지 등 기존 서비스 규칙은 `execute`가 부르는 서비스가 그대로 적용한다.
- 권한 없으면 지금처럼 404(존재 숨김).

### 3.2 B. 회차 마감·재개

| API ID | 메서드 | 경로 | 권한 | 요청 | 응답 |
|---|---|---|---|---|---|
| API-SY-05 | POST | `/cycles/{collection_cycle_id}/close` | 경영기획 사람 로그인만(서비스 키 거부) | `{ "collection_cycle_row_version": int, "reason": string(1~500) }` | `Cycle`(status=CLOSED, closed_at, closed_by) |
| API-SY-06 | POST | `/cycles/{collection_cycle_id}/reopen` | 같음 | `{ "collection_cycle_row_version": int, "reason": string(1~500) }` | `Cycle`(status=OPEN) |

- 마감 조건: 회차가 OPEN. 이미 CLOSED면 409. row_version 불일치 409. 마감·재개는 `audit_events`에 `CYCLE_CLOSED`/`CYCLE_REOPENED`(target `COLLECTION_CYCLE`)로 남긴다.
- **마감된 회차의 쓰기 차단**(서비스 계층 공통 가드 `CycleLockGuard.requireOpen(cycleId)` 하나로):
  - 업로드(API-UP-03): `cycle_target_id`가 마감 회차 대상이면 409
  - 소명 작성·수정, 검토 요청, 승인·반려·철회: 그 버전이 마감 회차 대상에 귀속돼 있으면 409
  - 조정(Adjustment) 저장, 회차의 갭 정책·Ping 설정 변경: 409
  - Ping 수동 발송 요청: 409. 리마인드 스케줄러는 마감 회차를 건너뛴다(오류 아님)
  - 읽기(조회·집계·내보내기)는 그대로 허용
- **AGGREGATE_DECISION 확정 연결**: `execute`에서 `decision=CONFIRM`이면 위 close를 확정하는 사람 권한으로 실행하고 결과에 `collection_cycle_status:"CLOSED"`를 넣는다. `HOLD`는 지금처럼 기록만(`recorded_only` 유지, 보류 대상 부서 알림은 AX가 함). close 실패(이미 마감 등)는 기존대로 FAILED 행으로 남는다.
- `Cycle` 응답에 `collection_cycle_closed_at`(nullable), `closed_by_app_user_id`(nullable) 추가.

### 3.3 C. Agent 실행 요청 대기열 (FE → BE → AX, pull)

새 테이블 `agent_runs`. AX가 BE 주소만 알면 되고, AX가 멈춰도 요청이 사라지지 않는다(API-NT-04·05와 같은 원리).

| API ID | 메서드 | 경로 | 권한 | 하는 일 |
|---|---|---|---|---|
| API-AX-07 | POST | `/agent-runs` | 사람 로그인만 | 실행 요청 생성 → 201 `AgentRun`(status=PENDING) |
| API-AX-08 | GET | `/agent-runs?status=&cursor=&page_size=` | 사람 로그인 | 내 요청 목록(최신 순) |
| API-AX-09 | GET | `/agent-runs/{agent_run_id}` | 요청자 본인 | 상태·결과 조회(FE가 2초 간격 폴링) |
| API-AX-10 | GET | `/agent-runs/queue?limit=` | 실행 전용 서비스 키만(사용자 대신 없음) | PENDING과 잠근 지 5분 넘은 RUNNING을 RUNNING으로 잠그며 가져감(`FOR UPDATE SKIP LOCKED`) |
| API-AX-11 | POST | `/agent-runs/{agent_run_id}/result` | 같은 서비스 키 | `{status: SUCCEEDED|FAILED, reply_text?, agent_proposal_ids?: [id], error_code?, error_message?}` 기록 |

- 요청 본문(API-AX-07): `{ "agent_run_kind": "DRAFT_REASON"|"REVISE_REASON"|"REVIEW_REASONS"|"REVIEW_AGGREGATE"|"ASK", "document_version_id"?: id, "collection_cycle_id"?: id, "message": string(1~2000), "parent_agent_run_id"?: id }`
  - DRAFT_REASON·REVISE_REASON: `document_version_id` 필수, 요청자가 그 버전 조직의 활성 PRIMARY·BACKUP
  - REVIEW_REASONS: `document_version_id` 필수, 경영기획
  - REVIEW_AGGREGATE: `collection_cycle_id` 필수, 경영기획
  - ASK: 대화(조회 질문). 대상 ID 선택
  - `parent_agent_run_id`: 같은 요청자의 이전 실행에 이어 묻기(대화 맥락). 다른 사람 것이면 404
  - 마감 회차 대상이면 DRAFT·REVISE·REVIEW_*는 409 CYCLE_CLOSED
- 상태: PENDING → RUNNING → SUCCEEDED | FAILED. 시도 3회까지(잠금 만료 재배정 포함), 넘으면 FAILED(`error_code=MAX_ATTEMPTS`).
- 큐 응답(API-AX-10)은 AX가 실행에 필요한 최소값만 준다: `agent_run_id, agent_run_kind, requester_app_user_id, document_version_id, collection_cycle_id, message, parent_agent_run_id, attempt_count`. AX는 이 요청자 **대리**로 기존 조회 API를 부른다(서비스 대리 인증 CELL-198 그대로).
- 결과의 `agent_proposal_ids`는 그 실행에서 만든 제안. FE는 결과를 받으면 해당 제안을 UI-16에서 연다.
- 감사: 생성·결과 기록을 `audit_events`에 남긴다. `message`·`reply_text`는 감사 로그에 넣지 않는다(내용 없이 ID만).
- 서비스 키 종류: 새 설정 `CELLSURE_AGENT_RUN_SERVICES`(알림 전용 키 설정 `CELLSURE_NOTIFICATION_SERVICES`와 같은 방식). `ServiceDelegationFilter`에 이 키가 API-AX-10·11만 쓰도록 허용 목록 추가. `ServicePrincipals.agentRunWorker()` 추가.

### 3.4 D. 제안 생성 알림

- `NotificationKind`에 `AGENT_PROPOSAL` 추가.
- 제안 생성(API-AX-01) 트랜잭션 안에서 3.1 표의 "확정할 수 있는 사람" 전원에게 `AGENT_PROPOSAL` 알림 요청을 만든다. 멱등키 `agent_proposal:{id}:{app_user_id}`.
- 알림 중계(API-NT-04)는 이 종류를 그대로 내준다. 응답 `NotificationDelivery`에 `agent_proposal_id`(nullable), `recipient_app_user_id` 추가. 링크는 AX 중계기가 `/agent?proposal={id}`로 만든다(PM 구현).
- 회차·제안 단위 알림을 담도록 스키마를 넓힌다(4장).

## 4. 마이그레이션 `V4__pingpong_contracts.sql` (초안, 테스트로 검증)

```sql
-- 회차 상태 고정과 마감 기록(PM 11/27, 집계 확정 = 실제 마감)
ALTER TABLE collection_cycles
    ADD CONSTRAINT collection_cycles_status_check CHECK (collection_cycle_status IN ('OPEN', 'CLOSED')),
    ADD COLUMN collection_cycle_closed_at timestamptz,
    ADD COLUMN closed_by_app_user_id bigint REFERENCES app_users (app_user_id),
    ADD CONSTRAINT collection_cycles_closed_check
        CHECK ((collection_cycle_status = 'CLOSED') = (collection_cycle_closed_at IS NOT NULL));

-- 실행 요청 대기열(FE → BE → AX pull)
CREATE TABLE agent_runs (
    agent_run_id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    agent_run_kind          text        NOT NULL CHECK (agent_run_kind IN
                                            ('DRAFT_REASON', 'REVISE_REASON', 'REVIEW_REASONS', 'REVIEW_AGGREGATE', 'ASK')),
    agent_run_status        text        NOT NULL DEFAULT 'PENDING' CHECK (agent_run_status IN
                                            ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    requester_app_user_id   bigint      NOT NULL REFERENCES app_users (app_user_id),
    document_version_id     bigint      REFERENCES document_versions (document_version_id),
    collection_cycle_id     bigint      REFERENCES collection_cycles (collection_cycle_id),
    parent_agent_run_id     bigint      REFERENCES agent_runs (agent_run_id),
    agent_run_message       text        NOT NULL CHECK (char_length(agent_run_message) BETWEEN 1 AND 2000),
    agent_run_reply_text    text,
    agent_run_proposal_ids  bigint[]    NOT NULL DEFAULT '{}',
    agent_run_error_code    text,
    agent_run_error_message text,
    agent_run_attempt_count integer     NOT NULL DEFAULT 0 CHECK (agent_run_attempt_count >= 0),
    agent_run_locked_at     timestamptz,
    agent_run_created_at    timestamptz NOT NULL DEFAULT now(),
    agent_run_finished_at   timestamptz,
    agent_run_row_version   integer     NOT NULL DEFAULT 1
);
CREATE INDEX ON agent_runs (agent_run_status, agent_run_created_at);
CREATE INDEX ON agent_runs (requester_app_user_id, agent_run_created_at DESC);

-- 알림: 경영기획·회차·제안 단위 수신을 담는다
ALTER TABLE notifications
    ALTER COLUMN document_version_id DROP NOT NULL,
    ALTER COLUMN organization_member_id DROP NOT NULL,
    ADD COLUMN recipient_app_user_id bigint REFERENCES app_users (app_user_id),
    ADD COLUMN agent_proposal_id bigint REFERENCES agent_proposals (agent_proposal_id),
    ADD CONSTRAINT notifications_recipient_check
        CHECK (organization_member_id IS NOT NULL OR recipient_app_user_id IS NOT NULL);
```

- 기존 행: 상태 CHECK 추가 전에 `OPEN`/`CLOSED` 밖 값이 없는지 테스트로 확인(현재 데이터는 OPEN만). 운영 DB 적용 전 Infra와 백업 확인(캠퍼스 V3까지 적용됨).
- ERD 문서(PM)는 PM이 따로 갱신한다. 마이그레이션이 기준.

## 5. 테스트 목록 (먼저 쓴다)

**A. 2인 확정**
- 부서 제안을 같은 조직 BACKUP이 조회·확정할 수 있다 / 비활성 BACKUP은 404 / 다른 조직 PRIMARY는 404
- 기획 제안을 다른 경영기획 사용자가 확정할 수 있다 / 부서 사용자는 404
- `scope=team` 목록에 확정할 수 있는 제안만 나온다, `mine` 기본값은 기존과 같다
- 두 사람이 같은 row_version으로 동시 확정하면 한 명만 성공, 다른 한 명은 409
- 확정자가 그 버전의 제출자면 승인 확정은 기존 자기 승인 금지로 FAILED 행이 된다

**B. 마감**
- 경영기획이 OPEN 회차를 닫으면 CLOSED·closed_at·closed_by·감사 기록 / 부서 사용자 403 / 서비스 키 403 / row_version 불일치 409 / 이미 CLOSED 409
- 마감 회차 대상 업로드·소명 저장·검토 요청·승인·반려·조정 저장·Ping 요청이 각각 409 `CYCLE_CLOSED`
- 마감 회차의 조회·집계·내보내기는 200
- 리마인드 스케줄러는 마감 회차의 대상을 만들지 않는다
- 재개하면 다시 쓰기 가능, 감사 기록
- AGGREGATE_DECISION CONFIRM 확정 → 회차 CLOSED, 결과에 상태 / HOLD 확정 → 회차 OPEN 그대로 `recorded_only`
- 이미 마감된 회차의 CONFIRM 제안 확정 → FAILED 행(이유 남김)

**C. 실행 요청**
- 사람이 DRAFT_REASON 생성 → 201 PENDING / 다른 조직 버전이면 404 / 마감 회차면 409 / message 2001자면 400
- 서비스 키가 생성하면 403, 사람 세션이 queue를 부르면 403
- queue는 PENDING을 RUNNING으로 잠그고 attempt+1, 동시에 두 번 부르면 같은 행을 두 번 주지 않는다(SKIP LOCKED)
- 잠근 지 5분 넘은 RUNNING은 다시 나온다, 3회 넘으면 FAILED(MAX_ATTEMPTS)
- result SUCCEEDED 기록 → 요청자 조회에 reply_text·proposal_ids, 이미 끝난 실행에 result 다시 보내면 409
- parent_agent_run_id가 남의 것이면 404

**D. 알림**
- 부서 제안 생성 시 그 조직 활성 PRIMARY·BACKUP 각각 `AGENT_PROPOSAL` 1건, 같은 제안 재요청에도 중복 없음
- 기획 제안 생성 시 경영기획 활성 사용자 각각 1건(`recipient_app_user_id`, version NULL 가능)
- 중계 API-NT-04 응답에 `agent_proposal_id`·`recipient_app_user_id`가 나온다
- 기존 PING·REMINDER·REJECTED 시험은 그대로 통과

## 6. 구현 순서와 손댈 곳

1. `V4__pingpong_contracts.sql` + 리포지토리 테스트
2. `CycleLockGuard`(cycle 도메인) → 업로드·소명·검토·조정·Ping 서비스에 주입(기존 메서드 시그니처 유지)
3. `CycleController` close·reopen, `CycleResponse` 필드
4. `AgentProposalService`: `requireOwner` → `requireDecider(row, actorId)`(3.1 표), `list(scope)`, AGGREGATE_DECISION CONFIRM → close 호출
5. `NotificationKind.AGENT_PROPOSAL`, `NotificationService`에 사용자 수신 경로, 제안 생성 시 요청, 중계 응답 필드
6. `agent` 도메인에 `AgentRunController`·`AgentRunService`·리포지토리, `ServicePrincipals.agentRunWorker()`, `ServiceDelegationFilter` 허용 목록
7. OpenAPI·API명세(3장 그대로), `be/README.md` 환경변수(`CELLSURE_AGENT_RUN_SERVICES`), `docs/결함조치/backend.md`(고친 결함이 있으면)

## 7. 끝났다고 말하기 전에

- `./gradlew test` 전체 통과(기존 590건 포함), 새 테스트 목록 전부 있음, 커버리지 80% 이상
- `CELLSURE_DEV_USER_HEADER=false`로 bootRun해서 세션 없는 요청 401, 서비스 키 경로 권한 표대로인지 확인
- PR 본문에 API 변경표·마이그레이션·환경변수·운영 적용 순서(백업 → V4 → 배포 → Secret) 기록, PR 대상 `backend`
- 커밋·PR 규칙은 AGENTS.md 9장(한글 제목, AI 서명 금지, `git add -A` 금지)
