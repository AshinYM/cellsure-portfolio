import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import type { AggregateView } from '../api/endpoints'
import type { Submission } from '../api/schema'
import { useSession } from '../app/session'
import { Grid } from '../components/Grid'
import { formatAmount, formatDateTime, formatMonth } from '../domain/format'
import { parseAddress } from '../domain/grid'
import { tableToGridModel, type TableCell, type TableRow } from '../domain/sheet'
import { adjustmentOf, monthsWithAmounts, orgEstimate, pick } from './aggregateShared'

type Used = AggregateView['used_versions'][number]
/** 격자 한 줄이 무엇인지(수식 입력줄에서 원장 링크를 걸 때 쓴다) */
type RowInfo = { used?: Used }

const SHEET_ID = 'aggregate'
const NO_TABS = { sheets: [], activeId: SHEET_ID, onChange: () => {} }

export function usedNote(used: Used, submissions: Submission[]): string {
  if (!used.version) return '승인본 없음 — 집계에 넣지 않음'
  const latest = submissions.find((s) => s.ledger.ledger_id === used.ledger.ledger_id)?.versions.at(-1)
  if (latest && latest.document_version_id !== used.version.document_version_id) return '새 제출 미승인 — 직전 승인값 사용'
  return latest && used.version.cycle_target_id != null ? '이번 회차 승인' : ''
}

const amountCell = (value: string | null | undefined): TableCell => ({ text: formatAmount(value), value: value ?? undefined, numeric: true })
const versionText = (used: Used) => used.version
  ? `v${used.version.document_version_version_no}${used.review_event ? ` · ${formatDateTime(used.review_event.review_event_acted_at)} 승인` : ''}`
  : '—'

type SheetInput = { aggregate: AggregateView; submissions: Submission[]; account: string; orgName: (id: string) => string }

/** 전사 집계를 시트 한 장으로: 조직 줄 다음에 합계·조정·조정 후 추정 줄. 열은 조직 | 월… | 사용 버전 | 비고. */
function buildSheet({ aggregate, submissions, account, orgName }: SheetInput) {
  // 고른 계정에 금액이 있는 달만 열로 둔다(회차 범위의 빈 달은 뺀다).
  const months = monthsWithAmounts(aggregate.values, account)
  const typed = aggregate.values.some(({ value_type }) => value_type !== undefined)
  const adjustment = (month: string) => typed ? adjustmentOf(aggregate.values, month) : pick(aggregate.values, account, month)?.adjustment_amount
  const orgRows: TableRow[] = aggregate.used_versions.map((used) => ({
    cells: [
      { text: orgName(used.ledger.organization_id) },
      ...months.map((m) => used.version ? amountCell(orgEstimate(aggregate, used.ledger.ledger_id, m, account)) : { text: '—', numeric: true }),
      { text: versionText(used) },
      { text: usedNote(used, submissions) },
    ],
  }))
  const totalRow = (label: string, amount: (month: string) => string | null | undefined): TableRow => ({ cells: [{ text: label }, ...months.map((m) => amountCell(amount(m))), { text: '' }, { text: '' }] })
  const totals = [
    totalRow(typed ? '계정별 승인 추정' : '조직 승인분 합계', (m) => pick(aggregate.values, account, m)?.approved_amount),
    totalRow('전사 조정', adjustment),
    ...(typed ? [] : [totalRow('조정 후 전사 추정', (m) => pick(aggregate.values, account, m)?.total_amount)]),
  ]
  const model = tableToGridModel(['조직', ...months.map(formatMonth), '사용 버전', '비고'], [...orgRows, ...totals])
  const info: RowInfo[] = [...aggregate.used_versions.map((used) => ({ used })), ...totals.map(() => ({}))]
  return { model, info }
}

/** 수식 입력줄 자리: 고른 칸이 어느 줄·어느 열의 어떤 값인지, 조직 줄이면 그 원장의 계보로 가는 링크. */
function Formula({ model, info, active }: { model: ReturnType<typeof buildSheet>['model']; info: RowInfo[]; active: string | null }) {
  const cell = active ? model.byAddress.get(active) : undefined
  const position = active ? parseAddress(active) : null
  if (!cell || !position) return <span className="reading">칸을 고르면 조직·월·금액이 여기에 보입니다. Shift로 범위를 고르면 아래에 합계가 나옵니다.</span>
  const row = model.rows.find((r) => r.rowNo === position.row)
  const header = model.headerRows[0]?.[model.columns.indexOf(position.column)]?.label ?? ''
  const used = info[position.row - 1]?.used
  return (
    <span className="reading">
      <span>{row?.cells[0]?.text} · {header}</span>
      <span>{cell.value != null ? <>금액 <b>{cell.text}</b> 천원</> : cell.text || '빈 칸'}</span>
      {used?.version && <Link to={`/ledgers/${used.ledger.ledger_id}`}>원장·버전 계보 열기</Link>}
    </span>
  )
}

/** UI-13 전사 집계 표를 엑셀 시트처럼 보인다. 읽기 전용이고, 고르기·범위 합계·복사는 엑셀과 같다. */
export function AggregateSheet({ aggregate, submissions, account }: { aggregate: AggregateView; submissions: Submission[]; account: string }) {
  const { orgName } = useSession()
  const [active, setActive] = useState<string | null>(null)
  const { model, info } = useMemo(() => buildSheet({ aggregate, submissions, account, orgName }), [aggregate, submissions, account, orgName])
  return (
    <>
      {!aggregate.organization_values && <p className="hint muted">조직별 금액 상세는 제공되지 않습니다.</p>}
      <Grid label="전사 집계 시트" tabs={NO_TABS} model={model} cursor={{ active, onActive: setActive }} formula={<Formula model={model} info={info} active={active} />} />
    </>
  )
}
