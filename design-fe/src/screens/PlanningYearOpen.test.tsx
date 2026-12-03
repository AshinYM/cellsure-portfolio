import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

async function openDialog() {
  fireEvent.click(await screen.findByRole('button', { name: '계획연도 개설' }))
  return screen.getByRole('dialog', { name: '계획연도를 개설할까요?' })
}

test('경영기획은 제출 현황에서 다음 계획연도를 열고 만든 개수를 안내받는다(API-SY-07)', async () => {
  const server = renderApp('/submissions', 'u-p1')
  await screen.findByRole('rowheader', { name: 'ORG-A' })

  const dialog = await openDialog()
  const year = within(dialog).getByLabelText('계획연도') as HTMLInputElement
  // 등록된 가장 늦은 회차 연도(2026)의 다음 해를 먼저 제안한다.
  expect(year.value).toBe('2027')
  expect(dialog.textContent).toMatch(/첨부1 원장.*1~12월.*미개시.*제출 대상/)
  expect(dialog.textContent).toMatch(/되돌릴 수 없습니다/)

  fireEvent.click(within(dialog).getByRole('button', { name: '개설' }))

  expect(await screen.findByText('2027년 계획연도를 열었습니다. 원장 4개, 회차 12개, 제출 대상 48개를 새로 만들었습니다.')).toBeTruthy()
  expect(screen.queryByRole('dialog', { name: '계획연도를 개설할까요?' })).toBeNull()
  expect(server.db.cycles.filter((c) => c.collection_cycle_planning_year === 2027)).toHaveLength(12)
})

test('이미 열린 연도면 서버 안내를 대화상자 안에 보여 주고 닫지 않는다', async () => {
  const server = renderApp('/submissions', 'u-p1')
  await screen.findByRole('rowheader', { name: 'ORG-A' })
  const dialog = await openDialog()
  fireEvent.change(within(dialog).getByLabelText('계획연도'), { target: { value: '2026' } })
  server.db.cycles = server.db.cycles.map((c) => ({ ...c, collection_cycle_status: 'CLOSED' as const }))
  fireEvent.click(within(dialog).getByRole('button', { name: '개설' }))
  await screen.findByText(/2026년 계획연도를 열었습니다/)

  const again = await openDialog()
  fireEvent.change(within(again).getByLabelText('계획연도'), { target: { value: '2026' } })
  fireEvent.click(within(again).getByRole('button', { name: '개설' }))

  expect((await within(again).findByRole('alert')).textContent).toContain('이미 개설된 계획연도입니다.')
  expect(screen.getByRole('dialog', { name: '계획연도를 개설할까요?' })).toBeTruthy()
})

test('연도가 비었거나 2000~2100 밖이면 개설 단추를 누를 수 없다', async () => {
  renderApp('/submissions', 'u-p1')
  const dialog = await openDialog()
  const year = within(dialog).getByLabelText('계획연도')
  const confirm = within(dialog).getByRole('button', { name: '개설' }) as HTMLButtonElement
  for (const value of ['', '1999', '2101']) {
    fireEvent.change(year, { target: { value } })
    expect(confirm.disabled).toBe(true)
  }
  fireEvent.change(year, { target: { value: '2028' } })
  expect(confirm.disabled).toBe(false)
})

test('조직 담당자에게는 계획연도 개설 단추가 보이지 않는다', async () => {
  renderApp('/submissions', 'u-a1')
  await screen.findByRole('rowheader', { name: 'ORG-A' })
  expect(screen.queryByRole('button', { name: '계획연도 개설' })).toBeNull()
})

test('제출 현황의 좁히기 도구는 검색 카드 하나로 묶인다', async () => {
  renderApp('/submissions', 'u-p1')
  await screen.findByRole('rowheader', { name: 'ORG-A' })
  const search = screen.getByRole('search', { name: '제출 대상 좁히기' })
  expect(within(search).getByLabelText('조직')).toBeTruthy()
  expect(within(search).getByLabelText('검색')).toBeTruthy()
  expect(within(search).getByRole('group', { name: '상태로 좁히기' })).toBeTruthy()
})
