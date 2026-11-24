# AX: 업무 자동화 Agent

AI 고도화 중 업무 자동화(소명 보내기·승인·보완·집계 검토)를 Agent로 돕는 코드다. 부서 Agent와 경영기획 Agent가 A2A로 협업하고, CellSure 작업은 MCP 도구로만 하며, LLM 호출은 AI Gateway를 거친다. 제출·승인·반려 같은 확정은 사람이 확인해야 실행된다.

단계별로 쌓는다. 지금은 **2단계(tool calling 직접 구현)**까지 있다.

| 단계 | 내용 | 코드 |
|---|---|---|
| 2 | 프레임워크 없이 만든 tool calling 루프 + 조회 도구 3개 | `cellsure_ax/step02_tool_loop.py`, `cellsure_ax/tools.py` |
| 3~ | MCP 서버, 사람 확인 단계, AI Gateway, A2A | 예정 |

## 준비

```bash
cd ai-data/ax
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
.venv/bin/python -m cellsure_ax.step02_tool_loop --user <조직B 담당 id> "지금 소명해야 할 갭이 있어?"
.venv/bin/python -m unittest discover -s tests     # BE·모델 없이 도는 시험
```

## 원칙

- Agent는 그 사용자 권한으로 BE를 부른다. 권한 확인은 프롬프트가 아니라 BE가 한다.
- 숫자는 도구 결과를 그대로 쓴다. 모델이 계산하거나 지어내지 않게 지침에 적는다.
- 현업 원본·합성 데이터 파일·API 키를 이 폴더에 두지 않는다.
