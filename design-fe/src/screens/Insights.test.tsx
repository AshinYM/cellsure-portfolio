import { cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import type { AnnualInsightsData } from '../api/annualInsights'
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
  expect(await screen.findByRole('heading', { name: '차년도 계획 검토 우선순위' })).toBeTruthy()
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

test('소명 검증은 금액이 표시되는 경우에만 원문과 이력에 단위를 표시한다', async () => {
  renderApp('/insights?view=audit')
  await screen.findByRole('region', { name: '현업 제출 소명 원문' })
  const prose = () => within(screen.getByRole('region', { name: '현업 제출 소명 원문' }))
  const history = () => within(screen.getByRole('region', { name: '최근 12개월 소명 이력' }))
  expect(prose().getByText('단위: 천원')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '논리 결함 · 미승인' }))
  expect(prose().queryByText('단위: 천원')).toBeNull()
  expect(history().getByText('단위: 천원')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '정상 일치' }))
  expect(history().queryByText('단위: 천원')).toBeNull()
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

test('차년도 추세의 금액 눈금과 정규화 산출 영역에 각각 단위를 표시한다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  const forecast = await screen.findByRole('region', { name: '과거 실적과 차년도 제출 계획' })
  expect(within(forecast).getByText('단위: 천원')).toBeTruthy()
  fireEvent.click(screen.getByText('경상 실적 보정과 월별 배분 참고'))
  const normalization = screen.getByRole('region', { name: '정상화 경상 실적 산출 과정' })
  expect(within(normalization).getByText('단위: 천원')).toBeTruthy()
  expect(within(screen.getByRole('region', { name: '차년도 계획 검토 우선순위' })).getByText('단위: 천원')).toBeTruthy()
})

test('차년도 추세에서 데이터가 표시되지 않는 두 달을 건너뛰고 월별 계획과 기준선을 비교한다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  fireEvent.click(await screen.findByRole('button', { name: '생산1본부 · 수선유지비' }))
  const forecast = within(screen.getByRole('region', { name: '과거 실적과 차년도 제출 계획' }))
  expect(forecast.getByText('2026.11–12')).toBeTruthy()
  expect(forecast.queryByRole('button', { name: '2026년 11월 확정 실적' })).toBeNull()
  const lastActual = forecast.getByRole('button', { name: '2026년 10월 확정 실적' })
  fireEvent.click(lastActual)
  const detail = within(forecast.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByText('360,000')).toBeTruthy()
  expect(detail.getByText('240,000')).toBeTruthy()
  expect(detail.getByText('+120,000')).toBeTruthy()
  fireEvent.keyDown(lastActual, { key: 'ArrowRight' })
  expect(forecast.getByRole('button', { name: '2027년 1월 제출 계획' }).getAttribute('aria-pressed')).toBe('true')
  expect(detail.getByText('150,000')).toBeTruthy()
  expect(detail.getByText('−60,000 (−28.6%)')).toBeTruthy()
  expect(detail.getByText('175,000 ~ 245,000')).toBeTruthy()
  expect(detail.getByText('참고 범위 하회')).toBeTruthy()
})

test('검토할 조직·계정을 바꾸면 새 계획의 참고 범위 초과를 표시한다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  fireEvent.click(await screen.findByRole('button', { name: '마케팅팀 · 광고선전비' }))
  const forecast = within(screen.getByRole('region', { name: '과거 실적과 차년도 제출 계획' }))
  fireEvent.click(forecast.getByRole('button', { name: '2027년 12월 제출 계획' }))
  const detail = within(forecast.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByText('380,000')).toBeTruthy()
  expect(detail.getByText('참고 범위 상회')).toBeTruthy()
})

