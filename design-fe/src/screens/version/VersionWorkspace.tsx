import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, Navigate, useLocation, useParams, useSearchParams } from 'react-router'
import type { AsyncState } from '../../app/hooks'
import { useSession } from '../../app/session'
import { CellBar, type CellTrace } from '../../components/CellBar'
import { Grid, Legend, type GridMultiSelect } from '../../components/Grid'
import { SourceDownloadButton } from '../../components/SourceDownloadButton'
import { Async, Banner, Page, Status } from '../../components/ui'
import { GAP_KIND, WORKFLOW } from '../../domain/codes'
import { formatDateTime, formatRate, ledgerLabel } from '../../domain/format'
import { buildGridModel } from '../../domain/grid'
import { buildMarks, gapEntries, type GapEntry } from '../../domain/marks'
import { AuthorPanel } from './AuthorPanel'
import { RecognitionPanel } from './RecognitionPanel'
import { ReviewDecision, ReviewPanel } from './ReviewPanel'
import type { Jump } from './types'
import { canWriteReasons, useVersionData, versionLabel, versionOfEvent, type VersionData } from './useVersionData'

type Tab = 'recognition' | 'gaps'

/** 탭마다 이 화면에서 하는 일이 다르다. */
function purposeOf(tab: Tab, isPlanning: boolean): string {
  if (tab === 'recognition') return '엑셀 원본 위치와 인식된 값을 확인합니다. 셀은 읽기 전용입니다.'
  return isPlanning ? '갭과 조직의 소명을 확인한 뒤 제출 파일을 승인하거나 반려합니다.' : '갭이 있는 셀을 골라 소명을 작성하고 검토를 요청합니다.'
}

/** 확인 필요 칸 처리 규칙. 한 문단에 이어 쓰면 줄바꿈이 문장 중간에서 일어나 읽기 어렵다(QA #19) */
const ISSUE_RULES = [
  '내용상 경고만 있으면 갭 탐지를 계속합니다.',
  '정상 해석이 안 되는 형식 오류는 제출 파일 전체를 막습니다.',
  '중복 키 의심은 확인 필요로 알리고 업로드를 계속합니다.',
  '원본이 틀렸다면 엑셀을 고쳐 새 버전으로 올리세요.',
]

function issueSummary(data: VersionData): string {
  const count = data.recognition.issues.length
  return count === 0 ? '확인 필요 칸이 없습니다.' : `확인 필요 ${count}칸은 사람이 봐야 합니다.`
}

function IssueRules({ data }: { data: VersionData }) {
  if (data.recognition.issues.length === 0) return null
  return <ul className="lede-notes" aria-label="확인 필요 처리 규칙">{ISSUE_RULES.map((rule) => <li key={rule}>{rule}</li>)}</ul>
}

/** 고른 갭 셀을 무엇과 견줬는지: 연초 계획 값과 업로드 때 고정한 승인본 값. 이 버전의 값은 정규 값으로 이미 보인다. */
function traceOf(entry: GapEntry | undefined, { gapView, lineage, recognition: { version } }: VersionData): CellTrace[] {
  if (!entry || !gapView) return []
  const approved = `고정 승인 ${versionLabel(versionOfEvent(lineage, version.comparison_baseline_review_event_id))}`
  const comparedWithApproved = gapView.comparisons.some((c) => c.gap_comparison_comparison_kind === GAP_KIND.ESTIMATE)
  return [
    ...(entry.planBase != null ? [{ label: '계획', value: entry.planBase }] : []),
    ...(entry.approvedBase != null ? [{ label: approved, value: entry.approvedBase }] : comparedWithApproved && entry.estimateDelta == null ? [{ label: `${approved} 대비 갭 없음`, value: null }] : []),
  ]
}

type Target = { sheetId: string; address: string }

/** 주소(?sheet=&cell=)가 가리키는 칸. 갭 분석이나 업무 홈에서 보던 칸을 그대로 이어 보게 한다. 이 버전에 없는 칸이면 고르지 않는다. */
function targetOf(grid: VersionData['grid'], params: URLSearchParams): Target | null {
  const [sheetId, address] = [params.get('sheet'), params.get('cell')]
  if (!sheetId || !address) return null
  const rowIds = new Set(grid.rows.filter((r) => r.version_sheet_id === sheetId).map((r) => r.data_row_id))
  return grid.cells.some((c) => c.cell_value_source_cell === address && rowIds.has(c.data_row_id)) ? { sheetId, address } : null
}

