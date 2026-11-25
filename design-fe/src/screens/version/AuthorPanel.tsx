import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../../api/endpoints'
import type { ReasonView } from '../../api/schema'
import { Banner, Delta, Field, useAction, useToast } from '../../components/ui'
import { REVIEW_ACTION, WORKFLOW } from '../../domain/codes'
import { formatDateTime } from '../../domain/format'
import { selectionKey, splitRevisions, type GapEntry } from '../../domain/marks'
import { GAPS_NOT_READY_TEXT, missingReasonGapIds, REVIEW_STAGE, unexplainedGapIds } from '../../domain/reviewStage'
import { GapList, ReasonList } from './GapList'
import { isReviewRequested, stageOf, type VersionData } from './useVersionData'
import type { Jump } from './VersionWorkspace'

type Props = {
  data: VersionData
  entries: GapEntry[]
  sheetId: string
  selection: ReadonlySet<string>
  onSelect: (next: Set<string>) => void
  onJump: Jump
  highlightedReasonId: string | null
  onHighlight: (reasonId: string | null) => void
  resubmitting: boolean
  reload: () => void
}

/** candidates: 이 시트의 갭과, 시트에 속하지 않는 없어진 줄의 갭 */
type ComposerProps = { versionId: string; candidates: GapEntry[]; selection: ReadonlySet<string>; onSelect: (next: Set<string>) => void; reload: () => void }

/** 고른 갭 셀을 묶어 소명을 쓴다. 금액은 입력받지 않고 저장 뒤 서버가 계정별로 요약한다(FR-M3-08). */
function Composer({ versionId, candidates, selection, onSelect, reload }: ComposerProps) {
  const [content, setContent] = useState('')
  const save = useAction()
  const notify = useToast()
  const inSheet = candidates.filter((e) => !e.removed)
  const selected = candidates.filter((e) => selection.has(selectionKey(e)))
  const saveReason = () => save.run(async () => {
    await api.saveReason(versionId, { reason_revision_content: content, gap_cell_ids: selected.flatMap((e) => e.gapIds) })
    setContent('')
    onSelect(new Set())
    notify(`소명을 저장하고 ${selected.length}칸에 연결했습니다.`)
    reload()
  })
  return (
    <section className="section">
      <h2>소명 작성<small>선택 {selected.length}칸</small></h2>
      <div className="row-actions" style={{ marginBottom: 10 }}>
        <button type="button" className="btn" disabled={inSheet.length === 0} onClick={() => onSelect(new Set([...selection, ...inSheet.map((e) => e.address)]))}>이 시트의 갭 전체 선택</button>
        <button type="button" className="btn quiet" onClick={() => onSelect(new Set())} disabled={selection.size === 0}>선택 해제</button>
      </div>
      {selected.length === 0 ? (
        <p className="muted" style={{ marginBottom: 10 }}>{inSheet.length === 0 ? '이 시트에는 갭이 없습니다.' : '격자에서 갭 셀을 누르거나 끌어서 고르세요. Ctrl(⌘)을 누른 채 누르면 여러 칸을 따로 고를 수 있습니다.'}{candidates.length > inSheet.length && ' 없어진 줄은 위 갭 셀 목록에서 눌러 고릅니다.'}</p>
      ) : (
        <dl className="kv" style={{ marginBottom: 10 }}>
          {selected.map((entry) => (
            <div key={entry.cellId} style={{ display: 'contents' }}>
              <dt><span className="mono">{entry.removed ? '삭제' : entry.address}</span> {entry.account}</dt>
              <dd><Delta value={entry.planDelta ?? entry.estimateDelta} /></dd>
            </div>
          ))}
        </dl>
      )}
      <Field label="소명" hint="금액은 적지 않아도 됩니다. 저장하면 계정별 금액이 자동으로 요약됩니다." error={save.error}>
        {(props) => <textarea {...props} value={content} onChange={(event) => setContent(event.target.value)} placeholder="왜 달라졌는지 적으세요" />}
      </Field>
      <button type="button" className="btn primary" disabled={save.busy || selected.length === 0 || content.trim() === ''} onClick={saveReason}>
        {save.busy ? '저장하는 중…' : '소명 저장(셀 연결)'}
      </button>
    </section>
  )
}

