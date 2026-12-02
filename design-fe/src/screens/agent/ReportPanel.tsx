import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { isRunDone, RUN_STATUS_LABEL, type AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import type * as S from '../../api/schema'
import { saveBlob } from '../../app/download'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Banner, Empty, Field, useAction } from '../../components/ui'
import type { StatusTone } from '../../domain/codes'
import { formatDateTime, formatMonth, formatMonthLong } from '../../domain/format'
import { RUN_POLL_MS, useRunPolling } from './RunCard'
import {
  buildReportMessage, REPORT_DRAFT_MARK, REPORT_KIND_LABEL, REPORT_NOTE,
  reportCreatedAt, reportFileName, reportMarkdown, reportMeta, type ReportKind,
} from './report'

const MARKDOWN_TYPE = 'text/markdown;charset=utf-8'
const REPORT_KINDS = Object.keys(REPORT_KIND_LABEL) as ReportKind[]
const RUN_TONE: Record<AgentRun['agent_run_status'], StatusTone> = { PENDING: 'pending', RUNNING: 'pending', SUCCEEDED: 'approved', FAILED: 'rejected' }

const byNewest = (a: AgentRun, b: AgentRun) => b.agent_run_created_at.localeCompare(a.agent_run_created_at)

interface Target { target: string; cycleId: string }

/** 종류별 대상 후보. 월간은 회차마다, 연간은 계획연도마다 하나이며 그 해의 가장 늦은 회차에 붙인다. */
function targetsFor(kind: ReportKind, cycles: S.Cycle[]): Array<Target & { label: string }> {
  if (kind === 'MONTHLY') {
    return cycles.map((cycle) => ({ target: formatMonth(cycle.collection_cycle_collection_month), cycleId: cycle.collection_cycle_id, label: formatMonthLong(cycle.collection_cycle_collection_month) }))
  }
  const lastOfYear = new Map(cycles.map((cycle) => [cycle.collection_cycle_planning_year, cycle]))
  return [...lastOfYear].map(([year, cycle]) => ({ target: `${year}년`, cycleId: cycle.collection_cycle_id, label: `${year}년` }))
}

function ReportComposer({ initialKind, onCreated }: { initialKind: ReportKind; onCreated: (run: AgentRun) => void }) {
  const { cycles } = useSession()
  const currentCycle = useCurrentCycle()
  const action = useAction()
  const [kind, setKind] = useState<ReportKind>(initialKind)
  const [picked, setPicked] = useState('')
  const options = targetsFor(kind, cycles)
  const defaultOption = (kind === 'MONTHLY' && currentCycle ? options.find((option) => option.cycleId === currentCycle.collection_cycle_id) : undefined) ?? options.at(-1)
  const chosen = options.find((option) => option.cycleId === picked) ?? defaultOption

  const send = () => action.run(async () => {
    if (!chosen) return
    const run = await api.createAgentRun({ agent_run_kind: 'ASK', message: buildReportMessage(kind, chosen.target), collection_cycle_id: chosen.cycleId })
    onCreated(run)
  })

  return (
    <form className="agent-composer" aria-label="리포트 초안 만들기" onSubmit={(event) => { event.preventDefault(); if (chosen && !action.busy) void send() }}>
      <Field label="리포트 종류">
        {(props) => <select {...props} value={kind} onChange={(event) => { setKind(event.target.value as ReportKind); setPicked('') }}>{REPORT_KINDS.map((value) => <option key={value} value={value}>{REPORT_KIND_LABEL[value]}</option>)}</select>}
      </Field>
      <Field label={kind === 'MONTHLY' ? '대상 회차' : '대상 연도'} hint={chosen ? undefined : '고를 수 있는 회차가 없습니다.'}>
        {(props) => <select {...props} value={chosen?.cycleId ?? ''} onChange={(event) => setPicked(event.target.value)} disabled={!chosen}>{options.map((option) => <option key={option.cycleId} value={option.cycleId}>{option.label}</option>)}</select>}
      </Field>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      <div className="row-actions"><button type="submit" className="btn primary" disabled={!chosen || action.busy}>{action.busy ? '보내는 중' : '초안 만들기'}</button></div>
    </form>
  )
}