/** 들어온 화면이 남긴 "돌아갈 자리". 앱 안 주소만 받는다. */
function backOf(state: unknown): { to: string; label: string } | null {
  const back = (state as { back?: { to?: unknown; label?: unknown } } | null)?.back
  return typeof back?.to === 'string' && typeof back.label === 'string' && back.to.startsWith('/') && !back.to.startsWith('//') ? { to: back.to, label: back.label } : null
}

/** 이름표가 붙은 머리 값 하나. ‘ · ’로만 늘어놓으면 어디까지가 어떤 값인지 읽기 어렵다(QA #20). */
function HeadItem({ name, children }: { name: string; children: ReactNode }) {
  return <span className="head-item"><span className="head-item-name">{name}</span> <span className="head-item-value">{children}</span></span>
}

function HeadContext({ data }: { data: VersionData }) {
  const { userName } = useSession()
  const { recognition: { version }, lineage, gapView } = data
  const file = lineage.files.find((f) => f.file_asset_id === version.file_asset_id)
  return (
    <span className="head-context" role="group" aria-label="버전 정보">
      <Status status={version.document_version_workflow_status} />
      <span className="head-line">
        <HeadItem name="파일">{file?.file_asset_original_name ?? '—'}</HeadItem>
        <HeadItem name="올린 사람">{userName(version.app_user_id)}</HeadItem>
        <HeadItem name="올린 시각">{formatDateTime(version.document_version_created_at)}</HeadItem>
      </span>
      {gapView && <span className="head-line">
        <HeadItem name="비교 기준">{versionLabel(versionOfEvent(lineage, version.comparison_baseline_review_event_id))} <span className="muted">(업로드 때 고정)</span></HeadItem>
        <HeadItem name="현재 반영">{versionLabel(versionOfEvent(lineage, lineage.ledger.current_review_event_id))}</HeadItem>
      </span>}
    </span>
  )
}

/** 탭마다 한 문장으로 지금 상태를 말한다. 숫자 타일을 늘어놓지 않는다. */
function Lede({ data, tab, entries }: { data: VersionData; tab: Tab; entries: GapEntry[] }) {
  const { recognition, grid, lineage } = data
  const { parse_run: run, issues, version } = recognition
  if (tab === 'recognition') {
    const recognized = run.parse_run_recognized_cell_count
    const candidate = run.parse_run_candidate_cell_count
    if (candidate === 0 || recognition.recognition_rate == null) {
      return (
        <div className="lede-block">
          <p className="lede">
            인식률 <b>산출 불가</b> ({candidate === 0 ? '후보 0칸 · 인식률 집계 대상 칸이 없습니다' : '인식률 집계 결과가 없습니다'}). {issueSummary(data)}
          </p>
          <IssueRules data={data} />
        </div>
      )
    }
    if (recognized === 0 && issues.some((issue) => issue.parse_issue_issue_type === 'ORGANIZATION_NOT_FOUND')) {
      const parsedCount = grid.cells.filter((cell) => cell.cell_value_normalized_value != null).length
      return (
        <p className="lede" style={{ marginBottom: 12 }}>
          인식률 <b>산출 불가(데이터 확인 필요)</b> (확정 0 / 후보 {candidate.toLocaleString('ko-KR')}칸 · 격자에 읽힌 숫자 {parsedCount.toLocaleString('ko-KR')}칸). 확인 필요 목록에서 등록되지 않은 조직 코드를 확인하세요.
        </p>
      )
    }
    return (
      <div className="lede-block">
        <p className="lede">
          인식률 <b>{formatRate(recognition.recognition_rate)}</b> (확정 {recognized.toLocaleString('ko-KR')} / 후보 {candidate.toLocaleString('ko-KR')}칸). {issueSummary(data)}
        </p>
        <IssueRules data={data} />
      </div>
    )
  }
  const compareVer = versionLabel(versionOfEvent(lineage, version.comparison_baseline_review_event_id))
  const planCount = entries.filter((e) => e.planDelta != null).length
  const estCount = entries.filter((e) => e.estimateDelta != null).length
  const explainedCount = entries.filter((e) => e.reasonIds.length > 0).length
  // 결론 한 줄과 내역 한 줄로 나눠 괄호 속 긴 설명이 줄바꿈되지 않게 한다(QA 12/4).
  return (
    <div className="lede-block gap-lede">
      <p className="lede">소명 대상 갭 <b>{entries.length}칸</b> 가운데 <b>{explainedCount}칸</b>에 소명이 연결됐습니다.</p>
      <p className="lede-detail">
        계획 대비 {planCount}칸 · 추정 변경 {estCount}칸 · 비교 기준 {compareVer} <span className="muted">(두 기준은 같은 칸에 중복 집계될 수 있음)</span>
        {issues.length > 0 && <><br /><span className="warn">확인 필요 {issues.length}칸</span>은 갭이 아니며 승인을 막지 않습니다.</>}
      </p>
    </div>
  )
}

