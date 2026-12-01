import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { api, type AggregateView } from '../api/endpoints'
import type { AggregateValue, Scenario, ScenarioDifference } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Async, Delta, Empty, Field, Page, useAction, useToast } from '../components/ui'
import { formatAmount, formatDateTime, formatMonth } from '../domain/format'
import { AccountSelect, accountsOf, adjustmentOf, defaultAccount, monthsOf, monthsWithAmounts, pick } from './aggregateShared'

const PARTS = [
  { key: 'approved_amount', text: '조직 승인분' },
  { key: 'adjustment_amount', text: 'Contingency' },
  { key: 'total_amount', text: '합계' },
] as const

const isTyped = (values: AggregateValue[]) => values.some(({ value_type }) => value_type !== undefined)

/** 값 유형이 있는 실서버 응답은 Contingency를 계정 없는 행으로 따로 주고 계정 행 합계에 넣지 않는다(집계 화면과 같은 규칙). */
const partsOf = (values: AggregateValue[]) => (isTyped(values) ? PARTS.filter((part) => part.key !== 'total_amount') : PARTS)

function partOf(values: AggregateValue[], account: string, month: string, key: (typeof PARTS)[number]['key']) {
  return isTyped(values) && key === 'adjustment_amount' ? adjustmentOf(values, month) : pick(values, account, month)?.[key]
}

function composition(aggregate: AggregateView['used_versions'], orgName: (id: string) => string): string {
  return aggregate.filter((u) => u.version).map((u) => `${orgName(u.ledger.organization_id)} v${u.version!.document_version_version_no}`).join(' · ')
}

function SaveCurrent({ current, account, cycleId, templateId, reload }: { current: AggregateView; account: string; cycleId: string; templateId: string; reload: () => void }) {
  const { orgName } = useSession()
  const [name, setName] = useState('')
  const save = useAction()
  const notify = useToast()
  // 금액이 있는 달만 보인다. 회차 범위의 빈 달이 앞에 늘어서 실제 값이 가로 스크롤 끝으로 밀리지 않게 한다.
  const months = monthsWithAmounts(current.values, account)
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
    <form onSubmit={submit} noValidate>
      <div className="table-wrap" style={{ marginBottom: 10 }}>
        <table className="data">
          <thead><tr><th>지금 상태</th>{months.map((m) => <th key={m} className="num">{formatMonth(m)}</th>)}</tr></thead>
          <tbody>
            {partsOf(current.values).map((part) => (
              <tr key={part.key} className={part.key === 'total_amount' ? 'total' : undefined}>
                <th scope="row">{part.text}</th>
                {months.map((m) => <td key={m} className="num">{formatAmount(partOf(current.values, account, m, part.key))}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint muted" style={{ marginBottom: 10 }}>구성: {composition(current.used_versions, orgName)}. 조직별 버전은 고르지 않고, 저장하는 순간의 현재 반영 버전이 자동으로 기록됩니다.</p>
      <Field label="시나리오 이름" error={save.error}>{(props) => <input {...props} type="text" required value={name} onChange={(event) => setName(event.target.value)} />}</Field>
      <button type="submit" className="btn primary" disabled={save.busy || name.trim() === ''}>{save.busy ? '저장하는 중…' : '현재 상태 저장'}</button>
    </form>
  )
}

function Comparison({ result, account }: { result: ScenarioDifference; account: string }) {
  const { orgName } = useSession()
  const months = monthsOf(result.differences)
  return (
    <>
      <div className="table-wrap">
        <table className="data">
          <thead><tr><th>월</th><th>구분</th><th className="num">{result.left.scenario.scenario_name}</th><th className="num">{result.right.scenario.scenario_name}</th><th className="num">차이</th></tr></thead>
          <tbody>
            {months.flatMap((month) => partsOf(result.differences).map((part) => (
              <tr key={month + part.key} className={part.key === 'total_amount' ? 'total' : undefined}>
                <th scope="row">{part.key === 'approved_amount' ? formatMonth(month) : ''}</th>
                <td>{part.text}</td>
                <td className="num">{formatAmount(partOf(result.left.aggregate.values, account, month, part.key))}</td>
                <td className="num">{formatAmount(partOf(result.right.aggregate.values, account, month, part.key))}</td>
                <td className="num strong"><Delta value={partOf(result.differences, account, month, part.key)} /></td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
      <dl className="kv" style={{ marginTop: 10 }}>
        {[result.left, result.right].map((view) => (
          <div key={view.scenario.scenario_id} style={{ display: 'contents' }}>
            <dt>{view.scenario.scenario_name}</dt>
            <dd>{formatDateTime(view.scenario.scenario_created_at)} 저장 · {composition(view.aggregate.used_versions, orgName)}</dd>
          </div>
        ))}
      </dl>
    </>
  )
}

/** 시나리오 저장·비교(UI-14). 시나리오는 저장 시점의 스냅샷이다. */
export function Scenarios() {
  const cycle = useCurrentCycle()
  return (
    <Page
      title="시나리오"
      purpose="전사 집계를 저장하고, 두 시나리오의 승인 금액과 Contingency 차이를 비교합니다."
      actions={cycle && <Link className="btn" to="/aggregates">전사 집계 열기</Link>}
    >
      {cycle ? <ScenarioWorkspace cycleId={cycle.collection_cycle_id} /> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}

type ScenarioListProps = { scenarios: Scenario[]; picked: string[]; onToggle: (scenario: Scenario) => void }

/** 저장된 시나리오 목록. 비교에 넣을 두 개를 체크로 고른다. */
function ScenarioList({ scenarios, picked, onToggle }: ScenarioListProps) {
  const { userName } = useSession()
  if (scenarios.length === 0) return <Empty title="저장한 시나리오가 없습니다" />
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
  const comparison = useAsync(() => (picked.length === 2 ? api.scenarioComparison(picked[0], picked[1]) : Promise.resolve(null)), [picked.join()])
  // 두 개까지만 고른다. 세 번째를 고르면 가장 먼저 고른 것이 빠진다.
  const toggle = (scenario: Scenario) => setPicked((previous) => (previous.includes(scenario.scenario_id) ? previous.filter((id) => id !== scenario.scenario_id) : [...previous, scenario.scenario_id].slice(-2)))
  return (
    <Async state={state}>
        {([scenarios, current]) => {
          const accounts = accountsOf(current.values)
          const account = chosenAccount || defaultAccount(current)
          return (
          <>
            <div className="filters"><AccountSelect accounts={accounts} value={account} onChange={setAccount} /></div>
            <p className="hint muted" style={{ marginBottom: 8 }}>금액 단위는 천원입니다.</p>
            <div className="two-col">
              <section>
                <h2 style={{ fontSize: 14, marginBottom: 8 }}>저장된 시나리오</h2>
                <ScenarioList scenarios={scenarios} picked={picked} onToggle={toggle} />
              </section>
              <section>
                <h2 style={{ fontSize: 14, marginBottom: 8 }}>현재 상태 저장</h2>
                <SaveCurrent current={current} account={account} cycleId={cycleId} templateId={current.used_versions[0]?.ledger.template_id ?? templates[0]?.template_id ?? ''} reload={state.reload} />
              </section>
            </div>
            <section className="section">
              <h2>비교</h2>
              {picked.length < 2 ? <p className="muted">저장된 시나리오에서 두 개를 고르세요.</p> : <Async state={comparison}>{(result) => (result ? <Comparison result={result} account={account} /> : null)}</Async>}
            </section>
          </>
          )
        }}
    </Async>
  )
}
