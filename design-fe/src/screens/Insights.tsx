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
          {/* 월간 리포트와 소명 검증은 머리줄을 직접 그린다. */}
          {isAnnual && (
            <div className="insights-view-head">
              <Link to="/agent?view=report&kind=annual" className="btn">연간 리포트 초안 열기</Link>
            </div>
          )}
          <Content />
        </section>
      </div>
    </Page>
  )
}
