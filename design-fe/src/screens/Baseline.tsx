import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ApiError, errorMessage } from '../api/client'
import { api } from '../api/endpoints'
import type { ApprovedView, Grid as GridData, Ledger, ReasonView } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { CellBar } from '../components/CellBar'
import { Grid } from '../components/Grid'
import { SourceDownloadButton } from '../components/SourceDownloadButton'
import { Banner, Async, Delta, Empty, Page, TermTooltip } from '../components/ui'
import { FilterCard } from '../components/cards'
import { Stat, Stats } from '../components/viz'
import { formatAmount, formatDateTime, formatMonth } from '../domain/format'
import { buildGridModel } from '../domain/grid'
import { splitRevisions } from '../domain/marks'
import { summarizeSheet } from '../domain/versionSummary'
import { LedgerSelect } from './Ledgers'
import { amountBrief } from './version/GapList'

type Loaded = { view: ApprovedView; grid: GridData } | null

type OrgOption = { organization_id: string; organization_name: string }

/** 승인본이 없으면 미승인본으로 대신 보여 주지 않고 "없음"으로 알린다(FN-VE-02). */
async function loadBaseline(ledgerId: string, eventId: string): Promise<Loaded> {
  const view = await api.baseline(ledgerId, eventId || undefined).catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  })
  return view ? { view, grid: await api.grid(view.parse_run.parse_run_id) } : null
}

function OrganizationSelect({ organizations, value, onChange }: {
  organizations: readonly OrgOption[]
  value: string
  onChange: (organizationId: string) => void
}) {
  return (
    <label>조직
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {organizations.map((org) => <option key={org.organization_id} value={org.organization_id}>{org.organization_name}</option>)}
      </select>
    </label>
  )
}

/** 격자 위 버전 요약(12/1 멘토 피드백). 고른 시트의 연간 계획·누적 실적·기준월 실적·실적+추정 전망. 버전을 바꾸면 이 숫자부터 바뀐다. */
function VersionSummary({ grid, sheetId, year }: { grid: GridData; sheetId: string; year: number }) {
  const summary = summarizeSheet(grid, sheetId, year)
  const through = summary.actualThrough ? formatMonth(summary.actualThrough) : null
  return (
    <section className="version-summary" aria-label="버전 요약">
      <Stats>
        <Stat label="연간 계획" value={formatAmount(summary.plan)} unit="천원" note="시트 계획 칸 합계" />
        <Stat label="누적 실적" value={formatAmount(summary.actual)} unit="천원" note={through ? `${through}까지` : '실적 칸 없음'} />
        <Stat label="기준월 실적" value={formatAmount(summary.latestActual)} unit="천원" note={through ?? '실적 칸 없음'} />
        <Stat
          label="연간 전망(실적+추정)"
          value={formatAmount(summary.outlook)}
          unit="천원"
          note={summary.outlookVsPlan != null ? <>계획 대비 <Delta value={summary.outlookVsPlan} /></> : '계획과 견줄 값 없음'}
        />
      </Stats>
    </section>
  )
}

