import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { api, type AggregateView } from '../api/endpoints'
import type { AggregateValue, Scenario, ScenarioDifference, ScenarioView, UsedVersion } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Async, Delta, Empty, Field, Page, useAction, useToast } from '../components/ui'
import { FilterCard, TableCard } from '../components/cards'
import { amountDifference, decimalAmount, formatAmount, formatDateTime, formatMonth, formatMonthLong, sumAmounts } from '../domain/format'
import { AccountSelect, accountsOf, adjustmentOf, defaultAccount, monthsWithAmounts, orgEstimate, pick } from './aggregateShared'

const PARTS = [
  { key: 'approved_amount', text: '조직 승인분 합계' },
  { key: 'adjustment_amount', text: 'Contingency' },
  { key: 'total_amount', text: '조정 후 전사 추정' },
] as const

const isTyped = (values: AggregateValue[]) => values.some(({ value_type }) => value_type !== undefined)

/** 값 유형이 있는 실서버 응답은 Contingency를 계정 없는 행으로 따로 주고 계정 행 합계에 넣지 않는다(집계 화면과 같은 규칙). */
const partsOf = (values: AggregateValue[]) => (isTyped(values) ? PARTS.filter((part) => part.key !== 'total_amount') : PARTS)

function partOf(values: AggregateValue[], account: string, month: string, key: (typeof PARTS)[number]['key']) {
  return isTyped(values) && key === 'adjustment_amount' ? adjustmentOf(values, month) : pick(values, account, month)?.[key]
}

type Snapshot = { name: string; capturedAt?: string; aggregate: AggregateView; versions?: ScenarioView['versions'] }
type Comparison = { right: Snapshot; differences: AggregateValue[] }

const snapshotOf = ({ scenario, aggregate, versions }: ScenarioView): Snapshot => ({ name: scenario.scenario_name, capturedAt: scenario.scenario_created_at, aggregate, versions })
const isSales = (account: string) => /매출|영업수익|revenue|sales/i.test(account) && !/원가|채권|이익|cost|receivable|profit/i.test(account)

function snapshotMonths(values: AggregateValue[], account: string) {
  const accountMonths = monthsWithAmounts(values, account)
  const adjustments = values.filter((value) => value.account_key == null && value.value_type === null && value.adjustment_amount != null)
  return [...accountMonths, ...adjustments.map((value) => value.period_month)].map(formatMonth)
}

function byOrganization(snapshot: Snapshot) {
  const approvals = snapshot.versions && new Map(snapshot.versions.map((version) => [version.ledger_id, version.review_event_id]))
  const organizations = new Map<string, UsedVersion[]>()
  for (const used of snapshot.aggregate.used_versions) {
    const { ledger_id, organization_id } = used.ledger
    if (approvals && !approvals.has(ledger_id)) continue
    const rows = organizations.get(organization_id) ?? []
    const matches = !approvals || used.review_event?.review_event_id === approvals.get(ledger_id)
    rows.push(matches ? used : { ...used, version: null })
    organizations.set(organization_id, rows)
  }
  return organizations
}

function versionLabel(rows: UsedVersion[] = []) {
  return rows.flatMap(({ version }) => version ? [`v${version.document_version_version_no}`] : []).join(' · ') || '—'
}

function organizationAmount(snapshot: Snapshot, rows: UsedVersion[], month: string, account: string) {
  const amounts = rows.filter(({ version }) => version !== null).map(({ ledger }) => decimalAmount(orgEstimate(snapshot.aggregate, ledger.ledger_id, month, account)))
    .filter((amount) => amount != null)
  return amounts.length === 0 ? null : amounts.length === 1 ? amounts[0] : sumAmounts(amounts)
}

