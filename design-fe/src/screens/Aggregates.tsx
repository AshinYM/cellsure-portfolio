import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, type AggregateView } from '../api/endpoints'
import type { Adjustment, ConsolidatedAggregate, Cycle, Submission } from '../api/schema'
import { saveBlob } from '../app/download'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { FilterCard, TableCard } from '../components/cards'
import { Icon } from '../components/Icon'
import { Async, Banner, Empty, Field, Page, useAction, useToast } from '../components/ui'
import { Progress, Stat, Stats } from '../components/viz'
import { formatAmount, formatDateTime, formatMonth, formatMonthLong, NEGATIVE_SIGN } from '../domain/format'
import { AggregateComposition } from './AggregateComposition'
import { AggregateTable, MonthlyAmounts, MonthlyDetail, PeriodSummary, monthsThrough, periodLine, usedNote, type PeriodLabel } from './AggregateTable'
import { AccountSelect, accountsOf, defaultAccount, monthsOf, monthsWithAmounts, pick } from './aggregateShared'

type Loaded = { aggregate: AggregateView; adjustments: Adjustment[]; consolidated: ConsolidatedAggregate; submissions: Submission[] }

/** 원장 반영 현황과 Contingency 등록 월을 확인한다. */
function Overview({ data }: { data: Loaded }) {
  const { aggregate, submissions, adjustments } = data
  const total = aggregate.used_versions.length
  const used = aggregate.used_versions.filter((u) => u.version)
  const stale = used.filter((u) => usedNote(u, submissions).startsWith('새 제출')).length
  const items = adjustments[0]?.items ?? []
  const staleNote = used.length === 0
    ? '아직 승인된 원장이 없습니다.'
    : stale > 0
      ? '새 제출이 아직 승인되지 않아 이전 숫자로 집계했습니다.'
      : used.length < total
        ? `반영된 원장 ${used.length}건은 최신 승인본을 사용합니다.`
        : '모든 원장이 최신 승인본으로 집계됐습니다.'
  return (
    <div className="aggregates-overview">
      <Stats>
        <Stat icon="ledgers" label="집계에 반영된 원장" value={used.length} unit={`/ ${total}건`} note="승인된 버전이 있는 원장만 합계에 들어갑니다.">
          <Progress ratio={total > 0 ? used.length / total : 0} />
        </Stat>
        <Stat icon="alert" label="직전 승인값을 쓰는 원장" value={stale} unit="건" tone={stale > 0 ? 'gap' : undefined} note={staleNote} />
        <Stat icon="aggregates" label="Contingency" value={items.length} unit="개 달" note={items.length > 0 ? items.map((item) => `${formatMonth(item.adjustment_item_period_month)} ${formatAmount(item.adjustment_item_amount)}`).join(' · ') : '넣은 조정이 없습니다.'} />
      </Stats>
    </div>
  )
}

type AdjustmentItem = Adjustment['items'][number]
const sameItem = (a: AdjustmentItem, b: AdjustmentItem) => a.adjustment_item_period_month === b.adjustment_item_period_month && a.adjustment_item_amount === b.adjustment_item_amount && a.adjustment_item_reason === b.adjustment_item_reason

/**
 * 개정을 만들 때마다 손대지 않은 달도 새 개정에 그대로 복사된다. 같은 항목은 한 줄로 묶어 처음 넣은 개정(누가·언제)을 적고,
 * 값이 바뀌어 밀려난 항목만 이력으로 남긴다. adjustments는 최신 개정이 맨 앞이다.
 */
function contingencyRows(adjustments: Adjustment[]): Array<{ item: AdjustmentItem; origin: Adjustment['set']; isCurrent: boolean }> {
  return adjustments.flatMap(({ items }, index) => items.flatMap((item) => {
    if (index > 0 && adjustments[index - 1].items.some((newer) => sameItem(newer, item))) return []
    const carriedFrom = adjustments.slice(index).findIndex((older) => !older.items.some((x) => sameItem(x, item)))
    const origin = adjustments[carriedFrom < 0 ? adjustments.length - 1 : index + carriedFrom - 1].set
    return [{ item, origin, isCurrent: index === 0 }]
  }))
}

