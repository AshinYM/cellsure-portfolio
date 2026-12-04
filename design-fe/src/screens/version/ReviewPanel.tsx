import { useState } from 'react'
import { api } from '../../api/endpoints'
import type { ReasonView } from '../../api/schema'
import { useSession } from '../../app/session'
import { Icon } from '../../components/Icon'
import { Dialog, Field, useAction, useToast } from '../../components/ui'
import { label, WORKFLOW } from '../../domain/codes'
import { formatDateTime } from '../../domain/format'
import { splitRevisions, type GapEntry } from '../../domain/marks'
import { GAPS_NOT_READY_TEXT, REASON_PENDING_LABEL, REVIEW_STAGE, revocationBlock } from '../../domain/reviewStage'
import { GapList, ReasonList } from './GapList'
import { approvalEventOf, isResubmittableVersion, stageOf, versionLabel, versionOfEvent, type VersionData } from './useVersionData'
import type { Jump } from './types'

type Props = {
  data: VersionData
  entries: GapEntry[]
  onJump: Jump
  highlightedReasonId: string | null
  onHighlight: (reasonId: string | null) => void
  reload: () => void
}

type Decision = 'approve' | 'reject' | 'revoke'

/** 업로더 본인의 소명 정리는 MVP 미지원이다(서버 409 DECISION_REQUIRED, D-20). */
const OWN_UPLOAD_PLANNING_TEXT = '올린 사람의 소명 정리는 지원하지 않습니다. 다른 경영기획 담당자가 정리합니다.'

/** 소명 원문은 읽기 전용으로 두고, 경영기획 정리본을 따로 저장한다(FR-M3-11). */
/** 고른 소명의 원문과 정리본. 정리본은 검토 큐에서만 쓰고(BE도 큐가 아니면 409), 그 밖에는 저장된 정리본을 읽기만 한다. */
/** blocked: 편집 자리는 보이되 저장을 막는 이유(업로더 본인의 소명 정리, D-20). 원문은 위 소명 목록 항목이 보여 주므로 정리본만 다룬다. */
function ReasonDetail({ view, reload, editable, blocked }: { view: ReasonView; reload: () => void; editable: boolean; blocked: string | null }) {
  const { original, planning } = splitRevisions(view)
  const [draft, setDraft] = useState(planning?.reason_revision_content ?? original?.reason_revision_content ?? '')
  const save = useAction()
  const notify = useToast()
  if (!original) return null
  const savePlanning = () => save.run(async () => {
    await api.savePlanningRevision(view.reason.gap_reason_id, { based_on_reason_revision_id: original.reason_revision_id, reason_revision_content: draft })
    notify('소명 정리본을 저장했습니다. 조직 소명 원문은 그대로 남습니다.')
    reload()
  })
  return (
    <>
      {!editable && planning && (
        <>
          <p className="label muted" style={{ marginBottom: 4 }}>소명 정리본 · {formatDateTime(planning.reason_revision_written_at)} 저장본</p>
          <p className="quote">{planning.reason_revision_content}</p>
        </>
      )}
      {editable && <>
        <Field label="소명 정리본" hint={planning ? `${formatDateTime(planning.reason_revision_written_at)} 저장본` : '처음에는 조직 소명을 불러옵니다. 고쳐서 따로 저장하세요.'} error={save.error}>
          {(props) => <textarea {...props} value={draft} onChange={(event) => setDraft(event.target.value)} />}
        </Field>
        <div className="row-actions">
          <button type="button" className="btn primary" disabled={save.busy || draft.trim() === '' || blocked != null} onClick={savePlanning}>{save.busy ? '저장하는 중…' : '정리본 저장'}</button>
          <button type="button" className="btn quiet" onClick={() => setDraft(original.reason_revision_content)}>원문 다시 불러오기</button>
        </div>
        {blocked && <p className="hint muted" style={{ marginTop: 6 }}>{blocked}</p>}
      </>}
    </>
  )
}

function History({ data }: { data: VersionData }) {
  const { userName } = useSession()
  const { lineage } = data
  const versionNo = (versionId: string) => lineage.versions.find((v) => v.document_version_id === versionId)?.document_version_version_no
  const items = [
    ...lineage.versions.map((v) => ({ at: v.document_version_created_at, kind: `v${v.document_version_version_no} 파일 코멘트`, text: v.document_version_upload_comment, by: v.app_user_id })),
    ...lineage.review_events.map((e) => ({ at: e.review_event_acted_at, kind: `v${versionNo(e.document_version_id)} ${label(e.review_event_action)}`, text: e.review_event_review_comment ?? '', by: e.app_user_id })),
  ].sort((a, b) => b.at.localeCompare(a.at))
  return (
    <dl className="kv">
      {items.map((item, index) => (
        <div key={index} style={{ display: 'contents' }}>
          <dt>{formatDateTime(item.at)}</dt>
          <dd><b>{item.kind}</b> {item.text && `“${item.text}”`} <span className="muted">· {userName(item.by)}</span></dd>
        </div>
      ))}
    </dl>
  )
}

