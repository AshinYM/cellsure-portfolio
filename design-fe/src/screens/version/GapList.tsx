import type { ReasonView } from '../../api/schema'
import { Delta } from '../../components/ui'
import { formatDelta, formatMonth } from '../../domain/format'
import { splitRevisions, type GapEntry } from '../../domain/marks'
import type { Jump } from './VersionWorkspace'

type GapListProps = {
  entries: GapEntry[]
  /** 선택 표시할 셀(시트 ID + 주소) */
  isSelected?: (entry: GapEntry) => boolean
  onPick: (entry: GapEntry) => void
}

/** 갭 셀 점프 목록. 수천 행 격자를 스크롤해 찾지 않고 갭으로 바로 간다. */
export function GapList({ entries, isSelected, onPick }: GapListProps) {
  if (entries.length === 0) return <p className="muted">갭이 없습니다.</p>
  return (
    <ul className="jump">
      {entries.map((entry) => (
        <li key={entry.cellId}>
          {/* 없어진 줄은 이번 버전 격자에 칸이 없어 옮겨 갈 곳이 없다. 목록에만 보인다. */}
          <button type="button" aria-pressed={isSelected?.(entry) ?? false} aria-disabled={entry.removed} onClick={() => { if (!entry.removed) onPick(entry) }}>
            <span className="addr">{entry.removed ? '삭제' : entry.address}</span>
            <span>
              {entry.account ?? '계정 미확정'} <small>{formatMonth(entry.periodStart)}</small><br />
              <small>
                {entry.planDelta != null && <>계획 대비 <Delta value={entry.planDelta} /> </>}
                {entry.estimateDelta != null && <>· 추정 변경 <Delta value={entry.estimateDelta} /></>}
              </small>
            </span>
            <span className="tag">{entry.reasonIds.length > 0 ? '소명 연결' : '소명 없음'}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

type ReasonListProps = {
  reasons: ReasonView[]
  entries: GapEntry[]
  highlightedReasonId: string | null
  onHighlight: (reasonId: string | null) => void
  onJump: Jump
}

export function amountSummary(view: ReasonView): string {
  return view.account_amounts.map((a) => `${a.data_row_account_key ?? '계정 미확정'} ${formatDelta(a.amount)}`).join(' · ')
}

/** 소명 목록. 누르면 연결된 셀이 격자에서 강조된다(FR-M3-10). */
export function ReasonList({ reasons, entries, highlightedReasonId, onHighlight, onJump }: ReasonListProps) {
  if (reasons.length === 0) return <p className="muted">아직 소명이 없습니다.</p>
  return (
    <ul className="jump">
      {reasons.map((view, index) => {
        const id = view.reason.gap_reason_id
        const cells = entries.filter((e) => e.reasonIds.includes(id))
        const pick = () => {
          const next = highlightedReasonId === id ? null : id
          onHighlight(next)
          if (next && cells[0]) onJump(cells[0].sheetId, cells[0].address)
        }
        return (
          <li key={id}>
            <button type="button" aria-pressed={highlightedReasonId === id} onClick={pick}>
              <span className="addr">{index + 1}</span>
              <span>{splitRevisions(view).original?.reason_revision_content}<br /><small>{amountSummary(view)}</small></span>
              <span className="tag">{cells.length}칸{cells.length === 1 ? ' 메모' : ''}</span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
