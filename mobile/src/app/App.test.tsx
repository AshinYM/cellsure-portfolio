import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { message, proposal, thread } from '../test/fixtures'
import { App } from './App'

// 네이티브 플러그인은 가짜로. 저장소는 메모리, 딥링크·뒤로 단추는 시험이 직접 부른다.
const store = new Map<string, string>()
const listeners: { url?: (u: string) => void; back?: () => boolean } = {}
const opened: string[] = []
vi.mock('./native', () => ({
  isNative: () => true,
  load: async (k: string) => store.get(k) ?? null,
  save: async (k: string, v: string | null) => void (v == null ? store.delete(k) : store.set(k, v)),
  openExternal: async (u: string) => void opened.push(u),
  closeExternal: async () => undefined,
  onAppUrl: (h: (u: string) => void) => { listeners.url = h; return () => undefined },
  onBack: (h: () => boolean) => { listeners.back = h; return () => undefined },
  onResume: () => () => undefined,
  pushAvailable: () => false,
  startPush: async () => () => undefined,
  stopPush: async () => undefined,
}))

const ME = { user: { app_user_id: '1361', app_user_email: 'p@corp.example', app_user_display_name: '경영기획 담당', app_user_role: 'PLANNER' }, memberships: [] }

type Handler = (url: string, init: RequestInit) => unknown
let routes: Record<string, Handler>
const calls: { method: string; path: string; body: unknown; auth: string | undefined }[] = []

function ok(data: unknown, status = 200) {
  return new Response(JSON.stringify({ success: true, data }), { status })
}

