/** FR-E4-01 연간 조회. 금액은 천원 단위 십진 문자열이며 null은 원장 미집계다. */
export interface AnnualHistoryMonth {
  month: string
  plan: string | null
  actual: string | null
}

export interface AnnualBaselineMonth {
  year_month: string
  baseline: string
  lo80: string
  hi80: string
}

export interface AnnualInsightAccount {
  org_id: string
  org_name: string
  account_code: string
  account_name: string
  history: AnnualHistoryMonth[]
  submitted: { month: string; amount: string }[]
  submitted_versions: { id: string; status: 'APPROVED' | 'PENDING_REVIEW' }[]
  baseline: { model_type: string; months: AnnualBaselineMonth[]; synthetic_notice: string; is_synthetic_data: boolean } | null
  baseline_status: 'READY' | 'PLAN_INCOMPLETE' | 'HISTORY_UNALIGNED' | 'HISTORY_INCOMPLETE'
}

export interface AnnualInsightsData {
  start_month: string
  end_month: string
  plan_year: number
  accounts: AnnualInsightAccount[]
  analysis: {
    recurring_causes: {
      group_key: string
      org_id: string
      account_code: string
      repeat_month_count: number
      cause_summaries: string[]
    }[]
    advice_items: { group_key: string; advice_text: string; citation_ids: string[] }[]
    citations: { ref_id: string; doc_id: string; year_month: string; evidence_quote: string }[]
    next_year_calendar: { summary_note: string }
  }
}
