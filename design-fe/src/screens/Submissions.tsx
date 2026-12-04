import { useCallback, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { errorMessage } from '../api/client'
import { api } from '../api/endpoints'
import { INBOX_ORG_PARAM, INBOX_PARAM } from '../api/inbox'
import type { Cycle } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useUnreadInboxCount } from '../app/useUnreadInbox'
import { useCurrentCycle, useSession, type OrgMember } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Dialog, Empty, Guide, Page, useAction, useToast } from '../components/ui'
import { CYCLE_STATUS, label, WORKFLOW } from '../domain/codes'
import { formatDate, formatMonthLong, ledgerLabel } from '../domain/format'
import { isResubmittable, QUEUE_LABEL, REASON_PENDING_LABEL } from '../domain/reviewStage'
import { canCloseCycle, isComparing, isInQueue, isReasonPending, needsMe, submissionUploadPath, type Row } from '../domain/submissions'
import { pendingBaselines } from './pendingBaselines'
import { PlanningYearOpening } from './PlanningYearOpening'
import { InboxPanel } from './Inbox'
import { loadSubmissionRows } from './submissionRows'

/** 최신 반려본에 기준 초과 갭이 있어 소명을 보완해 같은 버전으로 재요청할 수 있는 줄(FN-RS-02·FN-RV-03). 제출 대상의 마지막 버전이 최신이다. */
const isResubmittableRow = (row: Row) => isResubmittable(row.latest, row.submission.versions, row.submission.gaps)

const MINE = 'mine'
const REASON_FILTER = 'reason'
const QUEUE_FILTER = 'queue'
const COMPARING_FILTER = 'comparing'
const COMPARISON_UNAVAILABLE = 'comparison-unavailable'

type StatusView = { key: string; label: string; tone: string; detail: string }

/** '검토 대기'를 소명 필요(조직 차례)·검토 가능/요청됨(경영기획 차례)·갭 비교 전으로 분리한다(PL-01·ORG-02·R2a P0-3). */
function statusView(row: Row): StatusView {
  if (!row.latest) return { key: '미제출', label: '미제출', tone: 'muted', detail: '파일을 기다리는 중 · 조직 차례' }
  if (row.comparisonUnavailable) {
    return { key: COMPARISON_UNAVAILABLE, label: '갭 비교 확인 필요', tone: 'muted', detail: '새로 고쳐 비교 상태를 확인해 주세요' }
  }
  if (isComparing(row)) {
    return {
      key: COMPARING_FILTER,
      label: '갭 비교 전',
      tone: 'muted',
      detail: '비교가 끝나면 단계가 정해집니다',
    }
  }
  if (isReasonPending(row)) {
    return {
      key: REASON_FILTER,
      label: '소명 필요 · 조직 차례',
      tone: 'pending',
      detail: row.unexplainedCells > 0 ? '소명 작성 · 검토 요청 대기' : '소명 완료 · 검토 요청 전',
    }
  }
  if (isInQueue(row)) {
    return {
      key: QUEUE_FILTER,
      label: row.requested ? '검토 요청됨 · 경영기획 차례' : '검토 가능 · 경영기획 차례',
      tone: 'queue',
      detail: row.requested ? '승인·반려 대기' : '기준 초과 갭 없음 · 승인·반려 대기',
    }
  }
  if (row.rejection != null) {
    return {
      key: '반려',
      label: '반려',
      tone: 'rejected',
      detail: isResubmittableRow(row) ? '반려 · 조직 차례' : '새 버전을 기다리는 중 · 조직 차례',
    }
  }
  if (row.latest.document_version_workflow_status === WORKFLOW.APPROVED) {
    return { key: '승인', label: '승인', tone: 'approved', detail: '전사 집계에 반영됨' }
  }
  return { key: row.status, label: row.status, tone: 'muted', detail: '—' }
}

function reasonProgress(row: Row): string {
  if (isReasonPending(row)) return REASON_PENDING_LABEL
  if (isInQueue(row)) return QUEUE_LABEL
  return '—'
}