function SaveCurrent({ current, cycleId, templateId, reload }: { current: AggregateView; cycleId: string; templateId: string; reload: () => void }) {
  const [name, setName] = useState('')
  const save = useAction()
  const notify = useToast()
  const usedCount = current.used_versions.filter((u) => u.version).length
  const totalCount = current.used_versions.length
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void save.run(async () => {
      await api.saveScenario({ scenario_name: name.trim(), collection_cycle_id: cycleId, template_id: templateId })
      notify(`“${name.trim()}”으로 지금 상태를 저장했습니다.`)
      setName('')
      reload()
    })
  }
  return (
    <form className="panel scenario-save-bar" onSubmit={submit} noValidate>
      <div className="scenario-save-row">
        <Field label="시나리오 이름" error={save.error}>
          {(props) => <input {...props} className="scenario-name-input" type="text" aria-label="시나리오 이름" placeholder="예: 9월 1차 마감 스냅샷" required value={name} onChange={(event) => setName(event.target.value)} />}
        </Field>
        <button type="submit" className="btn primary" disabled={save.busy || name.trim() === ''}>{save.busy ? '저장하는 중…' : '현재 상태 저장'}</button>
      </div>
      <p className="hint muted">저장하는 순간의 조직별 반영 버전({usedCount}/{totalCount}곳)과 Contingency가 집계 스냅샷으로 기록됩니다.</p>
    </form>
  )
}

function ScenarioColumns({ months, left, right }: { months: string[]; left: string; right?: string }) {
  const amountColumns = right ? 3 : 1
  return <>
    <colgroup span={1} />
    <colgroup span={right ? 2 : 1} />
    {months.map((month) => <colgroup key={month} span={amountColumns} />)}
    <thead>
      <tr>
        <th scope="col" rowSpan={right ? 2 : 1}>조직</th>
        <th scope={right ? 'colgroup' : 'col'} colSpan={right ? 2 : 1}>사용 버전</th>
        {months.map((month) => <th key={month} scope={right ? 'colgroup' : 'col'} colSpan={amountColumns} className="num">{month}</th>)}
      </tr>
      {right && <tr>
        <th scope="col">A · {left}</th><th scope="col">B · {right}</th>
        {months.map((month) => <AmountHeaders key={month} />)}
      </tr>}
    </thead>
  </>
}

function AmountHeaders() {
  return <><th scope="col" className="num">A</th><th scope="col" className="num">B</th><th scope="col" className="num">B − A</th></>
}

function AmountCells({ left, right, delta, compare }: { left?: string | null; right?: string | null; delta?: string | null; compare: boolean }) {
  return <>
    <td className="num">{formatAmount(left)}</td>
    {compare && <><td className="num">{formatAmount(right)}</td><td className="num strong"><Delta value={delta} /></td></>}
  </>
}

function OrganizationAmounts({ left, right, months, account }: { left: Snapshot; right?: Snapshot; months: string[]; account: string }) {
  const { orgName } = useSession()
  const leftRows = byOrganization(left)
  const rightRows = right && byOrganization(right)
  const organizations = [...new Set([...leftRows.keys(), ...(rightRows?.keys() ?? [])])]
  const comparable = left.aggregate.organization_values != null && right?.aggregate.organization_values != null
  return <tbody>{organizations.map((id) => {
    const before = leftRows.get(id) ?? []
    const after = rightRows?.get(id) ?? []
    return <tr key={id}>
      <th scope="row">{orgName(id)}</th>
      <td>{versionLabel(before)}</td>
      {right && <td>{versionLabel(after)}</td>}
      {months.map((month) => {
        const a = organizationAmount(left, before, month, account)
        const b = right ? organizationAmount(right, after, month, account) : null
        // API-AG-07과 같이 한쪽에만 있는 금액은 차이를 구할 때만 빈쪽을 0으로 본다.
        const delta = comparable && (a != null || b != null) ? amountDifference(b ?? '0', a ?? '0') : null
        return <AmountCells key={month} left={a} right={b} delta={delta} compare={right != null} />
      })}
    </tr>
  })}</tbody>
}

