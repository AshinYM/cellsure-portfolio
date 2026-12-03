import { cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import type { AnnualInsightsData } from '../api/annualInsights'
import type { ExplanationAuditReport } from '../api/explanationAudits'
import { renderApp } from '../test/app'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

async function showAnnualDemo() {
  fireEvent.click(await screen.findByRole('button', { name: '합성 예시 보기' }))
}

test('경영기획은 CellSure 주 메뉴에서 인사이트를 열고 상단에서 리포트를 바꾼다', async () => {
  renderApp('/home')
  fireEvent.click(await screen.findByRole('link', { name: '인사이트' }))
  const menu = await screen.findByRole('navigation', { name: '인사이트 메뉴' })
  expect(within(menu).getByRole('link', { name: '전사 월간 리포트' }).getAttribute('aria-current')).toBe('page')
  expect(screen.getByTestId('location').textContent).toBe('/insights')
  expect(screen.getByText('합성 데이터 · 2026년 10월 마감')).toBeTruthy()
  fireEvent.click(within(menu).getByRole('link', { name: '차년도 계획 제안' }))
  expect(screen.getByTestId('location').textContent).toBe('/insights?view=annual')
  await showAnnualDemo()
  expect(await screen.findByRole('heading', { name: '경상 유지보수 기준선 상향 검토' })).toBeTruthy()
})

test('조직 담당자의 주 메뉴와 직접 주소에서 인사이트 전사 수치를 숨긴다', async () => {
  renderApp('/insights', 'u-a1')
  expect(await screen.findByRole('heading', { name: '볼 수 없는 화면입니다' })).toBeTruthy()
  expect(screen.queryByRole('link', { name: '인사이트' })).toBeNull()
  expect(screen.queryByText('합성 데이터 · 2026년 10월 마감')).toBeNull()
})

test('월간 리포트는 결론 제목과 당월·누계 핵심 숫자를 보여 준다', async () => {
  renderApp('/insights')
  expect(await screen.findByRole('heading', { name: '10월 영업이익 6,980백만원, 계획 대비 83.1% 달성' })).toBeTruthy()
  const summary = within(screen.getByRole('region', { name: '월간 요약' }))
  expect(summary.getByText('당월 · 2026년 10월')).toBeTruthy()
  expect(summary.getByText('−1,420')).toBeTruthy()
  fireEvent.click(summary.getByRole('button', { name: '누계' }))
  expect(summary.getByText('누계 · 2026년 1~10월')).toBeTruthy()
  expect(summary.getByRole('region', { name: '직전 분기 대비' })).toBeTruthy()
})

test('조직을 바꾸면 요약과 월별 추이가 그 조직 기준으로 바뀐다', async () => {
  renderApp('/insights')
  fireEvent.change(await screen.findByRole('combobox', { name: '조직' }), { target: { value: '생산2본부' } })
  expect(screen.getByRole('heading', { name: '10월 생산2본부 영업비용 10,950백만원, 집행률 108.4%' })).toBeTruthy()
  expect(screen.queryByRole('region', { name: '직전 분기 대비' })).toBeNull()
  expect(screen.getByRole('button', { name: '영업이익' })).toHaveProperty('disabled', true)
  expect(screen.getByRole('heading', { name: '2026년 월별 생산2본부 영업비용 추이 — 계획 vs 실적' })).toBeTruthy()
})

test('월별 추이에서 월을 고르면 그 달의 계획·실적·누계 달성률을 읽는다', async () => {
  renderApp('/insights')
  fireEvent.click(await screen.findByRole('button', { name: '2026년 5월 보기' }))
  const detail = within(screen.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByRole('heading', { name: '2026년 5월' })).toBeTruthy()
  expect(detail.getByText('8,134')).toBeTruthy()
  expect(detail.getByText('96.8%')).toBeTruthy()
  expect(detail.getByText('105.4%')).toBeTruthy()
})

test('조직·계정 줄을 고르면 연결된 소명 목록을 보여 준다', async () => {
  renderApp('/insights')
  fireEvent.click(await screen.findByRole('button', { name: '경영지원본부 판매관리비' }))
  const detail = within(screen.getByRole('region', { name: '선택한 조직·계정 상세' }))
  expect(detail.getByRole('heading', { name: '경영지원본부 · 판매관리비' })).toBeTruthy()
  expect(detail.getByText('브랜드 캠페인 11월 이연')).toBeTruthy()
})

test('원인 범위를 고르면 해당 원인만 남기고 원인의 근거 소명을 보여 준다', async () => {
  renderApp('/insights')
  fireEvent.click(await screen.findByRole('button', { name: '한 조직 원인' }))
  expect(screen.queryByRole('button', { name: '니켈·리튬 국제시세 상승 −1,040' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '외주 가공 단가 재계약 −200' }))
  const detail = within(screen.getByRole('region', { name: '선택한 원인 상세' }))
  expect(detail.getByText(/근거 소명: DOC-123\./)).toBeTruthy()
})

const auditReport = (docId: string, overrides: Partial<ExplanationAuditReport>): ExplanationAuditReport => ({
  doc_id: docId, org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '수선유지비',
  sheet_type: 'OPEX', year_month: '2026-09', approval_status: 'UNAPPROVED', mentioned_items: [],
  reconciliation: { target_gap: 260000, explained_sum: 0, unexplained_gap: 260000, coverage_rate: '0', status: 'NO_AMOUNT_MENTIONED' },
  audit: { claimed_nature: '일회성' }, detected_defects: [], followup_questions: ['[금액 미기재] 실제 갭 2.6억원의 원인별 금액을 기입해 주세요.'],
  ...overrides,
})

test('소명 검증은 회차의 원장 데이터를 대기열로 보여 주고 고른 줄의 보완 질문을 복사한다', async () => {
  const read = vi.spyOn(api, 'explanationAudits').mockResolvedValue({
    year_month: '2026-09', total_count: 2, included_statuses: ['APPROVED', 'UNAPPROVED'], excluded_counts: {},
    items: [
      { source_text: '보수 자재를 샀습니다.', report: auditReport('doc-1', {}) },
      { source_text: '매출이 늘었습니다.', report: auditReport('doc-2', {
        org_name: '조직B', account_name: '제품매출', sheet_type: 'REVENUE', approval_status: 'APPROVED', followup_questions: [],
        mentioned_items: [{ raw_text: '조기 선적(4.8억원)', is_duplicate_or_subtotal: false, normalized_krw_thousand: 480000 }],
        reconciliation: { target_gap: 480000, explained_sum: 480000, unexplained_gap: 0, coverage_rate: '1', status: 'MATCHED' },
      }) },
    ],
  })
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
  renderApp('/insights?view=audit')
  const queue = within(await screen.findByRole('region', { name: '이번 회차 검토 대기열' }))
  expect(read).toHaveBeenCalledOnce()
  expect(screen.getByText('원장 데이터')).toBeTruthy()
  expect(queue.getByRole('button', { name: '확인 필요1' }).getAttribute('aria-pressed')).toBe('true')
  expect(queue.getByText('금액 미기재')).toBeTruthy()
  expect(queue.getAllByText('−260')).toHaveLength(2)
  const composition = within(screen.getByRole('region', { name: '원장 갭 구성' }))
  expect(composition.getByText('미확인 −260')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '선택한 질문 복사' }))
  expect(await screen.findByText('질문 1개를 복사했습니다.')).toBeTruthy()
  expect(writeText).toHaveBeenCalledWith('[조직A · 수선유지비] 소명 보완 요청\n1. [금액 미기재] 실제 갭 2.6억원의 원인별 금액을 기입해 주세요.')
  fireEvent.click(queue.getByRole('button', { name: '정상 일치1' }))
  expect(await screen.findByRole('region', { name: '원장 대사 결과' })).toBeTruthy()
  expect(screen.getByText(/확인할 사항이 없습니다/)).toBeTruthy()
})

