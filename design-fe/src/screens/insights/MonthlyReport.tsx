import { useId, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Causes } from './Causes'
import { CURRENT, YEAR } from './monthlyData'
import { MonthlyLive } from './MonthlyLive'
import { ALL, scopeLabel, scopes } from './monthlyModel'
import { MonthlySummary } from './MonthlySummary'
import { MonthlyTrend } from './MonthlyTrend'
import { ImpactOverview, OrgImpact } from './OrgImpact'
import { ProfitBridge } from './ProfitBridge'
import './monthly.css'

/** 12/2 시안의 합성 스냅샷(monthlyData). 실데이터와 섞지 않고 ?sample=1에서만 보인다. */
function SampleReport({ actions }: { actions: ReactNode }) {
  const [picked, setScope] = useState(ALL)
  const scope = scopes.includes(picked) ? picked : ALL
  const scopeId = useId()
  return (
    <>
      <div className="monthly-head">
        <div className="monthly-context">
          <strong>{YEAR}년 {CURRENT + 1}월 마감</strong>
          <span className="chip">합성 데이터</span>
        </div>
        <div className="monthly-actions">
          <label htmlFor={scopeId}>조직</label>
          <select id={scopeId} value={scope} onChange={event => setScope(event.target.value)}>
            {scopes.map(id => <option key={id} value={id}>{scopeLabel(id)}</option>)}
          </select>
          <Link to="/agent?view=report" className="btn">리포트 초안 열기</Link>
          {actions}
        </div>
      </div>
      <MonthlySummary key={`summary-${scope}`} scope={scope} />
      <div className="monthly-overview">
        <MonthlyTrend key={`trend-${scope}`} scope={scope} />
        <ImpactOverview scope={scope} />
      </div>
      <div id="monthly-impact-detail" className="monthly-anchor" tabIndex={-1}>
        <OrgImpact key={`org-${scope}`} scope={scope} />
      </div>
      <div id="monthly-cause-map" className="monthly-anchor" tabIndex={-1}>
        <Causes key={scope} scope={scope} />
      </div>
      {scope === ALL && <ProfitBridge />}
    </>
  )
}

export function MonthlyReport() {
  const [params, setParams] = useSearchParams()
  const sample = params.get('sample') === '1'
  const toggle = () => setParams(previous => {
    const next = new URLSearchParams(previous)
    if (sample) next.delete('sample')
    else next.set('sample', '1')
    return next
  })
  const actions = <button type="button" className="btn" onClick={toggle}>{sample ? '원장 데이터 보기' : '합성 예시 보기'}</button>
  return (
    <div className="monthly">
      {sample ? <SampleReport actions={actions} /> : <MonthlyLive actions={actions} />}
    </div>
  )
}
