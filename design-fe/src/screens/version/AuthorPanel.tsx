import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../../api/endpoints'
import type { ReasonView } from '../../api/schema'
import { Banner, Delta, Field, useAction, useToast } from '../../components/ui'
import { REVIEW_ACTION } from '../../domain/codes'
import { formatDateTime } from '../../domain/format'
import { selectionKey, splitRevisions, type GapEntry } from '../../domain/marks'
import { GAPS_NOT_READY_TEXT, latestOriginalRevisionIds, missingReasonGapIds, REVIEW_STAGE } from '../../domain/reviewStage'
import { GapList, ReasonList } from './GapList'
import { canWriteReasons, isResubmittableVersion, isReviewRequested, rejectionGuideOf, stageOf, type VersionData } from './useVersionData'
import type { HighlightControl, Jump, SelectionControl } from './types'

type Props = {
  data: VersionData
  entries: GapEntry[]
  sheetId: string
  select: SelectionControl
  highlight: HighlightControl
  onJump: Jump
  reload: () => void
}

/** 고치는 소명과, 이 시트 밖(다른 시트)에 있어 그대로 두는 연결 갭 ID. */
type Editing = { view: ReasonView; keptGapIds: string[]; keptCells: number }

/** candidates: 이 시트의 갭과, 시트에 속하지 않는 없어진 줄의 갭. editing이 있으면 그 소명을 새 개정으로 고친다(API-RS-03). */
type ComposerProps = { versionId: string; candidates: GapEntry[]; selection: ReadonlySet<string>; onSelect: (next: Set<string>) => void; editing: Editing | null; onEndEdit: () => void; reload: () => void }

type SelectedGapsProps = { selected: GapEntry[]; inSheetCount: number; candidateCount: number }

/** 고른 갭 셀의 주소·계정·차이 금액. 고른 것이 없으면 고르는 방법을 안내한다. */
function SelectedGaps({ selected, inSheetCount, candidateCount }: SelectedGapsProps) {
  if (selected.length === 0) {
    return <p className="muted" style={{ marginBottom: 10 }}>{inSheetCount === 0 ? '이 시트에는 갭이 없습니다.' : '격자에서 갭 셀을 누르거나 끌어서 고르세요. Ctrl(⌘)을 누른 채 누르면 여러 칸을 따로 고를 수 있습니다.'}{candidateCount > inSheetCount && ' 없어진 줄은 갭 셀 목록에서 고르세요.'}</p>
  }
  return (
    <dl className="kv" style={{ marginBottom: 10 }}>
      {selected.map((entry) => (
        <div key={entry.cellId} style={{ display: 'contents' }}>
          <dt><span className="mono">{entry.removed ? '삭제' : entry.address}</span> {entry.account}</dt>
          <dd><Delta value={entry.planDelta ?? entry.estimateDelta} account={entry.account} /></dd>
        </div>
      ))}
    </dl>
  )
}

