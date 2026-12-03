import { useId, useState } from 'react'
import { Link } from 'react-router'
import { Causes } from './Causes'
import { Glossary } from './Glossary'
import { CURRENT, YEAR } from './monthlyData'
import { ALL, scopes } from './monthlyModel'
import { MonthlySummary } from './MonthlySummary'
import { MonthlyTrend } from './MonthlyTrend'
import { OrgImpact } from './OrgImpact'
import { ProfitBridge } from './ProfitBridge'
import './monthly.css'

export function MonthlyReport() {
  const [scope, setScope] = useState(ALL)
  const scopeId = useId()
  return (
    <div className="monthly">
      <div className="monthly-head">
        <span className="chip">합성 데이터 · {YEAR}년 {CURRENT + 1}월 마감</span>
        <label htmlFor={scopeId}>조직</label>
        <select id={scopeId} value={scope} onChange={event => setScope(event.target.value)}>
          {scopes.map(name => <option key={name}>{name}</option>)}
        </select>
        <span className="monthly-unit">단위: 백만원</span>
        <Link to="/agent?view=report" className="btn">리포트 초안 열기</Link>
      </div>
      <MonthlySummary key={`summary-${scope}`} scope={scope} />
      <MonthlyTrend key={`trend-${scope}`} scope={scope} />
      <OrgImpact key={`org-${scope}`} scope={scope} />
      <ProfitBridge />
      <Causes scope={scope} />
      <Glossary />
    </div>
  )
}