/** 격자에서 보고 있는 시트·칸·선택과, 목록에서 칸으로 옮겨 가는 동작. */
function useGridCursor(grid: VersionData['grid']) {
  const [params] = useSearchParams()
  const [target] = useState(() => targetOf(grid, params))
  const [sheetId, setSheetId] = useState(target?.sheetId ?? grid.sheets[0]?.version_sheet_id ?? '')
  const [active, setActive] = useState<string | null>(target?.address ?? null)
  const [reveal, setReveal] = useState<{ address: string; nonce: number } | null>(target && { address: target.address, nonce: 1 })
  const [selection, setSelection] = useState<Set<string>>(new Set())
  const changeSheet = (next: string) => {
    setSheetId(next)
    setSelection(new Set())
    setActive(null)
  }
  const jump: Jump = (nextSheetId, address) => {
    if (nextSheetId !== sheetId) changeSheet(nextSheetId)
    setActive(address)
    setReveal((previous) => ({ address, nonce: (previous?.nonce ?? 0) + 1 }))
  }
  return { sheetId, active, setActive, reveal, selection, setSelection, changeSheet, jump, hasRequestedCell: params.has('cell') }
}

/** 이 버전에서 갈 수 있는 곳: 들어온 화면, 원장 계보, 원본 파일. 검토·승인(갭·소명)은 탭으로 간다(QA 12/4). */
function VersionActions({ data, back }: { data: VersionData; back: ReturnType<typeof backOf> }) {
  const { recognition: { version }, lineage } = data
  const sourceFile = lineage.files.find((file) => file.file_asset_id === version.file_asset_id)
  return <>
    {back && <Link className="btn" to={back.to}>{back.label}</Link>}
    <Link className="btn" to={`/ledgers/${lineage.ledger.ledger_id}`}>원장·버전 계보</Link>
    <SourceDownloadButton versionId={version.document_version_id} fileName={sourceFile?.file_asset_original_name} />
  </>
}

function VersionTabs({ data, state }: { data: VersionData; state: unknown }) {
  const { isPlanning } = useSession()
  const versionId = data.recognition.version.document_version_id
  return (
    <nav className="tabs underline-tabs" aria-label="버전 작업">
      <NavLink to={`/versions/${versionId}/recognition`} state={state}>인식 결과</NavLink>
      {data.gapView != null && <NavLink to={`/versions/${versionId}/gaps`} state={state}>{isPlanning ? '검토·승인' : '갭·소명'}</NavLink>}
    </nav>
  )
}

/** 시트의 격자 모델, 갭 항목, 칸 표식. 갭 탭이 아니면 갭·소명 표식을 달지 않는다. */
function useGridView(data: VersionData, sheetId: string, showGaps: boolean, highlightedReasonId: string | null) {
  const { grid, gapView, reasons, baselineCells, baselineRows } = data
  const { issues } = data.recognition
  const model = useMemo(() => buildGridModel(grid, sheetId), [grid, sheetId])
  const entries = useMemo(() => gapEntries(grid, gapView, reasons, baselineCells, baselineRows), [grid, gapView, reasons, baselineCells, baselineRows])
  const marks = useMemo(
    () => buildMarks(sheetId, issues, showGaps ? entries : [], showGaps ? reasons : [], highlightedReasonId),
    [sheetId, issues, entries, reasons, highlightedReasonId, showGaps],
  )
  return { model, entries, marks }
}

/** 이 시트에서 갭이 있는 셀만 고를 수 있는 여러 셀 선택. */
function gapSelection(entries: GapEntry[], sheetId: string, selected: ReadonlySet<string>, onChange: (next: Set<string>) => void): GridMultiSelect {
  const gapAddresses = new Set(entries.filter((e) => e.sheetId === sheetId).map((e) => e.address))
  return { selected, onChange, isSelectable: (address) => gapAddresses.has(address) }
}

