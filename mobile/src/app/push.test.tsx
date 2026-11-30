import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { proposal, thread } from '../test/fixtures'
import { App } from './App'

// 푸시를 켤 수 있는 빌드(Firebase 설정 있음)라고 치고, FCM 대신 시험이 토큰·알림 누름을 직접 넣는다.
const store = new Map<string, string>()
let handlers: { onToken: (t: string) => void; onOpen: (l: string | null) => void; onError: (m: string) => void } | null = null
const stopPush = vi.fn(async () => undefined)
vi.mock('./native', () => ({
  isNative: () => true,
  load: async (k: string) => store.get(k) ?? null,
  save: async (k: string, v: string | null) => void (v == null ? store.delete(k) : store.set(k, v)),
  openExternal: async () => undefined,
  closeExternal: async () => undefined,
  onAppUrl: () => () => undefined,
  onBack: () => () => undefined,
  onResume: () => () => undefined,
  pushAvailable: () => true,
  startPush: async (h: typeof handlers) => { handlers = h; return () => undefined },
  stopPush: () => stopPush(),
}))

const calls: string[] = []
const bodies: Record<string, unknown> = {}

beforeEach(() => {
  store.clear()
  store.set('cellsure.token', 'csm_saved')
  calls.length = 0
  handlers = null
  window.location.hash = ''
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    const key = `${init.method} ${url.replace(/^https?:\/\/[^/]+\/api\/v1/, '')}`
    calls.push(key)
    if (init.body) bodies[key] = JSON.parse(String(init.body))
    const data: Record<string, unknown> = {
      'GET /me': { user: { app_user_id: '1361', app_user_email: 'p@corp.example', app_user_display_name: '경영기획 담당', app_user_role: 'PLANNER' }, memberships: [] },
      'GET /agent-threads': [thread()],
      'GET /agent-proposals/77': proposal({ agent_proposal_id: '77', document_version_id: null, collection_cycle_id: '788' }),
      'GET /agent-threads/cycle/788': { thread: thread({ thread_kind: 'CYCLE', collection_cycle_id: '788', document_version_id: null }), messages: [], proposals: [] },
      'GET /agent-threads/version/1499': { thread: thread(), messages: [], proposals: [] },
    }
    if (key.startsWith('PUT') || key.startsWith('DELETE')) return new Response(null, { status: 204 })
    if (!(key in data)) return new Response(JSON.stringify({ success: false, error: { code: 'NOT_FOUND' } }), { status: 404 })
    return new Response(JSON.stringify({ success: true, data: data[key] }))
  }))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('푸시', () => {
  it('로그인하면 FCM 토큰을 이 기기로 등록하고, 알림을 누르면 그 대화방으로', async () => {
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    await screen.findByText(/확인할 게/)
    await waitFor(() => expect(handlers).not.toBeNull())
    await act(async () => handlers!.onToken('fcm-token-1'))
    await waitFor(() => expect(calls).toContain('PUT /devices/current'))
    expect(bodies['PUT /devices/current']).toEqual({ push_token: 'fcm-token-1', platform: 'ANDROID' })

    await act(async () => handlers!.onOpen('/agent?proposal=77'))   // 제안 링크 → 제안을 읽어 회차 방
    await waitFor(() => expect(window.location.hash).toBe('#/threads/cycle/788'))
    await act(async () => handlers!.onOpen('/versions/1499'))
    await waitFor(() => expect(window.location.hash).toBe('#/threads/version/1499'))
    await act(async () => handlers!.onOpen('/agent?proposal=999'))   // 볼 수 없는 제안 → 목록
    await waitFor(() => expect(window.location.hash).toBe('#/threads'))
    await act(async () => handlers!.onOpen(null))
  })

  it('설정에서 끄면 BE 등록을 지우고, 다시 켜면 다시 등록한다. 권한 오류는 설정에 보인다', async () => {
    window.location.hash = '#/settings'
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    const toggle = await screen.findByRole('checkbox', { name: '새 확인 건 푸시' })
    await waitFor(() => expect((toggle as HTMLInputElement).checked).toBe(true))
    fireEvent.click(toggle)
    await waitFor(() => expect(calls).toContain('DELETE /devices/current'))
    expect(stopPush).toHaveBeenCalled()
    expect(store.get('cellsure.push')).toBe('off')

    handlers = null
    fireEvent.click(toggle)
    await waitFor(() => expect(handlers).not.toBeNull())
    await act(async () => handlers!.onError('알림 권한이 꺼져 있어요.'))
    expect(await screen.findByText('알림 권한이 꺼져 있어요.')).toBeTruthy()

    // 테마·서버 주소
    fireEvent.change(screen.getByLabelText('테마'), { target: { value: 'dark' } })
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('dark'))
    fireEvent.change(screen.getByLabelText('테마'), { target: { value: 'system' } })
    await waitFor(() => expect(document.documentElement.dataset.theme).toBeUndefined())
    fireEvent.change(screen.getByLabelText('CellSure API'), { target: { value: 'http://192.168.0.10:8080/api/v1' } })
    fireEvent.click(screen.getByRole('button', { name: '주소 저장' }))
    expect(await screen.findByRole('button', { name: '저장했어요' })).toBeTruthy()
    expect(store.get('cellsure.api')).toBe('http://192.168.0.10:8080/api/v1')
  })
})
