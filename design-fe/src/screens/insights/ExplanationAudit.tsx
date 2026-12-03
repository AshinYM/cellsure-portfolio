import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import type { ExplanationAuditData } from '../../api/explanationAudits'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Empty, Field } from '../../components/ui'
import { formatMonthLong } from '../../domain/format'
import { AuditDetail } from './AuditDetail'
import { AuditQueue, inFilter, type QueueFilter } from './AuditQueue'
import { demoRows, fromReport, ordered, type AuditRow } from './auditModel'
import './audit.css'

const EXCLUDED_REASON: Record<string, string> = {
  DUPLICATE_ACCOUNT_GAP: '같은 칸 중복',
  REASON_WITHOUT_GAP: '갭 없는 소명',
}

function AuditView({ rows, organizations = new Map(), cycleControl, excluded }: {
  rows: readonly AuditRow[]
  organizations?: ReadonlyMap<string, string>
  cycleControl?: ReactNode
  excluded?: ReactNode
}) {
  const [organizationId, setOrganizationId] = useState('')
  const [filter, setFilter] = useState<QueueFilter>('need')
  const [picked, setPicked] = useState<string>()
  const orgs = new Map(organizations)
  rows.forEach(row => orgs.set(row.orgId, row.org))
  const options = [...orgs].sort(([, a], [, b]) => a.localeCompare(b, 'ko-KR'))
  const scoped = organizationId ? rows.filter(row => row.orgId === organizationId) : rows
  const shown = scoped.filter(row => inFilter(row, filter))
  const selected = shown.find(({ id }) => id === picked) ?? shown[0]
  return (
    <>
      <div className="audit-filters">
        {cycleControl}
        {options.length > 0 && (
          <Field label="조직">
            {props => <select {...props} value={organizationId} onChange={event => setOrganizationId(event.target.value)}>
              <option value="">전체 조직</option>
              {options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>}
          </Field>
        )}
      </div>
      {rows.length === 0 ? (
        <Empty title="검증할 소명이 없습니다">이 회차에 제출된 소명이 들어오면 원장 갭과 대조해 보여 줍니다.</Empty>
      ) : (
        <div className="audit-workspace">
          <AuditQueue key={organizationId} rows={scoped} filter={filter} selected={selected?.id} onFilter={setFilter} onSelect={setPicked} />
          {selected ? <AuditDetail key={selected.id} row={selected} /> : (
            <div className="insights-card audit-detail-empty">
              <Empty title="표시할 소명이 없습니다">조직이나 검증 결과 조건을 바꿔 보세요.</Empty>
            </div>
          )}
        </div>
      )}
      {excluded}
    </>
  )
}

function excludedNotice(data: ExplanationAuditData) {
  const excluded = Object.entries(data.excluded_counts).filter(([, count]) => count > 0)
  if (!excluded.length) return null
  const labels = new Map<string, number>()
  for (const [code, count] of excluded) {
    const label = EXCLUDED_REASON[code] ?? '기타 사유'
    labels.set(label, (labels.get(label) ?? 0) + count)
  }
  return <p className="audit-meta">검증 제외 · {[...labels].map(([label, count]) => `${label} ${count}건`).join(', ')}</p>
}

function LiveAudit() {
  const { cycles, organizations } = useSession()
  const defaultCycle = useCurrentCycle()
  const [params, setParams] = useSearchParams()
  const cycle = cycles.find(item => item.collection_cycle_id === params.get('cycle_id')) ?? defaultCycle
  const cycleId = cycle?.collection_cycle_id
  const state = useAsync(() => cycleId ? api.explanationAudits(cycleId) : Promise.resolve(null), [cycleId])
  if (!cycle) return <Empty title="조회할 회차가 없습니다" />
  const choose = (value: string) => setParams(previous => {
    const next = new URLSearchParams(previous)
    next.set('cycle_id', value)
    return next
  })
  const cycleControl = (
    <Field label="검증 회차">
      {props => <select {...props} value={cycleId} onChange={event => choose(event.target.value)}>
        {cycles.map(item => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
      </select>}
    </Field>
  )
  const orgs = new Map(organizations.filter(org => org.organization_active).map(org => [org.organization_id, org.organization_name]))
  return (
    <>
      {state.data === undefined && <div className="audit-filters">
        {cycleControl}
        {state.loading && <p className="audit-meta" role="status">원장 갭과 소명을 대조 중입니다.</p>}
      </div>}
      <Async state={state}>{data => data && (
        <AuditView key={cycleId} rows={ordered(data.items.map(({ report, source_text }) => fromReport(report, source_text)))}
          organizations={orgs} cycleControl={cycleControl} excluded={excludedNotice(data)} />
      )}</Async>
    </>
  )
}

export function ExplanationAudit() {
  const [params, setParams] = useSearchParams()
  const demo = params.get('sample') === '1'
  const currentCycle = useCurrentCycle()
  const changeSource = () => setParams(previous => {
    const next = new URLSearchParams(previous)
    if (demo) next.delete('sample')
    else next.set('sample', '1')
    return next
  })
  const activeCycle = params.get('cycle_id') ?? currentCycle?.collection_cycle_id
  return (
    <div className="audit">
      <div className="insights-view-head">
        <div className="audit-section-head">
          <h2>소명 검증</h2>
          <span className="chip">{demo ? '합성 데이터 · 2026년 10월' : '원장 데이터'}</span>
        </div>
        <div className="audit-head-tools">
          {!demo && currentCycle && activeCycle === currentCycle.collection_cycle_id &&
            <Link to="/gap-analysis" className="btn">현재 회차 갭 분석</Link>}
          <button type="button" className="btn" onClick={changeSource}>{demo ? '원장 데이터 보기' : '합성 예시 보기'}</button>
        </div>
      </div>
      {demo ? <AuditView rows={demoRows} /> : <LiveAudit />}
    </div>
  )
}
