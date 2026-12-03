import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

test('조직 담당자에게 검증 결과 링크와 실측을 제공하지 않는다', async () => {
  renderApp('/validation', 'u-a1')
  expect(await screen.findByText('볼 수 없는 화면입니다')).toBeTruthy()
  expect(screen.queryByRole('link', { name: '검증 결과' })).toBeNull()
  await expect(api.validationResults()).rejects.toMatchObject({ status: 403 })
})

test('제출 대상이 비어 있으면 전부 승인됐다는 보고를 표시하지 않는다', async () => {
  const server = installMockServer()
  server.db.targets = []
  renderApp('/home', 'u-p1', server)
  expect(await screen.findByRole('heading', { name: '이 회차의 제출 대상이 없습니다' })).toBeTruthy()
  expect(screen.queryByText(/모든 조직의 이번 회차 제출이 승인/)).toBeNull()
})

test('검증 지표의 미연결 양식과 실행을 구분한다', async () => {
  const server = installMockServer()
  server.db.metrics = [{ ...server.db.metrics[0], metric_name: 'read_accuracy', template_id: null, mlflow_run_id: null, document_version_id: null }]
  renderApp('/validation', 'u-p1', server)
  const group = await screen.findByRole('region', { name: '합성 세트 S1' })
  expect(within(group).getByText('양식 미연결')).toBeTruthy()
  expect(within(group).getByText('파일 미연결')).toBeTruthy()
})

test('경영기획은 회차 요약에서 검토 요청과 미제출 건을 바로 연다', async () => {
  renderApp('/home')
  const summary = await screen.findByRole('navigation', { name: '제출 상태' })
  expect(within(summary).getByRole('link', { name: '검토 큐 0건' }).getAttribute('href')).toBe('/submissions?status=mine')
  expect(within(summary).getByRole('link', { name: /미제출/ }).getAttribute('href')).toBe('/submissions?status=미제출')
})

test('갭이 없는 월의 빈 화면에서 전체 기간을 복원한다', async () => {
  renderApp('/gap-analysis?month=2026-06')
  expect(await screen.findByText('선택한 기준월에 소명이 없습니다.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '전체 기간 보기' }))
  expect(await screen.findByRole('table', { name: '갭 목록' })).toBeTruthy()
})

test('실서버가 조직별 금액을 제공하지 않으면 집계 금액과 출처만 표시한다', async () => {
  const server = installMockServer()
  const original = api.aggregates
  const spy = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => {
    const { organization_values: _details, ...aggregate } = await original(id)
    return aggregate
  })
  try {
    renderApp('/aggregates', 'u-p1', server)
    expect(await screen.findByText('원장별 금액 상세는 제공되지 않습니다.')).toBeTruthy()
    expect(screen.getByRole('rowheader', { name: '조정 후 전사 추정' })).toBeTruthy()
    expect(screen.queryByRole('img', { name: /조직별 구성/ })).toBeNull()
  } finally {
    spy.mockRestore()
  }
})

test('전사 집계는 값 유형이 있는 응답에서 승인 추정과 월별 조정을 따로 보인다', async () => {
  const server = installMockServer()
  const original = api.aggregates
  const response = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => ({
    ...await original(id),
    values: [
      { period_month: '2026-04', account_key: '외주용역비', value_type: 'PLAN', approved_amount: '100', adjustment_amount: null, total_amount: '100' },
      { period_month: '2026-04', account_key: '외주용역비', value_type: 'ESTIMATE', approved_amount: '110', adjustment_amount: null, total_amount: '110' },
      { period_month: '2026-04', account_key: null, value_type: null, approved_amount: null, adjustment_amount: '-25', total_amount: '-25' },
    ],
  }))
  try {
    renderApp('/aggregates', 'u-p1', server)
    const row = (await screen.findByRole('rowheader', { name: '계정별 승인 추정' })).closest('tr')!
    expect(within(row).getByText('110')).toBeTruthy()
    const adjustment = screen.getByRole('rowheader', { name: '전사 조정' }).closest('tr')!
    expect(within(adjustment).getByText('(25)')).toBeTruthy()
  } finally {
    response.mockRestore()
  }
})

test('전사 집계의 원장별 누계는 계획과 추정을 합쳐 중복 계산하지 않는다', async () => {
  const server = installMockServer()
  const original = api.aggregates
  const spy = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => {
    const aggregate = await original(id)
    const plans = (aggregate.organization_values ?? []).map((v) => ({ ...v, value_type: 'PLAN' as const, approved_amount: '987654' }))
    const estimate = aggregate.values.map((v) => ({ ...v, value_type: 'ESTIMATE' }))
    const plan = estimate.map((v) => ({ ...v, value_type: 'PLAN', approved_amount: '987654' }))
    return { ...aggregate, values: [...plan, ...estimate], organization_values: [...plans, ...(aggregate.organization_values ?? [])] }
  })
  try {
    renderApp('/aggregates', 'u-p1', server)
    const ledgers = within(await screen.findByRole('table', { name: '원장별 누계' }))
    const row = within(ledgers.getByRole('rowheader', { name: 'ORG-A · 첨부1 · 2026' }).closest('tr')!)
    expect(row.getByText('1,975,308')).toBeTruthy()
    expect(row.getByText('200')).toBeTruthy()
  } finally {
    spy.mockRestore()
  }
})

