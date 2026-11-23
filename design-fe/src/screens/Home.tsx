import { useId, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { Cycle, Grid, Submission } from '../api/schema'
import { useAsync, type AsyncState } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Delta, Empty, Page, Status } from '../components/ui'
import { Progress } from '../components/viz'
import { GAP_KIND, label, WORKFLOW } from '../domain/codes'
import { formatAmount, formatDate, formatDateTime, formatDeltaRate, formatMonth, formatMonthLong } from '../domain/format'
import { reviewPath, toGaps, type Back, type Gap } from './GapAnalysis'
import { isPending, needsMe, submissionUploadPath, toRow, type Row } from './Submissions'
import { ApprovedAmounts, monthsOf } from './aggregateShared'

const BACK: Back = { to: '/home', label: '업무 홈으로 돌아가기' }
const PLAN_GAP_LIMIT = 5
const unexplained = (row: Row) => row.gapCells - row.linkedCells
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

function EmptyPlanGaps({ submissions }: { submissions: Submission[] }) {
  const status = useAsync(async () => {
    const versions = submissions.flatMap(({ versions }) => versions.slice(-1))
    // 회차 목록에는 기준을 넘은 갭만 있어, 0건인 비교의 실행 여부는 버전별로 확인한다.
    const views = await Promise.all(versions.map(({ document_version_id }) => api.gaps(document_version_id)))
    const completed = views.filter(({ comparisons }) => comparisons.some((c) => c.gap_comparison_comparison_kind === GAP_KIND.PLAN)).length
    return { completed, total: versions.length }
  }, [submissions])
  return <Async state={status}>{({ completed, total }) => (
    <div className="amount-note">
      {completed === 0 ? <>
        <strong>아직 계산 전</strong>
        <p>{total === 0 ? '이번 회차에 제출된 파일이 없습니다.' : '최신 제출본에 계획 대비 비교 기록이 없습니다.'}</p>
      </> : completed < total ? <>
        <strong>일부 제출본 계산 전</strong>
        <p>최신 제출본 {total}건 중 {completed}건의 계획 대비 비교가 끝났습니다.</p>
      </> : <strong>계산 완료 · 기준 초과 갭 0건</strong>}
    </div>
  )}</Async>
}

