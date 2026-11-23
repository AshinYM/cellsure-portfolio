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
  const row = (await screen.findByRole('rowheader', { name: '판독 정확도' })).closest('tr')!
  expect(within(row).getByText('미연결')).toBeTruthy()
  expect(within(row).getByText('—')).toBeTruthy()
})

test('경영기획은 회차 요약에서 검토 요청과 미제출 건을 바로 연다', async () => {
  renderApp('/home')
  const summary = await screen.findByRole('region', { name: '이번 회차 할 일' })
  expect((await within(summary).findByRole('link', { name: '검토 요청 0건' })).getAttribute('href')).toBe('/submissions?status=mine')
  const missing = within(summary).getByRole('link', { name: '미제출만 보기' })
  expect(missing.getAttribute('href')).toBe('/submissions?status=미제출')
  fireEvent.click(missing)
  expect((await screen.findByRole('button', { name: '미제출만 보기 1' })).getAttribute('aria-pressed')).toBe('true')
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
    expect(await screen.findByText('조직별 금액 상세는 제공되지 않습니다.')).toBeTruthy()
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