function OrganizationAdoption({ left, right }: { left: Snapshot; right?: Snapshot }) {
  const { orgName } = useSession()
  const leftRows = byOrganization(left)
  const rightRows = right && byOrganization(right)
  const organizations = [...new Set([...left.aggregate.used_versions, ...(right?.aggregate.used_versions ?? [])].map(({ ledger }) => ledger.organization_id))]
  const caption = (snapshot: Snapshot) => snapshot.capturedAt ? `${snapshot.name} · ${formatDateTime(snapshot.capturedAt)} 저장` : snapshot.name
  const times = (rows: UsedVersion[]) => [...new Set(rows.flatMap(({ version, review_event }) =>
    version && review_event ? [formatDateTime(review_event.review_event_acted_at)] : []))].join(' · ') || '—'
  if (!organizations.length) return <p className="muted">집계 대상 조직이 없습니다.</p>
  return (
    <section className="scenario-adoption" aria-label="조직별 반영 현황">
      <h3>조직별 반영 현황</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="조직별 반영 표">
        <table className="data" aria-label="조직별 반영 현황">
          <thead><tr><th scope="col">조직</th><th scope="col">{caption(left)}</th><th scope="col">반영 승인 시각</th>
            {right && <><th scope="col">{caption(right)}</th><th scope="col">비교 기준 승인 시각</th></>}
          </tr></thead>
          <tbody>{organizations.map((id) => {
            const before = leftRows.get(id) ?? []
            const after = rightRows?.get(id) ?? []
            return <tr key={id}>
              <th scope="row">{orgName(id)}</th><td>{versionLabel(before) === '—' ? '미반영' : versionLabel(before)}</td><td>{times(before)}</td>
              {right && <><td>{versionLabel(after) === '—' ? '미반영' : versionLabel(after)}</td><td>{times(after)}</td></>}
            </tr>
          })}</tbody>
        </table>
      </div>
    </section>
  )
}

function ScenarioTable({ left, account, comparison }: { left: Snapshot; account: string; comparison?: Comparison }) {
  const right = comparison?.right
  const values = left.aggregate.values
  const rightValues = right?.aggregate.values ?? []
  const months = [...new Set([...snapshotMonths(values, account), ...snapshotMonths(rightValues, account)])].sort()
  const parts = partsOf(comparison?.differences ?? values)
  const label = right ? '두 시나리오 조직별 비교' : `${left.name} 조직별 금액`
  return (
    <>
      <OrganizationAdoption left={left} right={right} />
      {[left, right].map((snapshot) => snapshot && snapshot.aggregate.organization_values == null && (
        <p key={snapshot.name} className="hint muted">{snapshot.name}의 조직별 금액이 제공되지 않습니다.</p>
      ))}
      {months.length === 0 && <p className="hint muted">표시할 월별 금액이 없습니다.</p>}
      <div className="table-wrap" tabIndex={0} role="region" aria-label={label}>
        <table className="data" aria-label={label}>
          <ScenarioColumns months={months} left={left.name} right={right?.name} />
          <OrganizationAmounts left={left} right={right} months={months} account={account} />
          {months.length > 0 && <tfoot>{parts.map(({ key, text }) => (
            <tr key={key} className={key === 'adjustment_amount' ? undefined : 'total'}>
              <th scope="row">{text}</th><td colSpan={right ? 2 : 1} />
              {months.map((month) => <AmountCells key={month} compare={right != null}
                left={partOf(values, account, month, key)} right={partOf(rightValues, account, month, key)}
                delta={comparison && partOf(comparison.differences, account, month, key)} />)}
            </tr>
          ))}</tfoot>}
        </table>
      </div>
    </>
  )
}

