import type { Aggregate } from '../api/schema'
import { useSession } from '../app/session'
import { Stat, Stats, MonthlyAmountChart, WaterfallChart } from '../components/viz'
import { WORKFLOW } from '../domain/codes'
import { amountDifference, formatAmount, formatDelta, formatMonth } from '../domain/format'
import { approvedMonthlyAmount, cumulativeAmounts, waterfall, type MonthlyAmount } from '../domain/homeOverview'
import type { Row } from '../domain/submissions'

export function approvalCoverage(rows: Row[] | undefined, organizationId: string, usedVersions: Aggregate['used_versions'] | undefined) {
  const organizations = new Map<string, boolean>()
  const reflected = new Set(usedVersions?.filter(({ version }) => version != null).map(({ ledger }) => ledger.ledger_id))
  let allReflected = true
  for (const row of rows ?? []) {
    const id = row.submission.ledger.organization_id
    if (organizationId && id !== organizationId) continue
    const approved = row.latest?.document_version_workflow_status === WORKFLOW.APPROVED
    if (!approved && !reflected.has(row.submission.ledger.ledger_id)) allReflected = false
    organizations.set(id, (organizations.get(id) ?? true) && approved)
  }
  if (organizations.size === 0) return undefined
  const approved = [...organizations.values()].filter(Boolean).length
  const count = `이번 회차 승인 ${approved}/${organizations.size}`
  const source = allReflected ? '나머지는 직전 승인값' : '직전 승인본이 있는 조직은 해당 값 반영'
  return approved === organizations.size ? count : `${count} · ${source}`
}

type Coverage = ReturnType<typeof approvalCoverage>

export function OverviewStats({ months, month, coverage }: { months: MonthlyAmount[]; month: string; coverage?: Coverage }) {
  const current = months.find((entry) => entry.month === month)
  const plan = current?.plan ?? null
  const amount = approvedMonthlyAmount(current?.actual ?? null, current?.estimate ?? null)
  const difference = amountDifference(amount, plan)
  const totals = cumulativeAmounts(months, month)
  const monthNumber = Number(month.slice(5))
  const range = (count: number) => `1월~${monthNumber}월 · 조회 ${count}/${monthNumber}개월`
  const basis = [`${monthNumber}월 기준`, coverage].filter(Boolean).join(' · ')
  return <Stats>
    <Stat label="승인 금액 (실적 + 추정)" value={formatAmount(amount)} note={basis} tone="brand" />
    <Stat label="계획 대비 차이" value={formatDelta(difference)}
      note={plan == null ? '계획 금액 없음' : `계획 ${formatAmount(plan)}`} tone={difference != null && difference !== '0' ? 'gap' : undefined} />
    <Stat label="누적 계획" value={formatAmount(totals.plan.amount)} note={range(totals.plan.count)} />
    <Stat label="누적 실적·승인 추정" value={formatAmount(totals.outlook.amount)} note={range(totals.outlook.count)} />
  </Stats>
}

export function OrganizationBridge({ aggregate, account, month }: { aggregate: Aggregate; account: string; month: string }) {
  const { orgName } = useSession()
  const { values, used_versions, organization_values } = aggregate
  const basis = formatMonth(month)
  const organizations = new Map(used_versions.map(({ ledger }) => [ledger.ledger_id, ledger.organization_id]))
  const bridge = waterfall(values, organization_values, organizations, account, basis)
  const start = bridge?.basis === 'plan' ? '계획 합계' : '직전월 승인 금액'
  const title = bridge ? `${start} → 기준월 승인 금액` : '조직별 증감'
  return <section className="home-section" aria-label={title}>
    <header className="home-section-head"><div><h2>{title}</h2><p>조직별 증감 · 천원</p></div></header>
    {bridge ? <WaterfallChart compact steps={bridge.steps} label={`${account} ${basis} ${title}`} labels={bridge.steps.map(({ organizationId }, index) =>
      organizationId ? orgName(organizationId) : index === 0 ? start : '승인 금액 합계')} />
      : <p className="amount-note">조직별로 비교할 수 있는 승인 금액이 없습니다.</p>}
  </section>
}

const SERIES_TITLE = '월별 계획·실적·승인 추정'

export function MonthlyOverview({ amounts, account, month, cycleMonth, coverage }: {
  amounts: MonthlyAmount[]; account: string; month: string; cycleMonth: string; coverage?: Coverage
}) {
  const basis = formatMonth(month)
  return <section className="home-section" aria-label={SERIES_TITLE}>
    <header className="home-section-head"><div><h2>{SERIES_TITLE}</h2><p>{basis.slice(0, 4)}년 · 기준월 {Number(basis.slice(5))}월</p>{coverage && <p>{Number(cycleMonth.slice(5))}월 · {coverage}</p>}</div></header>
    {amounts.some(({ plan, actual, estimate }) => plan != null || actual != null || estimate != null)
      ? <MonthlyAmountChart months={amounts} current={basis} label={`${account} ${SERIES_TITLE}`} />
      : <p className="amount-note">선택한 계정의 월별 금액이 없습니다.</p>}
  </section>
}
