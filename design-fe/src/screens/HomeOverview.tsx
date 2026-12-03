import type { Aggregate } from '../api/schema'
import { useSession } from '../app/session'
import { Stat, Stats, MonthlyAmountChart, WaterfallChart } from '../components/viz'
import { amountDifference, formatAmount, formatDelta, formatMonth } from '../domain/format'
import { cumulativeAmounts, monthlyAmounts, waterfall, type MonthlyAmount } from '../domain/homeOverview'

function OverviewStats({ months, month }: { months: MonthlyAmount[]; month: string }) {
  const current = months.find((entry) => entry.month === month)
  const plan = current?.plan ?? null
  const estimate = current?.estimate ?? null
  const difference = amountDifference(estimate, plan)
  const totals = cumulativeAmounts(months, month)
  const monthNumber = Number(month.slice(5))
  const coverage = (count: number) => `1월~${monthNumber}월 · 조회 ${count}/${monthNumber}개월`
  return <Stats>
    <Stat icon="baseline" label="승인 추정" value={formatAmount(estimate)} unit={estimate == null ? undefined : '천원'} note={`${monthNumber}월 기준`} tone="brand" />
    <Stat icon="gap" label="계획 대비 차이" value={formatDelta(difference)} unit={difference == null ? undefined : '천원'}
      note={plan == null ? '계획 금액 없음' : `계획 ${formatAmount(plan)}천원`} tone={difference != null && difference !== '0' ? 'gap' : undefined} />
    <Stat icon="scenarios" label="누적 계획" value={formatAmount(totals.plan.amount)} unit={totals.plan.amount == null ? undefined : '천원'} note={coverage(totals.plan.count)} />
    <Stat icon="aggregates" label="누적 승인 추정" value={formatAmount(totals.estimate.amount)} unit={totals.estimate.amount == null ? undefined : '천원'} note={coverage(totals.estimate.count)} />
  </Stats>
}

export function HomeOverview({ aggregate, account, month }: { aggregate: Aggregate; account: string; month: string }) {
  const { orgName } = useSession()
  const { values, used_versions, organization_values } = aggregate
  if (!account) return <p className="home-section amount-note">조회된 계정별 승인 금액이 없습니다.</p>

  const basis = formatMonth(month)
  const amounts = monthlyAmounts(values, account, basis)
  const organizations = new Map(used_versions.map(({ ledger }) => [ledger.ledger_id, ledger.organization_id]))
  const bridge = waterfall(values, organization_values, organizations, account, basis)
  const start = bridge?.basis === 'plan' ? '계획 합계' : '직전월 승인 추정'
  const bridgeTitle = bridge ? `${start} → 기준월 승인 추정` : '조직별 증감'
  const seriesTitle = '월별 계획과 승인 추정'
  return <>
    <OverviewStats months={amounts} month={basis} />
    <div className="home-charts">
      <section className="home-section" aria-label={bridgeTitle}>
        <header className="home-section-head"><div><h2>{bridgeTitle}</h2><p>조직별 증감 · 천원</p></div></header>
        {bridge ? <WaterfallChart steps={bridge.steps} label={`${account} ${basis} ${bridgeTitle}`} labels={bridge.steps.map(({ organizationId }, index) =>
          organizationId ? orgName(organizationId) : index === 0 ? start : '승인 추정 합계')} />
          : <p className="amount-note">조직별로 비교할 수 있는 승인 금액이 없습니다.</p>}
      </section>
      <section className="home-section" aria-label={seriesTitle}>
        <header className="home-section-head"><div><h2>{seriesTitle}</h2><p>{basis.slice(0, 4)}년 · 기준월 {Number(basis.slice(5))}월</p></div></header>
        {amounts.some(({ plan, estimate }) => plan != null || estimate != null)
          ? <MonthlyAmountChart months={amounts} current={basis} label={`${account} ${seriesTitle}`} />
          : <p className="amount-note">선택한 계정의 월별 계획과 승인 추정이 없습니다.</p>}
      </section>
    </div>
  </>
}
