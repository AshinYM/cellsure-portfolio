import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { api } from '../api/endpoints'
import type { Submission } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Delta, Empty, Page } from '../components/ui'
import { StackBar } from '../components/viz'
import { GAP_KIND, WORKFLOW } from '../domain/codes'
import { formatDate, formatDeltaRate, formatMonth, formatMonthLong } from '../domain/format'
import { reviewPath, toGaps, type Back, type Gap } from './GapAnalysis'
import { isPending, needsMe, remaining, submissionUploadPath, toRow, type Row } from './Submissions'

const BACK: Back = { to: '/home', label: '업무 홈으로 돌아가기' }
/** 업무 홈에 보이는 계획 대비 갭의 수. 전체는 갭 분석에서 본다. */
const TOP_GAPS = 3

const unexplained = (row: Row) => row.gapCells - row.linkedCells
const names = (rows: Row[], detail: (row: Row) => string = () => '') => rows.map((row) => `${row.organization}${detail(row)}`).join(', ')
const isApproved = (row: Row) => row.latest?.document_version_workflow_status === WORKFLOW.APPROVED

function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="panel home-card" aria-label={title}>
      <h2>{title}{note && <small>{note}</small>}</h2>
      {children}
    </section>
  )
}

/** 경영기획이 직접 판단해야 끝나는 일: 검토 요청이 들어온 제출. 화면에서 가장 먼저, 가장 진하게 보인다. */
function ToDecide({ rows }: { rows: Row[] }) {
  return (
    <Card title="내가 판단할 일" note="검토 요청이 들어온 제출">
      {rows.length === 0 && <><p className="muted">검토 요청이 들어온 제출이 없습니다.</p><Link className="more" to="/submissions">제출 현황에서 진행 상태 보기 →</Link></>}
      <ul className="todo">
        {rows.map((row, index) => (
          <li key={row.submission.target.cycle_target_id} data-mine="">
            <b>{row.organization} v{row.latest!.document_version_version_no}</b>
            <span>갭 {row.gapCells}칸 가운데 {row.linkedCells}칸에 소명이 붙었습니다.</span>
            <Link className={index === 0 ? 'btn primary' : 'btn tonal'} to={`/versions/${row.latest!.document_version_id}/gaps`} state={{ back: BACK }} aria-label={`${row.organization} 검토하기`}><Icon name="check" size={14} />검토하기</Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** 조직의 차례라 기다리는 일. 내 차례가 0건이어도 일이 끝난 것처럼 보이지 않게 따로 적는다. */
function Waiting({ rows }: { rows: Row[] }) {
  const writing = rows.filter((row) => isPending(row) && !row.requested)
  const rejected = rows.filter((row) => row.rejection != null)
  const missing = rows.filter((row) => !row.latest)
  const items = [
    { rows: writing, title: '소명 작성 중', detail: names(writing, (row) => ` · 소명이 없는 갭 ${unexplained(row)}칸`), to: '/submissions?status=검토 대기', link: '소명 요청 Ping 보내러 가기' },
    { rows: rejected, title: '반려 후 새 버전 대기', detail: names(rejected), to: '/submissions?status=반려', link: '반려된 제출 보기' },
    { rows: missing, title: '미제출', detail: names(missing), to: '/submissions?status=미제출', link: '미제출 조직 보기' },
  ].filter((item) => item.rows.length > 0)
  return (
    <Card title="조직을 기다리는 일" note="조직 차례인 제출">
      {items.length === 0 && <p className="muted">조직을 기다리는 제출이 없습니다.</p>}
      <ul className="todo">
        {items.map((item) => (
          <li key={item.title}>
            <b>{item.title} {item.rows.length}곳</b>
            <span>{item.detail}</span>
            <Link className="btn" to={item.to}>{item.link}</Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** 보고의 재료: 연초 계획과 가장 크게 벌어진 칸. 누르면 그 칸이 선택된 검토 화면이 열린다. */
function TopGaps({ gaps, submissions }: { gaps: Gap[]; submissions: Submission[] }) {
  const { orgName } = useSession()
  return (
    <Card title="계획 대비 큰 차이" note="연초 계획과 가장 크게 벌어진 칸">
      {gaps.length === 0 && <p className="muted">조회된 계획 대비 갭이 없습니다.</p>}
      <ol className="rank">
        {gaps.slice(0, TOP_GAPS).map((gap) => (
          <li key={gap.id}>
            <Link to={reviewPath(gap, submissions) ?? '/gap-analysis'} state={{ back: BACK }}>
              <span className="what"><b>{orgName(gap.organizationId)} · {gap.account}</b> {formatMonth(gap.periodStart)}</span>
              <span className="num"><Delta value={gap.plan?.delta} /> <small>{gap.unit} · {formatDeltaRate(gap.plan?.rate)}</small></span>
              <span className={gap.reasons.length > 0 ? 'tag ok' : 'tag warn'}>{gap.reasons.length > 0 ? '소명 있음' : '소명 없음'}</span>
            </Link>
          </li>
        ))}
      </ol>
      {gaps.length > 0 && <Link className="more" to={`/gap-analysis?kind=${GAP_KIND.PLAN}`}>계획 대비 갭 {gaps.length}칸 모두 보기 →</Link>}
    </Card>
  )
}

/** 보고에 쓸 숫자가 어디까지 모였는지. 전사 집계는 승인된 숫자만 쓴다. */
function ReportReadiness({ rows }: { rows: Row[] }) {
  const approved = rows.filter(isApproved).length
  const left = rows.length - approved
  return (
    <Card title="보고 준비 상태" note="전사 집계에 쓸 수 있는 숫자">
      <p className="figure">{approved}/{rows.length}<span className="unit">곳 승인</span></p>
      <StackBar label="이번 회차 제출 승인" hideLegend segments={[{ label: '승인', value: approved, tone: 'approved' }, { label: '승인 전', value: left, tone: 'muted' }]} />
      <p className="muted">{left > 0 ? `이번 회차 제출이 승인되지 않은 ${left}곳은 직전 승인본이 있으면 그 숫자로 집계됩니다.` : '모든 조직의 이번 회차 제출이 승인됐습니다.'}</p>
      <Link className="btn" to="/aggregates">전사 집계 열기</Link>
    </Card>
  )
}

function PlanningHome({ submissions, rows, cycleId }: { submissions: Submission[]; rows: Row[]; cycleId: string }) {
  const gaps = useAsync(() => Promise.all([api.gapAnalysis({ collection_cycle_id: cycleId, comparison_kind: GAP_KIND.PLAN }), api.gapAnalysisReasons(cycleId)]), [cycleId])
  const totals = [
    { label: '전체 제출 대상', count: rows.length, to: '/submissions' },
    { label: '검토 요청', count: rows.filter((row) => needsMe(row, true)).length, to: '/submissions?status=mine' },
    { label: '미제출', count: rows.filter((row) => !row.latest).length, to: '/submissions?status=미제출' },
    { label: '승인 완료', count: rows.filter(isApproved).length, to: '/submissions?status=승인' },
  ]
  return (
    <>
      <nav className="cycle-summary" aria-label="회차 업무 요약">
        {totals.map(({ label, count, to }) => (
          <Link key={to} to={to}><span>{label}</span><strong>{count}<small>건</small></strong></Link>
        ))}
      </nav>
      <div className="home">
        {/* 왼쪽은 내가 보고 판단하는 것, 오른쪽은 남이 움직여야 하는 것과 그 결과다. */}
        <div>
          <ToDecide rows={rows.filter((row) => needsMe(row, true))} />
          <Async state={gaps}>{([overview, reasons]) => <TopGaps gaps={toGaps(overview, reasons)} submissions={submissions} />}</Async>
        </div>
        <div>
          <Waiting rows={rows} />
          <ReportReadiness rows={rows} />
        </div>
      </div>
    </>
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

function OrgHome({ rows }: { rows: Row[] }) {
  // 진한 채움은 가장 먼저 할 일 하나에만 쓴다.
  const first = rows.find((row) => needsMe(row, false))
  return (
    <div className="home single">
      <Card title="내가 할 일" note="내 조직의 이번 회차 제출">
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
      </Card>
    </div>
  )
}

/** 지금 상황 한마디. 내 차례가 몇 건인지 먼저 말하고, 0건이어도 남은 일을 이어서 말한다. */
function situation(rows: Row[], isPlanning: boolean): string {
  const mine = rows.filter((row) => needsMe(row, isPlanning)).length
  if (!isPlanning) return mine > 0 ? `지금 할 일이 ${mine}건 있습니다.` : '지금 할 일이 없습니다.'
  return `${mine > 0 ? `검토를 기다리는 제출이 ${mine}건 있습니다.` : '검토를 기다리는 제출은 없습니다.'} ${remaining(rows)}`
}

/** 업무 홈. 매일 들어와서 "지금 무엇부터 할지"를 먼저 보는 화면이다. 화면 명세에 없는 화면이다(제출 현황 UI-09의 자료를 할 일 순서로 다시 묶었다). */
export function Home() {
  const cycle = useCurrentCycle()
  const { isPlanning, orgName, orgMembers } = useSession()
  const cycleId = cycle?.collection_cycle_id
  const state = useAsync(() => (cycleId ? api.submissions(cycleId) : Promise.resolve([])), [cycleId])
  return (
    <Page title="업무 홈" purpose={isPlanning ? '제출 현황과 계획 대비 차이를 확인하고 검토 요청을 처리합니다.' : '내 조직이 이번 회차에 지금 무엇을 해야 하는지 봅니다.'}>
      {cycle ? <Async state={state}>
        {(submissions) => {
          const rows = submissions.map((s) => toRow(s, orgName(s.ledger.organization_id), orgMembers(s.ledger.organization_id)))
          if (!rows.length) return <Empty title="이 회차의 제출 대상이 없습니다"><Link to="/submissions">제출 현황 보기</Link></Empty>
          return (
            <>
              <section className="cycle-heading" role="status" aria-label="지금 상황">
                <h2>{formatMonthLong(cycle.collection_cycle_collection_month)} 마감{cycle.collection_cycle_due_at && <span className="muted"> 마감일 {formatDate(cycle.collection_cycle_due_at)}</span>}</h2>
                <p>{situation(rows, isPlanning)}</p>
              </section>
              {isPlanning ? <PlanningHome submissions={submissions} rows={rows} cycleId={cycle.collection_cycle_id} /> : <OrgHome rows={rows} />}
            </>
          )
        }}
      </Async> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}
