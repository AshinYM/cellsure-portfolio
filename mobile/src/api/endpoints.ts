import type { Client } from './client'
import type { AgentProposal, AgentThread, AgentThreadDetail, Identity, MobileToken } from './types'

// API ID별 호출. 모바일이 쓰는 것만.

export const api = {
  /** API-AUTH-03 */
  me: (c: Client) => c.request<Identity>('GET', '/me'),

  /** API-MO-02 딥링크로 받은 일회용 코드 → 앱 토큰 */
  exchangeCode: (c: Client, code: string) => c.request<MobileToken>('POST', '/auth/mobile/token', { code }),
  /** API-MO-03 */
  logout: (c: Client) => c.request<void>('DELETE', '/auth/mobile/token'),
  /** API-MO-04 개발 전용(BE가 dev-user-header일 때만) */
  devToken: (c: Client, appUserId: string) =>
    c.request<MobileToken>('POST', '/auth/mobile/dev-token', { app_user_id: appUserId }),

  /** API-MO-05·06 */
  registerDevice: (c: Client, pushToken: string) =>
    c.request<void>('PUT', '/devices/current', { push_token: pushToken, platform: 'ANDROID' }),
  unregisterDevice: (c: Client) => c.request<void>('DELETE', '/devices/current'),

  /** API-AX-13·14 */
  threads: (c: Client) => c.request<AgentThread[]>('GET', '/agent-threads'),
  thread: (c: Client, kind: 'version' | 'cycle', id: string) =>
    c.request<AgentThreadDetail>('GET', `/agent-threads/${kind}/${encodeURIComponent(id)}`),

  /** API-AX-03~05 */
  proposal: (c: Client, id: string) => c.request<AgentProposal>('GET', `/agent-proposals/${encodeURIComponent(id)}`),
  confirm: (c: Client, p: AgentProposal, finalContent?: string) =>
    c.request<AgentProposal>('POST', `/agent-proposals/${encodeURIComponent(p.agent_proposal_id)}/confirm`, {
      agent_proposal_row_version: p.agent_proposal_row_version,
      ...(finalContent === undefined ? {} : { final_content: finalContent }),
    }),
  discard: (c: Client, p: AgentProposal) =>
    c.request<AgentProposal>('POST', `/agent-proposals/${encodeURIComponent(p.agent_proposal_id)}/discard`, {
      agent_proposal_row_version: p.agent_proposal_row_version,
    }),
}