/** 내 차례가 아닌 채 남아 있는 일을 한 문장으로. 내 차례가 0건이어도 일이 끝난 것처럼 보이지 않게 한다. 없으면 빈 글. */
export function remaining(rows: Row[]): string {
  const count = (test: (row: Row) => boolean) => rows.filter(test).length
  const parts = [
    [count((row) => !row.latest), '아직 파일을 내지 않은 조직이'],
    [count((row) => isComparing(row) && !row.comparisonUnavailable), '갭 비교 전인 조직이'],
    [count(isReasonPending), `${REASON_PENDING_LABEL}인 조직이`],
    [count((row) => row.rejection != null), '반려 뒤 소명 보완이나 새 버전을 기다리는 조직이'],
  ].filter(([n]) => (n as number) > 0).map(([n, text]) => `${text} ${n}곳`)
  return parts.length > 0 ? `${parts.join(', ')}입니다.` : ''
}

type Filter = { status: string; organizationId: string; reason: string; query: string }
const NO_FILTER: Filter = { status: '', organizationId: '', reason: '', query: '' }
const STATUS_TABS = [
  { key: REASON_FILTER, text: '소명 필요' },
  { key: QUEUE_FILTER, text: '검토 가능' },
  { key: COMPARING_FILTER, text: '갭 비교 전' },
  { key: COMPARISON_UNAVAILABLE, text: '갭 비교 확인 필요' },
  { key: '반려', text: '반려' },
  { key: '승인', text: '승인' },
  { key: '대체됨', text: '대체됨' },
  { key: '미제출', text: '미제출' },
] as const
const REASON_STAGES = [REASON_PENDING_LABEL, QUEUE_LABEL]
const memberText = (members: OrgMember[]) => members.map((m) => `${label(m.responsibility).replace('책임 ', '')} ${m.name}`).join(' · ')

function matches(row: Row, filter: Filter, isPlanning: boolean): boolean {
  const query = filter.query.trim().toLowerCase()
  const haystack = [row.organization, row.submission.ledger.ledger_name, ledgerLabel(row.submission.ledger.ledger_name), ...row.members.map((m) => m.name)].join(' ').toLowerCase()
  const statusMatch = !filter.status
    || (filter.status === MINE ? needsMe(row, isPlanning) : filter.status === '검토 대기' ? row.status === '검토 대기' : statusView(row).key === filter.status)
  return statusMatch
    && (!filter.organizationId || row.submission.ledger.organization_id === filter.organizationId)
    && (!filter.reason || reasonProgress(row) === filter.reason)
    && (!query || haystack.includes(query))
}

type FilterProps = { rows: Row[]; filter: Filter; onChange: (next: Filter) => void; isPlanning: boolean }

function StatusTabs({ rows, filter, onChange, isPlanning }: FilterProps) {
  const mine = { key: MINE, text: isPlanning ? '검토' : '내 차례', count: rows.filter((row) => needsMe(row, isPlanning)).length }
  const all = { key: '', text: '전체', count: rows.length }
  const statusTab = (key: string, text: string) => ({ key, text, count: rows.filter((row) => statusView(row).key === key).length })
  const statuses = STATUS_TABS
    .filter(({ key }) => !isPlanning || ![QUEUE_FILTER, '반려', '미제출'].includes(key))
    .map(({ key, text }) => statusTab(key, text))
    .filter(({ key, count }) => count > 0 || key === filter.status)
  const tabs = isPlanning
    ? [all, mine, statusTab('반려', '반려'), statusTab('미제출', '미제출'), ...statuses]
    : [mine, all, ...statuses]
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
  // 조직 담당자 단건 행에서는 불필요한 필터 도구를 숨긴다(Neon G-11).
  if (!isPlanning && rows.length <= 1) return null
  const set = (key: keyof Filter) => (event: { target: { value: string } }) => onChange({ ...filter, [key]: event.target.value })
  return (
    <div className="filters filter-card" role="search" aria-label="제출 대상 좁히기">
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
    <div id="baseline-review"><Banner tone="info">
      회차 없는 연초 기준선 {baselines.length}건이 {QUEUE_LABEL}에 있습니다.{' '}
      {baselines.map(({ ledger, version }) => (
        <Link key={version.document_version_id} to={`/versions/${version.document_version_id}/gaps`} aria-label={`${orgName(ledger.organization_id)} 연초 기준선 검토하기`}>{ledgerLabel(ledger.ledger_name)} v{version.document_version_version_no}</Link>
      ))}
    </Banner></div>
  )
}

