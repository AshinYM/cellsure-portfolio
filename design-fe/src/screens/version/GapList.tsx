import { useState, type ReactNode } from 'react'
import type { ReasonView } from '../../api/schema'
import { Delta } from '../../components/ui'
import { formatDelta, formatMonth, joinKept } from '../../domain/format'
import { splitRevisions, type GapEntry } from '../../domain/marks'
import type { Jump } from './types'

type GapListProps = {
  entries: GapEntry[]
  /** 선택 표시할 셀(시트 ID + 주소) */
  isSelected?: (entry: GapEntry) => boolean
  /** 없어진 줄도 누를 수 있는지. 격자에 옮겨 갈 칸이 없어, 소명 대상으로 고를 때만 켠다 */
  canPickRemoved?: boolean
  onPick: (entry: GapEntry) => void
  /** 목록의 접근성 이름. 한 패널에 목록이 여럿일 때 구분한다 */
  label?: string
  /** 전체 / 미소명만 필터 칩을 표시할지 */
  filterable?: boolean
  /** 고른 칸 바로 아래에 펼쳐 보일 내용(경영기획 검토의 연결 소명) */
  renderSelected?: (entry: GapEntry) => ReactNode
}

/** 갭 셀 점프 목록. 수천 행 격자를 스크롤해 찾지 않고 갭으로 바로 간다. */
export function GapList({ entries, isSelected, canPickRemoved = false, onPick, label, filterable = false, renderSelected }: GapListProps) {
  const [unexplainedOnly, setUnexplainedOnly] = useState(false)
  if (entries.length === 0) return <p className="muted">갭이 없습니다.</p>
  const unexplainedCount = entries.filter((entry) => entry.reasonIds.length === 0).length
  const visible = filterable && unexplainedOnly ? entries.filter((entry) => entry.reasonIds.length === 0) : entries
  return (
    <>
      {filterable && (
        <div className="gap-filter-chips" role="group" aria-label="갭 목록 필터">
          <button type="button" className="gap-chip" aria-pressed={!unexplainedOnly} onClick={() => setUnexplainedOnly(false)}>전체 {entries.length}</button>
          <button type="button" className="gap-chip" aria-pressed={unexplainedOnly} onClick={() => setUnexplainedOnly(true)}>미소명만 {unexplainedCount}</button>
        </div>
      )}
      {visible.length === 0 ? (
        <p className="muted">미소명 갭 칸이 없습니다.</p>
      ) : (
        <ul className="jump" aria-label={label}>
          {visible.map((entry) => (
            <li key={entry.cellId}>
              {/* 없어진 줄은 이번 버전 격자에 칸이 없어 옮겨 갈 곳이 없다. 소명을 쓸 때만 목록에서 고른다. */}
              <button type="button" aria-pressed={isSelected?.(entry) ?? false} aria-disabled={entry.removed && !canPickRemoved} onClick={() => { if (!entry.removed || canPickRemoved) onPick(entry) }}>
                <span className="addr">{entry.removed ? '삭제' : entry.address}</span>
                <span>
                  {entry.account ?? '계정 미확정'} <small>{formatMonth(entry.periodStart)}</small><br />
                  <small>
                    {entry.planDelta != null && <>계획 대비 <Delta value={entry.planDelta} account={entry.account} /> </>}
                    {entry.estimateDelta != null && <>· 추정 변경 <Delta value={entry.estimateDelta} account={entry.account} /></>}
                  </small>
                </span>
                <span className="tag">{entry.reasonIds.length > 0 ? '소명 연결' : '소명 없음'}</span>
              </button>
              {renderSelected && isSelected?.(entry) && <div className="jump-detail">{renderSelected(entry)}</div>}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

type ReasonListProps = {
  reasons: ReasonView[]
  entries: GapEntry[]
  highlightedReasonId: string | null
  onHighlight: (reasonId: string | null) => void
  onJump: Jump
  /** 이 소명들만 보인다(번호는 전체 목록 기준 그대로). 갭 셀 아래에 펼칠 때 쓴다 */
  only?: readonly string[]
  /** 누를 수 없는 카드로 보인다(눌림 표시·전체 계정 펼침 없음) */
  readOnly?: boolean
}

const accountParts = (view: ReasonView) => view.account_amounts.map((a) => `${a.data_row_account_key ?? '계정 미확정'} ${formatDelta(a.amount)}`)

export function amountSummary(view: ReasonView): string {
  return joinKept(accountParts(view))
}

/** 접은 소명 목록에서 보일 계정 수 */
const BRIEF_ACCOUNT_LIMIT = 3

/** 소명 목록에 접어 보이는 금액 요약. 앞의 limit개 계정만 온전한 금액으로 보이고 나머지는 개수로 줄인다(숫자를 중간에서 자르지 않는다) */
export function amountBrief(view: ReasonView, limit: number): string {
  const parts = accountParts(view)
  if (parts.length <= limit) return joinKept(parts)
  return joinKept([...parts.slice(0, limit), `외 ${parts.length - limit}개 계정`])
}

/** 소명 목록. 누르면 연결된 셀이 격자에서 강조된다(FR-M3-10). */
export function ReasonList({ reasons, entries, highlightedReasonId, onHighlight, onJump, only, readOnly = false }: ReasonListProps) {
  if (reasons.length === 0) return <p className="muted">아직 소명이 없습니다.</p>
  return (
    <ul className="jump reasons">
      {reasons.map((view, index) => {
        const id = view.reason.gap_reason_id
        if (only && !only.includes(id)) return null
        const cells = entries.filter((e) => e.reasonIds.includes(id))
        const pick = () => {
          const next = highlightedReasonId === id ? null : id
          const first = cells.find((cell) => !cell.removed)
          onHighlight(next)
          if (next && first) onJump(first.sheetId, first.address)
        }
        const body = <>
          <span className="addr">{index + 1}</span>
          <span><span className="reason-body">{splitRevisions(view).original?.reason_revision_content}</span><small>{!readOnly && highlightedReasonId === id ? amountSummary(view) : amountBrief(view, BRIEF_ACCOUNT_LIMIT)}</small></span>
          <span className="tag">{cells.length}칸{cells.length === 1 ? ' 메모' : ''}</span>
        </>
        return (
          <li key={id}>
            {readOnly ? <div className="reason-card">{body}</div> : <button type="button" aria-pressed={highlightedReasonId === id} onClick={pick}>{body}</button>}
          </li>
        )
      })}
    </ul>
  )
}