test('경영기획은 차이 규모 순으로 조직·계정을 검토하고 소명 근거를 확인한다', async () => {
  renderApp('/insights?view=annual')
  await showAnnualDemo()
  const queue = within(await screen.findByRole('region', { name: '차년도 계획 검토 우선순위' }))
  const [first, second, third] = queue.getAllByRole('button')
  expect([first, second, third].map((button) => button.textContent)).toEqual([
    '구매실 · 원재료비', '생산1본부 · 수선유지비', '마케팅팀 · 광고선전비',
  ])
  expect(first.getAttribute('aria-pressed')).toBe('true')
  expect(within(queue.getAllByRole('row')[1]).getByText('하회 12개월 · 상회 0개월')).toBeTruthy()
  fireEvent.click(second)
  const proposal = within(screen.getByRole('region', { name: '계획 반영 제안' }))
  expect(proposal.getByText('10 / 12개월')).toBeTruthy()
  fireEvent.click(proposal.getByText('소명 근거 2건'))
  expect(proposal.getByText(/2026년 10월 · DOC-088/)).toBeTruthy()

  fireEvent.click(screen.getByRole('link', { name: '연간 리포트 초안 열기' }))
  expect(await screen.findByRole('combobox', { name: '리포트 종류' })).toHaveProperty('value', 'ANNUAL')
  expect(screen.getByRole('combobox', { name: '대상 연도' })).toBeTruthy()
})


test('연간 원장 조회가 기본이고 소명과 차년도 제출·기준선을 각각 표시한다', async () => {
  const result: AnnualInsightsData = {
    start_month: '2026-01', end_month: '2026-12', plan_year: 2027,
    accounts: [{
      org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '광고선전비',
      history: Array.from({ length: 12 }, (_, index) => ({
        month: `2026-${String(index + 1).padStart(2, '0')}`,
        plan: '9007199254740992', actual: index === 0 ? null : '9007199254740993',
      })),
      submitted: [{ month: '2027-01', amount: '234' }],
      submitted_versions: [{ id: 'v1', status: 'PENDING_REVIEW' }],
      baseline: {
        model_type: 'OLS_LINEAR_TREND', is_synthetic_data: true, synthetic_notice: '합성 방식',
        months: [{ year_month: '2027-01', baseline: '180', lo80: '170', hi80: '190' }],
      },
      baseline_status: 'READY',
    }],
    analysis: {
      recurring_causes: [{
        group_key: 'cause', org_id: 'org-a', account_code: '5100',
        repeat_month_count: 2, cause_summaries: ['캠페인 집행 증가'],
      }],
      advice_items: [{ group_key: 'cause', advice_text: '편성 근거를 확인하세요.', citation_ids: ['REF-01'] }],
      citations: [{ ref_id: 'REF-01', doc_id: 'reason-1', year_month: '2026-02', evidence_quote: '캠페인 집행 증가' }],
      next_year_calendar: { summary_note: '영업일수 배분 참고' },
    },
  }
  const read = vi.spyOn(api, 'annualInsights').mockResolvedValue(result)
  renderApp('/insights?view=annual')
  expect(await screen.findByRole('button', { name: '조직A · 광고선전비' })).toBeTruthy()
  expect(read).toHaveBeenCalledOnce()
  expect(screen.getByText('원장 데이터')).toBeTruthy()
  expect(screen.getByText('+11')).toBeTruthy()
  expect(screen.getByText('편성 근거를 확인하세요.')).toBeTruthy()
  fireEvent.click(screen.getByText('소명 근거 1건'))
  expect(screen.getByText('2026년 2월 · 캠페인 집행 증가')).toBeTruthy()
  expect(screen.getByText('차년도 계획에는 검토 중인 제출본이 포함되어 있습니다.')).toBeTruthy()
  const forecast = within(screen.getByRole('region', { name: '과거 실적과 차년도 제출 계획' }))
  expect(forecast.getByText('+54 (+30.0%)')).toBeTruthy()
  fireEvent.click(forecast.getByRole('button', { name: '2026년 1월 확정 실적' }))
  expect(forecast.getByText('실적 미집계')).toBeTruthy()
})

test('원장 조회가 비면 별도 합성 보기를 열기 전까지 예시 수치를 섞지 않는다', async () => {
  vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2025-11', end_month: '2026-10', plan_year: 2027, accounts: [],
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/insights?view=annual')
  expect(await screen.findByText('조회 가능한 실적과 제출 계획이 없습니다')).toBeTruthy()
  expect(screen.queryByText('합성 데이터 · 2027년 제출 계획 예시')).toBeNull()
  expect(screen.queryByRole('button', { name: '구매실 · 원재료비' })).toBeNull()
})
