import { cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import type { AnnualInsightsData } from '../api/annualInsights'
import type { ExplanationAuditReport } from '../api/explanationAudits'
import { renderApp } from '../test/app'
import { monthlyCausesOctober } from '../test/monthlyCauses'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

async function showAnnualDemo() {
  fireEvent.click(await screen.findByRole('button', { name: '합성 예시 보기' }))
}

test('경영기획은 CellSure 주 메뉴에서 인사이트를 열고 상단에서 리포트를 바꾼다', async () => {
  vi.spyOn(api, 'monthlyCauses').mockResolvedValue(monthlyCausesOctober)
  renderApp('/home')
  fireEvent.click(await screen.findByRole('link', { name: '인사이트' }))
  const menu = await screen.findByRole('navigation', { name: '인사이트 메뉴' })
  expect(within(menu).getByRole('link', { name: '전사 월간 리포트' }).getAttribute('aria-current')).toBe('page')
  expect(screen.getByTestId('location').textContent).toBe('/insights')
  expect(await screen.findByText('2026년 10월 마감')).toBeTruthy()
  expect(screen.getByText('원장 데이터')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '합성 예시 보기' }))
  expect(screen.getByText('합성 데이터')).toBeTruthy()
  const orgSelect = within(screen.getByRole('combobox', { name: '조직' }))
  expect(orgSelect.getAllByRole('option').map(option => option.textContent)).toEqual(['전사', '조직A', '조직B', '조직C', '조직D', '조직E'])
  fireEvent.click(within(menu).getByRole('link', { name: '차년도 계획 제안' }))
  expect(screen.getByTestId('location').textContent).toBe('/insights?view=annual')
  await showAnnualDemo()
  expect(await screen.findByRole('table', { name: '차년도 계획 검토 목록' })).toBeTruthy()
})

test('조직 담당자의 주 메뉴와 직접 주소에서 인사이트 전사 수치를 숨긴다', async () => {
  renderApp('/insights', 'u-a1')
  expect(await screen.findByRole('heading', { name: '볼 수 없는 화면입니다' })).toBeTruthy()
  expect(screen.queryByRole('link', { name: '인사이트' })).toBeNull()
  expect(screen.queryByText('2026년 10월 마감')).toBeNull()
})

test('월간 리포트는 당월·누계 핵심 숫자와 조직별 영향을 먼저 보여 준다', async () => {
  renderApp('/insights?sample=1')
  expect(await screen.findByRole('heading', { name: '월간 실적 요약' })).toBeTruthy()
  const summary = within(screen.getByRole('region', { name: '월간 요약' }))
  const metrics = within(summary.getByLabelText('영업이익 계획 대비 실적'))
  expect(summary.getByText('전사 · 당월 · 2026년 10월')).toBeTruthy()
  expect(metrics.getByText('6,980,000')).toBeTruthy()
  expect(metrics.getByText('△1,420,000')).toBeTruthy()
  expect(metrics.getByText('83.1%')).toBeTruthy()
  const overview = within(screen.getByRole('region', { name: '조직별 영업이익 영향' }))
  expect(overview.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '조직B△900,000', '조직C△850,000', '조직A+480,000', '조직E△380,000', '조직D+230,000',
  ])
  const mapLink = overview.getByRole('link', { name: '원인 경로 보기' })
  expect(mapLink.getAttribute('href')).toBe('#monthly-cause-map')
  expect(document.getElementById('monthly-cause-map')?.contains(screen.getByRole('group', { name: '원인 · 조직 · 계정 연결' }))).toBe(true)
  fireEvent.click(summary.getByRole('button', { name: '누계' }))
  expect(summary.getByText('전사 · 누계 · 2026년 1~10월')).toBeTruthy()
  expect(metrics.getByText('+151,000')).toBeTruthy()
  fireEvent.click(summary.getByText('지표별 실적과 기간 비교'))
  expect(summary.getByRole('region', { name: '직전 분기 대비' })).toBeTruthy()
})

