import { Fragment, useId, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { errorMessage } from '../api/client'
import { api } from '../api/endpoints'
import type { Cycle, Grid, Submission } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Delta, Empty, Page, Status, TermTooltip } from '../components/ui'
import { CYCLE_STATUS, GAP_KIND, label, WORKFLOW } from '../domain/codes'
import { decimalAmount, formatAmount, formatDate, formatDeltaRate, formatMonth, formatMonthLong, sumAmounts } from '../domain/format'
import { reviewPath, toGaps, type Back, type Gap } from '../domain/gapOverview'
import { isResubmittable, RESUBMIT_TEXT } from '../domain/reviewStage'
import { isComparing, isInQueue, isReasonPending, needsMe, submissionUploadPath, type Row } from '../domain/submissions'
import { AccountSelect, accountsOf, ApprovedAmounts, defaultAccount, monthsOf } from './aggregateShared'
import { AnnualPl } from './AnnualPl'
import { HomeOverview } from './HomeOverview'
import { pendingBaselines, type PendingBaseline } from './pendingBaselines'
import { loadSubmissionRows } from './submissionRows'

const BACK: Back = { to: '/home', label: '업무 홈으로 돌아가기' }
const PLAN_GAP_LIMIT = 5
const REVIEW_PREVIEW_LIMIT = 3
const isApproved = (row: Row) => row.latest?.document_version_workflow_status === WORKFLOW.APPROVED

function useAmountMonth(months: string[], preferred: string, initial = '') {
  const [selected, setSelected] = useState(initial)
  const current = months.find((month) => formatMonth(month) === formatMonth(preferred))
  const chosen = selected && months.find((month) => formatMonth(month) === formatMonth(selected))
  const defaultMonth = current ?? months.at(-1) ?? ''
  const month = chosen || defaultMonth
  return { month, defaultMonth, setSelected }
}

function AmountMonth({ months, month, onChange }: { months: string[]; month: string; onChange: (month: string) => void }) {
  const selectId = useId()
  const index = months.indexOf(month)
  return (
    <div className="amount-period">
      <label htmlFor={selectId}>금액 기준월</label>
      <div className="month-controls">
        <button type="button" className="btn" aria-label="이전 기준월" disabled={index <= 0} onClick={() => onChange(months[index - 1])}><Icon name="chevron-left" size={16} /></button>
        <select id={selectId} value={month} onChange={(event) => onChange(event.target.value)}>
          {months.map((value) => <option key={value} value={value}>{formatMonthLong(value)}</option>)}
        </select>
        <button type="button" className="btn" aria-label="다음 기준월" disabled={index >= months.length - 1} onClick={() => onChange(months[index + 1])}><Icon name="chevron-right" size={16} /></button>
      </div>
      <span className="sr-only" role="status">{formatMonthLong(month)} 금액</span>
    </div>
  )
}

