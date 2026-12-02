/** FR-M6-14 소명 검증(R') 응답. 분석 서비스 ExplanationAuditReport를 BE가 그대로 넘긴다. 금액은 천원 정수다. */
export type ApprovalStatus = 'APPROVED' | 'UNAPPROVED' | 'REJECTED'
export type ReconciliationStatus = 'MATCHED' | 'UNDER_EXPLAINED' | 'OVER_EXPLAINED' | 'NO_AMOUNT_MENTIONED' | 'SIGN_MISMATCH'

export interface MentionedAmountItem {
  raw_text: string
  is_duplicate_or_subtotal: boolean
  normalized_krw_thousand: number | null
}

export interface ExplanationAuditReport {
  doc_id: string
  org_id: string
  org_name: string
  account_code: string
  account_name: string | null
  sheet_type: 'REVENUE' | 'OPEX'
  year_month: string
  approval_status: ApprovalStatus
  mentioned_items: MentionedAmountItem[]
  reconciliation: {
    target_gap: number
    explained_sum: number
    unexplained_gap: number
    /** 소명 합계 ÷ 원장 갭(십진 문자열). 갭이 0이면 null */
    coverage_rate: string | null
    status: ReconciliationStatus
  }
  audit: { claimed_nature: string }
  detected_defects: string[]
  followup_questions: string[]
}

export interface ExplanationAuditData {
  year_month: string
  total_count: number
  included_statuses: ApprovalStatus[]
  excluded_counts: Record<string, number>
  items: { source_text: string; report: ExplanationAuditReport }[]
}