test('조직을 바꾸면 요약, 추이, 원인 경로와 상세가 같은 조직을 보여 준다', async () => {
  renderApp('/insights?sample=1')
  fireEvent.change(await screen.findByRole('combobox', { name: '조직' }), { target: { value: 'C' } })
  const metrics = within(screen.getByLabelText('영업비용 계획 대비 실적'))
  expect(metrics.getByText('10,950,000')).toBeTruthy()
  expect(metrics.getByText('108.4%')).toBeTruthy()
  expect(screen.queryByRole('region', { name: '직전 분기 대비' })).toBeNull()
  expect(screen.getByRole('button', { name: '영업이익' })).toHaveProperty('disabled', true)
  expect(screen.getByRole('heading', { name: '월별 조직C 영업비용 추이' })).toBeTruthy()
  const overview = within(screen.getByRole('region', { name: '계정별 영업이익 영향' }))
  expect(overview.getAllByRole('listitem').map(row => row.textContent)).toEqual(['외주가공비△510,000', '원재료비△340,000'])
  expect(screen.queryByRole('heading', { name: /계획 대비 영업이익 증감 요인/ })).toBeNull()
  const impacts = within(screen.getByRole('region', { name: '10월 조직·계정별 영업이익 영향' }))
  expect(impacts.queryByRole('button', { name: '조직B 원재료비' })).toBeNull()
  const impactTotal = within(impacts.getByRole('row', { name: /조직C 영업이익 영향 합계/ }))
  expect(impactTotal.getByRole('cell', { name: '△850,000' })).toBeTruthy()
  expect(impacts.queryByText(/DOC-104/)).toBeNull()
  const flow = within(screen.getByRole('group', { name: '원인 · 조직 · 계정 연결' }))
  expect(flow.queryByText('조직B')).toBeNull()
  expect(flow.getByRole('button', { name: '니켈·리튬 국제시세 상승 △340,000' })).toBeTruthy()
  expect(screen.getByText('조직C · 표시된 원인 합계 △850,000')).toBeTruthy()
  const detail = within(screen.getByRole('region', { name: '선택한 원인 상세' }))
  expect(detail.getByText('조직C · 원재료비')).toBeTruthy()
  expect(detail.queryByText(/조직B|DOC-104/)).toBeNull()
  fireEvent.change(screen.getByRole('combobox', { name: '조직' }), { target: { value: '전사' } })
  const factors = within(screen.getByRole('region', { name: '계획 대비 영업이익 증감 요인' }))
  const bars = within(factors.getByRole('list', { name: '계정별 영업이익 영향' }))
  expect(factors.getByText('△1,420,000')).toBeTruthy()
  expect(bars.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '원재료비△1,240,000', '외주가공비△510,000', '제품매출+480,000', '기타 영업비용△380,000', '판매관리비+230,000',
  ])
})

test('월별 추이에서 월을 고르면 그 달의 계획·실적·누계 달성률을 읽는다', async () => {
  renderApp('/insights?sample=1')
  fireEvent.click(await screen.findByRole('button', { name: '2026년 5월 보기' }))
  const detail = within(screen.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByRole('heading', { name: '2026년 5월' })).toBeTruthy()
  expect(detail.getByText('8,134,000')).toBeTruthy()
  expect(detail.getByText('96.8%')).toBeTruthy()
  expect(detail.getByText('105.4%')).toBeTruthy()
  fireEvent.keyDown(screen.getByRole('button', { name: '2026년 5월 보기' }), { key: 'ArrowRight' })
  expect(detail.getByRole('heading', { name: '2026년 6월' })).toBeTruthy()
})

test('조직·계정 줄을 고르면 연결된 소명 목록을 보여 준다', async () => {
  renderApp('/insights?sample=1')
  fireEvent.click(await screen.findByRole('button', { name: '조직D 판매관리비' }))
  const detail = within(screen.getByRole('region', { name: '선택한 조직·계정 상세' }))
  expect(detail.getByRole('heading', { name: '조직D · 판매관리비' })).toBeTruthy()
  expect(detail.getByText('브랜드 캠페인 11월 이연')).toBeTruthy()
})

test('원인 범위를 고르면 해당 원인만 남기고 원인의 근거 소명을 보여 준다', async () => {
  renderApp('/insights?sample=1')
  fireEvent.click(await screen.findByRole('button', { name: '한 조직 원인' }))
  expect(screen.queryByRole('button', { name: '니켈·리튬 국제시세 상승 △1,040,000' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '외주 가공 단가 재계약 △200,000' }))
  const detail = within(screen.getByRole('region', { name: '선택한 원인 상세' }))
  expect(detail.getByText('근거 소명 DOC-123')).toBeTruthy()
})