function RowActions({ row, isPlanning, onPing }: { row: Row; isPlanning: boolean; onPing: (row: Row) => void }) {
  if (!row.latest) return isPlanning ? <span className="muted">파일 없음</span> : <Link className="btn tonal" to={submissionUploadPath(row.submission)}>파일 업로드</Link>
  const versionPath = `/versions/${row.latest.document_version_id}`
  const isApproved = row.latest.document_version_workflow_status === WORKFLOW.APPROVED
  if (isPlanning) {
    // 검토 큐에 들어온 제출만 옅은 그린으로 강조한다(진한 채움은 화면의 주 동작 하나에만 쓴다).
    if (isInQueue(row)) return <Link className="btn tonal" to={`${versionPath}/gaps`}><Icon name="check" size={14} />검토하기</Link>
    if (isReasonPending(row)) {
      // 소명이 빠진 기준 초과 갭이 있을 때만 재촉(Ping)을 권한다. 모두 붙었으면 조직이 검토를 요청하기만 하면 된다.
      return (
        <span className="row-actions">
          <Link className="btn" to={`${versionPath}/gaps`}>갭·소명 보기</Link>
          {row.unexplainedCells > 0 && <PingButton row={row} onPing={onPing} />}
        </span>
      )
    }
    if (isComparing(row) || row.comparisonUnavailable) return <Link className="btn" to={`${versionPath}/recognition`}>인식 결과 보기</Link>
    if (row.rejection != null) return <Link className="btn" to={`${versionPath}/gaps`}>반려·소명 보기</Link>
    if (isApproved) return <Link className="btn" to={`${versionPath}/gaps`}>승인·소명 보기</Link>
    return <Link className="btn" to={`${versionPath}/gaps`}>갭·소명 보기</Link>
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
  if (isReasonPending(row)) {
    return <Link className="btn tonal" to={`${versionPath}/gaps`}>{row.unexplainedCells > 0 ? '소명 작성' : '검토 요청하기'}</Link>
  }
  if (isComparing(row) || row.comparisonUnavailable) return <Link className="btn" to={`${versionPath}/recognition`}>인식 결과 보기</Link>
  if (isApproved) return <Link className="btn" to={`${versionPath}/gaps`}>승인·소명 보기</Link>
  return <Link className="btn" to={`${versionPath}/gaps`}>갭·소명 보기</Link>
}

/** 경영기획이 직접 올린 파일에도 자동 Ping처럼 조직 책임 정·부에게 보낸다(11/30 PM). */
function PingButton({ row, onPing }: { row: Row; onPing: (row: Row) => void }) {
  return <button type="button" className="btn" onClick={() => onPing(row)}><Icon name="send" size={14} />소명 요청 Ping</button>
}

/** 제출 현황(UI-09). 조직별 제출을 한 표로 보고, 내가 처리할 줄을 먼저 눈에 띄게 한다. */
/** 지난 회차 승인을 철회하면 두 회차가 함께 열린다. 그때만 주소의 cycle로 열린 회차를 골라 본다. */
function useSubmissionCycle() {
  const current = useCurrentCycle()
  const { cycles } = useSession()
  const [params, setParams] = useSearchParams()
  const open = cycles
    .filter((item) => item.collection_cycle_status === CYCLE_STATUS.OPEN && item.collection_cycle_planning_year === current?.collection_cycle_planning_year)
    .toSorted((a, b) => a.collection_cycle_collection_month.localeCompare(b.collection_cycle_collection_month))
  const cycle = open.find((item) => item.collection_cycle_id === params.get('cycle')) ?? current
  const choose = (cycleId: string) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    next.set('cycle', cycleId)
    return next
  })
  return { cycle, open: open.length > 1 ? open : [], choose }
}