test('검증할 소명이 없으면 빈 안내와 제외 사유를 보여 준다', async () => {
  vi.spyOn(api, 'explanationAudits').mockResolvedValue({
    year_month: '2026-09', total_count: 0, included_statuses: ['APPROVED'], excluded_counts: { REASON_WITHOUT_GAP: 2 }, items: [],
  })
  renderApp('/insights?view=audit')
  expect(await screen.findByText('검증할 소명이 없습니다')).toBeTruthy()
  expect(screen.getByText('검증에서 뺀 소명: 갭 없는 소명 2건')).toBeTruthy()
})

test('소명 검증 합성 예시는 별도로 열고, 체크를 모두 풀면 복사하지 않는다', async () => {
  vi.spyOn(api, 'explanationAudits').mockResolvedValue({ year_month: '2026-09', total_count: 0, included_statuses: ['APPROVED'], excluded_counts: {}, items: [] })
  renderApp('/insights?view=audit')
  fireEvent.click(await screen.findByRole('button', { name: '합성 예시 보기' }))
  expect(screen.getByText('합성 데이터 · 2026년 10월')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '경영지원본부 · 지급수수료' }))
  expect(screen.getByText(/소명 합계 −90 \(150\.0%\)가 원장 갭/)).toBeTruthy()
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: '선택한 질문 복사' }))
  expect(await screen.findByText('복사할 질문을 하나 이상 고르세요.')).toBeTruthy()
})

