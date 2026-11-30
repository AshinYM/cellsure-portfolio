// BE 응답 타입(snake_case, ID는 문자열). OpenAPI에 아직 없는 모바일·대화 API(CELL-216)는 BE DTO와 같은 이름으로 손으로 적는다.

export type ProposalKind = 'SUBMIT_REASON' | 'REVIEW_DECISION' | 'AGGREGATE_DECISION'
export type ProposalStatus = 'PENDING' | 'CONFIRMED' | 'DISCARDED' | 'FAILED'

/** API-AX-02~05 Agent 제안 */
export interface AgentProposal {
  agent_proposal_id: string
  agent_proposal_kind: ProposalKind
  agent_proposal_status: ProposalStatus
  owner_app_user_id: string
  agent_proposal_proposed_by: string
  agent_proposal_summary: string
  document_version_id: string | null
  collection_cycle_id: string | null
  agent_proposal_payload: ProposalPayload
  agent_proposal_final_payload: ProposalPayload | null
  agent_proposal_result: { error?: string; message?: string; [key: string]: unknown } | null
  agent_proposal_created_at: string
  agent_proposal_decided_at: string | null
  decided_by_app_user_id: string | null
  agent_proposal_row_version: number
}

export interface ProposalPayload {
  content?: string
  decision?: 'APPROVE' | 'REJECT' | 'CONFIRM' | 'HOLD'
  gap_cell_ids?: string[]
  blockers?: { ledger_id?: string | number; ledger_name?: string; organization_name?: string; reason?: string }[]
  [key: string]: unknown
}

/** API-AX-13 대화방 한 줄 */
export interface AgentThread {
  thread_kind: 'VERSION' | 'CYCLE'
  document_version_id: string | null
  collection_cycle_id: string | null
  organization_name: string | null
  ledger_name: string | null
  document_version_version_no: number | null
  collection_cycle_planning_year: number | null
  collection_cycle_collection_month: string | null
  last_text: string | null
  last_at: string | null
  pending_count: number
}

/** API-AX-14 메시지 */
export interface AgentMessage {
  agent_message_id: string
  document_version_id: string | null
  collection_cycle_id: string | null
  agent_proposal_id: string | null
  agent_message_from_agent: string
  agent_message_to_agent: string
  agent_message_kind: string
  agent_message_text: string
  agent_message_a2a_task_id: string | null
  agent_message_created_at: string
}

export interface AgentThreadDetail {
  thread: AgentThread
  messages: AgentMessage[]
  proposals: AgentProposal[]
}

/** API-AUTH-03 */
export interface Identity {
  user: { app_user_id: string; app_user_email: string; app_user_display_name: string; app_user_role: string }
  memberships: { organization_id: string; organization_name?: string; organization_member_responsibility: string }[]
}

/** API-MO-02·04 */
export interface MobileToken {
  mobile_token: string
  mobile_token_expires_at: string
  app_user_id: string
}
