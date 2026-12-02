import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { ApprovedView, Grid as GridData } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { CellBar } from '../components/CellBar'
import { Grid } from '../components/Grid'
import { SourceDownloadButton } from '../components/SourceDownloadButton'
import { Banner, Async, Delta, Empty, Page, TermTooltip } from '../components/ui'
import { Stat, Stats } from '../components/viz'
import { formatAmount, formatDateTime, formatMonth } from '../domain/format'
import { buildGridModel } from '../domain/grid'
import { summarizeSheet } from '../domain/versionSummary'
import { LedgerSelect } from './Ledgers'

type Loaded = { view: ApprovedView; grid: GridData } | null

/** 승인본이 없으면 미승인본으로 대신 보여 주지 않고 "없음"으로 알린다(FN-VE-02). */
async function loadBaseline(ledgerId: string, eventId: string): Promise<Loaded> {
  const view = await api.baseline(ledgerId, eventId || undefined).catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  })
  return view ? { view, grid: await api.grid(view.parse_run.parse_run_id) } : null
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
    <div className="pane" style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <p className="lede" style={{ marginBottom: 12 }}>
        적용 중인 기준 버전<TermTooltip term="기준 버전" />은 <b>v{view.version.document_version_version_no}</b>입니다. {formatDateTime(view.review_event.review_event_acted_at)}{approvedBy} 승인.
      </p>
      <VersionSummary grid={grid} sheetId={sheetId} year={view.ledger.ledger_planning_year} />
      <Grid
        collapsibleMeta
        label={`${view.ledger.ledger_name} 기준 버전`}
        tabs={{ sheets: grid.sheets, activeId: sheetId, onChange: (id) => { setSheetId(id); setActive(null) } }}
        model={model}
        cursor={{ active, onActive: setActive }}
        formula={<CellBar cell={active ? model.byAddress.get(active) : undefined} organization={orgName(view.ledger.organization_id)} sheetName={sheet?.version_sheet_sheet_name ?? ''} />}
      />
    </div>
  )
}

/** 기준 버전 조회(UI-06). 승인된 숫자만 읽기 전용으로 본다. */
export function Baseline() {
  const [params, setParams] = useSearchParams()
  const ledgers = useAsync(() => api.ledgers(), [])
  // 처음 열 때는 승인본이 있는 원장부터 보인다(미승인 원장의 404 빈 화면으로 시작하지 않게).
  const firstApproved = ledgers.data?.find((l) => l.current_review_event_id != null)
  const ledgerId = params.get('ledger') ?? firstApproved?.ledger_id ?? ledgers.data?.[0]?.ledger_id ?? ''
  const eventId = params.get('event') ?? ''
  const approvals = useAsync(() => (ledgerId ? Promise.all([api.approvals(ledgerId), api.lineage(ledgerId)]) : Promise.resolve(null)), [ledgerId])
  const baseline = useAsync(() => (ledgerId ? loadBaseline(ledgerId, eventId) : Promise.resolve(null)), [ledgerId, eventId])
  const versionNo = (versionId: string) => approvals.data?.[1].versions.find((v) => v.document_version_id === versionId)?.document_version_version_no
  const loadedVersion = baseline.data?.view.version
  const sourceFile = loadedVersion ? approvals.data?.[1].files.find((f) => f.file_asset_id === loadedVersion.file_asset_id) : undefined

  return (
    <Page
      fill
      title="기준 버전 조회"
      purpose="승인된 금액을 조회합니다. 셀을 선택하면 조직·계정·기간과 원본 위치를 볼 수 있습니다."
      actions={loadedVersion && (
        <SourceDownloadButton
          key={loadedVersion.document_version_id}
          versionId={loadedVersion.document_version_id}
          fileName={sourceFile?.file_asset_original_name}
          className="btn primary"
        />
      )}
    >
      <Async state={ledgers}>
        {(list) => (list.length === 0 ? <Empty title="볼 수 있는 원장이 없습니다" /> : (
          <>
            <div className="filters baseline-filters">
              <LedgerSelect ledgers={list} value={ledgerId} onChange={(id) => setParams({ ledger: id })} />
              <label>기준
                <select value={eventId} onChange={(event) => setParams(event.target.value ? { ledger: ledgerId, event: event.target.value } : { ledger: ledgerId })}>
                  <option value="">최신 승인본</option>
                  {approvals.data?.[0].map((e) => <option key={e.review_event_id} value={e.review_event_id}>v{versionNo(e.document_version_id)} · {formatDateTime(e.review_event_acted_at)} 승인</option>)}
                </select>
              </label>
            </div>
            {approvals.error != null && <Banner><span><b>승인 이력을 불러오지 못했습니다.</b> 최신 승인본만 고를 수 있습니다.</span></Banner>}
            <Async state={baseline}>
              {(loaded) => (loaded ? <BaselineGrid key={loaded.view.parse_run.parse_run_id} loaded={loaded} /> : (
                <Empty
                  title="승인된 버전이 없습니다"
                  description="아직 승인되지 않은 버전은 여기에 보이지 않습니다."
                  action={firstApproved && firstApproved.ledger_id !== ledgerId
                    ? <button type="button" className="btn" onClick={() => setParams({ ledger: firstApproved.ledger_id })}>승인본 있는 원장 보기</button>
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
