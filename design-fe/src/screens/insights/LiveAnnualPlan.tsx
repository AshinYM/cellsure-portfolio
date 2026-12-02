import { useState } from 'react'
import { useSearchParams } from 'react-router'
import type { AnnualInsightAccount, AnnualInsightsData } from '../../api/annualInsights'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Empty, Field } from '../../components/ui'
import { amountDifference, formatAmount, formatDelta, formatMonthLong, sumAmounts } from '../../domain/format'
import { AnnualForecast, monthInYear, type ForecastData } from './AnnualForecast'
import { Panel } from './ui'

const BASELINE_LABEL = {
  PLAN_INCOMPLETE: '차년도 월별 계획이 아직 모두 제출되지 않았습니다.',
  HISTORY_UNALIGNED: '차년도 1월과 이어지는 직전 12월 확정 실적이 필요합니다.',
  HISTORY_INCOMPLETE: '기준선을 계산하려면 확정 실적이 최소 6개월 연속으로 필요합니다.',
  READY: '통계 기준선과 80% 예측 범위는 계획 검토 참고값입니다.',
}

function summarize(account: AnnualInsightAccount) {
  const gaps = account.history.flatMap(({ plan, actual }) => {
    const gap = amountDifference(actual, plan)
    return gap === null ? [] : [gap]
  })
  const submittedTotal = account.submitted.length === 12 ? sumAmounts(account.submitted.map(({ amount }) => amount)) : null
  const baselineTotal = account.baseline?.months.length === 12 ? sumAmounts(account.baseline.months.map(({ baseline }) => baseline)) : null
  return {
    ...account,
    comparable: gaps.length,
    deviation: BigInt(sumAmounts(gaps.map((value) => value.replace(/^-/, '')))),
    gap: gaps.length ? sumAmounts(gaps) : null,
    futureGap: amountDifference(submittedTotal, baselineTotal),
    submittedTotal,
  }
}