function TopGaps({ gaps, submissions, month, back, children }: { gaps: Gap[]; submissions: Submission[]; month: string; back: Back; children: ReactNode }) {
  const { orgName } = useSession()
  const analysis = `/gap-analysis?kind=${GAP_KIND.PLAN}&month=${formatMonth(month)}`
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
      {gaps.length === 0 ? children : (
        <div className="table-wrap amount-table variance-table" tabIndex={0} role="region" aria-label="계획과 제출값 비교">
          <table className="data" aria-labelledby="home-variance">
            <thead><tr><th scope="col">계정 · 원본</th><th scope="col" className="num">계획</th><th scope="col" className="num">제출</th><th scope="col" className="num">차이</th></tr></thead>
            <tbody>{topGaps.map((gap, index) => (
              <tr key={gap.id} data-largest={index === 0 || undefined}>
                <th scope="row"><Link to={reviewPath(gap, submissions) ?? `${analysis}&gap=${encodeURIComponent(gap.id)}`} state={{ back }}>{gap.account}<small>{orgName(gap.organizationId)} · {formatMonth(gap.periodStart)} · {gap.address}</small></Link><small>소명 {gap.reasons.length ? '있음' : '없음'}</small></th>
                <td className="num">{formatAmount(gap.plan?.baseline)}</td>
                <td className="num">{gap.removed ? '없어진 줄' : formatAmount(gap.current)}</td>
                <td className="num">
                  <Delta value={gap.plan?.delta} />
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

function CycleTaskList({ rows, back }: { rows: Row[]; back: Back }) {
  if (!rows.length) return <NoTargets />

  const organizations = new Map(rows.map(({ submission, organization }) => [submission.ledger.organization_id, organization]))
  const missing = new Map<string, number>()
  for (const { latest, submission: { ledger } } of rows) {
    if (!latest) missing.set(ledger.organization_id, (missing.get(ledger.organization_id) ?? 0) + 1)
  }
  const submitted = organizations.size - missing.size
  const reviews = rows.filter((row) => needsMe(row, true))
  return (
    <>
      <div className="cycle-task-progress">
        <p><strong>{organizations.size}곳 중 {submitted}곳 제출</strong></p>
        <Progress ratio={submitted / organizations.size} />
      </div>
      <div className="cycle-reviews">
        <Link className="cycle-review-summary" to="/submissions?status=mine"><span>검토 요청</span>{' '}<strong>{reviews.length}건</strong><Icon name="chevron-right" size={16} /></Link>
        {reviews.length > 0 && <ul className="cycle-task-list review-queue">{reviews.map((row) => {
          const version = row.latest!
          return <li key={row.submission.target.cycle_target_id}>
            <Link to={`/versions/${version.document_version_id}/gaps`} state={{ back }} aria-label={`${row.organization} 검토하기`}>
              <span><b>{row.organization}</b><small>{row.submission.ledger.ledger_name}</small><small>v{version.document_version_version_no} · 소명 {row.linkedCells}/{row.gapCells}칸</small></span>
              <span className="review-queue-action">검토하기 <Icon name="chevron-right" size={16} /></span>
            </Link>
          </li>
        })}</ul>}
      </div>
      {missing.size > 0 && <div>
        <div className="cycle-task-heading">
          <h3>미제출 조직</h3>
          <Link to="/submissions?status=미제출">미제출만 보기</Link>
        </div>
        <ul className="cycle-task-list missing-organizations">{Array.from(missing, ([id, count]) => (
          <li key={id}><span>{organizations.get(id)}</span><span>{count === 1 ? '파일 대기' : `파일 ${count}건 대기`}</span></li>
        ))}</ul>
      </div>}
      <div className="queue-footer">
        <Link to="/submissions">전체 제출 현황</Link>
      </div>
    </>
  )
}

function CycleTasks({ cycle, state, rows, back }: { cycle: Cycle; state: AsyncState<Submission[]>; rows: Row[]; back: Back }) {
  const due = cycle.collection_cycle_due_at
  return (
    <section className="home-section" aria-labelledby="home-cycle-tasks">
      <header className="home-section-head">
        <div>
          <h2 id="home-cycle-tasks">이번 회차 할 일</h2>
          <p>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차{due && <> · 마감 <time dateTime={due}>{formatDateTime(due)}</time></>}</p>
        </div>
      </header>
      <Async state={state}>{() => <CycleTaskList rows={rows} back={back} />}</Async>
    </section>
  )
}

function PlanningHome({ cycle }: { cycle: Cycle }) {
  const { orgName, orgMembers } = useSession()
  const [params] = useSearchParams()
  const id = cycle.collection_cycle_id
  const aggregate = useAsync(() => api.aggregates(id), [id])
  const gaps = useAsync(async () => {
    const [overview, reasons] = await Promise.all([api.gapAnalysis({ collection_cycle_id: id, comparison_kind: GAP_KIND.PLAN }), api.gapAnalysisReasons(id)])
    return toGaps(overview, reasons).filter((gap) => gap.plan && gap.periodKind === 'MONTH' && gap.valueKind === 'AMOUNT')
  }, [id])
  const submissions = useAsync(() => api.submissions(id), [id])
  const preferred = cycle.collection_cycle_collection_month
  const availableMonths = monthsOf([
    ...(aggregate.data?.values ?? []).map(({ period_month }) => ({ period_month: `${formatMonth(period_month)}-01` })),
    ...(gaps.data ?? []).flatMap(({ periodStart }) => periodStart ? [{ period_month: `${formatMonth(periodStart)}-01` }] : []),
  ])
  const months = availableMonths.length ? availableMonths : [preferred]
  const { month, defaultMonth, setSelected } = useAmountMonth(months, preferred, params.get('month') ?? '')
  const back = month === defaultMonth ? BACK : { ...BACK, to: `/home?month=${formatMonth(month)}` }
  const rows = (submissions.data ?? []).map((submission) => toRow(submission, orgName(submission.ledger.organization_id), orgMembers(submission.ledger.organization_id)))
  return (
    <div className="finance-home planning-home">
      <AmountMonth months={months} month={month} onChange={setSelected} />
      <aside className="finance-review">
        <CycleTasks cycle={cycle} state={submissions} rows={rows} back={back} />
      </aside>
      <div className="finance-analysis">
        <Async state={aggregate}>{({ values }) => <ApprovedAmounts values={values} month={month} title="계정별 전사 추정" />}</Async>
        <Async state={gaps}>{(data) => (
          <TopGaps gaps={data.filter((gap) => formatMonth(gap.periodStart) === formatMonth(month))} submissions={submissions.data ?? []} month={month} back={back}>
            <Async state={submissions}>{(items) => <EmptyPlanGaps submissions={items} />}</Async>
          </TopGaps>
        )}</Async>
      </div>
    </div>
  )
}

/** 조직 담당자의 한 줄: 지금 상태를 문장으로, 다음 행동 하나를 단추로. */
function taskOf(row: Row): { text: ReactNode; to: string; link: string } {
  if (!row.latest) return { text: '이번 회차 파일을 아직 내지 않았습니다.', to: submissionUploadPath(row.submission), link: '업로드' }
  const version = `/versions/${row.latest.document_version_id}/gaps`
  if (row.rejection != null) return { text: <>반려되었습니다. 엑셀을 고쳐 새 버전으로 올리세요. <span className="warn">반려 사유 · {row.rejection}</span></>, to: submissionUploadPath(row.submission), link: '새 버전 올리기' }
  if (isPending(row) && !row.requested) return { text: unexplained(row) > 0 ? `소명이 없는 갭이 ${unexplained(row)}칸 남았습니다. 이유를 적고 검토를 요청하세요.` : '모든 갭에 소명을 썼습니다. 검토를 요청하세요.', to: version, link: '소명 작성' }
  if (isPending(row)) return { text: '검토를 요청했습니다. 경영기획의 판단을 기다립니다.', to: version, link: '버전 열기' }
  return { text: isApproved(row) ? '승인되어 전사 집계에 반영됐습니다.' : '지금 할 일이 없습니다.', to: version, link: '버전 열기' }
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
  if (!amounts.length) return <Empty title="조회된 월별 금액이 없습니다" />
  return (
    <>
      <AmountMonth months={months} month={month} onChange={setSelected} />
      <div className="table-wrap amount-table" tabIndex={0} role="region" aria-label="제출 파일의 월별 금액">
        <table className="data" aria-labelledby="home-submitted">
          <thead><tr><th scope="col">계정 · 원본 위치</th><th scope="col">구분</th><th scope="col" className="num amount-focus">금액</th></tr></thead>
          <tbody key={month}>{amounts.filter((entry) => entry.period_month === month).map(({ cell, row }) => (
            <tr key={cell.cell_value_id}>
              <th scope="row">{row?.data_row_account_key ?? '계정 미확정'}<small>{sheets.get(row?.version_sheet_id ?? '')} · {cell.cell_value_source_cell}</small></th>
              <td>{label(cell.cell_value_value_type)}</td>
              <td className="num amount-focus">{formatAmount(cell.cell_value_normalized_value)} <small>{cell.cell_value_unit_code}</small></td>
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

function OrgHome({ rows }: { rows: Row[] }) {
  // 진한 채움은 가장 먼저 할 일 하나에만 쓴다.
  const first = rows.find((row) => needsMe(row, false))
  return (
    <section className="home-section panel" aria-label="내가 할 일">
      <h2>내가 할 일</h2>
        <ul className="todo">
          {rows.map((row) => {
            const task = taskOf(row)
            const mine = needsMe(row, false)
            return (
              <li key={row.submission.target.cycle_target_id} data-mine={mine ? '' : undefined}>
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
  return <Empty title="이 회차의 제출 대상이 없습니다"><Link to="/submissions">제출 현황 보기</Link></Empty>
}

function OrganizationHome({ cycle }: { cycle: Cycle }) {
  const { orgName, orgMembers } = useSession()
  const id = cycle.collection_cycle_id
  const state = useAsync(() => api.submissions(id), [id])
  return <div className="finance-home">
    <Async state={state}>{(submissions) => {
      const rows = submissions.map((submission) => toRow(submission, orgName(submission.ledger.organization_id), orgMembers(submission.ledger.organization_id)))
      return rows.length ? <><SubmittedAmounts rows={rows} preferred={cycle.collection_cycle_collection_month} /><OrgHome rows={rows} /></> : <NoTargets />
    }}</Async>
  </div>
}

/** 금액은 원장·회차와 함께 표시한다(UI-04·09·12·13). */
export function Home() {
  const cycle = useCurrentCycle()
  const { isPlanning } = useSession()
  const context = !isPlanning && cycle && <>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차{cycle.collection_cycle_due_at && <> · 마감 {formatDate(cycle.collection_cycle_due_at)}</>}</>
  return (
    <Page title="업무 홈" context={context}>
      {cycle
        ? isPlanning ? <PlanningHome key={cycle.collection_cycle_id} cycle={cycle} /> : <OrganizationHome cycle={cycle} />
        : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}