test('대화형 QnA는 기존 Agent 질문 API를 사용한다', async () => {
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/insights?view=qna')
  const question = await screen.findByRole('textbox', { name: '질문' })
  fireEvent.change(question, { target: { value: '4월 지급수수료 계획 대비 갭은?' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: '4월 지급수수료 계획 대비 갭은?' })
  expect(screen.queryByText('합성 데이터 · 2026년 10월')).toBeNull()
})

test('차년도 합성 예시는 계정을 바꾸면 합계·배지·근거와 기준선 산출 방식을 함께 바꾼다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  expect(screen.getByText('합성 데이터 · 2026년 12월 마감 · 2027년 계획 검토')).toBeTruthy()
  const cases = within(screen.getByRole('group', { name: '검토할 계정' }))
  expect(cases.getByRole('combobox', { name: '조직' })).toHaveProperty('value', '생산1본부')
  expect(cases.getByRole('combobox', { name: '계정' })).toHaveProperty('value', 'repair')
  const summary = within(screen.getByRole('region', { name: '경상 유지보수 기준선 상향 검토' }))
  expect(summary.getByText('2,058')).toBeTruthy()
  expect(summary.getByText('3,156')).toBeTruthy()
  expect(summary.getByText('−1,098')).toBeTruthy()
  expect(summary.getByText('(−34.8%)')).toBeTruthy()
  expect(summary.getByText('단위: 백만원')).toBeTruthy()
  expect(screen.getByRole('img', { name: '2026년 실적과 2027년 제출 계획' })).toBeTruthy()
  expect(screen.getByRole('note').textContent).toContain('최근 6개월 실적의 중앙값')

  fireEvent.change(cases.getByRole('combobox', { name: '조직' }), { target: { value: '구매실' } })
  expect(screen.getByRole('heading', { name: '분기 원재료 단가 범위 반영 검토' })).toBeTruthy()
  expect(screen.getByRole('note').textContent).toContain('선형 기준선')
  const cites = within(screen.getByRole('region', { name: '제안 근거' }))
  expect(cites.getByText('탄산리튬 수입 단가가 올랐습니다.')).toBeTruthy()
  expect(cites.getByText('2026-07 · 구매실 · 원재료비')).toBeTruthy()

  fireEvent.click(screen.getByRole('link', { name: '리포트 초안 열기' }))
  expect(await screen.findByRole('combobox', { name: '리포트 종류' })).toHaveProperty('value', 'ANNUAL')
})