const DONE: Record<Decision, (organization: string, versionNo: number) => string> = {
  approve: (organization, versionNo) => `승인했습니다. ${organization}의 현재 반영 버전은 v${versionNo}입니다.`,
  reject: () => '반려했습니다. 책임 정·부에게 반려 알림을 보냅니다.',
  revoke: () => '승인을 철회했습니다. 철회 기록이 남았습니다.',
}

type DecisionDialogProps = { decision: Decision; data: VersionData; organization: string; revokeApprovalId: string | null; onClose: () => void; onDone: () => void }

/** 판단 확인 상자. 무엇이 바뀌는지 먼저 보여 주고 확인받는다. */
function DecisionDialog({ decision, data, organization, revokeApprovalId, onClose, onDone }: DecisionDialogProps) {
  const { recognition, lineage } = data
  const version = recognition.version
  const [comment, setComment] = useState('')
  const action = useAction()
  const notify = useToast()
  const current = versionOfEvent(lineage, lineage.ledger.current_review_event_id)

  const confirm = () => action.run(async () => {
    const base = { parse_run_id: recognition.parse_run.parse_run_id, document_version_row_version: version.document_version_row_version }
    if (decision === 'approve') await api.approve(version.document_version_id, base)
    if (decision === 'reject') await api.reject(version.document_version_id, { ...base, review_event_review_comment: comment })
    if (decision === 'revoke') {
      if (!revokeApprovalId) return
      await api.revoke(version.document_version_id, { revoked_review_event_id: revokeApprovalId, document_version_row_version: version.document_version_row_version })
    }
    notify(DONE[decision](organization, version.document_version_version_no))
    onDone()
  })
  const error = action.error && <p className="form-error" role="alert">{action.error}</p>

  if (decision === 'approve') {
    return (
      <Dialog title="이 버전을 승인합니다" onClose={onClose} actions={<button type="button" className="btn primary" disabled={action.busy} onClick={confirm}>{action.busy ? '승인하는 중…' : '승인'}</button>}>
        <p>{organization}의 현재 반영 버전이 <b>{versionLabel(current)} → v{version.document_version_version_no}</b>로 바뀝니다. 이전 버전은 이력으로 남습니다.</p>
        {error}
      </Dialog>
    )
  }
  if (decision === 'reject') {
    return (
      <Dialog title="이 버전을 반려합니다" onClose={onClose} actions={<button type="button" className="btn danger" disabled={action.busy || comment.trim() === ''} onClick={confirm}>{action.busy ? '반려하는 중…' : '반려'}</button>}>
        <Field label="반려 사유" hint={`${organization} 책임 정·부에게 반려 알림이 갑니다.`} error={action.error}>
          {(props) => <textarea {...props} required value={comment} onChange={(event) => setComment(event.target.value)} />}
        </Field>
      </Dialog>
    )
  }
  return (
    <Dialog title="승인을 철회합니다" onClose={onClose} actions={<button type="button" className="btn danger" disabled={action.busy || revokeApprovalId == null} onClick={confirm}>{action.busy ? '철회하는 중…' : '승인 철회'}</button>}>
      <p>반영 상태가 승인 전으로 돌아갑니다. 마감된 회차는 다시 열립니다.</p>
      {error}
    </Dialog>
  )
}

/** 검토 큐에 있는 버전의 승인·반려 버튼. 올린 사람 본인은 누를 수 없다. */
function DecideButtons({ isOwnUpload, onDecide }: { isOwnUpload: boolean; onDecide: (decision: Decision) => void }) {
  return (
    <>
      {isOwnUpload && <p className="muted" style={{ marginBottom: 8 }}>올린 사람은 승인·반려할 수 없습니다. 다른 경영기획 담당자가 처리합니다.</p>}
      <div className="row-actions">
        <button type="button" className="btn primary" disabled={isOwnUpload} onClick={() => onDecide('approve')}><Icon name="check" size={15} />승인</button>
        <button type="button" className="btn danger" disabled={isOwnUpload} onClick={() => onDecide('reject')}><Icon name="close" size={15} />반려</button>
      </div>
    </>
  )
}

