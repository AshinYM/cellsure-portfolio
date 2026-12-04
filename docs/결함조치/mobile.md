# 결함 조치 기록 — mobile

작성 규칙과 양식은 [README](README.md)를 따릅니다. 새 기록은 이 파일 맨 아래에 이어 붙입니다.

## 2026-12-02 · Mobile · 매출 시트 갭 셀 기간 표기 누락 및 진행 바 완료 색 오류
- 관련 ID: FN-MO-01~10, R1-spec ⑤ 모바일 권고
- 발생 현상: 375px 실서버(8083) Playwright 확인에서 매출 갭 셀(`매출_세부_IFRS15後|사업부8|BWA|2300 BWA|BWA|2026-09-01|2026-09-30`)의 기간 위치가 `2026-09` 대신 `BWA`로 중복 표시됨. 최종 승인 완료(`4단계`) 상태에서도 진행 바 4번째 점이 완료(녹색) 대신 대기(테라코타)로 표시됨.
- 대상: `mobile/src/domain/thread.ts` (`parseGapCell`, `threadProgressStep`), `mobile/src/screens/Thread.tsx`
- 목적: OpEx(6파트)·매출(7파트) 양식 모두 월 기간을 정확히 표시하고, 최종 승인·마감 완료 시 4단계 진행 바를 모두 완료 색으로 표시
- 원래 의도한 결과: 매출·OpEx 갭 모두 `계정 · YYYY-MM` 형태로 표시되고, 최종 승인 완료 시 4개 점이 모두 녹색(`done`)으로 표시됨
- 해결방법 제안: `parseGapCell`에서 `parts[4]` 고정 인덱스 대신 `/^\d{4}-\d{2}/` 패턴으로 기간 파트를 찾고, `ProgressStep`에 `completed` 플래그를 추가
- 실제 해결방법: 제안대로 수정하고 `thread.test.ts`에 7파트 매출 키 및 `completed: true` 단위 테스트 추가
- 검증 결과: `npm run test:ci` 33/33 통과, `npm run build` 통과, 375px·390px·840px Playwright 실서버 확인에서 `BWA / 2026-09` 및 4점 녹색 완료 표시 확인

## 2026-12-02 · Mobile · 설정 화면 로그아웃 후 재로그인 시 설정 화면 잔류 및 401 발생
- 관련 ID: FN-MO-01, M-07
- 발생 현상: `#/settings`에서 로그아웃 후 다른 사용자로 재로그인하면 `#/threads` 목록 홈이 아니라 `#/settings`로 돌아감. 또한 로그아웃 완료 전 `/threads`로 먼저 이동하면 만료 직전 토큰으로 `/agent-threads`, `/cycles`를 호출해 401이 발생함.
- 대상: `mobile/src/screens/Settings.tsx`, `mobile/src/app/session.tsx`
- 목적: 로그아웃 완료 후 재로그인 시 항상 목록 홈(`/threads`)으로 진입하고 불필요한 401 요청을 막기
- 원래 의도한 결과: 로그아웃 시 401 없이 로그인 화면으로 전환되고, 재로그인 후 목록 홈이 바로 열림
- 해결방법 제안: `Settings.tsx`의 로그아웃 핸들러에서 `session.logout()` 완료 뒤 `navigate('/threads', { replace: true })` 실행
- 실제 해결방법: 제안대로 수정하고 `App.test.tsx`에서 로그아웃 후 해시 `#/threads` 이동 검증 추가. 아울러 개발 서버(`npm run dev`, 비네이티브)에서 `VITE_CELLSURE_API` 미지정 시 Vite 프록시(`/api/v1`)를 기본 사용하도록 `session.tsx` `DEFAULT_API` 보완
- 검증 결과: `npm run test:ci` 33/33 통과(전체 문장 88.94%), `npm run build` 통과, Playwright 375·390·840px 실서버 확인 완료
