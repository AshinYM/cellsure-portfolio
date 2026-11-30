import type { ErrorEnvelope } from './schema'

export const API_BASE = '/api/v1'

export class ApiError extends Error {
  readonly code: string
  readonly status: number
  /** 오류 상세 목록. 없으면 빈 목록 */
  readonly details: readonly unknown[]
  /** 같은 코드 안의 세부 이유(error.details[0].reason, 예: 마감 회차의 CYCLE_CLOSED). 없으면 null */
  readonly reason: string | null

  constructor(code: string, message: string, status: number, details: readonly unknown[] = [], reason: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
    this.reason = reason
  }
}

type Query = Record<string, string | number | null | undefined>

export interface RequestOptions {
  query?: Query
  json?: unknown
  form?: FormData
}

function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value != null && value !== '') params.set(key, String(value))
  }
  const search = params.toString()
  return API_BASE + path + (search ? '?' + search : '')
}

const FALLBACK: Record<number, string> = {
  401: '로그인이 필요합니다.',
  403: '이 자료를 볼 권한이 없습니다.',
  404: '찾는 자료가 없습니다.',
  409: '다른 사람이 먼저 바꿨습니다. 새로 고친 뒤 다시 시도하세요.',
  // 개발 서버 프록시가 백엔드에 닿지 못하면 502를 준다. 배포 환경의 게이트웨이 오류도 같다.
  502: '백엔드 서버에 연결하지 못했습니다. 백엔드가 켜져 있는지 확인하세요.',
  503: '백엔드 서버에 연결하지 못했습니다. 백엔드가 켜져 있는지 확인하세요.',
  504: '백엔드 서버에 연결하지 못했습니다. 백엔드가 켜져 있는지 확인하세요.',
}

async function toError(response: Response): Promise<ApiError> {
  const fallback = FALLBACK[response.status] ?? '요청을 처리하지 못했습니다. 잠시 뒤 다시 시도하세요.'
  try {
    const envelope = (await response.json()) as Partial<ErrorEnvelope>
    const details = Array.isArray(envelope.error?.details) ? envelope.error.details : []
    const first: unknown = details[0]
    const reason = first && typeof first === 'object' && 'reason' in first ? first.reason : null
    return new ApiError(envelope.error?.code ?? 'UNKNOWN', envelope.error?.message || fallback, response.status, details, typeof reason === 'string' ? reason : null)
  } catch {
    return new ApiError('UNKNOWN', fallback, response.status)
  }
}

function requestHeaders(method: string, json: unknown): Record<string, string> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method.toUpperCase())) {
    // CELL-133: 서버가 내려준 raw CSRF 토큰을 매 요청마다 다시 읽는다.
    const cookie = document.cookie.split(';').map((part) => part.trim()).find((part) => part.startsWith('XSRF-TOKEN='))
    const token = cookie?.slice('XSRF-TOKEN='.length)
    if (token) headers['X-XSRF-TOKEN'] = token
  }
  return headers
}

async function send(method: string, path: string, options: RequestOptions): Promise<Response> {
  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      credentials: 'same-origin',
      headers: requestHeaders(method, options.json),
      body: options.form ?? (options.json === undefined ? undefined : JSON.stringify(options.json)),
    })
  } catch {
    throw new ApiError('NETWORK', '서버에 연결하지 못했습니다. 네트워크를 확인하세요.', 0)
  }
  if (!response.ok) throw await toError(response)
  return response
}

type Envelope<T> = { data: T; meta?: { next_cursor?: string | null } | null }

async function envelopeOf<T>(method: string, path: string, options: RequestOptions): Promise<Envelope<T>> {
  const response = await send(method, path, options)
  const envelope: unknown = await response.json().catch(() => null)
  if (typeof envelope !== 'object' || envelope === null || !('data' in envelope)) {
    throw new ApiError('BAD_RESPONSE', '서버 응답 형식이 계약과 다릅니다.', response.status)
  }
  return envelope as Envelope<T>
}

/** 응답 봉투({ success, data, error, meta })에서 data만 꺼낸다. 봉투가 아니면 오류로 본다. */
export async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  return (await envelopeOf<T>(method, path, options)).data
}

const MAX_PAGES = 200

/** 목록 조회. 서버가 쪽으로 나눠 주면 meta.next_cursor를 따라 끝까지 받는다. 쪽 크기·상한은 계약에서 미정이다(TBD D-24). */
export async function requestList<T>(path: string, query: Query = {}): Promise<T[]> {
  let items: T[] = []
  let cursor: string | null | undefined
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const { data, meta } = await envelopeOf<T[]>('GET', path, { query: { ...query, cursor } })
    items = [...items, ...data]
    cursor = meta?.next_cursor
    if (!cursor) return items
  }
  // 일부만 받은 목록을 전부인 것처럼 보이지 않는다.
  throw new ApiError('BAD_RESPONSE', '목록이 너무 길어 끝까지 받지 못했습니다.', 200)
}

/** 파일 내려받기(원본 파일, .xlsx 내보내기). */
export async function download(method: string, path: string, options: RequestOptions = {}): Promise<Blob> {
  const response = await send(method, path, options)
  return response.blob()
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '알 수 없는 오류가 났습니다.'
}