test('원인 경로에서 조직·계정 카드를 고르면 연결된 원인을 보여 준다', async () => {
  renderApp('/insights?sample=1')
  const flow = within(await screen.findByRole('group', { name: '원인 · 조직 · 계정 연결' }))
  fireEvent.click(flow.getByRole('button', { name: '조직C △850,000' }))
  expect(flow.getByRole('button', { name: '조직C △850,000' }).getAttribute('aria-pressed')).toBe('true')
  const org = within(screen.getByRole('region', { name: '선택한 조직 상세' }))
  expect(org.getByRole('heading', { name: '조직C △850,000' })).toBeTruthy()
  expect(org.getAllByRole('listitem').map(item => item.textContent)).toEqual([
    '니켈·리튬 국제시세 상승 · 원재료비△340,000', '유럽 OEM 물량 조기 수주 · 외주가공비△310,000', '외주 가공 단가 재계약 · 외주가공비△200,000',
  ])
  fireEvent.keyDown(flow.getByRole('button', { name: '원재료비 △1,240,000' }), { key: 'Enter' })
  const account = within(screen.getByRole('region', { name: '선택한 계정 상세' }))
  expect(account.getAllByRole('listitem').map(item => item.textContent)).toEqual([
    '니켈·리튬 국제시세 상승 · 조직B△700,000', '니켈·리튬 국제시세 상승 · 조직C△340,000', '1라인 수율 저하 · 조직B△200,000',
  ])
  expect(screen.queryByRole('region', { name: '선택한 원인 상세' })).toBeNull()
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
        org_id: 'org-b', org_name: '조직B', account_name: '제품매출', sheet_type: 'REVENUE', approval_status: 'APPROVED', followup_questions: [],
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
  expect(queue.getByRole('button', { name: '확인 필요 1건' }).getAttribute('aria-pressed')).toBe('true')
  expect(queue.getByText('금액 미기재')).toBeTruthy()
  expect(queue.getByText('△260,000')).toBeTruthy()
  const composition = within(screen.getByRole('region', { name: '원장 대사 결과' }))
  expect(composition.getAllByText('△260,000')).toHaveLength(2)
  expect(composition.getByText('미확인 금액')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '선택한 질문 복사' }))
  expect(await screen.findByText('질문 1개를 복사했습니다.')).toBeTruthy()
  expect(writeText).toHaveBeenCalledWith('[조직A · 수선유지비] 소명 보완 요청\n1. [금액 미기재] 실제 갭 2.6억원의 원인별 금액을 기입해 주세요.')
  fireEvent.click(queue.getByRole('button', { name: '정상 일치 1건' }))
  expect(await screen.findByRole('heading', { name: '조직B · 제품매출' })).toBeTruthy()
  expect(screen.getByText('확인할 사항이 없습니다.')).toBeTruthy()
})

test('검증할 소명이 없으면 빈 안내와 제외 사유를 보여 준다', async () => {
  vi.spyOn(api, 'explanationAudits').mockResolvedValue({
    year_month: '2026-09', total_count: 0, included_statuses: ['APPROVED'], excluded_counts: { REASON_WITHOUT_GAP: 2 }, items: [],
  })
  renderApp('/insights?view=audit')
  expect(await screen.findByText('검증할 소명이 없습니다')).toBeTruthy()
  expect(screen.getByText('검증 제외 · 갭 없는 소명 2건')).toBeTruthy()
})

test('소명 검증 합성 예시는 별도로 열고, 체크를 모두 풀면 복사하지 않는다', async () => {
  vi.spyOn(api, 'explanationAudits').mockResolvedValue({ year_month: '2026-09', total_count: 0, included_statuses: ['APPROVED'], excluded_counts: {}, items: [] })
  renderApp('/insights?view=audit')
  fireEvent.click(await screen.findByRole('button', { name: '합성 예시 보기' }))
  expect(screen.getByText('합성 데이터 · 2026년 10월')).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: '조직' }), { target: { value: 'D' } })
  const queue = within(screen.getByRole('region', { name: '이번 회차 검토 대기열' }))
  expect(queue.queryByText('외주가공비')).toBeNull()
  expect(queue.getByRole('button', { name: /조직D · 지급수수료/ }).getAttribute('aria-pressed')).toBe('true')
  const detail = within(screen.getByRole('region', { name: '선택한 소명 검토' }))
  expect(detail.getByText('150.0%')).toBeTruthy()
  expect(detail.getByText('초과 소명 금액')).toBeTruthy()
  expect(detail.getByText(/회계 감사 추가 보수 4천만원이 발생했습니다/)).toBeTruthy()
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: '선택한 질문 복사' }))
  expect(await screen.findByText('복사할 질문을 하나 이상 고르세요.')).toBeTruthy()
})