function TopGaps({ gaps, submissions, month, back }: { gaps: Gap[]; submissions: Submission[]; month: string; back: Back }) {
  const { orgName } = useSession()
  const analysis = `/gap-analysis?kind=${GAP_KIND.PLAN}&month=${formatMonth(month)}`
  const topGaps = gaps.slice(0, PLAN_GAP_LIMIT)
  const magnitudes = topGaps.map((gap) => gap.plan?.delta == null ? NaN : Math.abs(Number(gap.plan.delta)))
  const sameUnit = new Set(topGaps.map((gap) => gap.unit)).size === 1
  const largest = sameUnit ? Math.max(0, ...magnitudes.filter(Number.isFinite)) : 0
  const orgOf = (gap: Gap) => orgName(gap.organizationId || submissions.find((s) => s.target.cycle_target_id === gap.targetId)?.ledger.organization_id || '')
  return (
    <section className="home-section" aria-labelledby="home-variance">
      <header className="home-section-head">
        <div><h2 id="home-variance">계획 대비 큰 차이</h2><p>최신 제출본 기준 · 차이 금액순 <TermTooltip term="갭" /></p></div>
        <Link className="btn" to={analysis}>전체 갭 분석</Link>
      </header>
      {gaps.length === 0 ? <p className="amount-note">선택한 월의 계획 대비 갭이 없습니다.</p> : (
        <div className="table-wrap amount-table variance-table" tabIndex={0} role="region" aria-label="계획과 제출값 비교">
          <table className="data" aria-labelledby="home-variance">
            <thead><tr><th scope="col">계정 · 원본</th><th scope="col" className="num">계획</th><th scope="col" className="num">제출</th><th scope="col" className="num">차이</th></tr></thead>
            <tbody>{topGaps.map((gap, index) => (
              <tr key={gap.id} data-largest={index === 0 || undefined}>
                <th scope="row"><Link to={reviewPath(gap, submissions) ?? `${analysis}&gap=${encodeURIComponent(gap.id)}`} state={{ back }}>{gap.account}<small>{orgOf(gap)} · {formatMonth(gap.periodStart)} · {gap.address}</small></Link><small>소명 {gap.reasons.length ? '있음' : '없음'}</small></th>
                <td className="num">{formatAmount(gap.plan?.baseline)}</td>
                <td className="num">{gap.removed ? '없어진 줄' : formatAmount(gap.current)}</td>
                <td className="num">
                  <Delta value={gap.plan?.delta} account={gap.account} />
                  <small>{[gap.unit, formatDeltaRate(gap.plan?.rate)].filter(Boolean).join(' · ')}</small>
                  {largest > 0 && Number.isFinite(magnitudes[index]) && <span aria-hidden="true" className="gap-track">
                    <span className="gap-magnitude" style={{ inlineSize: `${(magnitudes[index] / largest) * 100}%` }} />
                  </span>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function ReviewQueue({ rows, baselines, back }: { rows: Row[]; baselines: PendingBaseline[]; back: Back }) {
  const { orgName } = useSession()
  const waiting = rows.filter((row) => needsMe(row, true))
  const reasonPending = rows.filter(isReasonPending).length
  const unsubmitted = rows.filter((row) => !row.latest).length
  const count = waiting.length + baselines.length
  const preview = [
    ...waiting.flatMap((row) => row.latest ? [{
      version: row.latest,
      ledger: row.submission.ledger.ledger_name,
      label: `${row.organization} 검토하기`,
      detail: row.requested ? `소명 ${row.linkedCells}/${row.gapCells}칸` : '기준 초과 갭 없음',
    }] : []),
    ...baselines.map(({ ledger, version }) => ({ version, ledger: ledger.ledger_name, label: `${orgName(ledger.organization_id)} 연초 기준선 검토하기`, detail: '연초 기준선' })),
  ].slice(0, REVIEW_PREVIEW_LIMIT)
  return (
    <section className="home-section home-review-card" aria-labelledby="home-review">
      <header className="home-section-head">
        <div>
          <h2 id="home-review">제출 검토</h2>
          <p>경영기획 차례와 조직 소명<TermTooltip term="소명" />·미제출 현황을 바로 확인합니다.</p>
        </div>
        {count > 0
          ? <Link to="/submissions?status=mine" className="btn tonal">검토 큐 {count}건 보기</Link>
          : <Link to="/submissions" className="btn">전체 제출 현황</Link>}
      </header>
      <nav className="submission-links" aria-label="제출 상태">
        <Link to="/submissions?status=mine" data-hot={count > 0 ? '' : undefined}><span>검토 큐</span>{' '}<strong>{count}건</strong><Icon name="chevron-right" size={16} /></Link>
        <Link to="/submissions?status=reason"><span>소명 필요 · 조직 차례</span>{' '}<strong>{reasonPending}건</strong><Icon name="chevron-right" size={16} /></Link>
        <Link to="/submissions?status=미제출"><span>미제출</span>{' '}<strong>{unsubmitted}건</strong><Icon name="chevron-right" size={16} /></Link>
      </nav>
      {preview.length > 0 && <ul className="review-queue">{preview.map(({ version, ledger, label, detail }) => (
        <li key={version.document_version_id}>
          <Link to={`/versions/${version.document_version_id}/gaps`} state={{ back }} aria-label={label}>
            <span><b>{ledger}</b><small>v{version.document_version_version_no} · {detail}</small></span>
            <span className="review-queue-action">검토하기 <Icon name="chevron-right" size={16} /></span>
          </Link>
        </li>
      ))}</ul>}
    </section>
  )
}

function PlanningHome({ cycle }: { cycle: Cycle }) {
  const session = useSession()
  const [params] = useSearchParams()
  const id = cycle.collection_cycle_id
  const aggregate = useAsync(() => api.aggregates(id), [id])
  const [selected, setSelectedAccount] = useState('')
  const accounts = accountsOf(aggregate.data?.values ?? [])
  const account = accounts.includes(selected) ? selected : aggregate.data ? defaultAccount(aggregate.data) : ''
  const gaps = useAsync(async () => {
    const [overview, reasons] = await Promise.all([api.gapAnalysis({ collection_cycle_id: id, comparison_kind: GAP_KIND.PLAN }), api.gapAnalysisReasons(id)])
    return toGaps(overview, reasons).filter((gap) => gap.plan && gap.periodKind === 'MONTH' && gap.valueKind === 'AMOUNT')
  }, [id])
  const submissions = useAsync(() => loadSubmissionRows(id, session), [id])
  const baselines = useAsync(pendingBaselines, [])
  const pending = baselines.data ?? []
  const preferred = cycle.collection_cycle_collection_month
  const availableMonths = monthsOf([
    ...(aggregate.data?.values ?? []).map(({ period_month }) => ({ period_month: `${formatMonth(period_month)}-01` })),
    ...(gaps.data ?? []).flatMap(({ periodStart }) => periodStart ? [{ period_month: `${formatMonth(periodStart)}-01` }] : []),
  ])
  const months = availableMonths.length ? availableMonths : [preferred]
  const { month, defaultMonth, setSelected } = useAmountMonth(months, preferred, params.get('month') ?? '')
  const back = month === defaultMonth ? BACK : { ...BACK, to: `/home?month=${formatMonth(month)}` }
  return (
    <div className="finance-home planning-home">
      <div className="finance-review">
        <Async state={submissions}>
          {(rows) => rows.length > 0 || pending.length > 0 ? <ReviewQueue rows={rows} baselines={pending} back={back} /> : <NoTargets />}
        </Async>
        {baselines.error != null && <p className="muted" role="alert">연초 기준선 검토 대기를 불러오지 못했습니다. {errorMessage(baselines.error)}</p>}
        {submissions.data?.some((row) => row.comparisonUnavailable) && <p className="muted" role="alert">일부 제출의 갭 비교 결과는 제출 현황에서 다시 확인할 수 있습니다.</p>}
      </div>
      <div className="planning-period">
        <AmountMonth months={months} month={month} onChange={setSelected} />
        {!!accounts.length && <div className="amount-period"><AccountSelect accounts={accounts} value={account} onChange={setSelectedAccount} /></div>}
      </div>
      <AnnualPl cycleId={id} year={cycle.collection_cycle_planning_year} />
      <div className="finance-overview">
        <Async state={aggregate}>{(data) => <HomeOverview aggregate={data} account={account} month={month} />}</Async>
      </div>
      <div className="finance-analysis">
        {aggregate.data && <ApprovedAmounts values={aggregate.data.values} month={month} title="계정별 전사 추정" />}
        <Async state={gaps}>{(data) => <TopGaps gaps={data.filter((gap) => formatMonth(gap.periodStart) === formatMonth(month))} submissions={submissions.data?.map(({ submission }) => submission) ?? []} month={month} back={back} />}</Async>
      </div>
    </div>
  )
}

/** 조직 담당자의 한 줄: 지금 상태를 문장으로, 다음 행동 하나를 단추로. */
function taskOf(row: Row): { text: ReactNode; to: string; link: string } {
  if (!row.latest) return { text: '이번 회차 파일을 아직 내지 않았습니다.', to: submissionUploadPath(row.submission), link: '업로드' }
  const version = `/versions/${row.latest.document_version_id}/gaps`
  if (row.rejection != null) {
    const canResubmit = isResubmittable(row.latest, row.submission.versions, row.submission.gaps)
    return {
      text: <>반려되었습니다. {canResubmit ? RESUBMIT_TEXT : '엑셀을 고쳐 새 버전으로 올리세요.'} <span className="warn">반려 사유 · {row.rejection}</span></>,
      to: canResubmit ? version : submissionUploadPath(row.submission),
      link: canResubmit ? '소명 보완하기' : '새 버전 올리기',
    }
  }
  if (isReasonPending(row)) {
    const remaining = row.unexplainedCells
    return {
      text: remaining > 0 ? `소명이 없는 기준 초과 갭이 ${remaining}칸 남았습니다. 이유를 적고 검토를 요청하세요.` : '모든 기준 초과 갭에 소명을 썼습니다. 검토를 요청하세요.',
      to: version,
      link: '소명 작성',
    }
  }
  if (isInQueue(row)) {
    return {
      text: row.requested ? '검토를 요청했습니다. 경영기획의 판단을 기다립니다.' : '기준 초과 갭이 없어 바로 검토 큐에 들어갔습니다. 경영기획의 판단을 기다립니다.',
      to: version,
      link: '버전 열기',
    }
  }
  if (isComparing(row)) return { text: row.comparisonUnavailable ? '갭 비교 결과를 불러오지 못했습니다.' : '갭 비교가 끝나면 소명 필요 여부를 확인할 수 있습니다.', to: version, link: '버전 열기' }
  return { text: isApproved(row) ? '승인되어 전사 집계에 반영됐습니다.' : '지금 할 일이 없습니다.', to: version, link: '버전 열기' }
}

type SubmittedEntry = { cell: Grid['cells'][number]; period_month: string; row: Grid['rows'][number] | undefined }
type SubmittedGroup = { key: string; account: string; valueType: string; unitCode: string; entries: SubmittedEntry[]; total: string | null }

/** 같은 계정·구분·단위의 다중 셀을 한 줄 합계로 묶는다(G1-M02·R1 §2.1-1). */
function groupSubmittedEntries(entries: SubmittedEntry[]): SubmittedGroup[] {
  const byKey = new Map<string, SubmittedEntry[]>()
  for (const entry of entries) {
    const account = entry.row?.data_row_account_key ?? '계정 미확정'
    const valueType = entry.cell.cell_value_value_type ?? ''
    const unitCode = entry.cell.cell_value_unit_code ?? ''
    const key = `${account}\0${valueType}\0${unitCode}`
    const list = byKey.get(key)
    if (list) list.push(entry)
    else byKey.set(key, [entry])
  }
  return [...byKey.entries()].map(([key, list]) => {
    const [account, valueType, unitCode] = key.split('\0')
    const decimals = list.map(({ cell }) => decimalAmount(cell.cell_value_normalized_value))
    const total = decimals.every((d): d is string => d != null) ? sumAmounts(decimals) : (list[0]?.cell.cell_value_normalized_value ?? null)
    return { key, account, valueType, unitCode, entries: list, total }
  })
}

function SubmittedTable({ grid, preferred }: { grid: Grid; preferred: string }) {
  const rows = new Map(grid.rows.map((row) => [row.data_row_id, row]))
  const sheets = new Map(grid.sheets.map((sheet) => [sheet.version_sheet_id, sheet.version_sheet_sheet_name]))
  const amounts = grid.cells.flatMap((cell) => (
    cell.cell_value_period_kind === 'MONTH' && cell.cell_value_value_kind === 'AMOUNT' && cell.cell_value_period_start
      ? [{ cell, period_month: cell.cell_value_period_start, row: rows.get(cell.data_row_id) }] : []
  ))
  const months = monthsOf(amounts)
  const { month, setSelected } = useAmountMonth(months, preferred)
  const [valueType, setValueType] = useState('')
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  if (!amounts.length) return <Empty title="조회된 월별 금액이 없습니다" />
  const monthEntries = amounts.filter((entry) => entry.period_month === month)
  const valueTypes = [...new Set(monthEntries.map(({ cell }) => cell.cell_value_value_type).filter((type): type is string => Boolean(type)))]
  const activeType = valueType && valueTypes.includes(valueType) ? valueType : ''
  const visible = activeType ? monthEntries.filter(({ cell }) => cell.cell_value_value_type === activeType) : monthEntries
  const groups = groupSubmittedEntries(visible)
  const units = [...new Set(visible.map(({ cell }) => label(cell.cell_value_unit_code)).filter(Boolean))]
  const singleUnit = units.length === 1 ? units[0] : ''
  const toggleGroup = (key: string) => setExpanded((prev) => ({ ...prev, [key]: !prev[key] }))
  return (
    <>
      <div className="submitted-controls">
        <AmountMonth months={months} month={month} onChange={setSelected} />
        {valueTypes.length > 1 && (
          <div className="seg" role="group" aria-label="금액 구분 필터">
            <button type="button" aria-pressed={activeType === ''} onClick={() => setValueType('')}>전체 <span className="count">{monthEntries.length}</span></button>
            {valueTypes.map((type) => (
              <button key={type} type="button" aria-pressed={activeType === type} onClick={() => setValueType(type)}>
                {label(type)} <span className="count">{monthEntries.filter(({ cell }) => cell.cell_value_value_type === type).length}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="table-wrap amount-table submitted-amount-table" tabIndex={0} role="region" aria-label="제출 파일의 월별 금액">
        <table className="data" aria-labelledby="home-submitted">
          <thead><tr><th scope="col">계정 · 원본 위치</th><th scope="col">구분</th><th scope="col" className="num">{singleUnit ? `금액 (${singleUnit})` : '금액'}</th></tr></thead>
          <tbody key={`${month}-${activeType}`}>{groups.map((group) => {
            if (group.entries.length === 1) {
              const [{ cell, row }] = group.entries
              return (
                <tr key={cell.cell_value_id}>
                  <th scope="row"><span>{group.account}</span><small>{sheets.get(row?.version_sheet_id ?? '')} · {cell.cell_value_source_cell}</small></th>
                  <td>{label(group.valueType)}</td>
                  <td className="num submitted-amount">{formatAmount(cell.cell_value_normalized_value)}{!singleUnit && <> <small>{label(group.unitCode)}</small></>}</td>
                </tr>
              )
            }
            const isOpen = Boolean(expanded[`${month}\0${group.key}`])
            return (
              <Fragment key={group.key}>
                <tr>
                  <th scope="row">
                    <button type="button" className="submitted-group-toggle" aria-expanded={isOpen} onClick={() => toggleGroup(`${month}\0${group.key}`)}>
                      <Icon name="chevron-right" size={14} />
                      <span>{group.account}</span>
                      <span className="submitted-group-count">{group.entries.length}개 항목</span>
                    </button>
                  </th>
                  <td>{label(group.valueType)}</td>
                  <td className="num submitted-amount">{formatAmount(group.total)}{!singleUnit && <> <small>{label(group.unitCode)}</small></>}</td>
                </tr>
                {isOpen && group.entries.map(({ cell, row }) => (
                  <tr key={cell.cell_value_id} className="submitted-detail">
                    <th scope="row"><span>{sheets.get(row?.version_sheet_id ?? '')} · {cell.cell_value_source_cell}</span></th>
                    <td>{label(cell.cell_value_value_type)}</td>
                    <td className="num submitted-amount">{formatAmount(cell.cell_value_normalized_value)}{!singleUnit && <> <small>{label(cell.cell_value_unit_code)}</small></>}</td>
                  </tr>
                ))}
              </Fragment>
            )
          })}</tbody>
        </table>
      </div>
    </>
  )
}

function SubmittedAmounts({ rows, preferred }: { rows: Row[]; preferred: string }) {
  const submitted = rows.filter((row) => row.latest != null)
  const [selected, setSelected] = useState('')
  const row = submitted.find(({ submission }) => submission.target.cycle_target_id === selected) ?? submitted[0]
  const version = row?.latest
  const id = version?.document_version_id
  const state = useAsync(async () => id ? api.grid((await api.recognition(id)).parse_run.parse_run_id) : null, [id])
  return (
    <section className="home-section">
      <header className="home-section-head">
        <div><h2 id="home-submitted">이번 회차 제출 금액</h2>{version && <p>{row.submission.ledger.ledger_name} · v{version.document_version_version_no} <Status status={version.document_version_workflow_status} /></p>}</div>
        {id && <Link className="btn" to={`/versions/${id}/recognition`} state={{ back: BACK }}>인식 결과 열기</Link>}
      </header>
      {submitted.length > 1 && <div className="amount-period"><label>제출 원장 <select value={row.submission.target.cycle_target_id} onChange={(event) => setSelected(event.target.value)}>
        {submitted.map(({ submission }) => <option key={submission.target.cycle_target_id} value={submission.target.cycle_target_id}>{submission.ledger.ledger_name}</option>)}
      </select></label></div>}
      {version ? <Async state={state}>{(grid) => grid && <SubmittedTable key={id} grid={grid} preferred={preferred} />}</Async> : <p className="amount-note">이번 회차에 제출한 파일이 없습니다.</p>}
    </section>
  )
}

function OrgHome({ rows, cycle }: { rows: Row[]; cycle: Cycle }) {
  const closed = cycle.collection_cycle_status === CYCLE_STATUS.CLOSED
  const due = cycle.collection_cycle_due_at
  const overdue = !closed && due != null && Date.parse(due) < Date.now()
  // 진한 채움은 가장 먼저 할 일 하나에만 쓴다.
  const ordered = closed ? rows : rows.toSorted((a, b) => Number(needsMe(b, false)) - Number(needsMe(a, false)))
  const first = closed ? undefined : ordered.find((row) => needsMe(row, false))
  return (
    <section className="home-section panel" aria-label="내가 할 일">
      <h2>내가 할 일</h2>
      {closed && <p className="todo-deadline">종료된 회차입니다. 제출과 소명은 조회할 수 있습니다.</p>}
      {overdue && first && <p className="todo-deadline">파일 회신 마감은 지났지만 회차가 열려 있어 지연 제출과 소명을 진행할 수 있습니다.</p>}
        <ul className="todo">
          {ordered.map((row) => {
            const key = row.submission.target.cycle_target_id
            if (closed) return <li key={key}>
              <b>{row.submission.ledger.ledger_name}</b>
              <span>{row.status}</span>
              {row.latest && <Link className="btn" to={`/versions/${row.latest.document_version_id}/gaps`} state={{ back: BACK }}>버전 열기</Link>}
            </li>
            const task = taskOf(row)
            const mine = needsMe(row, false)
            return (
              <li key={key} data-mine={mine ? '' : undefined}>
                <b>{row.submission.ledger.ledger_name}</b>
                <span>{task.text}</span>
                <Link className={row === first ? 'btn primary' : mine ? 'btn tonal' : 'btn'} to={task.to} state={{ back: BACK }}>{task.link}</Link>
              </li>
            )
          })}
        </ul>
    </section>
  )
}

function NoTargets() {
  return <Empty title="이 회차의 제출 대상이 없습니다" action={<Link className="btn" to="/submissions">제출 현황 보기</Link>} />
}

function OrganizationHome({ cycle }: { cycle: Cycle }) {
  const session = useSession()
  const id = cycle.collection_cycle_id
  const state = useAsync(() => loadSubmissionRows(id, session), [id])
  return <div className="finance-home">
    <Async state={state}>{(rows) => rows.length
      ? <><OrgHome rows={rows} cycle={cycle} /><SubmittedAmounts rows={rows} preferred={cycle.collection_cycle_collection_month} /></>
      : <NoTargets />}</Async>
  </div>
}

/** 금액은 원장·회차와 함께 표시한다(UI-04·09·12·13). */
export function Home() {
  const cycle = useCurrentCycle()
  const { isPlanning } = useSession()
  const context = cycle && <>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차{cycle.collection_cycle_due_at && <> · 파일 회신 마감 {formatDate(cycle.collection_cycle_due_at)}</>}</>
  return (
    <Page title="업무 홈" purpose={isPlanning ? '검토할 제출과 미제출 건을 확인합니다.' : '이번 회차에 내가 할 일을 확인합니다.'} context={context}>
      {cycle
        ? isPlanning ? <PlanningHome key={cycle.collection_cycle_id} cycle={cycle} /> : <OrganizationHome cycle={cycle} />
        : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}
