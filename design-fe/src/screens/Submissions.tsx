import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { Submission } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession, type OrgMember } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Dialog, Empty, Guide, Page, Status, useAction, useToast } from '../components/ui'
import { Progress, StackBar, Stat, Stats, type Segment } from '../components/viz'
import { label, REVIEW_ACTION, WORKFLOW, workflowView } from '../domain/codes'
import { formatDateTime, formatMonthLong } from '../domain/format'

export type Row = {
  submission: Submission
  organization: string
  /** 책임 정·부. 경영기획에게만 보인다 */
  members: OrgMember[]
  latest: Submission['versions'][number] | undefined
  status: string
  requested: boolean
  gapCells: number
  linkedCells: number
  currentNo: number | undefined
  rejection: string | null
  lastNotice: string
}

export function toRow(submission: Submission, organization: string, members: OrgMember[]): Row {
  const latest = submission.versions.at(-1)
  const latestEvents = submission.review_events.filter((e) => e.document_version_id === latest?.document_version_id)
  const cellOfGap = new Map(submission.gaps.map((g) => [g.gap_cell_id, g.current_cell_value_id]))
  const linked = new Set(submission.reasons.flatMap((r) => r.links.map((l) => cellOfGap.get(l.gap_cell_id))))
  const currentEvent = submission.review_events.find((e) => e.review_event_id === submission.ledger.current_review_event_id)
  const notice = [...submission.notifications].sort((a, b) => a.notification_scheduled_at.localeCompare(b.notification_scheduled_at)).at(-1)
  return {
    submission, organization, members, latest,
    status: workflowView(latest?.document_version_workflow_status, latest != null).label,
    requested: latestEvents.some((e) => e.review_event_action === REVIEW_ACTION.SUBMIT),
    gapCells: new Set(cellOfGap.values()).size,
    linkedCells: linked.size,
    currentNo: submission.versions.find((v) => v.document_version_id === currentEvent?.document_version_id)?.document_version_version_no,
    rejection: latest?.document_version_workflow_status === WORKFLOW.REJECTED ? (latestEvents.filter((e) => e.review_event_action === REVIEW_ACTION.REJECT).at(-1)?.review_event_review_comment ?? null) : null,
    lastNotice: notice ? `${label(notice.notification_kind)} ${notice.notification_status === 'FAILED' ? '발송 실패' : formatDateTime(notice.notification_sent_at ?? notice.notification_scheduled_at)}` : '—',
  }
}

export const isPending = (row: Row) => row.latest?.document_version_workflow_status === WORKFLOW.PENDING

function reasonProgress(row: Row): string {
  if (!isPending(row)) return '—'
  return row.requested ? '검토 요청 완료' : '작성 중'
}

/** 지금 어느 단계이고 누구 차례인지. 상태 배지만으로는 "검토 대기인데 왜 내 할 일이 아닌지"가 보이지 않아 한 줄로 풀어 적는다. */
function stageOf(row: Row): string {
  if (!row.latest) return '파일을 기다리는 중 · 조직 차례'
  if (row.rejection != null) return '새 버전을 기다리는 중 · 조직 차례'
  if (isPending(row)) return row.requested ? '검토 요청됨 · 경영기획 차례' : '소명 작성 중 · 조직 차례'
  return row.latest.document_version_workflow_status === WORKFLOW.APPROVED ? '전사 집계에 반영됨' : '—'
}

/** 지금 이 사람이 처리할 줄인지. 경영기획은 검토 요청이 들어온 제출, 조직 담당자는 소명을 써야 하거나 반려된 제출이다. */
export function needsMe(row: Row, isPlanning: boolean): boolean {
  if (isPlanning) return isPending(row) && row.requested
  return (isPending(row) && !row.requested) || row.rejection != null || !row.latest
}

/** 내 차례가 아닌 채 남아 있는 일을 한 문장으로. 내 차례가 0건이어도 일이 끝난 것처럼 보이지 않게 한다. 없으면 빈 글. */
export function remaining(rows: Row[]): string {
  const count = (test: (row: Row) => boolean) => rows.filter(test).length
  const parts = [
    [count((row) => !row.latest), '아직 파일을 내지 않은 조직이'],
    [count((row) => isPending(row) && !row.requested), '소명을 쓰는 중인 조직이'],
    [count((row) => row.rejection != null), '반려 뒤 새 버전을 기다리는 조직이'],
  ].filter(([n]) => (n as number) > 0).map(([n, text]) => `${text} ${n}곳`)
  return parts.length > 0 ? `${parts.join(', ')}입니다.` : ''
}

