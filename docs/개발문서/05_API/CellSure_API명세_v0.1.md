# CellSure API 명세 v0.1

## 0. 문서 정보

| 항목 | 내용 |
| --- | --- |
| 상태 | 초안 v0.1 · 구현/팀 확정 아님 |
| 작성일 | 2026-11-08 (인계 지정일; 실제 작성 완료는 결과서 참조) |
| 수정일 | 2026-12-04 (소명 검색 RAG: API-AX-15~17 신설, 503 `VECTOR_SEARCH_UNAVAILABLE`, 부록 7.11. WBS 4.6.1·FR-M6-03, PR #829, PM 위임) · 2026-12-04 (API-UP-03 경계 월 지정 값은 화면에서 보내지 않음, FR-M1-07·QA #14) · 2026-12-04 (API-NT-03 Ping 수신자 0명 조직 저장 거부, QA #11) · 2026-12-03 (계획연도 개설 API-SY-07 신설, API-UP-03 원장 연도 검사(고른 원장 연도의 계획 블록 필요). PR #747·#754) · 2026-12-03 (12/3 가드레일 후속: Cycle 상태 `NOT_OPENED`(미개시) 추가, 미개시 회차 쓰기 409 `CYCLE_NOT_OPENED`, 1월은 기준선 전체 승인 시·다음 달은 앞 달 마감 시 오픈, 앞선 달 검사를 조직별 보류로 변경, 수동 재개 가장 최근 마감 회차만 확정. PR #727) · 2026-12-03 (12/3 PM 워크플로 가드레일: API-UP-03 회차 월 일치·확정값 변동 422·승인 대상 재업로드 409·앞선 달 열림 409, API-RV-02 앞선 달 열림 409, API-RV-04 정정 경로, API-SY-05 마감 조건·다음 달 회차 자동 생성, API-SY-06 재개 조건, API-AUTH-05 중복 지정 차단, API-AUTH-10 책임 정 교체 신설. D-14·D-15·D-18 해소) · 2026-11-30 (API-AUTH-08 로그아웃 추가, PM 요청; API-AUTH-01 return_to 및 API-AUTH-02 복귀 Location 반영, CELL-217·PR #500) · 2026-11-27 (디버깅 통합 기준, CELL-206, 책임 정·부 코드, 파서 경고 15종, API-AX-01~06·NT-04·05 본문, API-QA-01 처리 범위, Aggregate 조직별 승인값, PingPong 실사용 계약 4건 PM 승인 반영: API-SY-05·06 회차 마감·재개와 마감 회차 쓰기 409 CYCLE_CLOSED, API-AX-02~05 정·부 2인 확정·scope, API-AX-07~11 Agent 실행 요청 대기열, AGENT_PROPOSAL 알림·NotificationDelivery 필드, 부록 7.8·YAML) · 2026-11-26 (API-AX-06 확정 이벤트 서비스 전용 조회 추가, 7.6·YAML. AX 알림 중계 API-NT-04·05 부록 7.7·YAML 추가, organization_values BE 구현·main 병합, CELL-203 키 정렬, CELL-204 리마인드 정책, CELL-200 BE 계약 대조, PM 결정 Q-T3·C-05 안 A와 E4 F8 범위) · 2026-11-25 (API-AUTH-07 역할 미지정 사용자 삭제 추가, 고도화 시제품 API-AX-01~05 부록 7.6·YAML 추가, Aggregate.organization_values 선택 필드 기록) |
| 범위 | MVP-1·MVP-2와 고도화 Agent·알림 연동. 기획서 11.1·11.3 최우선 |
| 근거 | P `01_기획/CellSure_기획서_261107.md` → FN `03_명세/CellSure_기능명세서_초안_v0.1_261107.md`(v0.7.2, 11/27) → FR `03_명세/CellSure_요구사항명세서_초안_261107.md`(v0.7.4, 11/27) → `04_ERD/CellSure_ERD_README` → WBS 세부/v4 → `CellSure_질문사항_261107.md` → 화면 명세. 컬럼명·타입만 같은 ERD의 `CellSure_ERD` 논리 모델로 보완 대조 |
| 짝 파일 | [cellsure-openapi.yaml](cellsure-openapi.yaml) |
| 화면 | `06_화면설계/CellSure_화면목록_v0.1.md` |
| 취급 | 외부 공유 금지. 예시는 합성. 보호 폴더·원본 양식 미열람 |

기획서에 있는 기능만 API로 도출했다. 메서드·경로·전송 필드명은 이 초안의 연결 계약 표기이며 기획 결정의 추가가 아니다. 미결 하위 필드는 추정하지 않는다. 구조가 미정인 object는 불투명 데이터 계약으로 표시했으며, 그 구조가 필요한 쓰기 동작은 해당 TBD 합의 후 구현한다. 구현 완료·정책 확정으로 해석하지 않는다.

## 1. 공통 규칙

### 11/13 정책 정렬 (AD-01~16)

기획서 §6.3.1을 적용한다. 상부 보고의 계획→실적 탐지가 주 기능이고 추정 변경은 협업 지원이다. 기존 경로·필드·enum 구조는 유지하며 미결 표시·저장 구조를 새로 만들지 않는다.

- 월별 금액 빈칸은 0 계산+사용자 알림, 원래 입력된 0과 구분 가능해야 한다. API null·행/시트/조직의 부재를 FE에서 0으로 채우지 않는다. 표시·저장 형태는 미결이다(AD-01). 인식률 후보의 빈칸·명시적 0은 모두 분모에 포함한다(FR-M1-09).
- 정규 금액·차이값·금액 임계값은 천원, Decimal 문자열로 전송한다. 원 단위 중복 필드를 추가하지 않는다. 원본 표시 단위를 추적하고 화면 억원 표시는 환산한다. 첨부2 원본 단위는 미확정이다(AD-09).
- 형식 오류 검사(확정값 변동 확인 포함) → 내용상 규모 경고 → 갭 탐지 순서다. 정상 해석 불가 형식 오류는 제출 파일 전체의 파싱·적재를 차단하고, 중복 비교 키 의심은 비차단 확인 필요로 표시한다. 내용상 경고는 차단·자동 보정 없이 갭 탐지를 계속한다. 파일 차단·비차단·범위 제외 기준은 FN-UP-05를 따른다(AD-02·15).
- 임계 경계는 `초과(>)`, 분모는 기준값 절댓값, 활성 기준 결합은 OR(팀결정)이다. 기준값 0은 비율 NULL·증감액 판정이며 AND여도 금액만 적용한다. 금액·증감률 임계값은 사용자가 설정한다(11/16, GD-26)(AD-05·08).
- 줄/답안지 합계 독립 판정·연간 제외는 팀결정+열림이며 층 구분은 1단계 평가용이다. 비교별 기록은 유지하되 동일 칸 소명·Ping은 중복 요청하지 않는다. 추정 변경분 집계는 승인본 대비 차이만 쓴다. 사용자 셀 묶음 사전 제안 금지와 보고 중복 제거를 구분한다(AD-06·07).
- 추가/활용외 숨김 시트는 읽지 않으며 필수 시트 누락과 구분한다. 추정 자동 보정은 하지 않는다. 기준값 0·음수·신규/삭제·부호 전환은 MVP에서 금액으로 판정하고 비율은 판정에서 제외한다(부호 전환의 비율은 기록만). 비교 키 구성·모호한 갭 저장은 미결이다. 조직·계정 임계 덮어쓰기는 후속 제안이며 MVP는 사용자 설정 공통 정책 한 벌을 쓴다(AD-03·04·11·13·14).


### 1.1 경로·인증·권한

- Base URL `/api/v1`. 아래 경로는 이를 제외한 상대 경로다.
- Google OAuth 기반(P M8-1·9.3). 인증은 서버 세션 쿠키를 사용한다. 쓰기 요청에는 `XSRF-TOKEN` 쿠키 값을 `X-XSRF-TOKEN` 헤더로 보낸다(CELL-133). YAML은 각 operation의 `x-authentication`과 권한 설명에 적용 범위를 기록한다. 로그인 시작·콜백은 미인증 진입이며 콜백은 Google 응답과 state를 검증한다.
- 조직 담당자(책임 정·부)는 자기·자기 조직만, 경영기획 담당자는 전체. 경영기획 내부 등급 역할 없음(P 3장·M8-3). 조직 배정을 OAuth 로그인으로 대체하지 않는다. 목록·비교의 양쪽·셀·원본·다운로드·소명 FK까지 동일 경계를 검사한다.
- 첨부1·2·3 업로드·열람 범위는 경영기획의 모든 원장과 조직 담당자의 활성 담당 조직 원장이다(D-20). 첨부2·3은 업로드·정규화·적재·인식 결과까지만(P 11.1). 업무 계보·승인·반려·철회·갭·소명·Ping·집계·시나리오·출력 대상에 포함하지 않는다. 연결 합산 조회(API-AG-09, FR-M4-07)만 적재된 첨부2 값을 읽어 더한다(11/9).
- 자기 파일 승인·반려 금지(11/9, P 3장·M3-10): 승인·반려 요청자가 해당 버전의 업로더(`document_versions.app_user_id`, 버전 작성자)와 같으면 `SELF_REVIEW_FORBIDDEN`(403)으로 거부한다. 경영기획이 직접 올린 파일은 다른 경영기획 담당자가 처리하며 경영기획 안에서 역할은 나누지 않는다. 서버가 인증 사용자와 업로더를 비교하며 컬럼·테이블 추가 없음. 철회·소명 등 다른 동작에는 적용하지 않는다.
- 사용자 ID·업로더·설정자·처리자·시각·계보·금액 요약은 서버가 결정한다. 요청으로 전달받아 위조하지 않는다. 인용된 수치 100→150, ORG-A는 합성이다.

### 1.2 envelope·페이지·시간·수치

```json
{"success":true,"data":[],"error":null,"meta":{"next_cursor":null}}
```

실패는 `success=false,data=null,error={code,message},meta={}`. 조회/쓰기 성공은 JSON envelope, OAuth는 302 Location, 원본·xlsx는 바이너리 응답으로 예외다. 바이너리도 실패는 JSON envelope. 업로드 HTTP 201은 파싱·정규화 결과와 새 버전의 적재가 끝났음을 뜻한다. 후속 갭 계산 실패는 로그에 남기고 적재를 유지한다. 나머지 생성/판단/설정은 아래 목록과 YAML의 성공 상태를 따른다. 미결 규칙에 의존해 실행할 수 없는 동작은 `DECISION_REQUIRED`로 표시하는 초안 계약이며 실패를 완료로 만들지 않는다.

목록/격자에 `cursor`, `page_size`와 `meta.next_cursor`를 사용한다(전송 설계안). 첫 커서는 생략, 기본 건수·상한·정렬·기술 구현은 TBD(D-24); 임의 기본값 없음. 조회 중 버전/파싱 실행을 바꾸지 않는다. 페이지별 결과만으로 전체 갭 수·금액을 단정하지 않는다. 배열을 갖는 단일 결과 중 별도 커서 없는 것은 완전한 한 결과다. 큰 결과 전송 한계는 TBD(D-24).

API-UP-05와 API-GP-04는 `page_size`를 지정하면 페이지를 나누고, 다음 페이지가 있으면 `meta.next_cursor`를 반환한다. `page_size`를 생략하면 조회 범위의 전체 결과를 반환한다. API-AG-02·04와 API-QA-01은 전체 목록과 `meta.next_cursor: null`을 반환한다. 이 목록의 페이지 도입은 TBD(D-24)다.

ERD `timestamptz`는 시간대 포함 ISO 8601, 월은 `YYYY-MM`(DB date로 변환), 기간 시작/끝은 `YYYY-MM-DD`. bigint ID와 numeric/Decimal은 **문자열**로 전송한다. JS 부동소수 금액 합산 금지. 정규 금액은 천원(AD-09), DB scale·반올림은 TBD(D-18), 잔여 계산은 TBD(D-05)/TBD(D-19). API null과 데이터 부재를 FE에서 0으로 채우지 않는다. 월 금액 빈칸의 0 정규화는 파싱에서 수행하고 변환 사실을 사용자에게 알린다(AD-01). 정수 카운트와 row_version은 integer다.

### 1.3 오류 계약(초안 전송 코드)

| 코드 | HTTP | 의미 |
| --- | --- | --- |
| INVALID_REQUEST | 400 | 타입·필수·참조 조합·입력 길이 오류 |
| UNAUTHENTICATED | 401 | Google 인증/인증 컨텍스트 없음 |
| FORBIDDEN | 403 | 역할·조직·원본 파일 권한 없음 |
| SELF_REVIEW_FORBIDDEN | 403 | 승인·반려 요청자가 해당 버전 업로더와 같음(11/9). 다른 경영기획 담당자가 처리 |
| NOT_FOUND | 404 | 허용 범위 내 대상 없음 |
| CONFLICT | 409 | row_version 충돌·확정된 상태 조건 충돌. 마감된 회차의 쓰기는 message "마감된 회차입니다", `error.details[0].reason=CYCLE_CLOSED`(API-SY-05). 미개시 회차의 쓰기는 message "아직 열리지 않은 회차입니다", `error.details[0].reason=CYCLE_NOT_OPENED`(12/3, PR #727) |
| REASON_INCOMPLETE | 409 | 검토 요청에 포함된 소명으로 설명되지 않은 기준 초과 갭이 있음. `error.details[]`에 누락된 `gap_cell_id`를 반환(API-RS-04) |
| UNREADABLE_FILE | 422 | 손상·확장자 불일치로 수락 불가 |
| UPLOAD_BLOCKED | 422 | 첨부1 파일 검증에서 차단 오류 발견. `error.details`에 위치별 사유를 반환(API-UP-03, FN-UP-05) |
| PROCESSING_FAILED | 422 | 파싱 또는 출력 실패. 정상 완료와 구별 |
| DECISION_REQUIRED | 409 | 필요 업무 규칙 미결 또는 업로더 본인의 소명 정리 MVP 미지원(D-20) |
| INTERNAL_ERROR | 500 | 내부 처리 실패. 민감 상세 미노출 |
| VECTOR_SEARCH_UNAVAILABLE | 503 | DB에 pgvector 확장이 없어 벡터 검색을 쓸 수 없음. 호출 쪽(AX)은 키워드 검색으로 대신한다(API-AX-17, 12/4) |

### 1.4 상태·동시성·처리 경계

첨부1 파일 버전의 최소 상태는 검토 대기·승인·반려·대체됨이다. 첨부2·3 버전의 업무 상태는 null이다. 버전 상태 코드와 세부 전이는 TBD(D-04), 그 밖의 도메인 전송 코드는 D-05/D-17/D-20/D-22에서 정한다. 미제출은 파일 없는 회차 대상의 현황이다. 첨부1의 버전 상태가 검토 대기일 때만 제출 상태를 판단한다. 회차 없는 연초 기준선이거나 같은 버전에 검토 요청(`SUBMIT` 사건)이 있으면 검토 큐다. 그 밖에 갭 비교가 아직 없으면 갭 계산 전이고, 비교가 있으면 기준 초과 계획 대비·추정 변경 갭 0건은 검토 큐, 1건 이상은 소명 전이다.

이전 버전은 같은 원장 직전 업로드(반려본 포함), 추정 변경 비교 기준은 같은 원장의 직전 달 마감 회차의 최종 유효 승인 **사건**이며 업로드 때 고정한다. 기준본이 없으면 비워 두고 추정 변경 비교를 생략한다. 계획 기준선도 별도다. 재제출 식별은 이전 버전 반려에서 도출하며 별도 resubmitted 필드를 만들지 않는다. 같은 원장 새 업로드는 앞 검토 대기본(소명 전 포함)을 대체됨으로 처리하고 검토 대상에서 제외하되 원본·버전·소명·갭을 보존한다.

값이 바뀌는 ERD 테이블은 row_version 검사를 적용하고 불일치는 CONFLICT(409). 불변 개정은 새 행 추가다. 값이 바뀌는 ledgers 포인터·document_versions 상태·reason_revisions 제출 시각도 11/9 결정으로 row_version을 둔다(ERD README 9장). 승인·반려·철회·소명 제출 요청은 화면이 읽은 `document_version_row_version`을 보내고, 다르면 CONFLICT(409). 승인·반려·철회·업로드·소명 제출은 서버가 같은 원장(`ledgers`) 행을 잠근 트랜잭션에서 처리하므로 같은 원장의 동시 요청은 순서대로 반영된다(P 5장 "온 순서대로"). 상태 변화 이력은 review_events에 사건으로 남기며 로그를 삭제하거나 비교 기준을 재지정하지 않는다. 수동 Ping 중복은 서버가 만든 중복 방지 키로 막는다(API-NT-01). 중복 파일 판정은 TBD(D-24), 오래된 제출 승인 순서·최신 승인 선정은 TBD(D-12). 클라이언트 Idempotency-Key·잠금 헤더·재시도 횟수 없음. 승인 사건과 현재 반영 포인터의 원자성은 데이터 일관성 결과 조건이다.

정상 해석 불가 형식 오류는 제출 파일 전체의 파싱·적재를 차단하고 중복 비교 키 의심은 비차단 확인 필요로 표시하며, 내용상 경고는 갭 탐지 계속(AD-15). 기준 초과 갭을 모두 제출하는 소명에 연결해야 검토 요청을 수락한다(FR-M3-19). 확인 필요 칸의 승인 차단·추가 미반영 경고는 미채택 제안이다(FR-M3-22·24). 첨부1의 확정 계획·마감 실적 변동은 갭 아닌 오류 의심군이다. 추정→실적 확정 차이는 추정 변경 갭에 포함한다. 자동 갭·Ping·리마인드·반려 메일·감사 기록은 해당 업무의 내부 처리로 연결하며 별도 편의/실행 API를 만들지 않는다.

### 1.5 내부 연동(잠정)

현행 MVP는 TypeScript·React·Vite / Spring Boot·Java 21 / Backend 내부 Java 첨부1 파서다. Python은 AI/Data 합성 샘플·평가 스크립트에 사용하며 별도 FastAPI 파서 서비스를 운영 전제로 두지 않는다. DB·S3 배포 연결 상태는 infra/docs/runtime-contract.md와 cloud-connections.md를 따른다. 구현 상태와 API 전송 계약은 구분한다.

## 2. 엔드포인트 목록

담당 슬롯은 WBS 역할을 세분화한 **안**이며 배정 확정이 아니다: BE1(4.1~4.3·4.2), BE2(4.7·4.8), BE3(4.9·4.10), Infra(4.11 로그인·권한·보관·메일), AI/Data1(4.14·5.1 평가 및 4.2.5 규칙 협업). 감사 기록은 작업 담당과 Infra 협업. MVP-1 API의 MVP-2 확장은 상세에 표시한다.

| API ID | 메서드 | 경로 | 요약 | FN | FR | 단계 | 권한 | 담당(안) | 결정 상태 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-AUTH-01 | GET | `/auth/google` | Google 로그인 시작 | FN-SY-01 | FR-M8-01 | MVP-1 | 미인증 진입 | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AUTH-02 | GET | `/auth/google/callback` | Google 로그인 결과 처리 | FN-SY-01 | FR-M8-01, FR-M8-03 | MVP-1 | Google 인증 응답 검증 | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AUTH-03 | GET | `/me` | 현재 사용자·역할·담당 조직 | FN-SY-01 | FR-M8-03 | MVP-1 | 인증 사용자 본인 | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AUTH-04 | GET | `/users` | 사용자·배정 목록 | FN-SY-01 | FR-M8-02, FR-M8-03 | MVP-1 | 경영기획 담당자: 전체. | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AUTH-05 | PUT | `/users/{app_user_id}/assignment` | 역할·조직·책임 정·부 지정 | FN-SY-01, FN-SY-04 | FR-M8-02, FR-M8-03, FR-M8-06 | MVP-1 | 경영기획 담당자: 전체, 자기 역할 변경 가능(D-20) | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AUTH-06 | GET | `/organizations` | 허용 조직 목록 | FN-SY-01 | FR-M8-02, FR-M8-03 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AUTH-07 | DELETE | `/users/{app_user_id}` | 역할 미지정 사용자 삭제 | FN-SY-01, FN-SY-04 | FR-M8-08, FR-M8-06 | MVP-1 | 경영기획 담당자만. 역할 미지정이고 참조 기록 없는 사용자만 | BE | 확정(11/25 PM); 전송 계약 초안 |
| API-AUTH-08 | POST | `/auth/logout` | 로그아웃 | FN-SY-01 | FR-M8-01 | MVP-1 | 세션 없이도 호출 가능, CSRF 필수 | BE | 확정(11/30 PM 요청); 전송 계약 초안 |
| API-AUTH-10 | PUT | `/organizations/{organization_id}/primary` | 책임 정 교체(기존 정 해제·부로 내림과 새 정 지정을 한 번에) | FN-SY-01, FN-SY-04 | FR-M8-02, FR-M8-06 | MVP-1 | 경영기획 담당자만 | BE | 확정(12/3 PM, PR #712·#713); 전송 계약 초안 |
| API-UP-01 | GET | `/templates` | 양식 목록·MVP 처리 범위 | FN-UP-01, FN-UP-02 | FR-E1-02 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-UP-02 | GET | `/templates/{template_id}/revisions/{template_revision_id}` | 적용 양식 설정 개정·코드표 조회 | FN-UP-02 | FR-M1-01, FR-M1-05, FR-M1-06, FR-M1-07, FR-M1-13, FR-M2-14, FR-E1-01, FR-E1-04 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-UP-03 | POST | `/uploads` | XLSX 업로드·파싱·새 버전 적재 | FN-UP-01, FN-UP-04, FN-UP-05, FN-VE-01, FN-SY-03, FN-SY-04 | FR-M1-05, FR-M1-06, FR-M1-07, FR-M1-08, FR-M1-10, FR-M1-12, FR-M1-13, FR-M2-01, FR-M2-02, FR-M2-03, FR-M2-04, FR-M3-20, FR-M8-05, FR-M8-06, FR-E1-01, FR-E1-02, FR-E1-04 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-UP-04 | GET | `/versions/{document_version_id}/recognition` | 처리 상태·인식률·확인 필요 목록 | FN-UP-04, FN-UP-05, FN-RV-04 | FR-M1-09, FR-M1-10, FR-M1-11, FR-M1-12, FR-M2-13, FR-M2-18, FR-M5-05 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-UP-05 | GET | `/parse-runs/{parse_run_id}/grid` | 원본형 격자 데이터 페이지 | FN-UP-06 | FR-M5-01, FR-M5-02, FR-M5-03, FR-M5-05 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-UP-06 | GET | `/cells/{cell_value_id}` | 셀 해석·원천 추적 | FN-UP-06, FN-SY-03 | FR-M5-01, FR-M5-03, FR-M8-05 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-VE-01 | GET | `/ledgers` | 허용 원장 선택 목록 | FN-VE-01, FN-UP-01 | FR-M2-02, FR-M2-17 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-VE-02 | GET | `/ledgers/{ledger_id}/lineage` | 이전 버전순 계보·비교 기준·반영본 | FN-VE-01, FN-RV-04 | FR-M2-03, FR-M2-04, FR-M2-05, FR-M2-17, FR-M3-20 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-VE-03 | GET | `/ledgers/{ledger_id}/approvals` | 원장 승인 버전 목록 | FN-VE-02 | FR-M2-06 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-VE-04 | GET | `/ledgers/{ledger_id}/baseline` | 최신 또는 지정 승인본 조회 | FN-VE-02 | FR-M2-06 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-VE-05 | GET | `/version-comparisons` | 임의 두 버전 일반 비교 | FN-VE-03 | FR-M2-15, FR-M2-17 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-01 | GET | `/versions/{document_version_id}/gaps` | 두 종류 갭·계획/고정 비교 기준 | FN-GP-01 | FR-M2-07, FR-M2-08, FR-M2-09, FR-M2-12, FR-M2-13, FR-M2-14, FR-M2-18 | MVP-2 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-02 | GET | `/gap-policies` | 현재·차기 회차 기준 조회 | FN-GP-02 | FR-M2-10, FR-M2-11 | MVP-2 | 경영기획 담당자: 전체. | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-03 | POST | `/gap-policies` | 새 기준 개정 저장·다음 회차부터 적용 | FN-GP-02, FN-SY-04 | FR-M2-10, FR-M2-11, FR-M3-04, FR-M8-06 | MVP-2 | 경영기획 담당자: 전체. | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-04 | GET | `/gap-analysis` | 조직·계정·월 갭 모아 보기(비교 기준 5종 선택) | FN-GP-03 | FR-M2-16 | MVP-2 | 경영기획 담당자: 전체. | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-05 | GET | `/cells/{cell_value_id}/contributions` | 요약 셀의 기여 세부 출처 | FN-GP-03 | FR-M2-16, FR-M5-02 | MVP-2 | 경영기획 담당자: 전체. | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-06 | GET | `/gap-analysis/reasons` | 소명·소명 정리본 모아 보기 | FN-GP-03 | FR-M2-16 | MVP-2 | 경영기획 담당자: 전체. | BE1(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-GP-07 | GET | `/annual-insights` | 경영기획 연간 인사이트 조회(반복 원인·차년도 계획 제안·기준선) | — | FR-E4-01 | 확장(E4) | 경영기획 담당자: 전체. | AI/Data·BE | 확정(12/2 PM, D-22) |
| API-GP-08 | GET | `/explanation-audits` | 경영기획 소명 검증(R′) 조회(갭 대비 소명 설명 정도·결함·후속 질문) | — | FR-M6-14 | 고도화 | 경영기획 담당자: 전체. | AI/Data·BE | 초안(12/2 AI/Data 분석 B 요청, CELL-227) |
| API-GP-09 | GET | `/monthly-causes` | 경영기획 변동 원인 조회(원인 → 조직 → 계정, 소명 없음 포함) | — | FR-M6-13 | 고도화 | 경영기획 담당자: 전체. | AI/Data·BE | 초안(12/2 AI/Data 분석 B 요청, CELL-227) |
| API-RS-01 | GET | `/versions/{document_version_id}/reasons` | 소명·연결 셀·자동 요약 조회 | FN-RS-01, FN-RV-01 | FR-M3-05, FR-M3-06, FR-M3-08, FR-M3-10 | MVP-2 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RS-02 | POST | `/versions/{document_version_id}/reasons` | 선택 셀 묶음 소명 저장 | FN-RS-01, FN-SY-04 | FR-M3-05, FR-M3-06, FR-M3-07, FR-M3-08, FR-M8-06 | MVP-2 | 해당 제출 조직 담당자. 소명 전 또는 기준 초과 갭이 있는 해당 회차 제출 대상의 최신 반려본에서 새 소명 작성 가능. 경영기획이 올린 파일에도 같은 권한을 적용한다(D-20). | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RS-03 | POST | `/reasons/{gap_reason_id}/revisions` | 조직 소명 새 개정 저장 | FN-RS-01, FN-SY-04 | FR-M3-05, FR-M3-06, FR-M3-07, FR-M3-08, FR-M3-16, FR-M8-06 | MVP-2 | 해당 제출 조직 담당자. 소명 전 또는 기준 초과 갭이 있는 해당 회차 제출 대상의 최신 반려본에서 기존 소명 수정 가능 | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RS-04 | POST | `/versions/{document_version_id}/review-requests` | 소명 제출·검토 요청 | FN-RS-02, FN-SY-04 | FR-M3-03, FR-M3-17, FR-M3-18, FR-M3-19, FR-M3-20, FR-M8-06, FR-E5-01 | MVP-2 | 해당 제출 조직 담당자 | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RV-01 | POST | `/reasons/{gap_reason_id}/planning-revisions` | 소명 정리본 분리 저장 | FN-RV-01, FN-SY-04 | FR-M3-10, FR-M3-11, FR-M3-16, FR-M8-06 | MVP-2 | 경영기획 담당자. 본인 업로드 소명 정리는 MVP 미지원(D-20) | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RV-02 | POST | `/versions/{document_version_id}/approvals` | 파일 전체 승인 = 기준 버전 지정 | FN-RV-02, FN-VE-02, FN-SY-04 | FR-M3-12, FR-M3-23, FR-M4-01, FR-M8-06 | MVP-1 | 경영기획 담당자: 전체. 자기가 올린 파일은 승인 불가(11/9, `SELF_REVIEW_FORBIDDEN`) | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RV-03 | POST | `/versions/{document_version_id}/rejections` | 사유 필수 파일 반려 | FN-RV-03, FN-NT-01, FN-SY-04 | FR-M1-15, FR-M2-05, FR-M3-12, FR-M3-13, FR-M3-14, FR-M3-16, FR-M8-04, FR-M8-06 | MVP-2 | 경영기획 담당자: 전체. 자기가 올린 파일은 반려 불가(11/9, `SELF_REVIEW_FORBIDDEN`) | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-RV-04 | POST | `/versions/{document_version_id}/revocations` | 승인 철회·승인 직전 상태 복귀 | FN-RV-05, FN-SY-04 | FR-M3-15, FR-M3-16, FR-M8-06 | MVP-2 | 경영기획 담당자: 전체. | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-NT-01 | POST | `/pings` | 책임 정·부 수동 Ping 요청 | FN-NT-01 | FR-M3-01, FR-M3-02, FR-M3-04, FR-M8-04 | MVP-2 | 경영기획 담당자: 전체(직접 올린 파일 포함) | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-NT-02 | GET | `/ping-settings` | Ping 수신자·리마인드·이력 조회 | FN-NT-01, FN-NT-02, FN-SY-04 | FR-M3-03, FR-M3-04 | MVP-2 | 경영기획 담당자: 전체. | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-NT-03 | PUT | `/ping-settings` | Ping 수신·리마인드 설정 저장 | FN-NT-01, FN-NT-02, FN-SY-04 | FR-M3-03, FR-M3-04, FR-M8-06 | MVP-2 | 경영기획 담당자: 전체. | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-NT-04 | GET | `/notifications/outbox` | 보낼 알림 가져가기(AX 알림 중계기) | FN-NT-01, FN-NT-02 | FR-M8-04 | 고도화 | 알림 전용 서비스 키만 | BE2 | 11/26 PM 결정; 전송 계약 초안 |
| API-NT-05 | POST | `/notifications/{notification_id}/delivery` | 보낸 결과 기록(AX 알림 중계기) | FN-NT-01, FN-NT-02 | FR-M8-04 | 고도화 | 알림 전용 서비스 키만 | BE2 | 11/26 PM 결정; 전송 계약 초안 |
| API-NT-06 | GET | `/notifications/inbox` | 받은 알림 조회 | FN-NT-01·02 | FR-M8-04 | MVP-2 | 로그인 사용자: 본인 수신분 | BE·FE | 12/1 PM 결정, 부록 7.9 |
| API-NT-07 | POST | `/notifications/inbox/read` | 조직 방 읽음 처리 | FN-NT-01·02 | FR-M8-04 | MVP-2 | 로그인 사용자: 본인 수신분 | BE·FE | 12/1 PM 결정, 부록 7.9 |
| API-AG-01 | GET | `/aggregates` | 현재 승인 구성·조정 전후 전사 집계 | FN-AG-01, FN-AG-02 | FR-M3-23, FR-M4-01, FR-M4-02, FR-M4-04 | MVP-2 | 경영기획 담당자: 전체. | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-02 | GET | `/adjustments` | 월별 Contingency 개정·변경 이력 | FN-AG-02 | FR-M4-02, FR-M4-04 | MVP-2 | 경영기획 담당자: 전체. 조직 담당자는 Contingency를 입력하지 않음(11/9) | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-03 | POST | `/cycles/{collection_cycle_id}/adjustments` | 월별 Contingency 새 개정 저장 | FN-AG-02, FN-SY-04 | FR-M4-02, FR-M4-04, FR-M8-06 | MVP-2 | 경영기획 담당자만 입력(11/9 확정, 승인 절차 없음) | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-04 | GET | `/scenarios` | 저장 시나리오 목록 | FN-AG-03 | FR-M4-03 | MVP-2 | 경영기획 담당자: 전체. | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-05 | POST | `/scenarios` | 현재 상태 스냅샷으로 시나리오 저장 | FN-AG-03, FN-SY-04 | FR-M4-03, FR-M4-04, FR-M8-06 | MVP-2 | 경영기획 담당자: 전체. | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-06 | GET | `/scenarios/{scenario_id}` | 저장 구성·승인분·조정분 재현 | FN-AG-03 | FR-M4-04 | MVP-2 | 경영기획 담당자: 전체. | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-07 | GET | `/scenario-comparisons` | 두 시나리오의 승인분·조정분 비교 | FN-AG-03 | FR-M4-03, FR-M4-04 | MVP-2 | 경영기획 담당자: 전체. | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-08 | POST | `/exports` | 승인 숫자 원래 양식 .xlsx 내려받기(Contingency 미포함) | FN-AG-04 | FR-M4-05 | MVP-2 | 경영기획 담당자: 전체. | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-AG-09 | GET | `/consolidated-aggregates` | 연결 합산 조회(별도+자회사, 내부거래 소거 전) | FN-AG-05 | FR-M4-07 | MVP-2 | 경영기획 담당자: 전체 | BE3(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-SY-01 | GET | `/cycles` | 회차 선택 목록 | FN-SY-02 | FR-M2-17, FR-M3-17, FR-M5-04 | MVP-2 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-SY-02 | GET | `/submissions` | 제출 대상·소명 요청·반영본·알림 현황 | FN-SY-02, FN-RS-02, FN-NT-01, FN-NT-02 | FR-M2-17, FR-M3-03, FR-M3-13, FR-M3-17, FR-M3-20, FR-M5-04, FR-E5-01 | MVP-2 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-SY-03 | GET | `/versions/{document_version_id}/source` | 권한 내 원본 파일 열람 | FN-SY-03 | FR-M8-05 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | Infra(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-SY-05 | POST | `/cycles/{collection_cycle_id}/close` | 회차 마감(마감 회차 쓰기 차단) | - | - | 고도화 | 경영기획 사람 로그인만. 서비스 키 403 | BE | 11/27 PM 승인(PingPong 계약 B). 부록 7.8 |
| API-SY-06 | POST | `/cycles/{collection_cycle_id}/reopen` | 회차 재개 | - | - | 고도화 | 같음 | BE | 11/27 PM 승인(PingPong 계약 B). 부록 7.8 |
| API-SY-07 | POST | `/planning-years` | 계획연도 개설(원장·미개시 회차·제출 대상) | FN-VE-01, FN-SY-04 | FR-M2-02 | 고도화 | 경영기획 사람 로그인만. 서비스 키 403 | BE | 제출 현황(UI-09). 12/3 PM(위임) 결정, Infra 제안. 부록 7.8 |
| API-SY-04 | GET | `/versions/{document_version_id}/review-history` | 버전 판단 이력·당시 소명 참조 | FN-SY-04 | FR-M3-16, FR-M8-06 | MVP-1 | 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20). | BE2(안) | 확정·일부 미결(기능); 전송 계약 초안 |
| API-QA-01 | GET | `/validation-results` | 인식률과 평가 지표 조회 | FN-QA-02 | FR-M7-04, FR-M7-05, FR-M7-06 | MVP-1 (MLflow 기록은 MVP 통합 이후) | 경영기획만 열람(D-20, CELL-139). 로그인한 조직 담당자와 미지정 계정은 403(FORBIDDEN)으로 응답한다 | AI/Data 결과 관리 · BE 조회 | MVP 파일 조회·열람 범위 확정 |
| API-AX-01 | POST | `/agent-proposals` | Agent 제안 생성 | - | FR-M6-05 | 고도화 | 서비스 대리 인증 | BE2 | CELL-200 시제품 |
| API-AX-02 | GET | `/agent-proposals` | 내 Agent 제안 목록 | - | FR-M6-05 | 고도화 | 사람 로그인 또는 서비스 대리 조회 | BE2 | CELL-200 시제품 |
| API-AX-03 | GET | `/agent-proposals/{agent_proposal_id}` | Agent 제안 한 건 | - | FR-M6-05 | 고도화 | 확정 권한자 | BE2 | CELL-200, 부록 7.6·7.8 |
| API-AX-04 | POST | `/agent-proposals/{agent_proposal_id}/confirm` | Agent 제안 확정 | - | FR-M6-05 | 고도화 | 사람 로그인, 확정 권한자 | BE2 | CELL-200, 부록 7.6·7.8 |
| API-AX-05 | POST | `/agent-proposals/{agent_proposal_id}/discard` | Agent 제안 버리기 | - | FR-M6-05 | 고도화 | 사람 로그인, 확정 권한자 | BE2 | CELL-200, 부록 7.6·7.8 |
| API-AX-06 | GET | `/agent-proposals/events` | Agent 제안 확정 이벤트 | - | FR-M6-05 | 고도화 | 알림 전용이 아닌 서비스 키만 | BE2 | CELL-200, #407·408 |
| API-AX-15 | GET | `/search-documents/pending` | 적재할 소명 검색 문서 | FN-AI-02 | FR-M6-03 | 고도화 | 실행 전용 서비스 키만(사용자 대리 없음) | BE | 12/4 구현, 부록 7.11 |
| API-AX-16 | PUT | `/search-documents` | 소명 검색 문서 임베딩 저장 | FN-AI-02 | FR-M6-03 | 고도화 | 실행 전용 서비스 키만(사용자 대리 없음) | BE | 12/4 구현, 부록 7.11 |
| API-AX-17 | POST | `/search-documents/search` | 비슷한 소명 검색(읽기 전용) | FN-AI-02 | FR-M6-03 | 고도화 | 경영기획(사람 로그인 또는 서비스 대리) | BE | 12/4 구현, 부록 7.11 |

## 3. 엔드포인트 상세

공통 오류는 1.3 전부를 참조한다. 각 상세는 조회 리소스 존재·권한·입력 타입을 반드시 검증한다. 오류 코드의 적용 조건은 해당 동작에 한한다.

### API-AUTH-01 Google 로그인 시작

- 목적: Google 로그인 시작
- FN·FR: FN-SY-01 / FR-M8-01
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 미인증 진입
- 경로: `GET /api/v1/auth/google`
- 담당(안): Infra(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-01

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `return_to` | query | string | 아니오 | 로그인 후 복귀할 같은 출처 상대 경로(경로·쿼리·해시). 단일 `/`로 시작해야 하며 `//`·스킴·authority·백슬래시·제어문자·잘못된 URI/인코딩 우회는 `/`로 대체 · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 302. `Location`에 로그인 이동 경로. JSON data 없음. OAuth code·state·토큰 예시는 기록하지 않는다.

상태 변화: 선택 쿼리 `return_to`가 있으면 같은 출처 상대 경로만 검증해 세션에 보관하고(유효하지 않거나 생략하면 `/`), `return_to`가 전달되면 기존 모바일 로그인 세션 표시를 해제한다. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "DECISION_REQUIRED",
    "message": "미결 정책 확인 필요"
  },
  "meta": {}
}
```

OAuth state와 반환 경로를 검증한다(CELL-133·217, PR #500).

### API-AUTH-02 Google 로그인 결과 처리

- 목적: Google 로그인 결과 처리
- FN·FR: FN-SY-01 / FR-M8-01, FR-M8-03
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: Google 인증 응답 검증
- 경로: `GET /api/v1/auth/google/callback`
- 담당(안): Infra(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-01

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `code` | query | string | 예 | Google 인증 코드; 로그/응답에 복제 금지 · 파생·전송 전용(저장 컬럼 없음) |
| `state` | query | string | 예 | 로그인 시작 요청과 결합한 CSRF 검증값 · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 302. 웹 로그인 성공 시 `Location`은 세션에 보관된 검증 상대 경로(없거나 `/`이면 기본 `/`), 실패 시 `/?login=failed`(복귀 경로가 `/`가 아니면 `&return_to=<URL인코딩 경로>` 포함)다. 모바일 로그인(API-AUTH-09)은 기존 `cellsure://auth` 딥링크를 유지한다. JSON data 없음. OAuth code·state·토큰 예시는 기록하지 않는다.

상태 변화: Google 검증 후 app_users 식별·최초 계정 기록, 서버 세션 생성. 신규 계정은 UNASSIGNED이며 최초 로그인에서 운영 설정 목록과 일치하는 Google 확인 이메일에만 PLANNER를 부여해 감사 기록을 남긴다(CELL-133). 세션에 보관된 웹 복귀 경로(`return_to`)는 콜백 처리 시 한 번 소비하고 제거한다(PR #500).

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "DECISION_REQUIRED",
    "message": "미결 정책 확인 필요"
  },
  "meta": {}
}
```

미지정 계정은 현재 사용자(/me)를 조회할 수 있으며 업무 API 접근은 제한된다. 운영 초기 역할 부여는 CELL-148·149에서 검증한다. 운영 인증 한도는 TBD(D-25)다.

### API-AUTH-03 현재 사용자·역할·담당 조직

- 목적: 현재 사용자·역할·담당 조직
- FN·FR: FN-SY-01 / FR-M8-03
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 인증 사용자 본인
- 경로: `GET /api/v1/me`
- 담당(안): Infra(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-01

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | - | - |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `user` | User | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `memberships` | array<Membership> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `organizations` | array<Organization> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "user": {
      "app_user_id": "1",
      "app_user_email": "TBD(D-04)",
      "app_user_display_name": "TBD(D-04)",
      "app_user_role": "TBD(D-04)",
      "app_user_active": true,
      "app_user_created_at": "2026-11-08T09:00:00+09:00",
      "app_user_updated_at": "2026-11-08T09:00:00+09:00",
      "app_user_row_version": 1
    },
    "memberships": [],
    "organizations": []
  },
  "error": null,
  "meta": {}
}
```

미결: 도메인 추가 미결 없음. 공통 인증·권한·전송 코드·보호 방식의 미결은 1장·6장을 따른다.

### API-AUTH-04 사용자·배정 목록

- 목적: 사용자·배정 목록
- FN·FR: FN-SY-01 / FR-M8-02, FR-M8-03
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/users`
- 담당(안): Infra(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-02

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Identity | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 표시명·이메일 마스킹 TBD(Q-I3).

### API-AUTH-05 역할·조직·책임 정·부 지정

- 목적: 역할·조직·책임 정·부 지정
- FN·FR: FN-SY-01, FN-SY-04 / FR-M8-02, FR-M8-03, FR-M8-06
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 경영기획은 모든 사용자의 배정을 변경할 수 있으며 자기 역할 변경도 허용한다. 서버는 자기 변경을 포함한 모든 역할·조직·책임 정·부 배정 변경에 최소 인원 검사를 적용한다(D-20).
- 경로: `PUT /api/v1/users/{app_user_id}/assignment`
- 담당(안): Infra(안). 최소 인원 검사는 BE의 `UserAssignmentService`가 구현한다.
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-02

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · app_users.app_user_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_role` | string | 예 | 역할은 조직 담당자·경영기획 담당자 두 종류만 확정. 전송 코드 TBD(D-20). | app_users.app_user_role |
| `app_user_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | app_users.app_user_row_version |
| `memberships` | array<RoleAssignment> | 예 | 담당 조직 추가·해제. 기존 배정은 row_version 필수; 해제는 active=false. 누락 항목 암묵 삭제 없음 | 파생 조회; 하위 스키마 ERD 대응 참조 |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `user` | User | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `memberships` | array<Membership> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `organizations` | array<Organization> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: app_users 역할 갱신, organization_members 배정 추가·활성 해제 및 row_version 검사. audit_events 추가. 입력 없는 조직을 암묵 삭제하지 않음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

서버는 요청 적용 전후의 조직별 활성 책임 정(`PRIMARY`)·부(`BACKUP`) 인원과 전체 활성 경영기획 인원을 각각 비교한다. 아래 중 하나에 해당하면 409 `CONFLICT`로 전체 요청을 거부하며 변경사항을 저장하지 않는다.

- 어느 조직이든 활성 정 또는 부가 감소해 0명이 된다. 조직 담당자의 역할 전환, 담당 해제, 정↔부 전환에도 적용한다.
- 활성 경영기획이 감소해 2명 미만이 된다.

이미 인원이 부족한 경우 해당 인원을 유지하거나 늘리는 변경은 이 검사에서 허용한다. `error.message`에 어느 조직의 정 또는 부가 비는지, 또는 변경 후 활성 경영기획 인원수를 담는다.

중복 지정 차단(12/3 PM, PR #712). 같은 조직의 활성 책임 정·부는 각각 1명, 조직 담당자 한 명의 활성 담당 조직은 1곳이다. 신규 배정·재활성화·조직 이동·역할 변경에 모두 적용하며, 어기면 409 `CONFLICT`이고 배정·감사 기록을 함께 되돌린다. 같은 자리에 동시에 저장하면 하나만 성공한다. 경영기획 역할의 배정은 정·부 자리로 세지 않는다. 대상자가 새로 만든 중복만 막으므로 다른 사용자 사이의 기존 중복은 관련 없는 저장을 막지 않는다. 정이 있는 조직의 정을 바꿀 때는 API-AUTH-10을 쓴다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "user": {
      "app_user_id": "1",
      "app_user_email": "TBD(D-04)",
      "app_user_display_name": "TBD(D-04)",
      "app_user_role": "TBD(D-04)",
      "app_user_active": true,
      "app_user_created_at": "2026-11-08T09:00:00+09:00",
      "app_user_updated_at": "2026-11-08T09:00:00+09:00",
      "app_user_row_version": 1
    },
    "memberships": [],
    "organizations": []
  },
  "error": null,
  "meta": {}
}
```

최초 경영기획 지정은 CELL-133을 따른다. 책임 정·부 전송값은 PRIMARY·BACKUP이고, 조직 단위는 TBD(C-08), 실제 인원은 TBD(Q-C3)다.

### API-AUTH-10 책임 정 교체

- 목적: 조직의 활성 책임 정을 비우지 않고 바꾼다. 기존 정 해제(또는 부로 내림)와 새 정 지정을 한 트랜잭션으로 처리한다
- FN·FR: FN-SY-01, FN-SY-04 / FR-M8-02, FR-M8-06
- 단계: MVP-1
- 권한·열람 범위: 경영기획 담당자만
- 경로: `PUT /api/v1/organizations/{organization_id}/primary`
- 담당(안): BE(`UserAssignmentService.replacePrimary`)
- 결정 상태: 확정(12/3 PM·FE 합의, PR #712·#713) / 전송 계약 초안
- UI: UI-02

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `organization_id` | path | string | 예 | 정을 바꿀 조직 · organizations.organization_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_id` | string | 예 | 새 정. 활성 사용자여야 하며 역할은 조직 담당자가 된다 | app_users.app_user_id |
| `app_user_row_version` | integer | 예 | 새 정 사용자의 row_version | app_users.app_user_row_version |
| `current_primary_app_user_id` | string | 조건 | 화면이 본 기존 정. 활성 정이 없는 조직이면 생략 | organization_members.app_user_id |
| `current_primary_organization_member_row_version` | integer | 조건 | 기존 정 배정의 row_version | organization_members.organization_member_row_version |
| `current_primary_after` | string | 조건 | 기존 정 처리. `RELEASE`(배정 비활성, 이력 유지) 또는 `BACKUP`(같은 조직의 부로 내림) | organization_members.organization_member_responsibility·active |

`current_primary_*` 세 값은 함께 보내거나 함께 생략한다.

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `primary` | Identity | 예 | 새 정의 배정 후 상태(새 row_version 포함) | 공통 스키마의 ERD 대응 참조 |
| `previous_primary` | Identity \| null | 예 | 기존 정의 배정 후 상태. 기존 정이 없었으면 null | 공통 스키마의 ERD 대응 참조 |

상태 변화: 기존 정의 organization_members 행을 비활성(RELEASE) 또는 BACKUP으로 바꾸고, 새 정의 배정 행을 재사용하거나 새로 만든다. 새 정의 app_users 역할은 조직 담당자가 된다. 두 사람 각각 audit_events를 남긴다. 저장 뒤 두 사람 모두 API-AUTH-05의 중복 지정 규칙을 다시 확인한다. 경영기획 행 → 사용자(id 순) → 조직(id 순)으로 잠근다.

에러:

- 400 `INVALID_REQUEST`: 필수값 누락, `current_primary_*` 일부만 보냄, 새 정 = 기존 정
- 404 `NOT_FOUND`: 없는 조직·사용자
- 409 `CONFLICT`(아무것도 저장하지 않음): 지금 활성 정이 `current_primary_app_user_id`와 다르거나 row_version이 다름, 활성 정이 있는데 `current_primary_*`를 생략함(덮어쓰기 불가), 새 정이 다른 조직의 활성 담당자, `BACKUP`으로 내릴 때 부 자리를 제삼자가 맡음(현재 부를 정으로 올리는 맞바꿈은 허용), 조직에 활성 정이 이미 여러 명(기존 중복을 먼저 정리), 새 정이 비활성, 경영기획을 조직 담당자로 바꿔 활성 경영기획이 2명 미만이 됨

정이 0명이 되는 단독 해제는 API-AUTH-05에서 계속 막는다. 부는 비워 둘 수 있다.

### API-AUTH-07 역할 미지정 사용자 삭제

- 목적: 팀원이 아닌 Google 계정처럼 역할을 지정하지 않을 사용자를 목록에서 지운다(11/25 PM 결정)
- FN·FR: FN-SY-01, FN-SY-04 / FR-M8-08, FR-M8-06
- 단계: MVP-1
- 권한·열람 범위: 경영기획 담당자만
- 경로: `DELETE /api/v1/users/{app_user_id}`
- 담당(안): BE
- 결정 상태: 확정(11/25 PM) / 전송 계약 초안
- UI: UI-02

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_id` | path | string | 예 | 삭제할 사용자 식별자 · app_users.app_user_id |

요청 본문: 없음.

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_id` | string | 예 | 삭제한 사용자 식별자 | app_users.app_user_id |

상태 변화: app_users 행을 지우고 audit_events에 삭제 기록(행위자·대상 ID)을 추가한다. 이메일·표시명은 감사 기록에 남기지 않는다. 같은 Google 계정이 다시 로그인하면 역할 미지정 사용자가 새로 만들어진다(로그인 자체를 막지 않는다). 삭제된 사용자의 기존 세션은 다음 요청부터 UNAUTHENTICATED다.

에러: 401 UNAUTHENTICATED, 403 FORBIDDEN(경영기획 아님), 404 NOT_FOUND, 409 CONFLICT, 500 INTERNAL_ERROR. 아래 중 하나면 409 `CONFLICT`로 거부하고 지우지 않는다. `error.message`에 이유를 담는다.

- 대상의 역할이 UNASSIGNED가 아니다.
- 담당 배정(비활성 포함)·업로드·소명·판단·감사 행위자 등 다른 행이 대상 사용자를 외래 키로 참조한다. 감사 기록의 `audit_event_target_key`에만 대상 ID가 남은 경우에는 삭제할 수 있다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": { "app_user_id": "5" },
  "error": null,
  "meta": {}
}
```

### API-AUTH-08 로그아웃

- 목적: 현재 서버 세션을 끊는다(11/30 PM 요청)
- FN·FR: FN-SY-01 / FR-M8-01
- 단계: MVP-1
- 권한·열람 범위: 세션 없이도 호출 가능. CSRF 토큰(`X-XSRF-TOKEN`) 필수
- 경로: `POST /api/v1/auth/logout`
- 담당(안): BE
- 결정 상태: 확정(11/30 PM 요청) / 전송 계약 초안
- UI: UI-01(상단 사용자 메뉴와 역할 지정 대기 화면)

요청 헤더 `X-XSRF-TOKEN`에 `XSRF-TOKEN` 쿠키 값을 보낸다.
요청 본문: 없음.

응답은 HTTP 200이고 공통 envelope의 `data`는 `null`이다. 세션 쿠키 `JSESSIONID`를 지우는 `Set-Cookie`(`Max-Age=0`)가 함께 온다. FE는 현재 주소에서 세션을 다시 조회하고, 401이면 UI-01 로그인 화면을 표시한다.

상태 변화는 서버 세션 무효화다. 유효한 CSRF 토큰으로 요청하면 세션이 없는 상태에서도 200을 반환한다.

에러: 403 FORBIDDEN(CSRF 토큰 없음·불일치, 세션 유지), 500 INTERNAL_ERROR. `GET`은 받지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": null,
  "error": null,
  "meta": {}
}
```

### API-AUTH-06 허용 조직 목록

- 목적: 허용 조직 목록
- FN·FR: FN-SY-01 / FR-M8-02, FR-M8-03
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/organizations`
- 담당(안): Infra(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-02, UI-03, UI-05, UI-09, UI-15

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Organization | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 도메인 추가 미결 없음. 공통 인증·권한·전송 코드·보호 방식의 미결은 1장·6장을 따른다.

### API-UP-01 양식 목록·MVP 처리 범위

- 목적: 양식 목록·MVP 처리 범위
- FN·FR: FN-UP-01, FN-UP-02 / FR-E1-02
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/templates`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-03, UI-04

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | - | - |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Template | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 도메인 추가 미결 없음. 공통 인증·권한·전송 코드·보호 방식의 미결은 1장·6장을 따른다.

### API-UP-02 적용 양식 설정 개정·코드표 조회

- 목적: 적용 양식 설정 개정·코드표 조회
- FN·FR: FN-UP-02 / FR-M1-01, FR-M1-05, FR-M1-06, FR-M1-07, FR-M1-13, FR-M2-14, FR-E1-01, FR-E1-04
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/templates/{template_id}/revisions/{template_revision_id}`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-04

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `template_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · templates.template_id |
| `template_revision_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · template_revisions.template_revision_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `template` | Template | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `revision` | TemplateRevision | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `reference_codes` | array<ReferenceCode> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "template": {
      "template_id": "1",
      "template_key": "TBD(D-04)",
      "template_name": "TBD(D-04)",
      "template_subject_kind": "TBD(D-04)",
      "template_active": true,
      "template_workflow_scope": "TBD(D-04)",
      "template_updated_at": "2026-11-08T09:00:00+09:00",
      "template_row_version": 1
    },
    "revision": {
      "template_revision_id": "1",
      "template_id": "1",
      "template_revision_revision_no": 1,
      "template_revision_mapping_rules": {},
      "template_revision_status": "TBD(D-04)",
      "confirmed_by_app_user_id": null,
      "template_revision_confirmed_at": null,
      "template_revision_gap_error_rules": {},
      "created_by_app_user_id": "1",
      "template_revision_created_at": "2026-11-08T09:00:00+09:00"
    },
    "reference_codes": []
  },
  "error": null,
  "meta": {}
}
```

양식 설정 개정과 코드표의 읽기 전용 조회다. 캠퍼스의 첨부1·2·3 확정 양식 개정은 첫 경영기획 로그인 뒤 별도 등록 SQL로 준비한다(CELL-137·142·149). 작성·수정 화면과 API는 MVP 미지원(D-20)이다. 경계 월 충돌은 12/3 PM 확정: 월별 회신은 회차 월과 같아야 한다(D-18).

### API-UP-03 XLSX 업로드·파싱·새 버전 적재

- 목적: XLSX 업로드·파싱·새 버전 적재
- FN·FR: FN-UP-01, FN-UP-04, FN-UP-05, FN-VE-01, FN-SY-03, FN-SY-04 / FR-M1-05, FR-M1-06, FR-M1-07, FR-M1-08, FR-M1-10, FR-M1-12, FR-M1-13, FR-M2-01, FR-M2-02, FR-M2-03, FR-M2-04, FR-M3-20, FR-M8-05, FR-M8-06, FR-E1-01, FR-E1-02, FR-E1-04
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `POST /api/v1/uploads`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-03

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | - | - |

요청 본문 (`multipart/form-data`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `file` | string | 예 | 현재 `.xlsx`를 받으며 손상 여부를 검사한다. 운영 허용 크기·암호 파일은 TBD(D-24), 원본 확보·.xlsb 변환은 TBD(Q-C5·Q-I1)다. | file_assets; S3 원본 |
| `ledger_id` | string | 예 | 선택 원장. 첨부1·2·3의 업로드·열람에 동일한 원장 접근 범위를 적용한다(D-20) · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.ledger_id |
| `template_id` | string | 예 | 선택 양식. 원장의 template_id와 같아야 함. 수동/자동 판별 TBD(C-06) · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.template_id |
| `document_version_upload_comment` | string | 아니오 | 파일 전체 생성 사유 | document_versions.document_version_upload_comment |
| `document_version_actual_through_month` | integer | 아니오 | 첨부1 제출 지정 경계 월; 생략 시 머리글에서 읽음. 12/4부터 화면은 보내지 않는다(FR-M1-07, QA #14). 받으면 월별 회신은 회차 월과 같아야 하며 다르면 422(D-18, 12/3) | document_versions.document_version_actual_through_month |
| `cycle_target_id` | string | 아니오 | 첨부1 기준선용 파일은 생략하고, 기준선 승인 후 월별 회신에는 같은 원장·계획 연도의 열린 회차 제출 대상을 지정한다. 첨부2·3은 지정한 경우에 원장·계획 연도·열린 회차를 확인한다. 제출 대상이 0건이거나 복수일 때의 처리는 TBD(D-14) · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.cycle_target_id |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `parse_run` | ParseRun | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

첨부1 원장의 첫 파일은 회차 없이 올려 승인하고 고정 계획 기준선으로 둔다. 기준선 승인 전 월별 회신과 승인 후 회차 없는 업로드는 400 INVALID_REQUEST다. 월별 회신은 같은 원장·계획 연도의 열린 회차 제출 대상을 지정한다. 대상이 없거나 원장·연도가 다르면 400 INVALID_REQUEST다. 마감 회차는 409 CONFLICT이며 error.details[0].reason은 CYCLE_CLOSED다. 미개시 회차는 409 CONFLICT이며 reason은 CYCLE_NOT_OPENED다(12/3). 마감일이 지난 열린 회차에는 지연 제출할 수 있다. 첨부2·3은 기준선 없이 제출 대상 지정 시 원장·연도·열린 회차를 확인한다(CELL-138).

워크플로 가드레일(12/3 PM). 첨부1 월별 회신(`cycle_target_id` 지정)에 아래를 적용한다. 회차 없는 기준선 업로드와 첨부2·3에는 적용하지 않는다.

- 회차 월 = 파일 실적 경계 월(D-18): 답안지 머리글에서 읽은 실적 마지막 월과 지정한 `document_version_actual_through_month`가 모두 회차 월(연·월)과 같아야 한다. 다르거나 머리글을 읽지 못하면 원본 저장·적재 전에 422 `UPLOAD_BLOCKED`(`error.details[].issue_type`은 `BOUNDARY_MISMATCH` 또는 `BOUNDARY_UNKNOWN`, `sheet`는 답안지 시트)다(PR #721).
- 확정값 보호(D-15, FR-M2-18): 현재 반영 승인본과 비교해 확정 계획은 모든 달, 마감 실적(전년 실적 포함)은 회차 월보다 앞선 달의 값이 다르거나 추정으로 바뀌면 422 `UPLOAD_BLOCKED`(`CONFIRMED_VALUE_CHANGED`, 최대 100건)이며 파일·버전을 남기지 않는다(PR #716). 회차 월 이후 달의 변동은 갭 계산 때 확인 필요(`CONFIRMED_VALUE_CHANGED`·`BOUNDARY_MISMATCH`)로 남긴다(PR #714).
- 기승인 보호: 같은 제출 대상에 승인된 버전이 있으면 409 `CONFLICT`("이미 승인된 제출 대상입니다…"). 승인을 철회하면 다시 올릴 수 있고 철회된 버전은 대체된다(PR #717).
- 원장 연도(D-14, 첨부1 모든 업로드·기준선 포함): 고른 원장 연도의 계획 블록이 파일에 있어야 한다. 올해 파일은 내년 계획 블록도 담으므로 올해·내년 원장에 들어갈 수 있고(F9 기준선), 그 밖의 해 원장은 원본 저장 전에 422 `UPLOAD_BLOCKED`(`BOUNDARY_MISMATCH`, 블록 머리글을 읽지 못하면 `BOUNDARY_UNKNOWN`, 시트·칸 없음)다(PR #747·#754).
- 회차 순서(D-14): 같은 계획 연도의 앞선 달 회차가 열려 있고 그 달에서 이 원장의 제출이 승인되지 않았으면 409 `CONFLICT`("앞선 YYYY-MM 회차에서 이 조직 제출이 아직 승인되지 않았습니다. 그 달을 먼저 승인해 주세요.")다. 지난 달을 철회한 조직만 보류되고 다른 조직은 이번 달에 올릴 수 있다(PR #721, #727에서 전원 보류 → 조직별 보류).

상태 변화: 확장자·손상 검사와 파일 해석 후 원본을 보관하고 적재한다. 기본 BE 설정에서 파일과 전체 multipart 요청의 한도는 각각 20 MiB다. BE에서 한도를 초과하면 400 `INVALID_REQUEST`를 반환한다(CELL-148·166). file_assets/S3 원본, document_versions 새 행, parse_runs 생성. 첨부1은 직전 업로드(반려 포함)와 직전 달 마감 회차의 최종 유효 승인 사건을 분리 저장한다. 해당 사건이 없으면 비교 기준은 null이며, 기준은 업로드 이후 불변이다. 기존 검토 대기본(소명 전 포함)은 대체됨으로 검토 대상 제외·이력 보존(원장 행을 잠근 트랜잭션에서 처리, 1.4). audit_events 추가. 정규화 결과를 version_sheets/data_rows/cell_values에 적재, 오류 의심은 parse_issues. 첨부1은 검토 대기 버전으로 등록한다. 회차 없는 연초 기준선은 곧바로 검토 큐에 들어간다. 월별 파일은 갭 비교가 생기기 전까지 갭 계산 전이며, 비교 후 기준 초과 갭 0건은 검토 큐, 1건 이상은 소명 전이다. 첨부2·3은 적재·인식까지이며 업무 사건을 만들지 않음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, UPLOAD_BLOCKED, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

첨부1에서 FN-UP-05의 차단 오류가 발견되면 파일 전체의 적재를 중단하고 HTTP 422를 반환한다. `error.code`는 `UPLOAD_BLOCKED`이며 `error.details[]`에는 위치별 오류가 최대 100건 들어간다. 전체 차단 오류 건수는 `error.message`에 포함한다. 연간 합계 수식 훼손(E14)은 비차단이며, 월별 합계와 다르면 `SUM_MISMATCH` 확인 필요로 표시한다.

HTTP 422 `UPLOAD_BLOCKED` 예시(합성)

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "UPLOAD_BLOCKED",
    "message": "파일 형식 오류 1건으로 받지 않았습니다. 표시된 위치를 고친 뒤 다시 올리세요.",
    "details": [
      {
        "issue_type": "CODE_NOT_FOUND",
        "sheet": "OpEx",
        "cell": "J7",
        "message": "코드표에 없는 예산코드입니다."
      }
    ]
  },
  "meta": {}
}
```

HTTP 201 예시 JSON(합성)

```json
{
  "success": true,
  "data": {
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "parse_run": {
      "parse_run_id": "1",
      "document_version_id": "1",
      "template_revision_id": "1",
      "parse_run_parser_version": "TBD(D-04)",
      "parse_run_status": "SUCCEEDED",
      "parse_run_candidate_cell_count": 1,
      "parse_run_recognized_cell_count": 1,
      "parse_run_started_at": null,
      "parse_run_completed_at": null
    }
  },
  "error": null,
  "meta": {}
}
```

미결: 동시 처리는 원장 단위 잠금(1.4). 중복 파일 TBD(D-24)·승인 순서 TBD(D-12), 크기·실패 처리 TBD(D-24), 제출 대상이 0건이거나 복수일 때의 처리 TBD(D-14), .xlsb 변환 TBD(Q-I1).

### API-UP-04 처리 상태·인식률·확인 필요 목록

- 목적: 처리 상태·인식률·확인 필요 목록
- FN·FR: FN-UP-04, FN-UP-05, FN-RV-04 / FR-M1-09, FR-M1-10, FR-M1-11, FR-M1-12, FR-M2-13, FR-M2-18, FR-M5-05
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/versions/{document_version_id}/recognition`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-03, UI-04, UI-05, UI-10, UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run` | ParseRun | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `template_revision_id` | string | 예 | 사용한 규칙 개정 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.template_revision_id |
| `recognition_rate` | string/null | 예 | BE가 확정한 칸 수를 월별 직접 입력 금액 후보 칸 수로 나눈 비율(FR-M1-09, D-08). 후보 칸이 없으면 null | parse_runs 두 count 파생 |
| `issues` | array<ParseIssue> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "parse_run": {
      "parse_run_id": "1",
      "document_version_id": "1",
      "template_revision_id": "1",
      "parse_run_parser_version": "TBD(D-04)",
      "parse_run_status": "TBD(D-04)",
      "parse_run_candidate_cell_count": 1,
      "parse_run_recognized_cell_count": 1,
      "parse_run_started_at": null,
      "parse_run_completed_at": null
    },
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "template_revision_id": "1",
    "recognition_rate": null,
    "issues": []
  },
  "error": null,
  "meta": {}
}
```

인식률은 FR-M1-09의 후보·확정 칸 수로 계산하며 후보가 없으면 null. 변동 오류(M2-8)는 MVP-2에서 같은 응답에 추가한다. 업무 상태와 기술 처리 상태를 구분한다.

### API-UP-05 원본형 격자 데이터 페이지

- 목적: 원본형 격자 데이터 페이지
- FN·FR: FN-UP-06 / FR-M5-01, FR-M5-02, FR-M5-03, FR-M5-05
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/parse-runs/{parse_run_id}/grid`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-04, UI-06, UI-10, UI-11, UI-12

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · parse_runs.parse_run_id |
| `version_sheet_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · version_sheets.version_sheet_id |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | string | 예 | 원본 열람으로 연결할 버전 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.document_version_id |
| `parse_run_id` | string | 예 | 이 페이지의 고정 실행 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.parse_run_id |
| `sheets` | array<Sheet> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "document_version_id": "1",
    "parse_run_id": "1",
    "sheets": [],
    "rows": [],
    "cells": []
  },
  "error": null,
  "meta": {}
}
```