test('인사이트 탭에 분석 대화가 없고 기존 QnA 주소는 월간 리포트로 열린다', async () => {
  renderApp('/insights?view=qna')
  const menu = within(await screen.findByRole('navigation', { name: '인사이트 메뉴' }))
  expect(menu.getAllByRole('link').map((link) => link.textContent)).toEqual(['전사 월간 리포트', '소명 검증', '차년도 계획 제안'])
  expect(menu.getByRole('link', { name: '전사 월간 리포트', current: 'page' })).toBeTruthy()
  expect(screen.queryByRole('textbox', { name: /질문/ })).toBeNull()
})

test('차년도 합성 예시는 검토 목록에서 계정을 선택하면 비교와 근거를 함께 바꾼다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  expect(screen.getByText('합성 예시')).toBeTruthy()
  const list = within(screen.getByRole('table', { name: '차년도 계획 검토 목록' }))
  expect(list.getAllByRole('row')).toHaveLength(4)
  expect(list.getByRole('button', { name: '구매실 · 원재료비' }).getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(list.getByRole('button', { name: '생산1본부 · 수선유지비' }))
  const summary = within(screen.getByRole('region', { name: '생산1본부 · 수선유지비' }))
  expect(summary.getByText('2,058,000')).toBeTruthy()
  expect(summary.getByText('3,156,000')).toBeTruthy()
  expect(summary.getByText('(△34.8%)')).toBeTruthy()
  expect(summary.getByRole('img', { name: '2026년 1월부터 2026년 12월까지의 확정 실적과 2027년 제출 계획' }).querySelector('.annual-plan-line')).toBeTruthy()
  expect(screen.getByRole('note', { name: '기준선 산출 방식' }).textContent).toContain('최근 6개월 실적의 중앙값')

  fireEvent.click(list.getByRole('button', { name: '구매실 · 원재료비' }))
  expect(screen.getByRole('note').textContent).toContain('선형 기준선')
  const checks = within(screen.getByRole('region', { name: '경영기획이 확인할 사항' }))
  expect(checks.getByText('제출안의 단가·물량 가정과 산정 근거를 확인하세요.')).toBeTruthy()
  expect(checks.getByText('반복 3개월')).toBeTruthy()
  expect(checks.getByText('탄산리튬 수입 단가가 올랐습니다.')).toBeTruthy()
  expect(checks.getByText('2026년 7월')).toBeTruthy()

  fireEvent.click(screen.getByRole('link', { name: '리포트 초안 열기' }))
  expect(await screen.findByRole('combobox', { name: '리포트 종류' })).toHaveProperty('value', 'ANNUAL')
})

test('차년도 검토 목록은 조직 이름을 눌러도 같은 줄을 선택한다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  const list = within(screen.getByRole('table', { name: '차년도 계획 검토 목록' }))
  const org = list.getByRole('button', { name: '생산1본부 조직 · 수선유지비' })
  expect(org.getAttribute('aria-pressed')).toBe('false')

  fireEvent.click(org)
  expect(list.getByRole('button', { name: '생산1본부 조직 · 수선유지비' }).getAttribute('aria-pressed')).toBe('true')
  expect(list.getByRole('button', { name: '생산1본부 · 수선유지비' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('region', { name: '생산1본부 · 수선유지비' })).toBeTruthy()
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
  const list = within(await screen.findByRole('table', { name: '차년도 계획 검토 목록' }))
  expect(list.getByText('검토 중')).toBeTruthy()
  expect(list.getByText('12 / 12개월')).toBeTruthy()
  expect(list.getByText('△600,000')).toBeTruthy()
  expect(read).toHaveBeenCalledOnce()
  const summary = within(screen.getByRole('region', { name: '조직A · 광고선전비' }))
  expect(summary.getByText('1,200,000')).toBeTruthy()
  expect(summary.getByText('1,800,000')).toBeTruthy()
  const departures = within(summary.getByRole('table', { name: '주요 이탈 월' }))
  expect(departures.getAllByRole('row')).toHaveLength(4)
  expect(departures.getAllByText('참고 범위 하회')).toHaveLength(3)
  fireEvent.click(summary.getByRole('button', { name: '이탈 월 12개 모두 보기' }))
  expect(departures.getAllByRole('row')).toHaveLength(13)
  const checks = within(screen.getByRole('region', { name: '경영기획이 확인할 사항' }))
  expect(checks.getByText(/비교 가능한 11개월 중 11개월/)).toBeTruthy()
  expect(checks.getByText('편성 근거를 확인하세요.')).toBeTruthy()
  expect(checks.getByText('반복 2개월')).toBeTruthy()
  expect(checks.getByText('캠페인 예산을 앞당겨 집행했습니다.')).toBeTruthy()
})

test('차년도 검토 항목이 많으면 처음 5개만 보여주고 전체 목록을 조직별로 탐색한다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2026-01', end_month: '2026-12', plan_year: 2027,
    accounts: Array.from({ length: 150 }, (_, index) => ({
      org_id: `org-${Math.floor(index / 30)}`, org_name: `조직${Math.floor(index / 30) + 1}`,
      account_code: String(index % 30), account_name: `계정${index % 30 + 1}`,
      history: [{ month: '2026-12', plan: '100', actual: '120' }], submitted: [], submitted_versions: [],
      baseline: null, baseline_status: 'PLAN_INCOMPLETE' as const,
    })),
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  const list = within(await screen.findByRole('table', { name: '차년도 계획 검토 목록' }))
  expect(list.getAllByRole('row')).toHaveLength(6)
  expect(list.getAllByText('계획 제출 미완료')).toHaveLength(5)
  expect(list.getAllByText('미제출')).toHaveLength(5)
  fireEvent.click(screen.getByRole('button', { name: '전체 150개 보기' }))
  expect(list.getAllByRole('row')).toHaveLength(11)
  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(list.getByRole('button', { name: '조직1 · 계정11' })).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: '조직' }), { target: { value: 'org-4' } })
  const selected = list.getByRole('button', { name: '조직5 · 계정6' })
  fireEvent.click(selected)
  expect(selected.getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('region', { name: '조직5 · 계정6' })).toBeTruthy()
  expect(list.queryByRole('button', { name: /조직1/ })).toBeNull()
})

