import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { errorMessage } from '../api/client'
import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession, type OrgMember } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Dialog, Empty, Guide, Page, Status, useAction, useToast } from '../components/ui'
import { Progress, StackBar, Stat, Stats, type Segment } from '../components/viz'
import { label, WORKFLOW } from '../domain/codes'
import { formatMonthLong } from '../domain/format'
import { isResubmittable, QUEUE_LABEL, REASON_PENDING_LABEL } from '../domain/reviewStage'
import { isInQueue, isReasonPending, needsMe, submissionUploadPath, toRow, type Row } from '../domain/submissions'
import { pendingBaselines } from './pendingBaselines'


/** 최신 반려본에 기준 초과 갭이 있어 소명을 보완해 같은 버전으로 재요청할 수 있는 줄(FN-RS-02·FN-RV-03). 제출 대상의 마지막 버전이 최신이다. */
const isResubmittableRow = (row: Row) => isResubmittable(row.latest, row.submission.versions, row.submission.gaps)

function reasonProgress(row: Row): string {
  if (isReasonPending(row)) return REASON_PENDING_LABEL
  if (isInQueue(row)) return QUEUE_LABEL
  return '—'
}

/** 지금 어느 단계이고 누구 차례인지. 상태 배지만으로는 "검토 대기인데 왜 내 할 일이 아닌지"가 보이지 않아 한 줄로 풀어 적는다. */
function stageOf(row: Row): string {
  if (!row.latest) return '파일을 기다리는 중 · 조직 차례'
  if (row.rejection != null) return isResubmittableRow(row) ? '반려 · 조직 차례' : '새 버전을 기다리는 중 · 조직 차례'
  if (isReasonPending(row)) return `${REASON_PENDING_LABEL} · 조직 차례`
  if (isInQueue(row)) return row.requested ? '검토 요청됨 · 경영기획 차례' : `${QUEUE_LABEL} · 경영기획 차례`
  return row.latest.document_version_workflow_status === WORKFLOW.APPROVED ? '전사 집계에 반영됨' : '—'
}

/** 내 차례가 아닌 채 남아 있는 일을 한 문장으로. 내 차례가 0건이어도 일이 끝난 것처럼 보이지 않게 한다. 없으면 빈 글. */
export function remaining(rows: Row[]): string {
  const count = (test: (row: Row) => boolean) => rows.filter(test).length
  const parts = [
    [count((row) => !row.latest), '아직 파일을 내지 않은 조직이'],
    [count(isReasonPending), `${REASON_PENDING_LABEL}인 조직이`],
    [count((row) => row.rejection != null), '반려 뒤 소명 보완이나 새 버전을 기다리는 조직이'],
  ].filter(([n]) => (n as number) > 0).map(([n, text]) => `${text} ${n}곳`)
  return parts.length > 0 ? `${parts.join(', ')}입니다.` : ''
}

const MINE = 'mine'
type Filter = { status: string; organizationId: string; reason: string; query: string }
const NO_FILTER: Filter = { status: '', organizationId: '', reason: '', query: '' }
const STATUSES = ['검토 대기', '반려', '승인', '대체됨', '미제출']
const REASON_STAGES = [REASON_PENDING_LABEL, QUEUE_LABEL]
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
    ...STATUSES.map((status) => ({ key: status, text: status, count: rows.filter((row) => row.status === status).length })).filter((tab) => tab.count > 0),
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

/** 회차 없는 연초 기준선은 회차 제출 목록에 없지만 검토 큐다. 경영기획이 놓치지 않게 따로 알린다. */
function BaselineNotice() {
  const { orgName } = useSession()
  const state = useAsync(pendingBaselines, [])
  if (state.error != null) return <p className="muted" role="alert">연초 기준선 검토 대기를 불러오지 못했습니다. {errorMessage(state.error)}</p>
  const baselines = state.data ?? []
  if (baselines.length === 0) return null
  return (
    <Banner tone="info">
      회차 없는 연초 기준선 {baselines.length}건이 {QUEUE_LABEL}에 있습니다.{' '}
      {baselines.map(({ ledger, version }) => (
        <Link key={version.document_version_id} to={`/versions/${version.document_version_id}/gaps`} aria-label={`${orgName(ledger.organization_id)} 연초 기준선 검토하기`}>{ledger.ledger_name} v{version.document_version_version_no}</Link>
      ))}
    </Banner>
  )
}

