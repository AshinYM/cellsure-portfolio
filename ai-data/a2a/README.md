# A2A·MCP 트랙: 업무 자동화(AX) Agent

AI 파트는 두 트랙으로 나뉜다. 이 폴더는 **위쪽 트랙(A2A·MCP, 업무 자동화)**이고, 아래쪽 트랙(분석·RAG)은 `ai-data/analysis/`다. 두 트랙은 코드와 의존성 파일(`requirements.txt`)을 따로 둔다. 작업 브랜치 이름은 `feat/CELL-번호-a2a-작업명`이다.

AI 고도화 중 업무 자동화(소명 보내기·승인·보완·집계 검토)를 Agent로 돕는 코드다. 부서 Agent와 경영기획 Agent가 A2A로 협업하고, CellSure 작업은 MCP 도구로만 하며, LLM 호출은 AI Gateway를 거친다. 제출·승인·반려 같은 확정은 사람이 확인해야 실행된다.

단계별로 쌓았다. 지금은 **23단계(주제 가드)**까지 있다. 22단계(운영 QnA 연결, CELL-191)는 `qna_bridge.py`와 구현 기록에 있다. 17장(확인 대기 BE 이관)은 BE 시제품(CELL-200)과 제안 문서라 이 표에 없다. 6단계(프레임워크 비교)는 평가(10단계)를 만든 뒤에 했고, 12단계(회고)는 코드 없이 구현 기록에만 있다.

- 흐름(화이트보드 위쪽 4개): 소명 보내기(7) · 소명 승인·반려(7·10) · 소명 보완(8·10) · 집계 검토(11)
- 사내망·보안: 사내 MCP 입구 인증(13) · Gateway 가명화(14) · BE 서비스 대리 인증(15) · 사내 알림 MCP(16) · BE 알림 중계(18)
- 시험: `python -m unittest discover -s tests`. 커버리지는 아래 "시험·커버리지"