/** 고른 갭 셀을 묶어 소명을 쓰거나 고친다. 금액은 입력받지 않고 저장 뒤 서버가 계정별로 요약한다(FR-M3-08). */
function Composer({ versionId, candidates, selection, onSelect, editing, onEndEdit, reload }: ComposerProps) {
  const [content, setContent] = useState(editing ? (splitRevisions(editing.view).original?.reason_revision_content ?? '') : '')
  const save = useAction()
  const notify = useToast()
  const inSheet = candidates.filter((e) => !e.removed)
  // 전체 선택은 소명이 없는 기준 초과 칸만 고른다. 고치는 중이면 그 소명의 칸도 고른다(D-17: 한 칸은 소명 하나의 최신 개정에만).
  const selectable = inSheet.filter((e) => e.reasonIds.length === 0 || (editing != null && e.reasonIds.includes(editing.view.reason.gap_reason_id)))
  const selected = candidates.filter((e) => selection.has(selectionKey(e)))
  const cellCount = selected.length + (editing?.keptCells ?? 0)
  const saveReason = () => save.run(async () => {
    const input = { reason_revision_content: content, gap_cell_ids: [...selected.flatMap((e) => e.gapIds), ...(editing?.keptGapIds ?? [])] }
    if (editing) await api.reviseReason(editing.view.reason.gap_reason_id, input)
    else await api.saveReason(versionId, input)
    setContent('')
    onSelect(new Set())
    onEndEdit()
    notify(editing ? `소명을 고쳐 새 개정으로 저장하고 ${cellCount}칸에 연결했습니다.` : `소명을 저장하고 ${cellCount}칸에 연결했습니다.`)
    reload()
  })
  const cancel = () => {
    onSelect(new Set())
    onEndEdit()
  }
  return (
    <section className="section">
      <h2>{editing ? '소명 수정' : '소명 작성'}<small>선택 {selected.length}칸</small></h2>
      {editing && <p className="muted" style={{ marginBottom: 10 }}>격자에서 칸을 더하거나 빼고 글을 고쳐 저장하면 새 개정이 됩니다. 뺀 칸은 새 소명이나 다른 소명에 다시 연결할 수 있습니다.{editing.keptCells > 0 && ` 다른 시트의 ${editing.keptCells}칸은 그대로 둡니다.`}</p>}
      <div className="row-actions" style={{ marginBottom: 10 }}>
        <button type="button" className="btn" disabled={selectable.length === 0} onClick={() => onSelect(new Set([...selection, ...selectable.map((e) => e.address)]))}>이 시트의 갭 전체 선택</button>
        <button type="button" className="btn quiet" onClick={() => onSelect(new Set())} disabled={selection.size === 0}>선택 해제</button>
      </div>
      <SelectedGaps selected={selected} inSheetCount={inSheet.length} candidateCount={candidates.length} />
      <Field label="소명" hint="금액은 적지 않아도 됩니다. 저장하면 계정별 금액이 자동으로 요약됩니다." error={save.error}>
        {(props) => <textarea {...props} value={content} onChange={(event) => setContent(event.target.value)} placeholder="왜 달라졌는지 적으세요" />}
      </Field>
      <div className="row-actions">
        <button type="button" className="btn primary" disabled={save.busy || cellCount === 0 || content.trim() === ''} onClick={saveReason}>
          {save.busy ? '저장하는 중…' : editing ? '수정 저장(새 개정)' : '소명 저장(셀 연결)'}
        </button>
        {editing && <button type="button" className="btn quiet" onClick={cancel}>수정 취소</button>}
      </div>
    </section>
  )
}

/** 미소명 칸 가운데 첫 칸으로 이동해 고른다. 격자에 없는 없어진 줄이면 목록에서 고르기만 한다. */
function jumpToUnexplained(unexplained: GapEntry[], onJump: Jump, onSelect: (next: Set<string>) => void) {
  const first = unexplained.find((entry) => !entry.removed)
  if (first) {
    onJump(first.sheetId, first.address)
    onSelect(new Set([first.address]))
    return
  }
  const removed = unexplained[0]
  if (removed) onSelect(new Set([selectionKey(removed)]))
}

/** 요청 직전에 최신 소명·버전 정보를 다시 읽고 검토를 요청한다. 누락 409면 빠진 칸을 알리고 첫 칸으로 옮겨 골라 둔다. */
async function sendReviewRequest({ versionId, entries, onMissing, onJump, onSelect }: {
  versionId: string; entries: GapEntry[]; onMissing: (ids: ReadonlySet<string>) => void; onJump: Jump; onSelect: (next: Set<string>) => void
}) {
  const [freshReasons, freshRecognition] = await Promise.all([api.reasons(versionId), api.recognition(versionId)])
  try {
    await api.requestReview(versionId, {
      reason_revision_ids: latestOriginalRevisionIds(freshReasons),
      document_version_row_version: freshRecognition.version.document_version_row_version,
    })
  } catch (error) {
    const ids = new Set(missingReasonGapIds(error))
    if (ids.size === 0) throw error
    const found = entries.filter((e) => e.gapIds.some((id) => ids.has(id)))
    // 한 칸에 계획 대비·추정 변경 갭이 겹쳐도 소명은 한 번만 요청하므로 칸 수로 센다(AD-07).
    const cells = found.length > 0 ? found.length : ids.size
    onMissing(ids)
    const first = found.find((e) => !e.removed)
    if (first) onJump(first.sheetId, first.address)
    onSelect(new Set(found.filter((e) => e.removed || e.sheetId === (first?.sheetId ?? e.sheetId)).map(selectionKey)))
    throw new Error(`소명이 안 붙은 칸 ${cells}개가 있어 검토를 요청하지 못했습니다. 골라 둔 칸에 소명을 쓰고 다시 요청하세요.`)
  }
}