/** 받은 알림 패널(주소의 inbox=1, 고른 조직 inbox_org). 여닫아도 cycle·status 등 다른 주소 값과 화면의 제출 필터는 건드리지 않는다. */
function useInboxPanel() {
  const [params, setParams] = useSearchParams()
  const isOpen = params.get(INBOX_PARAM) === '1'
  const update = useCallback((change: (next: URLSearchParams) => void, replace = false) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    change(next)
    return next
  }, { replace }), [setParams])
  const open = () => update((next) => next.set(INBOX_PARAM, '1'))
  const close = () => update((next) => { next.delete(INBOX_PARAM); next.delete(INBOX_ORG_PARAM) })
  const select = useCallback((organizationId: string) => update((next) => next.set(INBOX_ORG_PARAM, organizationId), true), [update])
  return { isOpen, selectedOrg: params.get(INBOX_ORG_PARAM), open, close, select }
}

/** 받은 알림 ON/OFF. 누를 때마다 패널을 열고 닫는다(12/4 FE 정리). */
function InboxButton({ isOpen, onToggle }: { isOpen: boolean; onToggle: () => void }) {
  const unread = useUnreadInboxCount()
  return (
    <button type="button" className="btn submission-inbox" aria-pressed={isOpen} onClick={onToggle}>
      <Icon name="bell" size={15} />받은 알림
      <span className="submission-inbox-state" aria-hidden="true">{isOpen ? 'ON' : 'OFF'}</span>
      {unread > 0 && <span className="nav-badge" aria-label={`안 읽은 알림 ${unread}건`}>{unread > 99 ? '99+' : unread}</span>}
    </button>
  )
}