function ReviewList({ accounts, selected, select }: {
  accounts: ReturnType<typeof summarize>[]
  selected: AnnualInsightAccount
  select: (account: AnnualInsightAccount) => void
}) {
  return (
    <Panel title="차년도 계획 검토 우선순위" subtitle="승인된 월별 실적과 계획 차이의 절댓값 합계가 큰 순서입니다." unit>
      <div className="insights-scroll annual-review-scroll" role="region" aria-label="조직·계정별 검토 목록" tabIndex={0}>
        <table className="annual-review-table">
          <thead><tr>
            <th scope="col">조직 · 계정</th>
            <th scope="col">과거 계획 대비</th>
            <th scope="col">차년도 제출 합계</th>
            <th scope="col">과거 비교 월수</th>
            <th scope="col">차년도 제출 월수</th>
            <th scope="col" className="num">차년도 기준선 대비</th>
          </tr></thead>
          <tbody>{accounts.map((account) => (
            <tr key={accountKey(account)} className={accountKey(account) === accountKey(selected) ? 'is-selected' : undefined}>
              <th scope="row">
                <button type="button" className="annual-review-select" aria-pressed={accountKey(account) === accountKey(selected)} onClick={() => select(account)}>
                  {account.org_name} · {account.account_name}
                </button>
              </th>
              <td className="num">{formatDelta(account.gap)}</td>
              <td className="num">{formatAmount(account.submittedTotal)}</td>
              <td>{account.comparable} / 12개월</td>
              <td>{account.submitted.length} / 12개월</td>
              <td className="num">{formatDelta(account.futureGap)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </Panel>
  )
}

function accountKey(account: AnnualInsightAccount) {
  return JSON.stringify([account.org_id, account.account_code])
}

function Advice({ account, analysis }: { account: AnnualInsightAccount; analysis: AnnualInsightsData['analysis'] }) {
  const causes = analysis.recurring_causes.filter((cause) => cause.org_id === account.org_id && cause.account_code === account.account_code)
  return (
    <Panel title="계획 반영 제안" subtitle={`${account.org_name} · ${account.account_name}`}>
      <div className="insights-card-body annual-recommendation">
        {causes.length === 0 && <p>이 조직·계정에 표시할 반복 소명이 없습니다.</p>}
        {causes.map((cause) => {
          const advice = analysis.advice_items.find((item) => item.group_key === cause.group_key)
          const citations = analysis.citations.filter((item) => advice?.citation_ids.includes(item.ref_id))
          return <article key={cause.group_key} className="annual-cause">
            <h3>승인 소명 원문 일치 · {cause.repeat_month_count}개월</h3>
            {cause.cause_summaries[0] && <p>{cause.cause_summaries[0]}</p>}
            {advice && <p>{advice.advice_text}</p>}
            <details className="insights-source">
              <summary>소명 근거 {citations.length}건</summary>
              <ul className="insights-list">{citations.map((item) => <li key={item.ref_id}>{formatMonthLong(item.year_month)} · {item.evidence_quote}</li>)}</ul>
            </details>
          </article>
        })}
        <p className="muted">{analysis.next_year_calendar.summary_note}</p>
      </div>
    </Panel>
  )
}

export function forecastFor(account: AnnualInsightAccount, year: number): ForecastData {
  const submitted = new Map(account.submitted.map(({ month, amount }) => [month, amount]))
  const baseline = new Map(account.baseline?.months.map((month) => [month.year_month, month]))
  return {
    org: account.org_name, account: account.account_name, model: BASELINE_LABEL[account.baseline_status],
    actual: account.history.map(({ month, plan, actual }) => ({ month, value: actual, pastPlan: plan })),
    plan: Array.from({ length: 12 }, (_, index) => {
      const month = monthInYear(year, index)
      const basis = baseline.get(month)
      return { month, value: submitted.get(month) ?? null, baseline: basis?.baseline ?? null, low: basis?.lo80 ?? null, high: basis?.hi80 ?? null }
    }),
  }
}

function LiveReview({ result }: { result: AnnualInsightsData }) {
  const [selected, setSelected] = useState('')
  const accounts = result.accounts.map(summarize).sort((a, b) => a.deviation === b.deviation ? 0 : a.deviation < b.deviation ? 1 : -1)
  const account = accounts.find((item) => accountKey(item) === selected) ?? accounts[0]
  if (!account) return <Empty title="조회 가능한 실적과 제출 계획이 없습니다">이 회차 기준으로 승인된 실적 또는 차년도 계획 제출이 들어오면 표시합니다.</Empty>
  const forecast = forecastFor(account, result.plan_year)
  const hasPending = account.submitted_versions.some(({ status }) => status === 'PENDING_REVIEW')
  return (
    <>
      <ReviewList accounts={accounts} selected={account} select={(item) => setSelected(accountKey(item))} />
      <Advice account={account} analysis={result.analysis} />
      <AnnualForecast key={accountKey(account)} data={forecast} />
      {hasPending && <p className="muted">차년도 계획에는 검토 중인 제출본이 포함되어 있습니다.</p>}
      {account.baseline?.is_synthetic_data && <p className="muted">통계 기준선은 합성 데이터로 검증한 산식에 따른 참고값입니다.</p>}
    </>
  )
}

export function LiveAnnualPlan() {
  const { cycles } = useSession()
  const defaultCycle = useCurrentCycle()
  const [params, setParams] = useSearchParams()
  const cycle = cycles.find((item) => item.collection_cycle_id === params.get('cycle_id')) ?? defaultCycle
  const cycleId = cycle?.collection_cycle_id
  const state = useAsync(
    () => cycle ? api.annualInsights(cycle.collection_cycle_id) : Promise.resolve(null),
    [cycle?.collection_cycle_id],
  )
  if (!cycle) return <Empty title="조회할 회차가 없습니다" />
  return (
    <>
      <div className="insights-view-head annual-current">
        <Field label="실적 종료 회차">
          {(props) => <select {...props} value={cycleId} onChange={(event) => setParams((previous) => {
            const next = new URLSearchParams(previous)
            next.set('cycle_id', event.target.value)
            return next
          })}>
            {cycles.map((item) => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
          </select>}
        </Field>
      </div>
      <Async state={state}>{(data) => data && <LiveReview key={cycleId} result={data} />}</Async>
    </>
  )
}
