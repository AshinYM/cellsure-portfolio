import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, type AggregateView } from '../api/endpoints'
import type { Adjustment, ConsolidatedAggregate, Submission } from '../api/schema'
import { saveBlob } from '../app/download'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Empty, Field, Page, useAction, useToast } from '../components/ui'
import { Progress, StackBar, Stat, Stats } from '../components/viz'
import { VALUE_TYPE } from '../domain/codes'
import { formatAmount, formatDateTime, formatMonth } from '../domain/format'
import { AggregateSheet, usedNote } from './AggregateSheet'
import { AccountSelect, accountsOf, defaultAccount, monthsOf, monthsWithAmounts, orgEstimate, pick } from './aggregateShared'

type Loaded = { aggregate: AggregateView; adjustments: Adjustment[]; consolidated: ConsolidatedAggregate; submissions: Submission[] }

/** 요약 지표: 몇 조직이 집계에 들어갔고, 그중 몇 곳이 새 제출 대신 직전 승인값을 쓰는지, 지금 Contingency가 얼마인지. */
function Overview({ data }: { data: Loaded }) {
  const { aggregate, submissions, adjustments } = data
  const total = aggregate.used_versions.length
  const used = aggregate.used_versions.filter((u) => u.version)
  const stale = used.filter((u) => usedNote(u, submissions).startsWith('새 제출')).length
  const items = adjustments[0]?.items ?? []
  const staleNote = used.length === 0
    ? '아직 승인된 조직이 없습니다.'
    : stale > 0
      ? '새 제출이 아직 승인되지 않아 이전 숫자로 집계했습니다.'
      : used.length < total
        ? `반영된 ${used.length}곳이 최신 승인본으로 집계됐습니다.`
        : '모든 조직이 최신 승인본으로 집계됐습니다.'
  return (
    <div className="aggregates-overview">
      <Stats>
        <Stat label="집계에 반영된 조직" value={used.length} unit={`/ ${total}곳`} note="승인된 버전이 있는 조직만 합계에 들어갑니다.">
          <Progress ratio={total > 0 ? used.length / total : 0} />
        </Stat>
        <Stat label="직전 승인값을 쓰는 조직" value={stale} unit="곳" tone={stale > 0 ? 'gap' : undefined} note={staleNote} />
        <Stat label="Contingency" value={items.length} unit="개 달" note={items.length > 0 ? items.map((item) => `${formatMonth(item.adjustment_item_period_month)} ${formatAmount(item.adjustment_item_amount)}`).join(' · ') : '넣은 조정이 없습니다.'} />
      </Stats>
    </div>
  )
}

