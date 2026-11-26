# 제안: Agent 제안 확인(확인 대기)을 BE로 옮겨 운영에서 사람이 확정할 수 있게

작성 11/25 · 상태: **B안 채택**(BE 시제품 #364 병합 11/26, AX 저장소 교체 CELL-200 11/26). 확정 이벤트 조회(Q4) 11/26 PM 승인 → BE API-AX-06·AX proposal_events. 남은 것: FE 화면(UI-16) · 관련: CELL-180(AX), CELL-198(서비스 대리 인증), AX 구현기록 4·15장, `docs/운영준비.md`

## 1. 문제

AX Agent는 되돌리기 어려운 일(소명 제출, 승인·반려, 집계 확정·보류)을 직접 하지 않고 **제안**만 남긴다. 사람이 확인하면 그때 그 사람의 권한으로 실행한다(4장, HITL).

지금 이 "확인 대기"는 AX 안의 SQLite(`var/pending.sqlite`)에 있고, 확정은 명령(`confirm_cli`)으로 한다. **운영에서는 확정이 안 된다.**

- `confirm_cli`는 BE를 개발용 헤더(`X-User-Id`)로 부른다. 운영 BE는 이 헤더를 받지 않는다(Google 로그인 세션만).
- 서비스 대리 인증(CELL-198)은 일부러 **조회(GET)만** 허용한다. 서비스가 사람 대신 쓰기를 하면 HITL이 무너진다.
- 그래서 운영에서 AX는 제안과 알림까지만 하고, 사람이 그 제안을 확정할 길이 없다.

## 2. 목표 / 하지 않는 것

- 목표
  - 사람이 **자기 로그인(FE)으로** Agent 제안을 보고, 고치고, 확정·버린다.
  - 확정은 **BE 안에서, 확정하는 사람의 권한으로** 실행한다.
  - 감사 기록(Agent 원안 · 사람 최종본 · 확정자 · 실행 결과)을 한 행에 남긴다(지금과 같은 원칙).
- 하지 않는 것
  - Agent에게 쓰기 권한을 주지 않는다. Agent는 여전히 "제안 만들기"만 한다.
  - 기존 소명·검토 API의 규칙을 바꾸지 않는다. 확정은 기존 서비스를 그대로 부른다.

## 3. 선택지

| | A. AX에 사람 로그인 붙이기 | **B. 확인 대기를 BE로 (추천)** | C. FE가 사람 토큰을 AX에 주고 AX가 BE로 전달 |
|---|---|---|---|
| 방식 | AX가 별도 화면·세션을 갖고, 확정 때 사람 세션으로 BE를 부름 | BE에 `agent_proposals`를 두고, FE 화면에서 사람 세션으로 확정. BE가 기존 서비스로 실행 | FE → AX에 사람의 BE 세션·토큰 전달 → AX가 그대로 BE 호출 |
| 사람 인증 | AX가 로그인을 새로 구현(중복) | **BE·FE의 기존 Google 로그인 그대로** | 토큰 전달(token passthrough) |
| 확정 실행 위치 | AX(BE 밖) | **BE 안, 한 트랜잭션** | AX(BE 밖) |
| 보안 | 로그인 두 곳 관리 | 서비스 키는 "제안 만들기" 한 경로만 쓰기 허용 | **사람 토큰이 다른 서비스로 넘어감**(MCP 명세도 금지하는 방식) |
| 화면 | AX가 따로 화면 | **FE의 기존 화면 체계에 목록 하나** | FE 화면 + AX API |
| 규모 | 큼 | 중간(BE 테이블·API 5개, FE 화면 1개, AX 저장소 교체) | 중간 |
| 판단 | ✗ 로그인 중복 | **✓** | ✗ 보안 |

## 4. 추천안(B) 설계 초안

### 4-1. 데이터 (`V3__agent_proposals.sql`, 초안)

```sql
create table agent_proposals (
    agent_proposal_id            bigint generated always as identity primary key,
    agent_proposal_kind          text not null,      -- SUBMIT_REASON | REVIEW_DECISION | AGGREGATE_DECISION
    agent_proposal_status        text not null default 'PENDING',   -- PENDING | CONFIRMED | DISCARDED | FAILED
    owner_app_user_id            bigint not null references app_users,  -- 확정할 수 있는 사람(제안을 요청한 사용자)
    agent_proposal_proposed_by   text not null,      -- 제안한 Agent(서비스 이름/Agent 이름)
    agent_proposal_summary       text not null,      -- 사람이 보는 한 줄
    document_version_id          bigint references document_versions,   -- 대상(있으면). 목록 거르기·권한 확인용
    collection_cycle_id          bigint references collection_cycles,
    agent_proposal_payload       jsonb not null,     -- Agent 원안
    agent_proposal_final_payload jsonb,              -- 사람이 확정한 내용(고쳤으면 다름)
    agent_proposal_result        jsonb,              -- 실행 결과나 오류
    agent_proposal_created_at    timestamptz not null default now(),
    agent_proposal_decided_at    timestamptz,
    decided_by_app_user_id       bigint references app_users,
    agent_proposal_row_version   int not null default 0
);
create index on agent_proposals (owner_app_user_id, agent_proposal_status);
```

지금 AX `pending_actions`와 칸이 일대일로 대응한다. 감사 원칙도 그대로 유지된다.

### 4-2. API (초안, 기존 명세 형식)

| API | 누가 | 하는 일 |
|---|---|---|
| `POST /api/v1/agent-proposals` | **서비스(AX MCP)만** + 대리 사용자 | 제안 만들기. `owner`는 대리 사용자로 고정된다(요청 본문으로 바꿀 수 없다). 상태는 항상 PENDING |
| `GET /api/v1/agent-proposals?status=PENDING` | 사람(세션) 또는 서비스(대리) | **내** 제안 목록. 남의 것은 보이지 않는다 |
| `GET /api/v1/agent-proposals/{id}` | 본인 | 원안·최종본·결과 |
| `POST /api/v1/agent-proposals/{id}/confirm` | **사람 세션만**(서비스 403) | `{final_payload?, agent_proposal_row_version}`. 고친 내용으로 확정할 수 있다. BE가 실행하고 결과를 같은 행에 남긴다 |
| `POST /api/v1/agent-proposals/{id}/discard` | 사람 세션만 | 버린다 |

### 4-3. 권한 규칙

- 확정·버리기는 **owner 본인만** 할 수 있다(지금 AX 규칙과 같다). PENDING이 아니면 409.
- 확정 실행은 **확정하는 사람의 권한으로** 기존 서비스를 부른다.
  - `ReasonService` + `ReviewRequestService`: 소명 작성 + 검토 요청
  - `ReviewDecisionService`: 승인·반려. 자기가 올린 파일은 승인 불가(SELF_REVIEW_FORBIDDEN) 같은 기존 규칙이 그대로 적용된다.
- 실행 직전에 상태를 다시 확인한다(지금 AX 실행기와 같다). 버전 `row_version`과 최신 파싱 실행, 집계면 막는 대상을 다시 계산한다. 그사이 바뀌었으면 FAILED로 남기고 결과에 이유를 쓴다.
- **서비스 대리 인증(CELL-198) 변경은 한 줄**: 쓰기 허용 경로에 `POST /api/v1/agent-proposals` 하나만 추가한다. 확정·버리기는 서비스 주체면 403이다. → Agent는 여전히 "제안 만들기"만 할 수 있다.

### 4-4. 흐름

```
Agent ─(MCP propose_*)→ AX MCP 서버 ─(서비스 키, 대리 사용자)→ POST /agent-proposals   [PENDING]
                                       ↘ 사내 알림 MCP: "확인할 제안이 있습니다 + 링크"(16장)
사람(FE, 자기 로그인) → GET /agent-proposals → 고쳐서 POST /{id}/confirm
                       → BE가 기존 서비스로 실행(한 트랜잭션) → [CONFIRMED + 결과] 또는 [FAILED + 이유]
AX(서비스 키로 주기 조회) → GET /agent-proposals?status=CONFIRMED&decided_after=… → A2A 알림(제출 → 경영기획 Agent, 반려 → 부서 Agent, 보류 → 막는 부서들)
```

- 확정 뒤 A2A 알림은 **AX가 조회해서** 보낸다. BE가 AX를 알 필요가 없다(의존 방향 유지). 웹훅은 나중에 필요하면 붙인다.
  - 이 조회는 대리 사용자 없이 "서비스가 볼 수 있는 확정 이벤트"가 필요하다. BE에서 정할 질문으로 남긴다(6절 Q4).

### 4-5. AX 쪽 변경

- `pending.py`의 저장소를 SQLite에서 BE API로 바꾼다. 인터페이스(propose / list_for / get)는 유지하고, confirm·discard는 운영에서 AX가 하지 않는다.
- 실행기(`_submit_reason` 등)는 BE로 옮긴다. AX에는 개발·평가용 가짜만 남긴다. 평가는 지금처럼 가짜 BE로 돈다.
- `confirm_cli`는 개발 BE 전용으로 남긴다.
- 알림: 제안이 생기면 owner에게 "확인할 제안"(종류 `REVIEW_REQUESTED`), 확정되면 상대 Agent에 A2A.

## 5. 작업 나누기 (순서)

| # | 누가 | 작업 | 규모(추정) |
|---|---|---|---|
| 1 | PM·BE | 이 제안 결정(6절 질문) | - |
| 2 | BE | 마이그레이션 + 엔티티 + 목록·단건·만들기·버리기 API + 권한 시험 | 1~1.5일 |
| 3 | BE | 확정 실행(기존 서비스 호출, 재확인, FAILED 기록) + 시험 | 1일 |
| 4 | BE | 서비스 대리 인증에 `POST /agent-proposals`만 허용 + 시험 | 0.5일 |
| 5 | AX | `pending` 저장소를 BE로, 확정 조회 후 A2A 알림, 평가 그대로 | 1일 |
| 6 | FE | "Agent 제안 확인" 화면(목록 → 원안·근거 보기 → 고치기 → 확정·버리기) | FE 판단 |

2~5는 제가 BE·AX 둘 다 할 수 있다. BE 리뷰는 jaemkong, FE는 FE 담당과 맞춘다.

## 6. 결정이 필요한 질문

| # | 질문 | 제안 |
|---|---|---|
| Q1 | B안(확인 대기를 BE로)으로 갈까? | B |
| Q2 | 집계 확정은 BE에 API가 없다(11장). 그동안 `AGGREGATE_DECISION`의 확정은 "기록만" 할까? | 기록만, `result.recorded_only=true` |
| Q3 | FE 화면 위치: 별도 메뉴 / 기존 검토 화면 안 탭 | 기존 검토 화면 옆 "Agent 제안" 탭(작업 문맥 안에서 확인) |
| Q4 | AX가 확정 이벤트를 조회하는 방법: 서비스 전용 조회 API / 확정한 사람으로 대리 조회 | 서비스 전용 `GET /agent-proposals/events?decided_after=`(내용 없이 id·종류·대상만) |
| Q5 | 확인 대기 보존 기간·삭제 | 감사 기록이라 삭제하지 않음(보안 담당 확인) |
| Q6 | 지금 AX SQLite에 쌓인 개발 데이터 이관 | 하지 않음(개발용) |
| Q7 | BE에 이미 있는 `audit_events`에 확정 이벤트도 남길까? | 남김(누가·언제·무엇을 확정했는지). 원안·최종본은 `agent_proposals`에 |

## 7. 이걸로 무엇이 달라지나

- 운영에서 **사람 확정이 된다.** 차단 요소가 풀린다.
- 확정이 BE 안에서 기존 규칙으로 실행된다. 자기 승인 금지, 낙관적 잠금, 권한이 AX를 거치지 않고 그대로 적용된다.
- 서비스(AX)의 쓰기는 "제안 만들기" 하나뿐이다. HITL은 코드와 권한 두 겹으로 보장된다.
- 감사 기록은 BE DB 한 곳에 남는다. 원안과 최종본을 비교한 Agent 품질 측정(4장)도 BE 데이터로 할 수 있다.
