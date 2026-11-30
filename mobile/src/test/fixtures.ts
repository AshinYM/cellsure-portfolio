import type { AgentMessage, AgentProposal, AgentThread } from '../api/types'

// 시험용 BE 응답 한 건(ID는 문자열). 필요한 칸만 바꿔 쓴다.

export function proposal(over: Partial<AgentProposal> = {}): AgentProposal {
  return {
    agent_proposal_id: '41', agent_proposal_kind: 'REVIEW_DECISION', agent_proposal_status: 'PENDING',
    owner_app_user_id: '1361', agent_proposal_proposed_by: 'ax-mcp/planner-agent', agent_proposal_summary: '반려 제안',
    document_version_id: '1499', collection_cycle_id: null,
    agent_proposal_payload: { decision: 'REJECT', content: '외주비 2·3월 근거를 붙여 주세요.' },
    agent_proposal_final_payload: null, agent_proposal_result: null,
    agent_proposal_created_at: '2026-11-30T11:40:00+09:00', agent_proposal_decided_at: null, decided_by_app_user_id: null,
    agent_proposal_row_version: 1, ...over,
  }
}

export function message(over: Partial<AgentMessage> = {}): AgentMessage {
  return {
    agent_message_id: '1', document_version_id: '1499', collection_cycle_id: null, agent_proposal_id: null,
    agent_message_from_agent: 'CellSure 부서 Agent · 영업1팀', agent_message_to_agent: 'CellSure 경영기획 Agent',
    agent_message_kind: 'REASON_SUBMITTED', agent_message_text: '갭 4개에 소명을 달아 제출했어요.', agent_message_a2a_task_id: 't1',
    agent_message_created_at: '2026-11-30T10:02:00+09:00', ...over,
  }
}

export function thread(over: Partial<AgentThread> = {}): AgentThread {
  return {
    thread_kind: 'VERSION', document_version_id: '1499', collection_cycle_id: null, organization_name: '영업1팀',
    ledger_name: '11월 실적', document_version_version_no: 3, collection_cycle_planning_year: null,
    collection_cycle_collection_month: null, last_text: '반려를 제안해요', last_at: '2026-11-30T11:40:00+09:00',
    pending_count: 1, ...over,
  }
}