test('연간 원장 조회가 기본이고 반복 원인·제안·근거와 기준선 밖 제출 계획을 표시한다', async () => {
  const months = (year: number) => Array.from({ length: 12 }, (_, index) => `${year}-${String(index + 1).padStart(2, '0')}`)
  const result: AnnualInsightsData = {
    start_month: '2026-01', end_month: '2026-12', plan_year: 2027,
    accounts: [{
      org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '광고선전비',
      history: months(2026).map((month, index) => ({ month, plan: '100000', actual: index === 0 ? null : '150000' })),
      submitted: months(2027).map(month => ({ month, amount: '100000' })),
      submitted_versions: [{ id: 'v1', status: 'PENDING_REVIEW' }],
      baseline: {
        model_type: 'OLS_LINEAR_TREND', is_synthetic_data: false, synthetic_notice: '',
        months: months(2027).map(year_month => ({ year_month, baseline: '150000', lo80: '130000', hi80: '170000' })),
      },
      baseline_status: 'READY',
    }],
    analysis: {
      recurring_causes: [{ group_key: 'cause', org_id: 'org-a', account_code: '5100', repeat_month_count: 2, cause_summaries: ['캠페인 집행 증가'] }],
      advice_items: [{ group_key: 'cause', advice_text: '편성 근거를 확인하세요.', citation_ids: ['REF-01'] }],
      citations: [{ ref_id: 'REF-01', doc_id: 'reason-1', year_month: '2026-02', evidence_quote: '캠페인 예산을 앞당겨 집행했습니다.' }],
      next_year_calendar: { summary_note: '' },
    },
  }
  const read = vi.spyOn(api, 'annualInsights').mockResolvedValue(result)
  renderApp('/insights?view=annual')
  expect(await screen.findByRole('combobox', { name: '계정' })).toBeTruthy()
  expect(screen.getByText('캠페인 집행 증가')).toBeTruthy()
  expect(read).toHaveBeenCalledOnce()
  expect(screen.getByText('원장 데이터')).toBeTruthy()
  const summary = within(screen.getByRole('region', { name: '기준선 대비 계획 과소 검토' }))
  expect(summary.getByText('1,200')).toBeTruthy()
  expect(summary.getByText('1,800')).toBeTruthy()
  expect(summary.getByText('−600')).toBeTruthy()
  expect(summary.getByText('상습 계획 초과 · 11개월 중 11개월')).toBeTruthy()
  expect(summary.getByText('제출 계획이 참고 범위 아래 · 12개월')).toBeTruthy()
  expect(summary.getByText('검토 중인 제출본 포함')).toBeTruthy()
  expect(summary.getByText('편성 근거를 확인하세요.')).toBeTruthy()
  expect(screen.getByText('캠페인 예산을 앞당겨 집행했습니다.')).toBeTruthy()
  expect(screen.getByRole('note').textContent).toContain('선형 기준선')
})

test('차년도 검토 항목이 150개여도 선택 상자 두 개만 표시하고 조직별 계정을 고른다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2026-01', end_month: '2026-12', plan_year: 2027,
    accounts: Array.from({ length: 150 }, (_, index) => ({
      org_id: `org-${Math.floor(index / 30)}`, org_name: `조직${Math.floor(index / 30) + 1}`,
      account_code: String(index % 30), account_name: `계정${index % 30 + 1}`,
      history: [{ month: '2026-12', plan: '100', actual: '120' }], submitted: [], submitted_versions: [],
      baseline: null, baseline_status: 'HISTORY_INCOMPLETE' as const,
    })),
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  const choices = within(await screen.findByRole('group', { name: '검토할 계정' }))
  expect(choices.getAllByRole('combobox')).toHaveLength(2)
  expect(choices.queryAllByRole('button')).toHaveLength(0)
  const org = choices.getByRole('combobox', { name: '조직' })
  const account = choices.getByRole('combobox', { name: '계정' })
  expect(within(org).getAllByRole('option')).toHaveLength(5)
  expect(within(account).getAllByRole('option')).toHaveLength(30)
  fireEvent.change(account, { target: { value: within(account).getByRole('option', { name: '계정30' }).getAttribute('value') } })
  expect(screen.getByRole('region', { name: '차년도 계획 검토' }).textContent).toContain('조직1 · 계정30')
  fireEvent.change(org, { target: { value: '조직5' } })
  expect(screen.getByRole('region', { name: '차년도 계획 검토' }).textContent).toContain('조직5 · 계정1')
  expect(within(account).getAllByRole('option')).toHaveLength(30)
})

test('기준선을 계산하지 못한 계정은 합계 대신 이유를 보여 준다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2026-01', end_month: '2026-12', plan_year: 2027,
    accounts: [{
      org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '광고선전비',
      history: [{ month: '2026-12', plan: '100', actual: '120' }], submitted: [], submitted_versions: [],
      baseline: null, baseline_status: 'HISTORY_INCOMPLETE',
    }],
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  expect(await screen.findByText('실적과 제출 계획에서 눈에 띄는 차이가 없습니다.')).toBeTruthy()
  expect(screen.getAllByText('—')).toHaveLength(3)
  expect(screen.getByRole('note').textContent).toContain('최소 6개월 연속')
  expect(screen.getByText('이 계정에 연결된 소명 근거가 없습니다.')).toBeTruthy()
})

test('원장 조회가 비면 별도 합성 보기를 열기 전까지 예시 수치를 섞지 않는다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2025-11', end_month: '2026-10', plan_year: 2027, accounts: [],
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  expect(await screen.findByText('조회 가능한 실적과 제출 계획이 없습니다')).toBeTruthy()
  expect(screen.queryByText('합성 데이터 · 2026년 12월 마감 · 2027년 계획 검토')).toBeNull()
  expect(screen.queryByRole('button', { name: '구매실 · 원재료비' })).toBeNull()
})
