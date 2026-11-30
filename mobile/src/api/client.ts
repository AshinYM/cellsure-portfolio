// 웹 FE(design-fe/src/api/client.ts)와 같은 봉투 처리. 다른 점은 둘이다.
// 1) 주소: 앱은 같은 도메인이 아니라서 BE 주소를 설정으로 받는다(기본 VITE_CELLSURE_API).
// 2) 인증: 세션 쿠키·CSRF 대신 앱 토큰(Authorization: Bearer). CSRF 대상이 아니다(BE CELL-216).

export class ApiError extends Error {
  readonly code: string
  readonly status: number

  constructor(code: string, message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
  }
}

const FALLBACK: Record<number, string> = {
  401: '로그인이 필요합니다.',
  403: '이 자료를 볼 권한이 없습니다.',
  404: '찾는 자료가 없습니다.',
  409: '다른 사람이 먼저 처리했어요. 새로 불러온 뒤 다시 확인하세요.',
  502: 'CellSure 서버에 연결하지 못했습니다.',
  503: 'CellSure 서버에 연결하지 못했습니다.',
  504: 'CellSure 서버에 연결하지 못했습니다.',
}

export interface ClientConfig {
  /** 예: http://10.0.2.2:8080/api/v1 */
  baseUrl: string
  token: string | null
  /** 401을 받으면 부른다(앱 토큰이 끝났다 → 로그인 화면) */
  onUnauthorized?: () => void
}

export type Query = Record<string, string | number | null | undefined>

export function buildUrl(baseUrl: string, path: string, query?: Query): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value != null && value !== '') params.set(key, String(value))
  }
  const search = params.toString()
  return baseUrl.replace(/\/+$/, '') + path + (search ? '?' + search : '')
}

async function toError(response: Response): Promise<ApiError> {
  const fallback = FALLBACK[response.status] ?? '요청을 처리하지 못했습니다. 잠시 뒤 다시 시도하세요.'
  try {
    const envelope = (await response.json()) as { error?: { code?: string; message?: string } }
    return new ApiError(envelope.error?.code ?? 'UNKNOWN', envelope.error?.message || fallback, response.status)
  } catch {
    return new ApiError('UNKNOWN', fallback, response.status)
  }
}

export function createClient(config: ClientConfig) {
  async function send(method: string, path: string, json?: unknown, query?: Query): Promise<Response> {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (json !== undefined) headers['Content-Type'] = 'application/json'
    if (config.token) headers.Authorization = `Bearer ${config.token}`
    let response: Response
    try {
      response = await fetch(buildUrl(config.baseUrl, path, query), {
        method,
        headers,
        body: json === undefined ? undefined : JSON.stringify(json),
      })
    } catch {
      throw new ApiError('NETWORK', 'CellSure 서버에 연결하지 못했습니다. 네트워크와 서버 주소를 확인하세요.', 0)
    }
    if (response.status === 401 && config.token) config.onUnauthorized?.()
    if (!response.ok) throw await toError(response)
    return response
  }

  /** 봉투({ success, data, error, meta })에서 data만 꺼낸다. 204는 undefined. */
  async function request<T>(method: string, path: string, json?: unknown, query?: Query): Promise<T> {
    const response = await send(method, path, json, query)
    if (response.status === 204) return undefined as T
    const envelope: unknown = await response.json().catch(() => null)
    if (typeof envelope !== 'object' || envelope === null || !('data' in envelope)) {
      throw new ApiError('BAD_RESPONSE', '서버 응답 형식이 계약과 다릅니다.', response.status)
    }
    return (envelope as { data: T }).data
  }

  return { request }
}

export type Client = ReturnType<typeof createClient>
