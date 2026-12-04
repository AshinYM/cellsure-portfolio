import { CURRENT, rows } from './monthlyData'
import { monthLabel, num, profitDrivers, signed, signedPercent, tone } from './monthlyModel'
import { ImpactBar, Panel } from './ui'

function AccountComparison({ account }: { account: string }) {
  const matched = rows.filter(row => row.account === account)
  const plan = matched.reduce((sum, row) => sum + row.plan, 0)
  const actual = matched.reduce((sum, row) => sum + row.actual, 0)
  const rate = plan === 0 ? null : signedPercent((actual / plan - 1) * 100)
  return (
    <p className="monthly-factor-note">
      영업이익을 가장 많이 줄인 <strong>{account}</strong>의 계획은 <strong>{num(plan)}</strong>, 실적은 <strong>{num(actual)}</strong>{rate && <> ({rate})</>}입니다.
    </p>
  )
}

export function ProfitBridge() {
  const { plan, actual, drivers } = profitDrivers()
  const maximum = Math.abs(drivers[0]?.[1] ?? 0)
  const largestLoss = drivers.find(([, impact]) => impact < 0)
  return (
    <Panel title="계획 대비 영업이익 증감 요인" subtitle={`전사 · ${monthLabel(CURRENT)} 마감 · 영향이 큰 계정부터 표시합니다.`} unit>
      <div className="insights-card-body">
        <dl className="monthly-primary-metrics monthly-profit-totals">
          <div><dt>계획 영업이익</dt><dd>{num(plan)}</dd></div>
          <div className="monthly-primary-actual"><dt>실적 영업이익</dt><dd>{num(actual)}</dd></div>
          <div><dt>계획 대비 증감</dt><dd className={tone(actual < plan)}>{signed(actual - plan)}</dd></div>
        </dl>
        <div className="monthly-factor-scale monthly-factor-grid" aria-hidden="true">
          <span>계정</span>
          <div><span>이익 감소</span><span>0</span><span>이익 증가</span></div>
          <span>영업이익 영향</span>
        </div>
        <ul className="monthly-factor-list" aria-label="계정별 영업이익 영향">
          {drivers.map(([account, impact]) => (
            <li className="monthly-factor-grid" key={account}>
              <span>{account}</span>
              <ImpactBar impact={impact} maximum={maximum} />
              <strong className={tone(impact < 0)}>{signed(impact)}</strong>
            </li>
          ))}
        </ul>
        {largestLoss && <AccountComparison account={largestLoss[0]} />}
      </div>
    </Panel>
  )
}
