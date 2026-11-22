import type { AggregateView } from '../api/endpoints'
import type { AggregateValue } from '../api/schema'
import { VALUE_TYPE } from '../domain/codes'
import { formatMonth } from '../domain/format'

/**
 * 집계 값에서 고를 수 있는 계정. 성격이 다른 계정(매출·비용)을 한 숫자로 더한 값은 뜻이 없어
 * 화면에서는 계정을 하나 골라 본다(집계 계정·손익 산식 TBD D-19).
 */
export function accountsOf(values: AggregateValue[]): string[] {
  return [...new Set(values.map((v) => v.account_key).filter((key): key is string => key != null))].sort()
}

/** 처음 보일 계정: 가장 많은 조직이 쓰는 계정. 조직별 값이 없으면 첫 계정이다. */
export function defaultAccount(aggregate: AggregateView): string {
  const accounts = accountsOf(aggregate.values)
  const ledgerCount = (account: string) => new Set(aggregate.organization_values?.filter((v) => v.account_key === account).map((v) => v.ledger_id)).size
  return accounts.reduce((best, account) => (ledgerCount(account) > ledgerCount(best) ? account : best), accounts[0] ?? '')
}

export function monthsOf(values: Array<{ period_month: string }>): string[] {
  return [...new Set(values.map((v) => v.period_month))].sort()
}

/** 값 유형이 없는 이전 응답의 계정 금액은 추정이다. */
export function pick<T extends { period_month: string; account_key: string | null; value_type?: string | null }>(
  values: T[], account: string, month: string, type: string = VALUE_TYPE.ESTIMATE,
): T | undefined {
  return values.find((v) => formatMonth(v.period_month) === formatMonth(month) && (v.account_key ?? '') === account
    && (v.value_type === type || (v.value_type === undefined && type === VALUE_TYPE.ESTIMATE)))
}

export function adjustmentOf(values: AggregateValue[], month: string) {
  return values.find((value) => value.account_key == null && formatMonth(value.period_month) === formatMonth(month))?.adjustment_amount
}

export function AccountSelect({ accounts, value, onChange }: { accounts: string[]; value: string; onChange: (account: string) => void }) {
  return (
    <label>계정
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {accounts.map((account) => <option key={account}>{account}</option>)}
      </select>
    </label>
  )
}
