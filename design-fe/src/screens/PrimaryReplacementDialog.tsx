import { useRef, useState } from 'react'
import { api } from '../api/endpoints'
import { errorMessage } from '../api/client'
import type { Organization } from '../api/schema'
import type { PreviousPrimaryAfter, PrimaryReplacementInput, PrimaryReplacementResult } from '../api/userAssignments'
import { useAsync } from '../app/hooks'
import { ROLE } from '../domain/codes'
import { primaryReplacementView } from '../domain/userAssignments'
import { Dialog } from '../components/ui'

type Props = { organization: Organization; targetId: string; onCancel: () => void; onSaved: (result: PrimaryReplacementResult) => void }

function usePrimaryReplacement({ organization, targetId, onSaved }: Props) {
  const snapshot = useAsync(() => api.users(), [])
  const view = primaryReplacementView(snapshot.data ?? [], organization.organization_id, targetId)
  const [after, setAfter] = useState<PreviousPrimaryAfter>('RELEASE')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [reviewRequired, setReviewRequired] = useState(false)
  const pending = useRef(false)
  const canConfirm = !busy && !snapshot.loading && !snapshot.error && !view.issue && (after !== 'BACKUP' || view.backups.length === 0)
  const confirm = async () => {
    if (!canConfirm || pending.current || !view.target || !view.primary || !view.membership) return
    if (reviewRequired) { setReviewRequired(false); return }
    const input: PrimaryReplacementInput = {
      app_user_id: targetId, app_user_row_version: view.target.user.app_user_row_version,
      current_primary_app_user_id: view.primary.user.app_user_id,
      current_primary_organization_member_row_version: view.membership.organization_member_row_version,
      current_primary_after: after,
    }
    pending.current = true
    setBusy(true)
    try {
      const result = await api.replacePrimary(organization.organization_id, input)
      onSaved(result)
    } catch (error) {
      setMessage(errorMessage(error))
      setReviewRequired(true)
      setAfter('RELEASE')
      snapshot.reload()
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  return { snapshot, view, after, setAfter, busy, message, reviewRequired, canConfirm, confirm }
}

function PreviousPrimaryChoice({ after, onChange, backups }: {
  after: PreviousPrimaryAfter; onChange: (value: PreviousPrimaryAfter) => void; backups: string[]
}) {
  return (
    <section>
      <h3 className="assign-heading">기존 담당자 처리</h3>
      <div className="assign-grid" role="radiogroup" aria-label="기존 담당자 처리">
        <label className="assign-cell">
          <input type="radio" name="previous-primary" aria-label="담당 해제" checked={after === 'RELEASE'} onChange={() => onChange('RELEASE')} />
          <span><b>담당 해제</b><small>이 조직의 담당 권한을 해제합니다.</small></span>
        </label>
        <label className="assign-cell">
          <input type="radio" name="previous-primary" aria-label="책임 부로 유지" aria-describedby="replacement-backup" checked={after === 'BACKUP'} disabled={backups.length > 0} onChange={() => onChange('BACKUP')} />
          <span><b>책임 부로 유지</b><small id="replacement-backup">{backups.length ? `${backups.join(', ')}님이 책임 부를 맡고 있습니다.` : '기존 담당자가 책임 부로 계속 참여합니다.'}</small></span>
        </label>
      </div>
    </section>
  )
}

/** UI-02. 조회한 기존 정과 버전을 확정할 때만 원자적 교체 요청을 보낸다. */
export function PrimaryReplacementDialog(props: Props) {
  const state = usePrimaryReplacement(props)
  const { snapshot, view, after, busy, message, reviewRequired } = state
  const close = () => { if (!busy) props.onCancel() }
  const actions = <button type="button" className="btn primary" disabled={!state.canConfirm} onClick={() => void state.confirm()}>
    {busy ? '교체하는 중…' : reviewRequired ? '변경 내용 확인' : '책임 정 교체 확정'}
  </button>
  return (
    <Dialog title="책임 정 교체" onClose={close} closeDisabled={busy} actions={actions} className="assign-dialog">
      {snapshot.loading && <p role="status">최신 담당자 정보를 확인하는 중입니다.</p>}
      {snapshot.error != null && <div role="alert"><p>{errorMessage(snapshot.error)}</p><button type="button" className="btn" disabled={busy || snapshot.loading} onClick={snapshot.reload}>다시 조회</button></div>}
      {snapshot.data && (
        <fieldset className="assign-form" disabled={busy || snapshot.loading || snapshot.error != null}>
          <dl className="replacement-summary">
            <div><dt>대상 조직</dt><dd>{props.organization.organization_name}</dd></div>
            <div><dt>기존 책임 정</dt><dd>{view.primary?.user.app_user_display_name ?? '—'}</dd></div>
            <div><dt>새 책임 정</dt><dd>{view.target?.user.app_user_display_name ?? '—'}</dd></div>
          </dl>
          {view.target?.user.app_user_role === ROLE.PLANNING && <p className="hint">교체하면 새 책임 정의 역할이 경영기획에서 조직 담당자로 변경됩니다.</p>}
          {view.issue ? <p className="form-error" role="alert">{view.issue}</p> : <PreviousPrimaryChoice after={after} onChange={state.setAfter} backups={view.backups.map(({ user }) => user.app_user_display_name)} />}
          {!view.issue && <p className="hint">{view.primary?.user.app_user_display_name}님은 {after === 'RELEASE' ? '담당에서 해제' : '책임 부로 변경'}되고, {view.target?.user.app_user_display_name}님이 책임 정을 맡습니다.</p>}
        </fieldset>
      )}
      {message && <p className="form-error" role="alert">{message}</p>}
      {reviewRequired && !snapshot.loading && !snapshot.error && <p className="hint">현재 배정을 다시 조회했습니다. 변경 내용을 확인한 뒤 다시 확정해 주세요.</p>}
    </Dialog>
  )
}
