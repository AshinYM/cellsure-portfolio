# CellSure AI 분석 파트 (`ai-data/analysis/`)

적재 데이터(버전별 손익 집계·시나리오·엑셀 최종분·소명 이력) 기반 **RAG 분석 에이전트 · 전사 월간 리포트(`R`) · 사업부 소명 검증(`R'`)** 모듈입니다.

> **에이전트 필독:** 이 폴더에서 작업하는 모든 코딩 에이전트(Claude Code, Codex, Antigravity 등)는 루트 [`AGENTS.md`](../../AGENTS.md)와 이 폴더의 [`AGENTS.md`](./AGENTS.md)를 함께 따릅니다.

---

## 1. 기술 스택 (Python 3.11 기준)

| 항목 | 선택 | 비고 |
|---|---|---|
| Python | **3.11.x** | AI/벡터DB 패키지 호환성 기준 버전 |
| 벡터 DB | **Chroma (로컬 영속)** | `PersistentClient`, 영속 경로 `.chroma/` (Git 제외) |
| 임베딩 모델 | **`text-embedding-3-large`** | **확정** — P1 확인 세트 합격(`#391`, `cause_only` + `raw_d045`, F1 `0.9091`, FP `0`, 오병합 `0`) |
| LLM 모델 | **`gpt-4o`** | **확정** — Structured Output 태깅·정성 요약 (테스트/CI는 100% Mock) |

### 금액·수치 규칙 요약 (상세: `AGENTS.md` 3장)
- **저장·계산:** 천원(`KRW_THOUSAND`) **정수(`int`) 전용** (`contracts.py` 금액 필드 = `int`). `Decimal`은 비율·증감률 계산에만 사용(`float` 금지).
- **억원 변환:** 리포트 표시 시점에만 Python 변환(`1억 = 100,000천원`). 소명 텍스트 금액(`"30억"`)도 추출 단계에서 천원 정수(`3,000,000`)로 바꾼 뒤 Python 합산.
- **검증 오차:** 천원 정수 간 검증은 **정확 일치**, 답안지(억원) 대조 시에만 소수 둘째 자리 반올림 + 허용 오차 **`±0.01억원`(= `±1,000천원`)**.
- **③ 정성 요약 입력 한계:** 금액·비율·건수는 payload 구성에서 제외하고 출력은 `verify_qualitative_bullets`로 차단한다(2중). 단 `title`·`common_cause` 안의 숫자 제거는 태깅 프롬프트 지시에 의존하며(확인 세트 `diag_normalized_cause_leaks` 1/20), `org_names`는 설계상 전달하고 출력 검증도 조직명은 검사하지 않는다. 실데이터 전환 전 입력 단계 점검 대상.

---

## 2. 3분 로컬 환경 세팅 (팀원 공통)

```sh
# 1) 프로젝트 루트에서 Python 3.11 가상환경 생성 & 활성화
python3.11 -m venv .venv
source .venv/bin/activate

# 2) 분석 파트 의존성 설치
pip install -r ai-data/analysis/requirements.txt

# 3) 환경변수 파일 생성 후 OPENAI_API_KEY 입력
cp ai-data/analysis/.env.example ai-data/analysis/.env
```

- **Git 훅 확인 (최초 1회):** `git config core.hooksPath .githooks`
- **테스트 실행 (`pytest`, API 키 없이 100% Mock 통과):**
  ```sh
  pytest ai-data/analysis/tests
  ```

---

## 3. 브랜치 & PR 흐름

```text
feat/CELL-번호-analysis-작업명  (티켓 미지정 시 feat/analysis-작업명)
  ──PR──▶  ai-analysis  ──PR──▶  ai-data  ──PR──▶  main
```

- 통합 브랜치(`ai-analysis`, `ai-data`, `main`)에 직접 커밋·푸시하지 않습니다.
- **Jira 키 주의:** 브랜치명에 `CELL-번호`가 들어가면 Jira 자동화가 해당 티켓 상태를 변경합니다. 분석 트랙 전용 티켓(`CELL-188`~`CELL-193` 등)을 연결해 `feat/CELL-번호-analysis-작업명`으로 작업하며, 미지정 시 `feat/analysis-작업명`을 사용합니다. (`feat/ai-data-analysis-...` 형식은 훅이 `ai-data` 파트로 읽으므로 사용하지 않습니다.)

---

## 4. 목표 폴더 구조 (담당 A / B 충돌 방지)

```text
ai-data/analysis/
├── AGENTS.md                 # 분석 파트 전용 에이전트 작업 지침
├── README.md                 # 셋업 & 협업 안내
├── requirements.txt          # 독립 Python 3.11 의존성
├── .env.example              # 환경변수 템플릿 (실키 금지)
├── .gitignore                # .chroma/, .env 등 분석 파트 전용 제외 규칙
├── contracts.py              # [공유 계약 초안] Pydantic 입출력 모델, value_type는 11/25 합의
├── llm_client.py             # [공동 합의] 공용 LLM/임베딩 래퍼 (상한·재시도·요약 로깅·Mock)
├── mock_data/                # [담당 A] 합성 더미 (.json만 사용, .csv/.xlsx 금지)
├── data_adapter.py           # [담당 A] 로컬 JSON ↔ 추후 BE API 교체 지점
├── gap_ranker_contrib.py     # [담당 A] P1: Top N + 조직×계정 기여도 + YoY/캘린더
├── vector_store.py           # [담당 B] Chroma 로컬 영속 적재/검색 (11개 메타데이터: approval_status·yyyymm_int 포함, 기본 APPROVED 전용)
├── reason_tagger_cluster.py  # [담당 B] P1: #tagging + 유사도 클러스터링 + 공통 패턴
├── report_r_builder.py       # [담당 B] P1: 전사 리포트(R) 3단 레이아웃 조립
├── annual_plan/              # [담당 B] F8: 연간 반복 원인 & 내년 계획 제언 (공개 함수 generate_next_year_plan_advice)
├── amount_parser.py          # [담당 A] 공용 금액·비율 표현 파서 (F5·QnA 공용: extract_amounts·extract_percent_mentions)
├── gates.py                  # [담당 B] P2 공용 순수 함수: K-IFRS 전월 추정 역분개·정산 어휘 게이트
├── qna/                      # [공동] 4.6.6 대화형 QnA (schemas 공동 / tools·auth_filter A / verifier·orchestrator B)
├── reconcile/                # [P2 소명 검증] amount_reconciler.py(담당 A, 정산기) · amount_parser.py(호환 재노출) · masking/labeling/defect_detector.py(담당 B)
├── audit/                    # [담당 B] P2 F6 과거 이력 대조 감사 (공개 함수 audit_explanation)
└── tests/                    # [공동] pytest 기반 100% Mock 자동 테스트 (수치 환각 0% 검증)
```