beforeEach(() => {
  store.clear()
  calls.length = 0
  opened.length = 0
  window.location.hash = ''
  routes = {
    'GET /me': () => ME,
    'GET /agent-threads': () => [thread(), thread({ document_version_id: '1500', organization_name: '생산팀', pending_count: 0, last_text: '승인 확정됨' })],
    'GET /agent-threads/version/1499': () => ({ thread: thread(), messages: [message()], proposals: [proposal()] }),
    'POST /auth/mobile/token': () => ({ mobile_token: 'csm_new', mobile_token_expires_at: '2026-12-30T00:00:00Z', app_user_id: '1361' }),
    'POST /agent-proposals/41/confirm': () => proposal({ agent_proposal_status: 'CONFIRMED', decided_by_app_user_id: '1361', agent_proposal_decided_at: '2026-11-30T11:42:00+09:00' }),
    'DELETE /auth/mobile/token': () => null,
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    const path = url.replace(/^https?:\/\/[^/]+\/api\/v1/, '')
    const key = `${init.method} ${path}`
    calls.push({ method: init.method!, path, body: init.body ? JSON.parse(String(init.body)) : undefined,
      auth: (init.headers as Record<string, string>).Authorization })
    const handler = routes[key]
    if (!handler) return new Response(JSON.stringify({ success: false, error: { code: 'NOT_FOUND', message: key } }), { status: 404 })
    const out = handler(url, init)
    return out === null ? new Response(null, { status: 204 }) : ok(out)
  }))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('앱 흐름', () => {
  it('로그인: 시스템 브라우저로 시작하고 딥링크 코드를 앱 토큰으로 바꾼다', async () => {
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    fireEvent.click(await screen.findByRole('button', { name: /Google 계정으로 계속하기/ }))
    expect(opened).toEqual(['http://mac:8080/api/v1/auth/mobile/start'])

    await act(async () => listeners.url!('cellsure://auth?code=abc'))
    expect(await screen.findByText(/확인할 게/)).toBeTruthy()
    expect(calls.find((c) => c.path === '/auth/mobile/token')?.body).toEqual({ code: 'abc' })
    expect(store.get('cellsure.token')).toBe('csm_new')
    expect(calls.at(-1)?.auth).toBe('Bearer csm_new')
  })

  it('로그인 실패 딥링크는 알리고, 다른 앱 주소는 무시한다', async () => {
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    await screen.findByRole('button', { name: /Google/ })
    await act(async () => listeners.url!('https://example.com'))
    await act(async () => listeners.url!('cellsure://auth?error=login_failed'))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Google 로그인에 실패했어요. 다시 시도해 주세요.')
  })

  it('목록 → 대화방 → 반려 확정. 처리한 카드는 누가 언제 했는지로 바뀐다', async () => {
    store.set('cellsure.token', 'csm_saved')
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)

    const summary = await screen.findByText(/확인할 게/)
    expect(summary.textContent).toBe('확인할 게 1건 있어요')
    expect(screen.getByText('확인 필요')).toBeTruthy()
    fireEvent.click(screen.getByRole('link', { name: /영업1팀 · 11월 실적 v3/ }))

    const card = await screen.findByRole('region', { name: '확인 카드' })
    expect(within(card).getByText(/외주비 2·3월 근거를 붙여 주세요/)).toBeTruthy()
    expect(screen.getByText('갭 4개에 소명을 달아 제출했어요.')).toBeTruthy()

    routes['GET /agent-threads/version/1499'] = () => ({ thread: thread({ pending_count: 0 }), messages: [message()],
      proposals: [proposal({ agent_proposal_status: 'CONFIRMED', decided_by_app_user_id: '1361', agent_proposal_decided_at: '2026-11-30T11:42:00+09:00' })] })
    fireEvent.click(within(card).getByRole('button', { name: '반려 확정' }))

    const done = await screen.findByRole('region', { name: '처리한 확인 카드' })
    expect(done.textContent).toMatch(/내가 \d\d:\d\d에 반려 확정/)
    expect(calls.find((c) => c.path === '/agent-proposals/41/confirm')?.body).toEqual({ agent_proposal_row_version: 1 })

    // Android 뒤로: 대화방 → 목록
    await act(async () => void listeners.back!())
    await waitFor(() => expect(window.location.hash).toBe('#/threads'))
  })

  it('사유를 고쳐서 반려하고, 다른 담당자가 먼저 처리했으면 알린다', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    const card = await screen.findByRole('region', { name: '확인 카드' })
    fireEvent.click(within(card).getByRole('button', { name: '사유 고쳐서' }))
    const sheet = await screen.findByRole('dialog')
    fireEvent.change(within(sheet).getByLabelText('사유'), { target: { value: '해지 공문 번호를 붙여 주세요.' } })
    fireEvent.click(within(sheet).getByRole('button', { name: '이 내용으로 반려 확정' }))
    await waitFor(() => expect(calls.find((c) => c.path === '/agent-proposals/41/confirm')?.body)
      .toEqual({ agent_proposal_row_version: 1, final_content: '해지 공문 번호를 붙여 주세요.' }))

    routes['POST /agent-proposals/41/discard'] = () => { throw new Error('unused') }
    routes['POST /agent-proposals/41/confirm'] = () => undefined
    vi.mocked(fetch).mockImplementationOnce(async () => new Response(JSON.stringify({ success: false, error: { code: 'CONFLICT', message: 'x' } }), { status: 409 }))
    fireEvent.click(within(await screen.findByRole('region', { name: '확인 카드' })).getByRole('button', { name: '반려 확정' }))
    expect(await screen.findByText('다른 담당자가 먼저 처리했어요.')).toBeTruthy()
  })

  it('버리기는 한 번 더 묻는다', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    routes['POST /agent-proposals/41/discard'] = () => proposal({ agent_proposal_status: 'DISCARDED' })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    fireEvent.click(within(await screen.findByRole('region', { name: '확인 카드' })).getByRole('button', { name: '버리기' }))
    const dialog = await screen.findByRole('alertdialog')
    fireEvent.click(within(dialog).getByRole('button', { name: '버리기' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/agent-proposals/41/discard')).toBe(true))
  })

  it('빈칸이 남은 소명 초안은 고쳐서 제출을 첫 단추로', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    routes['GET /agent-threads/version/1499'] = () => ({ thread: thread(), messages: [], proposals: [proposal({
      agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_proposed_by: 'ax-mcp/dept-agent',
      agent_proposal_payload: { content: '공문 번호는 [확인 필요]입니다.', gap_cell_ids: ['1', '2'] } })] })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    const card = await screen.findByRole('region', { name: '확인 카드' })
    const buttons = within(card).getAllByRole('button').map((b) => b.textContent)
    expect(buttons[0]).toBe('고쳐서 제출')
    expect(within(card).getByText('[확인 필요]').className).toBe('placeholder-mark')
    expect(within(card).getByText(/연결한 갭 셀 2개/)).toBeTruthy()
  })

  it('개발용 로그인: BE가 개발 헤더를 켰을 때만, 꺼져 있으면 이유를 알린다. 서버 주소를 바꿀 수 있다', async () => {
    routes['POST /auth/mobile/dev-token'] = () => ({ mobile_token: 'csm_dev', mobile_token_expires_at: '2026-12-30T00:00:00Z', app_user_id: '1361' })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    await screen.findByRole('button', { name: /Google/ })
    fireEvent.change(screen.getByLabelText('CellSure API'), { target: { value: 'http://192.168.0.10:8080/api/v1' } })
    fireEvent.click(screen.getByRole('button', { name: '주소 저장' }))
    await waitFor(() => expect(store.get('cellsure.api')).toBe('http://192.168.0.10:8080/api/v1'))

    delete routes['POST /auth/mobile/dev-token']
    fireEvent.change(screen.getByLabelText(/app_user_id/), { target: { value: '1361' } })
    fireEvent.click(screen.getByRole('button', { name: '개발용으로 들어가기' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/개발용 로그인을 쓰지 않아요/)

    routes['POST /auth/mobile/dev-token'] = () => ({ mobile_token: 'csm_dev', mobile_token_expires_at: '2026-12-30T00:00:00Z', app_user_id: '1361' })
    fireEvent.click(screen.getByRole('button', { name: '개발용으로 들어가기' }))
    await screen.findByText(/확인할 게/)
    expect(calls.find((c) => c.path === '/auth/mobile/dev-token')?.body).toEqual({ app_user_id: '1361' })
    expect(store.get('cellsure.token')).toBe('csm_dev')
  })

  it('웹에서 열기는 그 버전 작업 공간으로', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1', webBase: 'http://mac:5173/' }} />)
    fireEvent.click(await screen.findByRole('button', { name: '웹에서 열기' }))
    expect(opened).toEqual(['http://mac:5173/versions/1499/gaps'])
  })

  it('로그아웃 전에 보낸 옛 토큰 요청의 401이 새로 로그인한 세션을 쫓아내지 않는다', async () => {
    store.set('cellsure.token', 'csm_old')
    routes['POST /auth/mobile/dev-token'] = () => ({ mobile_token: 'csm_new', mobile_token_expires_at: '2026-12-30T00:00:00Z', app_user_id: '1364' })
    // 옛 토큰으로 가는 목록 요청은 로그아웃 뒤에 401로 늦게 돌아온다
    let release: (r: Response) => void = () => undefined
    const fetchMock = vi.mocked(fetch)
    const real = fetchMock.getMockImplementation()!
    fetchMock.mockImplementation(async (url, init) => {
      const auth = (init!.headers as Record<string, string>).Authorization
      if (auth === 'Bearer csm_old' && String(url).endsWith('/agent-threads')) {
        return new Promise<Response>((resolve) => { release = resolve })
      }
      return real(url as string, init as RequestInit)
    })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    fireEvent.click(await screen.findByRole('link', { name: '설정' }))   // 목록 요청은 아직 안 끝남
    fireEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    await screen.findByRole('button', { name: /Google/ })
    fireEvent.change(screen.getByLabelText(/app_user_id/), { target: { value: '1364' } })
    fireEvent.click(screen.getByRole('button', { name: '개발용으로 들어가기' }))
    await waitFor(() => expect(store.get('cellsure.token')).toBe('csm_new'))
    await act(async () => release(new Response(JSON.stringify({ success: false, error: { code: 'UNAUTHENTICATED' } }), { status: 401 })))
    expect(store.get('cellsure.token')).toBe('csm_new')
    expect(screen.queryByRole('button', { name: /Google/ })).toBeNull()
  })

  it('저장한 토큰이 끝났으면 로그인 화면, 설정에서 로그아웃하면 토큰을 지운다', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/settings'
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    fireEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    await screen.findByRole('button', { name: /Google/ })
    expect(store.has('cellsure.token')).toBe(false)
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/auth/mobile/token')).toBe(true)
    cleanup()

    store.set('cellsure.token', 'csm_expired')
    routes['GET /me'] = () => { throw new Error('unreachable') }
    vi.mocked(fetch).mockImplementationOnce(async () => new Response(JSON.stringify({ success: false, error: { code: 'UNAUTHENTICATED' } }), { status: 401 }))
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    await screen.findByRole('button', { name: /Google/ })
    expect(store.has('cellsure.token')).toBe(false)
  })
})
