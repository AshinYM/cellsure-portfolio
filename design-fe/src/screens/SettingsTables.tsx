import { useState } from 'react'
import { api } from '../api/endpoints'
import type { AuditEvent, Membership, Organization } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Banner, Empty } from '../components/ui'
import { RESPONSIBILITY } from '../domain/codes'
import { formatDateTime } from '../domain/format'

const PAGE_SIZE = 10
const ASSIGNMENT_UPDATED = 'USER_ASSIGNMENT_UPDATED'
const RESPONSIBILITIES = [RESPONSIBILITY.PRIMARY, RESPONSIBILITY.BACKUP] as const
const KOREA_YEAR = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric' })

function TablePagination({ page, total, onPage }: { page: number; total: number; onPage: (page: number) => void }) {
  if (total <= PAGE_SIZE) return null
  return (
    <nav className="settings-pagination" aria-label="목록 페이지">
      <span className="muted" aria-live="polite">{page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, total)} / {total}</span>
      <button type="button" className="btn" onClick={() => onPage(page - 1)} disabled={page === 0}>이전</button>
      <button type="button" className="btn" onClick={() => onPage(page + 1)} disabled={(page + 1) * PAGE_SIZE >= total}>다음</button>
    </nav>
  )
}

type RecipientProps = { memberships: Membership[]; receive: ReadonlyMap<string, boolean>; onChange: (receive: Map<string, boolean>) => void }

export function RecipientTable({ cycleId, ...props }: RecipientProps & { cycleId: string }) {
  const { organizations } = useSession()
  // 수신자 응답에는 배정이 없는 조직이 없으므로 실제 회차 제출 대상을 기준으로 목록을 구성한다.
  const targets = useAsync(async () => {
    const submissions = await api.submissions(cycleId)
    return new Set(submissions.map(({ ledger }) => ledger.organization_id))
  }, [cycleId])
  return (
    <Async state={targets}>
      {(organizationIds) => <RecipientDirectory {...props} organizations={organizations.filter((org) => organizationIds.has(org.organization_id))} />}
    </Async>
  )
}