function Workspace({ data, tab, reload }: { data: VersionData; tab: Tab; reload: () => void }) {
  const { isPlanning, orgName } = useSession()
  const { lineage, grid } = data
  const { version } = data.recognition
  const { state } = useLocation()
  const { sheetId, active, setActive, reveal, selection, setSelection, changeSheet, jump, hasRequestedCell } = useGridCursor(grid)
  const [highlightedReasonId, setHighlightedReasonId] = useState<string | null>(null)

  const showGaps = tab === 'gaps'
  const { model, entries, marks } = useGridView(data, sheetId, showGaps, highlightedReasonId)
  const sheet = grid.sheets.find((s) => s.version_sheet_id === sheetId)
  // 격자에서 갭을 골라 소명을 쓰는 것은 소명 전과 최신 반려본에서만 한다.
  const authoring = showGaps && !isPlanning && canWriteReasons(data)
  // /gaps 탭에 특정 셀 지정 없이 처음 들어오면 첫 미소명 갭 셀(없으면 첫 갭 셀)로 이동해 숫자와 표식을 바로 보여 준다(G-26).
  const autoJumped = useRef(false)
  useEffect(() => {
    if (!showGaps || autoJumped.current) return
    autoJumped.current = true
    if (active != null || hasRequestedCell) return
    const first = entries.find((entry) => !entry.removed && entry.reasonIds.length === 0) ?? entries.find((entry) => !entry.removed)
    if (first) jump(first.sheetId, first.address)
  }, [showGaps, active, hasRequestedCell, entries, jump])

  return (
    <Page
      fill
      title={`${ledgerLabel(lineage.ledger.ledger_name)} · v${version.document_version_version_no}`}
      purpose={purposeOf(tab, isPlanning)}
      context={<HeadContext data={data} />}
      actions={<VersionActions data={data} back={backOf(state)} />}
    >
      <VersionTabs data={data} state={state} />
      <div className="ws-lede-row">
        <Lede data={data} tab={tab} entries={entries} />
        {showGaps && isPlanning && <ReviewDecision data={data} entries={entries} reload={reload} />}
      </div>
      {showGaps && version.document_version_workflow_status === WORKFLOW.SUPERSEDED && <Banner tone="info"><span>새 파일이 올라와 <b>대체됨</b>이 된 버전입니다. 검토 큐에서 빠졌고 기록으로만 남습니다.</span></Banner>}

      <div className={tab === 'recognition' && data.recognition.issues.length === 0 ? 'split split-compact' : 'split'}>
        <div className="pane">
          <Grid
            collapsibleMeta
            rangeSelect={false}
            label={`${ledgerLabel(lineage.ledger.ledger_name)} v${version.document_version_version_no} ${sheet?.version_sheet_sheet_name ?? ''}`}
            tabs={{ sheets: grid.sheets, activeId: sheetId, onChange: changeSheet }} model={model} marks={marks}
            cursor={{ active, onActive: setActive }} reveal={reveal}
            multiSelect={authoring ? gapSelection(entries, sheetId, selection, setSelection) : undefined}
            formula={(
              <CellBar
                cell={active ? model.byAddress.get(active) : undefined} organization={orgName(lineage.ledger.organization_id)} sheetName={sheet?.version_sheet_sheet_name ?? ''}
                trace={showGaps ? traceOf(entries.find((e) => e.sheetId === sheetId && e.address === active), data) : []}
              />
            )}
          />
        </div>
        <Legend items={showGaps ? ['plan', 'estimate', 'linked', 'check'] : ['check']} />
        <aside className="pane inspector" aria-label="상세">
          {tab === 'recognition' && <RecognitionPanel data={data} active={active} onJump={jump} />}
          {showGaps && !isPlanning && <AuthorPanel data={data} entries={entries} sheetId={sheetId} select={{ selected: selection, onChange: setSelection }} highlight={{ reasonId: highlightedReasonId, onChange: setHighlightedReasonId }} onJump={jump} reload={reload} />}
          {showGaps && isPlanning && <ReviewPanel data={data} entries={entries} onJump={jump} highlightedReasonId={highlightedReasonId} onHighlight={setHighlightedReasonId} reload={reload} />}
        </aside>
      </div>
    </Page>
  )
}

/** 버전 작업 공간. 인식 결과(UI-04), 갭·소명(UI-10), 검토·승인(UI-11)을 한 버전 안의 탭으로 묶어 격자와 맥락을 유지한다. */
export function VersionWorkspace() {
  const { versionId = '', tab } = useParams()
  const state: AsyncState<VersionData> = useVersionData(versionId)
  if (tab !== 'recognition' && tab !== 'gaps') return <Navigate to={`/versions/${versionId}/recognition`} replace />
  return (
    <Async state={state}>
      {(data) => (tab === 'gaps' && !data.gapView ? <Navigate to={`/versions/${versionId}/recognition`} replace /> : <Workspace key={data.recognition.version.document_version_id} data={data} tab={tab} reload={state.reload} />)}
    </Async>
  )
}