/** 시나리오 저장·비교(UI-14). 시나리오는 저장 시점의 스냅샷이다. */
export function Scenarios() {
  const cycle = useCurrentCycle()
  return (
    <Page
      title="시나리오"
      purpose="전사 집계 스냅샷을 시점별로 저장하고, 두 스냅샷의 조직별 승인 금액과 Contingency 차이를 비교합니다."
      context={cycle && <b>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</b>}
      actions={cycle && <Link className="btn" to="/aggregates">전사 집계 열기</Link>}
    >
      {cycle ? <ScenarioWorkspace key={cycle.collection_cycle_id} cycleId={cycle.collection_cycle_id} /> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}

type ScenarioListProps = { scenarios: Scenario[]; picked: string[]; onToggle: (scenario: Scenario) => void }

/** 저장된 시나리오 목록. 비교에 넣을 두 개를 체크로 고른다. */
function ScenarioList({ scenarios, picked, onToggle }: ScenarioListProps) {
  const { userName } = useSession()
  if (scenarios.length === 0) {
    return (
      <Empty title="저장한 시나리오가 없습니다">
        <p className="muted">현재 전사 집계를 스냅샷으로 두 개 이상 저장하면, 두 시점의 조직별 승인 금액과 Contingency 차이를 비교할 수 있습니다.</p>
      </Empty>
    )
  }
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th>비교</th><th>이름</th><th>저장</th></tr></thead>
        <tbody>
          {scenarios.map((scenario) => (
            <tr key={scenario.scenario_id}>
              <td className="cell-check"><label><input type="checkbox" aria-label={`${scenario.scenario_name} 비교에 넣기`} checked={picked.includes(scenario.scenario_id)} onChange={() => onToggle(scenario)} /></label></td>
              <th scope="row">{scenario.scenario_name}</th>
              <td>{userName(scenario.app_user_id)} · {formatDateTime(scenario.scenario_created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ScenarioWorkspace({ cycleId }: { cycleId: string }) {
  const { templates } = useSession()
  const [chosenAccount, setAccount] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const state = useAsync(() => Promise.all([api.scenarios(cycleId), api.aggregates(cycleId)]), [cycleId])
  const selection = useAsync<ScenarioView | ScenarioDifference | null>(() => {
    if (picked.length === 2) return api.scenarioComparison(picked[0], picked[1])
    return picked.length === 1 ? api.scenario(picked[0]) : Promise.resolve(null)
  }, [picked[0], picked[1]])
  // 두 개까지만 고른다. 세 번째를 고르면 가장 먼저 고른 것이 빠진다.
  const toggle = (scenario: Scenario) => setPicked((previous) => (previous.includes(scenario.scenario_id) ? previous.filter((id) => id !== scenario.scenario_id) : [...previous, scenario.scenario_id].slice(-2)))
  return (
    <Async state={state}>
      {([scenarios, current]) => {
        const saved = selection.data
        const snapshots = !saved ? [] : 'left' in saved ? [saved.left, saved.right] : [saved]
        const accounts = accountsOf([...current.values, ...snapshots.flatMap((view) => view.aggregate.values)])
        const fallback = accountsOf(current.values).find(isSales) ?? accounts.find(isSales) ?? (defaultAccount(current) || accounts[0] || '')
        const account = accounts.includes(chosenAccount) ? chosenAccount : fallback
        const templateId = current.used_versions[0]?.ledger.template_id ?? templates[0]?.template_id ?? ''
        return (
          <>
            <SaveCurrent current={current} cycleId={cycleId} templateId={templateId} reload={state.reload} />
            <FilterCard label="시나리오 조회 조건">
              <AccountSelect accounts={accounts} value={account} onChange={setAccount} label="비교할 계정" />
              <p className="muted">금액 단위는 천원입니다.</p>
            </FilterCard>
            <TableCard title="저장된 시나리오" caption={scenarios.length > 0 ? `${scenarios.length}개 저장됨` : undefined}>
              <ScenarioList scenarios={scenarios} picked={picked} onToggle={toggle} />
              {scenarios.length === 1 && <p className="hint muted" style={{ marginTop: 8 }}>비교하려면 스냅샷을 하나 더 저장해 두 개를 고르세요. 하나만 고르면 저장 시점의 금액을 봅니다.</p>}
              {scenarios.length >= 2 && picked.length < 2 && <p className="hint muted" style={{ marginTop: 8 }}>하나를 고르면 저장 금액을 보고, 두 개를 고르면 차이를 비교합니다.</p>}
            </TableCard>
            {picked.length > 0 && <section className="section">
              <h2>{picked.length === 2 ? '비교' : '저장 시점의 조직별 금액'}</h2>
              <Async state={selection}>{(result) => result && ('left' in result
                ? <ScenarioTable left={snapshotOf(result.left)} account={account} comparison={{ right: snapshotOf(result.right), differences: result.differences }} />
                : <ScenarioTable left={snapshotOf(result)} account={account} />)}</Async>
            </section>}
            <section className="section">
              <details className="fold" open={picked.length === 0}>
                <summary>현재 집계 미리보기</summary>
                <div style={{ marginTop: 12 }}>
                  <ScenarioTable left={{ name: '현재', aggregate: current }} account={account} />
                </div>
              </details>
            </section>
          </>
        )
      }}
    </Async>
  )
}