미결: 라이브러리 서식·수식 표시 및 성능 TBD(D-24); 격자 메타데이터 상세 TBD(D-18). 원본 구조·단위 보존, 수치 쓰기 없음.

### API-UP-06 셀 해석·원천 추적

- 목적: 셀 해석·원천 추적
- FN·FR: FN-UP-06, FN-SY-03 / FR-M5-01, FR-M5-03, FR-M8-05
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/cells/{cell_value_id}`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-04, UI-06, UI-07, UI-10, UI-11, UI-12

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `cell_value_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · cell_values.cell_value_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | string | 예 | 원본 열람으로 연결할 버전 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.document_version_id |
| `parse_run_id` | string | 예 | 이 페이지의 고정 실행 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.parse_run_id |
| `sheets` | array<Sheet> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "document_version_id": "1",
    "parse_run_id": "1",
    "sheets": [],
    "rows": [],
    "cells": []
  },
  "error": null,
  "meta": {}
}
```

미결: 동일 Grid 스키마에서 선택 셀 및 소속 시트·행만 반환. 실제 셀 위치 예시는 미기재.

### API-VE-01 허용 원장 선택 목록

- 목적: 허용 원장 선택 목록
- FN·FR: FN-VE-01, FN-UP-01 / FR-M2-02, FR-M2-17
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/ledgers`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-03, UI-05, UI-06

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `organization_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · organizations.organization_id |
| `template_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · templates.template_id |
| `ledger_planning_year` | query | integer | 아니오 | 경영계획 연도 · ledgers.ledger_planning_year |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Ledger | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