/** 기준 버전의 소명 요약(API-RS-01). 조회가 실패해도 격자 조회는 막지 않는다. */
function BaselineReasonSummary({ versionId, isPlanBaseline }: { versionId: string; isPlanBaseline: boolean }) {
  const state = useAsync(() => api.reasons(versionId), [versionId])
  const reasons: ReasonView[] = state.data ?? []
  const linkedCount = reasons.reduce((sum, item) => sum + item.links.length, 0)
  return (
    <section className="baseline-reasons" aria-label="소명 요약">
      <div className="baseline-reasons-head">
        <h2>소명 요약</h2>
        {state.data != null && (
          <span className="tag">
            {reasons.length > 0 ? `소명 ${reasons.length}건 · ${linkedCount}칸` : '소명 0건'}
          </span>
        )}
        {reasons.length > 0 && <Link className="baseline-reasons-link" to={`/versions/${versionId}/gaps`}>갭·소명 보기</Link>}
      </div>
      {state.loading && state.data == null && <p className="muted">소명 요약을 불러오는 중…</p>}
      {state.error != null && (
        <p className="form-error" role="alert">소명 요약을 불러오지 못했습니다. {errorMessage(state.error)}</p>
      )}
      {state.data != null && reasons.length === 0 && (
        <p className="muted">
          {isPlanBaseline ? '연초 계획 기준선으로 등록된 소명이 없습니다.' : '이 버전에 등록된 소명이 없습니다.'}
        </p>
      )}
      {reasons.length > 0 && (
        <ul className="baseline-reason-list">
          {reasons.map((item) => {
            const { original, planning } = splitRevisions(item)
            const content = planning?.reason_revision_content ?? original?.reason_revision_content ?? ''
            const amounts = amountBrief(item, 3)
            return (
              <li key={item.reason.gap_reason_id}>
                <span className={planning ? 'tag ok' : 'tag'}>{planning ? '정리본' : '원문'}</span>
                <span className="baseline-reason-text">{content}</span>
                <span className="baseline-reason-meta">{amounts ? `${amounts} · ` : ''}{item.links.length}칸</span>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function BaselineGrid({ loaded }: { loaded: NonNullable<Loaded> }) {
  const { orgName, userName } = useSession()
  const { view, grid } = loaded
  const [sheetId, setSheetId] = useState(grid.sheets[0]?.version_sheet_id ?? '')
  const [active, setActive] = useState<string | null>(null)
  const model = useMemo(() => buildGridModel(grid, sheetId), [grid, sheetId])
  const sheet = grid.sheets.find((s) => s.version_sheet_id === sheetId)
  const approver = userName(view.review_event.app_user_id)
  const approvedBy = approver && approver !== '—' ? ` ${approver}` : ''
  return (
    <div className="pane baseline-sheet" style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <p className="lede" style={{ marginBottom: 12 }}>
        적용 중인 기준 버전<TermTooltip term="기준 버전" />은 <b>v{view.version.document_version_version_no}</b>입니다. {formatDateTime(view.review_event.review_event_acted_at)}{approvedBy} 승인.
      </p>
      <VersionSummary grid={grid} sheetId={sheetId} year={view.ledger.ledger_planning_year} />
      <BaselineReasonSummary
        versionId={view.version.document_version_id}
        isPlanBaseline={view.version.cycle_target_id == null}
      />
      <Grid
        collapsibleMeta
        showIdleStatus={false}
        label={`${view.ledger.ledger_name} 기준 버전`}
        tabs={{ sheets: grid.sheets, activeId: sheetId, onChange: (id) => { setSheetId(id); setActive(null) } }}
        model={model}
        cursor={{ active, onActive: setActive }}
        formula={<CellBar cell={active ? model.byAddress.get(active) : undefined} organization={orgName(view.ledger.organization_id)} sheetName={sheet?.version_sheet_sheet_name ?? ''} />}
      />
    </div>
  )
}

function resolveBaselineSelection(
  ledgers: readonly Ledger[],
  accessibleOrgs: readonly OrgOption[],
  params: URLSearchParams,
) {
  const firstApproved = ledgers.find((l) => l.current_review_event_id != null)
  const paramLedger = params.get('ledger')
  const paramOrg = params.get('org')
  const eventId = params.get('event') ?? ''

  if (paramLedger) {
    const matched = ledgers.find((l) => l.ledger_id === paramLedger)
    const orgId = matched?.organization_id
      ?? (paramOrg && accessibleOrgs.some((o) => o.organization_id === paramOrg) ? paramOrg : accessibleOrgs[0]?.organization_id ?? '')
    return { orgId, ledgerId: paramLedger, eventId, firstApproved }
  }
  if (paramOrg && accessibleOrgs.some((o) => o.organization_id === paramOrg)) {
    const orgLedgers = ledgers.filter((l) => l.organization_id === paramOrg)
    const picked = orgLedgers.find((l) => l.current_review_event_id != null) ?? orgLedgers[0]
    return { orgId: paramOrg, ledgerId: picked?.ledger_id ?? '', eventId, firstApproved }
  }
  const fallback = firstApproved ?? ledgers[0]
  return { orgId: fallback?.organization_id ?? '', ledgerId: fallback?.ledger_id ?? '', eventId, firstApproved }
}

/** 기준 버전 조회(UI-06). 승인된 숫자만 읽기 전용으로 본다. */
export function Baseline() {
  const [params, setParams] = useSearchParams()
  const { organizations, orgName } = useSession()
  const ledgers = useAsync(() => api.ledgers(), [])
  const list = ledgers.data ?? []

  const accessibleOrgs = useMemo<OrgOption[]>(() => {
    const ids = new Set(list.map((l) => l.organization_id))
    const ordered = organizations.filter((o) => ids.has(o.organization_id))
    const seen = new Set(ordered.map((o) => o.organization_id))
    const extras = [...ids]
      .filter((id) => !seen.has(id))
      .map((id) => ({ organization_id: id, organization_name: orgName(id) }))
    return [...ordered, ...extras]
  }, [list, organizations, orgName])

  const { orgId, ledgerId, eventId, firstApproved } = resolveBaselineSelection(list, accessibleOrgs, params)
  const orgLedgers = list.filter((l) => l.organization_id === orgId)
  const approvals = useAsync(() => (ledgerId ? Promise.all([api.approvals(ledgerId), api.lineage(ledgerId)]) : Promise.resolve(null)), [ledgerId])
  const baseline = useAsync(() => (ledgerId ? loadBaseline(ledgerId, eventId) : Promise.resolve(null)), [ledgerId, eventId])
  const versionNo = (versionId: string) => approvals.data?.[1].versions.find((v) => v.document_version_id === versionId)?.document_version_version_no
  const loadedVersion = baseline.data?.view.version
  const sourceFile = loadedVersion ? approvals.data?.[1].files.find((f) => f.file_asset_id === loadedVersion.file_asset_id) : undefined

  const changeOrg = (nextOrgId: string) => {
    const nextLedgers = list.filter((l) => l.organization_id === nextOrgId)
    const picked = nextLedgers.find((l) => l.current_review_event_id != null) ?? nextLedgers[0]
    setParams(picked ? { org: nextOrgId, ledger: picked.ledger_id } : { org: nextOrgId })
  }
  const changeLedger = (nextLedgerId: string) => {
    setParams(orgId ? { org: orgId, ledger: nextLedgerId } : { ledger: nextLedgerId })
  }
  const changeEvent = (nextEventId: string) => {
    const next: Record<string, string> = { ledger: ledgerId }
    if (orgId) next.org = orgId
    if (nextEventId) next.event = nextEventId
    setParams(next)
  }

  return (
    <Page
      fill
      title="기준 버전 조회"
      purpose="승인된 금액을 조회합니다. 셀을 선택하면 조직·계정·기간과 원본 위치를 볼 수 있습니다."
    >
      <Async state={ledgers}>
        {(loadedLedgers) => (loadedLedgers.length === 0 ? <Empty title="볼 수 있는 원장이 없습니다" /> : (
          <>
            <FilterCard label="기준 버전 조건" className="filters baseline-filters">
              <OrganizationSelect organizations={accessibleOrgs} value={orgId} onChange={changeOrg} />
              <LedgerSelect ledgers={orgLedgers} value={ledgerId} onChange={changeLedger} />
              <label>기준
                <select value={eventId} onChange={(event) => changeEvent(event.target.value)}>
                  <option value="">최신 승인본</option>
                  {approvals.data?.[0].map((e) => <option key={e.review_event_id} value={e.review_event_id}>v{versionNo(e.document_version_id)} · {formatDateTime(e.review_event_acted_at)} 승인</option>)}
                </select>
              </label>
              {loadedVersion && (
                <div className="baseline-actions">
                  <SourceDownloadButton
                    key={loadedVersion.document_version_id}
                    versionId={loadedVersion.document_version_id}
                    fileName={sourceFile?.file_asset_original_name}
                    className="btn primary"
                  />
                </div>
              )}
            </FilterCard>
            {approvals.error != null && <Banner><span><b>승인 이력을 불러오지 못했습니다.</b> 최신 승인본만 고를 수 있습니다.</span></Banner>}
            <Async state={baseline}>
              {(loaded) => (loaded ? <BaselineGrid key={loaded.view.parse_run.parse_run_id} loaded={loaded} /> : (
                <Empty
                  title="승인된 버전이 없습니다"
                  description="아직 승인되지 않은 버전은 여기에 보이지 않습니다."
                  action={firstApproved && firstApproved.ledger_id !== ledgerId
                    ? <button type="button" className="btn" onClick={() => setParams({ org: firstApproved.organization_id, ledger: firstApproved.ledger_id })}>승인본 있는 원장 보기</button>
                    : <Link className="btn" to="/submissions">제출 현황으로 이동</Link>}
                />
              ))}
            </Async>
          </>
        ))}
      </Async>
    </Page>
  )
}
