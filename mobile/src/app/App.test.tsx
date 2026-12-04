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
    expect(screen.getByText('소명 제출')).toBeTruthy()
    expect(screen.queryByText('REASON_SUBMITTED')).toBeNull()
    expect(screen.getByText(/3단계 · 경영기획 검토/)).toBeTruthy()

    const thumbBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    routes['GET /agent-threads/version/1499'] = () => ({ thread: thread({ pending_count: 0 }), messages: [message()],
      proposals: [proposal({ agent_proposal_status: 'CONFIRMED', decided_by_app_user_id: '1361', agent_proposal_decided_at: '2026-11-30T11:42:00+09:00' })] })
    fireEvent.click(within(thumbBar).getByRole('button', { name: '반려 확정' }))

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
    const thumbBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    fireEvent.click(within(thumbBar).getByRole('button', { name: '사유 고쳐서' }))
    const sheet = await screen.findByRole('dialog')
    fireEvent.change(within(sheet).getByLabelText('사유'), { target: { value: '해지 공문 번호를 붙여 주세요.' } })
    fireEvent.click(within(sheet).getByRole('button', { name: '이 내용으로 반려 확정' }))
    await waitFor(() => expect(calls.find((c) => c.path === '/agent-proposals/41/confirm')?.body)
      .toEqual({ agent_proposal_row_version: 1, final_content: '해지 공문 번호를 붙여 주세요.' }))

    routes['POST /agent-proposals/41/discard'] = () => { throw new Error('unused') }
    routes['POST /agent-proposals/41/confirm'] = () => undefined
    vi.mocked(fetch).mockImplementationOnce(async () => new Response(JSON.stringify({ success: false, error: { code: 'CONFLICT', message: 'x' } }), { status: 409 }))
    fireEvent.click(within(await screen.findByRole('region', { name: '하단 주 행동 바' })).getByRole('button', { name: '반려 확정' }))
    expect(await screen.findByText(/다른 담당자가 먼저 처리했어요/)).toBeTruthy()
  })

  it('서버에 닿지 못하면 누른 버튼 바로 위에 이유를 띄운다', async () => {
    // QA A-8(12/4): 연결이 끊긴 채 확정을 누르면 아무 안내가 안 보였다(본문 맨 위에 떠서 화면 밖)
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    const thumbBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    vi.mocked(fetch).mockImplementationOnce(async () => { throw new TypeError('Failed to fetch') })
    fireEvent.click(within(thumbBar).getByRole('button', { name: '반려 확정' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toMatch(/CellSure 서버에 연결하지 못했습니다/)
    const bar = screen.getByRole('region', { name: '하단 주 행동 바' })
    expect(alert.closest('.action-feedback')?.nextElementSibling).toBe(bar)
  })

  it('버리기는 한 번 더 묻는다', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    routes['POST /agent-proposals/41/discard'] = () => proposal({ agent_proposal_status: 'DISCARDED' })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    fireEvent.click(within(await screen.findByRole('region', { name: '하단 주 행동 바' })).getByRole('button', { name: '버리기' }))
    const dialog = await screen.findByRole('alertdialog')
    fireEvent.click(within(dialog).getByRole('button', { name: '버리기' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/agent-proposals/41/discard')).toBe(true))
  })

  it('빈칸이 남은 소명 초안은 고쳐서 제출을 하단 첫 단추로 올리고 빈칸 칩으로 커서를 옮긴다', async () => {
    store.set('cellsure.token', 'csm_saved')
    window.location.hash = '#/threads/version/1499'
    routes['GET /agent-threads/version/1499'] = () => ({ thread: thread(), messages: [], proposals: [proposal({
      agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_proposed_by: 'ax-mcp/dept-agent',
      agent_proposal_payload: { content: '공문 번호는 [확인 필요]입니다.', gap_cell_ids: ['1', '2'] } })] })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    const card = await screen.findByRole('region', { name: '확인 카드' })
    const thumbBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    const buttons = within(thumbBar).getAllByRole('button').map((b) => b.textContent)
    expect(buttons[0]).toBe('고쳐서 제출')
    expect(within(card).getByText('[확인 필요]').className).toBe('placeholder-mark')
    expect(within(card).getByText(/연결 갭 2칸/)).toBeTruthy()

    fireEvent.click(within(thumbBar).getByRole('button', { name: '고쳐서 제출' }))
    const sheet = await screen.findByRole('dialog')
    const tokenChip = within(sheet).getByRole('button', { name: /\[확인 필요\]/ })
    fireEvent.click(tokenChip)
    const textarea = within(sheet).getByLabelText('소명') as HTMLTextAreaElement
    expect(textarea.selectionStart).toBe(7)
    expect(textarea.selectionEnd).toBe(14)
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
    expect(window.location.hash).toBe('#/threads')
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/auth/mobile/token')).toBe(true)
    cleanup()

    store.set('cellsure.token', 'csm_expired')
    routes['GET /me'] = () => { throw new Error('unreachable') }
    vi.mocked(fetch).mockImplementationOnce(async () => new Response(JSON.stringify({ success: false, error: { code: 'UNAUTHENTICATED' } }), { status: 401 }))
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    await screen.findByRole('button', { name: /Google/ })
    expect(store.has('cellsure.token')).toBe(false)
  })

  it('받은 Ping·반려 알림 → 갭 확인 → 소명 작성·검토 요청 → 경영기획 승인·반려를 끝까지 처리한다', async () => {
    store.set('cellsure.token', 'csm_org')
    routes['GET /me'] = () => ({ user: { app_user_id: '5', app_user_email: 'c@corp.example', app_user_display_name: '조직C 정', app_user_role: 'ORG_MEMBER' }, memberships: [] })
    routes['GET /agent-threads'] = () => []
    routes['GET /cycles'] = () => [{ collection_cycle_id: '9', collection_cycle_planning_year: 2026, collection_cycle_collection_month: '2026-09-01', collection_cycle_due_at: '2026-12-03T09:00:00Z', collection_cycle_status: 'OPEN' }]
    routes['GET /submissions?collection_cycle_id=9'] = () => [{
      target: { cycle_target_id: '33', collection_cycle_id: '9', ledger_id: '3', cycle_target_requested_at: '2026-12-01T05:34:26Z' },
      ledger: { ledger_id: '3', organization_id: '3', template_id: '1', ledger_planning_year: 2026, plan_review_event_id: '1', current_review_event_id: null, ledger_name: '기업문화센터 첨부1 2026' },
      versions: [{ document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: 'PENDING_REVIEW', app_user_id: '5', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:26:12Z', document_version_row_version: 2 }],
      review_events: [],
      reasons: [],
      gaps: [{ gap_cell_id: '468', gap_comparison_id: '3', baseline_cell_value_id: '1', current_cell_value_id: '2', gap_cell_match_key: 'OpEx|F1|62310|K|2026-09-01|2026-09-30', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '6242', gap_cell_delta_rate: '0.03', gap_cell_exceeds_threshold: true }],
      notifications: [{ notification_id: '2', document_version_id: '3', notification_kind: 'PING', notification_status: 'PENDING', notification_scheduled_at: '2026-12-01T16:26:12Z' }],
    }]
    routes['GET /versions/3/gaps'] = () => ({
      version: { document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: 'PENDING_REVIEW', app_user_id: '5', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:26:12Z', document_version_row_version: 2 },
      comparisons: [{ gap_comparison_id: '3', cycle_target_id: '33', current_parse_run_id: '3', baseline_parse_run_id: '1', gap_comparison_comparison_kind: 'PLAN_VS_CURRENT' }],
      gaps: [{ gap_cell_id: '468', gap_comparison_id: '3', baseline_cell_value_id: '1', current_cell_value_id: '2', gap_cell_match_key: 'OpEx|F1|62310|K|2026-09-01|2026-09-30', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '6242', gap_cell_delta_rate: '0.03', gap_cell_exceeds_threshold: true }],
    })
    routes['GET /versions/3/reasons'] = () => []
    routes['GET /versions/3/review-history'] = () => ({ events: [] })
    routes['POST /versions/3/reasons'] = () => ({
      reason: { gap_reason_id: '9', document_version_id: '3', app_user_id: '5', gap_reason_created_at: '2026-12-02T02:00:00Z' },
      revisions: [{ reason_revision_id: '19', gap_reason_id: '9', reason_revision_revision_no: 1, reason_revision_reason_kind: 'ORIGINAL', reason_revision_content: '9월 지급수수료 정산 반영', app_user_id: '5', reason_revision_written_at: '2026-12-02T02:00:00Z' }],
      links: [{ reason_gap_id: '1', reason_revision_id: '19', gap_cell_id: '468' }],
    })
    routes['POST /versions/3/review-requests'] = () => ({})

    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    // 목록에 Ping 항목과 퀵 필터가 보인다
    fireEvent.click(await screen.findByRole('button', { name: /Ping/ }))
    fireEvent.click(await screen.findByRole('link', { name: /기업문화센터/ }))

    // 갭 확인 & Ping 알림 확인 후 소명 작성 + 검토 요청
    expect(await screen.findByText(/62310/)).toBeTruthy()
    expect(screen.getByText(/\+6,242천원/)).toBeTruthy()
    const thumbBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    fireEvent.click(within(thumbBar).getByRole('button', { name: '소명 작성하기' }))
    const sheet = await screen.findByRole('dialog')
    fireEvent.change(within(sheet).getByLabelText('소명 내용'), { target: { value: '9월 지급수수료 정산 반영' } })
    fireEvent.click(within(sheet).getByRole('button', { name: '소명 저장 및 검토 요청' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/versions/3/reasons')).toBe(true))
    await waitFor(() => expect(calls.some((c) => c.path === '/versions/3/review-requests')).toBe(true))
    cleanup()

    // 경영기획(user 1) 로그인 → 승인하기
    store.set('cellsure.token', 'csm_planner')
    window.location.hash = '#/threads/version/3'
    routes['GET /me'] = () => ME
    routes['GET /versions/3/reasons'] = () => [{
      reason: { gap_reason_id: '9', document_version_id: '3', app_user_id: '5', gap_reason_created_at: '2026-12-02T02:00:00Z' },
      revisions: [{ reason_revision_id: '19', gap_reason_id: '9', reason_revision_revision_no: 1, reason_revision_reason_kind: 'ORIGINAL', reason_revision_content: '9월 지급수수료 정산 반영', app_user_id: '5', reason_revision_written_at: '2026-12-02T02:00:00Z' }],
      links: [{ reason_gap_id: '1', reason_revision_id: '19', gap_cell_id: '468' }],
    }]
    routes['GET /versions/3/review-history'] = () => ({
      events: [{ review_event_id: '3', document_version_id: '3', parse_run_id: '3', review_event_action: 'SUBMIT', review_event_from_status: 'PENDING_REVIEW', review_event_to_status: 'PENDING_REVIEW', review_event_review_comment: null, app_user_id: '5', review_event_acted_at: '2026-12-02T02:01:00Z' }],
    })
    routes['POST /versions/3/approvals'] = () => ({})
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    const plannerBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    fireEvent.click(within(plannerBar).getByRole('button', { name: '승인하기' }))
    await waitFor(() => expect(calls.find((c) => c.path === '/versions/3/approvals')?.body).toEqual({
      parse_run_id: '3',
      document_version_row_version: 2,
    }))
    cleanup()

    // 경영기획 직접 반려(RejectSheet) + 본인 업로드 가드
    routes['POST /versions/3/rejections'] = () => ({})
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    fireEvent.click(within(await screen.findByRole('region', { name: '하단 주 행동 바' })).getByRole('button', { name: '반려하기' }))
    const rejectSheet = await screen.findByRole('dialog')
    fireEvent.change(within(rejectSheet).getByLabelText('반려 사유'), { target: { value: '계약서 첨부 누락' } })
    fireEvent.click(within(rejectSheet).getByRole('button', { name: '반려 확정' }))
    await waitFor(() => expect(calls.find((c) => c.path === '/versions/3/rejections')?.body).toEqual({
      parse_run_id: '3',
      review_event_review_comment: '계약서 첨부 누락',
      document_version_row_version: 2,
    }))
    cleanup()

    // 반려 상태에서 소명 보완·재요청 및 Agent 초안 요청
    store.set('cellsure.token', 'csm_org')
    routes['GET /me'] = () => ({ user: { app_user_id: '5', app_user_email: 'c@corp.example', app_user_display_name: '조직C 정', app_user_role: 'ORG_MEMBER' }, memberships: [] })
    routes['GET /versions/3/gaps'] = () => ({
      version: { document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: 'REJECTED', app_user_id: '5', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:34:21Z', document_version_row_version: 3 },
      comparisons: [{ gap_comparison_id: '3', cycle_target_id: '33', current_parse_run_id: '3', baseline_parse_run_id: '1', gap_comparison_comparison_kind: 'PLAN_VS_CURRENT' }],
      gaps: [{ gap_cell_id: '468', gap_comparison_id: '3', baseline_cell_value_id: '1', current_cell_value_id: '2', gap_cell_match_key: 'OpEx|F1|62310|K|2026-09-01|2026-09-30', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '6242', gap_cell_delta_rate: '0.03', gap_cell_exceeds_threshold: true }],
    })
    routes['GET /versions/3/review-history'] = () => ({
      events: [{ review_event_id: '4', document_version_id: '3', parse_run_id: '3', review_event_action: 'REJECT', review_event_from_status: 'PENDING_REVIEW', review_event_to_status: 'REJECTED', review_event_review_comment: '계약서 첨부 누락', app_user_id: '1361', review_event_acted_at: '2026-12-02T02:02:00Z' }],
    })
    routes['POST /agent-runs'] = () => ({ agent_run_id: '99', agent_run_kind: 'REVISE_REASON', agent_run_status: 'PENDING', document_version_id: '3', collection_cycle_id: null, agent_run_message: 'x', agent_run_reply_text: null, agent_proposal_ids: [], agent_run_error_message: null })
    routes['POST /reasons/9/revisions'] = () => ({
      reason: { gap_reason_id: '9', document_version_id: '3', app_user_id: '5', gap_reason_created_at: '2026-12-02T02:00:00Z' },
      revisions: [{ reason_revision_id: '20', gap_reason_id: '9', reason_revision_revision_no: 2, reason_revision_reason_kind: 'ORIGINAL', reason_revision_content: '계약 번호 2026-09 보완', app_user_id: '5', reason_revision_written_at: '2026-12-02T02:05:00Z' }],
      links: [{ reason_gap_id: '1', reason_revision_id: '20', gap_cell_id: '468' }],
    })

    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    expect(await screen.findByText('계약서 첨부 누락')).toBeTruthy()
    const orgBar = await screen.findByRole('region', { name: '하단 주 행동 바' })
    fireEvent.click(within(orgBar).getByRole('button', { name: 'Agent 초안 요청' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/agent-runs')).toBe(true))

    fireEvent.click(within(orgBar).getByRole('button', { name: '소명 보완·재요청' }))
    const reviseSheet = await screen.findByRole('dialog')
    fireEvent.change(within(reviseSheet).getByLabelText('소명 내용'), { target: { value: '계약 번호 2026-09 보완' } })
    fireEvent.click(within(reviseSheet).getByRole('button', { name: '소명 저장 및 검토 요청' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/reasons/9/revisions')).toBe(true))
  })

  it('전사 집계(cycle) 대화방과 본인 업로드 승인 가드를 처리한다', async () => {
    store.set('cellsure.token', 'csm_planner')
    window.location.hash = '#/threads/cycle/788'
    routes['GET /agent-threads/cycle/788'] = () => ({
      thread: thread({
        thread_kind: 'CYCLE', document_version_id: null, collection_cycle_id: '788', organization_name: null,
        ledger_name: null, document_version_version_no: null, collection_cycle_planning_year: 2026, collection_cycle_collection_month: '2026-09-01',
      }),
      messages: [message({ document_version_id: null, collection_cycle_id: '788', agent_message_kind: 'AGGREGATE_HOLD', agent_message_text: '미승인 원장이 남아 있어요.' })],
      proposals: [proposal({ document_version_id: null, collection_cycle_id: '788', agent_proposal_kind: 'AGGREGATE_DECISION', agent_proposal_payload: { decision: 'HOLD', content: '보류합니다.', blockers: [{ organization_name: 'Comm센터', reason: '미제출' }] } })],
    })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    expect(await screen.findByText('집계 보류 알림')).toBeTruthy()
    expect(screen.getByText(/Comm센터 — 미제출/)).toBeTruthy()
    expect(screen.getByText(/3단계 · 집계 판단 대기/)).toBeTruthy()
    cleanup()

    window.location.hash = '#/threads/version/3'
    routes['GET /versions/3/gaps'] = () => ({
      version: { document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: 'PENDING_REVIEW', app_user_id: '1361', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:26:12Z', document_version_row_version: 2 },
      comparisons: [{ gap_comparison_id: '3', cycle_target_id: '33', current_parse_run_id: '3', baseline_parse_run_id: '1', gap_comparison_comparison_kind: 'PLAN_VS_CURRENT' }],
      gaps: [],
    })
    routes['GET /versions/3/reasons'] = () => []
    routes['GET /versions/3/review-history'] = () => ({ events: [] })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    expect(await screen.findByText('내가 올린 버전은 다른 경영기획 담당자가 검토해요.')).toBeTruthy()
    cleanup()

    // 소명 전(미제출) 버전은 경영기획에게 승인/반려 대신 대기 안내를 보인다
    routes['GET /versions/3/gaps'] = () => ({
      version: { document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: 'PENDING_REVIEW', app_user_id: '5', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:26:12Z', document_version_row_version: 2 },
      comparisons: [{ gap_comparison_id: '3', cycle_target_id: '33', current_parse_run_id: '3', baseline_parse_run_id: '1', gap_comparison_comparison_kind: 'PLAN_VS_CURRENT' }],
      gaps: [{ gap_cell_id: '468', gap_comparison_id: '3', baseline_cell_value_id: '1', current_cell_value_id: '2', gap_cell_match_key: 'OpEx|F1|62310|K|2026-09-01|2026-09-30', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '6242', gap_cell_delta_rate: '0.03', gap_cell_exceeds_threshold: true }],
    })
    render(<App initial={{ apiBase: 'http://mac:8080/api/v1' }} />)
    expect(await screen.findByText('조직 담당자의 소명·검토 요청을 기다리고 있어요.')).toBeTruthy()
  })
})
