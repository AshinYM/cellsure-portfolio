import { afterEach, describe, expect, it, vi } from 'vitest'
import { buildUrl, createClient } from './client'
import { api } from './endpoints'
import { proposal } from '../test/fixtures'

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => vi.unstubAllGlobals())

describe('API 클라이언트', () => {
  it('주소를 만들고 앱 토큰을 Bearer로, CSRF 없이 보낸다', async () => {
    const fetch = vi.fn().mockImplementation(async () => reply(200, { success: true, data: [] }))
    vi.stubGlobal('fetch', fetch)
    const client = createClient({ baseUrl: 'http://10.0.2.2:8080/api/v1/', token: 'csm_x' })
    await expect(api.threads(client)).resolves.toEqual([])
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('http://10.0.2.2:8080/api/v1/agent-threads')
    expect(init.headers).toEqual({ Accept: 'application/json', Authorization: 'Bearer csm_x' })
    expect(buildUrl('http://h/api/v1', '/x', { a: 1, b: null, c: '' })).toBe('http://h/api/v1/x?a=1')
  })

  it('확정은 화면이 읽은 row_version과 고친 본문을 보낸다', async () => {
    const fetch = vi.fn().mockImplementation(async () => reply(200, { success: true, data: proposal({ agent_proposal_status: 'CONFIRMED' }) }))
    vi.stubGlobal('fetch', fetch)
    const client = createClient({ baseUrl: 'http://h/api/v1', token: 't' })
    await api.confirm(client, proposal({ agent_proposal_row_version: 3 }), '고친 사유')
    expect(fetch.mock.calls[0][0]).toBe('http://h/api/v1/agent-proposals/41/confirm')
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ agent_proposal_row_version: 3, final_content: '고친 사유' })
    await api.discard(client, proposal())
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ agent_proposal_row_version: 1 })
  })

  it('오류 봉투의 메시지를 쓰고, 401이면 로그인이 끝났다고 알린다', async () => {
    const onUnauthorized = vi.fn()
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(reply(409, { success: false, error: { code: 'CONFLICT', message: '이미 처리된 제안입니다(CONFIRMED).' } }))
      .mockResolvedValueOnce(reply(401, { success: false, error: { code: 'UNAUTHENTICATED' } }))
      .mockResolvedValueOnce(new Response('oops', { status: 502 }))
      .mockResolvedValueOnce(reply(204))
      .mockResolvedValueOnce(reply(200, { nope: true }))
      .mockRejectedValueOnce(new TypeError('offline')))
    const client = createClient({ baseUrl: 'http://h/api/v1', token: 't', onUnauthorized })
    await expect(api.me(client)).rejects.toMatchObject({ status: 409, code: 'CONFLICT', message: '이미 처리된 제안입니다(CONFIRMED).' })
    await expect(api.me(client)).rejects.toMatchObject({ status: 401, message: '로그인이 필요합니다.' })
    expect(onUnauthorized).toHaveBeenCalledOnce()
    await expect(api.me(client)).rejects.toMatchObject({ status: 502, message: 'CellSure 서버에 연결하지 못했습니다.' })
    await expect(api.logout(client)).resolves.toBeUndefined()
    await expect(api.me(client)).rejects.toMatchObject({ code: 'BAD_RESPONSE' })
    await expect(api.me(client)).rejects.toMatchObject({ code: 'NETWORK', status: 0 })
  })

  it('앱 로그인·기기 경로', async () => {
    const fetch = vi.fn().mockImplementation(async () => reply(201, { success: true, data: { mobile_token: 'csm_1' } }))
    vi.stubGlobal('fetch', fetch)
    const client = createClient({ baseUrl: 'http://h/api/v1', token: null })
    await api.exchangeCode(client, 'abc')
    await api.devToken(client, '1361')
    await api.registerDevice(client, 'fcm-1')
    await api.unregisterDevice(client)
    await api.thread(client, 'cycle', '788')
    await api.proposal(client, '41')
    expect(fetch.mock.calls.map((c) => [c[1].method, c[0].replace('http://h/api/v1', '')])).toEqual([
      ['POST', '/auth/mobile/token'], ['POST', '/auth/mobile/dev-token'], ['PUT', '/devices/current'],
      ['DELETE', '/devices/current'], ['GET', '/agent-threads/cycle/788'], ['GET', '/agent-proposals/41'],
    ])
    expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({ push_token: 'fcm-1', platform: 'ANDROID' })
    expect(fetch.mock.calls[0][1].headers.Authorization).toBeUndefined()
  })
})