function ReviewRequestSection({ entries, isNext, resubmit, sent, action, onRequest, onJumpToUnexplained }: {
  entries: GapEntry[]; isNext: boolean; resubmit: boolean; sent: boolean
  action: ReturnType<typeof useAction>; onRequest: () => void; onJumpToUnexplained: () => void
}) {
  const explainedCount = entries.filter((e) => e.reasonIds.length > 0).length
  const unexplainedCount = entries.length - explainedCount
  const noReasonsYet = entries.length > 0 && explainedCount === 0
  return (
    <section className="section inspector-sticky" aria-label="검토 요청">
      <div className="sticky-head">
        <h2>검토 요청</h2>
        <span className={unexplainedCount > 0 ? 'sticky-status warn' : 'sticky-status ok'}>
          {unexplainedCount > 0 ? `미소명 ${unexplainedCount}칸 · 소명 ${explainedCount}/${entries.length}칸` : `소명 완료 ${explainedCount}/${entries.length}칸`}
        </span>
      </div>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      <div className="row-actions">
        <button type="button" className={isNext ? 'btn primary' : 'btn'} disabled={action.busy || sent || noReasonsYet} onClick={onRequest}>
          {sent ? '제출 상태 갱신 중…' : action.busy ? '요청하는 중…' : resubmit ? '검토 재요청' : '검토 요청'}
        </button>
        {unexplainedCount > 0 && <button type="button" className="btn" onClick={onJumpToUnexplained}>미소명 칸으로 이동</button>}
      </div>
      <p className="hint muted" style={{ marginTop: 6 }}>
        {noReasonsYet
          ? '미소명 칸에 소명을 연결한 뒤 요청하세요.'
          : '기준 초과 갭에 소명이 모두 붙어야 요청할 수 있습니다. 요청한 뒤에는 소명을 고칠 수 없습니다. 숫자가 틀렸다면 엑셀을 고쳐 새 버전으로 올리세요.'}
      </p>
    </section>
  )
}

type ReviewRequestProps = { data: VersionData; entries: GapEntry[]; isNext: boolean; resubmit: boolean; onJump: Jump; onSelect: (next: Set<string>) => void; reload: () => void }

/**
 * 검토 요청·재요청. 요청 직전에 서버에서 최신 소명 목록과 버전 정보를 다시 읽어 누락 409를 막는다(R2b-03).
 * 소명이 한 칸도 없으면 버튼을 비활성화하고 미소명 칸 이동을 안내한다(ORG-05).
 * 기준 초과 갭에 소명이 다 붙지 않으면 서버가 409 REASON_INCOMPLETE로 거부한다(API-RS-04). 그때 빠진 칸을 보이고 첫 칸으로 옮겨 골라 둔다.
 */
