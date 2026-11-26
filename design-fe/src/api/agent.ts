import type { VALUE_TYPE } from '../domain/codes'

// A2A pending.py의 기록 중 현황 화면에 필요한 필드.
interface PendingRecord {
  pending_id: number
  kind: string
  proposed_by: string
  summary: string
  created_at: string
}

export type AgentPendingAction = PendingRecord & (
  | { status: 'PENDING' | 'CONFIRMED' | 'DISCARDED' }
  | { status: 'FAILED'; result: { error: string | null; message: string | null } }
)

// 금액의 출처 메타데이터는 analysis/contracts.py의 MonthlyPnl에서 가져온다.
interface AgentNumberSource {
  org_name: string
  account_code: string
  year_month: string
  value_type: keyof typeof VALUE_TYPE
  // TBD: 원장·승인 버전·셀 주소·정확한 조회 조건과 원천 이동 경로.
}

// FE 제안. 금액은 DB 조회값을 천원 단위의 정수 문자열로 받아 그대로 표시한다.
export type AgentAnswer = readonly (string | (AgentNumberSource & { amount: string }))[]

// TBD: 세션·권한을 적용할 HTTP 경로, 응답 봉투 및 런타임 검증.
export interface AgentApi {
  listActivity(): Promise<readonly unknown[]> // TBD: A2A 요청·응답·실패 이벤트 구조.
  listPending(): Promise<readonly AgentPendingAction[]>
  confirmPending(id: number, input?: { edited_content?: string }): Promise<AgentPendingAction>
  discardPending(id: number): Promise<AgentPendingAction>
  ask(input: { question: string }): Promise<AgentAnswer> // TBD: 대화 이력 및 글 출처.
}
