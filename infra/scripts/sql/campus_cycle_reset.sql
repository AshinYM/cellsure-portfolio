-- 캠퍼스 회차·업로드 데이터 정리(12/3 BE 회차 가드레일 요청, Infra). campus_db_registration.py의 reset 모드 전용.
-- 등록 SQL(be/cellsure/db/seed/campus_registration.sql)의 BEGIN 바로 뒤에 끼워 같은 트랜잭션에서 실행한다.
-- 등록 SQL은 이미 있는 회차를 건드리지 않으므로, 옛 시드(9월만 OPEN)를 지워야 1~12월이 미개시(NOT_OPENED)로 다시 들어간다.
-- 등록이 하나라도 실패하면 이 정리도 함께 되돌아간다. 실행 전에 Job이 pg_dump 백업을 S3에 올리고 확인한다.
--
-- 남기는 표: 조직·계정·조직 배정·양식·양식 개정·코드표·갭 정책·감사 기록·모바일 세션(RESET_KEEPS와 같아야 한다).
-- 지우는 표: 원장과 그 아래 업로드·파싱·갭·소명·검토·조정·시나리오·알림·검색 문서·Agent 기록, 회차·제출 대상.
--   원장은 등록 SQL만 만든다(첨부1 2026, 조직마다 하나). 같은 트랜잭션에서 등록 SQL이 다시 만든다.
-- CASCADE를 쓰지 않는다. 남기는 표가 지우는 표를 참조하면 PostgreSQL이 멈추게 해 다른 표가 조용히 비지 않게 한다.
-- S3 원본 객체는 지우지 않는다(행만 지워 고아 객체로 남는다).
TRUNCATE
  agent_messages, notifications, agent_proposals, agent_runs,
  search_document_vectors, search_documents, scenario_versions, scenarios,
  adjustment_items, adjustment_sets,
  review_reasons, reason_gaps, reason_revisions, gap_reasons,
  gap_cells, gap_comparisons, review_events,
  parse_issues, cell_contributions, cell_values, data_rows, version_sheets, parse_runs,
  document_versions, file_assets,
  cycle_targets, collection_cycles, ledgers;
