# AI / Data

엑셀 파싱·정규화와 AI/Data 처리 로직을 개발하는 영역입니다. 11/24부터 AI 고도화를 두 트랙으로 나눠 진행합니다.

- **A2A·MCP 트랙(업무 자동화, AX)**: [`a2a/`](a2a/README.md), 통합 브랜치 `ai-a2a`
- **분석·RAG 트랙**: [`analysis/`](analysis/README.md), 통합 브랜치 `ai-analysis`

두 트랙은 코드와 의존성 파일(`requirements.txt`)을 따로 둡니다. 흐름은 `트랙 → ai-data → main`입니다.

## 담당 범위

- 양식 구조와 코드표 해석
- 셀 값·기간·단위의 추출과 정규화
- 원천 위치와 확인 필요 항목 반환
- 합성 샘플·정답표 생성과 평가(M7)

현재 합성·평가 코드는 Python 3.10 이상과 openpyxl·unittest를 사용합니다. 이 폴더를 별도 API 서버나 배포 단위로 정한 것은 아닙니다. 현재 이 폴더에는 파서 본체는 없고, 파서를 시험할 **합성 샘플·정답표 생성 코드와 평가 코드**가 있습니다.

현업 원본이나 개인정보를 이 폴더에 복사하지 않습니다. 개발·검증에는 허용 범위를 확인한 합성 데이터 또는 검수 사본을 사용합니다.

## 구성