function ReviewRequest({ data, entries, isNext, resubmit, onJump, onSelect, reload }: ReviewRequestProps) {
  const { recognition: { version } } = data
  const submit = useAction()
  const notify = useToast()
  const [sent, setSent] = useState(false)
  // 누락 갭 ID만 들고, 칸은 그릴 때 고른다. 소명을 붙여 다시 불러오면 목록에서 빠진다.
  const [missingIds, setMissingIds] = useState<ReadonlySet<string>>(new Set())
  const missing = entries.filter((e) => e.reasonIds.length === 0 && e.gapIds.some((id) => missingIds.has(id)))
  const unexplained = entries.filter((e) => e.reasonIds.length === 0)
  const requestReview = () => submit.run(async () => {
    setMissingIds(new Set())
    await sendReviewRequest({ versionId: version.document_version_id, entries, onMissing: setMissingIds, onJump, onSelect })
    setSent(true)
    notify(resubmit ? '검토를 다시 요청했습니다. 같은 버전이 경영기획 검토 큐에 들어갑니다.' : '검토를 요청했습니다. 제출 현황에서 진행 상태를 볼 수 있습니다.')
    reload()
  })
  return (
    <>
      <ReviewRequestSection entries={entries} isNext={isNext} resubmit={resubmit} sent={sent} action={submit} onRequest={requestReview}
        onJumpToUnexplained={() => jumpToUnexplained(unexplained, onJump, onSelect)} />
      {missing.length > 0 && (
        <details className="history-details">
          <summary>미소명 목록 보기</summary>
          <GapList label="소명이 안 붙은 칸" entries={missing} canPickRemoved onPick={(entry) => (entry.removed ? onSelect(new Set([selectionKey(entry)])) : onJump(entry.sheetId, entry.address))} />
        </details>
      )}
    </>
  )
}

/** 검토 큐에 들어간 버전. 조직 소명은 읽기 전용이다(기획서 M3-13·14). */
function QueuedNotice({ data }: { data: VersionData }) {
  const { recognition: { version }, lineage } = data
  if (!isReviewRequested(lineage, version.document_version_id)) {
    return <p className="muted">기준 초과 갭이 없어 검토 요청 없이 경영기획 검토 큐에 들어갔습니다.</p>
  }
  const requestedAt = lineage.review_events.filter((e) => e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.SUBMIT).at(-1)?.review_event_acted_at
  return <p className="muted">검토 요청 완료 · {formatDateTime(requestedAt)}. 검토 요청 뒤에는 소명을 고칠 수 없습니다. 경영기획이 반려하면 소명을 보완해 다시 요청하거나 엑셀을 고쳐 새 버전을 올립니다.</p>
}

/** 갭이 아직 준비되지 않았거나 검토 큐에 들어간 버전의 "검토 요청" 안내. 그 밖의 단계는 아무것도 보이지 않는다. */
function StageNotice({ data }: { data: VersionData }) {
  const stage = stageOf(data)
  if (stage !== REVIEW_STAGE.GAPS_NOT_READY && stage !== REVIEW_STAGE.IN_QUEUE) return null
  return <section className="section"><h2>검토 요청</h2>{stage === REVIEW_STAGE.IN_QUEUE ? <QueuedNotice data={data} /> : <p className="muted">{GAPS_NOT_READY_TEXT}</p>}</section>
}

/** 반려된 버전이면 반려 사유와 새 버전 업로드 안내를 보인다. */
function RejectedBanner({ data }: { data: VersionData }) {
  const { recognition: { version }, lineage } = data
  const guide = rejectionGuideOf(data)
  if (!guide) return null
  const rejection = lineage.review_events.filter((e) => e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.REJECT).at(-1)
  return (
    <Banner>
      <span><b>반려된 버전입니다.</b> {rejection?.review_event_review_comment} — <UploadGuide guide={guide} to={`/upload?ledger=${version.ledger_id}`} /></span>
    </Banner>
  )
}