export function Submissions() {
  const { cycle, open, choose } = useSubmissionCycle()
  const inbox = useInboxPanel()
  const session = useSession()
  const { isPlanning } = session
  const [params] = useSearchParams()
  // 업무 홈·받은 알림에서 "미제출"이나 "소명 필요(reason)"처럼 좁힌 채로 들어올 수 있다.
  const [requestedFilter, setFilter] = useState(() => ({ ...NO_FILTER, status: params.get('status') ?? '', organizationId: params.get('org') ?? '' }))
  const filter = isPlanning && requestedFilter.status === QUEUE_FILTER
    ? { ...requestedFilter, status: MINE }
    : requestedFilter
  const [pingTarget, setPingTarget] = useState<Row | null>(null)
  const ping = useAction()
  const notify = useToast()
  const state = useAsync(() => (cycle ? loadSubmissionRows(cycle.collection_cycle_id, session) : Promise.resolve([])), [cycle?.collection_cycle_id])

  const sendPing = () => ping.run(async () => {
    const sent = await api.ping({ document_version_id: pingTarget!.latest!.document_version_id })
    // 서버는 발송 요청(PENDING)만 기록하고 실제 전달은 AX 사내 알림 MCP가 한다(API-NT-01, 11/25).
    notify(`${pingTarget!.organization} 책임 정·부 ${sent.length}명에게 Ping 발송을 요청했습니다. 실제 전달은 알림 Agent가 처리합니다.`)
    setPingTarget(null)
    state.reload()
  })

  return (
    <Page
      title="제출 현황"
      context={cycle && (
        <span className="submission-cycle">
          <b>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</b>
          {cycle.collection_cycle_due_at && <span className="submission-cycle-due">파일 회신 마감 {formatDate(cycle.collection_cycle_due_at)}</span>}
        </span>
      )}
      actions={(
        <>
          <InboxButton isOpen={inbox.isOpen} onToggle={inbox.isOpen ? inbox.close : inbox.open} />
          {open.length > 0 && cycle && (
            <label className="submission-cycle-pick">
              <span>조회 회차</span>
              <select value={cycle.collection_cycle_id} onChange={(event) => choose(event.target.value)}>
                {open.map((item) => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
              </select>
            </label>
          )}
          {cycle && (
            <button type="button" className="btn tonal submission-refresh" onClick={state.reload}>
              <Icon name="refresh" size={15} />제출 현황 새로 고침
            </button>
          )}
        </>
      )}
    >
      {inbox.isOpen && <InboxPanel selectedOrg={inbox.selectedOrg} onSelect={inbox.select} onClose={inbox.close} />}
      {cycle && isPlanning && <BaselineNotice />}
      {cycle ? <Async state={state}>
        {(rows) => {
          if (rows.length === 0) return <Empty title="이 회차의 제출 대상이 없습니다" />
          const hasOrgTurn = isPlanning && rows.some(isReasonPending)
          return (
            <>
              {rows.some((row) => row.comparisonUnavailable) && (
                <Banner tone="info">일부 제출의 갭 비교 상태를 확인하지 못했습니다. 새로 고쳐 다시 확인해 주세요.</Banner>
              )}
              <Filters rows={rows} filter={filter} onChange={setFilter} isPlanning={isPlanning} />
              {filter.status === MINE && !rows.some((row) => needsMe(row, isPlanning)) ? (
                <Guide
                  label="안내"
                  actions={
                    <>
                      {hasOrgTurn && <button type="button" className="btn tonal" onClick={() => setFilter({ ...NO_FILTER, status: REASON_FILTER })}>조직 차례 보기</button>}
                      <button type="button" className="btn" onClick={() => setFilter(NO_FILTER)}>전체 제출 보기</button>
                    </>
                  }
                >
                  <p><b>{isPlanning ? '검토 큐에 들어온 제출이 없습니다.' : '지금 처리할 제출이 없습니다.'}</b></p>
                  {isPlanning && <p>{remaining(rows)}</p>}
                </Guide>
              ) : <SubmissionTable rows={rows.filter((row) => matches(row, filter, isPlanning))} isPlanning={isPlanning} onPing={setPingTarget} />}
            </>
          )
        }}
      </Async> : <Empty title={isPlanning ? '등록된 회차가 없습니다' : '조회할 수 있는 회차가 없습니다'} />}
      {isPlanning && (
        // 회차 운영 단추는 표 아래 오른쪽에 모은다(12/4 FE 정리: 상단에서 뺌)
        <div className="submission-admin" role="group" aria-label="회차 관리">
          <PlanningYearOpening />
          {cycle?.collection_cycle_status === CYCLE_STATUS.OPEN && state.data && state.data.length > 0 && (
            <CycleClosing cycle={cycle} rows={state.data} onClosed={() => { state.reload(); session.reload() }} />
          )}
        </div>
      )}
      {pingTarget && (
        <Dialog title={`${pingTarget.organization}에 Ping을 보냅니다`} onClose={() => setPingTarget(null)} actions={<button type="button" className="btn primary" disabled={ping.busy} onClick={sendPing}>{ping.busy ? '보내는 중…' : 'Ping 보내기'}</button>}>
          <p>{pingTarget.organization} 책임 정·부 가운데 Ping 수신으로 설정된 사람에게 소명 요청 메일을 보냅니다.</p>
          {ping.error && <p className="form-error" role="alert">{ping.error}</p>}
        </Dialog>
      )}
    </Page>
  )
}

/** 회차 마감 안내. 1~11월은 다음 달 회차가 열리고(BE CycleCloseService), 12월은 그해 마지막 회차다. */
export function closingNotice(month: string): { dialog: string; done: string } {
  const year = Number(month.slice(0, 4))
  const m = Number(month.slice(5, 7))
  if (m >= 12) {
    return {
      dialog: `${year}년 12월 회차를 마감합니다. 마지막 회차라 다음 회차는 열리지 않습니다. ${year + 1}년은 계획연도 개설 뒤 계획 기준선이 모두 승인되면 1월 회차가 열립니다.`,
      done: `12월 회차를 마감했습니다. ${year}년 회차가 모두 끝났습니다.`,
    }
  }
  return {
    dialog: `${year}년 ${m}월 회차를 마감하고 ${year}년 ${m + 1}월 회차를 엽니다. ${m + 1}월 제출 대상이 만들어지고 각 조직이 ${m + 1}월 회신을 올릴 수 있습니다.`,
    done: `${m}월 회차를 마감했습니다. ${m + 1}월 회차가 열렸습니다.`,
  }
}

/** API-SY-05. 필터 전 전체 제출을 확인하고 성공 후 세션 회차도 다시 읽는다. */
function CycleClosing({ cycle, rows, onClosed }: { cycle: Cycle; rows: Row[]; onClosed: () => void }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const action = useAction()
  const pending = useRef(false)
  const notify = useToast()
  const notice = closingNotice(cycle.collection_cycle_collection_month)
  const { cycles } = useSession()
  const ready = canCloseCycle(cycle, cycles, rows)
  const close = () => { if (!pending.current) setOpen(false) }
  const confirm = () => {
    if (!ready || !reason.trim() || pending.current) return
    pending.current = true
    void action.run(async () => {
      try {
        await api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: cycle.collection_cycle_row_version, reason: reason.trim() })
        notify(notice.done)
        setOpen(false)
        onClosed()
      } finally { pending.current = false }
    })
  }
  // 표 아래 회차 관리 영역에 둔다. 조건을 채우지 못하면 버튼만 비활성으로 둔다(12/4 요청)
  return <>
    <button type="button" className="btn primary" id="cycle-closing" disabled={!ready} onClick={() => { action.clear(); setReason(''); setOpen(true) }}>회차 마감</button>
    {open && <Dialog title="회차를 마감할까요?" onClose={close} closeDisabled={action.busy} actions={
      <button type="button" className="btn primary" disabled={action.busy || !ready || !reason.trim() || reason.length > 500 || !!action.error} onClick={confirm}>{action.busy ? '마감하는 중…' : '마감 확정'}</button>
    }>
      <p>{notice.dialog}</p>
      <label>마감 사유<textarea value={reason} maxLength={500} disabled={action.busy} onChange={(event) => setReason(event.target.value)} /></label>
      {action.error && <><p className="form-error" role="alert">{action.error}</p><button type="button" className="btn" onClick={onClosed}>최신 현황 확인</button></>}
    </Dialog>}
  </>
}