function RowActions({ row, isPlanning, onPing }: { row: Row; isPlanning: boolean; onPing: (row: Row) => void }) {
  const { identity } = useSession()
  if (!row.latest) return isPlanning ? <span className="muted">파일 없음</span> : <Link className="btn tonal" to={submissionUploadPath(row.submission)}>업로드</Link>
  const versionPath = `/versions/${row.latest.document_version_id}`
  if (isPlanning) {
    // 검토 큐에 들어온 제출만 옅은 그린으로 강조한다(진한 채움은 화면의 주 동작 하나에만 쓴다).
    if (isInQueue(row)) return <Link className="btn tonal" to={`${versionPath}/gaps`}><Icon name="check" size={14} />검토하기</Link>
    if (isReasonPending(row)) {
      // 소명이 빠진 기준 초과 갭이 있을 때만 재촉(Ping)을 권한다. 모두 붙었으면 조직이 검토를 요청하기만 하면 된다.
      return (
        <span className="row-actions">
          <Link className="btn" to={`${versionPath}/gaps`}>갭·소명 보기</Link>
          {row.unexplainedCells > 0 && <PingButton row={row} isOwnUpload={row.latest.app_user_id === identity.user.app_user_id} onPing={onPing} />}
        </span>
      )
    }
    return <Link className="btn" to={`${versionPath}/gaps`}>버전 열기</Link>
  }
  if (row.rejection != null) {
    // 소명할 갭이 있는 최신 반려본은 소명 보완 재요청과 엑셀 수정 새 버전 두 갈래, 그 밖의 반려본은 새 버전만 낸다.
    return (
      <span className="row-actions">
        {isResubmittableRow(row) && <Link className="btn tonal" to={`${versionPath}/gaps`}>소명 작성·수정</Link>}
        <Link className={isResubmittableRow(row) ? 'btn' : 'btn tonal'} to={submissionUploadPath(row.submission)}>새 버전 올리기</Link>
      </span>
    )
  }
  return <Link className={isReasonPending(row) ? 'btn tonal' : 'btn'} to={`${versionPath}/gaps`}>{isReasonPending(row) ? '소명 작성' : '버전 열기'}</Link>
}

/** 업로더 본인의 수동 Ping은 MVP 미지원이라(서버 409 DECISION_REQUIRED, D-20) 미리 끄고 이유를 보인다. */
function PingButton({ row, isOwnUpload, onPing }: { row: Row; isOwnUpload: boolean; onPing: (row: Row) => void }) {
  return (
    <>
      <button type="button" className="btn" disabled={isOwnUpload} onClick={() => onPing(row)}><Icon name="send" size={14} />소명 요청 Ping</button>
      {isOwnUpload && <small className="muted">본인이 올린 파일은 Ping을 보낼 수 없습니다.</small>}
    </>
  )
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
    // 서버는 발송 요청(PENDING)만 기록하고 실제 전달은 AX 사내 알림 MCP가 한다(API-NT-01, 11/25).
    notify(`${pingTarget!.organization} 책임 정·부 ${sent.length}명에게 Ping 발송을 요청했습니다. 실제 전달은 알림 Agent가 처리합니다.`)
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
              {isPlanning && <BaselineNotice />}
              <Summary rows={rows} isPlanning={isPlanning} />
              <Filters rows={rows} filter={filter} onChange={setFilter} isPlanning={isPlanning} />
              {filter.status === MINE && !rows.some((row) => needsMe(row, isPlanning)) ? (
                <Guide label="안내" actions={<button type="button" className="btn" onClick={() => setFilter(NO_FILTER)}>전체 제출 보기</button>}>
                  <p><b>{isPlanning ? '검토 큐에 들어온 제출이 없습니다.' : '지금 처리할 제출이 없습니다.'}</b></p>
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
  const actionNote = isPlanning ? '검토 큐 대기' : '소명을 쓰거나 새 버전을 올려야 하는 제출입니다.'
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