/** 갭 확인·소명 작성(UI-10)의 오른쪽. 조직 담당자가 갭 셀을 묶어 소명을 쓰고 고치고 검토를 (재)요청한다. */
export function AuthorPanel({ data, entries, sheetId, select, highlight, onJump, reload }: Props) {
  const { recognition: { version }, reasons } = data
  const { selected: selection, onChange: onSelect } = select
  const { reasonId: highlightedReasonId, onChange: onHighlight } = highlight
  // 소명은 소명 전과 제출 대상의 최신 반려본에서만 쓰고 고친다. 검토 큐·대체됨·최신 아닌 반려본은 읽기 전용이다.
  const editable = canWriteReasons(data)
  const resubmit = isResubmittableVersion(data)
  // 시트를 바꾸면 선택이 비므로 고치던 소명도 놓는다.
  const [editingAt, setEditingAt] = useState<{ reasonId: string; sheetId: string } | null>(null)
  const editing = editable && editingAt?.sheetId === sheetId ? editingOf(reasons, entries, editingAt.reasonId, sheetId) : null
  const highlighted = editable ? reasons.find((r) => r.reason.gap_reason_id === highlightedReasonId) : undefined
  const pick = (entry: GapEntry) => {
    if (entry.removed) {
      // 격자에 칸이 없어 옮겨 가지 않고, 이미 고른 칸에 더하거나 뺀다.
      const key = selectionKey(entry)
      onSelect(new Set(selection.has(key) ? [...selection].filter((k) => k !== key) : [...selection, key]))
      return
    }
    onJump(entry.sheetId, entry.address)
    if (editable) onSelect(new Set([entry.address]))
  }
  const startEdit = (view: ReasonView) => {
    const id = view.reason.gap_reason_id
    setEditingAt({ reasonId: id, sheetId })
    // 고치는 동안은 선택 표시로 묶음을 보이고, 저장 뒤 다시 누르면 새 묶음이 강조되게 강조를 끈다.
    onHighlight(null)
    onSelect(new Set(entries.filter((e) => e.reasonIds.includes(id) && (e.removed || e.sheetId === sheetId)).map(selectionKey)))
  }
  return (
    <>
      {/* 반려 여부는 버전 상태로 가린다. 사유는 반려 사건이 있으면 붙인다. */}
      <RejectedBanner data={data} />
      {/* 소명 작성과 검토 요청을 첫 화면 상단에 배치해 48개 갭 목록 아래에 묻히지 않게 한다(ORG-03). */}
      {editable && <ReviewRequest data={data} entries={entries} isNext={entries.every((entry) => entry.reasonIds.length > 0)} resubmit={resubmit} onJump={onJump} onSelect={onSelect} reload={reload} />}
      <StageNotice data={data} />
      {editable && <Composer key={editing?.view.reason.gap_reason_id ?? 'new'} versionId={version.document_version_id} candidates={entries.filter((e) => e.removed || e.sheetId === sheetId)} selection={selection} onSelect={onSelect} editing={editing} onEndEdit={() => setEditingAt(null)} reload={reload} />}
      <section className="section">
        <h2>소명 목록 <small>누르면 연결된 셀이 강조됩니다</small></h2>
        <ReasonList reasons={reasons} entries={entries} highlightedReasonId={highlightedReasonId} onHighlight={onHighlight} onJump={onJump} />
        {highlighted && !editing && <button type="button" className="btn" style={{ marginTop: 10 }} onClick={() => startEdit(highlighted)}>고른 소명 수정</button>}
      </section>
      <section className="section">
        <h2>갭 셀 <small>누르면 격자에서 그 칸으로 갑니다</small></h2>
        <GapList filterable entries={entries} isSelected={(entry) => (entry.removed || entry.sheetId === sheetId) && selection.has(selectionKey(entry))} canPickRemoved={editable} onPick={pick} />
      </section>
    </>
  )
}

const UPLOAD_WORD = '새 버전'

/** 반려 안내 문장의 마지막 "새 버전"을 업로드 링크로 만든다. 같은 안내를 링크로 한 번 더 붙이지 않는다. */
function UploadGuide({ guide, to }: { guide: string; to: string }) {
  const at = guide.lastIndexOf(UPLOAD_WORD)
  if (at < 0) return <>{guide} <Link to={to}>{UPLOAD_WORD}</Link></>
  return <>{guide.slice(0, at)}<Link to={to}>{UPLOAD_WORD}</Link>{guide.slice(at + UPLOAD_WORD.length)}</>
}

/** 고칠 소명과, 이 시트 밖에 있어 그대로 실어 보낼 연결. 소명이 사라졌으면 null. */
function editingOf(reasons: ReasonView[], entries: GapEntry[], reasonId: string, sheetId: string): Editing | null {
  const view = reasons.find((r) => r.reason.gap_reason_id === reasonId)
  if (!view) return null
  const kept = entries.filter((e) => e.reasonIds.includes(reasonId) && !e.removed && e.sheetId !== sheetId)
  const keptIds = new Set(kept.flatMap((e) => e.gapIds))
  return { view, keptGapIds: view.links.map((l) => l.gap_cell_id).filter((id) => keptIds.has(id)), keptCells: kept.length }
}
