import { expect, test } from 'vitest'
import type { AgentRun } from '../../api/agent'
import { buildReportMessage, REPORT_HEADER, reportFileName, reportMarkdown, reportMeta } from './report'

const run = (overrides: Partial<AgentRun> = {}): AgentRun => ({
  agent_run_id: 'agent-run-1', agent_run_kind: 'ASK', agent_run_status: 'SUCCEEDED', requester_app_user_id: 'u-p1',
  document_version_id: null, collection_cycle_id: 'cycle-1', parent_agent_run_id: null,
  agent_run_message: buildReportMessage('MONTHLY', '2026-09'), agent_run_reply_text: '9월 실적은 다음과 같습니다.[^1]\n\n[^1]: 출처 DB',
  agent_proposal_ids: [], agent_run_error_code: null, agent_run_error_message: null, agent_run_attempt_count: 1,
  agent_run_created_at: '2026-10-02T01:00:00Z', agent_run_finished_at: '2026-10-02T01:00:20Z', agent_run_row_version: 3,
  ...overrides,
})

test('요청문은 머리표로 시작하고 숫자·각주·초안 원칙을 적으며 2000자를 넘지 않는다', () => {
  const message = buildReportMessage('ANNUAL', '2026년')

  expect(message.startsWith(`${REPORT_HEADER} 연간 갭 분석·내년 계획 제안 | 2026년\n`)).toBe(true)
  expect(message).toContain('DB 조회 결과만')
  expect(message).toContain('출처 각주')
  expect(message).toContain('초안')
  expect(message.length).toBeLessThanOrEqual(2000)
})

test('머리표가 있는 질문 실행만 리포트로 읽고 종류·대상을 되돌려 준다', () => {
  expect(reportMeta(run())).toEqual({ kind: 'MONTHLY', kindLabel: '월간 실적 요약', target: '2026-09', title: '월간 실적 요약 · 2026-09' })
  expect(reportMeta(run({ agent_run_message: buildReportMessage('ANNUAL', '2026년') }))).toMatchObject({ kind: 'ANNUAL', target: '2026년' })
  expect(reportMeta(run({ agent_run_message: '지금 회차 상태는?' }))).toBeNull()
  expect(reportMeta(run({ agent_run_kind: 'DRAFT_REASON' }))).toBeNull()
  expect(reportMeta(run({ agent_run_message: '' }))).toBeNull()
  expect(reportMeta(run({ agent_run_message: `${REPORT_HEADER} 모르는 종류 | 2026-09` }))).toBeNull()
})

test('파일명은 대상과 종류에서 공백·가운뎃점을 정리해 만든다', () => {
  expect(reportFileName(reportMeta(run())!)).toBe('CellSure_리포트_2026-09_월간실적요약.md')
  expect(reportFileName(reportMeta(run({ agent_run_message: buildReportMessage('ANNUAL', '2026년') }))!)).toBe('CellSure_리포트_2026년_연간갭분석_내년계획제안.md')
})

test('내려받는 문서는 제목·생성 시각·초안 표시·본문 순서의 Markdown이다', () => {
  const markdown = reportMarkdown(run())

  expect(markdown.startsWith('# 월간 실적 요약 · 2026-09\n')).toBe(true)
  expect(markdown).toContain('- 생성 시각: 2026-10-02 10:00')
  expect(markdown).toContain('- 대상: 2026-09')
  expect(markdown).toContain('AI 초안 · 사람이 검토 후 확정')
  expect(markdown.indexOf('AI 초안')).toBeLessThan(markdown.indexOf('9월 실적은'))
  expect(markdown.endsWith('[^1]: 출처 DB\n')).toBe(true)
})
