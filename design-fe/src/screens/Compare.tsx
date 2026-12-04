import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { Cell, DataRow, Difference, Lineage } from '../api/schema'
import { useAsync } from '../app/hooks'
import { FilterCard } from '../components/cards'
import { Async, Delta, Empty, Page, SortHeader, Status, type SortDirection } from '../components/ui'
import { label } from '../domain/codes'
import { formatAmount, formatDelta, formatMonth, ledgerLabel } from '../domain/format'

type Comparison = { differences: Difference[]; rowById: Map<string, DataRow> }

/** 차이 응답에는 줄(조직·계정) 정보가 없어 두 버전의 격자에서 줄을 찾아 붙인다. */
async function loadComparison(left: string, right: string): Promise<Comparison> {
  const differences = await api.compare(left, right)
  const runIds = [...new Set(differences.flatMap((d) => [d.left_cell?.parse_run_id, d.right_cell?.parse_run_id]).filter((id): id is string => id != null))]
  const grids = await Promise.all(runIds.map((id) => api.grid(id)))
  return { differences, rowById: new Map(grids.flatMap((g) => g.rows).map((r) => [r.data_row_id, r])) }
}

function cellText(cell: Cell | null): string {
  if (!cell) return '없음'
  return cell.cell_value_normalized_value != null ? formatAmount(cell.cell_value_normalized_value) : `“${cell.cell_value_raw_value}”`
}

type SortKey = 'account' | 'month' | 'left' | 'right' | 'delta'
type DiffRow = { difference: Difference; cell: Cell; account: string; month: string }

function numericOf(raw: string | null | undefined, abs = false): number | null {
  if (raw == null || raw === '') return null
  const value = Number(raw)
  if (!Number.isFinite(value)) return null
  return abs ? Math.abs(value) : value
}

function compareRows(a: DiffRow, b: DiffRow, key: SortKey, direction: Exclude<SortDirection, null>): number {
  const dir = direction === 'asc' ? 1 : -1
  if (key === 'account') return a.account.localeCompare(b.account, 'ko') * dir
  if (key === 'month') return a.month.localeCompare(b.month) * dir
  const av = key === 'delta'
    ? numericOf(a.difference.delta, true)
    : numericOf(key === 'left' ? a.difference.left_cell?.cell_value_normalized_value : a.difference.right_cell?.cell_value_normalized_value)
  const bv = key === 'delta'
    ? numericOf(b.difference.delta, true)
    : numericOf(key === 'left' ? b.difference.left_cell?.cell_value_normalized_value : b.difference.right_cell?.cell_value_normalized_value)
  if (av == null && bv == null) return 0
  if (av == null) return 1
  if (bv == null) return -1
  return (av - bv) * dir
}

