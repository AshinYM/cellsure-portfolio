import { Link, useSearchParams } from 'react-router'
import { Page } from '../components/ui'
import { ChatPanel } from './agent/ChatPanel'
import { AnnualPlan } from './insights/AnnualPlan'
import { ExplanationAudit } from './insights/ExplanationAudit'
import { MonthlyReport } from './insights/MonthlyReport'
import './insights/insights.css'

const views = [
  { id: 'monthly', label: '전사 월간 리포트', Content: MonthlyReport },
  { id: 'audit', label: '소명 검증', Content: ExplanationAudit },
  { id: 'qna', label: '분석 대화', Content: ChatPanel },
  { id: 'annual', label: '차년도 계획 제안', Content: AnnualPlan },
] as const

export function Insights() {
  const [params] = useSearchParams()
  const current = views.find(({ id }) => id === params.get('view')) ?? views[0]
  const { Content } = current
  const isAnnual = current.id === 'annual'
  return (
    <Page title="인사이트">
      <div className="insights">
        <nav className="insights-nav" aria-label="인사이트 메뉴">
          {views.map(({ id, label }) => (
            <Link key={id} to={id === 'monthly' ? '/insights' : `/insights?view=${id}`} aria-current={id === current.id ? 'page' : undefined}>{label}</Link>
          ))}
        </nav>
        <section aria-label={current.label} className="insights-view">
          {current.id !== 'qna' && (
            <div className="insights-view-head">
              {!isAnnual && <span className="chip">합성 데이터 · 2026년 10월</span>}
              {isAnnual && <Link to="/agent?view=report&kind=annual" className="btn">연간 리포트 초안 열기</Link>}
              {current.id === 'monthly' && <Link to="/agent?view=report" className="btn">리포트 초안 열기</Link>}
              {current.id === 'audit' && <Link to="/gap-analysis" className="btn">현재 회차 갭 분석</Link>}
            </div>
          )}
          <Content />
        </section>
      </div>
    </Page>
  )
}
