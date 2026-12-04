import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Empty, Field } from '../../components/ui'
import { formatMonthLong } from '../../domain/format'
import { AnnualReview } from './AnnualReview'
import { fromInsights } from './annualModel'
import './annual.css'

export function AnnualPlan() {
  const { cycles } = useSession()
  const defaultCycle = useCurrentCycle()
  const [params, setParams] = useSearchParams()
  const cycle = cycles.find(item => item.collection_cycle_id === params.get('cycle_id')) ?? defaultCycle
  const cycleId = cycle?.collection_cycle_id
  const state = useAsync(() => cycleId ? api.annualInsights(cycleId) : Promise.resolve(null), [cycleId])
  const items = useMemo(() => state.data ? fromInsights(state.data) : [], [state.data])
  const planYear = state.data?.plan_year
  const choose = (value: string) => setParams(previous => {
    const next = new URLSearchParams(previous)
    next.set('cycle_id', value)
    return next
  })

  return (
    <div className="annual">
      <div className="insights-view-head annual-toolbar">
        <div className="annual-context">
          {cycle && (
            <Field label="실적 기준월">
              {props => <select {...props} value={cycleId} onChange={event => choose(event.target.value)}>
                {cycles.map(item => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
              </select>}
            </Field>
          )}
          {planYear && <div className="annual-context-value"><span>대상 계획연도</span><strong>{planYear}년</strong></div>}
        </div>
        <div className="annual-head-tools">
          <Link to="/agent?view=report&kind=annual" className="btn">리포트 초안 열기</Link>
        </div>
      </div>
      {cycle ? (
        <Async state={state}>{data => data && <AnnualReview key={cycleId} items={items} />}</Async>
      ) : <Empty title="조회할 회차가 없습니다" />}
    </div>
  )
}