function Contingency({ adjustments, cycleId, planningYear, reload }: { adjustments: Adjustment[]; cycleId: string; planningYear?: number; reload: () => void }) {
  const { userName } = useSession()
  const [month, setMonth] = useState('')
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const save = useAction()
  const notify = useToast()
  const year = planningYear ?? new Date().getFullYear()
  const monthOptions = Array.from({ length: 12 }, (_, index) => `${year}-${String(index + 1).padStart(2, '0')}`)
  const decimal = amount.replace(/^△/, '-')
  const valid = /^\d{4}-\d{2}$/.test(month) && /^-?\d+(\.\d+)?$/.test(decimal) && reason.trim() !== ''
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void save.run(async () => {
      // 새 개정이 이전 개정을 통째로 바꾸는지 합치는지 계약에 없다. 어느 쪽이어도 다른 달 값이 사라지지 않게 현재 항목 전체를 보낸다.
      const kept = (adjustments[0]?.items ?? []).filter((item) => item.adjustment_item_period_month !== month).map((item) => ({ adjustment_item_period_month: item.adjustment_item_period_month, adjustment_item_amount: item.adjustment_item_amount, adjustment_item_reason: item.adjustment_item_reason }))
      await api.saveAdjustments(cycleId, { items: [...kept, { adjustment_item_period_month: month, adjustment_item_amount: decimal, adjustment_item_reason: reason.trim() }] })
      setMonth(''); setAmount(''); setReason('')
      notify('Contingency를 반영했습니다. 위 집계에 바로 적용됩니다.')
      reload()
    })
  }
  const rows = contingencyRows(adjustments)
  return (
    <div className="two-col wide-first contingency-layout">
      {rows.length === 0 ? (
        <div className="panel contingency-empty">
          <h3>조정 이력</h3>
          <p className="muted">등록된 조정이 없습니다. 월과 조정 금액을 입력해 추가하세요.</p>
        </div>
      ) : (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Contingency 조정 이력">
          <table className="data contingency-table" aria-label="Contingency 항목">
            <thead><tr><th>월</th><th className="num">금액(천원)</th><th>근거</th><th>입력</th><th>상태</th></tr></thead>
            <tbody>
              {rows.map(({ item, origin, isCurrent }) => (
                <tr key={item.adjustment_item_id}>
                  <th scope="row">{formatMonth(item.adjustment_item_period_month)}</th>
                  <td className="num">{formatAmount(item.adjustment_item_amount)}</td>
                  <td className="wrap">{item.adjustment_item_reason}</td>
                  <td className="contingency-author"><span>{userName(origin.app_user_id)}</span><small>{formatDateTime(origin.adjustment_set_created_at)}</small></td>
                  <td className="contingency-status">{isCurrent ? <span className="tag ok">현재</span> : <span className="muted">이력</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="panel" onSubmit={submit} noValidate>
        <Field label="월">
          {(props) => (
            <select {...props} aria-label="월" required value={month} onChange={(event) => setMonth(event.target.value)}>
              <option value="">월을 고르세요</option>
              {monthOptions.map((m) => <option key={m} value={m}>{formatMonthLong(m)}</option>)}
            </select>
          )}
        </Field>
        <Field label="금액(천원)" hint="전사 총액입니다. 줄이려면 음수, 없애려면 0을 넣습니다. 같은 달을 다시 넣으면 그 달 값이 바뀝니다.">
          {(props) => <input {...props} type="text" inputMode="decimal" aria-label="금액(천원)" placeholder="예: △20000" required value={amount} onChange={(event) => setAmount(event.target.value.replace(/^[-−]/, NEGATIVE_SIGN))} />}
        </Field>
        <Field label="근거" error={save.error}>{(props) => <input {...props} type="text" aria-label="근거" placeholder="예: 연말 공동 마케팅비 조정" required value={reason} onChange={(event) => setReason(event.target.value)} />}</Field>
        <button type="submit" className="btn" disabled={save.busy || !valid}>{save.busy ? '반영하는 중…' : 'Contingency 추가'}</button>
      </form>
    </div>
  )
}

/** 연결 계정과 전사 집계 계정의 키는 다를 수 있다. */
function Consolidated({ consolidated, account: aggregateAccount, planningYear, endMonth, period }: {
  consolidated: ConsolidatedAggregate; account: string; planningYear: number; endMonth: number; period: PeriodLabel
}) {
  const accounts = accountsOf(consolidated.values)
  const [chosen, setChosen] = useState('')
  const account = [chosen, aggregateAccount].find((key) => accounts.includes(key)) ?? accounts[0] ?? ''
  const values = consolidated.values.filter((value) => value.account_key === account)
  const years = [...new Set(monthsOf(values).map((month) => month.slice(0, 4)))].sort()
  const defaultYear = years.includes(String(planningYear)) ? String(planningYear) : (years.at(-1) ?? String(planningYear))
  const [selectedYear, setSelectedYear] = useState('')
  const activeYear = selectedYear === 'ALL' && years.length > 1 ? 'ALL' : years.includes(selectedYear) ? selectedYear : defaultYear
  const months = (activeYear === 'ALL' ? years : [activeYear]).flatMap((year) => monthsThrough(year, endMonth))
  const lines = [
    periodLine('별도 (조직 승인분 합계)', months, (month) => pick(values, account, month)?.separate_amount),
    periodLine('자회사 합산 (첨부2)', months, (month) => pick(values, account, month)?.subsidiary_amount),
    periodLine('연결 합산 (내부거래 소거 전)', months, (month) => pick(values, account, month)?.consolidated_amount),
  ]
  return (
    <>
      <div className="filters">
        {accounts.length > 0 && <AccountSelect label="연결 계정" accounts={accounts} value={account} onChange={setChosen} />}
        {years.length > 1 && (
          <label>연결 조회 연도
            <select value={activeYear} onChange={(event) => setSelectedYear(event.target.value)}>
              {years.map((year) => <option key={year} value={year}>{year}년</option>)}
              <option value="ALL">전체 연도</option>
            </select>
          </label>
        )}
      </div>
      <Banner tone="info"><span><b>내부거래 소거 전</b> · 승인 추정 기준의 별도 합계와 자회사(첨부2) 합계입니다. Contingency는 제외됩니다.</span></Banner>
      {values.length > 0 ? (
        <>
          <p className="aggregate-period-caption muted">{activeYear === 'ALL' ? `${years[0]}~${years.at(-1)}년` : `${activeYear}년`} · 1~{endMonth}월 · 단위: 천원</p>
          <PeriodSummary label={`연결 합산 ${period}`} months={months} lines={lines} />
          <MonthlyDetail label="연결 월별 상세"><MonthlyAmounts label="연결 월별 금액" months={months} lines={lines} showYear={activeYear === 'ALL'} /></MonthlyDetail>
        </>
      ) : <p className="muted">연결 합산 금액이 없습니다.</p>}
    </>
  )
}

/** 전사 집계·Contingency·내보내기(UI-13). */
export function Aggregates() {
  const cycle = useCurrentCycle()
  if (cycle) return <AggregateWorkspace key={cycle.collection_cycle_id} cycle={cycle} />
  return <Page {...AGGREGATE_PAGE}><Empty title="등록된 회차가 없습니다" /></Page>
}

const AGGREGATE_PAGE = {
  title: '전사 집계',
  purpose: '승인 금액 합계를 누계로 보고, 원장별 근거와 월별 상세를 확인합니다.',
}

/** 내보낼 수 있는 승인본. BE는 D-07이 정해질 때까지 한 번에 승인 사건 하나만 받는다(ExportService). */
const exportable = (aggregate: AggregateView) => aggregate.used_versions.flatMap((u) => (u.review_event && u.version ? [{ eventId: u.review_event.review_event_id, ledger: u.ledger, versionNo: u.version.document_version_version_no }] : []))

/** 승인본 하나를 골라 .xlsx로 내보낸다. 고른 승인본이 집계에서 빠지면 첫 승인본으로 돌아간다. */
function useAggregateExport(aggregate: AggregateView | undefined) {
  const [chosenExport, setChosenExport] = useState('')
  const exporting = useAction()
  const choices = aggregate ? exportable(aggregate) : []
  const exportId = choices.some((c) => c.eventId === chosenExport) ? chosenExport : (choices[0]?.eventId ?? '')
  const exportXlsx = () => exporting.run(async () => {
    saveBlob(await api.exportXlsx({ review_event_ids: [exportId] }), 'cellsure-approved.xlsx')
  })
  return { choices, exportId, setChosenExport, exporting, exportXlsx }
}

function AggregateBody({ data, cycle, reload }: { data: Loaded; cycle: Cycle; reload: () => void }) {
  const [params, setParams] = useSearchParams()
  const [period, setPeriod] = useState<PeriodLabel>('누계')
  const [month, setMonth] = useState(Number(formatMonth(cycle.collection_cycle_collection_month).slice(5, 7)) || 12)
  const year = cycle.collection_cycle_planning_year
  const endMonth = period === '연간 합계' ? 12 : month
  const months = monthsThrough(year, endMonth)
  const chosenAccount = params.get('account') ?? ''
  const accounts = accountsOf(data.aggregate.values)
  const account = accounts.includes(chosenAccount) ? chosenAccount : defaultAccount(data.aggregate)
  const setAccount = (value: string) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    next.set('account', value)
    return next
  }, { replace: true })
  const chartMonths = monthsWithAmounts(data.aggregate.values, account).filter((value) => months.includes(formatMonth(value)))
  return (
    <>
      <FilterCard label="집계 조건" className="aggregate-period-filters">
        {accounts.length > 0 && <AccountSelect accounts={accounts} value={account} onChange={setAccount} />}
        <div className="seg" role="group" aria-label="집계 기간">
          <button type="button" aria-pressed={period === '누계'} onClick={() => setPeriod('누계')}>누계</button>
          <button type="button" aria-pressed={period === '연간 합계'} onClick={() => setPeriod('연간 합계')}>연간 합계</button>
        </div>
        {period === '누계' && <label>누계 기준월
          <select value={month} onChange={(event) => setMonth(Number(event.target.value))}>
            {monthsThrough(year, 12).map((date, index) => <option key={date} value={index + 1}>{formatMonthLong(date)}</option>)}
          </select>
        </label>}
        <span className="aggregate-period-caption muted">{year}년 · 1~{endMonth}월</span>
      </FilterCard>
      <Overview data={data} />
      <AggregateTable aggregate={data.aggregate} submissions={data.submissions} account={account} months={months} period={period}
        composition={data.aggregate.organization_values?.length && chartMonths.length ? (
          <section className="aggregate-composition-detail">
            <h3>월별 조직 구성</h3>
            <AggregateComposition aggregate={data.aggregate} account={account} months={chartMonths} />
          </section>
        ) : undefined}
      />
      <TableCard title="Contingency" className="aggregate-adjustments" caption="전사 조정은 조직 승인 금액과 별도로 관리하며, 입력값은 승인 절차 없이 바로 반영됩니다.">
        <Contingency adjustments={data.adjustments} cycleId={cycle.collection_cycle_id} planningYear={year} reload={reload} />
      </TableCard>
      <TableCard title="연결 합산" className="aggregate-consolidated">
        <Consolidated consolidated={data.consolidated} account={account} planningYear={year} endMonth={endMonth} period={period} />
      </TableCard>
    </>
  )
}

function AggregateWorkspace({ cycle }: { cycle: Cycle }) {
  const cycleId = cycle.collection_cycle_id
  const state = useAsync<Loaded>(async () => {
    const [aggregate, adjustments, consolidated, submissions] = await Promise.all([api.aggregates(cycleId), api.adjustments(cycleId), api.consolidated(cycleId), api.submissions(cycleId)])
    return { aggregate, adjustments, consolidated, submissions }
  }, [cycleId])
  const { choices, exportId, setChosenExport, exporting, exportXlsx } = useAggregateExport(state.data?.aggregate)
  return (
    <Page
      {...AGGREGATE_PAGE}
      actions={state.data && <div className="aggregate-actions">
        <Link className="btn" to="/scenarios">이 집계를 시나리오로 저장</Link>
        <div className="export-stack">
          <div className="export-group" role="group" aria-label="원장 승인본 엑셀 내보내기">
            <select aria-label="내보낼 승인본" value={exportId} onChange={(event) => setChosenExport(event.target.value)} disabled={choices.length === 0}>
              {choices.map((c) => <option key={c.eventId} value={c.eventId}>{c.ledger.ledger_name} · v{c.versionNo}</option>)}
            </select>
            <button type="button" className="btn primary" disabled={exporting.busy || !exportId} onClick={exportXlsx}><Icon name="download" size={15} />{exporting.busy ? '내보내는 중…' : '.xlsx 내보내기'}</button>
          </div>
          <span className="export-scope">선택 원장 승인본 1건(Contingency 제외)</span>
        </div>
      </div>}
    >
      {exporting.error && <Banner><span><b>내보내지 못했습니다.</b> {exporting.error}</span></Banner>}
      <Async state={state}>{(data) => <AggregateBody data={data} cycle={cycle} reload={state.reload} />}</Async>
    </Page>
  )
}