Infra가 캠퍼스 DB를 백업한 뒤 별도 SQL로 조직별 원장을 등록한다(CELL-137·142·149). 이 API는 조회 전용이다. 첨부2·3 계보 공개 범위 TBD(D-20).

### API-VE-02 이전 버전순 계보·비교 기준·반영본

- 목적: 이전 버전순 계보·비교 기준·반영본
- FN·FR: FN-VE-01, FN-RV-04 / FR-M2-03, FR-M2-04, FR-M2-05, FR-M2-17, FR-M3-20
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/ledgers/{ledger_id}/lineage`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-05, UI-07

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · ledgers.ledger_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `versions` | array<Version> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `review_events` | array<ReviewEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `files` | array<FileAsset> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "ledger": {
      "ledger_id": "1",
      "organization_id": "1",
      "template_id": "1",
      "ledger_planning_year": 1,
      "plan_review_event_id": null,
      "current_review_event_id": null,
      "ledger_name": "TBD(D-04)",
      "ledger_updated_at": "2026-11-08T09:00:00+09:00",
      "ledger_row_version": 1
    },
    "versions": [],
    "review_events": [],
    "files": []
  },
  "error": null,
  "meta": {}
}
```

미결: 첨부1 계보. 첨부2·3 공통 저장 컨테이너와 업무 계보 제공을 동일시하지 않음. TBD(D-20).

### API-VE-03 원장 승인 버전 목록

- 목적: 원장 승인 버전 목록
- FN·FR: FN-VE-02 / FR-M2-06
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/ledgers/{ledger_id}/approvals`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-05, UI-06

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · ledgers.ledger_id |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | ReviewEvent | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 첨부1만. 철회된 승인 표시·선택 영향 TBD(D-03).

### API-VE-04 최신 또는 지정 승인본 조회

- 목적: 최신 또는 지정 승인본 조회
- FN·FR: FN-VE-02 / FR-M2-06
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/ledgers/{ledger_id}/baseline`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-05, UI-06

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · ledgers.ledger_id |
| `review_event_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · review_events.review_event_id |
| `as_of` | query | string | 아니오 | 시점 의미 TBD(D-14). 단독 지정은 409 DECISION_REQUIRED다. 승인 사건과 함께 지정하면 400 INVALID_REQUEST다 · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `review_event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `parse_run` | ParseRun | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "ledger": {
      "ledger_id": "1",
      "organization_id": "1",
      "template_id": "1",
      "ledger_planning_year": 1,
      "plan_review_event_id": null,
      "current_review_event_id": null,
      "ledger_name": "TBD(D-04)",
      "ledger_updated_at": "2026-11-08T09:00:00+09:00",
      "ledger_row_version": 1
    },
    "review_event": {
      "review_event_id": "1",
      "document_version_id": "1",
      "parse_run_id": null,
      "review_event_action": "TBD(D-04)",
      "review_event_from_status": "TBD(D-04)",
      "review_event_to_status": "TBD(D-04)",
      "previous_approval_review_event_id": null,
      "revoked_review_event_id": null,
      "review_event_review_comment": null,
      "app_user_id": "1",
      "review_event_acted_at": "2026-11-08T09:00:00+09:00"
    },
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "parse_run": {
      "parse_run_id": "1",
      "document_version_id": "1",
      "template_revision_id": "1",
      "parse_run_parser_version": "TBD(D-04)",
      "parse_run_status": "TBD(D-04)",
      "parse_run_candidate_cell_count": 1,
      "parse_run_recognized_cell_count": 1,
      "parse_run_started_at": null,
      "parse_run_completed_at": null
    }
  },
  "error": null,
  "meta": {}
}
```

미결: 기본 최신 승인본. 최신 정의 TBD(D-12), 시점 TBD(D-14). 승인본 없음 TBD(D-11); 미승인본을 대체 반환하지 않음.

### API-VE-05 임의 두 버전 일반 비교

- 목적: 임의 두 버전 일반 비교
- FN·FR: FN-VE-03 / FR-M2-15, FR-M2-17
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/version-comparisons`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-07

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `left_document_version_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · document_versions.document_version_id |
| `right_document_version_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · document_versions.document_version_id |
| `account_key` | query | string | 아니오 | 계정 필터. 대응·합산 범위 TBD(D-19) · data_rows.data_row_account_key |
| `period_month` | query | string | 아니오 | 절대 연월 YYYY-MM · cell_values 기간 파생 |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Difference | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 두 버전 모두 권한 검사. 첨부1 줄 키는 FN-VE-03의 11/18 확정안을 따른다. 원장이 다른 버전 사이 항목 대응과 모호한 중복 행 저장은 TBD(D-02). 기준값 0·음수·신규/삭제·부호 전환은 MVP에서 금액 판정·비율 제외(부호 전환 비율은 기록만), 단위는 천원이다(AD-05·09·13). 업로드 고정 비교 기준·현재 반영본·Ping에 영향 없음.

### API-GP-01 두 종류 갭·계획/고정 비교 기준

- 목적: 두 종류 갭·계획/고정 비교 기준
- FN·FR: FN-GP-01 / FR-M2-07, FR-M2-08, FR-M2-09, FR-M2-12, FR-M2-13, FR-M2-14, FR-M2-18
- 단계: MVP-2
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/versions/{document_version_id}/gaps`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-10, UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `comparisons` | array<GapComparison> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gaps` | array<GapCell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `issues` | array<ParseIssue> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "comparisons": [],
    "gaps": [],
    "policy": {
      "gap_policy_id": "1",
      "gap_policy_revision_no": 1,
      "gap_policy_rate_threshold": null,
      "gap_policy_amount_threshold": null,
      "gap_policy_threshold_operator": "TBD(D-04)",
      "gap_policy_exception_rules": {},
      "gap_policy_ping_rules": {},
      "app_user_id": "1",
      "gap_policy_created_at": "2026-11-08T09:00:00+09:00"
    },
    "issues": []
  },
  "error": null,
  "meta": {}
}
```

미결: 첨부1만. 추정→실적 확정 차이 포함. 확정 계획·마감 실적 변동은 오류 의심군으로 분리. 갭 계산은 파싱 후 내부 동작; 별도 재계산 API 없음. 초과(>)·기준값 0 증감액·천원 단위 확정. 집계 층·비교 키·금액 임계 비활성 시 처리는 기획서 §6.3.1의 미결이고 MVP 예외 금액 판정은 11/16 결정.

### API-GP-02 현재·차기 회차 기준 조회

- 목적: 현재·차기 회차 기준 조회
- FN·FR: FN-GP-02 / FR-M2-10, FR-M2-11
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/gap-policies`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-15

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `current_cycle` | Cycle | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `current_policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `planned_policy` | GapPolicy / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "current_cycle": {
      "collection_cycle_id": "1",
      "collection_cycle_planning_year": 1,
      "collection_cycle_collection_month": "2026-11",
      "gap_policy_id": "1",
      "collection_cycle_due_at": null,
      "collection_cycle_status": "TBD(D-04)",
      "collection_cycle_updated_at": "2026-11-08T09:00:00+09:00",
      "collection_cycle_row_version": 1
    },
    "current_policy": {
      "gap_policy_id": "1",
      "gap_policy_revision_no": 1,
      "gap_policy_rate_threshold": null,
      "gap_policy_amount_threshold": null,
      "gap_policy_threshold_operator": "TBD(D-04)",
      "gap_policy_exception_rules": {},
      "gap_policy_ping_rules": {},
      "app_user_id": "1",
      "gap_policy_created_at": "2026-11-08T09:00:00+09:00"
    },
    "planned_policy": null
  },
  "error": null,
  "meta": {}
}
```

현재 회차의 기준은 읽기 전용이다. 변경된 기준은 다음 회차부터 적용한다. 회차 생성 시 새 개정을 연결하는 절차는 TBD(D-14)다.

### API-GP-03 새 기준 개정 저장·다음 회차부터 적용

- 목적: 새 기준 개정 저장·다음 회차부터 적용
- FN·FR: FN-GP-02, FN-SY-04 / FR-M2-10, FR-M2-11, FR-M3-04, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `POST /api/v1/gap-policies`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-15

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_policy_rate_threshold` | string/null | 아니오 | 증감률 임계값 / NULL · 비율 Decimal 문자열. 기준값 절댓값 분모·초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(D-05) | gap_policies.gap_policy_rate_threshold |
| `gap_policy_amount_threshold` | string/null | 아니오 | 금액 임계값 / NULL · 천원 기준 Decimal 문자열. 초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(Q-C7, GQ-1) | gap_policies.gap_policy_amount_threshold |
| `gap_policy_threshold_operator` | string | 아니오 | 활성 기준 결합. OR은 팀결정이며 AND/OR 전송 가능성과 구분한다. 기준값 0 등 비율 제외 시 금액만 적용(AD-05·08) | gap_policies.gap_policy_threshold_operator |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_policy_id` | string | 예 | 불변 정책 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | gap_policies.gap_policy_id |
| `gap_policy_revision_no` | integer | 예 | 정책 개정 번호 | gap_policies.gap_policy_revision_no |
| `gap_policy_rate_threshold` | string/null | 예 | 증감률 임계값 / NULL · 비율 Decimal 문자열. 기준값 절댓값 분모·초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(D-05) | gap_policies.gap_policy_rate_threshold |
| `gap_policy_amount_threshold` | string/null | 예 | 금액 임계값 / NULL · 천원 기준 Decimal 문자열. 초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(Q-C7, GQ-1) | gap_policies.gap_policy_amount_threshold |
| `gap_policy_threshold_operator` | string | 예 | 활성 기준 결합. OR은 팀결정이며 AND/OR 전송 가능성과 구분한다. 기준값 0 등 비율 제외 시 금액만 적용(AD-05·08) | gap_policies.gap_policy_threshold_operator |
| `gap_policy_exception_rules` | object | 예 | 0 신규 삭제 부호전환 처리 · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | gap_policies.gap_policy_exception_rules |
| `gap_policy_ping_rules` | object | 예 | 리마인드 설정 · 선택 키 remind_after_days(Ping 후), remind_before_due_days(회차 마감 전). 키 생략·null·빈 목록은 해당 종류 비활성. API-NT-02·03의 값 형식·열린 회차 적용은 CELL-204·206을 따른다 | gap_policies.gap_policy_ping_rules |
| `app_user_id` | string | 예 | 설정자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_policies.app_user_id |
| `gap_policy_created_at` | string | 예 | 등록 시각 · ISO 8601 시간대 포함 | gap_policies.gap_policy_created_at |

첫 갭 기준은 회차가 참조할 수 있도록 캠퍼스 최초 등록에서 합성 검증용 SYN-01로 준비한다(CELL-137). 이 API는 기존 기준을 개정한다. 상태 변화: gap_policies 불변 개정 추가, audit_events 추가. 이미 시작한 collection_cycles.gap_policy_id와 기존 갭은 변경하지 않음. 새 갭 기준은 다음 회차부터 적용한다. 회차 생성 시 기준 개정을 연결하는 절차는 TBD(D-14).

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "gap_policy_id": "1",
    "gap_policy_revision_no": 1,
    "gap_policy_rate_threshold": null,
    "gap_policy_amount_threshold": null,
    "gap_policy_threshold_operator": "TBD(D-04)",
    "gap_policy_exception_rules": {},
    "gap_policy_ping_rules": {},
    "app_user_id": "1",
    "gap_policy_created_at": "2026-11-08T09:00:00+09:00"
  },
  "error": null,
  "meta": {}
}
```

미결: 금액·증감률 기준값은 사용자 설정·MVP 공통 정책 한 벌이며 입력 허용 범위는 TBD(Q-C7), 초과(>)·기준값 0 증감액은 확정, OR·절대 분모는 팀결정, MVP 예외는 금액 판정(11/16, GD-14·15·18); 키 구성·금액 임계 비활성 시 처리는 미결. AI/Data1(안)은 WBS 4.2.5 규칙 협업. 예외 규칙 편집 API는 근거 없음.

### API-GP-04 조직·계정·월 갭 모아 보기

- 목적: 조직·계정·월 갭 모아 보기
- 조회 대상은 선택한 회차의 제출 대상별 최신 버전에서 가장 최근에 성공한 파싱 실행이다.
- FN·FR: FN-GP-03 / FR-M2-16
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/gap-analysis`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-12

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |
| `organization_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · organizations.organization_id |
| `account_key` | query | string | 아니오 | 계정 필터. 대응·합산 범위 TBD(D-19) · data_rows.data_row_account_key |
| `period_month` | query | string | 아니오 | 절대 연월 YYYY-MM · cell_values 기간 파생 |
| `comparison_kind` | query | string | 아니오 | 계획 대비/추정 변경. 전송 코드 TBD(D-05) · gap_comparisons.gap_comparison_comparison_kind |
| `comparison_basis` | query | string(enum) | 아니오 | 비교 기준 5종(11/9, P M2-10): `PLAN`(계획비), `MOM`(전월 대비), `QOQ`(전분기 대비), `YOY_MONTH`(전년 동월 대비), `YOY_QUARTER`(전년 동분기 대비). 조회용이며 갭 탐지·Ping은 기존 두 갭(계획 대비·추정 변경)만 한다. 생략 시 저장된 갭을 `comparison_kind` 기준으로 반환. 전년 값은 엑셀 안의 전년 실적 블록에서 가져온다 · 파생·전송 전용(저장 컬럼 없음) |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `comparisons` | array<GapComparison> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gaps` | array<GapCell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "comparisons": [],
    "gaps": [],
    "cells": [],
    "rows": []
  },
  "error": null,
  "meta": {}
}
```

비교 기준 5종은 조회 시 계산하며 gap_comparisons에 저장하지 않는다(갭 탐지·Ping 대상 아님).

미결: 갭 금액 합계를 임의 산출하지 않음. 요약·상세 중복 판정 TBD(D-16), 필터·정렬 확정 TBD(D-23). `PLAN` 외 4종의 기준별 비교값(증감 등) 응답 필드는 기획서에 규정이 없어 기존 응답 필드만 쓰며 추가 필드는 미정(PM 확인).

### API-GP-05 요약 셀의 기여 세부 출처

- 목적: 요약 셀의 기여 세부 출처
- FN·FR: FN-GP-03 / FR-M2-16, FR-M5-02
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/cells/{cell_value_id}/contributions`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-12

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `cell_value_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · cell_values.cell_value_id |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `contributions` | array<Contribution> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "contributions": [],
    "cells": [],
    "rows": []
  },
  "error": null,
  "meta": {}
}
```

미결: 요약→세부 대응·중복 합산 TBD(D-16), 양식 블록 차이 TBD(D-23).

### API-GP-06 소명·소명 정리본 모아 보기

- 목적: 소명·소명 정리본 모아 보기
- 조회 대상은 선택한 회차의 제출 대상별 최신 버전에 연결된 소명과 정리본이다.
- FN·FR: FN-GP-03 / FR-M2-16
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/gap-analysis/reasons`
- 담당(안): BE1(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-12

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |
| `organization_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · organizations.organization_id |
| `account_key` | query | string | 아니오 | 계정 필터. 대응·합산 범위 TBD(D-19) · data_rows.data_row_account_key |
| `period_month` | query | string | 아니오 | 절대 연월 YYYY-MM · cell_values 기간 파생 |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | ReasonView | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 조회 필터의 대상 셀 대응 TBD(D-16); 소명/정리본은 별도 반환.

### API-RS-01 소명·연결 셀·자동 요약 조회

- 목적: 소명·연결 셀·자동 요약 조회
- FN·FR: FN-RS-01, FN-RV-01 / FR-M3-05, FR-M3-06, FR-M3-08, FR-M3-10
- 단계: MVP-2
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/versions/{document_version_id}/reasons`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-10, UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | ReasonView | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

첨부1 소명을 조회한다. 작성·수정 시 셀 연결은 API-RS-02·03을 따른다. 요약 금액의 의미는 TBD(D-06)다.

### API-RS-02 선택 셀 묶음 소명 저장

- 목적: 선택 셀 묶음 소명 저장
- FN·FR: FN-RS-01, FN-SY-04 / FR-M3-05, FR-M3-06, FR-M3-07, FR-M3-08, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 해당 제출 조직 담당자. 소명 전 또는 기준 초과 갭이 있는 해당 회차 제출 대상의 최신 반려본에서 새 소명 작성 가능. 경영기획이 올린 파일에도 같은 권한을 적용한다(D-20).
- 경로: `POST /api/v1/versions/{document_version_id}/reasons`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-10

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_revision_content` | string | 예 | 조직 담당자의 소명 글(최대 2,000자) | reason_revisions.reason_revision_content |
| `gap_cell_ids` | array<string> | 예 | 해당 버전의 기준 초과 갭. 다른 소명의 최신 개정에 연결된 셀과 기준 미만 셀은 연결할 수 없다(D-17). 금액 입력 없음 | 파생 조회; 하위 스키마 ERD 대응 참조 |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason` | Reason | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `revisions` | array<ReasonRevision> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `links` | array<ReasonGap> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `account_amounts` | array<AccountAmount> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: gap_reasons 묶음, reason_revisions 조직 원문 개정, reason_gaps 갭 연결 추가; audit_events 추가. 계정 금액은 연결 셀로 자동 계산, 입력 금액 필드 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

해당 버전의 기준 초과 갭 셀만 연결하며 한 셀은 소명 하나의 최신 개정에만 연결한다(D-17). 기존 소명에서 뺀 셀은 다른 소명의 최신 개정에 연결되어 있지 않으면 새 소명이나 다른 기존 소명에 연결할 수 있다.

검토 큐, 최신이 아닌 반려본, 대체됨 버전, 갭 비교 후 기준 초과 갭 0건으로 검토 요청 없이 큐에 들어간 월별 반려본과 회차 없는 연초 기준선 반려본 등 작성 가능 상태가 아니면 409 `CONFLICT`를 반환한다. 기준 미만 셀이나 다른 소명의 최신 개정에 연결된 셀을 연결하면 409 `DECISION_REQUIRED`다(D-17). `reason_revision_content` 2,000자 초과는 400 `INVALID_REQUEST`다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "reason": {
      "gap_reason_id": "1",
      "document_version_id": "1",
      "app_user_id": "1",
      "gap_reason_created_at": "2026-11-08T09:00:00+09:00"
    },
    "revisions": [],
    "links": [],
    "account_amounts": []
  },
  "error": null,
  "meta": {}
}
```

미결: 두 종류 갭이 겹친 셀의 요약 금액은 TBD(D-06)다.

### API-RS-03 조직 소명 새 개정 저장

- 목적: 조직 소명 새 개정 저장
- FN·FR: FN-RS-01, FN-SY-04 / FR-M3-05, FR-M3-06, FR-M3-07, FR-M3-08, FR-M3-16, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 해당 제출 조직 담당자. 소명 전 또는 기준 초과 갭이 있는 해당 회차 제출 대상의 최신 반려본에서 기존 소명 수정 가능
- 경로: `POST /api/v1/reasons/{gap_reason_id}/revisions`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-10

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_reason_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · gap_reasons.gap_reason_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_revision_content` | string | 예 | 조직 담당자의 소명 글(최대 2,000자) | reason_revisions.reason_revision_content |
| `gap_cell_ids` | array<string> | 예 | 해당 버전의 기준 초과 갭. 다른 소명의 최신 개정에 연결된 셀과 기준 미만 셀은 연결할 수 없다(D-17). 금액 입력 없음 | 파생 조회; 하위 스키마 ERD 대응 참조 |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason` | Reason | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `revisions` | array<ReasonRevision> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `links` | array<ReasonGap> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `account_amounts` | array<AccountAmount> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 기존 원문을 덮어쓰지 않고 reason_revisions·reason_gaps 새 개정 추가(ERD 보존 설계안), audit_events 추가. 해당 버전의 기준 초과 갭 셀만 연결하며 한 셀은 소명 하나의 최신 개정에만 연결한다(D-17). 기존 소명에서 뺀 셀은 다른 소명의 최신 개정에 연결되어 있지 않으면 새 소명이나 다른 기존 소명에 연결할 수 있다.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

검토 큐, 해당 회차 제출 대상의 최신이 아닌 반려본, 대체됨 버전, 갭 비교 후 기준 초과 갭 0건으로 검토 요청 없이 큐에 들어간 월별 반려본과 회차 없는 연초 기준선 반려본 등 수정 가능 상태가 아니면 409 `CONFLICT`를 반환한다. `reason_revision_content` 2,000자 초과는 400 `INVALID_REQUEST`를 반환한다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "reason": {
      "gap_reason_id": "1",
      "document_version_id": "1",
      "app_user_id": "1",
      "gap_reason_created_at": "2026-11-08T09:00:00+09:00"
    },
    "revisions": [],
    "links": [],
    "account_amounts": []
  },
  "error": null,
  "meta": {}
}
```

Q-C13(11/24 확정·11/25 보완). 기준 초과 갭이 있는 같은 회차 제출 대상의 최신 반려본은 새 소명 작성(API-RS-02)과 기존 소명 수정 후 검토를 재요청할 수 있다(API-RS-04). 소명할 갭이 없는 두 반려본은 API-UP-03으로 새 버전만 제출할 수 있다. 원문 고정·개정 단위는 TBD(D-17)다.

### API-RS-04 소명 제출·검토 요청

- 목적: 소명 제출·검토 요청
- FN·FR: FN-RS-02, FN-SY-04 / FR-M3-03, FR-M3-17, FR-M3-18, FR-M3-19, FR-M3-20, FR-M8-06, FR-E5-01
- 단계: MVP-2
- 권한·열람 범위: 해당 제출 조직 담당자
- 경로: `POST /api/v1/versions/{document_version_id}/review-requests`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-10, UI-09

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_revision_ids` | array<string> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

소명 전인 버전은 검토를 요청할 수 있고, 기준 초과 갭이 있는 해당 회차 제출 대상의 최신 반려본은 같은 경로로 검토를 재요청할 수 있다(Q-C13, 11/24 확정·11/25 보완). 두 경우 모두 제출할 소명 개정이 기준 초과 계획 대비·추정 변경 갭을 모두 포함해야 한다(Q-T2). 재요청할 때는 새 소명의 개정, 수정한 개정, 직전 `SUBMIT`에 제출한 미수정 개정의 ID를 함께 보낼 수 있다. 마지막 갭을 연결한 뒤에도 수락 전까지 상태를 유지한다.

`row_version`을 검사한다(1.4). 수락할 때마다 `review_events`에 새 `SUBMIT` 사건과 `review_reasons` 참조, 소명 제출 시각과 `audit_events`를 기록하고 검토 큐에 넣는다. 최초 요청이면 버전 상태는 `PENDING_REVIEW`로 유지되고, 재요청이면 `REJECTED` → `PENDING_REVIEW`로 전이한다. 검토 큐에서 조직 소명 작성·수정은 409 `CONFLICT`다.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

누락된 갭이 있으면 상태를 유지하고 409 `REASON_INCOMPLETE`를 반환한다. `error.details`는 누락 갭마다 문자열 ID를 담은 객체 `{gap_cell_id}`의 배열이다. 갭 계산 전이나 검토 큐, 최신이 아닌 반려본, 대체됨 버전, 갭 비교 후 기준 초과 갭 0건으로 검토 요청 없이 큐에 들어간 월별 반려본과 회차 없는 연초 기준선 반려본 등 요청 가능 상태가 아니거나 버전이 충돌하면 409 `CONFLICT`를 반환한다.

```json
{"success":false,"data":null,"error":{"code":"REASON_INCOMPLETE","message":"기준 초과 갭의 소명이 누락되었습니다.","details":[{"gap_cell_id":"42"}]},"meta":{}}
```

UI-10은 누락 갭 ID를 해당 버전의 격자 칸에 대응시켜 같은 칸을 한 번만 세고 "소명이 안 붙은 칸 N개"를 표시한다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "event": {
      "review_event_id": "1",
      "document_version_id": "1",
      "parse_run_id": null,
      "review_event_action": "TBD(D-04)",
      "review_event_from_status": "TBD(D-04)",
      "review_event_to_status": "TBD(D-04)",
      "previous_approval_review_event_id": null,
      "revoked_review_event_id": null,
      "review_event_review_comment": null,
      "app_user_id": "1",
      "review_event_acted_at": "2026-11-08T09:00:00+09:00"
    },
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": "1",
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": "TBD(D-04)",
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "ledger": {
      "ledger_id": "1",
      "organization_id": "1",
      "template_id": "1",
      "ledger_planning_year": 1,
      "plan_review_event_id": null,
      "current_review_event_id": null,
      "ledger_name": "TBD(D-04)",
      "ledger_updated_at": "2026-11-08T09:00:00+09:00",
      "ledger_row_version": 1
    }
  },
  "error": null,
  "meta": {}
}
```

갭 비교 후 기준 초과 갭 0건인 월별 검토 대기 버전과 회차 없는 연초 기준선은 소명·검토 요청 없이 검토 큐에 들어간다.

### API-RV-01 소명 정리본 분리 저장

- 목적: 소명 정리본 분리 저장
- FN·FR: FN-RV-01, FN-SY-04 / FR-M3-10, FR-M3-11, FR-M3-16, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체. 업로더 본인의 소명 정리는 MVP 미지원(D-20).
- 경로: `POST /api/v1/reasons/{gap_reason_id}/planning-revisions`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_reason_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · gap_reasons.gap_reason_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `based_on_reason_revision_id` | string | 예 | 기본값으로 불러온 원문 개정 · bigint를 정밀도 손실 없이 문자열 전송 | reason_revisions.based_on_reason_revision_id |
| `reason_revision_content` | string | 예 | 경영기획 소명 정리본(최대 2,000자). 원문은 보존 | reason_revisions.reason_revision_content |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason` | Reason | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `revisions` | array<ReasonRevision> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `links` | array<ReasonGap> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `account_amounts` | array<AccountAmount> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 소명을 기본값으로 불러온 뒤 경영기획 정리본을 별도 reason_revisions에 추가하고 based_on_reason_revision_id로 원문 연결. 원문·원문 셀 연결을 보존. audit_events 추가.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

경영기획은 검토 큐에 있는 검토 대기 버전에서만 소명 정리본을 저장할 수 있다. 검토 큐 밖에서는 409 `CONFLICT`를 반환한다. 검토 큐에서도 업로더 본인의 소명 정리 요청은 409 `DECISION_REQUIRED`다. `reason_revision_content` 2,000자 초과는 400 `INVALID_REQUEST`를 반환한다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "reason": {
      "gap_reason_id": "1",
      "document_version_id": "1",
      "app_user_id": "1",
      "gap_reason_created_at": "2026-11-08T09:00:00+09:00"
    },
    "revisions": [],
    "links": [],
    "account_amounts": []
  },
  "error": null,
  "meta": {}
}
```

미결: 개정·연결 고정 방식 TBD(D-17), 승인 당시 보존 TBD(D-04).

### API-RV-02 파일 전체 승인 = 기준 버전 지정

- 목적: 파일 전체 승인 = 기준 버전 지정
- FN·FR: FN-RV-02, FN-VE-02, FN-SY-04 / FR-M3-12, FR-M3-23, FR-M4-01, FR-M8-06
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 경영기획 담당자: 전체. 자기가 올린 파일은 승인할 수 없다(11/9): 요청자가 `document_versions.app_user_id`와 같으면 `SELF_REVIEW_FORBIDDEN`(403). 다른 경영기획 담당자가 처리
- 경로: `POST /api/v1/versions/{document_version_id}/approvals`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-05, UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run_id` | string | 예 | 승인할 수치 실행; 버전과 일치 검사 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.parse_run_id |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: 첨부1 파일 전체 review_events 승인 추가 및 ledgers.current_review_event_id 반영. 첨부1 원장의 회차 없는 첫 기준선용 파일을 승인할 때 해당 승인 사건을 ledgers.plan_review_event_id에 한 번 연결한다. 옛 버전·원문·정리본·판단 이력 보존. 승인 사건과 포인터는 원장 행을 잠근 한 트랜잭션에서 반영(1.4). audit_events 추가. MVP-2에서는 review_reasons로 판단 당시 개정 연결(고정 정책 미결).

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, SELF_REVIEW_FORBIDDEN(11/9, 요청자=업로더), NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

