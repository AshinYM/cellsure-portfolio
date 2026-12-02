import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { ExplanationAuditData } from '../../api/explanationAudits'
import { api } from '../../api/endpoints'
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

function AuditView({ rows }: { rows: readonly AuditRow[] }) {
  const [filter, setFilter] = useState<QueueFilter>('need')
  const [picked, setPicked] = useState(rows[0]?.id)
  const shown = rows.filter(row => inFilter(row, filter))
  const selected = shown.find(({ id }) => id === picked) ?? shown[0]
  return (
    <>
      <AuditQueue rows={rows} filter={filter} selected={selected?.id} onFilter={setFilter} onSelect={setPicked} />
      {selected && <AuditDetail key={selected.id} row={selected} />}
    </>
  )
}

function LiveResult({ data }: { data: ExplanationAuditData }) {
  const rows = ordered(data.items.map(({ report, source_text }) => fromReport(report, source_text)))
  const excluded = Object.entries(data.excluded_counts)
  const note = excluded.length > 0 && <p className="audit-legend-note">검증에서 뺀 소명: {excluded.map(([code, count]) => `${EXCLUDED_REASON[code] ?? code} ${count}건`).join(', ')}</p>
  if (!rows.length) return <><Empty title="검증할 소명이 없습니다">이 회차에 제출된 소명이 들어오면 원장 갭과 대조해 보여 줍니다.</Empty>{note}</>
  return <><AuditView rows={rows} />{note}</>
}

function LiveAudit() {
  const { cycles } = useSession()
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
  return (
    <>
      <div className="audit-cycle">
        <Field label="검증 회차">
          {props => <select {...props} value={cycleId} onChange={event => choose(event.target.value)}>
            {cycles.map(item => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
          </select>}
        </Field>
        {state.loading && <p className="audit-legend-note" role="status">소명을 원장 갭과 대조하고 있습니다. 10~30초 걸릴 수 있습니다.</p>}
      </div>
      <Async state={state}>{data => data && <LiveResult key={cycleId} data={data} />}</Async>
    </>
  )
}

export function ExplanationAudit() {
  const [demo, setDemo] = useState(false)
  return (
    <div className="audit">
      <div className="insights-view-head">
        <span className="chip">{demo ? '합성 데이터 · 2026년 10월' : '원장 데이터'}</span>
        <div className="audit-head-tools">
          <button type="button" className="btn" onClick={() => setDemo(!demo)}>{demo ? '원장 데이터 보기' : '합성 예시 보기'}</button>
          <Link to="/gap-analysis" className="btn">현재 회차 갭 분석</Link>
        </div>
      </div>
      <div className="audit-section-head">
        <h2>소명 검증</h2>
        <p>제출된 소명이 원장 갭을 얼마나 설명하는지, 무엇을 더 물어야 하는지 봅니다.</p>
      </div>
      {demo ? <AuditView rows={demoRows} /> : <LiveAudit />}
    </div>
  )
}