| 파일 | 역할 |
| --- | --- |
| `generate_synthetic_opex.py` | 첨부1 합성 샘플(xlsx)과 정답표(csv)를 만들고, 엑셀로 재계산한 파일을 `verify`로 대조한다 |
| `monthly_set.py` | 기본 세트 `S02_연간60`의 12개월 체인 계산(순수 계산, 엑셀·CSV 없음): 값 규칙, 변경 선택, 갭 정답 행 |
| `generate_monthly_set.py` | 기본 세트 `S02_연간60` 생성: 5조직 × 12개월 = xlsx 60개, 정답표 2개, `manifest.csv`, `변경목록.csv`. `verify`로 재계산한 파일을 대조 |
| `generate_error_set.py` | 오류 변형본 `E01_오류3` 생성 (`S02` 조직A 2026-09 기반) |
| `generate_boundary_set.py` | 경계 변형본 `G01_경계1` 생성 (`S02` 조직A 2026-09 기반) |
| `block_error_set.py` | 차단·오류 변형본 `E02_차단7`의 계산(순수 계산): 변형 7종 정의와 정답 행 |
| `generate_block_error_set.py` | 차단·오류 변형본 `E02_차단7` 생성 (`S02` 조직A 2026-09 기반): 차단 5종(E3·E6·E20·VALUE_UNDECIDED·CODE_NA)과 비차단 2종(E14·E11). `verify`로 심은 상태 점검 |
| `outlier_set.py` | 내용상 이상치(E4·E17) 임시 규모 기준(`SCALE_OUTLIER`, 비차단 · 12/02 PM 승인, 공통 개발문서 반영은 보류) 판정기 `detect_scale_outliers(..., sheet=...)`와 변형본 `E03_내용이상치6` 순수 계산(이슈+갭 정답 행 포함) |
| `generate_outlier_set.py` | 내용상 이상치 변형본 `E03_내용이상치6` 생성 (`S02` 조직A 2026-09 기반): E4·E17_HIGH·E17_LOW·E17_NEG·E17_TRILLION·E4_REV 6종. `verify`로 심은 상태·갭 행 점검 |
| `scenario_set.py` | (폐기) 초기 시연 세트 `S01` 구성 코드. 현재 기본 세트는 `S02_연간60` |
| `generate_attachment23_truth.py` | 첨부2·3(S03) 합성 샘플에서 독립 정답표 CSV를 만들고 BE 파서 덤프와 `evaluate_parser.py`로 채점 |
| `check_org_keys.py` | 조직 키 대조(CELL-140). S02 정답표의 사업부코드가 BE 최초 등록 키 파일(`be/cellsure/db/seed/.env.org-keys.psql`)과 같은지 본다. 코드 값은 출력하지 않고 어긋난 조직만 알린다. 사용: `python3 ai-data/check_org_keys.py <키 파일> <정답표_첨부1.csv>`. 현업 코드는 저장소에 없어 시험(`tests/test_org_keys.py`)은 가짜 코드로 대조·종료코드를 보고, 등록 SQL·시드(`be/cellsure/db/seed/`, 읽기 전용·없으면 건너뜀)의 자리표시 ORG-X·조직 변수·조직 이름 순서가 조직A~E와 같은지 본다 |
| `recalc_excel.py` | 만든 xlsx를 엑셀(macOS)에서 열어 재계산·저장하고 작성자를 `synthetic`으로 되돌린다 |
| `basis_text.py` | 산출근거 문장 생성(CELL-73). 계정별 수량·단가 표와 `make_basis()`. 수량 × 단가 × 12개월 + 조정의 합이 그 줄의 연간 계획과 정확히 맞는다(SR-T2) |
| `answer_key_columns.py` | 정답표에 덧붙이는 갭 종류 세 열(`gap_comparison_comparison_kind`, `baseline_value_type`, `current_value_type`) |
| `profile_loader.py` | `threshold_profile.json`을 읽고 검증한다. 단위는 `KRW_THOUSAND`(천원)만 받는다 |
| `threshold_profile.json` | 갭 임계 프로파일 `SYN-01`(AI/Data1 소유). **합성 샘플용 가정**이며 현업 기준이 아니다 |
| `evaluate_parser.py` | 정답표 기준 채점. `selfcheck`(파서 없이 자기 점검), `sweep`(임계 변화에 따른 지표) |
| `a2a/` | AI 업무 자동화(AX) 트랙. 부서·경영기획 Agent(A2A), CellSure MCP 서버, AI Gateway(OpenAI 경유·가명화), 사람 확인 단계, 평가. 11/24 착수. 통합 브랜치는 `ai-a2a`. 셋업·구성·실행은 [`a2a/README.md`](a2a/README.md), 운영 설정은 [`a2a/docs/운영준비.md`](a2a/docs/운영준비.md) |
| `analysis/` | AI 분석 파트(RAG 분석 에이전트·리포트·소명 검증). 11/24 착수. 통합 브랜치는 `ai-analysis`(폴더 이름은 `analysis`). 셋업과 구성은 [`analysis/README.md`](analysis/README.md) |
| `tests/` | 위 코드의 시험 |
| `docs/` | 갭·오류 정의, 접점 I-1·I-3 합의, 합성 샘플 규칙, PM 수정 요청서(BE 전달용). 목록은 [docs/README.md](docs/README.md) |

## 실행 방법

준비: Python 3.10 이상, `pip install openpyxl`. 합성 엑셀을 새로 **생성할 때만** 보호를 해제한 첨부1 사본(템플릿)이 필요하다. 현업 코드표가 들어 있어 저장소에 없고, 허용받은 사람만 갖는다. 아래 시험과 분석 파트(`analysis/`, 저장소의 `mock_data/` 합성 데이터 사용)는 이 사본 없이 실행된다.

```bash
# 작업 폴더: CELLSURE와 데이터 폴더가 함께 있는 곳
export CELLSURE_DATA_DIR=<데이터 폴더>          # 결과는 <데이터 폴더>/out 에 만들어진다
export CELLSURE_TEMPLATE=<보호 해제 사본 경로>
python3 CELLSURE/ai-data/generate_synthetic_opex.py          # 같은 입력이면 같은 결과(SEED=42)

# 만든 xlsx를 엑셀에서 열고 저장(재계산)한 뒤, 파이썬으로 다시 저장하지 말고 읽기만 한다
python3 CELLSURE/ai-data/generate_synthetic_opex.py verify <데이터 폴더>/out/합성_첨부1_조직A_v2.xlsx v2

python3 CELLSURE/ai-data/evaluate_parser.py selfcheck        # 정답표 평가 자기 점검
python3 -m unittest discover -s CELLSURE/ai-data/tests       # 시험 (엑셀·CSV 없이 돈다)
```