검토 큐에 있는 검토 대기 버전만 승인한다. 갭 비교 후 기준 초과 갭 0건인 월별 파일과 회차 없는 연초 기준선은 소명·검토 요청 없이 승인할 수 있다. 소명 전, 갭 계산 전, 반려 상태를 포함해 검토 큐 밖에서는 409 `CONFLICT`를 반환한다. 같은 계획 연도의 앞선 달 회차에서 이 원장의 제출이 승인되지 않았으면(예: 지난 달 승인을 철회해 다시 연 조직) 409 `CONFLICT`("앞선 YYYY-MM 회차에서 이 조직 제출이 아직 승인되지 않았습니다. 그 달을 먼저 승인해 주세요.")로 승인을 보류한다. 다른 조직은 보류되지 않는다(12/3 PM, D-14, PR #721·#727). 미개시 회차에 귀속된 버전의 승인·반려는 409 `CONFLICT`(`CYCLE_NOT_OPENED`)다. 회차 없는 계획 기준선을 승인해 그해 첨부1 원장의 기준선이 모두 승인되면 같은 트랜잭션에서 미개시 1월 회차를 열고(제출 대상 생성, 감사 기록 `CYCLE_OPENED`) 동시에 승인해도 한 번만 연다(PR #727).

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "event": {
      "review_event_id": "1",
      "document_version_id": "1",
      "parse_run_id": null,
      "review_event_action": "TBD(D-04)",
      "review_event_from_status": "TBD(D-04)",
      "review_event_to_status": "TBD(D-04)",
      "previous_approval_review_event_id": null,
      "revoked_review_event_id": null,
      "review_event_review_comment": null,
      "app_user_id": "1",
      "review_event_acted_at": "2026-11-08T09:00:00+09:00"
    },
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "ledger": {
      "ledger_id": "1",
      "organization_id": "1",
      "template_id": "1",
      "ledger_planning_year": 1,
      "plan_review_event_id": null,
      "current_review_event_id": null,
      "ledger_name": "TBD(D-04)",
      "ledger_updated_at": "2026-11-08T09:00:00+09:00",
      "ledger_row_version": 1
    }
  },
  "error": null,
  "meta": {}
}
```

미결: 확인 필요 칸 승인 차단은 제안이므로 적용하지 않음. 오래된 제출 승인 순서 TBD(D-12)(동시 처리는 1.4 원장 단위 잠금), 자기 승인·반려 금지는 11/9 확정(`SELF_REVIEW_FORBIDDEN`). 첨부2·3 호출 불가.

### API-RV-03 사유 필수 파일 반려

- 목적: 사유 필수 파일 반려
- FN·FR: FN-RV-03, FN-NT-01, FN-SY-04 / FR-M1-15, FR-M2-05, FR-M3-12, FR-M3-13, FR-M3-14, FR-M3-16, FR-M8-04, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체. 자기가 올린 파일은 반려할 수 없다(11/9): 요청자가 `document_versions.app_user_id`와 같으면 `SELF_REVIEW_FORBIDDEN`(403). 다른 경영기획 담당자가 처리
- 경로: `POST /api/v1/versions/{document_version_id}/rejections`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run_id` | string | 예 | 대상 수치 실행 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.parse_run_id |
| `review_event_review_comment` | string | 예 | 반려 사유 필수 | review_events.review_event_review_comment |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: review_events 반려 사유·처리자·시각 추가, document_versions 반려 구분. 기존 현재 승인 포인터 유지. notifications 반려 알림 발송 요청 기록(발송은 AX 사내 알림 MCP, 11/25). audit_events 추가. 기준 초과 갭이 있는 같은 회차 제출 대상의 최신 반려본은 API-RS-02~04로 소명 작성·수정·검토 재요청을 할 수 있다(Q-C13, 11/24 확정·11/25 보완). 갭 비교 후 기준 초과 갭 0건으로 검토 요청 없이 큐에 들어간 월별 반려본과 회차 없는 연초 기준선 반려본은 소명할 갭이 없어 엑셀을 고쳐 API-UP-03으로 새 버전만 제출할 수 있다. 두 반려본의 API-RS-02~04 요청은 409 CONFLICT다.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, SELF_REVIEW_FORBIDDEN(11/9, 요청자=업로더), NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

검토 큐에 있는 검토 대기 버전만 반려한다. 소명 전, 갭 계산 전, 이미 반려된 버전을 포함해 검토 큐 밖에서는 409 `CONFLICT`를 반환한다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "event": {
      "review_event_id": "1",
      "document_version_id": "1",
      "parse_run_id": null,
      "review_event_action": "TBD(D-04)",
      "review_event_from_status": "TBD(D-04)",
      "review_event_to_status": "TBD(D-04)",
      "previous_approval_review_event_id": null,
      "revoked_review_event_id": null,
      "review_event_review_comment": null,
      "app_user_id": "1",
      "review_event_acted_at": "2026-11-08T09:00:00+09:00"
    },
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "ledger": {
      "ledger_id": "1",
      "organization_id": "1",
      "template_id": "1",
      "ledger_planning_year": 1,
      "plan_review_event_id": null,
      "current_review_event_id": null,
      "ledger_name": "TBD(D-04)",
      "ledger_updated_at": "2026-11-08T09:00:00+09:00",
      "ledger_row_version": 1
    }
  },
  "error": null,
  "meta": {}
}
```

첨부1에 적용한다. 자기가 올린 파일 반려 금지는 11/9 확정(`SELF_REVIEW_FORBIDDEN`). 새 버전으로의 소명 자동 승계는 TBD(D-17, R-05), 알림 타이밍·실패는 TBD(D-10)다.

### API-RV-04 승인 철회·승인 직전 상태 복귀

- 목적: 승인 철회·승인 직전 상태 복귀
- FN·FR: FN-RV-05, FN-SY-04 / FR-M3-15, FR-M3-16, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `POST /api/v1/versions/{document_version_id}/revocations`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `revoked_review_event_id` | string | 예 | 같은 버전의 철회 대상 승인 사건 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.revoked_review_event_id |
| `review_event_review_comment` | string | 아니오 | 철회 사유는 선택. 필수로 강제하지 않음 | review_events.review_event_review_comment |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: review_events 철회 사건 추가, revoked_review_event_id로 대상 승인 참조. 현재 반영 중인 월별 승인만 철회할 수 있다. 버전 상태와 원장의 반영 승인 포인터를 승인 직전으로 되돌리고 철회 이력을 남긴다. 대상 회차가 마감 상태이면 같은 트랜잭션에서 회차를 다시 열고 재개 이력도 남긴다. 회차 재개 시 마감 시각·마감자를 비우고 CYCLE_REOPENED 감사를 남긴다. 자기 제출본, 계획 기준선, 현재 반영 승인이 아닌 옛 승인, 같은 원장에 검토 대기본이 있는 경우는 409 DECISION_REQUIRED다(D-20·D-14·D-03). 기존 고정 비교 기준과 저장 시나리오는 유지한다(12/2 PM, PR #667). 마감된 달의 숫자는 이 경로로만 고친다(D-15, 12/3 PM): 그 달 현재 승인 철회(회차 재개, 반영 포인터는 직전 승인으로) → 재개된 회차에 수정본 업로드·승인 → 다시 마감. 그동안 뒷달 회차의 업로드·승인·마감은 409로 보류된다.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "event": {
      "review_event_id": "1",
      "document_version_id": "1",
      "parse_run_id": null,
      "review_event_action": "TBD(D-04)",
      "review_event_from_status": "TBD(D-04)",
      "review_event_to_status": "TBD(D-04)",
      "previous_approval_review_event_id": null,
      "revoked_review_event_id": null,
      "review_event_review_comment": null,
      "app_user_id": "1",
      "review_event_acted_at": "2026-11-08T09:00:00+09:00"
    },
    "version": {
      "document_version_id": "1",
      "ledger_id": "1",
      "file_asset_id": "1",
      "cycle_target_id": null,
      "document_version_version_no": 1,
      "comparison_baseline_review_event_id": null,
      "document_version_upload_comment": "TBD(D-04)",
      "document_version_actual_through_month": null,
      "document_version_workflow_status": null,
      "app_user_id": "1",
      "document_version_created_at": "2026-11-08T09:00:00+09:00",
      "previous_document_version_id": null,
      "superseded_by_document_version_id": null,
      "plan_baseline_review_event_id": null,
      "document_version_updated_at": "2026-11-08T09:00:00+09:00",
      "document_version_row_version": 1
    },
    "ledger": {
      "ledger_id": "1",
      "organization_id": "1",
      "template_id": "1",
      "ledger_planning_year": 1,
      "plan_review_event_id": null,
      "current_review_event_id": null,
      "ledger_name": "TBD(D-04)",
      "ledger_updated_at": "2026-11-08T09:00:00+09:00",
      "ledger_row_version": 1
    }
  },
  "error": null,
  "meta": {}
}
```

미결: 현재 반영 승인이 아닌 옛 승인과 후속 버전에 미치는 영향은 TBD(D-03). 저장 시나리오는 저장 시점 스냅샷이라 철회가 바꾸지 않는다(11/9). 기존 버전 고정 비교 기준은 변경하지 않음.

### API-NT-01 책임 정·부 수동 Ping 요청

- 목적: 책임 정·부 수동 Ping 요청
- FN·FR: FN-NT-01 / FR-M3-01, FR-M3-02, FR-M3-04, FR-M8-04
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체(경영기획이 직접 올린 파일도 자동 Ping과 동일하게 발송 가능, 11/30 PM 결정·PR #497).
- 경로: `POST /api/v1/pings`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-09

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | - | - |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | string | 예 | 첨부1 대상 버전. 해당 조직 책임 정·부는 서버에서 결정 · bigint를 정밀도 손실 없이 문자열 전송 | notifications.document_version_id |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Notification | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 해당 버전 조직의 responsibility·receive_ping 배정 확인 후 notifications 요청 기록. 자동 Ping과 같은 순서로 처음 기준을 초과한 비교 ID를 `gap_comparison_id`에 기록한다(기준 초과 갭이 없으면 409 `DECISION_REQUIRED`, D-10). 받을 사람이 0명이면 수동 Ping은 400 `INVALID_REQUEST`를 유지하고 자동 Ping은 업로드를 실패시키지 않고 경고 로그를 남긴다(11/30 PM 결정·PR #497). 중복 방지(11/9 결정): 서버가 `document_version_id` + 수신자(`app_user_id`) + 알림 종류로 `notification_idempotency_key`를 만들어 UNIQUE로 막는다. 이미 같은 키가 있으면 새 행·메일을 만들지 않고 기존 알림을 data로 돌려준다(HTTP 200). 클라이언트는 키를 보내지 않는다. 실제 발송 성공과 요청 수락 구분; 이 API는 발송 요청(PENDING)만 기록하고 실제 전달은 AX 사내 알림 MCP가 한다(API-NT-04·05). 자동 Ping은 두 종류 초과 갭을 내부 처리하며 별도 공개 API 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

경영기획이 직접 올린 파일도 수동 Ping을 보낼 수 있다(업로더 본인 409 `DECISION_REQUIRED` 제거, 11/30 PM 결정·PR #497). 받을 사람이 0명이면 400 `INVALID_REQUEST`, 기준 초과 갭이 없으면 409 `DECISION_REQUIRED`(D-10)다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 첨부1만. 같은 버전에 다시 보낼 수 있게 할지(키에 날짜를 넣을지)·기준 미만 수동 Ping·트리거·묶음·재시도 TBD(D-10), 본문 링크만은 제안 TBD(Q-T5).

### API-NT-02 Ping 수신자·리마인드·이력 조회

- 목적: Ping 수신자·리마인드·이력 조회
- FN·FR: FN-NT-01, FN-NT-02, FN-SY-04 / FR-M3-03, FR-M3-04
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/ping-settings`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-15

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `memberships` | array<Membership> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `audit_events` | array<AuditEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "memberships": [],
    "policy": {
      "gap_policy_id": "1",
      "gap_policy_revision_no": 1,
      "gap_policy_rate_threshold": null,
      "gap_policy_amount_threshold": null,
      "gap_policy_threshold_operator": "TBD(D-04)",
      "gap_policy_exception_rules": {},
      "gap_policy_ping_rules": {},
      "app_user_id": "1",
      "gap_policy_created_at": "2026-11-08T09:00:00+09:00"
    },
    "audit_events": []
  },
  "error": null,
  "meta": {}
}
```

열린 회차에서는 현재 공통 리마인드 설정을 policy.gap_policy_ping_rules로 반환한다. 키 생략·null·빈 목록은 해당 종류가 꺼진 상태다(CELL-206). 선택한 회차의 금액·비율 갭 기준은 회차별 고정값이다(CELL-204). 실제 월별 마감 일정과 영업일 계산 여부는 TBD(Q-C2)다.

### API-NT-03 Ping 수신·리마인드 설정 저장

- 목적: Ping 수신·리마인드 설정 저장
- FN·FR: FN-NT-01, FN-NT-02, FN-SY-04 / FR-M3-03, FR-M3-04, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `PUT /api/v1/ping-settings`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-15

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `recipients` | array<RecipientInput> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gap_policy_ping_rules` | object | 예 | 리마인드 일수. 선택 키는 remind_after_days(Ping 후)와 remind_before_due_days(회차 마감 전)다. 각 키는 0~60 정수 하나 또는 중복 없는 정수 목록(최대 7개)을 받는다. 키 생략·null·빈 목록은 해당 종류를 비활성화한다. 기본값은 없다. 저장 후 1시간 안에 열린 회차에 공통 적용한다(CELL-204·206). | gap_policies.gap_policy_ping_rules |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `memberships` | array<Membership> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `audit_events` | array<AuditEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: organization_members.receive_ping을 row_version 검사 후 수정, gap_policies.gap_policy_ping_rules는 새 정책 개정으로 보존; audit_events 추가. 저장한 리마인드 설정은 별도 SQL 없이 1시간 안에 열린 회차에 적용된다. 동시에 열린 회차는 같은 일수를 사용한다. 금액·비율 갭 기준은 회차별로 고정되며 기준 변경은 다음 회차부터 적용된다(CELL-204). 활성 담당자가 있는 조직 중 저장 후 Ping을 받는 활성 담당자가 0명인 조직이 있으면 400 `INVALID_REQUEST`로 거부한다. 활성 담당자가 없는 조직은 검사하지 않는다(12/4 PM 허락, QA #11).

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "memberships": [],
    "policy": {
      "gap_policy_id": "1",
      "gap_policy_revision_no": 1,
      "gap_policy_rate_threshold": null,
      "gap_policy_amount_threshold": null,
      "gap_policy_threshold_operator": "TBD(D-04)",
      "gap_policy_exception_rules": {},
      "gap_policy_ping_rules": {},
      "app_user_id": "1",
      "gap_policy_created_at": "2026-11-08T09:00:00+09:00"
    },
    "audit_events": []
  },
  "error": null,
  "meta": {}
}
```

열린 회차의 소명 전 버전에서 Ping 후 N일 경과(remind_after_days)와 회차 마감 N일 전(remind_before_due_days)을 각각 판단한다. 연말 마감은 12월 회차 마감이다. 같은 수신자에게 같은 종류·일수로 한 번만 발송을 요청한다. 종류별로 이미 도래한 시점이 여럿이면 가장 최근 시점 하나만 선택한다(CELL-206). 실제 월별 마감 일정과 영업일 계산 여부는 TBD(Q-C2)다.

### API-NT-04 보낼 알림 가져가기

- 경로 및 인증: `GET /api/v1/notifications/outbox`. 알림 전용 `X-Service-Key`만 사용하며 `X-On-Behalf-Of`는 보내지 않는다.
- 요청: `limit`은 1~100, 기본 50.
- 응답: 200 `NotificationDeliveryListEnvelope`. 예정 시각이 도래한 `PENDING`과 잠근 지 5분이 넘은 `SENDING`을 `SENDING`으로 잠가 반환한다. 비활성 수신자의 알림은 `FAILED`로 처리하며 발송 대상에서 뺀다.

### API-NT-05 알림 발송 결과 기록

- 경로 및 인증: `POST /api/v1/notifications/{notification_id}/delivery`. API-NT-04와 같은 알림 전용 인증.
- 요청: `NotificationDeliveryResultRequest`에 API-NT-04로 받은 `notification_row_version`과 성공·실패 정보를 전달한다. AX는 MCP의 `DUPLICATE`도 성공으로 기록한다.
- 응답: 200. 성공은 추적 ID와 시각을 남기고 `SENT`로 처리한다. 실패는 시도 횟수를 증가시키고 재시도 가능하며 3회 미만이면 5분 뒤 `PENDING`으로 돌린다. 그 외에는 `FAILED`다. 실패 사유는 감사 기록에 남긴다.

알림 중계의 흐름은 [§7.7](#77-ax-알림-중계--api-nt-0405-1126-pm-결정), 상세 스키마와 오류는 [OpenAPI](cellsure-openapi.yaml)를 따른다.

### API-AG-01 현재 승인 구성·조정 전후 전사 집계

- 목적: 현재 승인 구성·조정 전후 전사 집계
- FN·FR: FN-AG-01, FN-AG-02 / FR-M3-23, FR-M4-01, FR-M4-02, FR-M4-04
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/aggregates`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-13

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |
| `account_key` | query | string | 아니오 | 계정 필터. 대응·합산 범위 TBD(D-19) · data_rows.data_row_account_key |
| `period_month` | query | string | 아니오 | 절대 연월 YYYY-MM · cell_values 기간 파생 |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `used_versions` | array<UsedVersion> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `values` | array<AggregateValue> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `adjustment_set` | AdjustmentSet / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `organization_values` | array<OrganizationValue> | 아니오 | UI-13 조직별 월별 승인값. 원장 × 월 × 계정 × 값 유형으로 반환하며 values와 동일한 account_key·period_month 조건을 적용한다. Contingency는 제외한다. 필드가 없으면 FE는 합계 줄만 표시한다(CELL-202) | ledgers·data_rows·cell_values의 승인 사건별 파생 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "used_versions": [],
    "values": [],
    "adjustment_set": null,
    "organization_values": []
  },
  "error": null,
  "meta": {}
}
```

미결: 첨부1만. 미승인 조직은 직전 승인값 유지. 최초 승인본 부재 TBD(D-11), 집계 계정·중복/산식 TBD(D-19), 마감월 TBD(D-14), 암호화 집계 TBD(Q-I3).

### API-AG-02 월별 Contingency 개정·변경 이력

- 목적: 월별 Contingency 개정·변경 이력
- FN·FR: FN-AG-02 / FR-M4-02, FR-M4-04
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체. 조직 담당자는 Contingency를 입력하지 않는다(11/9)
- 경로: `GET /api/v1/adjustments`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-13, UI-14

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Adjustment | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 도메인 추가 미결 없음. 공통 인증·권한·전송 코드·보호 방식의 미결은 1장·6장을 따른다.

### API-AG-03 월별 Contingency 새 개정 저장

- 목적: 월별 Contingency 새 개정 저장
- FN·FR: FN-AG-02, FN-SY-04 / FR-M4-02, FR-M4-04, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자만 입력(11/9 확정). 조직 담당자는 입력 불가(FORBIDDEN). 별도 승인 없이 전사 집계에 바로 반영. 경영기획 안에서 역할을 나누지 않음
- 경로: `POST /api/v1/cycles/{collection_cycle_id}/adjustments`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-13

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · collection_cycles.collection_cycle_id |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `items` | array<AdjustmentItemInput> | 예 | 월별 전사 총액 개정 전체 구성(계정별 아님). 같은 개정 안에서 월 중복 불가(서버 검증). 금액은 양수·0·음수 허용(늘리기·줄이기·0 만들기). 항목 추가·수정 모두 새 개정; 조직 수치 편집 아님 | 파생 조회; 하위 스키마 ERD 대응 참조 |

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `set` | AdjustmentSet | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `items` | array<AdjustmentItem> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: adjustment_sets 개정·입력자·시각, adjustment_items 월별 금액·사유 추가. 새 개정으로 변경 이력(금액·근거·입력자) 보존. 별도 승인 없이 저장 즉시 API-AG-01 전사 집계에 반영. 회사 제출 cell_values는 변경하지 않음. audit_events 추가.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "set": {
      "adjustment_set_id": "1",
      "collection_cycle_id": "1",
      "adjustment_set_revision_no": 1,
      "app_user_id": "1",
      "adjustment_set_created_at": "2026-11-08T09:00:00+09:00"
    },
    "items": []
  },
  "error": null,
  "meta": {}
}
```

Q-T4·Q-C10 닫힘(11/9): 전사 총액을 월별로 둠(계정별 아님), 경영기획만 입력, 승인 없음, 0·음수 증감 허용. 미결: 동시 개정 TBD(D-12). 저장·월별 가감 자체는 MVP 포함.

### API-AG-04 저장 시나리오 목록

- 목적: 저장 시나리오 목록
- FN·FR: FN-AG-03 / FR-M4-03
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/scenarios`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-14

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Scenario | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

미결: 도메인 추가 미결 없음. 공통 인증·권한·전송 코드·보호 방식의 미결은 1장·6장을 따른다.

### API-AG-05 현재 상태 스냅샷으로 시나리오 저장

- 목적: 저장 시점의 전사 집계(조직별 현재 반영 버전 + Contingency)를 이름 붙여 저장
- FN·FR: FN-AG-03, FN-SY-04 / FR-M4-03, FR-M4-04, FR-M8-06
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `POST /api/v1/scenarios`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-14, UI-13

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | - | - |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario_name` | string | 예 | 이름 붙여 저장 | scenarios.scenario_name |
| `collection_cycle_id` | string | 예 | 대상 회차 · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.collection_cycle_id |
| `template_id` | string | 예 | 첨부1 양식만 · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.template_id |

원장별 버전·Contingency 개정 선택 입력은 없다(11/9). 서버가 저장 시점의 현재 상태를 기록한다.

응답: HTTP 201. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario` | Scenario | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `versions` | array<ScenarioVersion> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `adjustment` | Adjustment / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `aggregate` | Aggregate | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: 저장 시점의 현재 상태 스냅샷을 저장한다. scenarios에 이름·회차·양식·저장자와, 해당 회차의 최신 Contingency 개정(adjustment_set_id, 없으면 NULL)을 서버가 기록하고, scenario_versions에 원장별 현재 반영 승인 사건(ledgers.current_review_event_id)을 서버가 자동 기록한다. 사용자가 조직별 버전을 고르거나 빼지 않는다. 현재 반영 승인본이 없는 원장은 행을 만들지 않는다(최초 승인본 부재 TBD(D-11)). audit_events 추가. 현재 조직 승인 포인터를 변경하지 않음. 응답의 `versions`는 저장된 원장별 승인 사건이며 재현용(M4-4)이다.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "scenario": {
      "scenario_id": "1",
      "collection_cycle_id": "1",
      "template_id": "1",
      "adjustment_set_id": null,
      "scenario_name": "TBD(D-04)",
      "scenario_validity_status": "TBD(D-04)",
      "app_user_id": "1",
      "scenario_created_at": "2026-11-08T09:00:00+09:00",
      "scenario_updated_at": "2026-11-08T09:00:00+09:00",
      "scenario_row_version": 1
    },
    "versions": [],
    "adjustment": null,
    "aggregate": {
      "used_versions": [],
      "values": [],
      "adjustment_set": null
    }
  },
  "error": null,
  "meta": {}
}
```

미결: 첨부1만. 시나리오는 저장 시점 스냅샷이므로 이후 철회가 저장된 시나리오를 바꾸지 않는다(11/9). 옛 승인 철회와 후속 제출 영향은 TBD(D-03) 유지. 설정/코드표 변경 뒤 재현 TBD(D-09), 이름 중복 정책 근거 없음 TBD(D-09).

### API-AG-06 저장 구성·승인분·조정분 재현

- 목적: 저장 구성·승인분·조정분 재현
- FN·FR: FN-AG-03 / FR-M4-04
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/scenarios/{scenario_id}`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-14

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · scenarios.scenario_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario` | Scenario | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `versions` | array<ScenarioVersion> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `adjustment` | Adjustment / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `aggregate` | Aggregate | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "scenario": {
      "scenario_id": "1",
      "collection_cycle_id": "1",
      "template_id": "1",
      "adjustment_set_id": null,
      "scenario_name": "TBD(D-04)",
      "scenario_validity_status": "TBD(D-04)",
      "app_user_id": "1",
      "scenario_created_at": "2026-11-08T09:00:00+09:00",
      "scenario_updated_at": "2026-11-08T09:00:00+09:00",
      "scenario_row_version": 1
    },
    "versions": [],
    "adjustment": null,
    "aggregate": {
      "used_versions": [],
      "values": [],
      "adjustment_set": null
    }
  },
  "error": null,
  "meta": {}
}
```

미결: 철회·설정 변경 뒤 재현 TBD(D-03), TBD(D-09). 저장 승인 구성·조정 개정을 현재 값으로 자동 교체하지 않음. 저장 시점 스냅샷이라 이후 철회가 저장된 시나리오를 바꾸지 않는다(11/9).

### API-AG-07 두 시나리오의 승인분·조정분 비교

- 목적: 두 시나리오의 승인분·조정분 비교
- FN·FR: FN-AG-03 / FR-M4-03, FR-M4-04
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `GET /api/v1/scenario-comparisons`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-14

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `left_scenario_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · scenarios.scenario_id |
| `right_scenario_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · scenarios.scenario_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `left` | ScenarioView | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `right` | ScenarioView | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `differences` | array<AggregateValue> | 예 | 각 amount는 오른쪽-왼쪽; 승인 조직분과 조정분을 별도로 비교 | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "left": {
      "scenario": {
        "scenario_id": "1",
        "collection_cycle_id": "1",
        "template_id": "1",
        "adjustment_set_id": null,
        "scenario_name": "TBD(D-04)",
        "scenario_validity_status": "TBD(D-04)",
        "app_user_id": "1",
        "scenario_created_at": "2026-11-08T09:00:00+09:00",
        "scenario_updated_at": "2026-11-08T09:00:00+09:00",
        "scenario_row_version": 1
      },
      "versions": [],
      "adjustment": null,
      "aggregate": {
        "used_versions": [],
        "values": [],
        "adjustment_set": null
      }
    },
    "right": {
      "scenario": {
        "scenario_id": "1",
        "collection_cycle_id": "1",
        "template_id": "1",
        "adjustment_set_id": null,
        "scenario_name": "TBD(D-04)",
        "scenario_validity_status": "TBD(D-04)",
        "app_user_id": "1",
        "scenario_created_at": "2026-11-08T09:00:00+09:00",
        "scenario_updated_at": "2026-11-08T09:00:00+09:00",
        "scenario_row_version": 1
      },
      "versions": [],
      "adjustment": null,
      "aggregate": {
        "used_versions": [],
        "values": [],
        "adjustment_set": null
      }
    },
    "differences": []
  },
  "error": null,
  "meta": {}
}
```

시점이 다른 시나리오끼리 비교하며 조직 승인분과 Contingency분으로 나눠 보여 준다(11/9).

미결: 집계 계정·단위 TBD(D-19).

### API-AG-08 승인 숫자 원래 양식 .xlsx 내려받기

- 목적: 승인 숫자 원래 양식 .xlsx 내려받기
- FN·FR: FN-AG-04 / FR-M4-05
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체.
- 경로: `POST /api/v1/exports`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-13

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | - | - |

요청 본문 (`application/json`):

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `review_event_ids` | array<string> | 예 | 승인본만. 대상 범위 확정 전 출력 불가. TBD(D-07) | 파생 조회; 하위 스키마 ERD 대응 참조 |

응답은 HTTP 200 바이너리(`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`)다. 첨부 파일명은 `Content-Disposition`으로 전달한다.

상태 변화: 승인 숫자를 원래 양식 사본의 입력 칸에만 기록하여 .xlsx 반환. Contingency는 기록하지 않는다. 원본·수식·레이아웃 보존. export 작업 테이블·잡 조회 API 근거 없음. 다운로드 요청 audit_events 기록.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "DECISION_REQUIRED",
    "message": "미결 정책 확인 필요"
  },
  "meta": {}
}
```

미결: 출력 단위·재계산·실패 규칙 TBD(D-07), 한도 처리 TBD(Q-T1), 원본·변환 TBD(Q-C5), TBD(Q-I1). Contingency는 내보내기에 넣지 않는다(11/9 확정: 조직 양식은 사실 값만 담으며 Contingency는 집계·시나리오 화면에서 별도 줄로 본다). 첨부2·3 출력 없음.

### API-AG-09 연결 합산 조회(내부거래 소거 전)

- 목적: 별도(조직 승인분 합산)에 자회사(첨부2) 값을 단순 합산한 연결 값을 조회
- FN·FR: FN-AG-01 / FR-M4-07
- 단계: MVP-2
- 권한·열람 범위: 경영기획 담당자: 전체
- 경로: `GET /api/v1/consolidated-aggregates`
- 담당(안): BE3(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-13

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |
| `account_key` | query | string | 아니오 | 계정 필터. 대응·합산 범위 TBD(D-19) · data_rows.data_row_account_key |
| `period_month` | query | string | 아니오 | 절대 연월 YYYY-MM · cell_values 기간 파생 |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `used_versions` | array<UsedVersion> | 예 | 별도 합산에 쓴 조직별 현재 반영 승인본(API-AG-01과 같은 기준) | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `values` | array<ConsolidatedValue> | 예 | 월·계정별 별도·자회사·연결 금액 | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `intercompany_elimination_applied` | boolean | 예 | 항상 false. 내부거래 소거 자료가 없어 소거 전 단순 합산이다. 화면은 "내부거래 소거 전"을 표시 | 파생·전송 전용(저장 컬럼 없음) |

상태 변화: 조회 전용. 업무 상태 변경 없음. 조회 시 계산하며 저장하지 않는다(ERD 테이블·컬럼 추가 없음). 첨부2·3의 승인·소명 흐름은 없다.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "used_versions": [],
    "values": [],
    "intercompany_elimination_applied": false
  },
  "error": null,
  "meta": {}
}
```

미결: 별도는 M4-1 조직 합산이며 Contingency는 포함하지 않는다(기획서에 Contingency 포함 여부 규정 없음, PM 확인). 합산할 첨부2 값의 선정 기준(최신 적재 등)·자회사별 내역 표시는 기획서 미규정. 집계 계정·중복/산식 TBD(D-19), 마감월 TBD(D-14). 첨부2·3 원장 열람 범위는 D-20을 따르며, 이 연결 합산 조회는 경영기획 전용이다.

### API-SY-01 회차 선택 목록

- 목적: 회차 선택 목록
- FN·FR: FN-SY-02 / FR-M2-17, FR-M3-17, FR-M5-04
- 단계: MVP-2
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/cycles`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-09, UI-12, UI-13, UI-14, UI-15

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Cycle | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

조직 담당자에게는 허용 대상 회차만 반환한다. 회차 조회는 읽기 전용이다. 캠퍼스 최초 등록 SQL은 2026-01~12 회차를 모두 미개시(`NOT_OPENED`)로 준비한다(CELL-137, 12/3 PR #727. 이전에는 2026-09만 열었다). 재실행은 기존 회차 상태를 보존한다. 1월 회차는 그해 첨부1 원장의 계획 기준선이 모두 승인되면(API-RV-02), 다음 달 회차는 앞 달을 마감하면(API-SY-05) 자동으로 열린다. 새 계획연도는 경영기획이 API-SY-07로 연다(원장·1~12월 미개시 회차·제출 대상). 경영기획은 API-SY-05·06으로 회차를 마감하거나 다시 연다. 닫힌 회차와 미개시 회차에는 업로드할 수 없고 마감일이 지난 열린 회차에는 지연 제출할 수 있다(CELL-138).

### API-SY-02 제출 대상·소명 요청·반영본·알림 현황

- 목적: 제출 대상·소명 요청·반영본·알림 현황
- FN·FR: FN-SY-02, FN-RS-02, FN-NT-01, FN-NT-02 / FR-M2-17, FR-M3-03, FR-M3-13, FR-M3-17, FR-M3-20, FR-M5-04, FR-E5-01
- 단계: MVP-2
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/submissions`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-09

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | query | string | 예 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · collection_cycles.collection_cycle_id |
| `organization_id` | query | string | 아니오 | 식별자 · bigint를 정밀도 손실 없이 문자열 전송 · organizations.organization_id |
| `workflow_status` | query | string | 아니오 | 첨부1 버전 상태 필터. 세부 코드는 TBD(D-04). 소명 전·미제출은 제출 현황 표기에 사용 · document_versions.document_version_workflow_status |
| `cursor` | query | string | 아니오 | 직전 응답 meta.next_cursor. 첫 요청은 생략 · 파생·전송 전용(저장 컬럼 없음) |
| `page_size` | query | integer | 아니오 | 요청 건수. 기본값·상한 TBD(D-24) · 파생·전송 전용(저장 컬럼 없음) |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Submission | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

기존 `versions`의 회차 귀속·버전 상태, `review_events`에서 같은 `document_version_id`의 제출 사건, 최신 버전 `gaps`의 `gap_cell_exceeds_threshold`로 목록의 제출 상태를 표시한다. 제출 상태의 판단 순서는 1.4절을 따른다. `workflow_status`는 버전 상태 필터다. 버전 상태 코드·세부 전이는 TBD(D-04), 나머지 제출 상태는 TBD(Q-T5), 갭·연결 수 중복은 TBD(D-16), 알림 이벤트는 TBD(D-10)다.

TBD(Q-T8). `Submission` 응답은 갭 비교 여부를 제공하지 않는다. 회차에 연결된 검토 대기 버전이 검토 요청 전이고 `gaps`가 비어 있으면 현재 목록은 갭 계산 전도 기준 초과 갭 0건으로 보고 검토 큐로 표시할 수 있다. 서버의 쓰기 API는 갭 계산 전을 별도로 판단한다.

### API-SY-03 권한 내 원본 파일 열람

- 목적: 권한 내 원본 파일 열람
- FN·FR: FN-SY-03 / FR-M8-05
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/versions/{document_version_id}/source`
- 담당(안): Infra(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-04, UI-05, UI-06, UI-07, UI-10, UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답은 HTTP 200 바이너리(`application/octet-stream`)다. 첨부 파일명은 `Content-Disposition`으로 전달한다.

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "DECISION_REQUIRED",
    "message": "미결 정책 확인 필요"
  },
  "meta": {}
}
```

미결: 원본 형식 유지. 다운로드 정책·보관 TBD(D-24); 직접 S3 키·장기 공개 URL 응답 없음.

### API-SY-04 버전 판단 이력·당시 소명 참조

- 목적: 버전 판단 이력·당시 소명 참조
- FN·FR: FN-SY-04 / FR-M3-16, FR-M8-06
- 단계: MVP-1 (동일 API의 후속 단계 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 조직 담당자는 활성 담당 조직의 원장만, 경영기획은 모든 원장에 접근한다(첨부1·2·3 공통, D-20).
- 경로: `GET /api/v1/versions/{document_version_id}/review-history`
- 담당(안): BE2(안)
- 결정 상태: 기능 확정·일부 미결 / 전송 계약 초안
- UI: UI-05, UI-09, UI-11

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | path | string | 예 | 대상 식별자. FK 참조/역할/조직 범위를 서버에서 확인 · document_versions.document_version_id |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `events` | array<ReviewEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `reasons` | array<ReviewReason> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": {
    "events": [],
    "reasons": []
  },
  "error": null,
  "meta": {}
}
```

