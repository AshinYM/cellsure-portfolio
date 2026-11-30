import { afterEach, expect, test, vi } from 'vitest'
import { saveBlob } from '../app/download'
import { ApiError, download, request, requestList } from './client'

const real = globalThis.fetch
afterEach(() => {
  globalThis.fetch = real
  document.cookie = 'XSRF-TOKEN=; Max-Age=0; Path=/'
  document.cookie = 'OTHER-XSRF-TOKEN=; Max-Age=0; Path=/'
  vi.restoreAllMocks()
})

const reply = (body: unknown, status = 200) => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status })

test.each(['POST', 'PUT', 'PATCH', 'DELETE'])('%s는 CSRF 쿠키 값을 변환하지 않고 헤더로 보낸다', async (method) => {
  document.cookie = 'OTHER-XSRF-TOKEN=wrong; Path=/'
  document.cookie = 'XSRF-TOKEN=raw%2Ftoken%3D; Path=/'
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(reply({ data: null }))
  globalThis.fetch = fetcher

  await request(method, '/users/u1/role', { json: { app_user_role: 'PLANNER' } })

  const init = fetcher.mock.calls[0][1]!
  const headers = new Headers(init.headers)
  expect(headers.get('X-XSRF-TOKEN')).toBe('raw%2Ftoken%3D')
  expect(headers.get('Content-Type')).toBe('application/json')
  expect(init.credentials).toBe('same-origin')
  expect(headers.has('Authorization')).toBe(false)
})

test.each(['GET', 'HEAD', 'OPTIONS'])('%s에는 CSRF 헤더를 붙이지 않는다', async (method) => {
  document.cookie = 'XSRF-TOKEN=read-token; Path=/'
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(reply({ data: null }))
  globalThis.fetch = fetcher

  await request(method, '/me')

  expect(new Headers(fetcher.mock.calls[0][1]!.headers).has('X-XSRF-TOKEN')).toBe(false)
})

test('CSRF 쿠키가 없으면 임의의 토큰을 보내지 않는다', async () => {
  document.cookie = 'OTHER-XSRF-TOKEN=wrong; Path=/'
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(reply({ data: null }))
  globalThis.fetch = fetcher

  await request('POST', '/logout')

  expect(new Headers(fetcher.mock.calls[0][1]!.headers).has('X-XSRF-TOKEN')).toBe(false)
})

test('CSRF 쿠키가 바뀌면 다음 요청에 새 값을 보낸다', async () => {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => reply({ data: null }))
  globalThis.fetch = fetcher
  document.cookie = 'XSRF-TOKEN=first; Path=/'
  await request('POST', '/logout')
  document.cookie = 'XSRF-TOKEN=second; Path=/'
  await request('POST', '/logout')

  expect(fetcher.mock.calls.map(([, init]) => new Headers(init!.headers).get('X-XSRF-TOKEN'))).toEqual(['first', 'second'])
})

test('파일 업로드에도 CSRF를 보내고 multipart 경계는 브라우저가 정하게 둔다', async () => {
  document.cookie = 'XSRF-TOKEN=upload-token; Path=/'
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(reply({ data: null }))
  globalThis.fetch = fetcher
  const form = new FormData()
  form.append('file', new File(['synthetic'], 'sample.xlsx'))

  await request('POST', '/files', { form })

  const init = fetcher.mock.calls[0][1]!
  expect(new Headers(init.headers).get('X-XSRF-TOKEN')).toBe('upload-token')
  expect(new Headers(init.headers).has('Content-Type')).toBe(false)
  expect(init.body).toBe(form)
})

test('POST 파일 내려받기에도 CSRF 헤더를 보낸다', async () => {
  document.cookie = 'XSRF-TOKEN=export-token; Path=/'
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(reply('synthetic export'))
  globalThis.fetch = fetcher

  await download('POST', '/exports', { json: { review_event_ids: [] } })

  expect(new Headers(fetcher.mock.calls[0][1]!.headers).get('X-XSRF-TOKEN')).toBe('export-token')
})

test('목록이 쪽으로 나뉘어 오면 다음 커서를 따라 끝까지 받는다', async () => {
  const urls: string[] = []
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    urls.push(String(input))
    return String(input).includes('cursor=c2')
      ? reply({ success: true, data: [3], error: null, meta: { next_cursor: null } })
      : reply({ success: true, data: [1, 2], error: null, meta: { next_cursor: 'c2' } })
  }) as typeof fetch

  expect(await requestList<number>('/ledgers', { template_id: 't' })).toEqual([1, 2, 3])
  expect(urls).toEqual(['/api/v1/ledgers?template_id=t', '/api/v1/ledgers?template_id=t&cursor=c2'])
})

test('커서가 끝나지 않으면 조용히 자르지 않고 오류로 알린다', async () => {
  globalThis.fetch = (async () => reply({ success: true, data: [1], error: null, meta: { next_cursor: 'again' } })) as typeof fetch

  await expect(requestList('/ledgers')).rejects.toMatchObject({ code: 'BAD_RESPONSE' })
})

test('응답이 봉투 형식이 아니거나 오류 본문이 JSON이 아니어도 뜻이 있는 오류를 낸다', async () => {
  globalThis.fetch = (async () => reply('<html>')) as typeof fetch
  await expect(request('GET', '/me')).rejects.toMatchObject({ code: 'BAD_RESPONSE' })

  globalThis.fetch = (async () => reply('Bad Gateway', 502)) as typeof fetch
  const error = await request('GET', '/me').catch((caught: unknown) => caught)
  expect(error).toBeInstanceOf(ApiError)
  expect((error as ApiError).message).toBe('백엔드 서버에 연결하지 못했습니다. 백엔드가 켜져 있는지 확인하세요.')
})

test('내려받은 파일은 이름을 붙여 저장하고, 저장이 시작된 뒤에 주소를 푼다', () => {
  vi.useFakeTimers()
  const create = vi.fn(() => 'blob:mock')
  const revoke = vi.fn()
  Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    expect(this.download).toBe('승인본.xlsx')
    expect(revoke).not.toHaveBeenCalled()
  })

  saveBlob(new Blob(['x']), '승인본.xlsx')
  expect(click).toHaveBeenCalledOnce()
  vi.runAllTimers()
  expect(revoke).toHaveBeenCalledWith('blob:mock')
  vi.useRealTimers()
})

test('오류 응답의 details[0].reason을 ApiError.reason으로 읽는다', async () => {
  globalThis.fetch = vi.fn<typeof fetch>().mockResolvedValue(reply({ success: false, data: null, error: { code: 'CONFLICT', message: '마감된 회차입니다', details: [{ reason: 'CYCLE_CLOSED' }] } }, 409))

  const error = await request('POST', '/agent-runs', { json: {} }).catch((caught: unknown) => caught)

  expect(error).toBeInstanceOf(ApiError)
  expect((error as ApiError).reason).toBe('CYCLE_CLOSED')
  expect((error as ApiError).status).toBe(409)
})

test('detail이 없거나 이유가 문자열이 아니면 reason은 null이다', async () => {
  globalThis.fetch = vi.fn<typeof fetch>().mockResolvedValue(reply({ success: false, data: null, error: { code: 'CONFLICT', message: 'x', detail: { reason: 3 } } }, 409))

  const error = await request('GET', '/x').catch((caught: unknown) => caught)

  expect((error as ApiError).reason).toBeNull()
})
