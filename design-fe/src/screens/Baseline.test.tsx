import { fireEvent, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

test('최초 진입에서 승인본 보유 원장만 우선 조회하고 직접 선택한 미승인 원장은 빈 상태로 표시한다', async () => {
  const server = installMockServer()
  const approved = server.db.ledgers.find((ledger) => ledger.ledger_id === 'led-a')!
  const unapproved = server.db.ledgers.find((ledger) => ledger.ledger_id === 'led-d')!
  server.db.ledgers = [unapproved, approved]
  const baseline = vi.spyOn(api, 'baseline')
  try {
    renderApp('/baseline', 'u-p1', server)
    expect(await screen.findByText(/적용 중인 기준 버전/)).toBeTruthy()
    expect(baseline.mock.calls).toEqual([['led-a', undefined]])

    fireEvent.change(screen.getByRole('combobox', { name: '원장' }), { target: { value: 'led-d' } })
    expect(await screen.findByText('승인된 버전이 없습니다')).toBeTruthy()
  } finally {
    baseline.mockRestore()
  }
})

test('승인자 이름을 모를 때는 빈 대시 없이 승인 시각만 표시하고 금액에는 천 단위 쉼표를 붙인다', async () => {
  const server = installMockServer()
  const cell = server.db.cells.find((c) => c.cell_value_source_cell === 'E1')!
  cell.cell_value_recognition_status = 'NEEDS_REVIEW'
  cell.cell_value_normalized_value = '3418200'
  cell.cell_value_raw_value = '3418200'
  renderApp('/baseline?ledger=led-a', 'u-a1', server)

  const lede = await screen.findByText(/적용 중인 기준 버전/)
  expect(lede.textContent).not.toContain('— 승인')
  expect(lede.textContent).toMatch(/승인\.$/)
  expect(screen.getByRole('gridcell', { name: /^E1 / }).textContent).toBe('3,418,200')
})

test('승인본이 있지만 격자를 가져오지 못하면 오류를 표시한다', async () => {
  const grid = vi.spyOn(api, 'grid').mockRejectedValueOnce(new ApiError('NOT_FOUND', '승인본의 격자를 찾을 수 없습니다.', 404))
  try {
    renderApp('/baseline?ledger=led-a')

    expect((await screen.findByRole('alert')).textContent).toContain('승인본의 격자를 찾을 수 없습니다.')
    expect(screen.queryByText('승인된 버전이 없습니다')).toBeNull()
  } finally {
    grid.mockRestore()
  }
})

test('기준 버전 조회 헤더에 원본 엑셀 내려받기 주 행동이 있고 연간 전망 총액은 경고 톤을 쓰지 않는다', async () => {
  const server = installMockServer()
  renderApp('/baseline?ledger=led-a', 'u-p1', server)

  await screen.findByText(/적용 중인 기준 버전/)
  const download = screen.getByRole('button', { name: '원본 엑셀 내려받기' })
  expect(download.className).toContain('primary')
  const outlookCard = screen.getByRole('group', { name: '연간 전망(실적+추정)' })
  expect(outlookCard.getAttribute('data-tone')).toBeNull()
  expect(screen.getByRole('button', { name: '기준 버전 설명 보기' })).toBeTruthy()
})