미결: MVP-1 기준 버전 승인·대체 이력, MVP-2 반려·철회·소명 참조 확장. 포괄 감사 기록 열람 권한·화면은 TBD(D-20)이므로 공개 감사 CRUD는 없음.

### API-QA-01 인식률과 평가 지표 조회

- 목적: UI-08의 인식률과 판독·단위 변환·음수 변환 정확도 조회. 인식률 = 후보 칸 중 BE가 조직·계정·기간·단위를 확정한 칸 수 ÷ 후보 칸 수(D-08). 판독·단위 변환·음수 변환 정확도는 기존 정답표와 대조한다.
- FN·FR: FN-QA-02 / FR-M7-04, FR-M7-05, FR-M7-06
- 단계: MVP-1 (평가 측정·조회 유지; MLflow 기록은 MVP 통합 이후. 후속 지표 확장은 상태 변화/미결 참조)
- 권한·열람 범위: 경영기획만 열람(D-20, CELL-139). 로그인한 조직 담당자와 미지정 계정은 403(FORBIDDEN)으로 응답한다
- 경로: `GET /api/v1/validation-results`
- MVP는 `dataset_id`로 거른 전체 목록을 반환하며 `meta.next_cursor`는 null이다. MLflow 조회 연동은 TBD(D-22)다.
- 연동 검증(CELL-144). 운영 검증은 결과 파일 기반의 실제 응답에서 측정 대상·분자·분모·비율을 확인한다.
- 담당: AI/Data 결과 파일·형식 관리, BE 읽기 전용 API
- 결정 상태: MVP 파일 조회(D-22)와 경영기획 전용 열람(D-20) 확정
- UI: UI-08

경로·쿼리 파라미터:

| 필드 | 위치 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- | --- |
| `dataset_id` | query | string | 아니오 | 합성 데이터셋 선택 · MVP 결과 파일, 통합 이후 MLflow |

요청 본문:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| 없음 | - | - | 요청 본문 없음 | - |

응답: HTTP 200. 공통 envelope의 data 필드:

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| data[] | Metric | 응답 | 목록 항목; 공통 스키마 참조 | 하위 스키마 ERD 대응 참조 |

상태 변화: 조회 전용. 업무 상태 변경 없음.

에러: 공통 INVALID_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, CONFLICT, UNREADABLE_FILE, PROCESSING_FAILED, DECISION_REQUIRED, INTERNAL_ERROR (1.3, 파일 오류는 파일 처리에만 적용). 미결 정책의 실행 결과를 임의 생성하지 않는다.

예시 JSON(합성):

```json
{
  "success": true,
  "data": [],
  "error": null,
  "meta": {
    "next_cursor": null
  }
}
```