function SubmissionTable({ rows, isPlanning, onPing }: { rows: Row[]; isPlanning: boolean; onPing: (row: Row) => void }) {
  if (rows.length === 0) return <Empty title="조건에 맞는 제출이 없습니다" />
  const orderedRows = isPlanning ? rows.toSorted((a, b) => Number(needsMe(b, true)) - Number(needsMe(a, true))) : rows
  return (
    <div className="table-wrap">
      <table className="data submission-table" aria-label="회차별 제출 현황">
        <thead>
          <tr><th>조직</th>{isPlanning && <th>책임 정·부</th>}<th>원장 · 최신 버전</th><th>진행</th><th>최근 알림</th><th>할 일</th></tr>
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
  const stage = statusView(row)
  const currentEventId = submission.ledger.current_review_event_id
  return (
    <>
      <tr className={attention ? 'attention' : undefined}>
        <th scope="row">{row.organization}</th>
        {showMembers && <td className="muted wrap" data-label="책임 정·부">{memberText(row.members) || '—'}</td>}
        <td data-label="원장 · 최신 버전">
          <Link to={`/ledgers/${submission.ledger.ledger_id}`}>{ledgerLabel(submission.ledger.ledger_name)}</Link> {latest && <span className="tag">v{latest.document_version_version_no}</span>}
          <small>
            {currentEventId != null ? (
              <Link className="submission-current-link" to={`/baseline?ledger=${encodeURIComponent(submission.ledger.ledger_id)}&event=${encodeURIComponent(currentEventId)}`}>
                현재 반영 {row.currentNo != null ? `v${row.currentNo}` : '이전 승인본'}
              </Link>
            ) : '현재 반영 없음'}
          </small>
        </td>
        <td data-label="진행">
          <span className="status" data-tone={stage.tone}>{stage.label}</span>
          <small style={{ marginTop: 3 }}>{stage.detail}</small>
        </td>
        <td className="muted" data-label="최근 알림">{row.lastNotice}</td>
        <td data-label="할 일">{children}</td>
      </tr>
      {row.rejection != null && <tr className="note"><td colSpan={showMembers ? 6 : 5}>반려 사유 · {row.rejection}</td></tr>}
    </>
  )
}
