import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { isRunDone, RUN_STATUS_LABEL, type AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import type * as S from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Icon } from '../../components/Icon'
import { Async, Dialog, Empty, Field, useAction } from '../../components/ui'
import type { StatusTone } from '../../domain/codes'
import { sourceDocId, splitFootnotes, withoutSourceId } from '../../domain/footnotes'
import { RichText } from './RichText'
import { useSourceFiles } from './sourceFile'
import { formatDateTime, formatMonth, formatMonthLong } from '../../domain/format'
import { AnnualFacts, MonthlyFacts, type TargetProfit } from './ReportFacts'
import { RUN_POLL_MS, useRunPolling } from './RunCard'
import {
  buildReportMessage, REPORT_DRAFT_MARK, REPORT_KIND_LABEL, REPORT_NOTE,
  reportCreatedAt, reportMeta, type ReportKind, type ReportMeta,
} from './report'

const REPORT_KINDS = Object.keys(REPORT_KIND_LABEL) as ReportKind[]
const RUN_TONE: Record<AgentRun['agent_run_status'], StatusTone> = { PENDING: 'pending', RUNNING: 'pending', SUCCEEDED: 'approved', FAILED: 'rejected' }

const SECTION_ID = { summary: 'report-summary', evidence: 'report-evidence', sources: 'report-sources' } as const
const summaryTitle = (kind: ReportKind) => kind === 'MONTHLY' ? '실적 요약' : '계획 검토 요약'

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

function ReportComposer({ initialKind, onCreated, onCancel }: { initialKind: ReportKind; onCreated: (run: AgentRun) => void; onCancel: () => void }) {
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
      <div className="row-actions"><button type="button" className="btn quiet" onClick={onCancel}>취소</button><button type="submit" className="btn primary" disabled={!chosen || action.busy}>{action.busy ? '보내는 중' : '초안 만들기'}</button></div>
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
  return <ReportDocument run={run} meta={meta} />
}

async function printReport(title: string) {
  await document.fonts?.ready
  const previous = document.title
  document.title = `CellSure ${title}`
  window.addEventListener('afterprint', () => { document.title = previous }, { once: true })
  window.print()
}

/** 기준월 영업이익(월간 원인). 분석 서버가 응답하지 않으면 기준월 실적은 미집계로 둔다. */
async function monthlyProfit(cycleId: string): Promise<TargetProfit | null> {
  try {
    const { operating_profit: profit } = await api.monthlyCauses(cycleId)
    return { plan: profit.base_amount, actual: profit.curr_amount }
  } catch {
    return null
  }
}

function ReportDocument({ run, meta }: { run: AgentRun; meta: ReportMeta }) {
  const cycleId = run.collection_cycle_id
  const facts = useAsync(async () => {
    if (!cycleId) return null
    return meta.kind === 'MONTHLY'
      ? { kind: 'MONTHLY' as const, data: await api.consolidated(cycleId), current: await monthlyProfit(cycleId) }
      : { kind: 'ANNUAL' as const, data: await api.annualInsights(cycleId) }
  }, [cycleId, meta.kind])
  const { body, sources, more } = splitFootnotes(run.agent_run_reply_text ?? '')
  const files = useSourceFiles(cycleId, sources.map((source) => sourceDocId(source.text)).filter((id): id is string => id !== null))
  const [lead, ...details] = body.trim().split(/\n[\t ]*\n+/)
  return (
    <div className="agent-report-preview">
      <div className="agent-report-actions">
        <button type="button" className="btn" disabled={facts.loading} onClick={() => void printReport(meta.title)}>PDF 저장</button>
        {facts.loading && <span className="muted" role="status">원장 자료를 불러오는 중입니다.</span>}
      </div>
      <article className="agent-report-document" aria-label="리포트 미리보기">
        <header className="agent-report-masthead">
          <p className="agent-report-meta"><span>{meta.kind === 'MONTHLY' ? '대상 회차' : '대상 연도'} {meta.target} · 생성 {reportCreatedAt(run)}</span><span>{REPORT_DRAFT_MARK}</span></p>
          <h3>{meta.title}</h3>
        </header>
        <section id={SECTION_ID.summary} tabIndex={-1}>
          <h4 className="agent-report-section-title">{summaryTitle(meta.kind)}</h4>
          {lead ? <RichText className="agent-report-lead" text={lead} /> : <p className="agent-report-lead">내용이 비어 있습니다.</p>}
        </section>
        {(details.length > 0 || sources.length > 0 || facts.data || facts.error || !cycleId) && <section className="agent-report-evidence" id={SECTION_ID.evidence} tabIndex={-1}>
          <h4 className="agent-report-section-title">세부 분석과 근거</h4>
          {details.map((paragraph, index) => <RichText key={index} text={paragraph} />)}
          {facts.data && <p className="agent-report-source">아래 원장 자료는 이 문서를 열 때 조회한 값입니다.</p>}
          {facts.data?.kind === 'MONTHLY' && <MonthlyFacts data={facts.data.data} target={meta.target} current={facts.data.current} />}
          {facts.data?.kind === 'ANNUAL' && <AnnualFacts data={facts.data.data} />}
          {Boolean(facts.error) && <p className="muted">원장 자료를 조회하지 못했습니다. 이 문서에는 저장된 초안과 출처만 표시됩니다.</p>}
          {!cycleId && <p className="muted">연결된 회차가 없는 초안입니다.</p>}
          {sources.length > 0 && <section className="agent-report-sources" id={SECTION_ID.sources} tabIndex={-1} aria-label="답변 출처">
            <h4>출처</h4>
            {files.length > 0 && <p className="agent-report-files">출처 파일: {files.map((file, index) => <span key={file}>{index > 0 && ', '}<b>{file}</b></span>)}</p>}
            <ul>{sources.map(({ label, text }) => <li key={label}>[{label}] {withoutSourceId(text)}</li>)}</ul>
            {more && <p className="agent-report-more">원장 출처 {more}</p>}
          </section>}
        </section>}
      </article>
    </div>
  )
}

