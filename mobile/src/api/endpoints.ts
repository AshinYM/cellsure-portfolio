import type { Client } from './client'
import type {
  AgentProposal, AgentRun, AgentThread, AgentThreadDetail, Cycle, GapView, Identity, MobileToken,
  ReasonView, RecognitionView, ReviewHistory, Submission,
} from './types'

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

  /** 회차·제출·알림(Ping/반려) */
  cycles: (c: Client) => c.request<Cycle[]>('GET', '/cycles'),
  submissions: (c: Client, cycleId: string) =>
    c.request<Submission[]>('GET', '/submissions', undefined, { collection_cycle_id: cycleId }),

  /** 버전 갭·소명·이력·승인·반려 */
  gaps: (c: Client, versionId: string) =>
    c.request<GapView>('GET', `/versions/${encodeURIComponent(versionId)}/gaps`),
  recognition: (c: Client, versionId: string) =>
    c.request<RecognitionView>('GET', `/versions/${encodeURIComponent(versionId)}/recognition`),
  reasons: (c: Client, versionId: string) =>
    c.request<ReasonView[]>('GET', `/versions/${encodeURIComponent(versionId)}/reasons`),
  reviewHistory: (c: Client, versionId: string) =>
    c.request<ReviewHistory>('GET', `/versions/${encodeURIComponent(versionId)}/review-history`),
  saveReason: (c: Client, versionId: string, content: string, gapCellIds: string[]) =>
    c.request<ReasonView>('POST', `/versions/${encodeURIComponent(versionId)}/reasons`, {
      reason_revision_content: content,
      gap_cell_ids: gapCellIds,
    }),
  reviseReason: (c: Client, reasonId: string, content: string, gapCellIds: string[]) =>
    c.request<ReasonView>('POST', `/reasons/${encodeURIComponent(reasonId)}/revisions`, {
      reason_revision_content: content,
      gap_cell_ids: gapCellIds,
    }),
  requestReview: (c: Client, versionId: string, reasonRevisionIds: string[], rowVersion: number) =>
    c.request<unknown>('POST', `/versions/${encodeURIComponent(versionId)}/review-requests`, {
      reason_revision_ids: reasonRevisionIds,
      document_version_row_version: rowVersion,
    }),
  approve: (c: Client, versionId: string, parseRunId: string, rowVersion: number) =>
    c.request<unknown>('POST', `/versions/${encodeURIComponent(versionId)}/approvals`, {
      parse_run_id: parseRunId,
      document_version_row_version: rowVersion,
    }),
  reject: (c: Client, versionId: string, parseRunId: string, comment: string, rowVersion: number) =>
    c.request<unknown>('POST', `/versions/${encodeURIComponent(versionId)}/rejections`, {
      parse_run_id: parseRunId,
      review_event_review_comment: comment,
      document_version_row_version: rowVersion,
    }),

  /** Agent 초안 요청 (API-AX-07·09) */
  createAgentRun: (c: Client, input: {
    agent_run_kind: 'DRAFT_REASON' | 'REVISE_REASON' | 'REVIEW_REASONS' | 'REVIEW_AGGREGATE'
    document_version_id?: string
    collection_cycle_id?: string
    message: string
  }) => c.request<AgentRun>('POST', '/agent-runs', input),
  agentRun: (c: Client, runId: string) =>
    c.request<AgentRun>('GET', `/agent-runs/${encodeURIComponent(runId)}`),
}