function RecipientDirectory({ organizations, memberships, receive, onChange }: RecipientProps & { organizations: Organization[] }) {
  const { userName } = useSession()
  const [search, setSearch] = useState('')
  const [onlyEmpty, setOnlyEmpty] = useState(false)
  const [requestedPage, setPage] = useState(0)
  const byOrganization = new Map<string, Membership[]>()
  for (const member of memberships) {
    if (!member.organization_member_active) continue
    const assigned = byOrganization.get(member.organization_id) ?? []
    assigned.push(member)
    byOrganization.set(member.organization_id, assigned)
  }
  const rows = organizations.map((organization) => {
    const members = byOrganization.get(organization.organization_id) ?? []
    return { organization, members, hasRecipient: members.some((member) => receive.get(member.organization_member_id)) }
  })
  const emptyCount = rows.filter((row) => !row.hasRecipient).length
  const keyword = search.trim().toLocaleLowerCase('ko')
  const filtered = rows.filter(({ organization, hasRecipient }) =>
    organization.organization_name.toLocaleLowerCase('ko').includes(keyword) && (!onlyEmpty || !hasRecipient),
  )
  const page = Math.min(requestedPage, Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1))
  const visible = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)

  return (
    <>
      <div className="filters settings-table-toolbar">
        <label>조직 검색
          <input type="search" placeholder="조직 이름" value={search} onChange={(event) => { setSearch(event.target.value); setPage(0) }} />
        </label>
        <div className="seg" role="group" aria-label="수신자 필터">
          <button type="button" aria-pressed={!onlyEmpty} onClick={() => { setOnlyEmpty(false); setPage(0) }}>전체 <span className="count">{rows.length}곳</span></button>
          <button type="button" aria-pressed={onlyEmpty} onClick={() => { setOnlyEmpty(true); setPage(0) }}>수신자 없음 <span className="count">{emptyCount}곳</span></button>
        </div>
      </div>
      {visible.length === 0 ? (
        <Empty title={rows.length === 0 ? '이번 회차의 대상 조직이 없습니다' : '조건에 맞는 조직이 없습니다'} />
      ) : (
        <div className="table-wrap">
          <table className="data settings-recipient-table" aria-label="조직별 Ping 수신자">
            <thead><tr><th scope="col">조직</th><th scope="col">책임 정</th><th scope="col">책임 부</th></tr></thead>
            <tbody>
              {visible.map(({ organization, members, hasRecipient }) => (
                <tr key={organization.organization_id}>
                  <th scope="row">
                    {organization.organization_name}
                    {!hasRecipient && <small className="settings-recipient-warning">수신자 없음</small>}
                  </th>
                  {RESPONSIBILITIES.map((role) => {
                    const assigned = members.filter((member) => member.organization_member_responsibility === role)
                    return (
                      <td key={role}>
                        {assigned.length === 0 && <span className="muted">담당자 미지정</span>}
                        {assigned.map((member) => {
                          const name = userName(member.app_user_id)
                          const id = member.organization_member_id
                          return (
                            <label className="settings-recipient-check" key={id}>
                              <input type="checkbox" aria-label={`${name} Ping 수신 · ${organization.organization_name}`} checked={receive.get(id) ?? false} onChange={(event) => onChange(new Map(receive).set(id, event.target.checked))} />
                              {name}
                            </label>
                          )
                        })}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <TablePagination page={page} total={filtered.length} onPage={setPage} />
      {emptyCount > 0 && <Banner>수신자가 없는 조직에는 자동 Ping과 리마인드가 발송되지 않으며 수동 Ping도 거절됩니다.</Banner>}
    </>
  )
}

function HistoryDateField({ label, value, min, max, onChange }: {
  label: string; value: string; min?: string; max?: string; onChange: (value: string) => void
}) {
  return (
    <label>{label}
      <span className="settings-date" data-empty={value === ''}>
        <input type="date" aria-label={label} value={value} min={min} max={max} onChange={(event) => onChange(event.target.value)} />
        {value === '' && <span className="settings-date-placeholder" aria-hidden="true">날짜 선택</span>}
      </span>
    </label>
  )
}

export function AssignmentHistory({ events }: { events: AuditEvent[] }) {
  const { userName } = useSession()
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(0)
  const invalidRange = Boolean(from && to && from > to)
  const startsAt = from ? Date.parse(`${from}T00:00:00+09:00`) : -Infinity
  const endsBefore = to ? Date.parse(`${to}T00:00:00+09:00`) + 86_400_000 : Infinity
  const records = events
    .filter((event) => event.audit_event_action === ASSIGNMENT_UPDATED && event.audit_event_target_type === 'APP_USER')
    .map((event) => ({ event, timestamp: Date.parse(event.audit_event_occurred_at) }))
  const filtered = records.filter(({ timestamp }) => timestamp >= startsAt && timestamp < endsBefore).sort((a, b) => b.timestamp - a.timestamp)
  const currentPage = Math.min(page, Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1))

  return (
    <section className="panel settings-section" aria-labelledby="settings-history-title">
      <h2 id="settings-history-title">담당자 배정 이력</h2>
      <div className="filters settings-table-toolbar">
        <HistoryDateField label="시작일" value={from} max={to || undefined} onChange={(value) => { setFrom(value); setPage(0) }} />
        <HistoryDateField label="종료일" value={to} min={from || undefined} onChange={(value) => { setTo(value); setPage(0) }} />
        {(from || to) && <button type="button" className="btn" onClick={() => { setFrom(''); setTo(''); setPage(0) }}>기간 초기화</button>}
      </div>
      {invalidRange && <p className="form-error" role="alert">종료일은 시작일과 같거나 그 이후여야 합니다.</p>}
      {filtered.length === 0 ? (
        <Empty title={records.length === 0 ? '아직 담당자 배정 이력이 없습니다.' : '선택한 기간에 담당자 배정 이력이 없습니다.'} />
      ) : (
        <div className="table-wrap">
          <table className="data" aria-label="담당자 배정 이력">
            <thead><tr><th scope="col" aria-sort="descending">일시</th><th scope="col">변경자</th><th scope="col">대상 담당자</th><th scope="col">변경 내용</th></tr></thead>
            <tbody>
              {filtered.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE).map(({ event, timestamp }) => (
                <tr key={event.audit_event_id}>
                  <td><time dateTime={event.audit_event_occurred_at}>{KOREA_YEAR.format(timestamp)}-{formatDateTime(event.audit_event_occurred_at)}</time></td>
                  <td>{userName(event.app_user_id)}</td>
                  <td>{userName(event.audit_event_target_key)}</td>
                  <td>담당자 배정 변경</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <TablePagination page={currentPage} total={filtered.length} onPage={setPage} />
    </section>
  )
}
