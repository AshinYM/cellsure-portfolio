import { useId, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { Cycle, Grid, Submission } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Delta, Empty, Page, Status } from '../components/ui'
import { FilterCard } from '../components/cards'
import { CYCLE_STATUS, GAP_KIND, label, WORKFLOW } from '../domain/codes'
import { formatAmount, formatDate, formatDeltaRate, formatMonth, formatMonthLong, ledgerLabel } from '../domain/format'
import { reviewPath, toGaps, type Back, type Gap } from '../domain/gapOverview'
import { isResubmittable, RESUBMIT_TEXT } from '../domain/reviewStage'
import { isComparing, isInQueue, isReasonPending, needsMe, submissionUploadPath, type Row } from '../domain/submissions'
import { AccountSelect, accountsOf, ApprovedAmounts, defaultAccount, monthsOf, scopeAggregate } from './aggregateShared'
import { monthsThrough } from './AggregateTable'
import { OrganizationTotals } from './OrganizationTotals'
import { AnnualPl } from './AnnualPl'
import { approvalCoverage, MonthlyOverview, OverviewStats, OrganizationBridge } from './HomeOverview'
import { monthlyAmounts } from '../domain/homeOverview'
import { pendingBaselines } from './pendingBaselines'
import { loadSubmissionRows } from './submissionRows'

const BACK: Back = { to: '/home', label: '업무 홈으로 돌아가기' }
const PLAN_GAP_LIMIT = 5
const MONTH_IN_KOREA = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit' })
const currentMonth = () => `${MONTH_IN_KOREA.format(new Date())}-01`
const isApproved = (row: Row) => row.latest?.document_version_workflow_status === WORKFLOW.APPROVED