/** 연결을 일부 해제하면 그 칸을 새 소명으로 나눌 수 있다. */
function ReasonEditor({ view, entries, reload }: { view: ReasonView; entries: GapEntry[]; reload: () => void }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(splitRevisions(view).original?.reason_revision_content ?? '')
  const [selected, setSelected] = useState(() => new Set(view.links.map((link) => link.gap_cell_id)))
  const save = useAction()
  const notify = useToast()
  const linkedIds = new Set(view.links.map((link) => link.gap_cell_id))
  const linkedEntries = entries.filter((entry) => entry.gapIds.some((id) => linkedIds.has(id)))
  const revise = () => save.run(async () => {
    await api.reviseReason(view.reason.gap_reason_id, { reason_revision_content: draft, gap_cell_ids: [...selected] })
    setEditing(false)
    notify('소명을 수정했습니다.')
    reload()
  })
  if (!editing) return <button type="button" className="btn" onClick={() => setEditing(true)}>소명 수정</button>
  return (
    <div>
      <Field label="소명 수정" error={save.error}>
        {(props) => <textarea {...props} value={draft} onChange={(event) => setDraft(event.target.value)} />}
      </Field>
      {linkedEntries.length > 1 && (
        <fieldset className="field">
          <legend className="label">이 소명에 남길 갭 셀</legend>
          <div className="choice">
            {linkedEntries.map((entry) => {
              const ids = entry.gapIds.filter((id) => linkedIds.has(id))
              const checked = ids.every((id) => selected.has(id))
              return (
                <label key={entry.cellId}>
                  <input type="checkbox" checked={checked} onChange={() => {
                    const next = new Set(selected)
                    for (const id of ids) {
                      if (checked) next.delete(id)
                      else next.add(id)
                    }
                    setSelected(next)
                  }} />
                  {entry.removed ? '삭제된 셀' : entry.address} {entry.account}
                </label>
              )
            })}
          </div>
        </fieldset>
      )}
      <div className="row-actions">
        <button type="button" className="btn" disabled={save.busy || !draft.trim() || selected.size === 0} onClick={revise}>수정 저장</button>
        <button type="button" className="btn quiet" disabled={save.busy} onClick={() => {
          setDraft(splitRevisions(view).original?.reason_revision_content ?? '')
          setSelected(new Set(view.links.map((link) => link.gap_cell_id)))
          save.clear()
          setEditing(false)
        }}>취소</button>
      </div>
    </div>
  )
}

type ReviewRequestProps = { data: VersionData; entries: GapEntry[]; unlinked: ReadonlySet<string>; resubmitting: boolean; onJump: Jump; onSelect: (next: Set<string>) => void; reload: () => void }

/** 검토 요청. 기준 초과 갭에 소명이 다 붙지 않으면 서버가 409 REASON_INCOMPLETE로 거부한다(API-RS-04). 그때 빠진 칸을 보이고 첫 칸으로 옮겨 골라 둔다. */
function ReviewRequest({ data, entries, unlinked, resubmitting, onJump, onSelect, reload }: ReviewRequestProps) {
  const { recognition: { version }, reasons } = data
  const submit = useAction()
  const notify = useToast()
  // 누락 갭 ID만 들고, 칸은 그릴 때 고른다. 소명을 붙여 다시 불러오면 목록에서 빠진다.
  const [missingIds, setMissingIds] = useState<ReadonlySet<string>>(new Set())
  const missing = entries.filter((e) => e.gapIds.some((id) => unlinked.has(id) && missingIds.has(id)))
  const actionLabel = resubmitting ? '검토 다시 요청' : '검토 요청'
  const requestReview = () => submit.run(async () => {
    setMissingIds(new Set())
    try {
      await api.requestReview(version.document_version_id, {
        reason_revision_ids: reasons.flatMap((reason) => {
          const original = splitRevisions(reason).original
          return original ? [original.reason_revision_id] : []
        }),
        document_version_row_version: version.document_version_row_version,
      })
    } catch (error) {
      const ids = new Set(missingReasonGapIds(error))
      if (ids.size === 0) throw error
      const found = entries.filter((e) => e.gapIds.some((id) => ids.has(id)))
      setMissingIds(ids)
      const first = found.find((e) => !e.removed)
      if (first) onJump(first.sheetId, first.address)
      onSelect(new Set(found.filter((e) => e.removed || e.sheetId === (first?.sheetId ?? e.sheetId)).map(selectionKey)))
      throw new Error(`소명이 안 붙은 갭 ${ids.size}건이 있어 검토를 요청하지 못했습니다. 골라 둔 칸에 소명을 쓰고 다시 요청하세요.`)
    }
    notify('검토를 요청했습니다. 제출 현황에서 진행 상태를 볼 수 있습니다.')
    reload()
  })
  return (
    <section className="section">
      <h2>{actionLabel}</h2>
      {submit.error && <p className="form-error" role="alert">{submit.error}</p>}
      {missing.length > 0 && <GapList label="소명이 안 붙은 칸" entries={missing} canPickRemoved onPick={(entry) => (entry.removed ? onSelect(new Set([selectionKey(entry)])) : onJump(entry.sheetId, entry.address))} />}
      <button type="button" className={unlinked.size === 0 ? 'btn primary' : 'btn'} disabled={submit.busy} onClick={requestReview}>
        {submit.busy ? '요청하는 중…' : actionLabel}
      </button>
      <p className="hint muted" style={{ marginTop: 6 }}>기준 초과 갭에 소명이 모두 붙어야 요청할 수 있습니다. 요청한 뒤에는 소명을 고칠 수 없습니다. 숫자는 여기서 고칠 수 없으니, 틀렸다면 엑셀을 고쳐 새 버전으로 올리세요.</p>
    </section>
  )
}