/** 고른 리포트 실행을 따라가며 끝나면 문서 미리보기를 보인다. */
function ReportViewer({ initial }: { initial: AgentRun }) {
  const { run, pollError } = useRunPolling(initial)
  const meta = reportMeta(run)
  if (!meta) return null
  if (run.agent_run_status === 'FAILED') {
    return <p className="form-error" role="alert">{run.agent_run_error_message || 'Agent가 리포트를 만들지 못했습니다.'}{run.agent_run_error_code ? ` (${run.agent_run_error_code})` : ''}</p>
  }
  if (!isRunDone(run.agent_run_status)) {
    return (
      <div className="agent-run">
        <p className="muted" role="status">Agent가 작성하는 중입니다. {RUN_POLL_MS / 1000}초마다 확인합니다.</p>
        {pollError && <p className="form-error" role="alert">상태를 읽지 못했습니다. 다시 시도합니다. {pollError}</p>}
      </div>
    )
  }
  const download = () => saveBlob(new Blob([reportMarkdown(run)], { type: MARKDOWN_TYPE }), reportFileName(meta))
  return (
    <article className="agent-run agent-report" aria-label="리포트 미리보기">
      <header>
        <h3>{meta.title}</h3>
        <span className="status" data-tone="muted">{REPORT_DRAFT_MARK}</span>
      </header>
      <p className="muted">{meta.kind === 'MONTHLY' ? '대상 회차' : '대상 연도'} {meta.target} · 생성 {reportCreatedAt(run)}</p>
      <div className="agent-content">{run.agent_run_reply_text || '내용이 비어 있습니다.'}</div>
      <div className="row-actions"><button type="button" className="btn" onClick={download}>.md로 내려받기</button></div>
    </article>
  )
}

function PastReports({ reports, selectedId, onSelect }: { reports: AgentRun[]; selectedId: string | null; onSelect: (run: AgentRun) => void }) {
  if (reports.length === 0) return <p className="muted">아직 만든 리포트가 없습니다.</p>
  return (
    <ul className="agent-report-list" aria-label="이전 리포트">
      {reports.map((run) => (
        <li key={run.agent_run_id}>
          <button type="button" aria-pressed={run.agent_run_id === selectedId} onClick={() => onSelect(run)}>
            <span>{reportMeta(run)?.title}</span>
            <span className="status" data-tone={RUN_TONE[run.agent_run_status]}>{RUN_STATUS_LABEL[run.agent_run_status]}</span>
            <time className="muted" dateTime={run.agent_run_created_at}>{formatDateTime(run.agent_run_created_at)}</time>
          </button>
        </li>
      ))}
    </ul>
  )
}

function ReportWorkspace({ initial, initialKind }: { initial: AgentRun[]; initialKind: ReportKind }) {
  const [reports, setReports] = useState(() => initial.filter((run) => reportMeta(run)).toSorted(byNewest))
  const [selected, setSelected] = useState<AgentRun | null>(null)
  return (
    <div className="agent-split">
      <section aria-label="리포트">
        {selected ? <ReportViewer key={selected.agent_run_id} initial={selected} /> : <Empty title="리포트를 고르세요">오른쪽에서 새 초안을 만들거나 이전 리포트를 열어 보세요.</Empty>}
        <h3 className="agent-report-heading">이전 리포트</h3>
        <PastReports reports={reports} selectedId={selected?.agent_run_id ?? null} onSelect={setSelected} />
      </section>
      <aside aria-label="새 리포트">
        <ReportComposer key={initialKind} initialKind={initialKind} onCreated={(run) => { setReports((previous) => [run, ...previous]); setSelected(run) }} />
      </aside>
    </div>
  )
}

/** 경영기획의 리포트 초안(FR-E4-01). 전용 API 없이 질문 실행(API-AX-07)으로 만들고 사람이 검토한 뒤 Markdown으로 내려받는다. */
export function ReportPanel() {
  const [params] = useSearchParams()
  const initialKind = params.get('kind') === 'annual' ? 'ANNUAL' : 'MONTHLY'
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <div className="agent-report-panel">
      <Banner tone="info"><span>{REPORT_NOTE}</span></Banner>
      <Async state={history}>{(runs) => <ReportWorkspace initial={runs} initialKind={initialKind} />}</Async>
    </div>
  )
}