MVP에서 AI/Data는 `ai-data/measure_results/`의 지표 유형 폴더에 회차별 JSON(`날짜_회차_세트.json`)을 추가하고 파일 형식을 관리한다. JSON의 `run`은 회차 메타데이터이며 `metrics[]`에 지표를 기록한다. BE는 데이터셋·지표별 `measured_at` 기준 최신 기록을 읽기 전용으로 반환한다. API는 기존 `Metric` 9개 필드와 `status`·`note`를 반환한다. `status`는 `measured`(실측), `no_case`(해당 사례 없음), `unmeasured`(미측정), `reference`(참고값)이며 원본 상태와 설명을 보존한다. `no_case`·`unmeasured`의 `ratio`는 null이고 0%로 바꾸지 않는다. `reference`는 실측과 구분한다. 기록이 없으면 빈 목록을 반환한다. API는 Metric 표의 지표 4종을 제공한다. 내부 평가 지표 6종은 원본 결과 파일에 기록하며 목록과 용도는 [FN-QA-02](../03_명세/CellSure_기능명세서_초안_v0.1_261107.md#fn-qa-02-평가-지표실험-기록과-결과-제시)를 따른다. 실제 대응 ID가 없으면 template_id·document_version_id는 null이다. 결과 이력은 원본 파일에 보존한다. 평가 DB 테이블은 두지 않는다. MVP의 mlflow_run_id는 null이며 조회 필터를 생략한다. 통합 이후 MLflow 연결·목표·통과 기준은 TBD(D-22)다.

### API-AX-01 Agent 제안 생성

`POST /api/v1/agent-proposals`. 서비스 대리 인증(`X-Service-Key`와 `X-On-Behalf-Of`)으로만 `AgentProposalCreateRequest`를 보낸다. 201 응답으로 소유자의 `PENDING` 제안을 반환한다.

### API-AX-02 내 Agent 제안 목록

`GET /api/v1/agent-proposals`. 사람 로그인 또는 서비스 대리 조회를 사용한다. scope=mine(기본)은 받은 제안, scope=team은 확정할 수 있는 제안을 반환한다(부록 7.6). `status`가 있으면 해당 상태만 조회하며 현재 `meta.next_cursor`는 null이다.

### API-AX-03 Agent 제안 한 건

`GET /api/v1/agent-proposals/{agent_proposal_id}`. API-AX-02와 같은 권한으로 본인 제안을 반환한다. 제안이 없거나 다른 사람 소유이면 404다.

### API-AX-04 Agent 제안 확정

`POST /api/v1/agent-proposals/{agent_proposal_id}/confirm`. 사람 로그인으로 본인 제안을 확정하며 기존 업무 서비스가 확정자의 권한으로 실행된다. `AgentProposalConfirmRequest`에 조회한 `agent_proposal_row_version`과 선택적인 `final_content`를 전달한다. 행 버전을 생략하면 비교하지 않는다. 업무 규칙 실패는 업무 실행을 되돌리고 200 응답에 `FAILED`를 기록한다. 처리된 제안 또는 행 버전 충돌은 409다.

### API-AX-05 Agent 제안 버리기

`POST /api/v1/agent-proposals/{agent_proposal_id}/discard`. 사람 로그인으로 본인 제안을 버리며 `AgentProposalDiscardRequest`에 조회한 `agent_proposal_row_version`을 보낸다. 행 버전은 선택이다. 성공하면 `DISCARDED`를 반환하고 처리된 제안 또는 행 버전 충돌은 409다.

### API-AX-06 Agent 제안 확정 이벤트

`GET /api/v1/agent-proposals/events`. 알림 전용이 아닌 `X-Service-Key`만 허용하며 사용자 대리 헤더는 받지 않는다. 시간대가 포함된 `decided_after`보다 늦은 결정과 `limit`(1~500, 기본 100) 조건으로 이벤트를 조회한다. AX는 시각을 겹쳐 조회하고 제안 ID로 중복을 제거한다. 제안 ID·종류·결정 상태와 후속 처리 식별 정보만 반환하며 제안 요약·본문·사유·금액은 제공하지 않는다.

제안 종류·상태·감사 기록은 [§7.6](#76-agent-제안-확인--api-ax-0106-cell-200-시제품), 상세 스키마와 오류는 [OpenAPI](cellsure-openapi.yaml)를 따른다.

## 4. 공통 스키마와 ERD 대응

응답 data의 하위 객체 필드는 아래를 재귀 참조한다. 모든 필드 존재와 null 허용은 별개다. 기본 envelope 외 계산/전송 전용 필드는 그 사실을 표시한다. `TBD` 문자열은 형식 설명용이며 정상 업무 상태 코드 예제가 아니다. 실제 구현에서 미결 상태를 정상 성공 값으로 채우지 않는다.

### Organization

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `organization_id` | string | 예 | 조직 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | organizations.organization_id |
| `organization_key` | string | 예 | 이름과 독립된 내부 키 | organizations.organization_key |
| `organization_kind` | string | 예 | TEAM 또는 COMPANY · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | organizations.organization_kind |
| `organization_name` | string | 예 | 조직 또는 회사명 | organizations.organization_name |
| `organization_active` | boolean | 예 | 활성 여부 | organizations.organization_active |
| `organization_created_at` | string | 예 | 등록 시각 · ISO 8601 시간대 포함 | organizations.organization_created_at |
| `organization_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | organizations.organization_updated_at |
| `organization_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | organizations.organization_row_version |

### User

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_id` | string | 예 | 사용자 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | app_users.app_user_id |
| `app_user_email` | string | 예 | 알림 주소 | app_users.app_user_email |
| `app_user_display_name` | string | 예 | 표시명 | app_users.app_user_display_name |
| `app_user_role` | string | 예 | 역할은 조직 담당자·경영기획 담당자 두 종류만 확정. 전송 코드 TBD(D-20). | app_users.app_user_role |
| `app_user_active` | boolean | 예 | 계정 활성 여부 | app_users.app_user_active |
| `app_user_created_at` | string | 예 | 등록 시각 · ISO 8601 시간대 포함 | app_users.app_user_created_at |
| `app_user_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | app_users.app_user_updated_at |
| `app_user_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | app_users.app_user_row_version |

### Membership

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `organization_member_id` | string | 예 | 담당 배정 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | organization_members.organization_member_id |
| `organization_id` | string | 예 | 담당 조직 / organizations PK · bigint를 정밀도 손실 없이 문자열 전송 | organization_members.organization_id |
| `app_user_id` | string | 예 | 담당 사용자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | organization_members.app_user_id |
| `organization_member_responsibility` | string | 예 | 책임 정은 PRIMARY, 책임 부는 BACKUP으로 전송한다(CELL-139). | organization_members.organization_member_responsibility |
| `organization_member_receive_ping` | boolean | 예 | Ping 수신 여부 | organization_members.organization_member_receive_ping |
| `organization_member_active` | boolean | 예 | 현재 배정 여부 | organization_members.organization_member_active |
| `organization_member_assigned_at` | string | 예 | 배정 시각 · ISO 8601 시간대 포함 | organization_members.organization_member_assigned_at |
| `organization_member_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | organization_members.organization_member_updated_at |
| `organization_member_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | organization_members.organization_member_row_version |

### Template

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `template_id` | string | 예 | 양식 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | templates.template_id |
| `template_key` | string | 예 | 양식 구분 키 | templates.template_key |
| `template_name` | string | 예 | 매출 OpEx 투자회사 CapEx | templates.template_name |
| `template_subject_kind` | string | 예 | TEAM 또는 COMPANY · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | templates.template_subject_kind |
| `template_active` | boolean | 예 | 사용 여부 | templates.template_active |
| `template_workflow_scope` | string | 예 | FULL_REVIEW 첨부1 또는 PARSE_ONLY 첨부2 첨부3 | templates.template_workflow_scope |
| `template_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | templates.template_updated_at |
| `template_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | templates.template_row_version |

### TemplateRevision

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `template_revision_id` | string | 예 | 양식 개정 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | template_revisions.template_revision_id |
| `template_id` | string | 예 | 양식 종류 / templates PK · bigint를 정밀도 손실 없이 문자열 전송 | template_revisions.template_id |
| `template_revision_revision_no` | integer | 예 | 양식 내 개정 번호 | template_revisions.template_revision_revision_no |
| `template_revision_mapping_rules` | object | 예 | 머리글 계층 기간 단위 읽기 규칙 · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | template_revisions.template_revision_mapping_rules |
| `template_revision_status` | string | 예 | DRAFT 또는 CONFIRMED · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | template_revisions.template_revision_status |
| `confirmed_by_app_user_id` | string/null | 예 | 규칙 확인자 / app_users PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | template_revisions.confirmed_by_app_user_id |
| `template_revision_confirmed_at` | string/null | 예 | 규칙 확인 시각 / NULL · ISO 8601 시간대 포함 | template_revisions.template_revision_confirmed_at |
| `template_revision_gap_error_rules` | object | 예 | 양식별 갭 오류 정의 입력범위 검증 규칙 · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | template_revisions.template_revision_gap_error_rules |
| `created_by_app_user_id` | string | 예 | 양식 설정 작성자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | template_revisions.created_by_app_user_id |
| `template_revision_created_at` | string | 예 | 양식 설정 생성 시각 · ISO 8601 시간대 포함 | template_revisions.template_revision_created_at |

### ReferenceCode

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reference_code_id` | string | 예 | 코드 항목 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | reference_codes.reference_code_id |
| `template_revision_id` | string | 예 | 코드표 스냅샷 소속 / template_revisions PK · bigint를 정밀도 손실 없이 문자열 전송 | reference_codes.template_revision_id |
| `reference_code_code_kind` | string | 예 | 조직 예산 실행과제 등 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | reference_codes.reference_code_code_kind |
| `reference_code_code_value` | string | 예 | 코드 값 | reference_codes.reference_code_code_value |
| `reference_code_label` | string | 예 | 표시명 | reference_codes.reference_code_label |
| `parent_reference_code_id` | string/null | 예 | 코드 계층 상위 항목 / reference_codes PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | reference_codes.parent_reference_code_id |
| `reference_code_attributes` | object/null | 예 | 조직 분류 및 조회 속성 / NULL · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | reference_codes.reference_code_attributes |

### Ledger

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger_id` | string | 예 | 원장 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.ledger_id |
| `organization_id` | string | 예 | 제출 조직 또는 회사 / organizations PK · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.organization_id |
| `template_id` | string | 예 | 양식 종류 / templates PK · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.template_id |
| `ledger_planning_year` | integer | 예 | 경영계획 연도 | ledgers.ledger_planning_year |
| `plan_review_event_id` | string/null | 예 | 연초 계획 기준 승인 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.plan_review_event_id |
| `current_review_event_id` | string/null | 예 | 현재 반영 승인 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.current_review_event_id |
| `ledger_name` | string | 예 | 원장 표시명 | ledgers.ledger_name |
| `ledger_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | ledgers.ledger_updated_at |
| `ledger_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | ledgers.ledger_row_version |

### FileAsset

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `file_asset_id` | string | 예 | 파일 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | file_assets.file_asset_id |
| `file_asset_original_name` | string | 예 | 원래 파일명 | file_assets.file_asset_original_name |
| `file_asset_file_format` | string | 예 | xlsb 또는 xlsx 등 | file_assets.file_asset_file_format |
| `file_asset_size_bytes` | string | 예 | 파일 크기 · bigint를 정밀도 손실 없이 문자열 전송 | file_assets.file_asset_size_bytes |
| `app_user_id` | string | 예 | 업로드 사용자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | file_assets.app_user_id |
| `file_asset_uploaded_at` | string | 예 | 업로드 시각 · ISO 8601 시간대 포함 | file_assets.file_asset_uploaded_at |

### Version

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | string | 예 | 파일 버전 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.document_version_id |
| `ledger_id` | string | 예 | 소속 원장 / ledgers PK · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.ledger_id |
| `file_asset_id` | string | 예 | 불변 원본 파일 / file_assets PK · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.file_asset_id |
| `cycle_target_id` | string/null | 예 | 월 회차 제출 대상 / cycle_targets PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.cycle_target_id |
| `document_version_version_no` | integer | 예 | 원장 내 버전 번호 | document_versions.document_version_version_no |
| `comparison_baseline_review_event_id` | string/null | 예 | 업로드 시 고정한 직전 달 마감 회차의 최종 유효 승인 사건(없으면 null), 이후 불변 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.comparison_baseline_review_event_id |
| `document_version_upload_comment` | string | 예 | 파일 전체 생성 사유 | document_versions.document_version_upload_comment |
| `document_version_actual_through_month` | integer/null | 예 | 마감 실적 경계 월 / NULL | document_versions.document_version_actual_through_month |
| `document_version_workflow_status` | string/null | 예 | 첨부1 검토 대기·승인·반려·대체됨 구분. 첨부2·3은 null. 세부 상태 코드는 TBD(D-04) | document_versions.document_version_workflow_status |
| `app_user_id` | string | 예 | 작성자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.app_user_id |
| `document_version_created_at` | string | 예 | 작성 시각 · ISO 8601 시간대 포함 | document_versions.document_version_created_at |
| `previous_document_version_id` | string/null | 예 | 같은 원장의 바로 앞 업로드 버전 / document_versions PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.previous_document_version_id |
| `superseded_by_document_version_id` | string/null | 예 | 대기본을 대체한 신규 버전 / document_versions PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.superseded_by_document_version_id |
| `plan_baseline_review_event_id` | string/null | 예 | 계획 갭 재현용 연초 승인 기준선 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.plan_baseline_review_event_id |
| `document_version_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | document_versions.document_version_updated_at |
| `document_version_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | document_versions.document_version_row_version |

### ParseRun

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run_id` | string | 예 | 파싱 실행 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.parse_run_id |
| `document_version_id` | string | 예 | 파싱한 버전 / document_versions PK · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.document_version_id |
| `template_revision_id` | string | 예 | 사용한 양식 규칙 / template_revisions PK · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.template_revision_id |
| `parse_run_parser_version` | string | 예 | 파서 구현 버전 | parse_runs.parse_run_parser_version |
| `parse_run_status` | string | 예 | 기술 처리 상태 QUEUED RUNNING SUCCEEDED FAILED · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | parse_runs.parse_run_status |
| `parse_run_candidate_cell_count` | integer | 예 | 인식 대상 숫자 칸 수 | parse_runs.parse_run_candidate_cell_count |
| `parse_run_recognized_cell_count` | integer | 예 | 차원 확정 칸 수 | parse_runs.parse_run_recognized_cell_count |
| `parse_run_started_at` | string/null | 예 | 실행 시작 / NULL · ISO 8601 시간대 포함 | parse_runs.parse_run_started_at |
| `parse_run_completed_at` | string/null | 예 | 실행 완료 / NULL · ISO 8601 시간대 포함 | parse_runs.parse_run_completed_at |

### Sheet

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `version_sheet_id` | string | 예 | 시트 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | version_sheets.version_sheet_id |
| `parse_run_id` | string | 예 | 파싱 실행 / parse_runs PK · bigint를 정밀도 손실 없이 문자열 전송 | version_sheets.parse_run_id |
| `version_sheet_sheet_name` | string | 예 | 시트명 | version_sheets.version_sheet_sheet_name |
| `version_sheet_sheet_order` | integer | 예 | 시트 순서 | version_sheets.version_sheet_sheet_order |
| `version_sheet_sheet_role` | string | 예 | SUMMARY DETAIL CODE OTHER | version_sheets.version_sheet_sheet_role |
| `version_sheet_layout_snapshot` | object | 예 | 적용한 양식 설정과 아래 화면용 격자 메타데이터(FR-M5-01~05). 기존 스냅샷에는 화면용 키가 없을 수 있음 | version_sheets.version_sheet_layout_snapshot |

`version_sheet_layout_snapshot`의 화면용 키는 다음과 같다. 양식 설정의 기존 키도 함께 보존하므로 추가 키는 허용한다. FE는 적재된 셀 값이 있으면 `labels`보다 우선 표시한다(API-UP-05).

| 필드 | 타입 | 새 파싱 결과 | 의미 |
| --- | --- | --- | --- |
| `columns` | array<string> | 예 | 표시 순서의 엑셀 열 문자 목록 |
| `header_rows` | array<array<object>> | 예 | 머리글 행별 셀 목록. 각 셀의 `label`은 string, `span`은 1 이상의 integer이며 둘 다 필수 |
| `labels` | object<string, string> | 예 | 본문 셀 주소별 원본 글자 |
| `auto_filled` | array<string> | 예 | 코드표 조회 등 수식으로 글자가 채워진 셀 주소 목록 |

### DataRow

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `data_row_id` | string | 예 | 행 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | data_rows.data_row_id |
| `parse_run_id` | string | 예 | 파싱 실행 / parse_runs PK. version_sheets와 복합 FK로 일치 강제 · bigint를 정밀도 손실 없이 문자열 전송 | data_rows.parse_run_id |
| `version_sheet_id` | string | 예 | 소속 시트 / version_sheets PK · bigint를 정밀도 손실 없이 문자열 전송 | data_rows.version_sheet_id |
| `organization_id` | string/null | 예 | 확정된 행 조직 / organizations PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | data_rows.organization_id |
| `data_row_source_row` | integer | 예 | 원본 행 번호 | data_rows.data_row_source_row |
| `data_row_business_key` | string/null | 예 | 버전 간 비교용 의미 키 / NULL | data_rows.data_row_business_key |
| `data_row_account_key` | string/null | 예 | 정규화 계정 식별값 / NULL | data_rows.data_row_account_key |
| `data_row_account_path` | string/null | 예 | 계정 계층 경로 / NULL | data_rows.data_row_account_path |
| `data_row_row_role` | string | 예 | DETAIL SUBTOTAL TOTAL | data_rows.data_row_row_role |
| `data_row_dimensions` | object | 예 | FC 예산 실행과제 연결별도 총액순액 등 · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | data_rows.data_row_dimensions |
| `data_row_calculation_basis` | string/null | 예 | 원문 산출근거 / NULL | data_rows.data_row_calculation_basis |

### Cell

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `cell_value_id` | string | 예 | 수치 셀 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | cell_values.cell_value_id |
| `parse_run_id` | string | 예 | 파싱 실행 / parse_runs PK. data_rows와 복합 FK로 일치 강제 · bigint를 정밀도 손실 없이 문자열 전송 | cell_values.parse_run_id |
| `data_row_id` | string | 예 | 행 의미 / data_rows PK · bigint를 정밀도 손실 없이 문자열 전송 | cell_values.data_row_id |
| `cell_value_source_cell` | string | 예 | 원천 셀 주소 | cell_values.cell_value_source_cell |
| `cell_value_period_start` | string/null | 예 | 절대 기간 시작 / NULL | cell_values.cell_value_period_start |
| `cell_value_period_end` | string/null | 예 | 절대 기간 끝 / NULL | cell_values.cell_value_period_end |
| `cell_value_period_kind` | string/null | 예 | MONTH QUARTER YEAR / NULL · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | cell_values.cell_value_period_kind |
| `cell_value_value_type` | string/null | 예 | PLAN ACTUAL ESTIMATE / NULL · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | cell_values.cell_value_value_type |
| `cell_value_value_kind` | string/null | 예 | AMOUNT RATIO COUNT PER_SHARE / NULL · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | cell_values.cell_value_value_kind |
| `cell_value_unit_code` | string/null | 예 | 정규화 단위 / NULL | cell_values.cell_value_unit_code |
| `cell_value_normalized_value` | string/null | 예 | 논리적 정밀 수치 / NULL · 금액은 천원 기준 Decimal 문자열. 원 단위 중복 필드 미추가. DB scale·반올림 TBD(D-18). 빈칸 변환 알림 AD-01·09 | cell_values.cell_value_normalized_value |
| `cell_value_raw_value` | string/null | 예 | 원본 값 / NULL · 원래 0과 빈칸에서 변환된 0의 구분을 추적한다. 구체 저장·표시 방식은 BE·FE 확인 전(AD-01) | cell_values.cell_value_raw_value |
| `cell_value_unit_multiplier` | string/null | 예 | 원본 표시 단위를 천원으로 맞추는 환산 배수 / NULL · Decimal 문자열. 첨부2 원본 단위 미확정(AD-09) | cell_values.cell_value_unit_multiplier |
| `cell_value_recognition_status` | string | 예 | RECOGNIZED 또는 NEEDS_REVIEW · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | cell_values.cell_value_recognition_status |

### Contribution

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `cell_contribution_id` | string | 예 | 합산 연결 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | cell_contributions.cell_contribution_id |
| `summary_cell_value_id` | string | 예 | 답안지 요약 셀 / cell_values PK · bigint를 정밀도 손실 없이 문자열 전송 | cell_contributions.summary_cell_value_id |
| `detail_cell_value_id` | string | 예 | 기여한 세부 셀 / cell_values PK · bigint를 정밀도 손실 없이 문자열 전송 | cell_contributions.detail_cell_value_id |
| `cell_contribution_coefficient` | string | 예 | 부호 및 단위 환산 계수 · Decimal 문자열; 임계값·반올림·저장 단위는 TBD(D-05), TBD(D-18) | cell_contributions.cell_contribution_coefficient |

### ParseIssue

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_issue_id` | string | 예 | 검증 경고 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | parse_issues.parse_issue_id |
| `current_parse_run_id` | string | 예 | 발생 실행 / parse_runs PK · bigint를 정밀도 손실 없이 문자열 전송 | parse_issues.current_parse_run_id |
| `version_sheet_id` | string/null | 예 | 문제 시트 / version_sheets PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | parse_issues.version_sheet_id |
| `parse_issue_source_range` | string/null | 예 | 문제 셀 또는 범위 / NULL | parse_issues.parse_issue_source_range |
| `parse_issue_issue_type` | string | 예 | 현행 BE ParseWarningCode 16종: SHEET_MISSING, HEADER_UNREADABLE, CODE_NOT_FOUND, CODE_LEVEL_MISMATCH, CODE_TYPO, BOUNDARY_MISMATCH, BOUNDARY_UNKNOWN, ORGANIZATION_NOT_FOUND, DUPLICATE_ROW_KEY, VALUE_NOT_NUMERIC, VALUE_UNDECIDED, OUTSIDE_INPUT_CELL, SUM_MISMATCH, LOOKUP_PARTIAL_NA, CONFIRMED_VALUE_CHANGED, SCALE_OUTLIER. E/F는 검토용 번호이며 전송 코드가 아님(AD-15). 내용상 이상치(E4 단위 혼용·E17 자릿수)는 SCALE_OUTLIER로 이 표에 비차단 경고로 남는다(12/02 PM 기준, CELL-226) | parse_issues.parse_issue_issue_type |
| `parse_issue_severity` | string | 예 | 경고 수준 | parse_issues.parse_issue_severity |
| `parse_issue_detail` | object | 예 | 판정 근거 및 미확정 차원 · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | parse_issues.parse_issue_detail |
| `baseline_parse_run_id` | string/null | 예 | 확정 계획 실적 변동 검증의 비교 실행 / parse_runs PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | parse_issues.baseline_parse_run_id |

### GapPolicy

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_policy_id` | string | 예 | 불변 정책 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | gap_policies.gap_policy_id |
| `gap_policy_revision_no` | integer | 예 | 정책 개정 번호 | gap_policies.gap_policy_revision_no |
| `gap_policy_rate_threshold` | string/null | 예 | 증감률 임계값 / NULL · 비율 Decimal 문자열. 기준값 절댓값 분모·초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(D-05) | gap_policies.gap_policy_rate_threshold |
| `gap_policy_amount_threshold` | string/null | 예 | 금액 임계값 / NULL · 천원 기준 Decimal 문자열. 초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(Q-C7, GQ-1) | gap_policies.gap_policy_amount_threshold |
| `gap_policy_threshold_operator` | string | 예 | 활성 기준 결합. OR은 팀결정이며 AND/OR 전송 가능성과 구분한다. 기준값 0 등 비율 제외 시 금액만 적용(AD-05·08) | gap_policies.gap_policy_threshold_operator |
| `gap_policy_exception_rules` | object | 예 | 0 신규 삭제 부호전환 처리 · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | gap_policies.gap_policy_exception_rules |
| `gap_policy_ping_rules` | object | 예 | 리마인드 설정 · 선택 키 remind_after_days(Ping 후), remind_before_due_days(회차 마감 전). 키 생략·null·빈 목록은 해당 종류 비활성. API-NT-02·03의 값 형식·열린 회차 적용은 CELL-204·206을 따른다 | gap_policies.gap_policy_ping_rules |
| `app_user_id` | string | 예 | 설정자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_policies.app_user_id |
| `gap_policy_created_at` | string | 예 | 등록 시각 · ISO 8601 시간대 포함 | gap_policies.gap_policy_created_at |

### Cycle

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `collection_cycle_id` | string | 예 | 회차 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | collection_cycles.collection_cycle_id |
| `collection_cycle_planning_year` | integer | 예 | 경영계획 연도 | collection_cycles.collection_cycle_planning_year |
| `collection_cycle_collection_month` | string | 예 | 수집 월 · API는 YYYY-MM, ERD date와 변환 | collection_cycles.collection_cycle_collection_month |
| `gap_policy_id` | string | 예 | 고정 적용 정책 / gap_policies PK · bigint를 정밀도 손실 없이 문자열 전송 | collection_cycles.gap_policy_id |
| `collection_cycle_due_at` | string/null | 예 | 소명 제출 마감 / NULL · ISO 8601 시간대 포함 | collection_cycles.collection_cycle_due_at |
| `collection_cycle_status` | string | 예 | NOT_OPENED(아직 열지 않은 달)·OPEN·CLOSED(V7 CHECK, 12/3). CLOSED면 쓰기가 막히고(API-SY-05) NOT_OPENED면 쓰기·마감·재개가 막힌다 | collection_cycles.collection_cycle_status |
| `collection_cycle_closed_at` | string/null | 예 | 마감 시각. CLOSED일 때만 있다(V4 제약) · ISO 8601 시간대 포함 | collection_cycles.collection_cycle_closed_at |
| `closed_by_app_user_id` | string/null | 예 | 마감한 경영기획. 시드·예전 데이터로 마감된 회차는 null일 수 있다 · bigint를 정밀도 손실 없이 문자열 전송 | collection_cycles.closed_by_app_user_id |
| `collection_cycle_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | collection_cycles.collection_cycle_updated_at |
| `collection_cycle_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | collection_cycles.collection_cycle_row_version |

### CycleTarget

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `cycle_target_id` | string | 예 | 제출 대상 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | cycle_targets.cycle_target_id |
| `collection_cycle_id` | string | 예 | 수집 회차 / collection_cycles PK · bigint를 정밀도 손실 없이 문자열 전송 | cycle_targets.collection_cycle_id |
| `ledger_id` | string | 예 | 제출할 원장 / ledgers PK · bigint를 정밀도 손실 없이 문자열 전송 | cycle_targets.ledger_id |
| `cycle_target_requested_at` | string | 예 | 수집 시작 시각 · ISO 8601 시간대 포함 | cycle_targets.cycle_target_requested_at |

### GapComparison

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_comparison_id` | string | 예 | 비교 실행 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | gap_comparisons.gap_comparison_id |
| `cycle_target_id` | string | 예 | 월 회차와 원장 / cycle_targets PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_comparisons.cycle_target_id |
| `current_parse_run_id` | string | 예 | 신규 제출 파싱 실행 / parse_runs PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_comparisons.current_parse_run_id |
| `baseline_parse_run_id` | string | 예 | 비교 기준 승인 파싱 실행 / parse_runs PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_comparisons.baseline_parse_run_id |
| `gap_comparison_comparison_kind` | string | 예 | 계획 대비·추정 변경 두 종류 확정. 전송 코드 TBD(D-05). · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | gap_comparisons.gap_comparison_comparison_kind |
| `gap_comparison_engine_version` | string | 예 | 갭 계산 구현 버전 | gap_comparisons.gap_comparison_engine_version |
| `gap_comparison_created_at` | string | 예 | 비교 시각 · ISO 8601 시간대 포함 | gap_comparisons.gap_comparison_created_at |

### GapCell

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_cell_id` | string | 예 | 갭 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | gap_cells.gap_cell_id |
| `gap_comparison_id` | string | 예 | 비교 실행 / gap_comparisons PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_cells.gap_comparison_id |
| `baseline_cell_value_id` | string/null | 예 | 기준 셀 신규행이면 없음 / cell_values PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | gap_cells.baseline_cell_value_id |
| `current_cell_value_id` | string/null | 예 | 신규 셀 삭제행이면 없음 / cell_values PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | gap_cells.current_cell_value_id |
| `gap_cell_match_key` | string | 예 | 행 의미·기간·비교 키. 첨부1 줄 키는 FN-VE-03의 11/18 확정안을 따른다. 모호한 중복 행의 저장·집계 확정은 TBD(D-02). 행 번호로 확정하지 않음(AD-14) | gap_cells.gap_cell_match_key |
| `gap_cell_change_kind` | string | 예 | CHANGED ADDED REMOVED SIGN_CHANGED · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | gap_cells.gap_cell_change_kind |
| `gap_cell_delta_value` | string/null | 예 | 차이 금액 / NULL · 현재값−기준값, 천원 기준 Decimal 문자열(AD-09) | gap_cells.gap_cell_delta_value |
| `gap_cell_delta_rate` | string/null | 예 | 증감률 / NULL · 차이/기준값 절댓값. 기준값 0이면 NULL·금액 판정. MVP에서 음수·신규/삭제·부호 바뀜은 금액만 판정(11/16) | gap_cells.gap_cell_delta_rate |
| `gap_cell_exceeds_threshold` | boolean | 예 | 정책 임계 초과(>) 여부. 임계와 같은 값은 해당 기준에서 갭 아님(AD-08) | gap_cells.gap_cell_exceeds_threshold |

### Reason

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_reason_id` | string | 예 | 사유 묶음 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | gap_reasons.gap_reason_id |
| `document_version_id` | string | 예 | 해당 파일 버전 / document_versions PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_reasons.document_version_id |
| `app_user_id` | string | 예 | 최초 작성자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | gap_reasons.app_user_id |
| `gap_reason_created_at` | string | 예 | 생성 시각 · ISO 8601 시간대 포함 | gap_reasons.gap_reason_created_at |

### ReasonRevision

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_revision_id` | string | 예 | 사유 개정 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | reason_revisions.reason_revision_id |
| `gap_reason_id` | string | 예 | 사유 묶음 / gap_reasons PK · bigint를 정밀도 손실 없이 문자열 전송 | reason_revisions.gap_reason_id |
| `reason_revision_revision_no` | integer | 예 | 묶음 내 개정 번호 | reason_revisions.reason_revision_revision_no |
| `reason_revision_reason_kind` | string | 예 | 소명·소명 정리본 구분 확정. 전송 코드 TBD(D-17). · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | reason_revisions.reason_revision_reason_kind |
| `based_on_reason_revision_id` | string/null | 예 | 소명 정리본의 원문 소명 개정 / reason_revisions PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | reason_revisions.based_on_reason_revision_id |
| `reason_revision_content` | string | 예 | 조직 소명 또는 경영기획 소명 정리본 | reason_revisions.reason_revision_content |
| `app_user_id` | string | 예 | 작성자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | reason_revisions.app_user_id |
| `reason_revision_written_at` | string | 예 | 작성 시각 · ISO 8601 시간대 포함 | reason_revisions.reason_revision_written_at |
| `reason_revision_submitted_at` | string/null | 예 | 제출 시각 / NULL · ISO 8601 시간대 포함 | reason_revisions.reason_revision_submitted_at |
| `reason_revision_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | reason_revisions.reason_revision_updated_at |
| `reason_revision_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | reason_revisions.reason_revision_row_version |

### ReasonGap

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_gap_id` | string | 예 | 단일 행 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | reason_gaps.reason_gap_id |
| `reason_revision_id` | string | 예 | 사유 개정 / reason_revisions PK · bigint를 정밀도 손실 없이 문자열 전송 | reason_gaps.reason_revision_id |
| `gap_cell_id` | string | 예 | 설명하는 갭 / gap_cells PK · bigint를 정밀도 손실 없이 문자열 전송 | reason_gaps.gap_cell_id |

### ReviewEvent

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `review_event_id` | string | 예 | 판단 사건 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.review_event_id |
| `document_version_id` | string | 예 | 파일 버전 / document_versions PK · bigint를 정밀도 손실 없이 문자열 전송 | review_events.document_version_id |
| `parse_run_id` | string/null | 예 | 판단 당시 수치 실행 / 대체 사건은 없을 수 있음 / parse_runs PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | review_events.parse_run_id |
| `review_event_action` | string | 예 | SUBMIT APPROVE REJECT REVOKE SUPERSEDE 설계코드 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | review_events.review_event_action |
| `review_event_from_status` | string | 예 | 이전 업무 상태 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | review_events.review_event_from_status |
| `review_event_to_status` | string | 예 | 이후 업무 상태 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | review_events.review_event_to_status |
| `previous_approval_review_event_id` | string/null | 예 | 직전 현재 반영 승인 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | review_events.previous_approval_review_event_id |
| `revoked_review_event_id` | string/null | 예 | 철회 대상 승인 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | review_events.revoked_review_event_id |
| `review_event_review_comment` | string/null | 예 | 반려 사유 필수 / 철회 사유 필수 여부 미결 / NULL | review_events.review_event_review_comment |
| `app_user_id` | string | 예 | 판단자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | review_events.app_user_id |
| `review_event_acted_at` | string | 예 | 판단 시각 · ISO 8601 시간대 포함 | review_events.review_event_acted_at |

### ReviewReason

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `review_reason_id` | string | 예 | 단일 행 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | review_reasons.review_reason_id |
| `review_event_id` | string | 예 | 판단 사건 / review_events PK · bigint를 정밀도 손실 없이 문자열 전송 | review_reasons.review_event_id |
| `gap_reason_id` | string | 예 | 사유 묶음 / gap_reasons PK · bigint를 정밀도 손실 없이 문자열 전송 | review_reasons.gap_reason_id |
| `original_reason_revision_id` | string | 예 | 조직 원문 개정 / reason_revisions PK · bigint를 정밀도 손실 없이 문자열 전송 | review_reasons.original_reason_revision_id |
| `planning_reason_revision_id` | string/null | 예 | 경영기획 소명 개정 / reason_revisions PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | review_reasons.planning_reason_revision_id |

### AdjustmentSet

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `adjustment_set_id` | string | 예 | 전사 조정 개정 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | adjustment_sets.adjustment_set_id |
| `collection_cycle_id` | string | 예 | 월 회차 / collection_cycles PK · bigint를 정밀도 손실 없이 문자열 전송 | adjustment_sets.collection_cycle_id |
| `adjustment_set_revision_no` | integer | 예 | 회차 내 조정 개정 | adjustment_sets.adjustment_set_revision_no |
| `app_user_id` | string | 예 | 경영기획 입력자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | adjustment_sets.app_user_id |
| `adjustment_set_created_at` | string | 예 | 작성 시각 · ISO 8601 시간대 포함 | adjustment_sets.adjustment_set_created_at |

### AdjustmentItem

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `adjustment_item_id` | string | 예 | 조정 항목 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | adjustment_items.adjustment_item_id |
| `adjustment_set_id` | string | 예 | 전사 조정 개정 / adjustment_sets PK · bigint를 정밀도 손실 없이 문자열 전송 | adjustment_items.adjustment_set_id |
| `adjustment_item_period_month` | string | 예 | 적용 월 · API는 YYYY-MM, ERD date와 변환 | adjustment_items.adjustment_item_period_month |
| `adjustment_item_account_key` | string/null | 예 | 계정별 조정은 두지 않는다(11/9): 항상 NULL | adjustment_items.adjustment_item_account_key |
| `adjustment_item_amount` | string | 예 | 가감 금액 · 천원 기준 Decimal 문자열(AD-09). DB scale·반올림은 TBD(D-18) | adjustment_items.adjustment_item_amount |
| `adjustment_item_reason` | string | 예 | 조정 사유 | adjustment_items.adjustment_item_reason |

### Scenario

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario_id` | string | 예 | 시나리오 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.scenario_id |
| `collection_cycle_id` | string | 예 | 수집 회차 / collection_cycles PK · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.collection_cycle_id |
| `template_id` | string | 예 | 합산 대상 양식 / templates PK · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.template_id |
| `adjustment_set_id` | string/null | 예 | 저장 시점 해당 회차 최신 Contingency 개정(서버 기록) / adjustment_sets PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.adjustment_set_id |
| `scenario_name` | string | 예 | 시나리오 이름 | scenarios.scenario_name |
| `scenario_validity_status` | string | 예 | 유효성 표시 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | scenarios.scenario_validity_status |
| `app_user_id` | string | 예 | 저장자 / app_users PK · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.app_user_id |
| `scenario_created_at` | string | 예 | 스냅샷 시각 · ISO 8601 시간대 포함 | scenarios.scenario_created_at |
| `scenario_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | scenarios.scenario_updated_at |
| `scenario_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | scenarios.scenario_row_version |

### ScenarioVersion

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario_version_id` | string | 예 | 단일 행 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | scenario_versions.scenario_version_id |
| `scenario_id` | string | 예 | 전사 시나리오 / scenarios PK · bigint를 정밀도 손실 없이 문자열 전송 | scenario_versions.scenario_id |
| `ledger_id` | string | 예 | 조직별 원장 / ledgers PK · bigint를 정밀도 손실 없이 문자열 전송 | scenario_versions.ledger_id |
| `review_event_id` | string | 예 | 저장 시점 현재 반영 APPROVE 사건(서버 자동 기록, 사용자 선택 아님) / review_events PK · bigint를 정밀도 손실 없이 문자열 전송 | scenario_versions.review_event_id |

### Notification

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `notification_id` | string | 예 | 발송 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | notifications.notification_id |
| `document_version_id` | string/null | 예 | 안내 대상 버전 / document_versions PK. 회차·기획 제안 알림은 NULL 가능(V4) · bigint를 정밀도 손실 없이 문자열 전송 | notifications.document_version_id |
| `organization_member_id` | string/null | 예 | 조직 책임 정 또는 부 / organization_members PK. 경영기획 수신이면 NULL(V4, recipient_app_user_id 사용) · bigint를 정밀도 손실 없이 문자열 전송 | notifications.organization_member_id |
| `review_event_id` | string/null | 예 | 반려 등 원인 사건 / review_events PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | notifications.review_event_id |
| `app_user_id` | string/null | 예 | 수동 발송자 시스템이면 없음 / app_users PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | notifications.app_user_id |
| `notification_kind` | string | 예 | PING REMINDER REJECTED AGENT_PROPOSAL(제안 확정 요청, 부록 7.8) · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | notifications.notification_kind |
| `notification_status` | string | 예 | PENDING SENDING SENT FAILED · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | notifications.notification_status |
| `notification_attempt_count` | integer | 예 | 발송 시도 횟수 | notifications.notification_attempt_count |
| `notification_scheduled_at` | string | 예 | 발송 예정 시각 · ISO 8601 시간대 포함 | notifications.notification_scheduled_at |
| `notification_sent_at` | string/null | 예 | 실제 발송 시각 / NULL · ISO 8601 시간대 포함 | notifications.notification_sent_at |
| `gap_comparison_id` | string/null | 예 | 알림 원인 갭 비교 종류 / 묶음 발송 방식 미결 / gap_comparisons PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | notifications.gap_comparison_id |
| `notification_updated_at` | string | 예 | 최종 수정 시각 · ISO 8601 시간대 포함 | notifications.notification_updated_at |
| `notification_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | notifications.notification_row_version |

### AuditEvent

ERD 논리 설계 대응. 업무 정책이 미결인 필드는 description의 TBD를 따른다. 필드 존재와 null 허용을 구분한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `audit_event_id` | string | 예 | 감사 사건 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | audit_events.audit_event_id |
| `app_user_id` | string/null | 예 | 작업자 시스템이면 없음 / app_users PK / NULL · bigint를 정밀도 손실 없이 문자열 전송 | audit_events.app_user_id |
| `audit_event_action` | string | 예 | 업로드 설정 변경 등 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | audit_events.audit_event_action |
| `audit_event_target_type` | string | 예 | 감사 대상 종류 · ERD 영문 코드는 설계안이며 확정 enum 아님. TBD(D-04), 세부 담당 쟁점은 6장 참조 | audit_events.audit_event_target_type |
| `audit_event_target_key` | string | 예 | 대상 식별자 FK 아님 | audit_events.audit_event_target_key |
| `audit_event_redacted_detail` | object/null | 예 | 민감 내용 제외 변경 요약 / NULL · 물리 구조 미확정. 임의 하위 필드 없음. TBD(D-18) | audit_events.audit_event_redacted_detail |
| `audit_event_occurred_at` | string | 예 | 발생 시각 · ISO 8601 시간대 포함 | audit_events.audit_event_occurred_at |

### Meta



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `next_cursor` | string/null | 아니오 | 다음 페이지 커서; 끝이면 null. 정렬 안정성·상한 TBD(D-24) | 파생·전송 전용(저장 컬럼 없음) |

### Error



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `code` | string | 예 | 1.3 오류 표의 계약 코드 | 파생·전송 전용(저장 컬럼 없음) |
| `message` | string | 예 | 민감 원문을 포함하지 않는 오류 안내 | 파생·전송 전용(저장 컬럼 없음) |
| `details` | array<UploadBlockDetail> 또는 array<MissingReasonDetail> | `UPLOAD_BLOCKED` 또는 `REASON_INCOMPLETE`일 때 필수 | UPLOAD_BLOCKED는 위치별 오류 1~100건, REASON_INCOMPLETE는 누락된 기준 초과 갭마다 `{gap_cell_id}` 객체 한 건. 그 밖의 오류는 생략 | 파생·전송 전용(저장 컬럼 없음) |

### MissingReasonDetail

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_cell_id` | string | 예 | 소명이 누락된 기준 초과 갭의 ID · bigint를 문자열로 전송 | gap_cells.gap_cell_id |

### UploadBlockDetail

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `issue_type` | string | 예 | 차단 오류 유형 코드 | 파생·전송 전용 |
| `sheet` | string/null | 예 | 시트명. 위치가 특정되지 않으면 null | 파생·전송 전용 |
| `cell` | string/null | 예 | 셀 주소. 위치가 특정되지 않으면 null | 파생·전송 전용 |
| `message` | string | 예 | 해당 위치의 차단 사유 | 파생·전송 전용 |

### ErrorEnvelope



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `success` | false | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `data` | null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `error` | Error | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `meta` | Meta | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### Identity



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `user` | User | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `memberships` | array<Membership> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `organizations` | array<Organization> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### RoleAssignment



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `organization_id` | string | 예 | 담당 조직 / organizations PK · bigint를 정밀도 손실 없이 문자열 전송 | organization_members.organization_id |
| `organization_member_responsibility` | string | 예 | 책임 정은 PRIMARY, 책임 부는 BACKUP으로 전송한다(CELL-139). | organization_members.organization_member_responsibility |
| `organization_member_active` | boolean | 예 | 현재 배정 여부 | organization_members.organization_member_active |
| `organization_member_row_version` | integer | 아니오 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | organization_members.organization_member_row_version |

### UserAssignmentInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `app_user_role` | string | 예 | 역할은 조직 담당자·경영기획 담당자 두 종류만 확정. 전송 코드 TBD(D-20). | app_users.app_user_role |
| `app_user_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | app_users.app_user_row_version |
| `memberships` | array<RoleAssignment> | 예 | 담당 조직 추가·해제. 기존 배정은 row_version 필수; 해제는 active=false. 누락 항목 암묵 삭제 없음 | 파생 조회; 하위 스키마 ERD 대응 참조 |

### TemplateDetail



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `template` | Template | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `revision` | TemplateRevision | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `reference_codes` | array<ReferenceCode> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### UploadInput

합성 파일만 예시. 경계 월 허용 범위·코멘트 필수 여부는 근거 미결이므로 고정하지 않음.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `file` | string | 예 | 현재 `.xlsx`를 받으며 손상 여부를 검사한다. 운영 허용 크기·암호 파일은 TBD(D-24), 원본 확보·.xlsb 변환은 TBD(Q-C5·Q-I1)다. | file_assets; S3 원본 |
| `ledger_id` | string | 예 | 선택 원장. 첨부1·2·3의 업로드·열람에 동일한 원장 접근 범위를 적용한다(D-20) · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.ledger_id |
| `template_id` | string | 예 | 선택 양식. 원장의 template_id와 같아야 함. 수동/자동 판별 TBD(C-06) · bigint를 정밀도 손실 없이 문자열 전송 | ledgers.template_id |
| `document_version_upload_comment` | string | 아니오 | 파일 전체 생성 사유 | document_versions.document_version_upload_comment |
| `document_version_actual_through_month` | integer | 아니오 | 첨부1 제출 지정 경계 월; 생략 시 머리글에서 읽음. 12/4부터 화면은 보내지 않는다(FR-M1-07, QA #14). 받으면 월별 회신은 회차 월과 같아야 하며 다르면 422(D-18, 12/3) | document_versions.document_version_actual_through_month |
| `cycle_target_id` | string | 아니오 | 첨부1 기준선용 파일은 생략하고, 기준선 승인 후 월별 회신에는 같은 원장·계획 연도의 열린 회차 제출 대상을 지정한다. 첨부2·3은 지정한 경우에 원장·계획 연도·열린 회차를 확인한다. 제출 대상이 0건이거나 복수일 때의 처리는 TBD(D-14) · bigint를 정밀도 손실 없이 문자열 전송 | document_versions.cycle_target_id |

### UploadResult



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `parse_run` | ParseRun | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### Recognition



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run` | ParseRun | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `template_revision_id` | string | 예 | 사용한 규칙 개정 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.template_revision_id |
| `recognition_rate` | string/null | 예 | BE가 확정한 칸 수를 월별 직접 입력 금액 후보 칸 수로 나눈 비율(FR-M1-09, D-08). 후보 칸이 없으면 null | parse_runs 두 count 파생 |
| `issues` | array<ParseIssue> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### Grid



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | string | 예 | 원본 열람으로 연결할 버전 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.document_version_id |
| `parse_run_id` | string | 예 | 이 페이지의 고정 실행 · bigint를 정밀도 손실 없이 문자열 전송 | parse_runs.parse_run_id |
| `sheets` | array<Sheet> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### Lineage



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `versions` | array<Version> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `review_events` | array<ReviewEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `files` | array<FileAsset> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### ApprovedView



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `review_event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `parse_run` | ParseRun | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### Difference



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `left_cell` | Cell / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `right_cell` | Cell / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `delta` | string/null | 예 | 두 값 차이의 Decimal 문자열. 결측을 0으로 채우지 않음. 원장이 다른 버전 사이 항목 대응 TBD(D-02), 잔여 계산 규칙 TBD(D-05) | cell_values 두 실행의 파생 |

### GapView



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `comparisons` | array<GapComparison> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gaps` | array<GapCell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `issues` | array<ParseIssue> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### PolicyView



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `current_cycle` | Cycle | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `current_policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `planned_policy` | GapPolicy / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### PolicyInput

두 기준 모두 설정 가능. OR은 팀결정, 경계는 초과(>), 기준값 0은 금액만 적용. 임계값은 사용자 설정, MVP 예외는 금액 판정, 비교 키·금액 임계 비활성 시 처리는 미결(11/16, GD-26). 값을 추정해 보충하지 않음.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `gap_policy_rate_threshold` | string/null | 아니오 | 증감률 임계값 / NULL · 비율 Decimal 문자열. 기준값 절댓값 분모·초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(D-05) | gap_policies.gap_policy_rate_threshold |
| `gap_policy_amount_threshold` | string/null | 아니오 | 금액 임계값 / NULL · 천원 기준 Decimal 문자열. 초과(>) 경계. 값은 사용자 설정이며 허용 입력 범위는 미결(Q-C7, GQ-1) | gap_policies.gap_policy_amount_threshold |
| `gap_policy_threshold_operator` | string | 아니오 | 활성 기준 결합. OR은 팀결정이며 AND/OR 전송 가능성과 구분한다. 기준값 0 등 비율 제외 시 금액만 적용(AD-05·08) | gap_policies.gap_policy_threshold_operator |

### GapOverview

금액 합계 없음. 셀 수는 ID를 구별해 화면 산출. 판정 단위 TBD(D-16)。

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `comparisons` | array<GapComparison> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gaps` | array<GapCell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### Details



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `contributions` | array<Contribution> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `cells` | array<Cell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `rows` | array<DataRow> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### ReasonInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_revision_content` | string | 예 | 조직 담당자의 소명 글(최대 2,000자) | reason_revisions.reason_revision_content |
| `gap_cell_ids` | array<string> | 예 | 해당 버전의 기준 초과 갭. 다른 소명의 최신 개정에 연결된 셀과 기준 미만 셀은 연결할 수 없다(D-17). 금액 입력 없음 | 파생 조회; 하위 스키마 ERD 대응 참조 |

### AccountAmount



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `data_row_account_key` | string/null | 예 | 계정 | data_rows.data_row_account_key |
| `amount` | string/null | 예 | 계정별 자동 금액 요약. 원값/차액·중복 규칙 미결이면 null. TBD(D-06), TBD(D-17) | reason_gaps → gap_cells → cell_values 파생 |

### ReasonView



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason` | Reason | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `revisions` | array<ReasonRevision> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `links` | array<ReasonGap> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `account_amounts` | array<AccountAmount> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### SubmitInput

요청의 `reason_revision_ids`가 해당 버전의 모든 기준 초과 계획 대비·추정 변경 갭을 포함해야 한다. 누락 시 409 REASON_INCOMPLETE.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `reason_revision_ids` | array<string> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

### PlanningInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `based_on_reason_revision_id` | string | 예 | 기본값으로 불러온 원문 개정 · bigint를 정밀도 손실 없이 문자열 전송 | reason_revisions.based_on_reason_revision_id |
| `reason_revision_content` | string | 예 | 경영기획 소명 정리본(최대 2,000자). 원문은 보존 | reason_revisions.reason_revision_content |

### ApprovalInput

파일 전체 승인. 첨부1 원장의 회차 없는 첫 기준선용 파일의 승인으로 고정 계획 기준선을 연결한다(CELL-138). 기준선 승인 철회는 TBD(D-14)다. 임의 is_plan_baseline 필드 없음.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run_id` | string | 예 | 승인할 수치 실행; 버전과 일치 검사 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.parse_run_id |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

### RejectionInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `parse_run_id` | string | 예 | 대상 수치 실행 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.parse_run_id |
| `review_event_review_comment` | string | 예 | 반려 사유 필수 | review_events.review_event_review_comment |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

### RevokeInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `revoked_review_event_id` | string | 예 | 같은 버전의 철회 대상 승인 사건 · bigint를 정밀도 손실 없이 문자열 전송 | review_events.revoked_review_event_id |
| `review_event_review_comment` | string | 아니오 | 철회 사유는 선택. 필수로 강제하지 않음 | review_events.review_event_review_comment |
| `document_version_row_version` | integer | 예 | 화면이 읽은 버전의 row_version. 다르면 CONFLICT(409) | document_versions.document_version_row_version |

### ReviewResult



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `event` | ReviewEvent | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### ReviewHistory



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `events` | array<ReviewEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `reasons` | array<ReviewReason> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### PingInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `document_version_id` | string | 예 | 첨부1 대상 버전. 해당 조직 책임 정·부는 서버에서 결정 · bigint를 정밀도 손실 없이 문자열 전송 | notifications.document_version_id |

### RecipientInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `organization_member_id` | string | 예 | 담당 배정 식별자 · bigint를 정밀도 손실 없이 문자열 전송 | organization_members.organization_member_id |
| `organization_member_receive_ping` | boolean | 예 | Ping 수신 여부 | organization_members.organization_member_receive_ping |
| `organization_member_row_version` | integer | 예 | 낙관적 잠금 버전. 수정마다 1 증가, 다르면 저장 거부 | organization_members.organization_member_row_version |

### PingSettingsInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `recipients` | array<RecipientInput> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gap_policy_ping_rules` | object | 예 | 리마인드 일수. 선택 키는 remind_after_days(Ping 후)와 remind_before_due_days(회차 마감 전)다. 각 키는 0~60 정수 하나 또는 중복 없는 정수 목록(최대 7개)을 받는다. 키 생략·null·빈 목록은 해당 종류를 비활성화한다. 기본값은 없다. 저장 후 1시간 안에 열린 회차에 공통 적용한다(CELL-204·206). | gap_policies.gap_policy_ping_rules |

### PingSettings



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `memberships` | array<Membership> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `policy` | GapPolicy | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `audit_events` | array<AuditEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### UsedVersion



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `review_event` | ReviewEvent / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `version` | Version / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### AggregateValue



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `period_month` | string | 예 | 조회 월 YYYY-MM | cell_values 기간 파생 |
| `account_key` | string/null | 예 | 집계 계정 TBD(D-19) | data_rows.data_row_account_key |
| `value_type` | string/null | 예 | PLAN·ACTUAL·ESTIMATE 구분. 같은 월·계정도 값 유형별로 별도 행. 월별 전사 Contingency 행은 null | cell_values.cell_value_value_type 파생; Contingency 행은 null |
| `approved_amount` | string/null | 예 | 조직 승인분 Decimal 문자열. 미승인 새 제출로 교체하지 않음 | cell_values 승인 사건별 파생 |
| `adjustment_amount` | string/null | 예 | 별도 Contingency Decimal 문자열 | adjustment_items.adjustment_item_amount 합산 |
| `total_amount` | string/null | 예 | 승인분+조정분 Decimal 문자열. 중복 합산 규칙 TBD(D-19) | 계산값 |

### Aggregate



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `used_versions` | array<UsedVersion> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `values` | array<AggregateValue> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `adjustment_set` | AdjustmentSet / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `organization_values` | array<OrganizationValue> | 아니오 | UI-13 조직별 월별 승인값. 원장 × 월 × 계정 × 값 유형으로 반환하며 values와 동일한 account_key·period_month 조건을 적용한다. Contingency는 제외한다. 필드가 없으면 FE는 합계 줄만 표시한다(CELL-202) | ledgers·data_rows·cell_values의 승인 사건별 파생 |

#### OrganizationValue

| 필드 | 타입 | 필수 | 설명·ERD 대응 |
| --- | --- | --- | --- |
| `ledger_id` | string | 예 | 조직 원장 ID(ledgers.ledger_id) |
| `period_month` | string | 예 | 조회 월 YYYY-MM |
| `account_key` | string/null | 예 | 집계 계정(data_rows.data_row_account_key), 묶음 규칙은 TBD(D-19) |
| `value_type` | string | 예 | PLAN·ACTUAL·ESTIMATE(cell_values.cell_value_value_type) |
| `approved_amount` | string/null | 예 | 조직 승인분 Decimal 문자열 |

### ConsolidatedValue



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `period_month` | string | 예 | 조회 월 YYYY-MM | cell_values 기간 파생 |
| `account_key` | string/null | 예 | 집계 계정 TBD(D-19) | data_rows.data_row_account_key |
| `value_type` | string/null | 예 | PLAN·ACTUAL·ESTIMATE 구분. 같은 월·계정도 값 유형별로 별도 행 | cell_values.cell_value_value_type 파생 |
| `separate_amount` | string/null | 예 | 별도: 조직 승인분 합산 Decimal 문자열(자회사 제외, Contingency 미포함) | cell_values 승인 사건별 파생 |
| `subsidiary_amount` | string/null | 예 | 자회사(첨부2) 합산 Decimal 문자열 | cell_values 파생 |
| `consolidated_amount` | string/null | 예 | 연결: 별도+자회사 단순 합산 Decimal 문자열. 내부거래 소거 전 | 계산값 |

### AdjustmentItemInput

월별 전사 총액만 입력한다(11/9, 계정별 아님). account_key 입력 없음. 금액은 양수·0·음수 허용.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `adjustment_item_period_month` | string | 예 | 적용 월 · API는 YYYY-MM, ERD date와 변환 | adjustment_items.adjustment_item_period_month |
| `adjustment_item_amount` | string | 예 | 가감 금액 · 천원 기준 Decimal 문자열(AD-09). DB scale·반올림은 TBD(D-18) | adjustment_items.adjustment_item_amount |
| `adjustment_item_reason` | string | 예 | 조정 사유 | adjustment_items.adjustment_item_reason |

### AdjustmentInput



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `items` | array<AdjustmentItemInput> | 예 | 월별 조정 개정 전체 구성. 항목 추가·수정 모두 새 개정; 조직 수치 편집 아님 | 파생 조회; 하위 스키마 ERD 대응 참조 |

### Adjustment



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `set` | AdjustmentSet | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `items` | array<AdjustmentItem> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### ScenarioInput

원장별 버전·Contingency 개정 선택 입력 없음(11/9). 저장 시점 현재 상태를 서버가 기록한다.


| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario_name` | string | 예 | 이름 붙여 저장 | scenarios.scenario_name |
| `collection_cycle_id` | string | 예 | 대상 회차 · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.collection_cycle_id |
| `template_id` | string | 예 | 첨부1 양식만 · bigint를 정밀도 손실 없이 문자열 전송 | scenarios.template_id |

### ScenarioView



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `scenario` | Scenario | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `versions` | array<ScenarioVersion> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `adjustment` | Adjustment / null | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `aggregate` | Aggregate | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |

### ScenarioDifference



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `left` | ScenarioView | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `right` | ScenarioView | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `differences` | array<AggregateValue> | 예 | 각 amount는 오른쪽-왼쪽; 승인 조직분과 조정분을 별도로 비교 | 파생 조회; 하위 스키마 ERD 대응 참조 |

### ExportInput

출력 단위는 TBD(D-07). 조직별/전사/시나리오를 임의 enum으로 확정하지 않음. Contingency 제외.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `review_event_ids` | array<string> | 예 | 승인본만. 대상 범위 확정 전 출력 불가. TBD(D-07) | 파생 조회; 하위 스키마 ERD 대응 참조 |

### Submission

파일 없는 대상은 versions=[]; 미제출을 파일 상태로 저장하지 않음. 대체됨은 검토 큐 제외·이력 조회 가능.

TBD(Q-T8). `Submission` 응답은 갭 비교 여부를 제공하지 않는다. 회차에 연결된 검토 대기 버전이 검토 요청 전이고 `gaps`가 비어 있으면 현재 목록은 갭 계산 전도 기준 초과 갭 0건으로 보고 검토 큐로 표시할 수 있다. 서버의 쓰기 API는 갭 계산 전을 별도로 판단한다.

| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `target` | CycleTarget | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `ledger` | Ledger | 예 | 공통 스키마 참조 | 공통 스키마의 ERD 대응 참조 |
| `versions` | array<Version> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `review_events` | array<ReviewEvent> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `reasons` | array<ReasonView> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `gaps` | array<GapCell> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |
| `notifications` | array<Notification> | 예 |  | 파생 조회; 하위 스키마 ERD 대응 참조 |

### Metric



| 필드 | 타입 | 필수 | 설명 | ERD 대응 |
| --- | --- | --- | --- | --- |
| `dataset_id` | string | 예 | 합성 데이터셋 식별자 | MVP 결과 파일; 통합 이후 MLflow; ERD 테이블 없음 |
| `mlflow_run_id` | string/null | 예 | MLflow 측정 실행. MVP 기간에는 null, 통합 이후 연동. 로컬 측정 회차 ID로 대체하지 않음 | MVP 통합 이후 MLflow |
| `metric_name` | string | 예 | `recognition_rate`(인식률), `read_accuracy`(칸 단위 판독 정확도), `unit_conversion_accuracy`(단위 변환 정확도), `negative_conversion_accuracy`(음수 변환 정확도) 4종 | MVP 결과 파일; 통합 이후 MLflow |
| `template_id` | string/null | 예 | 실제 대응 양식 ID가 있으면 bigint 문자열. 양식 미연결 집계는 null | templates.template_id |
| `document_version_id` | string/null | 예 | 실제 대응 버전 ID가 있으면 bigint 문자열. 단일 버전 미연결 집계는 null | document_versions.document_version_id |
| `numerator` | integer/null | 예 | 인식률은 후보 중 BE가 확정한 칸 수. 판독·단위 변환·음수 변환 정확도는 기존 정답표와 일치한 칸 수 | MVP 결과 파일; 통합 이후 MLflow |
| `denominator` | integer/null | 예 | 인식률은 FR-M1-09의 후보 칸 수. 판독·단위 변환·음수 변환 정확도는 기존 정답표를 기준으로 센 대상 칸 수 | MVP 결과 파일; 통합 이후 MLflow |
| `ratio` | string/null | 예 | 비율 Decimal 문자열. no_case·unmeasured는 null이며 0%로 바꾸지 않는다. reference는 참고 비율이며 실측과 구분. 목표값 없음 | 결과 파일 측정값 파생; 통합 이후 MLflow |
| `measured_at` | string | 예 | 측정 시각 | MVP 결과 파일; 통합 이후 MLflow |
| `status` | string | 예 | measured(실측), no_case(해당 사례 없음), unmeasured(미측정), reference(참고값). 사례 없음·미측정은 0%와 구분 | MVP 결과 파일; ERD 테이블 없음 |
| `note` | string/null | 예 | 측정 조건·제약 또는 사례 없음·미측정·참고값의 설명. 없으면 null | MVP 결과 파일; ERD 테이블 없음 |

## 5. 추적표

### 5.1 FN → API

| FN | API / 비 API 이유 |
| --- | --- |
| FN-UP-01 양식 구분과 파일 업로드 | API-UP-01, API-UP-03, API-VE-01 |
| FN-UP-02 양식 설정 관리 | API-UP-01, API-UP-02 |
| FN-UP-04 수치 추출·정규화·적재 | API-UP-03, API-UP-04 |
| FN-UP-05 인식률·확인 필요 칸 표시 | API-UP-03, API-UP-04 |
| FN-UP-06 원본과 파싱 결과 확인 | API-UP-05, API-UP-06 |
| FN-VE-01 원장·제출 버전과 계보 보관 | API-UP-03, API-VE-01, API-VE-02 |
| FN-VE-02 계획 기준선·승인본 조회 | API-VE-03, API-VE-04, API-RV-02 |
| FN-VE-03 선택한 두 버전 비교 | API-VE-05 |
| FN-GP-01 계획 대비·추정 변경 갭 탐지 | API-GP-01 |
| FN-GP-02 갭 기준 설정 | API-GP-02, API-GP-03 |
| FN-GP-03 갭·소명 모아 보기와 세부 추적 | API-GP-04, API-GP-05, API-GP-06 |
| FN-RS-01 갭 셀 선택과 소명 작성 | API-RS-01, API-RS-02, API-RS-03 |
| FN-RS-02 소명 제출과 검토 요청 | API-RS-04, API-SY-02 |
| FN-RV-01 숫자·소명 검토와 소명 정리 | API-RS-01, API-RV-01 |
| FN-RV-02 파일 전체 승인 | API-RV-02 |
| FN-RV-03 반려와 재제출 | API-RV-03 |
| FN-RV-04 확인 필요 칸 경고와 현재 반영 버전 표시 | API-UP-04, API-VE-02 |
| FN-RV-05 승인 철회 | API-RV-04 |
| FN-NT-01 자동·수동 Ping과 반려 알림 | API-RV-03, API-NT-01, API-NT-02, API-NT-03, API-SY-02 |
| FN-NT-02 소명·검토 요청 리마인드 | API-NT-02, API-NT-03, API-SY-02 |
| FN-AG-01 승인본 전사 집계·적용 버전 확인 | API-AG-01 |
| FN-AG-02 Contingency 별도 관리 연계 | API-AG-01, API-AG-02, API-AG-03 |
| FN-AG-03 전사 시나리오 저장·비교 | API-AG-04, API-AG-05, API-AG-06, API-AG-07 |
| FN-AG-04 승인 수치 .xlsx 내보내기 | API-AG-08 |
| FN-AG-05 연결 합산(내부거래 소거 전) | API-AG-09 |
| FN-AI-01 기준 승인본 숫자 질의·버전 비교 | 고도화; 7장 부록만, YAML 제외 |
| FN-AI-02 소명·근거 글 검색과 요약 | 고도화; 7장 부록만, YAML 제외 |
| FN-SY-01 로그인과 역할·조직 지정 | API-AUTH-01, API-AUTH-02, API-AUTH-03, API-AUTH-04, API-AUTH-05, API-AUTH-06, API-AUTH-07, API-AUTH-08, API-AUTH-10 |
| FN-SY-02 제출 현황·현재 반영본 확인 | API-SY-01, API-SY-02 |
| FN-SY-03 원본 보관·근거 열람 | API-UP-03, API-UP-06, API-SY-03 |
| FN-SY-04 검토·설정·처리 감사 이력 | API-AUTH-05, API-AUTH-07, API-AUTH-10, API-UP-03, API-GP-03, API-RS-02, API-RS-03, API-RS-04, API-RV-01, API-RV-02, API-RV-03, API-RV-04, API-NT-02, API-NT-03, API-AG-03, API-AG-05, API-SY-04 |
| FN-SY-05 문서 관련 데이터 보호 | 모든 API 권한·암호화 경계 및 내부 구현 요구; 별도 보호 설정/복호화 API 없음 |
| FN-QA-01 합성 데이터·정답표 준비 | 합성 데이터·정답표 준비는 개발 도구/수기 검증, 서비스 실행 API 근거 없음 |
| FN-QA-02 평가 지표·실험 기록과 결과 제시 | API-QA-01 |

FN-UP-03은 폐기 번호. FN-UP-02의 작성·확인·저장은 사람이 설정을 추가한다는 요구이나 공개 쓰기 API/화면 여부는 미결이므로 초기 설정/배포 수단을 정한 뒤 계약화한다. FN-UP-04 정규화·적재는 API-UP-03 내부 실행, FN-GP-01 계산은 내부 실행+API-GP-01 조회, FN-NT-01/02 자동 발송은 내부 실행+설정/현황 API로 연결한다. 운영 재처리·평가 실행·공개 감사 열람 API는 근거 없어 제외한다.

### 5.2 ERD 테이블 → API

| 테이블 | API / 처리 경계 |
| --- | --- |
| `organizations` | API-AUTH-03, API-AUTH-04, API-AUTH-05, API-AUTH-06, API-AUTH-10, API-VE-01 |
| `app_users` | API-AUTH-01, API-AUTH-02, API-AUTH-03, API-AUTH-04, API-AUTH-05, API-AUTH-07, API-AUTH-10 |
| `organization_members` | API-AUTH-02, API-AUTH-03, API-AUTH-04, API-AUTH-05, API-AUTH-06, API-AUTH-10, API-NT-01, API-NT-02, API-NT-03 |
| `file_assets` | API-UP-03, API-VE-02, API-AG-08, API-SY-03 |
| `templates` | API-UP-01, API-UP-02, API-VE-01 |
| `template_revisions` | API-UP-02, API-UP-04, API-AG-08 |
| `reference_codes` | API-UP-02 |
| `ledgers` | API-UP-03, API-VE-01, API-VE-02, API-VE-04, API-RV-02, API-RV-04, API-AG-01, API-AG-09, API-SY-01, API-SY-02 |
| `document_versions` | API-UP-03, API-UP-04, API-VE-02, API-VE-03, API-VE-04, API-VE-05, API-GP-01, API-RS-04, API-RV-02, API-RV-03, API-RV-04, API-SY-02, API-SY-03 |
| `parse_runs` | API-UP-03, API-UP-04, API-UP-05, API-UP-06, API-VE-04 |
| `version_sheets` | API-UP-03, API-UP-05, API-UP-06 |
| `data_rows` | API-UP-03, API-UP-05, API-UP-06, API-VE-05, API-GP-04, API-GP-05, API-AG-01, API-AG-09 |
| `cell_values` | API-UP-03, API-UP-05, API-UP-06, API-VE-05, API-GP-04, API-GP-05, API-RS-01, API-AG-01, API-AG-07, API-AG-08, API-AG-09 |
| `cell_contributions` | API-GP-05 |
| `parse_issues` | API-UP-03, API-UP-04, API-GP-01 |
| `gap_policies` | API-GP-01, API-GP-02, API-GP-03, API-NT-02, API-NT-03 |
| `collection_cycles` | API-GP-02, API-GP-03, API-SY-01, API-SY-02 |
| `cycle_targets` | API-SY-01, API-SY-02 |
| `gap_comparisons` | API-GP-01, API-GP-04, API-NT-01 |
| `gap_cells` | API-GP-01, API-GP-04, API-GP-06, API-RS-01, API-SY-02 |
| `gap_reasons` | API-GP-06, API-RS-01, API-RS-02, API-RS-03, API-RV-01, API-SY-02 |
| `reason_revisions` | API-GP-06, API-RS-01, API-RS-02, API-RS-03, API-RS-04, API-RV-01, API-SY-02 |
| `reason_gaps` | API-GP-06, API-RS-01, API-RS-02, API-RS-03, API-RV-01, API-SY-02 |
| `review_events` | API-UP-03, API-VE-02, API-VE-03, API-VE-04, API-RS-04, API-RV-02, API-RV-03, API-RV-04, API-AG-01, API-AG-05, API-AG-06, API-AG-07, API-AG-08, API-AG-09, API-SY-02, API-SY-04 |
| `review_reasons` | API-RS-04, API-RV-02, API-SY-04 |
| `adjustment_sets` | API-AG-01, API-AG-02, API-AG-03, API-AG-05, API-AG-06, API-AG-07 |
| `adjustment_items` | API-AG-01, API-AG-02, API-AG-03, API-AG-06, API-AG-07 |
| `scenarios` | API-RV-04, API-AG-04, API-AG-05, API-AG-06, API-AG-07 |
| `scenario_versions` | API-AG-05, API-AG-06, API-AG-07 |
| `notifications` | API-RV-03, API-NT-01, API-SY-02 |
| `audit_events` | API-AUTH-05, API-AUTH-07, API-AUTH-10, API-UP-03, API-GP-03, API-RS-02, API-RS-03, API-RS-04, API-RV-01, API-RV-02, API-RV-03, API-RV-04, API-NT-02, API-NT-03, API-AG-03, API-AG-05, API-AG-08 |
| `search_documents` | 고도화 검색 전용. MVP API 없음(7장) |

### 5.3 UI → API

| UI | API / 단계 |
| --- | --- |
| UI-01 | API-AUTH-01, API-AUTH-02, API-AUTH-03 |
| UI-02 | API-AUTH-04, API-AUTH-05, API-AUTH-06, API-AUTH-07, API-AUTH-10 |
| UI-03 | API-AUTH-06, API-UP-01, API-UP-03, API-UP-04, API-VE-01 |
| UI-04 | API-UP-01, API-UP-02, API-UP-04, API-UP-05, API-UP-06, API-SY-03 |
| UI-05 | API-AUTH-06, API-UP-04, API-VE-01, API-VE-02, API-VE-03, API-VE-04, API-RV-02, API-SY-03, API-SY-04 |
| UI-06 | API-UP-05, API-UP-06, API-VE-01, API-VE-03, API-VE-04, API-SY-03 |
| UI-07 | API-UP-06, API-VE-02, API-VE-05, API-SY-03 |
| UI-08 | API-QA-01 |
| UI-09 | API-AUTH-06, API-RS-04, API-NT-01, API-SY-01, API-SY-02, API-SY-04 |
| UI-10 | API-UP-04, API-UP-05, API-UP-06, API-GP-01, API-RS-01, API-RS-02, API-RS-03, API-RS-04, API-SY-03 |
| UI-11 | API-UP-04, API-UP-05, API-UP-06, API-GP-01, API-RS-01, API-RV-01, API-RV-02, API-RV-03, API-RV-04, API-SY-03, API-SY-04 |
| UI-12 | API-UP-05, API-UP-06, API-GP-04, API-GP-05, API-GP-06, API-SY-01 |
| UI-13 | API-AG-01, API-AG-02, API-AG-03, API-AG-05, API-AG-08, API-AG-09, API-SY-01 |
| UI-14 | API-AG-02, API-AG-04, API-AG-05, API-AG-06, API-AG-07, API-SY-01 |
| UI-15 | API-AUTH-06, API-GP-02, API-GP-03, API-NT-02, API-NT-03, API-SY-01 |
| UI-16 | API-AX-01~11(고도화, 부록 7.1·7.8) |
| UI-17 | API-NT-06·07 |
| UI-18 | API-GP-07·08, API-AX-07·09 (API-GP-09 화면 연결 대기) |
| API-NT-06 | GET `/api/v1/notifications/inbox`. 선택 `unread_only`(boolean, 기본 false) | HTTP 200. 발송 예정 시각이 도래한 알림을 예정 시각·ID 내림차순으로 반환한다. 페이지를 나누지 않으며 `meta.next_cursor`는 null이다. |
| API-NT-07 | POST `/api/v1/notifications/inbox/read`. 본문 `organization_id`(필수 bigint 문자열) | HTTP 200. 해당 조직의 본인 미읽음 알림에 읽은 시각을 기록하고 `data.read_count`(integer)를 반환한다. 대상이 없거나 모두 읽었으면 0, 조직 ID가 없으면 400 INVALID_REQUEST다. |

CP-01은 서버 동작 없는 공용 화면 부품이며 포함 화면이 API-UP-05/06, API-GP-01, API-RS-01을 재사용한다. 자체 신규 API 없음.

## 6. 미결·확인 필요

ID는 원천 질문을 보존한다. 표의 영향은 영역 내 관련 API에 적용하며 구체 연결은 각 상세 미결을 함께 본다. 원천 C/R 쟁점은 기존 D/Q에 교차 연결하며 신규 결정으로 바꾸지 않는다.

| ID | 내용 | 영향 API 영역 | 근거 |
| --- | --- | --- | --- |
| TBD(D-20) | CELL-139로 책임 정·부 전송 코드(PRIMARY·BACKUP), 양식 설정 조회 전용, 첨부1·2·3의 동일한 원장 접근 범위, 직접 올린 파일의 조직 소명, 업로더 본인의 소명 정리 MVP 미지원(409 DECISION_REQUIRED), 경영기획 자기 역할 변경 허용을 확정했다. 수동 Ping은 11/30 PM 결정(PR #497)으로 자동 Ping 규칙에 맞춰 경영기획이 직접 올린 파일에도 허용한다. 검증 결과는 경영기획 전용이며 최초 경영기획 지정(CELL-133)과 자기 승인·반려 금지(SELF_REVIEW_FORBIDDEN)는 유지한다. AX 부서 Agent는 자기 조직의 소명 전·반려본 갭을 조회한다(CELL-183) | API-AUTH-*, API-UP-*, API-VE-*, API-RV-*, API-RS-*, API-SY-* | P 3장·M8, FN-SY-01; C-06/C-08은 이 쟁점에 연결 |
| TBD(D-04) | 11/24 확정은 소명 전 판정, 검토 요청과 큐 조건, 큐에서만 정리본 작성·승인·반려, 큐에서 조직 소명 작성·수정 불가다. 최초 요청은 검토 대기를 유지하고 FR-M3-14를 충족하는 최신 반려본의 재요청 수락은 `REJECTED` → `PENDING_REVIEW`로 전이한다. 나머지 상태 코드·전이는 미결이다 | API-RS-*, API-RV-*, API-SY-*, API-UP-* | P M2-1·M3, FR-M3-14·17~19, Q-C13(11/24 확정·11/25 보완) |
| TBD(D-12) | 오래된 제출 승인 순서·최신 승인 선정. 동시 처리는 11/9 결정(원장 단위 잠금 + row_version, 1.4)으로 닫힘 | API-UP-*, API-RV-*, API-AG-* | FN-VE-01/RV-02; ERD README 9장 |
| TBD(D-05) | 갭 두 종류 전송 코드·금액/증감률 결합·분모·경계·0/신규/삭제/부호 | API-GP-*, API-VE-* | P M2-4~7; FR-M2-10~12 |
| TBD(Q-C7) | 실제 갭 기준값 미결. 비율/금액 기본값 없음 | API-GP-* | P M2-6; 질문사항 |
| TBD(D-14) | 회차 생성과 마감·재개 이외의 관리 범위(초기 등록은 CELL-137), 제출 대상이 0건이거나 복수일 때의 처리, as_of 의미(현재 409 DECISION_REQUIRED), 원장 연도 경계, 다음 회차 생성 시 새 갭 기준을 연결하는 절차, 기준선 승인 철회. 구현된 마감·재개 전송 계약은 API-SY-05·06을 참조한다. 기준선·월별 회신 귀속, 닫힌 회차 거부·열린 회차의 지연 제출은 MVP 확정(CELL-138, API-UP-03) | API-VE-*, API-UP-*, API-GP-*, API-NT-*, API-AG-*, API-SY-*, API-RV-* | P 5장 1단계·M2-3; FN 9장 |
| TBD(D-03) | 옛 승인 철회·후속 버전 영향은 미결. 허용된 현재 승인 철회 시 포인터 복귀와 마감 회차 재개는 확정(PR #667). 저장 시나리오는 저장 시점 스냅샷 유지(11/9) | API-RV-*, API-AG-*, API-VE-* | P M3-11; ERD README 5·6장 |
| TBD(D-02) | 원장이 다른 버전 사이 항목 대응과 모호한 중복 행의 저장·집계 확정 | API-VE-*, API-GP-* | P M2-9; DR-02 |
| TBD(D-16) | 세부/요약·연간/월 탐지 단위·중복 합산; UI-12 금액 합계는 근거 없어 미제공 | API-GP-*, API-SY-* | P M2-10; FR-M2-09·16; 화면 6장 |
| TBD(D-06) | 소명 계정별 요약 금액 원값/차액·상쇄·두 갭 중복 | API-RS-*, API-RV-*, API-GP-* | P M3-6; FR-M3-08 |
| TBD(D-17) | 다중 소명·개정·승인 시점 고정, 새 버전으로의 자동 승계. 전체 선택 범위는 UI-10에서 확정(11/25) | API-RS-*, API-RV-*, API-GP-* | P M3-4·9, FN-RS/RV, R-04·05 |
| TBD(Q-T8) | 제출 현황에서 갭 계산 전과 기준 초과 갭 0건을 구분하는 방식 | API-SY-02, Submission | UI-09, FR-M3-18 |
| TBD(Q-T5) | 추가 제출 상태와 메일 링크만 발송은 미채택. 확인 필요 칸의 승인 차단·추가 경고도 미채택 | API-RS-*, API-RV-*, API-NT-*, API-SY-* | P M3-14·9.2; FR-M3-18·22·24 |
| TBD(D-10) | Ping 발송 시점·묶음·중복·해제·기준 미만 수동 Ping은 미결. 리마인드 키·적용 시점은 CELL-204, 종류·일수별 1회는 CELL-206에서 닫힘. AX 발송 재시도는 API-NT-04·05에서 확정 | API-NT-*, API-RV-*, API-SY-* | P M3-1~3; FN-NT; ERD gap_policies.gap_policy_ping_rules |
| TBD(Q-C2) | 리마인드 마감 기준(해당 회차, 연말은 12월 회차)은 CELL-204에서 닫힘. 실제 월별 마감 일정과 영업일 계산 여부는 미결 | API-NT-*, API-SY-* | P M3-2; 질문사항 |
| TBD(Q-C3) | 책임 정·부 최소 두 명은 확정. 실제 배정 인원·추가 담당자 수 | API-AUTH-*, API-NT-* | P 3장; 질문사항 |
| TBD(D-07) | 출력 단위·승인 구성 선택·재계산·실패 규칙. 출력을 필수 MVP로 유지하되 선택지를 임의 확정하지 않음 | API-AG-* | P M4-5; FR-M4-06 |
| TBD(Q-T1) | 양식 줄 한도의 검증·출력 처리. 실제 행/셀/수식은 산출물에 전재하지 않음 | API-UP-*, API-AG-* | P M1·M4; 질문사항 |
| TBD(Q-C5) | 첨부1 .xlsx 원본 확보 | API-UP-*, API-AG-* | P M4-5; 질문사항 |
| TBD(Q-I1) | .xlsb→.xlsx 변환 및 레이아웃/수식 보존 검증 | API-UP-*, API-AG-* | P M4-5; 질문사항 |
| D-08 | 인식률 분모는 FR-M1-09로 확정. 정답 종류 구분은 잔여 미결 | API-UP-*, API-QA-* | P M1-7·M7; FN-UP-05/QA |
| TBD(D-18) | 단위·기간/머리글·layout/규칙 JSON 구조(경계 월 읽기/지정 충돌은 12/3 PM 확정: 월별 회신은 회차 월과 같아야 함) | API-UP-* | P M1; FN-UP-02/04; ERD |
| TBD(D-19) | 코드표 원천·부모/자식·연간/월 중복 제외·집계 계정/손익 산식 | API-UP-*, API-AG-*, API-VE-* | P M1·M4; DR-03; C-09은 이 쟁점에 연결 |
| TBD(D-11) | 최초 승인 전 비교와 승인본 없는 조직 집계 | API-VE-*, API-GP-*, API-AG-* | P 5장 1단계; FN-VE-02/AG-01 |
| TBD(D-09) | 양식/코드표 변경 뒤 재현, 운영 재처리·이력 범위 미정. 운영 재처리 API 없음 | API-UP-*, API-AG-* | FN-UP-02·04/AG-03 |
| TBD(D-22) | 통합 이후 MLflow API 연동·분자/분모 태그와 목표값·통과 기준. MVP 결과 파일 형식·조회 연결은 확정. 업로드 지표 이상 판정 기준도 미결 | API-QA-*, API-UP-* | P M7; FN-QA-02; 화면 6장9 |
| TBD(D-23) | MVP IFRS 한 벌 선택·양식 블록 차이·요약 세부 출처 | API-UP-*, API-GP-*, API-AG-* | FR-M1-17·M2-16; 화면 6장 |
| TBD(D-24) | 파일 형식/크기·암호 파일·중복·처리시간·페이지 상한·다운로드·보관/백업 | API-UP-*, API-SY-*, API-AUTH-*, API-VE-* | NFR-11; FN-SY-03 |
| TBD(D-25) | Google OAuth 개발·운영의 로그인 사용자 한도 | API-AUTH-*, API-NT-* | P 9.3; FN-SY-01 |
| TBD(Q-I3) | 일괄 암호화·키 관리·집계 양립·표시 마스킹; 구현 미검증 | API-AUTH-*, API-UP-*, API-GP-*, API-RS-*, API-RV-*, API-NT-*, API-AG-*, API-SY-*, API-QA-* | P M8-7·9.2; ERD README 9장 |
| Q-C8 | 고객사 운영의 OpenAI API 사용은 11/25 확정. 운영 입력의 항목별 가명화·검수 범위는 별도 확인 | AI Gateway, API-QA-* | P 8·9장, FN-SY-05 |

### 6.1 화면 동작·저장 모델 확인 필요

| ID | 확인 필요 | 영향 API | 근거 |
| --- | --- | --- | --- |
| TBD(D-20) | UI-02 사용자 관리와 UI-15 Ping 수신 설정은 organization_members를 공유한다. 역할/정·부 배정과 수신 여부 변경을 각 계약에 구분했으나 최종 화면 책임은 미결 | API-AUTH-05, API-NT-03 | 화면 6장6 |
| TBD(D-14) | 회차 생성과 UI-03에서 제출 대상이 0건이거나 복수일 때의 처리는 TBD(D-14)다. 첨부1 원장의 회차 없는 첫 파일을 승인해 계획 기준선으로 연결한다 | API-VE-01, API-UP-03, API-RV-02, API-SY-01 | P 5장/10장; 화면 6장13 |
| TBD(D-20) | UI-04 후 첨부2·3의 UI-05 복귀는 내비게이션만. 첨부2·3 계보 제공은 미결이며 업무 흐름 없음 | API-VE-02, API-UP-03 | 화면 6장11; P 11.1 |
| CELL-204, TBD(D-14) | 리마인드 일수는 저장 후 1시간 안에 열린 회차에 공통 적용한다. 새 갭 기준은 다음 회차부터 적용한다. 회차 생성 시 기준 개정을 연결하는 절차는 TBD(D-14). | API-NT-02/03, API-GP-02/03 | P M3-3; ERD gap_policies; 화면 UI-15 |
| D-22 | UI-08은 회차별 결과 파일에서 데이터셋·지표별 최신 기록과 status·note를 조회한다. 통합 이후 MLflow 조회·필드 연결은 미결. 12/2 PM: E4 연간 인사이트 조회 경로·응답은 API-GP-07로 확정(차년도 계획은 경영기획 한정 검토 중 제출본 포함·상태 표시) | API-QA-01, API-GP-07 | P M7-4; 화면 6장9 |
| TBD(D-20) | UI-05 MVP-2 이후 승인 진입점 유지·UI-11 중복은 화면 판단 미결. 두 화면은 동일 승인 API 사용 | API-RV-02 | 화면 6장4 |
| TBD(D-05) | UI-15에 0/신규/삭제/부호 예외 규칙 편집 UI/API를 추가할지는 근거 없음. 기준 정책 내부 정의는 유지 | API-GP-03 | P M2-7; 화면 6장3 |

### 6.2 원천 문서 충돌과 적용

| 충돌 | 적용 |
| --- | --- |
| Q-T6·Q-C6 열림, Q-T5의 합성 데이터/품의서 항목이 옛 상태 | P 11/6이 우선: LLM 설정 초안·품의서 폐기, 합성 데이터 필수. 해당 API 없음 |
| WBS v4 검증 화면 [MVP-2] vs P 11.3·세부 WBS MVP-1 | UI-08의 지표 4종은 MVP-1이며 MVP-2의 갭 재현율은 내부 평가 결과 파일에 기록한다 |
| WBS 암호화 구현 일정이 피드백 기간 vs P M8·11.3 기반 MVP-1 요구 | 요구는 유지, 구현 완료로 주장하지 않음. 방식 TBD(Q-I3) |
| FR-M3-17 최소 버전 상태와 M3-14 제출 상태 | 최소 버전 상태와 제출 상태 소명 전의 판정은 확정. 버전 상태 코드·세부 전이와 나머지 제출 상태 목록은 TBD(D-04), TBD(Q-T5) |
| 화면 인용 v0.6.1/v0.6.2 vs FN·FR 본문 머리의 v0.6 | 실제 파일 본문과 변경 이력을 기준으로 ID 추적; 원천은 수정하지 않음 |
| FN·질문사항·화면의 Q-T4·Q-C10 미결 표기 | P 11/9가 우선: Contingency 규칙 확정으로 두 질문 닫힘(M4-2, M4-5). API에서는 6장 미결 목록에서 제거 |

## 7. 부록 — 고도화 API·연결 범위

구현된 고도화 API는 본문 목록과 OpenAPI의 상태를 따른다. 설계 중인 연결은 각 절에서 초안 또는 TBD로 표기한다. BE에 구현된 API-AX-01~06(7.6)과 API-NT-04·05(7.7)는 본문 §2·§3 및 YAML의 `x-mvp-stage: 고도화`에 수록한다. 새 상태·권한·필드는 기획서가 확정한 범위만 설명하고 세부는 TBD로 둔다.

### 7.1 Agent M6 / FN-AI-01·02

- UI-16 질의는 API-AX-07의 ASK로 요청하고 API-AX-09에서 실행 결과를 읽는다. 이어 묻기는 API-AX-07의 `parent_agent_run_id`에 바로 앞 실행 ID를 넘긴다(#678·679). 분석 QnA 브리지는 경영기획의 일반 질의에 기능 플래그를 켰을 때 연결되며, 추적 AX 배포 설정의 기본 경로는 기존 ASK다.
- 숫자 도구는 API-VE-04·05와 승인 사건·cell_values를 재사용한다. 분석 RAG는 기본으로 승인본만 조회한다. 경영기획이 버전을 지정해 비교하거나 소명 검증(FR-M6-14)을 할 때만 미승인·반려본을 조회하고 [미승인]·[반려]를 표시한다. 11/26 PM 결정으로 Q-T3·C-05 안 A를 채택했다. 발의안의 초안은 검토 중인 신규 제출본이다. 각주는 API-UP-06·API-SY-03·API-SY-04 또는 소명 조회로 연결한다.
- 글 검색은 search_documents와 reason_revisions, review_events(반려 사유)를 연결한다. 새 답변 필드는 숫자·글 출처와 조회 조건이 필요하나 물리 필드명은 미결. 소명 검색과 각주에도 같은 역할·상태 필터와 라벨을 적용한다.
- 기존 MVP 수치 쓰기·승인·발송 권한/상태는 바뀌지 않는다. AX 부서 Agent는 자기 조직의 소명 전·반려본 갭을 조회한다(M6-5, CELL-183). 색인 갱신은 TBD(D-21), 무응답·목표는 TBD(D-22). LLM 호출은 개발·시연·고객사 운영 모두 AI Gateway를 거쳐 OpenAI API로 보낸다(11/25 PM, P M6-7·9.2).
- 기본 답변은 승인 데이터에서 조회하고 소명은 키워드로 검색한다. 경영기획 AX 브리지는 검토 대기 버전과 제출 격자도 준비한다(#674·677). 분석 입력 어댑터는 소명 검증을 명시한 호출에서만 미승인 소명을 답변 범위에 포함하며, 현행 일반 ASK 브리지는 해당 옵션을 지정하지 않는다(#669·680). 답변 각주는 텍스트로 반환한다. Vector DB 연결은 12/4 API-AX-15~17과 AX 색인 작업·검색 어댑터로 구현했고 기능 플래그로 켠다(부록 7.11). 지정 미승인·반려본 비교, 정확한 원문·셀 링크는 FR-M6-02~04·06·07의 잔여 구현·검증 항목이다. API-AX-07의 ASK는 회차 열람 권한을 요구하나 현재 실행 요청 단계에서는 회차 존재 여부만 확인한다. 후속 자료 조회는 요청자 대리 인증을 사용한다.
- UI-08의 Agent 지표는 고도화에서 API-QA-01의 허용 지표 범위를 넓힐 때 추가하며 MVP YAML에는 없다.

### 7.2 E4 연간 갭 분석·차년도 계획 제안

11/26 PM 결정으로 F8 연간 반복 원인·내년 계획 제언을 본 범위에 복구했다(FR-E4-01, 세부 WBS 4.16.1·2). 부서별 챌린지 질문은 4.6.6·4.6.7 완료 뒤 여유 범위의 합성 시나리오로 둔다. 기존 보고·대화 경로 배치는 별도 검토 사항이다.

#### API-GP-07 경영기획 연간 인사이트 조회(D-22)

- 요청은 `GET /api/v1/annual-insights?collection_cycle_id=<회차 ID>`이다. 필수 쿼리의 bigint ID는 전송 시 문자열이다. 세션 인증과 경영기획 역할(`PLANNER`)을 확인한다. 조회 전용이며 원장·승인 상태를 변경하지 않는다.
- 회차의 종료월을 포함해 최근 12개월을 반환한다. `history`는 **조회 시점의 현재 승인 구성**에서 읽은 과거 계획과 확정 실적이다. 종료월은 조회 기간의 상한으로 쓰인다.
- F8은 승인 사건에 고정된 소명 원문과 계획 대비 갭을 사용한다. 같은 조직·계정의 원문이 일치하는 소명을 묶고, 반복 원인·반영 제안·소명 각주·영업일수·DB 검산 상태를 반환한다. 각주 ID는 응답 내에서 연결한다. 확인된 원문과 반복 월수를 제공한다.
- 차년도 제출액은 원장의 승인 또는 실제 검토 요청 사건이 가리키는 파싱 실행에서 읽는다. `submitted_versions[].status`에서 승인본(`APPROVED`)과 검토 중 제출본(`PENDING_REVIEW`)을 구분한다. 원장에 없는 제출 월은 생략하고, `history`의 미집계 금액은 `null`로 둔다.
- F9 기준선은 차년도 12개월 제출액과 직전 12월까지 최소 6개월의 연속 확정 실적이 갖춰지면 계산한다. 80%·95% 예측 범위를 반환하며 합성 데이터에서 검증한 참고 산식이라는 표시를 유지한다. 입력이 부족하면 `baseline: null`과 아래 상태를 제공한다.
- 금액은 공통 AD-09에 따라 **천원을 나타내는 십진 문자열**이다. 금액 예시는 `"140000"`이다. 비율도 십진 문자열이며 월수·연도·건수는 정수다. 조회는 커서 없이 결과 하나를 반환하고, 회차에 조회 가능한 계정이 없으면 200과 `accounts: []`를 반환한다.

| 기준선 상태 | 의미 |
| --- | --- |
| `READY` | 차년도 기준선·참고 범위를 계산함 |
| `PLAN_INCOMPLETE` | 차년도 제출액 12개월이 갖춰지지 않음 |
| `HISTORY_UNALIGNED` | 확정 실적의 마지막 달이 직전 연도 12월이 아님 |
| `HISTORY_INCOMPLETE` | 직전 12월까지 6개월 이상의 연속 확정 실적이 없음 |

- 매출·비용 구분은 BE 응답에 유형 값이 없어 첨부1 데이터 시트 이름이 정확히 같을 때만 매핑한다(`OpEx_세부_IFRS15後`→OPEX, `매출_세부_IFRS15後`→REVENUE). 매핑하지 못한 계정은 F8·F9에서 빼고 `excluded_accounts[]`에 조직·계정·시트 이름과 사유 `SHEET_UNMAPPED`로 반환한다. 없으면 빈 배열이다.

권한 오류는 `401 UNAUTHENTICATED` 또는 `403 FORBIDDEN`이다. 누락·형식 오류는 `400 INVALID_REQUEST`, 등록되지 않은 회차는 `404 NOT_FOUND`, 분석 서비스의 접속·자료 조회·검산 실패는 `503 ANNUAL_ANALYSIS_UNAVAILABLE`을 반환한다. 응답과 예제는 [OpenAPI YAML](cellsure-openapi.yaml)의 `/annual-insights`를 참조한다.

12/2 PM 확정: API ID는 API-GP-07, 경로·응답 형식은 이 절과 OpenAPI `/annual-insights`대로 한다(D-22). 과거 실적·소명은 승인본만 쓰고, 차년도 계획은 경영기획에 한해 검토 중 제출본(`PENDING_REVIEW`)도 상태를 표시해 함께 조회한다. 운영 적용은 통합 배포 때 Infra가 한다. 프런트엔드 #607, 백엔드 #606, 분석 #604에서 로컬 연결을 대조했다.

#### API-GP-08·09 소명 검증·변동 원인 조회(CELL-227 초안)

- 요청은 `GET /api/v1/explanation-audits?collection_cycle_id=<회차 ID>`(소명 검증 R′)와 `GET /api/v1/monthly-causes?collection_cycle_id=<회차 ID>`(변동 원인)이다. 세션 인증과 경영기획 역할(`PLANNER`)을 확인한다. 조회 전용이다.
- BE는 계산하지 않는다. API-GP-07과 같이 분석 서비스 입구(`POST /explanation-audits`, `POST /monthly-causes`)에 `{"user_id", "cycle_id", "year_month"}`(모두 문자열, `year_month`는 회차 수집 월 `yyyy-MM`)를 보내고, 받은 JSON 객체를 그대로 `data`로 돌려준다. 응답 필드는 분석 쪽 계약(`explanation_audits.py`의 ExplanationAuditReport, `monthly_causes.py`의 MonthlyCauseReport)을 따른다. GP-08의 결과는 검증 월, 전체·결함·재분류 건수, 정합성 상태별 건수, 포함한 승인 상태, 제외 사유별 건수(`excluded_counts`), 검증 항목을 포함한다. 금액은 천원 정수다.
- 분석 서비스는 요청 본문의 사용자 권한으로 기존 CellSure 조회 API를 다시 읽는다(연간 인사이트와 같은 서비스 키 방식).
- 분석 서비스(기본 포트 8088)의 `POST /explanation-audits`(#664·680·681)와 `POST /monthly-causes`(#741·742) 진입점은 `main`에 반영됐다. [캠퍼스 kustomization](../../../infra/k8s/product/production/kustomization.yaml)은 BE에 `CELLSURE_INSIGHTS_EXPLANATION_AUDIT_URL`과 `CELLSURE_INSIGHTS_MONTHLY_CAUSES_URL`을 설정한다. UI-18의 소명 검증 탭은 GP-08을 호출하고 합성 예시도 제공한다. 월간 리포트의 GP-09 화면 연결과 캠퍼스 배포본의 연결 확인은 후속이다.
- 분석에서 LLM을 부르면 오래 걸릴 수 있다. BE 읽기 제한은 기본 90초(`CELLSURE_INSIGHTS_LLM_READ_TIMEOUT`)이고, 캠퍼스 인그레스의 기본 대기 시간(60초)도 함께 늘려야 끊기지 않는다.

권한 오류는 `401 UNAUTHENTICATED` 또는 `403 FORBIDDEN`이다. 누락·형식 오류는 `400 INVALID_REQUEST`, 등록되지 않은 회차는 `404 NOT_FOUND`(분석 쪽 404도 404)다. 분석 서비스 주소가 설정되지 않았거나, 접속 실패·시간 초과·객체가 아닌 응답이면 각각 `503 EXPLANATION_AUDIT_UNAVAILABLE`, `503 MONTHLY_CAUSES_UNAVAILABLE`이다.

분석 서비스 주소는 API-GP-07·08·09 모두 설정값(`CELLSURE_INSIGHTS_ANNUAL_ANALYSIS_URL`·`..._EXPLANATION_AUDIT_URL`·`..._MONTHLY_CAUSES_URL`)이며, 루프백이나 클러스터 안 서비스 이름(예: `http://cellsure-annual-insights:8087/annual-insights`)만 받는다. 분석 서비스가 별도 Pod라는 12/2 Infra 결정(#619)에 맞췄다.

### 7.3 E2 조직개편

API-AUTH-06·API-VE-04·API-GP-04·API-AG-01의 조직/시점 해석에 FC·CC 이관 시점과 옛/새 묶음 선택이 연결된다. organizations·organization_members·data_rows.dimensions 및 코드표를 참조한다. 이관/이력 관리용 새 endpoint·테이블·필드명은 근거가 없어 미정이다. 과거 수치 원본·버전 계보는 보존한다. CC 출처 TBD(Q-C4), 시점 의미 TBD(D-14), 조직 단위 TBD(D-20). 경영기획 업무 범위 외 권한을 추가하지 않는다.

### 7.4 E3 엑셀 없는 입력(조건부)

현업 피드백 → GR-1 삭제 결정·규칙 삭제 뒤에만 입력 화면/쓰기 계약을 설계한다. 12/5 전 미정이면 후속(P GR-1·E3). API-UP-05/06 읽기·조회·합산과 버전/승인 흐름을 재사용하지만 입력 검증·동시성·새 버전 생성·cell_values 쓰기 경계는 다시 설계해야 한다. 현재 YAML에는 수치 편집 경로·조건부 입력 필드가 없다. 새 권한/상태는 TBD(D-20)/TBD(D-04)이며 기획 근거 없이 확정하지 않는다.

### 7.5 자리만 유지하는 후속

증빙은 UI-10/11 소명 영역에 후속 연결(P M3-7). 기존 gap_reasons 연결 후보이나 증빙 테이블·업로드 API 근거 없음. 파일 보관 API를 증빙에 임의 재사용하지 않는다. Contingency는 내보내기에 넣지 않는다(11/9 확정, API-AG-08). E1은 MVP의 첨부2·3 적재/인식으로 이미 포함, E5는 공동 작업 흐름 자체이므로 새 API 없음. 운영 재처리는 범위 미결이며 고도화 확정 기능으로 옮기지 않는다.

### 7.6 Agent 제안 확인 — API-AX-01~06 (CELL-200, 시제품)

AX Agent의 업무 확정(FR-M6-05)을 BE의 확인 대기로 옮긴 시제품이다(PR #364, Flyway V3 `agent_proposals`). 상세 요청·응답·오류는 YAML의 `AX` 태그를 따른다.

| API ID | 메서드 | 경로 | 하는 일 | 인증 |
| --- | --- | --- | --- | --- |
| API-AX-01 | POST | `/agent-proposals` | 제안 만들기(201, PENDING) | 서비스 대리 인증만(CELL-198 쓰기 예외 하나) |
| API-AX-02 | GET | `/agent-proposals?status=&scope=` | 제안 목록. `scope=mine`(기본, 받은 제안)·`team`(확정할 수 있는 제안) | 로그인 또는 대리 조회 |
| API-AX-03 | GET | `/agent-proposals/{agent_proposal_id}` | 한 건 | 확정할 수 있는 사람만(11/27 계약 A). 아니면 404 |
| API-AX-04 | POST | `/agent-proposals/{agent_proposal_id}/confirm` | 확정. 확정하는 사람 권한으로 기존 서비스 실행 | 사람 로그인만. 확정할 수 있는 사람만 |
| API-AX-05 | POST | `/agent-proposals/{agent_proposal_id}/discard` | 버리기 | 사람 로그인만. 확정할 수 있는 사람만 |
| API-AX-06 | GET | `/agent-proposals/events?decided_after=&limit=` | 결정된 제안(확정 이벤트). ID·종류·결과만 | 서비스 키만, 사용자 대신 없이(11/26 PM) |

- kind: `SUBMIT_REASON`(API-RS-02 → API-RS-04), `REVIEW_DECISION`(API-RV-02·03), `AGGREGATE_DECISION`(`CONFIRM`은 회차 마감 API-SY-05 실행, `HOLD`는 결정만 기록. 11/27 계약 B).
- 확정할 수 있는 사람(11/27 계약 A): `SUBMIT_REASON`은 그 버전 원장 조직의 활성 PRIMARY·BACKUP, `REVIEW_DECISION`·`AGGREGATE_DECISION`은 활성 경영기획. `owner_app_user_id`는 Agent가 처음 보낸 사람(감사용)일 뿐 권한 판정에 쓰지 않는다.
- 상태: `PENDING` → `CONFIRMED`·`DISCARDED`·`FAILED`. 실행이 업무 규칙으로 실패하면 실행은 되돌리고 200으로 `FAILED`와 오류를 남긴다. 이미 처리됐거나 row_version이 다르면 409.
- 감사 기록: `AGENT_PROPOSAL_CONFIRMED`·`DISCARDED`·`FAILED`. 원안·최종본·확정자·결과가 한 행에 남는다.
- 확정 이벤트(API-AX-06): AX가 FE 확정을 알아 A2A 후속을 보내는 pull 조회(제안서 Q4, 11/26 PM 승인). 요약·본문·사유·금액은 내지 않는다. `decided_after`보다 늦은 것만 주므로 AX는 시각을 겹쳐 묻고 ID로 거른다.
- 11/26 BE 대조에서 API-AX-01~05의 메서드·경로·요청/응답·권한·상태 전이가 OpenAPI 계약과 일치함을 확인했다(CELL-200, #364). 캠퍼스 DB의 V3 적용은 11/26 읽기 전용 사전 점검으로 확인했다(#382, run 45730478368).
- API-AX-06과 AX의 BE 확인 대기·이벤트 조회 연결은 디버깅 통합 브랜치에 포함됐다(#403·407·408). UI-16 연결과 운영 채택은 11/27 PM 결정(부록 7.8)으로 진행하며 실서버 종단 간 검증이 남아 있다.

### 7.7 AX 알림 중계 — API-NT-04·05 (11/26 PM 결정)

BE는 Ping·리마인드·반려 알림을 notifications에 발송 요청(PENDING)으로만 남긴다. AX 알림 중계기(ai-data/a2a, 1분 주기, LLM 없음)가 이 대기열을 가져가(pull) 사내 알림 MCP 규칙(금액 없이 CellSure 링크만, 활성 사용자만)으로 Teams·메일을 보내고 결과를 BE에 기록한다. pull이라 대기열·중복·재시도는 BE가 갖고, AX가 멈춰도 알림이 사라지지 않으며, BE가 AX 주소를 몰라도 된다. 상세 요청·응답·오류는 YAML의 `NT` 태그를 따른다.

| API ID | 메서드 | 경로 | 하는 일 | 인증 |
| --- | --- | --- | --- | --- |
| API-NT-04 | GET | `/notifications/outbox?limit=` | PENDING(예정 시각 도래)과 잠근 지 5분 넘은 SENDING을 SENDING으로 잠그며 가져감. 비활성 수신자는 FAILED | 알림 전용 서비스 키만(X-On-Behalf-Of 없음) |
| API-NT-05 | POST | `/notifications/{notification_id}/delivery` | SENT(보낸 시각·추적 ID) 또는 FAILED(시도 +1, 3회 미만·재시도 가능이면 5분 뒤 PENDING, 아니면 FAILED) | 같음 |

- 재시도: 실패 3회까지, 5분 간격(11/26 PM). 받는 사람이 없거나 비활성이면 재시도하지 않는다(`retryable: false`). 사내 알림 MCP의 10분 중복 막기는 성공한 발송에만 걸리므로 5분 뒤 재시도와 부딪히지 않고, 중계기는 MCP의 DUPLICATE 응답을 SENT로 기록한다.
- 실패 사유는 audit_events에만 남긴다(DB 스키마 변경 없음). 비밀값·개인정보·금액을 넣지 않는다.
- 반려 알림은 BE의 REJECTED 하나로 보낸다. AX 부서 Agent는 반려 사실을 따로 알리지 않고 "보완 초안 준비됨"만 알린다(11/26 PM).
- 담당: BE API와 AX 중계기 모두 BE2(11/26 PM). ai-data/a2a 변경은 A2A 담당이 리뷰한다. 종류별 문구·링크는 중계기에서 정하고 금액·증감률을 넣지 않는다.

### 7.8 PingPong 실사용 계약 — API-SY-05·06, API-AX-07~11 (11/27 PM 승인)

PingPong Agent를 12/4 캠퍼스 EKS에 실사용 수준으로 배포하기 위한 BE 계약이다(BE 구현 PR #436, Flyway V4 `pingpong_contracts`). 상세 요청·응답·오류는 YAML의 `SY`·`AX`·`NT` 태그를 따른다.

| # | 결정 | 계약 |
| --- | --- | --- |
| A | 제안 확정은 정·부 2인 | API-AX-02~05 권한을 확정할 수 있는 사람으로 넓힘(7.6). `scope=team` 목록 |
| B | 집계 확정 = 실제 회차 마감·잠금 | API-SY-05·06, 마감 회차 쓰기 409 `CYCLE_CLOSED`, AGGREGATE_DECISION CONFIRM 확정 시 차단 원장 재검증 → 마감 |
| C | UI-16 대화형 소명 작성·집계 검토 | API-AX-07~11 실행 요청 대기열(FE → BE → AX pull) |
| D | 제안이 생기면 확정할 사람에게 알림 | `AGENT_PROPOSAL` 알림, NotificationDelivery `agent_proposal_id`·`recipient_app_user_id` |

| API ID | 메서드 | 경로 | 하는 일 | 인증 |
| --- | --- | --- | --- | --- |
| API-SY-05 | POST | `/cycles/{collection_cycle_id}/close` | 회차 마감. 본문 `collection_cycle_row_version`·`reason`(1~500자). 이미 마감·row_version 불일치 409. 12/3: 미개시 회차, 승인되지 않은 제출 대상이 있거나 앞선 달 회차가 열려 있으면 409. 마감하면 같은 트랜잭션에서 다음 달 회차가 미개시면 OPEN으로 바꾸고, 없으면 만든다(최신 갭 기준, 다음 달 10일 18:00 KST 마감). 그해 첨부1 원장 제출 대상을 만들고 `CYCLE_OPENED`를 감사에 남긴다. 12월이거나 다음 달이 이미 열렸거나 마감됐으면 건드리지 않는다 | 경영기획 사람 로그인만. 서비스 키 403 |
| API-SY-06 | POST | `/cycles/{collection_cycle_id}/reopen` | 회차 재개. 마감 시각·마감자를 비움. 12/3: 마감 회차가 아니면(열림·미개시) 409 "마감된 회차만 다시 열 수 있습니다.", 같은 연도 뒤 달에 마감 회차가 있으면 409(가장 최근 마감 회차만 수동 재개, PM 확정. 지난 달은 API-RV-04 철회로 연다) | 같음 |
| API-SY-07 | POST | `/planning-years` | 계획연도 개설. 본문 `planning_year`(2000~2100). 활성 TEAM 조직마다 첨부1 원장(`<조직명> 첨부1 <연도>`), 1~12월 미개시 회차(최신 갭 기준, 다음 달 10일 18:00 KST 마감), 마감되지 않은 회차 × 원장 제출 대상을 만든다. 이미 있는 것은 두고 빠진 것만 채운다(SQL로 넣은 연도 포함). 새로 만들 것이 없으면 409 "이미 개설된 계획연도입니다.", 갭 기준·첨부1 양식이 없으면 409. 응답 `planning_year`·`ledgers_created`·`cycles_created`·`cycle_targets_created`. 감사 `PLANNING_YEAR_OPENED`(target `PLANNING_YEAR`). 제출 현황(UI-09)에서 호출한다. 개설 뒤에는 해당 연도 첨부1 원장의 계획 기준선 전체 승인 → 1월 오픈 → 마감 → 다음 달 규칙을 따른다 | 경영기획 사람 로그인만. 서비스 키 403 |
| API-AX-07 | POST | `/agent-runs` | 실행 요청 만들기(201, PENDING) | 사람 로그인만 |
| API-AX-08 | GET | `/agent-runs?status=&cursor=&page_size=` | 내 요청 목록(최신 순) | 사람 로그인만 |
| API-AX-09 | GET | `/agent-runs/{agent_run_id}` | 상태·결과(FE 2초 간격). 남의 것은 404 | 요청자 본인만 |
| API-AX-10 | GET | `/agent-runs/queue?limit=` | PENDING과 잠근 지 5분 넘은 RUNNING을 RUNNING으로 잠그며 가져감(SKIP LOCKED, 시도 +1) | 실행 전용 서비스 키만(X-On-Behalf-Of 없음) |
| API-AX-11 | POST | `/agent-runs/{agent_run_id}/result` | 큐의 attempt_count와 SUCCEEDED·FAILED 결과 기록. RUNNING이 아니거나 시도 번호가 다르면 409 | 같음 |

- **마감 회차 쓰기 차단**: 업로드(그 회차 제출 대상), 소명 작성·수정·정리본, 검토 요청, 승인·반려(그 회차 제출 대상에 귀속된 버전), 조정 저장, 갭 기준 개정, Ping 설정 변경, Ping 수동 발송은 409 CONFLICT, message "마감된 회차입니다", `error.details[0].reason="CYCLE_CLOSED"`. 업로드의 닫힌 회차는 400에서 409로 바뀌었다(CELL-143 대체). 읽기(조회·집계·내보내기)는 그대로다. 리마인드는 마감 회차를 건너뛴다. API-RV-04의 현재 승인 철회가 수락되면 예외로 같은 트랜잭션에서 회차를 재개한다(12/2 PM, PR #667). 미개시 회차(`NOT_OPENED`)도 같은 쓰기를 409 CONFLICT, message "아직 열리지 않은 회차입니다", `error.details[0].reason="CYCLE_NOT_OPENED"`로 막는다(12/3, PR #727).
- **집계 확정 재검증**: 제안 확정 시 회차 행을 잠그고 차단 원장을 다시 확인한다. 차단 원장이 있으면 제안은 FAILED(`result.error=CONFLICT`)가 되며 회차는 열린 채로 남는다.
- **마감 기록**: `collection_cycle_closed_at`·`closed_by_app_user_id`(Cycle). 감사 기록 `CYCLE_CLOSED`·`CYCLE_REOPENED`(target `COLLECTION_CYCLE`), 상세(`audit_event_redacted_detail.reason`)에 사유.
- **실행 요청 종류**: `DRAFT_REASON`·`REVISE_REASON`(버전 필수, 그 조직 활성 PRIMARY·BACKUP), `REVIEW_REASONS`(버전 필수, 경영기획), `REVIEW_AGGREGATE`(회차 필수, 경영기획), `ASK`(대상 선택). 마감 회차 대상이면 ASK를 빼고 409. `parent_agent_run_id`는 같은 요청자의 이전 실행만(아니면 404).
- **실행 요청 상태**: PENDING → RUNNING → SUCCEEDED | FAILED. 시도는 잠금 만료 재배정을 포함해 3회까지, 넘으면 FAILED(`MAX_ATTEMPTS`). 큐는 실행 정보·`attempt_count`·같은 요청자의 연결된 이전 대화(`history`, 최대 6건, 오래된 순)를 반환한다. AX는 요청자 대리(CELL-198)로 기존 조회 API를 부른다. 감사(`AGENT_RUN_REQUESTED`·`AGENT_RUN_FINISHED`·`AGENT_RUN_EXHAUSTED`)에는 ID만 남기고 `message`·`reply_text`는 넣지 않는다.
- **제안 알림**: 제안 생성(API-AX-01) 트랜잭션에서 확정할 수 있는 사람 전원에게 `AGENT_PROPOSAL` 요청. 멱등키 `agent_proposal:{id}:{app_user_id}`. Ping 수신 설정과 관계없이 보낸다. 경영기획 수신은 조직 배정·버전 없이 `recipient_app_user_id`로 담는다. 링크는 AX 중계기가 `/agent?proposal={id}`로 만든다.
- **환경변수**: `CELLSURE_AGENT_RUN_SERVICES`(실행 전용 키 이름, `CELLSURE_SERVICE_KEYS`에 등록된 이름. 알림 전용 키와 겹치면 앱이 시작하지 않는다).
- **운영 적용 순서**: DB 백업 → V4(앱 기동 시 Flyway) → 배포 → Secret에 실행 전용 키 해시·`CELLSURE_AGENT_RUN_SERVICES` 추가 → AX 실행기 키 배포.
- **지시서 대비 조정 사항(PM 수용)**: ① 지시서의 `error.detail.reason`은 기존 오류 스키마(`error.details` 배열)에 맞춰 `error.details[0].reason` ② 마감 사유는 새 컬럼 없이 감사 상세에 저장 ③ 제안 알림은 Ping 수신 설정과 무관하게 발송.

### 7.9 웹 받은 알림함 — API-NT-06·07 (12/1 PM 결정)

UI-17에서 로그인 사용자가 받은 Ping(PING)·리마인드(REMINDER)·반려(REJECTED)를 조직별로 본다. 조직 담당자 배정의 수신자 ID와 발송 예정 시각으로 범위를 제한한다. Agent 제안 알림은 별도 흐름을 따른다.

| API ID | 요청 | 응답·상태 변화 |
| --- | --- | --- |

조회 항목은 알림·조직·제출 버전 식별자, 알림 종류, 조직명, 원장명·버전 번호, 발신자 표시명, 반려 사유, 발송 예정 시각·읽은 시각이다. 읽지 않은 알림은 `notification_read_at: null`이다. 상세 필드·타입은 OpenAPI의 `NotificationInboxItem`을 따른다. 실제 발송의 성공 여부와 알림함 읽음 여부는 별도다.

## 11/16 문서 정렬 이력

기획서·FR v0.7.2·FN v0.7.1과 동기화했다. 제출 파일 단위 형식 오류 차단, 중복 키 비차단 확인 필요, 사용자 설정 공통 임계·MVP 예외 금액 판정을 설명에 반영했다. URL·요청/응답 필드·타입·enum·제약은 변경하지 않았다.


## CELL-216 모바일 인증·기기·A2A 대화 계약

BE #462의 구현을 대조했다. 경로는 `/api/v1` 아래이며, Android 실기기 확정·실제 푸시 수신·알림 진입은 #467에 검증 결과가 보고돼 있다. 캠퍼스 배포와 별도로 추적한다.

| API ID | 메서드 | 경로 | 기능 | 인증 |
| --- | --- | --- | --- | --- |
| API-MO-01 | GET | `/auth/mobile/start` | 앱 로그인 시작 | 미인증 진입 |
| API-MO-02 | POST | `/auth/mobile/token` | 앱 로그인 코드 교환 | 미인증·CSRF 제외 |
| API-MO-03 | DELETE | `/auth/mobile/token` | 앱 로그아웃 | 앱 토큰·CSRF 제외 |
| API-MO-04 | POST | `/auth/mobile/dev-token` | 개발용 앱 토큰 발급 | 개발 설정에서만 허용·CSRF 제외 |
| API-MO-05 | PUT | `/devices/current` | 푸시 기기 등록 | 앱 토큰·웹 세션과 서비스 키는 403 |
| API-MO-06 | DELETE | `/devices/current` | 푸시 기기 해제 | 앱 토큰·웹 세션과 서비스 키는 403 |
| API-AX-12 | POST | `/agent-messages` | A2A 대화 기록 | AX 서비스 키만·사용자 대리 금지 |
| API-AX-13 | GET | `/agent-threads` | 대화방 목록 | 웹 세션 또는 앱 토큰 |
| API-AX-14 | GET | `/agent-threads/{kind}/{id}` | 대화방 상세 | 웹 세션 또는 앱 토큰 |

### API-MO-01 앱 로그인 시작

동일 브라우저 세션에 앱 로그인 표시를 남기고 /api/v1/auth/google로 302 이동한다. Google 성공은 cellsure://auth?code=일회용코드, 실패는 cellsure://auth?error=login_failed로 이동한다. 코드는 2분 동안 한 번만 사용할 수 있다.

성공 상태는 HTTP 302이다.

### API-MO-02 앱 로그인 코드 교환

딥링크 코드를 30일 유효한 앱 토큰으로 교환한다. 누락·빈 코드는 400, 만료·재사용·틀린 코드는 401이다. 이후 Authorization: Bearer csm_…로 인증한다.

요청은 OpenAPI `MobileCodeExchangeRequest`, 응답은 아래 해당 envelope를 따른다.

성공 상태는 HTTP 201이며 `MobileTokenEnvelope`를 반환한다.

### API-MO-03 앱 로그아웃

현재 앱 세션을 폐기하고 그 세션의 기기를 해제한다. 웹 세션으로 요청하면 401이다.

성공 상태는 HTTP 204이다.

### API-MO-04 개발용 앱 토큰 발급

CELLSURE_DEV_USER_HEADER=true일 때만 활성 사용자에게 토큰을 발급한다. 설정이 꺼져 있으면 404이다.

요청은 OpenAPI `MobileDevTokenRequest`, 응답은 아래 해당 envelope를 따른다.

성공 상태는 HTTP 201이며 `MobileTokenEnvelope`를 반환한다.

### API-MO-05 푸시 기기 등록

현재 앱 세션의 FCM 토큰을 등록한다. platform은 ANDROID이며 생략하면 ANDROID다. 같은 푸시 토큰은 마지막 등록 세션에 귀속한다.

요청은 OpenAPI `MobileDeviceRequest`, 응답은 아래 해당 envelope를 따른다.

성공 상태는 HTTP 204이다.

### API-MO-06 푸시 기기 해제

현재 앱 세션에 연결된 기기 등록을 해제한다.

성공 상태는 HTTP 204이다.

### API-AX-12 A2A 대화 기록

X-Service-Key에 AX 키를 보낸다. X-On-Behalf-Of가 함께 오거나 알림·실행 전용 키·사람 세션이면 403이다. 버전·회차 중 정확히 하나와 같은 방의 제안만 연결한다. 대화 본문은 권한 있는 업무 화면에서만 열람한다.

요청은 OpenAPI `AgentMessageCreateRequest`, 응답은 아래 해당 envelope를 따른다.

성공 상태는 HTTP 201이며 `AgentMessageEnvelope`를 반환한다.

### API-AX-13 대화방 목록

경영기획은 전체, 조직 담당자는 활성 담당 조직의 버전 대화방을 조회한다. 회차 대화방은 경영기획만 조회한다. 역할 미지정은 빈 목록이다. 확인 대기가 있는 방을 먼저, 그다음 최신순으로 반환하며 meta.next_cursor는 null이다.

성공 상태는 HTTP 200이며 `AgentThreadListEnvelope`를 반환한다.

### API-AX-14 대화방 상세

kind는 경로에서 소문자 version 또는 cycle이다. 열람 가능한 업무 건의 메시지를 시간순으로 반환하고, 자신이 확정할 수 있는 제안의 모든 상태를 함께 반환한다. 없는 방·허용하지 않는 회차·잘못된 kind는 404이다.

성공 상태는 HTTP 200이며 `AgentThreadDetailEnvelope`를 반환한다.

### API-NT-04 응답 확장

`NotificationDelivery.recipient.push_tokens`는 문자열 배열이다. 해당 수신자의 유효한 앱 세션에 등록된 기기가 없으면 `[]`를 반환한다. FCM 서비스 계정은 AX 중계기가 보유한다. BE는 기기 토큰만 중계한다. 기존 수신자 필드는 유지한다.

### 저장·배포 기준

V5는 `mobile_login_codes`, `mobile_sessions`, `mobile_devices`, `agent_messages`를 추가한다. 코드·앱 토큰은 SHA-256 해시로만 저장하며 원문 토큰을 기록하지 않는다. V5 적용 전 Infra가 캠퍼스 DB 백업을 확인한다. 운영 스키마의 기준은 Flyway 마이그레이션이다.

### 7.11 소명 검색 문서 — API-AX-15~17 (12/4, WBS 4.6.1)

분석 QnA의 소명 검색을 키워드 일치에서 임베딩 유사 검색으로 바꾸기 위한 적재·검색 API다(FR-M6-03, FN-AI-02). 저장·거리 계산은 BE(PostgreSQL pgvector)가 하고, AX는 DB에 직접 붙지 않고 이 API만 부른다. ERD는 기존 `search_documents`와 V8 `search_document_vectors`다. BE PR #829·#847, AX PR #828·#851, 분석 QnA PR #839.

| API ID | 메서드 | 경로 | 기능 | 인증 |
| --- | --- | --- | --- | --- |
| API-AX-15 | GET | `/search-documents/pending?embedding_version=&limit=` | 적재할 소명 개정(승인된 버전의 최신 제출 원문, 마지막 APPROVE 사건, 본문 SHA-256). limit 1~200 | 실행 전용 서비스 키만, X-On-Behalf-Of 없이 |
| API-AX-16 | PUT | `/search-documents` | 임베딩 1~200건 저장(1,536차원). 하나라도 맞지 않으면 모두 거절. 본문 해시가 다르거나 더 이상 대상이 아니면 409 | 같음 |
| API-AX-17 | POST | `/search-documents/search` | 질문 임베딩과 가까운 승인 소명 1~20건(기본 5). 기간(`period_from`·`period_to`, YYYY-MM)·조직·계정 필터. 응답 `reason`은 API-GP-06의 ReasonView. pgvector가 없으면 503 `VECTOR_SEARCH_UNAVAILABLE` | 경영기획만(사람 로그인 또는 서비스 대리). 벡터를 본문에 실어야 해 POST지만 읽기 전용이며, 서비스 대리 POST 예외에 추가했다 |

- **적재 범위(D-21 현행 구현)**: 승인(APPROVED)된 버전의 최신 제출 원문(ORIGINAL) 개정만 적재한다. 최신 원문이 공백·탭·줄바꿈 등 공백 문자로만 구성된 경우 적재에서 제외한다. 승인 철회·더 새 개정은 검색할 때 제외한다. 정리본(PLANNING)·반려 사유(REJECTION)·산출근거(BASIS)는 아직 적재하지 않는다. 갱신 방식 전체(D-21)는 미결로 둔다.
- **문서 키**: `ORIGINAL:{reason_revision_id}:{embedding_version}`. `embedding_version`은 모델과 차원(예 `text-embedding-3-large@1536`)이며 바뀌면 전부 다시 적재한다.
- **조직 필터(API-AX-17)**: 선택 필드 `organization_ids`는 `integer(int64)` 배열이다. 기존 단건 `organization_id`와 함께 보내면 합쳐 중복을 제거한다. 목록을 생략하거나 `null`을 보내면 목록 필터를 적용하지 않는다. 빈 배열이나 `null` 원소가 있으면 단건을 함께 보냈어도 400 `INVALID_REQUEST`다.
- **계정 필터(API-AX-17)**: 선택 필드 `account_keys`는 문자열 배열이다. 각 키에 `strip`을 적용한다. 소명에 연결된 갭 셀의 당월 계정 키를 쓰고, 없으면 기준 셀 계정 키를 써서 일치하는 셀이 있는지 SQL `EXISTS`로 검사한다. 생략하거나 `null`이면 계정으로 거르지 않는다. 빈 배열, `null` 원소, `strip` 후 빈 문자열은 400 `INVALID_REQUEST`다. 조직·계정 필터는 모두 `ORDER BY`와 `LIMIT` 전에 SQL에서 적용한다.
- **입력 검증(API-AX-16·17)**: 임베딩은 유한한 숫자 1,536개로 구성되며, 값이 모두 0이면 코사인 거리 NaN을 막기 위해 400 `INVALID_REQUEST`로 거절한다. API-AX-17은 입력과 필터를 먼저 검증하고, 이를 통과한 경우에만 pgvector 가용성을 확인한다. pgvector가 없으면 503 `VECTOR_SEARCH_UNAVAILABLE`을 반환한다.
- **AX 연결**: run-worker 안에서 `AX_SEARCH_INDEX=on`이면 1분마다 API-AX-15 → Gateway 임베딩 → API-AX-16. `AX_VECTOR_SEARCH=on`이면 분석 QnA의 검색 전용 인자(`reason_searcher`, #839·#851)에 API-AX-17 검색 함수를 넘겨 R′·F6용 `vector_store`와 분리한다. 질문 전 사전 검색(프로브)은 생략한다. 503·연결 오류가 발생하면 AX가 `vector_search_failed` 경고를 남기고 예외를 다시 던진다. 분석 QnA는 이를 받아 인메모리 키워드 검색으로 폴백한다. 기존 실행 전용 키와 배포 단위를 재사용한다.
- **DB 요구**: 벡터는 `real[]`로 저장해 pgvector가 없는 DB에서도 V8이 적용된다. 검색할 때만 `vector`로 바꿔 `<=>`(코사인 거리)를 쓴다. 캠퍼스 RDS는 `vector` 0.8.1이 켜져 있으며(12/4 Infra 확인), BE 검색 시험은 pgvector 0.8.1에서 통과했다.