## 샘플 세트 구조

전달하는 샘플 묶음(zip)은 세트별 폴더로 나눈다. 규칙은 [합성 샘플 작성 규칙](docs/CellSure_합성샘플_작성규칙_v0_2_통합본_261110.md) 4.9(SR-M)에 있다. **기본 세트는 `S02_연간60`이며, 오류·경계 변형본은 `E01_오류3`·`E02_차단7`·`G01_경계1`을 사용한다.** 첨부2·3 단위 변환 실측용 `S03_첨부23`도 함께 둔다.

| 세트 | 내용 | 상태 |
| --- | --- | --- |
| `S02_연간60` **(기본 세트)** | 5조직 × 2026년 1~12월 = 60파일 + 파일별 정답표 | 있음(11/16, `generate_monthly_set.py`) |
| `E01_오류3` **(오류 변형본)** | S02 조직A 2026-09의 오류 변형본 3개(E24·E25·F1). 기본 세트와 별도 | 생성 코드 있음(`generate_error_set.py`); 결과 파일은 Git 제외 |
| `E02_차단7` **(차단·오류 변형본)** | S02 조직A 2026-09의 변형본 7개(차단 5종 + 비차단 2종). E01과 별도. 오류 정의서 §8 표(§9는 BE 구현 대응) | 생성 코드 있음(`generate_block_error_set.py`, 11/20); 2차 실측 완료(12/02, `measure_results/error_detection/`); 결과 xlsx는 Git 제외 |
| `E03_내용이상치6` **(내용상 이상치 변형본)** | S02 조직A 2026-09의 비차단 내용상 이상치 6개(OpEx E4·E17_HIGH·E17_LOW·E17_NEG·E17_TRILLION + 매출 E4_REV, `SCALE_OUTLIER`, 이슈+갭 정답 공존). 6종 모두 같은 칸에 이상치 알림과 계획·추정 갭이 함께 있어 FE 표식 공존 확인에 쓸 수 있다. 정답표는 부분 정답표로 갭 행은 바꾼 칸만 기록(나머지 칸은 S02 조직A 9월 정답표 기준)하며, E03은 오류 탐지(`evaluate_error_set`) 채점용이다. 결과 xlsx는 Git에 올리지 않고 팀 내 직접 전달한다. | 생성 코드·판정 규칙 있음(`outlier_set.py`, `generate_outlier_set.py`, 12/02 PM 임시 기준 승인·공통 개발문서 반영은 보류); BE `SCALE_OUTLIER` 반영 후 실측 대기 |
| `G01_경계1` **(경계 변형본)** | S02 조직A 2026-09의 임계 경계 6칸을 바꾼 변형본 1개 | 생성 코드 있음(`generate_boundary_set.py`); 결과 파일은 Git 제외 |
| `S03_첨부23` | 첨부2·3 합성 파일 4개(AI/Data1 작성). 러프 세트이며 단위 변환 실측용 독립 정답표 생성·채점 코드(`generate_attachment23_truth.py`)가 있다 | 합성 파일 있음(11/16); 1차 측정 결과 JSON 있음(11/23, `measure_results/read_conversion/`); 합성·정답표 파일은 Git 제외 |

- `S01_시연7`은 폐기했다(초기 시연용 세트, 현재 기본 세트는 `S02_연간60`).

세트마다 `README.md`, `manifest.csv`, 정답표를 두고, 루트 `README.md`가 세트 목록을 안내한다. 새 시험 항목이 생기면 기존 세트를 고치지 않고 새 세트 폴더를 더한다.

## 측정 기록 현황 (12/02 2차 측정 갱신)

