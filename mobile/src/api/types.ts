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

export interface Cycle {
  collection_cycle_id: string
  collection_cycle_planning_year: number
  collection_cycle_collection_month: string
  collection_cycle_due_at: string | null
  collection_cycle_status: 'OPEN' | 'CLOSED'
}

export interface VersionInfo {
  document_version_id: string
  ledger_id: string
  document_version_version_no: number
  document_version_workflow_status: string | null
  app_user_id: string
  document_version_created_at: string
  document_version_updated_at: string
  document_version_row_version: number
  document_version_upload_comment?: string
}

export interface GapComparison {
  gap_comparison_id: string
  cycle_target_id: string
  current_parse_run_id: string
  baseline_parse_run_id: string
  gap_comparison_comparison_kind: string
}

export interface GapCell {
  gap_cell_id: string
  gap_comparison_id: string
  baseline_cell_value_id: string | null
  current_cell_value_id: string | null
  gap_cell_match_key: string
  gap_cell_change_kind: string
  gap_cell_delta_value: string | null
  gap_cell_delta_rate: string | null
  gap_cell_exceeds_threshold: boolean
}

export interface GapView {
  version: VersionInfo
  comparisons: GapComparison[]
  gaps: GapCell[]
}

export interface RecognitionView {
  parse_run: { parse_run_id: string }
  version: VersionInfo
}

export interface ReasonRevision {
  reason_revision_id: string
  gap_reason_id: string
  reason_revision_revision_no: number
  reason_revision_reason_kind: string
  reason_revision_content: string
  app_user_id: string
  reason_revision_written_at: string
  reason_revision_submitted_at?: string | null
}

export interface ReasonView {
  reason: {
    gap_reason_id: string
    document_version_id: string
    app_user_id: string
    gap_reason_created_at: string
  }
  revisions: ReasonRevision[]
  links: { reason_gap_id: string; reason_revision_id: string; gap_cell_id: string }[]
  account_amounts?: { data_row_account_key: string | null; amount: string | null }[]
}

export interface ReviewEvent {
  review_event_id: string
  document_version_id: string
  parse_run_id: string | null
  review_event_action: string
  review_event_from_status: string
  review_event_to_status: string
  review_event_review_comment: string | null
  app_user_id: string
  review_event_acted_at: string
}

export interface ReviewHistory {
  events: ReviewEvent[]
}

export interface NotificationItem {
  notification_id: string
  document_version_id: string
  notification_kind: string
  notification_status: string
  notification_scheduled_at: string
}

export interface Submission {
  target: {
    cycle_target_id: string
    collection_cycle_id: string
    ledger_id: string
    cycle_target_requested_at: string
  }
  ledger: {
    ledger_id: string
    organization_id: string
    template_id: string
    ledger_planning_year: number
    plan_review_event_id: string | null
    current_review_event_id: string | null
    ledger_name: string
    organization_name?: string | null
  }
  versions: VersionInfo[]
  review_events: ReviewEvent[]
  reasons: ReasonView[]
  gaps: GapCell[]
  notifications: NotificationItem[]
}

export interface AgentRun {
  agent_run_id: string
  agent_run_kind: 'DRAFT_REASON' | 'REVISE_REASON' | 'REVIEW_REASONS' | 'REVIEW_AGGREGATE' | 'ASK'
  agent_run_status: 'PENDING' | 'RUNNING' | 'SUCCEEDED' | 'FAILED'
  document_version_id: string | null
  collection_cycle_id: string | null
  agent_run_message: string
  agent_run_reply_text: string | null
  agent_proposal_ids: string[]
  agent_run_error_message: string | null
}