const MINE = 'mine'
type Filter = { status: string; organizationId: string; reason: string; query: string }
const NO_FILTER: Filter = { status: '', organizationId: '', reason: '', query: '' }
const STATUSES = ['검토 대기', '반려', '승인', '대체됨', '미제출']
const REASON_STAGES = ['작성 중', '검토 요청 완료']
const memberText = (members: OrgMember[]) => members.map((m) => `${label(m.responsibility).replace('책임 ', '')} ${m.name}`).join(' · ')

function matches(row: Row, filter: Filter, isPlanning: boolean): boolean {
  const query = filter.query.trim().toLowerCase()
  const haystack = [row.organization, row.submission.ledger.ledger_name, ...row.members.map((m) => m.name)].join(' ').toLowerCase()
  return (!filter.status || (filter.status === MINE ? needsMe(row, isPlanning) : row.status === filter.status))
    && (!filter.organizationId || row.submission.ledger.organization_id === filter.organizationId)
    && (!filter.reason || reasonProgress(row) === filter.reason)
    && (!query || haystack.includes(query))
}

type FilterProps = { rows: Row[]; filter: Filter; onChange: (next: Filter) => void; isPlanning: boolean }

/** 상태별 건수가 붙은 구분 단추. 지금 상황의 요약이면서 필터다. "내 차례"가 맨 앞에 온다. */
function StatusTabs({ rows, filter, onChange, isPlanning }: FilterProps) {
  const mine = rows.filter((row) => needsMe(row, isPlanning)).length
  const tabs = [
    { key: '', text: '전체', count: rows.length },
    { key: MINE, text: '내 차례', count: mine },
    ...STATUSES.map((status) => ({ key: status, text: status === '미제출' ? '미제출만 보기' : status, count: rows.filter((row) => row.status === status).length })).filter((tab) => tab.count > 0),
  ]
  return (
    <div className="seg" role="group" aria-label="상태로 좁히기">
      {tabs.map((tab) => (
        <button key={tab.key} type="button" aria-pressed={filter.status === tab.key} data-mine={tab.key === MINE && tab.count > 0 ? '' : undefined} onClick={() => onChange({ ...filter, status: tab.key })}>
          {tab.text} <span className="count">{tab.count}</span>
        </button>
      ))}
    </div>
  )
}

function Filters({ rows, filter, onChange, isPlanning }: FilterProps) {
  const { organizations } = useSession()
  const set = (key: keyof Filter) => (event: { target: { value: string } }) => onChange({ ...filter, [key]: event.target.value })
  return (
    <div className="filters">
      <StatusTabs rows={rows} filter={filter} onChange={onChange} isPlanning={isPlanning} />
      {isPlanning && (
        <label className="grow">조직
          <select value={filter.organizationId} onChange={set('organizationId')}>
            <option value="">전체</option>
            {organizations.map((o) => <option key={o.organization_id} value={o.organization_id}>{o.organization_name}</option>)}
          </select>
        </label>
      )}
      <label className={isPlanning ? undefined : 'grow'}>소명
        <select value={filter.reason} onChange={set('reason')}>
          <option value="">전체</option>
          {REASON_STAGES.map((s) => <option key={s}>{s}</option>)}
        </select>
      </label>
      <label>검색
        <input type="search" value={filter.query} onChange={set('query')} placeholder={isPlanning ? '조직, 원장, 담당자' : '조직, 원장'} />
      </label>
    </div>
  )
}

export function submissionUploadPath({ ledger, target }: Submission): string {
  const query = new URLSearchParams({ ledger: ledger.ledger_id })
  if (ledger.plan_review_event_id != null) {
    query.set('cycle', target.collection_cycle_id)
    query.set('target', target.cycle_target_id)
  }
  return `/upload?${query}`
}

