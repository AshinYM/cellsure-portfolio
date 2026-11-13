import { label } from '../domain/codes'
import { formatAmount } from '../domain/format'
import { describeCell, type GridCellView } from '../domain/grid'

type Props = {
  cell: GridCellView | undefined
  organization: string
  sheetName: string
  /** 갭 셀일 때 견준 기준 값(계획, 고정 승인본). 값이 없으면 글만 보인다 */
  trace?: CellTrace[]
}

export type CellTrace = { label: string; value: string | null }

/** 엑셀의 이름 상자 + 수식 입력줄 자리. 고른 셀이 어떤 숫자로 읽혔는지와 원본 위치를 보여 준다. */
export function CellBar({ cell, organization, sheetName, trace = [] }: Props) {
  if (!cell) {
    return (
      <div className="cellbar" role="group" aria-label="셀 해석">
        <span className="addr">—</span>
        <span className="reading">셀을 고르면 조직·계정·기간과 원본 표현이 여기에 보입니다.</span>
      </div>
    )
  }
  const value = cell.cell
  const reading = value ? describeCell(value) : null
  return (
    <div className="cellbar" role="group" aria-label="셀 해석">
      <span className="addr">{cell.address}</span>
      {value && reading ? (
        <span className="reading">
          <span>{organization} · {cell.row?.data_row_account_key ?? '계정 미확정'}</span>
          <span>{reading.period} {label(reading.valueType)}</span>
          <span>정규 값 <b>{formatAmount(value.cell_value_normalized_value)}</b> {reading.unit}</span>
          {trace.map((item) => <span key={item.label}>{item.label}{item.value != null && <> <b>{formatAmount(item.value)}</b></>}</span>)}
          <span>원본 “{value.cell_value_raw_value}” · {sheetName} {cell.address}</span>
        </span>
      ) : (
        <span className="reading">{cell.text ? `“${cell.text}” · 숫자 칸이 아닙니다` : '빈 칸'}{cell.autoFilled && ' · 코드표로 자동 채운 칸'}</span>
      )}
    </div>
  )
}