/** 검토 큐에 들어간 버전. 조직 소명은 읽기 전용이다(기획서 M3-13·14). */
function QueuedNotice({ data }: { data: VersionData }) {
  const { recognition: { version }, lineage } = data
  if (!isReviewRequested(lineage, version.document_version_id)) {
    return <p className="muted">기준 초과 갭이 없어 검토 요청 없이 경영기획 검토 큐에 들어갔습니다.</p>
  }
  const requestedAt = lineage.review_events.filter((e) => e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.SUBMIT).at(-1)?.review_event_acted_at
  return <p className="muted">검토 요청 완료 · {formatDateTime(requestedAt)}. 검토 요청 뒤에는 소명을 고칠 수 없습니다. 반려되면 소명을 보완하거나 새 파일을 올릴 수 있습니다.</p>
}

/** 갭 확인·소명 작성(UI-10)의 오른쪽. 조직 담당자가 갭 셀을 묶어 소명을 쓰고 검토를 요청한다. */
export function AuthorPanel({ data, entries, sheetId, selection, onSelect, onJump, highlightedReasonId, onHighlight, resubmitting, reload }: Props) {
  const { recognition: { version }, lineage, reasons, gapView } = data
  const stage = stageOf(data)
  const editable = stage === REVIEW_STAGE.REASON_PENDING || resubmitting
  const unlinked = new Set(unexplainedGapIds(gapView?.gaps ?? [], reasons))
  const candidates = entries.filter((entry) => entry.removed || entry.sheetId === sheetId)
    .map((entry) => resubmitting ? { ...entry, gapIds: entry.gapIds.filter((id) => unlinked.has(id)) } : entry)
    .filter((entry) => entry.gapIds.length > 0)
  const selectedReason = reasons.find((reason) => reason.reason.gap_reason_id === highlightedReasonId)
  const rejection = lineage.review_events.filter((e) => e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.REJECT).at(-1)
  const pick = (entry: GapEntry) => {
    const canSelect = editable && (!resubmitting || entry.gapIds.some((id) => unlinked.has(id)))
    if (entry.removed) {
      if (!canSelect) return
      // 격자에 칸이 없어 옮겨 가지 않고, 이미 고른 칸에 더하거나 뺀다.
      const key = selectionKey(entry)
      onSelect(new Set(selection.has(key) ? [...selection].filter((k) => k !== key) : [...selection, key]))
      return
    }
    onJump(entry.sheetId, entry.address)
    if (canSelect) onSelect(new Set([entry.address]))
  }
  return (
    <>
      {version.document_version_workflow_status === WORKFLOW.REJECTED && (
        <Banner>
          <span><b>반려된 버전입니다.</b> {rejection?.review_event_review_comment}{' '}
            {resubmitting ? <>소명을 보완해 다시 요청하거나 <Link to={`/upload?ledger=${version.ledger_id}`}>새 파일을 올릴 수 있습니다</Link>.</>
              : <Link to={`/upload?ledger=${version.ledger_id}`}>새 파일을 올려 주세요</Link>}
          </span>
        </Banner>
      )}
      <section className="section">
        <h2>갭 셀<small>누르면 격자에서 그 칸으로 갑니다</small></h2>
        <GapList entries={entries} isSelected={(entry) => (entry.removed || entry.sheetId === sheetId) && selection.has(selectionKey(entry))} canPickRemoved={editable} onPick={pick} />
      </section>
      {editable && <Composer versionId={version.document_version_id} candidates={candidates} selection={selection} onSelect={onSelect} reload={reload} />}
      <section className="section">
        <h2>소명 목록<small>누르면 연결된 셀이 강조됩니다</small></h2>
        <ReasonList reasons={reasons} entries={entries} highlightedReasonId={highlightedReasonId} onHighlight={onHighlight} onJump={onJump} />
        {resubmitting && selectedReason && <ReasonEditor key={splitRevisions(selectedReason).original?.reason_revision_id ?? selectedReason.reason.gap_reason_id} view={selectedReason} entries={entries} reload={reload} />}
      </section>
      {/* 소명이 남았으면 주 동작은 소명 저장이고, 모든 갭에 소명이 붙으면 검토 요청이 주 동작이 된다. */}
      {editable && <ReviewRequest data={data} entries={entries} unlinked={unlinked} resubmitting={resubmitting} onJump={onJump} onSelect={onSelect} reload={reload} />}
      {stage === REVIEW_STAGE.GAPS_NOT_READY && <section className="section"><h2>검토 요청</h2><p className="muted">{GAPS_NOT_READY_TEXT}</p></section>}
      {stage === REVIEW_STAGE.IN_QUEUE && <section className="section"><h2>검토 요청</h2><QueuedNotice data={data} /></section>}
    </>
  )
}
