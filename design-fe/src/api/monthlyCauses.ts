/** API-GP-09 전사 월간 원인(FR-M6). 분석 서비스 응답을 BE가 그대로 넘긴다. 금액은 천원 정수다. */
export type CauseScope = 'ENTERPRISE_COMMON' | 'LOCAL_ISSUE'
/** 분석 쪽에서 4개로 고정한 성격 값 */
export type ImpactNature = '구조적_경상' | '시점차_이연' | '일회성' | '판단불가'
export type SheetType = 'REVENUE' | 'OPEX'

export interface MonthlyCauseCell {
  org_id: string
  org_name: string
  account_code: string
  account_name: string | null
  sheet_type: SheetType
  profit_impact: number
}

export interface MonthlyCauseLink extends MonthlyCauseCell {
  plan_change: number
  cell_base_amount: number
  cell_curr_amount: number
  doc_ids: string[]
}

export interface MonthlyCause {
  cause_id: string
  name: string
  profit_impact: number
  scope: CauseScope
  summary: string
  primary_tag: string
  impact_nature: ImpactNature
  evidence_doc_ids: string[]
  links: MonthlyCauseLink[]
}

export interface MonthlyCausesData {
  year_month: string
  operating_profit: { base_amount: number; curr_amount: number; profit_impact: number }
  causes: MonthlyCause[]
  unexplained: MonthlyCauseCell[]
  orgs: { id: string; name: string; profit_impact: number }[]
  accounts: { id: string; name: string; profit_impact: number }[]
  input_coverage: { approved_cells: number; gap_only_cells: number; overridden_cells: number; excluded_counts: Record<string, number> }
}