| 단계 | 내용 | 코드 |
|---|---|---|
| 2 | 프레임워크 없이 만든 tool calling 루프 + 조회 도구 3개 | `cellsure_ax/step02_tool_loop.py`, `cellsure_ax/tools.py` |
| 3 | CellSure MCP 서버(조회 도구 3개) + MCP 도구를 쓰는 Agent | `cellsure_ax/mcp_server.py`, `cellsure_ax/step03_mcp_agent.py` |
| 4 | 사람 확인 단계: Agent는 소명 제출을 '제안'만, 사람이 확인하면 실행 | `cellsure_ax/pending.py`, `confirm_cli.py`, `step04_dept_agent.py` |
| 5 | AI Gateway: Agent 키 인증, 데이터 등급 검사와 모델 라우팅(실데이터는 14단계 가명화 뒤 OpenAI API), 모델 별칭, 호출 기록·한도 | `cellsure_ax/gateway.py` |
| 7 | A2A: 부서 Agent가 소명 제출 확정 후 경영기획 Agent에 알림 → 소명 검토 Agent가 승인·반려 제안(경영기획 담당자 확인) | `cellsure_ax/a2a.py`, `planner_agent.py`, `dept_notify.py` |
| 8 | 반려 → 부서 Agent에 A2A 알림 → 소명 보완 Agent. 가드레일: 제안 도구 입구 검사(검토 대기 버전·갭 ID·[확인 필요]), 답이 아니라 도구 기록으로 제안 확인, 필수 맥락은 코드가 먼저 읽기 | `cellsure_ax/dept_agent.py`, `planner_notify.py`, `guardrails.py` |
| 9 | 부서별 부서 Agent: 엑셀 조직코드 시트 + BE 조직·담당자·원장으로 부서 등록부를 만들고, 부서마다 Agent Card·담당자 권한을 따로 둔다. 반려 알림은 버전 → 원장 → 조직으로 그 부서 Agent에만 간다 | `cellsure_ax/departments.py`, `dept_agent.py`, `planner_notify.py` |
| 10 | 평가: 합성 사례 20개(검토 14·보완 8, holdout 4)를 가짜 BE로 3회씩 돌려 코드 규칙으로 채점(정답률·숫자 지어내기·'전월 대비' 오기·질문 불일치). 결과로 고친 것: 기준별 판단 + 소명 원문 인용을 코드가 대조(승인 제안에만), 보완 제안은 원인·지속성·계획 영향마다 담당자 보충 사실 인용을 Agent 루프에서 대조(`tool_guards`), 다시 올린 버전·보완 상태·질문은 코드가 정함 | `evals/`, `mcp_server.py`, `dept_agent.py` |
| 6 | 같은 Agent를 OpenAI Agents SDK로: 실행 엔진만 바꿔(`AX_ENGINE=handmade|sdk`) 같은 평가로 비교. SDK 실행 기록(tracing)은 꺼 둔다(Gateway 우회 방지) | `cellsure_ax/engine.py`, `sdk_agent.py` |
| 11 | 화이트보드 4 집계 검토: 확정을 막는 대상은 코드가 계산하고, 경영기획 Agent가 확정·보류를 제안, 확인하면 기록(BE에 집계 확정 API 없음)하고 막는 대상 부서 Agent에 A2A로 알림 | `tools.py`(`get_cycle_review`), `mcp_server.py`, `planner_agent.py`, `aggregate_request.py` |
| 12 | 회고(작업일지 쪽 구현기록에 정리) | - |
| 13 | 사내 MCP: 사내망에 올릴 때 MCP 입구에서 사내 IdP(OIDC) 토큰을 검사하고(서명·발급자·대상·만료·scope), 토큰의 이메일을 CellSure 활성 사용자로 바꾼다. 헤더의 사용자는 무시하고, 도구 호출마다 감사 기록(내용 없이). 개발 모드로는 루프백 밖에 열 수 없다 | `cellsure_ax/intranet_auth.py`, `mcp_server.py` |
| 14 | Gateway 가명화: 11/25 결정으로 운영도 OpenAI API를 쓰므로, 실데이터는 조직·사람·코드·이메일을 가명(ORG_001 등)으로 바꿔 외부로 보내고 답에서 되돌린다. 보내기 직전 남은 이름이 있으면 보내지 않는다. Agent·MCP는 바뀌지 않는다 | `cellsure_ax/pseudonym.py`, `gateway.py` |
| 15 | 서비스 대리 인증: 사내 MCP가 토큰으로 확인한 사용자 대신 운영 BE를 조회(BE CELL-198: 서비스 키 해시·활성 사용자·GET만). 사내 모드는 서비스 키 없이 시작하지 않는다 | `cellsure_api.py`, `mcp_server.py` |
| 16 | 사내 알림 MCP(사내 MCP의 B): Agent가 CellSure 사용자에게 Teams·메일로 알린다. 받는 사람은 CellSure 활성 사용자 ID로만, 본문에 금액 없이 CellSure 링크로, 정해진 종류만, 10분 중복 막기, 감사 기록. 보내는 곳은 log(개발)·Microsoft Graph. 집계 보류·소명 반려가 오면 부서 Agent가 부서 담당자에게 할 일을 알린다(문구는 코드가 정함, 이미 해결된 반려는 알리지 않음) | `cellsure_ax/notify_mcp.py`, `dept_agent.py` |
| 18 | 알림 중계기(CELL-205, 11/26 PM): BE가 쌓은 발송 요청(Ping·리마인드·반려)을 1분마다 가져가(BE API-NT-04, 알림 전용 서비스 키) 사내 알림 MCP로 보내고 결과를 BE에 남긴다(API-NT-05). LLM 없음, 문구는 종류별로 코드가 정한다. DUPLICATE는 보낸 것으로, 받는 사람 없음·문구 검사 실패는 다시 보내지 않는 실패로, 보내기 실패는 BE가 3회까지 5분 뒤 다시 내준다. 알림 MCP에 닿지 않으면 결과를 남기지 않는다. 반려 알림은 BE 하나로 보내고, 부서 Agent는 보완 초안을 만들었을 때만 "보완 초안 준비됨"을 알린다 | `cellsure_ax/notify_relay.py`, `notify_mcp.py`, `dept_agent.py` |
| 19 | 확정 이벤트 따라가기(CELL-200 Q4, 11/26 PM): 사람이 FE에서 확정한 제안을 BE 확정 이벤트(API-AX-06, 서비스 키, ID·종류·결과만)로 1분마다 가져가 A2A 후속을 보낸다(제출 → 경영기획, 반려 → 부서 보완, 보류 → 부서). 보류 대상은 확정한 경영기획을 대신해 지금 다시 읽는다. 2분 겹쳐 묻고 처리한 ID로 거른다. 상대에 닿지 않으면 커서를 넘기지 않고 다음 주기에 다시 | `cellsure_ax/proposal_events.py` |
| 20 | UI-16에서 BE에 요청한 실행을 처리하고 답변과 제안 ID를 기록한다(API-AX-10·11). 조회·제안은 요청자 대리 권한, 결과 기록은 워커 전용 키를 사용한다 | `cellsure_ax/agent_runs.py`, `run_executors.py` |
| 21 | 모바일 확인 비서(CELL-216, #463). A2A 송신·처리 완료 대화를 BE에 기록하고(API-AX-12), 알림 중계기가 등록된 앱 기기에 FCM 푸시를 보낸다. 기존 수신자 호환 처리와 RATE_LIMITED 재시도를 함께 유지한다 | `cellsure_ax/conversation.py`, `fcm.py`, `notify_relay.py` |
| 24 | 소명 검색 RAG(12/4): 분석 QnA 소명 검색을 키워드에서 임베딩으로. 저장·거리 계산은 BE(ERD `search_documents` + V8 `search_document_vectors`, pgvector), AX는 색인 작업(`AX_SEARCH_INDEX=on`이면 run-worker 안에서 1분마다: 승인된 소명 → Gateway 임베딩 1,536차원 → BE 저장)과 분석 QnA 소명 검색 전용 `reason_searcher` 함수 주입(`AX_VECTOR_SEARCH=on`, BE 조직·계정 필터 `organization_ids`·`account_keys` 사용). R′·F6 이력용 `vector_store`는 건드리지 않고, 질문 전 사전 검색(프로브)도 없다. 미승인 소명을 여는 검증 질문이면 검색 함수를 넘기지 않고, 질문 중 BE가 pgvector 없음(503) 등으로 실패하면 분석이 인메모리 키워드 검색으로 폴백. 검색 평가 R@5 키워드 0.693 → 벡터 0.953 | `cellsure_ax/search_index.py`, `vector_search.py`, `qna_bridge.py`, `retrieval.py`, `evals/run_retrieval_eval.py` |
| 23 | 주제 가드(12/4): 조회 대화(ASK)가 업무 밖 질문(레시피 등)·프롬프트 탈취(지침·템플릿 공개 요청)에 답하던 결함. 분석 QnA·조회 Agent로 나뉘기 전 입구에서 판정한다. 규칙(탈취 문구 거절, CellSure 전용 업무 단어 통과) → 나머지만 작은 LLM 분류기(Gateway 경유, 1회 약 280토큰). 분류기 실패는 통과(가용성), 조회 지침의 업무 범위 규칙이 두 번째 방어선. 평가 32사례: 규칙만 59.4% → 규칙+분류기 96.9%(잘못 막음 0%). 기본 켜짐(되돌리기: `AX_TOPIC_GUARD=off` 전체 끄기, `AX_TOPIC_GUARD_LLM=off` 규칙만) | `cellsure_ax/topic_guard.py`, `run_executors.py`, `evals/run_topic_guard_eval.py` |

모바일 대화 기록에는 `CELLSURE_SERVICE_KEY`와 `CELLSURE_API`를 설정합니다. BE #462의 API-AX-12가 먼저 배포돼야 합니다. 알림 중계기의 앱 푸시는 `FCM_SERVICE_ACCOUNT`에 Firebase 서비스 계정 JSON 파일 경로를 지정하면 켜집니다. 키 파일은 실행 환경에만 보관합니다. 설정이 없으면 앱 푸시는 꺼집니다. 기록·푸시 실패는 기존 A2A 처리와 사내 알림 결과에 영향을 주지 않습니다.

## 준비

```bash
cd ai-data/a2a
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export OPENAI_API_KEY=...          # 저장소에 넣지 않는다. 레포 밖 파일에서 읽어 오기를 권한다
export AX_MODEL=gpt-5.4-mini       # 생략하면 이 값
```

BE는 개발용 사용자 헤더를 켜고 실행한다(`be/README.md`).

```bash
CELLSURE_DEV_USER_HEADER=true ./gradlew bootRun     # be/cellsure 에서
```

## 시연 데이터

I01 통합검증 세트(팀 내부 전용, Git 금지)를 레포 밖에 받아 체크포인트 07까지 올린다. 결과: 조직B 2월 갭본이 검토 대기이고 임계 초과 갭 1건과 대기 Ping 1건이 있다.

```bash
# dev_seed.sql을 -v open_month=2026-02-01 로 넣은 빈 개발 DB에서
.venv/bin/python scripts/setup_demo.py <I01 폴더> --planner <경영기획 id> --org-a <조직A 담당 id> --org-b <조직B 담당 id>
```

## 실행

```bash
# 2단계: 도구가 Agent 코드 안에 있음
.venv/bin/python -m cellsure_ax.step02_tool_loop --user <조직B 담당 id> "지금 소명해야 할 갭이 있어?"

# 3단계: MCP 서버를 띄우고(터미널 1) Agent가 HTTP로 붙음(터미널 2)
.venv/bin/python -m cellsure_ax.mcp_server                       # http://127.0.0.1:8765/mcp
.venv/bin/python -m cellsure_ax.step03_mcp_agent --user <조직B 담당 id> "소명할 갭이 있어?"
# 4단계: 부서 Agent가 소명 초안을 써서 제안 → 담당자가 확인
.venv/bin/python -m cellsure_ax.step04_dept_agent --user <조직B 담당 id> "갭 원인은 ...야. 소명 써서 제출 준비해줘"
.venv/bin/python -m cellsure_ax.confirm_cli --user <조직B 담당 id> list
.venv/bin/python -m cellsure_ax.confirm_cli --user <조직B 담당 id> confirm <pending_id> [--content "고친 본문"]

# 5단계: AI Gateway를 띄우고(터미널 3) Agent는 Gateway 키만 들고 실행
# AX_MODEL_PRICES_USD는 사용할 모델의 입력·출력 백만 토큰당 계약 단가로 설정
# 임베딩(/v1/embeddings, 모델 ax-embedding)을 쓰면 임베딩 모델 단가도 넣는다. 예: '{"gpt-5.4-mini": [..], "text-embedding-3-large": [0.13, 0]}'
AX_DATA_CLASS=SYNTHETIC AX_GATEWAY_KEYS='{"<Agent 키>": {"agent": "dept-agent", "rpm": 30}}' \
  .venv/bin/python -m cellsure_ax.gateway                            # http://127.0.0.1:8780, OPENAI_API_KEY는 Gateway에만
OPENAI_BASE_URL=http://127.0.0.1:8780/v1 OPENAI_API_KEY=<Agent 키> AX_MODEL=ax-default \
  .venv/bin/python -m cellsure_ax.step03_mcp_agent --user <id> "소명할 갭이 있어?"

# 7단계: 경영기획 Agent(A2A 서버, 터미널 4). LLM은 Gateway를 거친다
OPENAI_BASE_URL=http://127.0.0.1:8780/v1 OPENAI_API_KEY=<경영기획 Agent 키> AX_MODEL=ax-default AX_PLANNER_USER_ID=<경영기획 id> \
  .venv/bin/python -m cellsure_ax.planner_agent                    # http://127.0.0.1:8790, Agent Card: /.well-known/agent-card.json
# 8·9단계: 부서 Agent들(A2A 서버, 터미널 5). 먼저 부서 등록부를 만든다(var/departments.json, git 제외)
.venv/bin/python -m cellsure_ax.departments <조직코드 시트가 있는 첨부1 엑셀> --planner <경영기획 id>
OPENAI_BASE_URL=http://127.0.0.1:8780/v1 OPENAI_API_KEY=<부서 Agent 키> AX_MODEL=ax-default \
  .venv/bin/python -m cellsure_ax.dept_agent                       # 목록 http://127.0.0.1:8791/dept/, 부서별 /dept/<조직 id>/
# 경영기획 담당자가 반려를 confirm하면 그 버전의 부서 Agent에 자동으로 반려 알림
# 화이트보드 4: 집계 검토 요청 → 경영기획 담당자가 확정·보류 확인(보류면 막는 대상 부서 Agent에 알림)
.venv/bin/python -m cellsure_ax.aggregate_request <회차 id> --wait
# Agent 실행 엔진: 기본은 직접 구현, AX_ENGINE=sdk면 OpenAI Agents SDK(평가는 --engine sdk)
# 부서 담당자가 소명 제출을 confirm하면 자동으로 A2A 알림. 직접 보내려면:
.venv/bin/python -m cellsure_ax.dept_notify <버전 id> --wait
.venv/bin/python -m cellsure_ax.confirm_cli --user <경영기획 id> list      # 경영기획 담당자가 승인·반려 제안 확인

# stdio로 띄울 때(MCP Inspector·데스크톱 앱): CELLSURE_USER_ID=<id> .venv/bin/python -m cellsure_ax.mcp_server --stdio

# 사내망(13장): 사내 IdP 토큰만 받는다. 개발 모드로는 127.0.0.1 밖에 열 수 없다
#   AX_MCP_AUTH=oidc
#   AX_MCP_ISSUER=<사내 IdP 발급자>  AX_MCP_JWKS_URL=<서명 키 주소>  AX_MCP_AUDIENCE=<이 서버 주소, 예 https://…/mcp>
#   AX_MCP_REQUIRED_SCOPE=cellsure.mcp(기본)  AX_MCP_EMAIL_CLAIM=email(기본)
#   AX_MCP_LOOKUP_USER_ID=<사용자 목록(/users)을 볼 수 있는 CellSure 계정>
# .venv/bin/python -m cellsure_ax.mcp_server --host 0.0.0.0
# 감사 기록: var/mcp_audit.jsonl (누가·클라이언트·도구·결과. 인자·결과 내용·이메일은 남기지 않음)
#   CELLSURE_SERVICE_KEY=<BE 서비스 대리 인증 키(CELL-198)>  CELLSURE_API=<운영 BE 주소>
# MCP → BE: X-Service-Key + X-On-Behalf-Of(조회만). BE에는 키의 SHA-256만 등록한다:
#   CELLSURE_SERVICE_KEYS="ax-mcp:$(printf '%s' "$KEY" | shasum -a 256 | cut -d' ' -f1)"

# 사내 알림 MCP(16장): 부서 Agent가 집계 보류를 부서 담당자에게 Teams·메일로 알린다
# AX_NOTIFY_LOOKUP_USER_ID=<사용자 목록을 볼 수 있는 계정> AX_WEB_URL=<CellSure 화면 주소> .venv/bin/python -m cellsure_ax.notify_mcp
#   기본은 log(보내지 않고 var/notify_outbox.jsonl). 실제로 보내려면 AX_NOTIFY_SENDER=graph
#   AX_GRAPH_TENANT·AX_GRAPH_CLIENT_ID·AX_GRAPH_CLIENT_SECRET·AX_GRAPH_MAIL_FROM(·AX_GRAPH_TEAMS_APP_ID)
# 부서 Agent에 연결: AX_NOTIFY_URL=http://127.0.0.1:8767/mcp .venv/bin/python -m cellsure_ax.dept_agent

# 알림 중계기(18장): BE 발송 요청 → 사내 알림 MCP → 결과를 BE에. BE에 알림 전용 키를 등록한다(CELL-205):
#   CELLSURE_SERVICE_KEYS="ax-mcp:<해시>,notify-relay:<알림 키 해시>"  CELLSURE_NOTIFICATION_SERVICES=notify-relay
# AX_RELAY_SERVICE_KEY=<알림 키> AX_NOTIFY_URL=http://127.0.0.1:8767/mcp CELLSURE_API=<BE 주소> \
#   .venv/bin/python -m cellsure_ax.notify_relay            # 1분마다. 한 번만: --once

# 확정 이벤트 따라가기(19장): FE에서 확정한 제안의 A2A 후속. 경영기획·부서 Agent가 떠 있어야 한다
# CELLSURE_SERVICE_KEY=<AX 키> CELLSURE_API=<BE 주소> .venv/bin/python -m cellsure_ax.proposal_events   # 1분마다. --once, --since
#   이것을 돌릴 때 confirm_cli는 --no-notify로(후속을 두 번 보내지 않게)

# 실데이터(운영 경로, 14장): 가명 목록을 만들고 Gateway를 가명화 모드로 띄운다. 11/25 결정으로 운영 LLM 호출은 이 경로만 쓴다
# .venv/bin/python -m cellsure_ax.pseudonym build --user <사용자 목록을 볼 수 있는 계정> [--extra 더_가릴_말.tsv]
#   → var/pseudonym_terms.json (Git 제외). 조직·사업부·실본부명, 조직코드, 사용자 이름·이메일
# AX_DATA_CLASS=REAL AX_REAL_EXTERNAL=masked .venv/bin/python -m cellsure_ax.gateway
# 평가를 가명화로: AX_PSEUDONYM_TERMS=evals/pseudonym_terms_eval.json 로 Gateway를 띄우고 평가를 돌린다

.venv/bin/python -m unittest discover -s tests     # BE·모델 없이 도는 시험

# 10단계: 평가(BE 대신 합성 사례, LLM은 Gateway의 평가용 키로). 결과는 var/evals/*.json
OPENAI_BASE_URL=http://127.0.0.1:8780/v1 OPENAI_API_KEY=<평가용 키> AX_MODEL=ax-default \
  .venv/bin/python -m evals.run_eval --label <이름> --repeat 3 [--suite review|revise] [--only P01 R03]
```

## 원칙

- Agent는 그 사용자 권한으로 BE를 부른다. 권한 확인은 프롬프트가 아니라 BE가 한다. MCP 서버는 요청 헤더 `X-CellSure-User`(개발용)를 BE `X-User-Id`로 넘긴다. 사내망에서는 MCP 입구가 사내 IdP(OIDC) 토큰을 검사하고(13단계), BE는 CELL-198 조회 전용 서비스 대리 인증으로 부른다(15단계).
- 숫자는 도구 결과를 그대로 쓴다. 모델이 계산하거나 지어내지 않게 지침에 적는다.
- **확정 도구는 MCP에 두지 않는다.** Agent는 `propose_*`로 확인 대기만 만들고, 확정은 사람이 `confirm_cli`(이후 FE)로 한다. 확인 대기는 BE(`/agent-proposals`, CELL-200)에 있고, 한 행에 Agent 원안·사람이 확정한 내용·확정자·BE 결과가 함께 남는다. 제안은 MCP가 서비스 키로 만들고(개발에서도 `CELLSURE_SERVICE_KEY`가 필요하다), 확정·버리기는 사람 로그인만 된다(개발은 `confirm_cli`가 개발 BE의 `X-User-Id`로, 운영은 FE 화면).
- **실데이터는 가명화·검수 뒤에만 OpenAI API로 보낸다(11/25 PM 결정, 기획서 M6-7·9.2).** Gateway의 데이터 등급 기본값은 `REAL`이고, 운영은 `AX_REAL_EXTERNAL=masked`로 가명화해 보낸다. 보내기 직전 가명 목록의 이름이 남아 있으면 보내지 않는다. 요청 헤더로 등급을 낮출 수 없다. 로컬 모델 경로(`AX_LOCAL_BASE_URL`)는 11/26 코드에서 없앴다. 가명화가 꺼져 있으면 실데이터는 거절(503 `real_data_not_allowed`)한다. 호출 기록(`var/gateway.jsonl`)에 프롬프트 내용은 남기지 않는다.
- **A2A는 알림·요청만, 상태 변경은 MCP·BE로만.** 기능 Agent마다 쓸 수 있는 MCP 도구를 목록으로 제한한다(예: 소명 검토 Agent는 조회 3개 + `propose_review_decision`).
- **부서 Agent는 자기 부서 원장의 버전만 받는다.** 다른 부서 버전 요청은 BE를 부르기 전에 거절한다. 사업부코드는 실제 형식 코드라 Git에 넣지 않고 실행 때 등록부(`var/departments.json`)로만 만든다.
- 현업 원본·합성 데이터 파일·API 키를 이 폴더에 두지 않는다.

## 운영

배치·환경변수·비밀값·배포 순서·확인 방법: [`docs/운영준비.md`](docs/운영준비.md). 운영에서 사람 확정은 FE 화면이 있어야 한다(지금 CLI는 개발 BE 전용).

## 시험·커버리지

```bash
.venv/bin/pip install -r requirements-dev.txt        # 개발용(coverage). 운영 의존성은 requirements.txt
.venv/bin/python -m unittest discover -s tests       # BE·모델·Teams 없이 돈다(가짜 BE·가짜 Graph·가짜 모델)
.venv/bin/python -m coverage run -m unittest discover -s tests && .venv/bin/python -m coverage report
```

- 측정 범위는 `.coveragerc`(cellsure_ax, evals). 11/26 기준 83%(시험 190건)
- 실제 BE·LLM을 붙인 확인은 평가(`python -m evals.run_eval`)와 각 장의 시연 절차로 한다