test('시나리오 비교는 값 유형이 있는 응답에서 계정 없는 Contingency 행을 읽는다', async () => {
  const typed = (approved: string, adjustment: string) => [
    { period_month: '2026-04', account_key: '외주용역비', value_type: 'ESTIMATE', approved_amount: approved, adjustment_amount: null, total_amount: approved },
    { period_month: '2026-04', account_key: null, value_type: null, approved_amount: null, adjustment_amount: adjustment, total_amount: adjustment },
  ]
  const original = api.scenarioComparison
  const spy = vi.spyOn(api, 'scenarioComparison').mockImplementation(async (left, right) => {
    const result = await original(left, right)
    return {
      left: { ...result.left, aggregate: { ...result.left.aggregate, values: typed('110', '100') } },
      right: { ...result.right, aggregate: { ...result.right.aggregate, values: typed('120', '130') } },
      differences: [
        { period_month: '2026-04', account_key: '외주용역비', value_type: 'ESTIMATE', approved_amount: '10', adjustment_amount: null, total_amount: '10' },
        { period_month: '2026-04', account_key: null, value_type: null, approved_amount: null, adjustment_amount: '30', total_amount: '30' },
      ],
    }
  })
  try {
    renderApp('/scenarios')
    await screen.findByRole('rowheader', { name: 'S1 11-07 시점(예시)' })
    fireEvent.change(screen.getByLabelText('비교할 계정'), { target: { value: '외주용역비' } })
    fireEvent.click(screen.getByLabelText('S1 11-07 시점(예시) 비교에 넣기'))
    fireEvent.click(screen.getByLabelText('S2 11-08 시점(예시) 비교에 넣기'))

    const contingency = (await screen.findByText('130')).closest('tr')!
    expect(within(contingency).getByText('Contingency')).toBeTruthy()
    expect(within(contingency).getByText('100')).toBeTruthy()
    expect(within(contingency).getByText('+30')).toBeTruthy()
  } finally {
    spy.mockRestore()
  }
})

test('시나리오 비교는 한쪽 조직별 금액이 없으면 저장 버전과 전사 차이를 표시한다', async () => {
  const server = installMockServer()
  const [left, right] = server.db.scenarios
  const { organization_values: _details, ...aggregate } = left.aggregate
  server.db.scenarios = [{ ...left, aggregate }, right]
  renderApp('/scenarios', 'u-p1', server)
  await screen.findByRole('rowheader', { name: 'S1 11-07 시점(예시)' })
  fireEvent.change(screen.getByLabelText('비교할 계정'), { target: { value: '외주용역비' } })
  fireEvent.click(screen.getByLabelText('S1 11-07 시점(예시) 비교에 넣기'))
  fireEvent.click(screen.getByLabelText('S2 11-08 시점(예시) 비교에 넣기'))

  expect(await screen.findByText('S1 11-07 시점(예시)의 조직별 금액이 제공되지 않습니다.')).toBeTruthy()
  const table = within(screen.getByRole('table', { name: '두 시나리오 조직별 비교' }))
  const row = (name: string) => within(table.getByRole('rowheader', { name }).closest('tr')!)
  expect(row('ORG-C').getAllByRole('cell').slice(0, 5).map((cell) => cell.textContent)).toEqual(['v1', 'v2', '—', '340', '—'])
  expect(row('조직 승인분 합계').getByText('+40')).toBeTruthy()
})

test('조직별 시나리오 차이는 과거 계정의 큰 십진 금액과 한쪽에만 있는 월을 비교한다', async () => {
  const server = installMockServer()
  const account_key = '과거매출'
  const value_type = 'ESTIMATE' as const
  server.db.scenarios = server.db.scenarios.map((view, index) => {
    const periods = index === 0 ? [['2026-04', '9007199254740992.1'], ['2026-05', '12']] : [['2026-04-01', '9007199254740992.3']]
    return { ...view, aggregate: {
      ...view.aggregate,
      values: periods.map(([period_month, approved_amount]) => ({ period_month, approved_amount, account_key, value_type, adjustment_amount: null, total_amount: approved_amount })),
      organization_values: periods.map(([period_month, approved_amount]) => ({ ledger_id: 'led-a', period_month, account_key, value_type, approved_amount })),
    } }
  })
  renderApp('/scenarios', 'u-p1', server)
  fireEvent.click(await screen.findByLabelText('S1 11-07 시점(예시) 비교에 넣기'))
  fireEvent.click(screen.getByLabelText('S2 11-08 시점(예시) 비교에 넣기'))
  const table = within(await screen.findByRole('table', { name: '두 시나리오 조직별 비교' }))

  fireEvent.change(screen.getByLabelText('비교할 계정'), { target: { value: account_key } })
  expect(table.getAllByRole('columnheader', { name: '2026-04' })).toHaveLength(1)
  const row = within(table.getByRole('rowheader', { name: 'ORG-A' }).closest('tr')!)
  expect(row.getAllByRole('cell').slice(2).map((cell) => cell.textContent)).toEqual([
    '9,007,199,254,740,992.1', '9,007,199,254,740,992.3', '+0.2', '12', '—', '−12',
  ])
})