function RowActions({ row, isPlanning, onPing }: { row: Row; isPlanning: boolean; onPing: (row: Row) => void }) {
  if (!row.latest) return isPlanning ? <span className="muted">파일 없음</span> : <Link className="btn tonal" to={submissionUploadPath(row.submission)}>업로드</Link>
  const versionPath = `/versions/${row.latest.document_version_id}`
  if (isPlanning) {
    if (!isPending(row)) return <Link className="btn" to={`${versionPath}/gaps`}>버전 열기</Link>
    // 검토 요청이 들어온 제출만 옅은 그린으로 강조한다(진한 채움은 화면의 주 동작 하나에만 쓴다). 조직이 쓰는 중이면 들여다보기와 재촉(Ping)만 있다.
    if (row.requested) return <Link className="btn tonal" to={`${versionPath}/gaps`}><Icon name="check" size={14} />검토하기</Link>
    // 소명이 빠진 갭이 있을 때만 재촉(Ping)을 권한다. 갭이 없거나 모두 소명이 붙었으면 조직이 검토를 요청하기만 하면 된다.
    return (
      <span className="row-actions">
        <Link className="btn" to={`${versionPath}/gaps`}>갭·소명 보기</Link>
        {row.gapCells > row.linkedCells && <button type="button" className="btn" onClick={() => onPing(row)}><Icon name="send" size={14} />소명 요청 Ping</button>}
      </span>
    )
  }
  if (row.rejection != null) return <Link className="btn tonal" to={submissionUploadPath(row.submission)}>새 버전 올리기</Link>
  return <Link className={isPending(row) && !row.requested ? 'btn tonal' : 'btn'} to={`${versionPath}/gaps`}>{isPending(row) ? '소명 작성' : '버전 열기'}</Link>
}

/** 제출 현황(UI-09). 조직별 제출을 한 표로 보고, 내가 처리할 줄을 먼저 눈에 띄게 한다. */
export function Submissions() {
  const cycle = useCurrentCycle()
  const { isPlanning, orgName, orgMembers } = useSession()
  const [params] = useSearchParams()
  // 업무 홈에서 "미제출 조직 보기"처럼 좁힌 채로 들어올 수 있다.
  const [filter, setFilter] = useState(() => ({ ...NO_FILTER, status: params.get('status') ?? '' }))
  const [pingTarget, setPingTarget] = useState<Row | null>(null)
  const ping = useAction()
  const notify = useToast()
  const state = useAsync(() => (cycle ? api.submissions(cycle.collection_cycle_id) : Promise.resolve([])), [cycle?.collection_cycle_id])

  const sendPing = () => ping.run(async () => {
    const sent = await api.ping({ document_version_id: pingTarget!.latest!.document_version_id })
    notify(`${pingTarget!.organization} 책임 정·부 ${sent.length}명에게 Ping을 보냈습니다.`)
    setPingTarget(null)
    state.reload()
  })

  return (
    <Page title="제출 현황" context={cycle && `${formatMonthLong(cycle.collection_cycle_collection_month)} 회차`}>
      {cycle ? <Async state={state}>
        {(submissions) => {
          const rows = submissions.map((s) => toRow(s, orgName(s.ledger.organization_id), orgMembers(s.ledger.organization_id)))
          if (rows.length === 0) return <Empty title="이 회차의 제출 대상이 없습니다" />
          return (
            <>
              <Summary rows={rows} isPlanning={isPlanning} />
              <Filters rows={rows} filter={filter} onChange={setFilter} isPlanning={isPlanning} />
              {filter.status === MINE && !rows.some((row) => needsMe(row, isPlanning)) ? (
                <Guide label="안내" actions={<button type="button" className="btn" onClick={() => setFilter(NO_FILTER)}>전체 제출 보기</button>}>
                  <p><b>{isPlanning ? '검토 요청이 들어온 제출이 없습니다.' : '지금 처리할 제출이 없습니다.'}</b></p>
                  {isPlanning && <p>{remaining(rows)}</p>}
                </Guide>
              ) : <SubmissionTable rows={rows.filter((row) => matches(row, filter, isPlanning))} isPlanning={isPlanning} onPing={setPingTarget} />}
            </>
          )
        }}
      </Async> : <Empty title={isPlanning ? '등록된 회차가 없습니다' : '조회할 수 있는 회차가 없습니다'} />}
      {pingTarget && (
        <Dialog title={`${pingTarget.organization}에 Ping을 보냅니다`} onClose={() => setPingTarget(null)} actions={<button type="button" className="btn primary" disabled={ping.busy} onClick={sendPing}>{ping.busy ? '보내는 중…' : 'Ping 보내기'}</button>}>
          <p>{pingTarget.organization} 책임 정·부 가운데 Ping 수신으로 설정된 사람에게 소명 요청 메일을 보냅니다.</p>
          {ping.error && <p className="form-error" role="alert">{ping.error}</p>}
        </Dialog>
      )}
    </Page>
  )
}