test('차년도 차트는 두 해에 걸친 실제 연월과 미집계 구간을 표시한다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2025-11', end_month: '2026-10', plan_year: 2027,
    accounts: [{
      org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '광고선전비',
      history: [
        { month: '2026-10', plan: '100', actual: '120' },
        { month: '2025-12', plan: '100', actual: '105' },
        { month: '2025-11', plan: '100', actual: '110' },
        { month: '2026-09', plan: '100', actual: null },
      ],
      submitted: [], submitted_versions: [],
      baseline: null, baseline_status: 'HISTORY_INCOMPLETE',
    }],
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  expect(await screen.findByText('확정 실적 이력 부족')).toBeTruthy()
  expect(screen.queryByRole('table', { name: '주요 이탈 월' })).toBeNull()
  expect(screen.getByRole('note').textContent).toContain('최소 6개월 연속')
  const chart = screen.getByRole('img', { name: '2025년 11월부터 2026년 10월까지의 확정 실적과 2027년 제출 계획' })
  const chartLabels = within(chart)
  expect(chartLabels.getByText('25.11')).toBeTruthy()
  expect(chartLabels.getByText('26.10')).toBeTruthy()
  expect(chartLabels.getByText('2026년 10월 확정 실적 120')).toBeTruthy()
  expect(chartLabels.queryByText(/2026년 9월 확정 실적/)).toBeNull()
  expect(chart.querySelectorAll('.annual-actual')).toHaveLength(1)
  expect(chart.querySelectorAll('.annual-actual-point')).toHaveLength(3)
  expect(screen.getByText('승인 소명에서 확인된 반복 원인이 없습니다.')).toBeTruthy()
})

test('원장 조회가 비면 별도 합성 보기를 열기 전까지 예시 수치를 섞지 않는다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2025-11', end_month: '2026-10', plan_year: 2027, accounts: [],
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  expect(await screen.findByText('조회 가능한 실적과 제출 계획이 없습니다')).toBeTruthy()
  expect(screen.queryByText('합성 예시')).toBeNull()
  expect(screen.queryByRole('button', { name: '구매실 · 원재료비' })).toBeNull()
})

test('차년도 계획 상세 그래프는 넓은 화면에서 높이 420px을 넘지 않아 viewBox가 1.3배 넘게 늘어나지 않는다', async () => {
  const { readFileSync } = await import('node:fs')
  const css = readFileSync(`${import.meta.dirname}/insights/annual.css`, 'utf8')
  const plot = /\.annual-plot\s*\{([^}]*)\}/.exec(css)?.[1] ?? ''
  expect(plot).toMatch(/max-height:\s*420px/)
  expect(plot).toMatch(/min-width:\s*640px/)
})
