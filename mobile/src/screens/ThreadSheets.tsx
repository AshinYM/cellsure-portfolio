import { useRef, useState } from 'react'
import type { AgentProposal, GapCell, ReasonView } from '../api/types'
import { Icon } from '../components/Icon'
import { cardCopy, findPlaceholders, parseGapCell } from '../domain/thread'

/** M-04 고쳐서 처리. [확인 필요] 칩을 누르면 커서가 빈칸으로 바로 이동한다 */
export function EditSheet({ proposal, busy, onClose, onSubmit }: {
  proposal: AgentProposal
  busy: boolean
  onClose: () => void
  onSubmit: (text: string) => void
}) {
  const copy = cardCopy(proposal)
  const original = typeof proposal.agent_proposal_payload.content === 'string' ? proposal.agent_proposal_payload.content : ''
  const [text, setText] = useState(original)
  const areaRef = useRef<HTMLTextAreaElement | null>(null)
  const changed = text.trim() !== original.trim()
  const tokens = findPlaceholders(text)

  function jumpToToken(start: number, end: number) {
    const el = areaRef.current
    if (!el) return
    el.focus()
    el.setSelectionRange(start, end)
  }

  return (
    <div className="scrim" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <section className="sheet" role="dialog" aria-modal="true" aria-labelledby="edit-title">
        <div className="grip" aria-hidden="true" />
        <header>
          <h2 id="edit-title">{copy.edit}</h2>
          <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}><Icon name="close" size={20} /></button>
        </header>
        {tokens.length > 0 && (
          <div className="token-chips" aria-label="빈칸 바로 채우기">
            {tokens.map((t, i) => (
              <button key={`${t.start}-${i}`} type="button" className="token-chip" onClick={() => jumpToToken(t.start, t.end)}>
                {t.token} 채우기
              </button>
            ))}
          </div>
        )}
        <details>
          <summary>{copy.label.split(' · ')[1] ?? 'Agent'} 원안 보기</summary>
          <p style={{ marginTop: 8, color: 'var(--ink-2)', whiteSpace: 'pre-wrap' }}>{original}</p>
        </details>
        <div className="field" style={{ flex: 1 }}>
          <label htmlFor="final-content">{copy.contentLabel}</label>
          <textarea ref={areaRef} id="final-content" value={text} onChange={(e) => setText(e.target.value)} />
          <span className="hint">Agent 원안과 다르게 고친 내용은 확정 기록에 함께 남아요.</span>
        </div>
        <button type="button" className="btn primary large block" disabled={busy || !text.trim()}
          onClick={() => onSubmit(text.trim())}>
          {changed ? `이 내용으로 ${copy.primary}` : `원안 그대로 ${copy.primary}`}
        </button>
      </section>
    </div>
  )
}

/** 모바일 직접 소명 작성·수정 시트 */
export function ReasonSheet({ exceededGaps, linkedIds, existingReason, busy, onClose, onSave }: {
  exceededGaps: readonly GapCell[]
  linkedIds: ReadonlySet<string>
  existingReason: ReasonView | null
  busy: boolean
  onClose: () => void
  onSave: (opts: { content: string; gapCellIds: string[]; reviseReasonId: string | null; submitAfter: boolean }) => void
}) {
  const defaultIds = existingReason
    ? existingReason.links.map((l) => l.gap_cell_id)
    : exceededGaps.filter((g) => !linkedIds.has(g.gap_cell_id)).map((g) => g.gap_cell_id)
  const initialContent = existingReason
    ? ([...existingReason.revisions].filter((r) => r.reason_revision_reason_kind === 'ORIGINAL').at(-1)?.reason_revision_content ?? '')
    : ''
  const [selected, setSelected] = useState<Set<string>>(() => new Set(defaultIds))
  const [content, setContent] = useState(initialContent)

  const toggle = (id: string) => setSelected((prev) => {
    const next = new Set(prev)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  })

  const selectable = exceededGaps.filter((g) =>
    !linkedIds.has(g.gap_cell_id) || (existingReason?.links.some((l) => l.gap_cell_id === g.gap_cell_id) ?? false))
  const canSubmit = !busy && content.trim().length > 0 && selected.size > 0

  return (
    <div className="scrim" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <section className="sheet" role="dialog" aria-modal="true" aria-labelledby="reason-sheet-title">
        <div className="grip" aria-hidden="true" />
        <header>
          <h2 id="reason-sheet-title">{existingReason ? '소명 보완·수정' : '소명 작성'}</h2>
          <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}><Icon name="close" size={20} /></button>
        </header>
        <div className="gap-list" style={{ maxHeight: 160, overflowY: 'auto' }}>
          {selectable.map((g) => {
            const p = parseGapCell(g)
            return (
              <div key={g.gap_cell_id} className="gap-item">
                <label>
                  <input type="checkbox" checked={selected.has(g.gap_cell_id)} onChange={() => toggle(g.gap_cell_id)} />
                  <span className="meta">
                    <b>{p.accountKey}</b>
                    <span className="muted">{p.periodLabel}</span>
                  </span>
                </label>
                <span className="delta">{p.deltaText}</span>
              </div>
            )
          })}
        </div>
        <div className="field" style={{ flex: 1 }}>
          <label htmlFor="reason-content">소명 내용</label>
          <textarea id="reason-content" value={content} onChange={(e) => setContent(e.target.value)}
            placeholder="계획이나 직전 승인본과 달라진 이유를 적어 주세요." />
          <span className="hint">선택한 {selected.size}칸에 연결됩니다.</span>
        </div>
        <button type="button" className="btn primary large block" disabled={!canSubmit}
          onClick={() => onSave({ content: content.trim(), gapCellIds: [...selected], reviseReasonId: existingReason?.reason.gap_reason_id ?? null, submitAfter: true })}>
          소명 저장 및 검토 요청
        </button>
        <button type="button" className="btn block" disabled={!canSubmit}
          onClick={() => onSave({ content: content.trim(), gapCellIds: [...selected], reviseReasonId: existingReason?.reason.gap_reason_id ?? null, submitAfter: false })}>
          소명만 저장
        </button>
      </section>
    </div>
  )
}

/** 경영기획 직접 반려 시트(사유 필수) */
export function RejectSheet({ busy, onClose, onReject }: {
  busy: boolean
  onClose: () => void
  onReject: (comment: string) => void
}) {
  const [comment, setComment] = useState('')
  return (
    <div className="scrim" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <section className="sheet" role="dialog" aria-modal="true" aria-labelledby="reject-sheet-title">
        <div className="grip" aria-hidden="true" />
        <header>
          <h2 id="reject-sheet-title">반려 사유 입력</h2>
          <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}><Icon name="close" size={20} /></button>
        </header>
        <div className="field" style={{ flex: 1 }}>
          <label htmlFor="reject-comment">반려 사유</label>
          <textarea id="reject-comment" value={comment} onChange={(e) => setComment(e.target.value)}
            placeholder="보완이 필요한 계정·월과 이유를 적어 주세요." />
          <span className="hint">확정하면 조직 책임 정·부에게 반려 알림을 보냅니다.</span>
        </div>
        <button type="button" className="btn danger large block" disabled={busy || !comment.trim()}
          onClick={() => onReject(comment.trim())}>
          반려 확정
        </button>
      </section>
    </div>
  )
}
