import { afterEach, expect, test, vi } from 'vitest'
import { saveBlob } from '../app/download'
import { ApiError, request, requestList } from './client'

const real = globalThis.fetch
afterEach(() => {
  globalThis.fetch = real
  vi.restoreAllMocks()
})

const reply = (body: unknown, status = 200) => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status })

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
  expect((error as ApiError).message).toBe('요청을 처리하지 못했습니다. 잠시 뒤 다시 시도하세요.')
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
