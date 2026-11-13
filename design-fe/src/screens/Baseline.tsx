import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { ApprovedView, Grid as GridData } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { CellBar } from '../components/CellBar'
import { Grid } from '../components/Grid'
import { Banner, Async, Empty, Page } from '../components/ui'
import { formatDateTime } from '../domain/format'
import { buildGridModel } from '../domain/grid'
import { LedgerSelect } from './Ledgers'

type Loaded = { view: ApprovedView; grid: GridData } | null

/** 승인본이 없으면 미승인본으로 대신 보여 주지 않고 "없음"으로 알린다(FN-VE-02). */
async function loadBaseline(ledgerId: string, eventId: string): Promise<Loaded> {
  try {
    const view = await api.baseline(ledgerId, eventId || undefined)
    return { view, grid: await api.grid(view.parse_run.parse_run_id) }
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

function BaselineGrid({ loaded }: { loaded: NonNullable<Loaded> }) {
  const { orgName, userName } = useSession()
  const { view, grid } = loaded
  const [sheetId, setSheetId] = useState(grid.sheets[0]?.version_sheet_id ?? '')
  const [active, setActive] = useState<string | null>(null)
  const model = useMemo(() => buildGridModel(grid, sheetId), [grid, sheetId])
  const sheet = grid.sheets.find((s) => s.version_sheet_id === sheetId)
  return (
    <div className="pane" style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <p className="lede" style={{ marginBottom: 12 }}>
        적용 중인 기준 버전은 <b>v{view.version.document_version_version_no}</b>입니다. {formatDateTime(view.review_event.review_event_acted_at)} {userName(view.review_event.app_user_id)} 승인.
      </p>
      <CellBar cell={active ? model.byAddress.get(active) : undefined} organization={orgName(view.ledger.organization_id)} sheetName={sheet?.version_sheet_sheet_name ?? ''} />
      <Grid label={`${view.ledger.ledger_name} 기준 버전`} sheets={grid.sheets} sheetId={sheetId} onSheetChange={(id) => { setSheetId(id); setActive(null) }} model={model} active={active} onActive={setActive} />
    </div>
  )
}

/** 기준 버전 조회(UI-06). 승인된 숫자만 읽기 전용으로 본다. */
export function Baseline() {
  const [params, setParams] = useSearchParams()
  const ledgers = useAsync(() => api.ledgers(), [])
  const ledgerId = params.get('ledger') ?? ledgers.data?.[0]?.ledger_id ?? ''
  const eventId = params.get('event') ?? ''
  const approvals = useAsync(() => (ledgerId ? Promise.all([api.approvals(ledgerId), api.lineage(ledgerId)]) : Promise.resolve(null)), [ledgerId])
  const baseline = useAsync(() => (ledgerId ? loadBaseline(ledgerId, eventId) : Promise.resolve(null)), [ledgerId, eventId])
  const versionNo = (versionId: string) => approvals.data?.[1].versions.find((v) => v.document_version_id === versionId)?.document_version_version_no

  return (
    <Page fill title="기준 버전 조회" purpose="경영기획이 승인한 버전의 숫자만 봅니다. 읽기 전용이며, 셀을 고르면 그 숫자의 조직·계정·기간과 원본 위치가 보입니다.">
      <Async state={ledgers}>
        {(list) => (list.length === 0 ? <Empty title="볼 수 있는 원장이 없습니다" /> : (
          <>
            <div className="filters">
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
              {(loaded) => (loaded ? <BaselineGrid key={loaded.view.parse_run.parse_run_id} loaded={loaded} /> : <Empty title="승인된 버전이 없습니다"><p>아직 승인되지 않은 버전은 여기에 보이지 않습니다.</p></Empty>)}
            </Async>
          </>
        ))}
      </Async>
    </Page>
  )
}
