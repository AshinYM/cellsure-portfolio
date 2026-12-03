// 전송 코드는 아직 확정 전이다(TBD D-04·D-05·D-17·D-20). ERD 설계 코드를 쓰고, 바뀌면 이 파일만 고친다.

export const WORKFLOW = { PENDING: 'PENDING_REVIEW', APPROVED: 'APPROVED', REJECTED: 'REJECTED', SUPERSEDED: 'SUPERSEDED' } as const
/** CELL-133: 서버 역할 코드. NONE은 로그인만 하고 역할을 받지 못한 계정이다. */
export const ROLE = { ORG: 'ORG_MEMBER', PLANNING: 'PLANNER', NONE: 'UNASSIGNED' } as const
export const GAP_KIND = { PLAN: 'PLAN_VS_CURRENT', ESTIMATE: 'PREVIOUS_VS_CURRENT' } as const
export const REASON_KIND = { ORIGINAL: 'ORIGINAL', PLANNING: 'PLANNING' } as const
export const REVIEW_ACTION = { SUBMIT: 'SUBMIT', APPROVE: 'APPROVE', REJECT: 'REJECT', REVOKE: 'REVOKE', SUPERSEDE: 'SUPERSEDE' } as const
export const RECOGNITION = { RECOGNIZED: 'RECOGNIZED', NEEDS_REVIEW: 'NEEDS_REVIEW' } as const
export const VALUE_TYPE = { PLAN: 'PLAN', ACTUAL: 'ACTUAL', ESTIMATE: 'ESTIMATE' } as const
export const WORKFLOW_SCOPE = { FULL: 'FULL_REVIEW', PARSE_ONLY: 'PARSE_ONLY' } as const
export const CYCLE_STATUS = { OPEN: 'OPEN', CLOSED: 'CLOSED' } as const
export const RESPONSIBILITY = { PRIMARY: 'PRIMARY', BACKUP: 'BACKUP' } as const
/** BE NotificationKind. 반려 알림은 REJECTED, Agent 제안은 AGENT_PROPOSAL이다. */
export const NOTIFICATION_KIND = { PING: 'PING', REMINDER: 'REMINDER', REJECTED: 'REJECTED', AGENT_PROPOSAL: 'AGENT_PROPOSAL' } as const

export type StatusTone = 'approved' | 'pending' | 'rejected' | 'muted'

const WORKFLOW_VIEW: Record<string, { label: string; tone: StatusTone }> = {
  [WORKFLOW.PENDING]: { label: '검토 대기', tone: 'pending' },
  [WORKFLOW.APPROVED]: { label: '승인', tone: 'approved' },
  [WORKFLOW.REJECTED]: { label: '반려', tone: 'rejected' },
  [WORKFLOW.SUPERSEDED]: { label: '대체됨', tone: 'muted' },
}

/** 업무 상태 표시. 파일이 없는 대상은 "미제출", 검토 흐름이 없는 양식(첨부2·3)은 "인식만"으로 적는다. */
export function workflowView(status: string | null | undefined, hasVersion = true): { label: string; tone: StatusTone } {
  if (!hasVersion) return { label: '미제출', tone: 'muted' }
  if (status == null) return { label: '인식만', tone: 'muted' }
  return WORKFLOW_VIEW[status] ?? { label: status, tone: 'muted' }
}

const LABELS: Record<string, string> = {
  // 단위 코드(BE 정규 단위). 화면에는 한글 단위로 적는다.
  KRW_THOUSAND: '천원',
  [ROLE.ORG]: '조직 담당자',
  [ROLE.PLANNING]: '경영기획',
  [ROLE.NONE]: '역할 미지정',
  [VALUE_TYPE.PLAN]: '계획',
  [VALUE_TYPE.ACTUAL]: '실적',
  [VALUE_TYPE.ESTIMATE]: '추정',
  [RESPONSIBILITY.PRIMARY]: '책임 정',
  [RESPONSIBILITY.BACKUP]: '책임 부',
  [REVIEW_ACTION.SUBMIT]: '검토 요청',
  [REVIEW_ACTION.APPROVE]: '승인',
  [REVIEW_ACTION.REJECT]: '반려',
  [REVIEW_ACTION.REVOKE]: '승인 철회',
  [REVIEW_ACTION.SUPERSEDE]: '대체됨',
  PING: 'Ping',
  REMINDER: '리마인드',
  [NOTIFICATION_KIND.REJECTED]: '반려 알림',
  [NOTIFICATION_KIND.AGENT_PROPOSAL]: 'Agent 제안',
  SENT: '발송',
  FAILED: '발송 실패',
  PENDING: '발송 예정',
  SENDING: '발송 중',
  // BE ParseWarningCode 16종(parse_issue_issue_type). 화면에는 어디가 문제인지 분류만 적고 문구는 detail.message에 맡긴다.
  SHEET_MISSING: '파일',
  HEADER_UNREADABLE: '칸',
  OUTSIDE_INPUT_CELL: '칸',
  CODE_NOT_FOUND: '값',
  CODE_LEVEL_MISMATCH: '값',
  CODE_TYPO: '값',
  VALUE_NOT_NUMERIC: '값',
  VALUE_UNDECIDED: '값',
  SUM_MISMATCH: '값',
  LOOKUP_PARTIAL_NA: '값',
  BOUNDARY_MISMATCH: '기준 월',
  BOUNDARY_UNKNOWN: '기준 월',
  ORGANIZATION_NOT_FOUND: '조직',
  DUPLICATE_ROW_KEY: '줄',
  CONFIRMED_VALUE_CHANGED: '변동',
  SCALE_OUTLIER: '값',
  read_accuracy: '판독 정확도',
  negative_conversion_accuracy: '음수 변환 정확도',
  blank_to_zero_accuracy: '공란 변환 정확도',
  unit_conversion_accuracy: '단위 변환 정확도',
  recognition_rate: '인식률',
  cell_read_accuracy: '칸 단위 판독 정확도',
  unit_sign_accuracy: '단위·음수 변환 정확도',
  gap_recall: '심은 갭 재현율',
}

/** 코드의 화면 표기. 모르는 코드는 숨기지 않고 그대로 보인다. */
export function label(code: string | null | undefined): string {
  if (code == null) return '—'
  return LABELS[code] ?? code
}

/** 확인 필요 칸의 유형 표기. 서버의 유형 목록은 확정이 아니어서(CELL-90), 모르는 값은 코드 대신 "확인 필요"로 적고 문구는 detail.message에 맡긴다. */
export function issueKindLabel(issueType: string): string {
  return LABELS[issueType] ?? '확인 필요'
}
