import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import type { MonthlyCausesData } from '../../api/monthlyCauses'
import type { ConsolidatedAggregate } from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Empty, Field } from '../../components/ui'
import { formatMonthLong } from '../../domain/format'
import { Causes } from './Causes'
import { ALL, signed, tone } from './monthlyModel'
import { byImpact, causeSource, causeSummaryLines, cellLabel, coverageText, deferredCauses, fromThousand, liveFilters, monthTitle, trendSource } from './monthlyCauseSource'
import { MonthlySummary } from './MonthlySummary'
import { MonthlyTrend } from './MonthlyTrend'
import { ImpactBar, Panel, Unit } from './ui'

function OrgOverview({ data }: { data: MonthlyCausesData }) {
  const ranked = byImpact(data.orgs)
  const maximum = fromThousand(Math.abs(ranked[0]?.profit_impact ?? 0))
  return (
    <section className="insights-card monthly-impact-overview" aria-labelledby="monthly-impact-heading">
      <header className="insights-card-head">
        <div>
          <h2 id="monthly-impact-heading">조직별 영업이익 영향</h2>
          <p>{monthTitle(data.year_month)} 계획 대비 · 월간 원인 분석 기준</p>
          <p>미승인 최신 제출본 갭 포함 가능 · {coverageText(data)}</p>
        </div>
        <Unit />
      </header>
      <div className="insights-card-body">
        <div className="monthly-impact-directions" aria-hidden="true"><span>이익 감소</span><span>이익 증가</span></div>
        <ul className="monthly-impact-list">
          {ranked.map(org => {
            const impact = fromThousand(org.profit_impact)
            return (
              <li key={org.id}>
                <div><span>{org.name}</span><strong className={tone(impact < 0)}>{signed(impact)}</strong></div>
                <ImpactBar impact={impact} maximum={maximum} />
              </li>
            )
          })}
        </ul>
        <nav className="monthly-impact-links" aria-label="영업이익 영향 상세">
          <a href="#monthly-cause-map">원인 경로 보기</a>
        </nav>
      </div>
    </section>
  )
}

function Deferred({ data }: { data: MonthlyCausesData }) {
  const deferred = deferredCauses(data)
  if (!deferred.length) return null
  const total = fromThousand(deferred.reduce((sum, cause) => sum + cause.profit_impact, 0))
  return (
    <Panel title="시점차 이연 원인" subtitle={<>다음 달 이후 되돌아올 수 있는 차이입니다. 합계 <strong className={tone(total < 0)}>{signed(total)}</strong></>} unit>
      <div className="insights-card-body">
        <ul className="monthly-cause-list">
          {deferred.map(cause => (
            <li key={cause.cause_id}>
              <span><b>{cause.name}</b>{' '}<span className="monthly-muted">{cause.links.map(cellLabel).join(', ')}</span></span>
              <b className={tone(cause.profit_impact < 0)}>{signed(fromThousand(cause.profit_impact))}</b>
            </li>
          ))}
        </ul>
      </div>
    </Panel>
  )
}

function Unexplained({ data }: { data: MonthlyCausesData }) {
  if (!data.unexplained.length) return null
  return (
    <Panel title="소명 없는 칸" subtitle="계획과 차이가 있지만 연결된 소명이 없는 조직·계정입니다." unit>
      <div className="insights-card-body">
        <ul className="monthly-cause-list">
          {data.unexplained.map(cell => (
            <li key={`${cell.org_id}|${cell.account_code}`}>
              <span>{cellLabel(cell)}</span>
              <b className={tone(cell.profit_impact < 0)}>{signed(fromThousand(cell.profit_impact))}</b>
            </li>
          ))}
        </ul>
      </div>
    </Panel>
  )
}

function ApprovedReport({ aggregate, yearMonth, data }: { aggregate: ConsolidatedAggregate; yearMonth: string; data?: MonthlyCausesData | null }) {
  const source = trendSource(aggregate, yearMonth)
  return (
    <>
      <MonthlySummary scope={ALL} source={source} notes={data ? causeSummaryLines(data) : []} />
      <div className="monthly-overview"><MonthlyTrend scope={ALL} source={source} /></div>
    </>
  )
}

function CauseReport({ data }: { data: MonthlyCausesData }) {
  return (
    <>
      <OrgOverview data={data} />
      <div id="monthly-cause-map" className="monthly-anchor" tabIndex={-1}>
        <Causes scope={ALL} source={causeSource(data)} filters={liveFilters(data)} />
      </div>
      <Deferred data={data} />
      <Unexplained data={data} />
    </>
  )
}

/** 실제 회차의 승인 집계(API-AG-09)와 월간 원인(API-GP-09)을 독립적으로 표시한다. */
export function MonthlyLive({ actions }: { actions: ReactNode }) {
  const { cycles } = useSession()
  const defaultCycle = useCurrentCycle()
  const [params, setParams] = useSearchParams()
  const cycle = cycles.find(item => item.collection_cycle_id === params.get('cycle_id')) ?? defaultCycle
  const cycleId = cycle?.collection_cycle_id
  const state = useAsync(() => cycleId ? api.monthlyCauses(cycleId) : Promise.resolve(null), [cycleId])
  const totals = useAsync(() => cycleId ? api.consolidated(cycleId) : Promise.resolve(null), [cycleId])
  const yearMonth = state.data?.year_month ?? cycle?.collection_cycle_collection_month.slice(0, 7)
  const choose = (value: string) => setParams(previous => {
    const next = new URLSearchParams(previous)
    next.set('cycle_id', value)
    return next
  })
  return (
    <>
      <div className="monthly-head">
        <div className="monthly-context">
          {yearMonth && <strong>{monthTitle(yearMonth)}{state.data || cycle?.collection_cycle_status === 'CLOSED' ? ' 마감' : ''}</strong>}
          <span className="chip">원장 데이터</span>
        </div>
        <div className="monthly-actions">
          {cycle && <Field label="분석 회차">
            {props => <select {...props} value={cycleId} onChange={event => choose(event.target.value)}>
              {cycles.map(item => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
            </select>}
          </Field>}
          {actions}
        </div>
      </div>
      {cycle && yearMonth ? <>
        <Async state={totals}>{aggregate => aggregate && <ApprovedReport key={`${cycleId}:${yearMonth}`} aggregate={aggregate} yearMonth={yearMonth} data={state.data} />}</Async>
        <Async state={state}>{data => data && <CauseReport key={cycleId} data={data} />}</Async>
      </> : <Empty title="조회할 회차가 없습니다" />}
    </>
  )
}