const TONE: Record<string, Segment['tone']> = { '승인': 'approved', '검토 대기': 'pending', '반려': 'rejected' }

/** 요약 지표: 내 차례가 몇 건인지, 제출이 어디까지 왔는지, 갭 칸 가운데 소명이 얼마나 붙었는지. */
function Summary({ rows, isPlanning }: { rows: Row[]; isPlanning: boolean }) {
  const mine = rows.filter((row) => needsMe(row, isPlanning)).length
  const submitted = rows.filter((row) => row.latest).length
  const [gapCells, linkedCells] = [rows.reduce((sum, row) => sum + row.gapCells, 0), rows.reduce((sum, row) => sum + row.linkedCells, 0)]
  const actionNote = isPlanning ? '검토 요청 접수' : '소명을 쓰거나 새 버전을 올려야 하는 제출입니다.'
  return (
    <Stats>
      <Stat label="내 차례" value={mine} unit="건" tone={mine > 0 ? 'brand' : undefined} note={mine > 0 ? actionNote : undefined} />
      <Stat label="제출 진행" value={`${submitted}/${rows.length}`} unit="건">
        <StackBar label="제출 진행" segments={STATUSES.map((status) => ({ label: status, value: rows.filter((row) => row.status === status).length, tone: TONE[status] ?? 'muted' }))} />
      </Stat>
      <Stat label="소명 연결" value={`${linkedCells}/${gapCells}`} unit="칸" note="소명 있는 칸 / 전체 갭">
        <Progress ratio={gapCells > 0 ? linkedCells / gapCells : 0} />
      </Stat>
    </Stats>
  )
}

function SubmissionTable({ rows, isPlanning, onPing }: { rows: Row[]; isPlanning: boolean; onPing: (row: Row) => void }) {
  if (rows.length === 0) return <Empty title="조건에 맞는 제출이 없습니다" />
  const orderedRows = isPlanning ? rows.toSorted((a, b) => Number(needsMe(b, true)) - Number(needsMe(a, true))) : rows
  return (
    <div className="table-wrap">
      <table className="data actions-last submission-table" aria-label="회차별 제출 현황">
        <thead>
          <tr><th>조직</th>{isPlanning && <th>책임 정·부</th>}<th>원장 · 최신 버전</th><th>진행</th><th>소명 연결 / 갭 셀</th><th>최근 알림</th><th>할 일</th></tr>
        </thead>
        <tbody>
          {orderedRows.map((row) => (
            <Rows key={row.submission.target.cycle_target_id} row={row} attention={needsMe(row, isPlanning)} showMembers={isPlanning}>
              <RowActions row={row} isPlanning={isPlanning} onPing={onPing} />
            </Rows>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Rows({ row, attention, showMembers, children }: { row: Row; attention: boolean; showMembers: boolean; children: React.ReactNode }) {
  const { latest, submission } = row
  return (
    <>
      <tr className={attention ? 'attention' : undefined}>
        <th scope="row">{row.organization}</th>
        {showMembers && <td className="muted wrap" data-label="책임 정·부">{memberText(row.members) || '—'}</td>}
        <td data-label="원장 · 최신 버전">
          <Link to={`/ledgers/${submission.ledger.ledger_id}`}>{submission.ledger.ledger_name}</Link> {latest && <span className="tag">v{latest.document_version_version_no}</span>}
          <small>현재 반영 {row.currentNo ? `v${row.currentNo}` : submission.ledger.current_review_event_id != null ? '이전 승인본' : '없음'}</small>
        </td>
        <td data-label="진행"><Status status={latest?.document_version_workflow_status} hasVersion={latest != null} /><small style={{ marginTop: 3 }}>{stageOf(row)}</small></td>
        <td data-label="소명 연결">{latest && row.gapCells > 0 ? <><span className="meter" aria-hidden="true"><i style={{ width: `${(row.linkedCells / row.gapCells) * 100}%` }} /></span>{row.linkedCells} / {row.gapCells}칸</> : <span className="muted">{latest ? '갭 없음' : '—'}</span>}</td>
        <td className="muted" data-label="최근 알림">{row.lastNotice}</td>
        <td>{children}</td>
      </tr>
      {row.rejection != null && <tr className="note"><td colSpan={showMembers ? 7 : 6}>반려 사유 · {row.rejection}</td></tr>}
    </>
  )
}