function useAmountMonth(months: string[], preferred: string) {
  const [selected, setSelected] = useState('')
  const current = months.find((month) => formatMonth(month) === formatMonth(preferred))
  const chosen = selected && months.find((month) => formatMonth(month) === formatMonth(selected))
  const defaultMonth = current ?? months.at(-1) ?? ''
  const month = chosen || defaultMonth
  return { month, setSelected }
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

function TopGaps({ gaps, submissions, month, back, organizationId }: { gaps: Gap[]; submissions: Submission[]; month: string; back: Back; organizationId: string }) {
  const { orgName } = useSession()
  const analysis = `/gap-analysis?kind=${GAP_KIND.PLAN}&month=${formatMonth(month)}${organizationId ? `&org=${encodeURIComponent(organizationId)}` : ''}`
  const topGaps = gaps.slice(0, PLAN_GAP_LIMIT)
  const magnitudes = topGaps.map((gap) => gap.plan?.delta == null ? NaN : Math.abs(Number(gap.plan.delta)))
  const sameUnit = new Set(topGaps.map((gap) => gap.unit)).size === 1
  const largest = sameUnit ? Math.max(0, ...magnitudes.filter(Number.isFinite)) : 0
  return (
    <section className="home-section" aria-labelledby="home-variance">
      <header className="home-section-head">
        <div><h2 id="home-variance">계획 대비 큰 차이</h2><p>최신 제출본 기준 · 차이 금액순</p></div>
        <Link className="btn" to={analysis}>전체 갭 분석</Link>
      </header>
      {gaps.length === 0 ? <p className="amount-note">선택한 월의 계획 대비 갭이 없습니다.</p> : (
        <div className="table-wrap amount-table variance-table" tabIndex={0} role="region" aria-label="계획과 제출값 비교">
          <table className="data" aria-labelledby="home-variance">
            <thead><tr><th scope="col">계정 · 원본</th><th scope="col" className="num">계획</th><th scope="col" className="num">제출</th><th scope="col" className="num">차이</th></tr></thead>
            <tbody>{topGaps.map((gap, index) => (
              <tr key={gap.id} data-largest={index === 0 || undefined}>
                <th scope="row"><Link to={reviewPath(gap, submissions) ?? `${analysis}&gap=${encodeURIComponent(gap.id)}`} state={{ back }}>{gap.account}<small>{orgName(gap.organizationId)} · {formatMonth(gap.periodStart)} · {gap.address}</small></Link><small>소명 {gap.reasons.length ? '있음' : '없음'}</small></th>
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

const DATE_IN_KOREA = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', dateStyle: 'short' })
const MS_PER_DAY = 86_400_000

function Deadline({ cycle }: { cycle: Cycle }) {
  if (!cycle.collection_cycle_due_at) return null
  const deadline = new Date(cycle.collection_cycle_due_at)
  const date = DATE_IN_KOREA.format(deadline)
  const days = (Date.parse(date) - Date.parse(DATE_IN_KOREA.format(new Date()))) / MS_PER_DAY
  return <p className="planning-period-deadline">파일 회신 마감 {date}
    {cycle.collection_cycle_status === CYCLE_STATUS.OPEN && (deadline.getTime() < Date.now()
      ? <> <strong className="warn">마감 지남</strong></>
      : <> ({days === 0 ? 'D-day' : `D-${days}`})</>)}</p>
}

function SubmissionNotice({ label, count, to, tone = 'review' }: {
  label: string; count: number; to: string; tone?: 'attention' | 'review'
}) {
  return (
    <Link className="home-submission-notice" to={to} data-tone={count > 0 ? tone : undefined} aria-label={`${label} ${count}건`}>
      <span>{label}</span>
      <strong>{count}건</strong>
    </Link>
  )
}

function PlanningCycleStatus({ cycle, rows }: { cycle: Cycle; rows?: Row[] }) {
  const baselines = useAsync(pendingBaselines, [])
  const baselineCount = baselines.data?.length ?? 0
  const hasTargets = rows && rows.length > 0
  const hasNotices = hasTargets || baselineCount > 0
  return (
    <section className="planning-period" aria-label="회차 및 제출 현황">
      <div className="planning-period-head">
        <div className="planning-period-info">
          <h2>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</h2>
          <Deadline cycle={cycle} />
        </div>
        {hasNotices && <nav className="home-submission-notices" aria-label="제출 상태">
          {hasTargets && <>
            <SubmissionNotice label="미제출" count={rows.filter(({ latest }) => !latest).length}
              to="/submissions?status=미제출" tone="attention" />
            <SubmissionNotice label="검토 대기" count={rows.filter((row) => needsMe(row, true)).length}
              to="/submissions?status=mine" />
          </>}
          {baselineCount > 0 && <SubmissionNotice label="연초 기준선 검토 대기" count={baselineCount}
            to="/submissions#baseline-review" />}
        </nav>}
      </div>
      {rows?.length === 0 && <p className="amount-note">이 회차의 제출 대상이 없습니다</p>}
      {baselines.error != null && <p className="amount-note" role="alert">연초 기준선 검토 대기를 불러오지 못했습니다.</p>}
    </section>
  )
}

function usePlanningAmounts(cycle: Cycle, gaps: Gap[]) {
  const id = cycle.collection_cycle_id
  const [params, setParams] = useSearchParams()
  const aggregate = useAsync(() => api.aggregates(id), [id])
  const [selected, setSelectedAccount] = useState('')
  const organizations = [...new Set(aggregate.data?.used_versions.map(({ ledger }) => ledger.organization_id))]
  const requestedOrganization = params.get('org') ?? ''
  const organizationId = organizations.includes(requestedOrganization) ? requestedOrganization : ''
  const scoped = aggregate.data && scopeAggregate(aggregate.data, organizationId)
  const accounts = accountsOf(scoped?.values ?? [])
  const account = accounts.includes(selected) ? selected : scoped ? defaultAccount(scoped) : ''
  const setOrganization = (value: string) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    if (value) next.set('org', value)
    else next.delete('org')
    return next
  }, { replace: true })
  const preferred = `${formatMonth(cycle.collection_cycle_collection_month)}-01`
  const months = monthsOf([
    { period_month: preferred },
    ...(aggregate.data?.values ?? []).map(({ period_month }) => ({ period_month: `${formatMonth(period_month)}-01` })),
    ...gaps.flatMap(({ periodStart }) => periodStart ? [{ period_month: `${formatMonth(periodStart)}-01` }] : []),
  ])
  const month = months.find((value) => formatMonth(value) === params.get('month')) ?? preferred
  const setSelected = (value: string) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    if (value === preferred) next.delete('month')
    else next.set('month', formatMonth(value))
    return next
  }, { replace: true })
  const [year] = formatMonth(month).split('-')
  const query = new URLSearchParams()
  if (month !== preferred) query.set('month', formatMonth(month))
  if (organizationId) query.set('org', organizationId)
  const back = query.size ? { ...BACK, to: `/home?${query}` } : BACK
  return { aggregate, scoped, organizations, organizationId, account, accounts, setSelectedAccount, setOrganization, month, months, setSelected, year, back }
}

function PlanningHome({ cycle }: { cycle: Cycle }) {
  const session = useSession()
  const id = cycle.collection_cycle_id
  const gaps = useAsync(async () => {
    const [overview, reasons] = await Promise.all([api.gapAnalysis({ collection_cycle_id: id, comparison_kind: GAP_KIND.PLAN }), api.gapAnalysisReasons(id)])
    return toGaps(overview, reasons).filter((gap) => gap.plan && gap.periodKind === 'MONTH' && gap.valueKind === 'AMOUNT')
  }, [id])
  const submissions = useAsync(() => loadSubmissionRows(id, session), [id])
  const { aggregate, scoped, organizations, organizationId, account, accounts, setSelectedAccount, setOrganization,
    month, months, setSelected, year, back } = usePlanningAmounts(cycle, gaps.data ?? [])
  const amounts = monthlyAmounts(scoped?.values ?? [], account, month)
  const coverage = approvalCoverage(submissions.data, organizationId, scoped?.used_versions)
  return (
    <div className="finance-home planning-home">
      <PlanningCycleStatus cycle={cycle} rows={submissions.data} />
      {submissions.error != null && <p role="alert">회차 제출 현황을 불러오지 못했습니다.</p>}
      <FilterCard label="조회 조건">
        <AmountMonth months={months} month={month} onChange={setSelected} />
        {organizations.length > 0 && <label className="amount-period">조회 조직
          <select value={organizationId} onChange={(event) => setOrganization(event.target.value)}>
            <option value="">전체 조직</option>
            {organizations.map((organization) => <option key={organization} value={organization}>{session.orgName(organization)}</option>)}
          </select>
        </label>}
        {!!accounts.length && <div className="amount-period"><AccountSelect accounts={accounts} value={account} onChange={setSelectedAccount} /></div>}
      </FilterCard>
      <div className="finance-overview">
        <Async state={aggregate}>{() => account
          ? <OverviewStats months={amounts} month={formatMonth(month)} coverage={formatMonth(month) === formatMonth(cycle.collection_cycle_collection_month) ? coverage : undefined} />
          : <p className="amount-note">조회된 계정별 승인 금액이 없습니다.</p>}</Async>
      </div>
      <div className="finance-analysis">
        <Async state={gaps}>{(data) => <TopGaps gaps={data.filter((gap) => formatMonth(gap.periodStart) === formatMonth(month)
          && (!organizationId || gap.organizationId === organizationId))} submissions={submissions.data?.map(({ submission }) => submission) ?? []}
          month={month} back={back} organizationId={organizationId} />}</Async>
        {scoped && account && <MonthlyOverview amounts={amounts} account={account} month={month}
          cycleMonth={formatMonth(cycle.collection_cycle_collection_month)} coverage={coverage} />}
      </div>
      {scoped && <OrganizationTotals aggregate={scoped} account={account} months={monthsThrough(year, Number(formatMonth(month).slice(5)))} period="누계"
        showCycleStatus cycleRows={organizationId ? submissions.data?.filter((row) => row.submission.ledger.organization_id === organizationId) : submissions.data} />}
      {scoped && account && <OrganizationBridge aggregate={scoped} account={account} month={month} />}
      {!organizationId && <AnnualPl cycleId={id} year={cycle.collection_cycle_planning_year} />}
      {scoped && <ApprovedAmounts values={scoped.values} month={month} title="선택 월 계정 상세" />}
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
      link: '갭·소명 보기',
    }
  }
  if (isComparing(row)) return { text: row.comparisonUnavailable ? '갭 비교 결과를 불러오지 못했습니다.' : '갭 비교가 끝나면 소명 필요 여부를 확인할 수 있습니다.', to: version, link: '갭·소명 보기' }
  return { text: isApproved(row) ? '승인되어 전사 집계에 반영됐습니다.' : '지금 할 일이 없습니다.', to: version, link: '갭·소명 보기' }
}

function SubmittedTable({ grid, preferred }: { grid: Grid; preferred: string }) {
  const rows = new Map(grid.rows.map((row) => [row.data_row_id, row]))
  const sheets = new Map(grid.sheets.map((sheet) => [sheet.version_sheet_id, sheet.version_sheet_sheet_name]))
  const amounts = grid.cells.flatMap((cell) => (
    cell.cell_value_period_kind === 'MONTH' && cell.cell_value_value_kind === 'AMOUNT' && cell.cell_value_period_start
      ? [{ cell, period_month: cell.cell_value_period_start, row: rows.get(cell.data_row_id) }] : []
  ))
  const months = monthsOf([...amounts, { period_month: preferred }])
  const { month, setSelected } = useAmountMonth(months, preferred)
  const [valueType, setValueType] = useState('')
  if (!amounts.length) return <Empty title="조회된 월별 금액이 없습니다" />
  const monthEntries = amounts.filter((entry) => formatMonth(entry.period_month) === formatMonth(month))
  const valueTypes = [...new Set(monthEntries.map(({ cell }) => cell.cell_value_value_type).filter((type): type is string => Boolean(type)))]
  const activeType = valueType && valueTypes.includes(valueType) ? valueType : ''
  const visible = activeType ? monthEntries.filter(({ cell }) => cell.cell_value_value_type === activeType) : monthEntries
  const units = [...new Set(visible.map(({ cell }) => label(cell.cell_value_unit_code)).filter(Boolean))]
  const singleUnit = units.length === 1 ? units[0] : ''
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
      {visible.length === 0 && <p className="amount-note">선택한 월의 제출 금액이 없습니다.</p>}
      <div className="table-wrap amount-table submitted-amount-table" tabIndex={0} role="region" aria-label="제출 파일의 월별 금액">
        <table className="data" aria-labelledby="home-submitted">
          <thead><tr><th scope="col">계정 · 원본 위치</th><th scope="col">구분</th><th scope="col" className="num">{singleUnit ? `금액 (${singleUnit})` : '금액'}</th></tr></thead>
          <tbody key={`${month}-${activeType}`}>{visible.map(({ cell, row }) => (
            <tr key={cell.cell_value_id}>
              <th scope="row">{row?.data_row_account_key ?? '계정 미확정'}<small>{sheets.get(row?.version_sheet_id ?? '')} · {cell.cell_value_source_cell}</small></th>
              <td>{label(cell.cell_value_value_type)}</td>
              <td className="num submitted-amount">{formatAmount(cell.cell_value_normalized_value)}{!singleUnit && <> <small>{label(cell.cell_value_unit_code)}</small></>}</td>
            </tr>
          ))}</tbody>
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
        <div><h2 id="home-submitted">이번 회차 제출 금액</h2>{version && <p>{ledgerLabel(row.submission.ledger.ledger_name)} · v{version.document_version_version_no} <Status status={version.document_version_workflow_status} /></p>}</div>
        {id && <Link className="btn" to={`/versions/${id}/recognition`} state={{ back: BACK }}>인식 결과 열기</Link>}
      </header>
      {submitted.length > 1 && <div className="amount-period"><label>제출 원장 <select value={row.submission.target.cycle_target_id} onChange={(event) => setSelected(event.target.value)}>
        {submitted.map(({ submission }) => <option key={submission.target.cycle_target_id} value={submission.target.cycle_target_id}>{ledgerLabel(submission.ledger.ledger_name)}</option>)}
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
              <b>{ledgerLabel(row.submission.ledger.ledger_name)}</b>
              <span>{row.status}</span>
              {row.latest && <Link className="btn" to={`/versions/${row.latest.document_version_id}/gaps`} state={{ back: BACK }}>갭·소명 보기</Link>}
            </li>
            const task = taskOf(row)
            const mine = needsMe(row, false)
            return (
              <li key={key} data-mine={mine ? '' : undefined}>
                <b>{ledgerLabel(row.submission.ledger.ledger_name)}</b>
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
      ? <><OrgHome rows={rows} cycle={cycle} /><SubmittedAmounts rows={rows} preferred={currentMonth()} /></>
      : <NoTargets />}</Async>
  </div>
}

/** 금액은 원장·회차와 함께 표시한다(UI-04·09·12·13). */
export function Home() {
  const cycle = useCurrentCycle()
  const { isPlanning } = useSession()
  const context = cycle && <>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차{cycle.collection_cycle_due_at && <> · 파일 회신 마감 {formatDate(cycle.collection_cycle_due_at)}</>}</>
  return (
    <Page title="업무 홈" purpose={isPlanning ? '검토할 제출과 미제출 건을 확인합니다.' : '이번 회차에 내가 할 일을 확인합니다.'} context={isPlanning ? undefined : context}>
      {cycle
        ? isPlanning ? <PlanningHome key={cycle.collection_cycle_id} cycle={cycle} /> : <OrganizationHome cycle={cycle} />
        : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}
