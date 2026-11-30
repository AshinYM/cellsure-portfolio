// 목 서버 핸들러가 함께 쓰는 요청 문맥과 오류. server.ts와 agent.ts가 서로를 가져오지 않도록 따로 둔다.
import { ROLE } from '../../domain/codes'
import type * as S from '../schema'
import type { Db } from './db'

export class MockError extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly details?: unknown[], readonly reason?: string) {
    super(message)
  }
}

export interface Ctx {
  db: Db
  me: S.User
  params: string[]
  query: URLSearchParams
  json: Record<string, unknown>
  form: FormData | null
}
export type Route = [method: string, pattern: RegExp, handler: (ctx: Ctx) => unknown, status?: number]

export const now = () => new Date(Date.now() + 9 * 3_600_000).toISOString().replace(/\.\d+Z$/, '+09:00')
export const isPlanning = (me: S.User) => me.app_user_role === ROLE.PLANNING
export const fail = (status: number, code: string, message: string, details?: unknown[], reason?: string): never => {
  throw new MockError(status, code, message, details, reason)
}

export function requirePlanning({ me }: Ctx): void {
  if (!isPlanning(me)) fail(403, 'FORBIDDEN', '경영기획만 쓸 수 있는 기능입니다.')
}

export function myOrgIds(db: Db, me: S.User): Set<string> {
  return new Set(db.memberships.filter((m) => m.app_user_id === me.app_user_id && m.organization_member_active).map((m) => m.organization_id))
}