function DifferenceTable({ comparison, leftNo, rightNo }: { comparison: Comparison; leftNo: number; rightNo: number }) {
  const [account, setAccount] = useState('')
  const [month, setMonth] = useState('')
  const [onlyChanged, setOnlyChanged] = useState(false)
  const [sort, setSort] = useState<{ key: SortKey; direction: Exclude<SortDirection, null> } | null>(null)

  const rows = useMemo<DiffRow[]>(() => comparison.differences.flatMap((d) => {
    const cell = d.right_cell ?? d.left_cell
    return cell ? [{ difference: d, cell, account: comparison.rowById.get(cell.data_row_id)?.data_row_account_key ?? '계정 미확정', month: formatMonth(cell.cell_value_period_start) }] : []
  }), [comparison])

  const toggleSort = (key: SortKey, initial: Exclude<SortDirection, null> = 'asc') => {
    setSort((prev) => {
      if (!prev || prev.key !== key) return { key, direction: initial }
      const next = prev.direction === initial ? (initial === 'asc' ? 'desc' : 'asc') : null
      return next ? { key, direction: next } : null
    })
  }
  const directionOf = (key: SortKey): SortDirection => (sort?.key === key ? sort.direction : null)

  const visible = useMemo(() => {
    const filtered = rows.filter((r) => {
      if (account && r.account !== account) return false
      if (month && r.month !== month) return false
      if (onlyChanged && (r.difference.delta == null || formatDelta(r.difference.delta) === '0')) return false
      return true
    })
    return sort ? [...filtered].sort((a, b) => compareRows(a, b, sort.key, sort.direction)) : filtered
  }, [rows, account, month, onlyChanged, sort])

  if (rows.length === 0) return <Empty title="두 버전의 숫자가 같습니다" />
  return (
    <>
      <div className="filters compare-filters">
        <label>계정
          <select value={account} onChange={(event) => setAccount(event.target.value)}>
            <option value="">전체</option>
            {[...new Set(rows.map((r) => r.account))].map((a) => <option key={a}>{a}</option>)}
          </select>
        </label>
        <label>기간
          <select value={month} onChange={(event) => setMonth(event.target.value)}>
            <option value="">전체</option>
            {[...new Set(rows.map((r) => r.month))].sort().map((m) => <option key={m}>{m}</option>)}
          </select>
        </label>
        <label className="compare-check">
          <input type="checkbox" checked={onlyChanged} onChange={(event) => setOnlyChanged(event.target.checked)} />
          차이 있는 행만 보기
        </label>
      </div>
      {visible.length === 0 ? (
        <Empty compact title="조건에 맞는 차이 행이 없습니다" description="필터를 풀면 실적·추정 전환 행까지 모두 볼 수 있습니다." />
      ) : (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <SortHeader label="계정" direction={directionOf('account')} onToggle={() => toggleSort('account', 'asc')} />
                <SortHeader label="기간" direction={directionOf('month')} onToggle={() => toggleSort('month', 'asc')} />
                <th>구분</th>
                <SortHeader label={`v${leftNo} (천원)`} align="right" direction={directionOf('left')} onToggle={() => toggleSort('left', 'desc')} />
                <SortHeader label={`v${rightNo} (천원)`} align="right" direction={directionOf('right')} onToggle={() => toggleSort('right', 'desc')} />
                <SortHeader label="차이 (천원)" align="right" direction={directionOf('delta')} onToggle={() => toggleSort('delta', 'desc')} />
                <th>원본 셀</th>
              </tr>
            </thead>
            <tbody>
              {visible.map(({ difference, cell, account: rowAccount, month: rowMonth }) => (
                <tr key={`${cell.cell_value_id}`}>
                  <th scope="row">{rowAccount}</th>
                  <td>{rowMonth}</td>
                  <td>{label(cell.cell_value_value_type)}</td>
                  <td className="num">{cellText(difference.left_cell)}</td>
                  <td className="num">{cellText(difference.right_cell)}</td>
                  <td className="num strong"><Delta value={difference.delta} account={rowAccount} /></td>
                  <td className="mono">v{leftNo} {difference.left_cell?.cell_value_source_cell ?? '—'} / v{rightNo} {difference.right_cell?.cell_value_source_cell ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

function CompareView({ lineage }: { lineage: Lineage }) {
  const [params, setParams] = useSearchParams()
  const left = params.get('left') ?? ''
  const right = params.get('right') ?? ''
  const ready = left !== '' && right !== '' && left !== right
  const comparison = useAsync(() => (ready ? loadComparison(left, right) : Promise.resolve(null)), [left, right])
  const versionOf = (id: string) => lineage.versions.find((v) => v.document_version_id === id)
  const pick = (side: 'left' | 'right', id: string) => setParams({ left, right, [side]: id })
  return (
    <>
      <FilterCard label="비교할 버전" className="filters">
        {(['left', 'right'] as const).map((side) => {
          const selected = versionOf(side === 'left' ? left : right)
          return (
            <span key={side} className="row-actions">
              <label>{side === 'left' ? '버전 A' : '버전 B'}
                <select value={side === 'left' ? left : right} onChange={(event) => pick(side, event.target.value)}>
                  <option value="">버전을 고르세요</option>
                  {lineage.versions.map((v) => (
                    <option key={v.document_version_id} value={v.document_version_id}>
                      {v.document_version_upload_comment ? `v${v.document_version_version_no} · ${v.document_version_upload_comment}` : `v${v.document_version_version_no}`}
                    </option>
                  ))}
                </select>
              </label>
              {selected && <Status status={selected.document_version_workflow_status} />}
            </span>
          )
        })}
      </FilterCard>
      <p className="page-summary">이 비교는 자동 Ping과 갭 계산의 비교 기준을 바꾸지 않습니다.</p>
      {!ready ? (
        <Empty title={left !== '' && left === right ? '서로 다른 두 버전을 고르세요' : '비교할 두 버전을 고르세요'} />
      ) : (
        <Async state={comparison}>
          {(data) => (data ? <DifferenceTable comparison={data} leftNo={versionOf(left)?.document_version_version_no ?? 0} rightNo={versionOf(right)?.document_version_version_no ?? 0} /> : null)}
        </Async>
      )}
    </>
  )
}

/** 두 버전 비교(UI-07). 격자가 아니라 항목·기간별 차이 표다. */
export function Compare() {
  const { ledgerId = '' } = useParams()
  const lineage = useAsync(() => api.lineage(ledgerId), [ledgerId])
  return (
    <Page title="두 버전 비교" purpose="같은 원장의 변경 금액을 항목·기간별로 봅니다." context={lineage.data && ledgerLabel(lineage.data.ledger.ledger_name)} actions={<Link className="btn" to={`/ledgers/${ledgerId}`}>원장·버전 계보로</Link>}>
      <Async state={lineage}>{(data) => <CompareView lineage={data} />}</Async>
    </Page>
  )
}
