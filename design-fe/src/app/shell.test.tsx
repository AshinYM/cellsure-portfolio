import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { NAV } from './nav'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

test('사이드 내비 아이콘은 중복되지 않고 의미에 맞다(C-03)', () => {
  const items = NAV.flatMap((g) => g.items)
  const byPath = new Map(items.map((item) => [item.to, item.icon]))

  expect(byPath.get('/inbox')).not.toBe('send')
  expect(byPath.get('/agent')).not.toBe('search')
  expect(byPath.get('/insights')).not.toBe(byPath.get('/scenarios'))
  expect(new Set(items.map((item) => item.icon)).size).toBe(items.length)
})

test.each([
  ['/home', '업무 홈', 'u-a1'],
  ['/submissions', '제출 현황', 'u-p1'],
])('%s의 공통 상단 바에 현재 회차 배지가 나타나지 않는다', async (path, heading, userId) => {
  renderApp(path, userId)
  await screen.findByRole('heading', { level: 1, name: heading })
  expect(screen.queryByTitle('지금 보고 있는 회차')).toBeNull()
})

test('안 읽은 알림이 있으면 사이드 내비 받은 알림 항목에 미읽음 배지를 표시한다(C-03)', async () => {
  vi.spyOn(api, 'inbox').mockResolvedValue([
    {
      notification_id: 'n-1',
      notification_kind: 'PING',
      organization_id: 'org-c',
      organization_name: '조직C',
      document_version_id: 'v-1',
      ledger_name: '조직C 첨부1 2026',
      document_version_version_no: 2,
      sender_display_name: null,
      review_event_review_comment: null,
      notification_scheduled_at: '2026-12-01T10:00:00+09:00',
      notification_read_at: null,
    },
    {
      notification_id: 'n-2',
      notification_kind: 'REMINDER',
      organization_id: 'org-c',
      organization_name: '조직C',
      document_version_id: 'v-1',
      ledger_name: '조직C 첨부1 2026',
      document_version_version_no: 2,
      sender_display_name: null,
      review_event_review_comment: null,
      notification_scheduled_at: '2026-12-01T11:00:00+09:00',
      notification_read_at: null,
    },
  ])

  renderApp('/home', 'u-a1')
  const badge = await screen.findByLabelText('안 읽은 알림 2건')
  expect(badge.textContent).toBe('2')
})

test('권한 없음(403)과 없는 화면(404)은 최상위 h1과 문서 제목을 갱신한다(G-03b)', async () => {
  renderApp('/gap-analysis', 'u-a1')
  const heading = await screen.findByRole('heading', { level: 1, name: '볼 수 없는 화면입니다' })
  expect(heading).toBeTruthy()
  expect(document.title).toBe('볼 수 없는 화면입니다 · CellSure')
})

test('받은 알림 방을 열어 읽음 처리가 끝나면 사이드 내비 배지가 사라진다(C-03)', async () => {
  renderApp('/home', 'u-a1')
  await screen.findByLabelText('안 읽은 알림 1건')

  fireEvent.click(screen.getByRole('link', { name: /^받은 알림/ }))

  await screen.findByRole('list', { name: '알림 메시지' })
  await waitFor(() => expect(screen.queryByLabelText('안 읽은 알림 1건')).toBeNull())
})