/** 월별 구성: 그 달의 승인분을 어느 조직이 얼마씩 차지하는지. 조직이 많으면 막대가 잘게 나뉘므로 표가 기준이고 그림은 거든다. */
function Composition({ data, account }: { data: Loaded; account: string }) {
  const { orgName } = useSession()
  const { aggregate } = data
  const shares = (month: string) => aggregate.used_versions.flatMap((used) => {
    const value = orgEstimate(aggregate, used.ledger.ledger_id, month, account)
    return value != null ? [{ label: orgName(used.ledger.organization_id), value: Number(value), raw: value, tone: 'share' as const }] : []
  })
  return (
    <dl className="composition">
      {monthsWithAmounts(aggregate.values, account).map((month) => {
        const value = pick(aggregate.values, account, month)
        const segments = shares(month)
        const shown = segments.filter((s) => s.value > 0)
        return (
          <div key={month} style={{ display: 'contents' }}>
            <dt>{formatMonth(month)}</dt>
            <dd>
              <StackBar label={`${formatMonth(month)} 조직별 구성`} segments={segments} hideLegend />
              {shown.length > 0 && (
                <ul className="stack-legend" aria-hidden="true">
                  {shown.map((s, index) => (
                    <li key={s.label}>
                      <i data-tone={s.tone} style={{ opacity: Math.max(0.3, 1 - index * 0.22) }} />
                      {s.label} <b>{formatAmount(s.raw)}</b>
                    </li>
                  ))}
                </ul>
              )}
            </dd>
            <dd className="sum">승인분 {formatAmount(value?.approved_amount)} · 조정 {formatAmount(value?.adjustment_amount)}<b>{formatAmount(value?.total_amount)}</b></dd>
          </div>
        )
      })}
    </dl>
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

function Contingency({ adjustments, cycleId, reload }: { adjustments: Adjustment[]; cycleId: string; reload: () => void }) {
  const { userName } = useSession()
  const [month, setMonth] = useState('')
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const save = useAction()
  const notify = useToast()
  const valid = /^\d{4}-\d{2}$/.test(month) && /^-?\d+(\.\d+)?$/.test(amount) && reason.trim() !== ''
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void save.run(async () => {
      // 새 개정이 이전 개정을 통째로 바꾸는지 합치는지 계약에 없다. 어느 쪽이어도 다른 달 값이 사라지지 않게 현재 항목 전체를 보낸다.
      const kept = (adjustments[0]?.items ?? []).filter((item) => item.adjustment_item_period_month !== month).map((item) => ({ adjustment_item_period_month: item.adjustment_item_period_month, adjustment_item_amount: item.adjustment_item_amount, adjustment_item_reason: item.adjustment_item_reason }))
      await api.saveAdjustments(cycleId, { items: [...kept, { adjustment_item_period_month: month, adjustment_item_amount: amount, adjustment_item_reason: reason.trim() }] })
      setMonth(''); setAmount(''); setReason('')
      notify('Contingency를 반영했습니다. 위 집계에 바로 적용됩니다.')
      reload()
    })
  }
  const rows = contingencyRows(adjustments)
  return (
    <div className="two-col wide-first">
      {rows.length === 0 ? (
        <div className="panel">
          <Empty title="등록된 Contingency 조정이 없습니다">
            <p className="muted">오른쪽 양식에서 월별 조정을 추가할 수 있습니다.</p>
          </Empty>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="data" aria-label="Contingency 항목">
            <thead><tr><th>월</th><th className="num">금액(천원)</th><th>근거</th><th>입력</th><th /></tr></thead>
            <tbody>
              {rows.map(({ item, origin, isCurrent }) => (
                <tr key={item.adjustment_item_id}>
                  <th scope="row">{formatMonth(item.adjustment_item_period_month)}</th>
                  <td className="num">{formatAmount(item.adjustment_item_amount)}</td>
                  <td className="wrap">{item.adjustment_item_reason}</td>
                  <td>{userName(origin.app_user_id)} · {formatDateTime(origin.adjustment_set_created_at)}</td>
                  <td>{isCurrent ? <span className="tag">현재</span> : <span className="muted">이력</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="panel" onSubmit={submit} noValidate>
        <Field label="월">{(props) => <input {...props} type="month" aria-label="월" required value={month} onChange={(event) => setMonth(event.target.value)} />}</Field>
        <Field label="금액(천원)" hint="전사 총액입니다. 줄이려면 음수, 없애려면 0을 넣습니다. 같은 달을 다시 넣으면 그 달 값이 바뀝니다.">
          {(props) => <input {...props} type="text" inputMode="decimal" aria-label="금액(천원)" placeholder="예: -20000" required value={amount} onChange={(event) => setAmount(event.target.value)} />}
        </Field>
        <Field label="근거" error={save.error}>{(props) => <input {...props} type="text" aria-label="근거" placeholder="예: 연말 공동 마케팅비 조정" required value={reason} onChange={(event) => setReason(event.target.value)} />}</Field>
        <button type="submit" className="btn" disabled={save.busy || !valid}>{save.busy ? '반영하는 중…' : 'Contingency 추가'}</button>
      </form>
    </div>
  )
}

/** 연결 합산은 BE가 별도 연결 계정 키로 준다. 전사 집계 계정과 키가 같으면 그 계정으로 시작하고, 아니면 연결 계정에서 고른다. */
function Consolidated({ consolidated, account: aggregateAccount, planningYear }: { consolidated: ConsolidatedAggregate; account: string; planningYear?: number }) {
  const accounts = accountsOf(consolidated.values)
  const [chosen, setChosen] = useState('')
  const account = [chosen, aggregateAccount].find((key) => accounts.includes(key)) ?? accounts[0] ?? ''
  const allMonths = monthsOf(consolidated.values)
  const years = [...new Set(allMonths.map((m) => m.slice(0, 4)))].sort()
  const defaultYear = planningYear != null && years.includes(String(planningYear)) ? String(planningYear) : (years[0] ?? '')
  const [selectedYear, setSelectedYear] = useState('')
  const activeYear = selectedYear === 'ALL' ? '' : (years.includes(selectedYear) ? selectedYear : (years.length > 1 ? defaultYear : ''))
  const months = activeYear ? allMonths.filter((m) => m.startsWith(activeYear)) : allMonths
  const row = (title: string, key: 'separate_amount' | 'subsidiary_amount' | 'consolidated_amount', className?: string) => (
    <tr className={className}><th scope="row">{title}</th>{months.map((m) => <td key={m} className="num">{formatAmount(pick(consolidated.values, account, m)?.[key])}</td>)}</tr>
  )
  return (
    <>
      <div className="filters">
        {accounts.length > 0 && <AccountSelect label="연결 계정" accounts={accounts} value={account} onChange={setChosen} />}
        {years.length > 1 && (
          <label>조회 연도
            <select aria-label="조회 연도" value={selectedYear || defaultYear} onChange={(event) => setSelectedYear(event.target.value)}>
              {years.map((y) => <option key={y} value={y}>{y}년</option>)}
              <option value="ALL">전체 ({years[0]}~{years.at(-1)}년)</option>
            </select>
          </label>
        )}
      </div>
      <Banner tone="info"><span><b>내부거래 소거 전</b> — 소거 자료가 없어 별도 합계에 자회사(첨부2) 값을 그대로 더했습니다. Contingency는 넣지 않았습니다.</span></Banner>
      <div className="table-wrap consolidated-wrap">
        <table className="data consolidated-table">
          <thead><tr><th>구분</th>{months.map((m) => <th key={m} className="num">{formatMonth(m)}</th>)}</tr></thead>
          <tbody>
            {row('별도 (조직 승인분 합계)', 'separate_amount')}
            {row('자회사 합산 (첨부2)', 'subsidiary_amount')}
            {row('연결 합산 (내부거래 소거 전)', 'consolidated_amount', 'total')}
          </tbody>
        </table>
      </div>
    </>
  )
}

/** 전사 집계·Contingency·내보내기(UI-13). 주인공은 아래 세 줄 합계다. */
export function Aggregates() {
  const cycle = useCurrentCycle()
  if (cycle) return <AggregateWorkspace cycleId={cycle.collection_cycle_id} />
  return <Page {...AGGREGATE_PAGE}><Empty title="등록된 회차가 없습니다" /></Page>
}

const AGGREGATE_PAGE = {
  title: '전사 집계',
  purpose: '승인 금액 합계와 월별 전사 조정을 확인합니다.',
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

/** 집계 본문. 계정을 바꿔 보는 상태를 여기서 쥔다. */
function AggregateBody({ data, cycleId, planningYear, reload }: { data: Loaded; cycleId: string; planningYear?: number; reload: () => void }) {
  const [params, setParams] = useSearchParams()
  const chosenAccount = params.get('account') ?? ''
  const accounts = accountsOf(data.aggregate.values)
  const account = accounts.includes(chosenAccount) ? chosenAccount : defaultAccount(data.aggregate)
  const setAccount = (value: string) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    next.set('account', value)
    return next
  }, { replace: true })
  const usedCount = data.aggregate.used_versions.filter((u) => u.version).length
  const estMonths = monthsWithAmounts(data.aggregate.values, account)
  const actualValues = data.aggregate.values.filter((v) =>
    v.account_key === account && v.value_type === VALUE_TYPE.ACTUAL && v.approved_amount != null
    && (planningYear === undefined || v.period_month.startsWith(`${planningYear}-`)))
  const actualMonths = [...new Set(actualValues.map((v) => formatMonth(v.period_month)))].sort()
  const rangeNote = estMonths.length > 0 && actualMonths.length > 0
    ? `승인 추정 ${formatMonth(estMonths[0])}~${formatMonth(estMonths.at(-1))} 표시 · 실적(${actualMonths[0]}~${actualMonths.at(-1)})은 기준 버전 조회에서 확인합니다.`
    : null
  return (
    <>
      <Overview data={data} />
      <div className="filters">
        <AccountSelect accounts={accounts} value={account} onChange={setAccount} />
        {rangeNote && <p className="hint muted" style={{ marginLeft: 'auto' }}>{rangeNote} <Link to="/baseline">기준 버전 조회</Link></p>}
      </div>
      <AggregateSheet aggregate={data.aggregate} submissions={data.submissions} account={account} />
      <p className="hint muted" style={{ marginTop: 6 }}>금액 단위는 천원입니다. 내보내기는 고른 조직의 승인본 하나를 원래 양식의 입력 칸에만 채웁니다. Contingency는 넣지 않습니다.</p>
      {data.aggregate.organization_values?.length ? (
        usedCount <= 1 ? (
          <details className="fold" style={{ marginTop: 16 }}>
            <summary>월별 조직 구성 보기 (현재 승인 반영 {usedCount}곳)</summary>
            <div style={{ marginTop: 12 }}><Composition data={data} account={account} /></div>
          </details>
        ) : (
          <section className="section">
            <h2>월별 조직 구성</h2>
            <Composition data={data} account={account} />
          </section>
        )
      ) : null}
      <section className="section">
        <h2>Contingency<small>조직 추정과 따로 관리하고, 승인 없이 집계에 바로 반영됩니다</small></h2>
        <Contingency adjustments={data.adjustments} cycleId={cycleId} reload={reload} />
      </section>
      <section className="section">
        <h2>연결 합산</h2>
        <Consolidated consolidated={data.consolidated} account={account} planningYear={planningYear} />
      </section>
    </>
  )
}

function AggregateWorkspace({ cycleId }: { cycleId: string }) {
  const { orgName } = useSession()
  const cycle = useCurrentCycle()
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
          <div className="export-group" role="group" aria-label="조직 승인본 엑셀 내보내기">
            <select aria-label="내보낼 승인본" value={exportId} onChange={(event) => setChosenExport(event.target.value)} disabled={choices.length === 0}>
              {choices.map((c) => <option key={c.eventId} value={c.eventId}>{orgName(c.ledger.organization_id)} · v{c.versionNo}</option>)}
            </select>
            <button type="button" className="btn primary" disabled={exporting.busy || !exportId} onClick={exportXlsx}><Icon name="download" size={15} />{exporting.busy ? '내보내는 중…' : '.xlsx 내보내기'}</button>
          </div>
          <span className="export-scope">선택 조직 승인본 1건(Contingency 제외)</span>
        </div>
      </div>}
    >
      {exporting.error && <Banner><span><b>내보내지 못했습니다.</b> {exporting.error}</span></Banner>}
      <Async state={state}>{(data) => <AggregateBody data={data} cycleId={cycleId} planningYear={cycle?.collection_cycle_planning_year} reload={state.reload} />}</Async>
    </Page>
  )
}