저장소의 `measure_results/` 파일 기준이다. 2026-12-02에 `origin/main` 최신 BE(`a3adb84`, `workbook-parser/2`)를 로컬 PostgreSQL에서 실행해 누락된 2차 측정(`S02` 판독·인식률, `G01`, `E01`, `E02`)을 기록했고, 이 값은 **AI/Data 로컬 실측(BE 적재·갭 엔진 로컬 실행, 인증·API 경로 미경유)**이며 **BE 재현·공식 확정(CELL-213)은 별도**다. 규칙과 재현 절차는 [measure_results/README.md](measure_results/README.md).

| 세트 | 지표 | 회차·측정일 | 결과 파일 | 상태 |
| --- | --- | --- | --- | --- |
| `S02_연간60` | 판독 정확도 92,820/92,820, 음수 변환 120/120, 빈칸→0 60/60 | 1차 11/18, 2차 12/02 | `read_conversion/20261118_1차_S02연간60.json`, `read_conversion/20261202_2차_S02연간60.json` | measured. 단위 변환은 `no_case` |
| `S02_연간60` | 인식률 **92,880/92,880 (100%)** (BE 후보 합계 123,840/123,840, 차이 30,960칸 = '27 계획 빈 칸) | 1차 11/18(`unmeasured`) → **2차 12/02(`measured`)** | `read_conversion/20261202_2차_S02연간60.json` | **measured**. D-08 확정 분모·`workbook-parser/2` AI/Data 로컬 실측(BE 재현·공식 확정은 CELL-213 별도) |
| `S02_연간60` | 갭 재현율 850/1,840(1차) → 1,840/1,840(2차), 대조군 오탐 0/660 | 1차 11/18, 2차 11/20 | `gap/20261118_1차_S02연간60.json`, `gap/20261120_2차_S02연간60.json` | measured. `gap/20261118_참고예상치_S02_매출키AD.json`은 `reference`(실측 아님) |
| `G01_경계1` | 경계 일치 4/6(1차) → **6/6(2차)**, 갭 재현율 21/47 → **47/47**, 대조군 오탐 0/20 | 1차 11/18, **2차 12/02** | `boundary/20261118_1차_G01경계1.json`, `boundary/20261202_2차_G01경계1.json` | **measured**. 매출 줄 키(A~D) 반영 후 6/6·47/47 해소 |
| `E01_오류3` | 오류 의심 탐지 3/3, 파일 단위 차단 0/2(1차) → **2/2(2차)** | 1차 11/18, **2차 12/02** | `error_detection/20261118_1차_E01오류3.json`, `error_detection/20261202_2차_E01오류3.json` | **measured**. BE PR #218(`UPLOAD_BLOCKED`) 반영 후 E24·E25 차단 2/2, 비차단 F1 오차단 0/1 |
| `E02_차단7` | 오류 탐지 **7/7**, 파일 차단 **5/5** (비차단 E14 `SUM_MISMATCH`·E11 `DUPLICATE_ROW_KEY` 오차단 0/2) | **2차 12/02** | `error_detection/20261202_2차_E02차단7.json` | **measured**. 첨부1 E14 경고 경로(`WorkbookParser.checkAnnualSums`) 로컬 실측 확인 |
| `S03_첨부2`·`S03_첨부3` | 판독·음수·단위 변환(첨부2 15,210/15,210, 첨부3 720/720) | 1차 11/23 | `read_conversion/20261123_1차_S03첨부2.json`, `..._S03첨부3.json` | measured. 인식률은 D-08 분모가 첨부1 전용이라 `unmeasured` |

- **CELL-109(2차 측정)**: `S02` 판독·인식률, `S02` 갭, `G01` 경계, `E01` 오류, `E02` 차단 7종 2차 결과 JSON 기록 완료(12/02, `be_commit: a3adb84`). 이 값은 AI/Data 로컬 실측(선행 재측정)이며 BE 재현·공식 확정(CELL-213) 결과가 아니다. 병합 후 운영 UI-08(`GET /validation-results`)에 `S02` `recognition_rate` 전환(`unmeasured`→`measured`)을 반영하려면 BE 재빌드·재배포 요청이 필요하다.
- **CELL-103(규칙 검증 GR-1~GR-4 · 열람 범위 · MVP AI 미사용)**: 2026-12-02 `origin/main`(`f9d718f`) 및 `origin/frontend`(PR #617 포함) 코드 정적 전수 점검 완료 — **위반 0건(PASS)**.
  - **GR-1**: BE에 `cell_values` 수정 API·SQL 없음(`/cells/{id}` 읽기 전용), FE `Grid.tsx`에 셀 값 편집기 없음(유일한 `<input>`은 주소 이동용 이름 상자 `.namebox`).
  - **GR-2**: `Grid.tsx`·`spreadsheet.css`는 갭 채우기·메모·셀/범위 선택·시트 탭·고정 행/열 등 기획 필요 동작만 구현.
  - **GR-3**: `<Grid>` 사용 화면은 `VersionWorkspace`(UI-04·10·11)·`Baseline`(UI-06)·`AggregateSheet`(UI-12 시트 탭) 3곳뿐이며 목록·대화·검증 결과 화면은 표/목록/대화 형태 유지.
  - **GR-4**: 파싱(`WorkbookParser`)·갭(`GapEngine`)은 100% 규칙 코드, A2A `mcp_server.py`는 `confirm` 도구 제외로 Agent 자가 확정 차단, `AgentProposalExecutor`는 사람 확정 시에만 소명·검토 실행(숫자 수정 경로 없음), `ai-data/` 합성 코드는 LLM·외부 API 호출 없음.
  - **열람 범위**: BE `VersionAccessService`로 조직 담당자 활성 배정 조직 한정·`UNASSIGNED` 전체 차단, UI-08(`ValidationResultService`)·집계·갭분석·정책·내보내기·사용자 관리·회차 마감은 `requirePlanner`, `ReviewDecisionService`에서 업로더 본인 승인·반려 `SELF_REVIEW_FORBIDDEN` 차단, FE `App.tsx` 경영기획 전용 7개 라우트 `PlanningOnly` 가드 확인 *(경미한 참고: `ReasonService.list`·`ParseViewService.cell`은 조회 후 권한 검사라 404/403 응답 차이는 남으나 타 조직 열람은 403 차단)*.
  - **MVP AI 미사용**: `be/cellsure/src/main/`·`build.gradle*`·`design-fe/src/` 내 OpenAI·LLM SDK/직접 호출 0건(AI 연계는 고도화 `/api/v1/agent-*`·`/api/v1/annual-insights` 경로에만 분리). 실배포 브라우저·API 동작 검증은 `CELL-150`(12/3 통합 테스트)에서 확인.

## 규칙과 주의

- **금액 기준 단위는 천원 하나다.** 정답표의 `값`, `변동 금액`과 임계가 모두 천원이다.
- **결과 파일(xlsx, csv, zip)은 git에 올리지 않는다.** 합성 샘플에 현업 코드가 그대로 들어 있어 팀 안에서 직접 전달한다.
- 만드는 규칙은 [합성 샘플 작성 규칙 v0.2 통합본](docs/CellSure_합성샘플_작성규칙_v0_2_통합본_261110.md)에 있다. 갭·오류의 정의는 [갭 정의서](docs/CellSure_갭정의서_v0.2_261112.md)·[오류 정의서](docs/CellSure_오류정의서_v0.1_261112.md)와 [접점 I-1·I-3 메모](docs/CellSure_접점I1I3_형식확정메모_v0.2_261112.md)가 정한다.
- 임계(금액·증감률·결합 방식)는 합성 샘플 시험용 가정이다. 실제 금액·증감률 임계값은 사용자 설정이며 MVP는 조직·계정 구분 없이 공통 정책 한 벌을 사용한다. 허용 입력 범위·금액 임계 비활성 시 예외 처리는 미결이다(Q-C7, GD-26·GQ-1).
- 임계 단위를 바꾸면 로더와 평가 코드가 즉시 중단한다. 바꾸려면 정답표 열과 평가 코드를 함께 고친다.

[자료 보안 규칙](../docs/security.md) · [커밋 규칙](../docs/git-commit-convention.md)