function PastReports({ reports, selectedId, onSelect }: { reports: AgentRun[]; selectedId: string | null; onSelect: (run: AgentRun) => void }) {
  if (reports.length === 0) return <p className="muted agent-report-none">아직 만든 리포트가 없습니다.</p>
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

/** 목차에서 고른 구역 강조 시간. 문서가 짧아 스크롤이 움직이지 않아도 어디로 갔는지 보이게 한다. */
const JUMP_HIGHLIGHT_MS = 1600

function jumpTo(id: string) {
  const target = document.getElementById(id)
  if (!target) return
  target.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
  target.focus({ preventScroll: true })
  target.setAttribute('data-jumped', 'true')
  window.setTimeout(() => target.removeAttribute('data-jumped'), JUMP_HIGHLIGHT_MS)
}

function Outline({ kind }: { kind: ReportKind }) {
  const items = [[SECTION_ID.summary, summaryTitle(kind)], [SECTION_ID.evidence, '세부 분석과 근거'], [SECTION_ID.sources, '출처']] as const
  return (
    <nav className="agent-report-outline" aria-label="현재 문서 목차">
      <h3>문서 목차</h3>
      {items.map(([id, label]) => <button key={id} type="button" onClick={() => jumpTo(id)}>{label}</button>)}
    </nav>
  )
}

function ReportWorkspace({ initial, initialKind, openOnStart }: { initial: AgentRun[]; initialKind: ReportKind; openOnStart: boolean }) {
  const [reports, setReports] = useState(() => initial.filter((run) => reportMeta(run)).toSorted(byNewest))
  const [selected, setSelected] = useState<AgentRun | null>(() => reports[0] ?? null)
  const [composing, setComposing] = useState(openOnStart)
  const selectedMeta = selected ? reportMeta(selected) : null
  const create = () => setComposing(true)
  return (
    <div className="agent-report-workspace">
      <aside className="agent-report-sidebar" aria-label="리포트 목록">
        <div className="agent-report-sidebar-head">
          <h2>리포트 초안</h2>
          <button type="button" className="btn" onClick={create}><Icon name="sparkles" size={15} />새 초안</button>
        </div>
        <PastReports reports={reports} selectedId={selected?.agent_run_id ?? null} onSelect={setSelected} />
        {selectedMeta && <Outline kind={selectedMeta.kind} />}
        <p className="agent-report-note">{REPORT_NOTE}</p>
      </aside>
      <section className="agent-report-reader" aria-label="리포트">
        {selected ? <ReportViewer key={selected.agent_run_id} initial={selected} /> : (
          <Empty title="리포트 초안이 없습니다" action={<button type="button" className="btn primary" onClick={create}>새 초안 만들기</button>}>월간 실적이나 연간 계획 검토 초안을 Agent에게 맡겨 보세요.</Empty>
        )}
      </section>
      {composing && (
        <Dialog title="새 리포트 초안" className="agent-report-dialog" cancelLabel={null} onClose={() => setComposing(false)}>
          <ReportComposer initialKind={initialKind} onCancel={() => setComposing(false)} onCreated={(run) => { setReports((previous) => [run, ...previous]); setSelected(run); setComposing(false) }} />
        </Dialog>
      )}
    </div>
  )
}

/** 경영기획의 리포트 초안(FR-E4-01). 전용 API 없이 질문 실행(API-AX-07)으로 만들고 사람이 검토한 뒤 PDF로 저장한다. */
export function ReportPanel() {
  const [params] = useSearchParams()
  const initialKind = params.get('kind') === 'annual' ? 'ANNUAL' : 'MONTHLY'
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <div className="agent-report-panel">
      <Async state={history}>{(runs) => <ReportWorkspace initial={runs} initialKind={initialKind} openOnStart={params.has('kind')} />}</Async>
    </div>
  )
}