/** 검토·승인(UI-11)의 판단. 승인·반려·철회는 파일 전체 단위라 격자 위 오른쪽에 둔다(QA 12/4). */
export function ReviewDecision({ data, entries, reload }: { data: VersionData; entries: GapEntry[]; reload: () => void }) {
  const { identity, orgName, reload: reloadSession } = useSession()
  const { recognition, lineage } = data
  const version = recognition.version
  const [decision, setDecision] = useState<Decision | null>(null)
  const status = version.document_version_workflow_status
  const isOwnUpload = version.app_user_id === identity.user.app_user_id
  const approval = status === WORKFLOW.APPROVED ? approvalEventOf(lineage, version.document_version_id) : undefined
  const revokeBlock = approval ? revocationBlock(version, approval.review_event_id, lineage, identity.user.app_user_id) : null
  const stage = stageOf(data)
  const finish = (done: Decision) => {
    setDecision(null)
    reload()
    if (done === 'revoke') reloadSession()
  }
  const explainedCount = entries.filter((e) => e.reasonIds.length > 0).length
  const turnText = stage === REVIEW_STAGE.IN_QUEUE
    ? '검토 요청 완료 · 경영기획 차례'
    : stage === REVIEW_STAGE.REASON_PENDING
      ? '검토 요청 전 · 조직 차례'
      : stage === REVIEW_STAGE.GAPS_NOT_READY
        ? '갭 계산 대기'
        : null
  return (
    <div className="review-decision" role="group" aria-label="판단">
      {turnText && <span className={stage === REVIEW_STAGE.IN_QUEUE ? 'sticky-status ok' : 'sticky-status warn'}>조직 소명 {explainedCount}/{entries.length} · {turnText}</span>}
      {/* 승인·반려는 검토 큐에 있는 버전만 한다. 소명 전이면 서버도 409로 거부한다. */}
      {stage === REVIEW_STAGE.GAPS_NOT_READY && <p className="muted">{GAPS_NOT_READY_TEXT}</p>}
      {stage === REVIEW_STAGE.REASON_PENDING && <p className="muted">{REASON_PENDING_LABEL}입니다. 조직이 기준 초과 갭에 소명을 모두 붙여 검토를 요청하면 승인·반려할 수 있습니다.</p>}
      {stage === REVIEW_STAGE.IN_QUEUE && <DecideButtons isOwnUpload={isOwnUpload} onDecide={setDecision} />}
      {approval && <button type="button" className="btn" disabled={revokeBlock != null} onClick={() => setDecision('revoke')}>승인 철회</button>}
      {revokeBlock && <p className="hint muted">{revokeBlock}</p>}
      {status === WORKFLOW.REJECTED && <p className="muted">반려한 버전입니다. {isResubmittableVersion(data) ? '반려 · 조직 차례입니다. 조직이 소명을 보완해 검토를 재요청하거나 엑셀을 고쳐 새 버전을 올리면 다시 검토합니다.' : '소명할 갭이 없거나 최신 반려본이 아니어서, 조직이 엑셀을 고쳐 새 버전을 올려야 다시 검토합니다.'}</p>}
      {status === WORKFLOW.SUPERSEDED && <p className="muted">대체된 버전이라 판단할 수 없습니다.</p>}
      {decision && <DecisionDialog key={decision} decision={decision} data={data} organization={orgName(lineage.ledger.organization_id)} revokeApprovalId={revokeBlock == null ? approval?.review_event_id ?? null : null} onClose={() => setDecision(null)} onDone={() => finish(decision)} />}
    </div>
  )
}

/** 검토·승인(UI-11)의 오른쪽. 갭 셀을 누르면 그 칸으로 가고 아래에 연결된 소명이 열린다(QA 12/4). */
export function ReviewPanel({ data, entries, onJump, highlightedReasonId, onHighlight, reload }: Props) {
  const { identity } = useSession()
  const { recognition, reasons } = data
  const [pickedCellId, setPickedCellId] = useState<string | null>(null)
  const isOwnUpload = recognition.version.app_user_id === identity.user.app_user_id
  const editable = stageOf(data) === REVIEW_STAGE.IN_QUEUE
  const pick = (entry: GapEntry) => {
    // 같은 갭 셀을 다시 누르면 펼친 소명을 닫는다.
    if (entry.cellId === pickedCellId) {
      setPickedCellId(null)
      onHighlight(null)
      return
    }
    setPickedCellId(entry.cellId)
    onHighlight(entry.reasonIds[0] ?? null)
    onJump(entry.sheetId, entry.address)
  }
  const reasonsOf = (entry: GapEntry) => {
    const linked = reasons.filter((view) => entry.reasonIds.includes(view.reason.gap_reason_id))
    if (linked.length === 0) return <p className="muted">연결된 소명이 없습니다.</p>
    return <>
      <ReasonList readOnly reasons={reasons} only={entry.reasonIds} entries={entries} highlightedReasonId={highlightedReasonId} onHighlight={onHighlight} onJump={onJump} />
      {linked.map((view) => <ReasonDetail key={view.reason.gap_reason_id} view={view} reload={reload} editable={editable} blocked={isOwnUpload ? OWN_UPLOAD_PLANNING_TEXT : null} />)}
    </>
  }
  return (
    <>
      <section className="section">
        <h2>갭 셀 <small>누르면 그 칸으로 가고 아래에 소명이 열립니다</small></h2>
        <GapList filterable entries={entries} isSelected={(entry) => entry.cellId === pickedCellId} onPick={pick} renderSelected={reasonsOf} />
      </section>
      <section className="section">
        <details className="history-details">
          <summary>이 원장의 판단 이력</summary>
          <div style={{ marginTop: 10 }}><History data={data} /></div>
        </details>
      </section>
    </>
  )
}
