import { useEffect, useMemo, useRef, useState } from 'react'
import { parseAddress, rectangle, type GridModel } from '../domain/grid'
import { rangeLabel } from '../domain/sheet'

export type SheetRange = {
  /** 범위의 시작 칸(엑셀의 고정점). 한 칸만 골랐으면 null */
  anchor: string | null
  /** 고른 칸 전체(활성 칸 포함). 아무것도 안 골랐으면 빈 배열 */
  cells: readonly string[]
  has: (address: string) => boolean
  /** 이름 상자에 보일 이름(B1 또는 B1:C2) */
  name: string
  columns: ReadonlySet<string>
  rows: ReadonlySet<number>
  /** Shift로 넓힐 때: 고정점이 없으면 지금 칸을 고정점으로 둔다 */
  extendFrom: (current: string) => void
  collapse: () => void
  setAnchor: (address: string | null) => void
  /** 끌기 시작·끝 */
  beginDrag: (address: string) => void
  isDragging: () => boolean
}

/**
 * 엑셀식 범위 선택. 활성 칸(cursor.active)이 범위의 움직이는 끝이고, 고정점(anchor)과 함께 직사각형을 만든다.
 * 여러 셀 선택 모드(갭 소명)에서는 쓰지 않는다.
 */
export function useSheetRange(model: GridModel, active: string | null, enabled: boolean, sheetKey: string): SheetRange {
  const [anchor, setAnchor] = useState<string | null>(null)
  const dragging = useRef(false)

  useEffect(() => {
    const stop = () => (dragging.current = false)
    window.addEventListener('mouseup', stop)
    return () => window.removeEventListener('mouseup', stop)
  }, [])

  // 시트를 바꾸면 이전 시트의 고정점은 뜻이 없다. 모델은 다시 불러올 때마다 새로 만들어지므로 시트 키로 판단한다.
  useEffect(() => setAnchor(null), [sheetKey])

  const cells = useMemo(() => {
    if (!enabled || !active) return []
    return anchor && anchor !== active ? rectangle(model, anchor, active) : [active]
  }, [enabled, model, anchor, active])

  const lookup = useMemo(() => new Set(cells), [cells])
  const columns = useMemo(() => new Set(cells.flatMap((address) => parseAddress(address)?.column ?? [])), [cells])
  const rows = useMemo(() => new Set(cells.flatMap((address) => parseAddress(address)?.row ?? [])), [cells])

  return {
    anchor: anchor !== active ? anchor : null,
    cells,
    has: (address) => lookup.has(address),
    name: active ? rangeLabel(anchor ?? active, active) : '',
    columns,
    rows,
    extendFrom: (current) => setAnchor((existing) => existing ?? current),
    collapse: () => setAnchor(null),
    setAnchor,
    beginDrag: (address) => {
      dragging.current = true
      setAnchor(address)
    },
    isDragging: () => dragging.current,
  }
}
