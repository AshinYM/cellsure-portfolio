import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { Stat, Stats, WaterfallChart } from '../components/viz'
import { annualPl, plBridge, type PlLine } from '../domain/annualPl'
import { formatAmount, formatDelta, joinKept } from '../domain/format'

const BRIDGE_LABELS = ['연간 매출', '영업비용', '연간 영업이익']

function PlStat({ label, line, costLike = false }: { label: string; line: PlLine; costLike?: boolean }) {
  const gap = line.gap == null ? null : formatDelta(line.gap)
  // 비용은 늘면 나쁘고, 매출·이익은 줄면 나쁘다.
  const isBad = line.gap != null && line.gap !== '0' && (costLike ? !line.gap.startsWith('-') : line.gap.startsWith('-'))
  // 단위는 카드 머리글(전사 연결 · 실적 + 남은 달 추정 · 천원)에 1회만 적고 큰 숫자는 잘림 없이 표시한다(Neon G-04·05).
  return <Stat label={label} value={formatAmount(line.outlook)}
    note={gap ? joinKept([`계획 대비 ${gap}`, `계획 ${formatAmount(line.plan)}`]) : '계획과 견줄 값 없음'} tone={isBad ? 'gap' : undefined} />
}

/** 전사 연간 손익 전망(12/1 멘토 피드백). 연결 합산(API-AG-09)의 매출액·영업비용·영업이익을 실적+추정으로 1년치 더한다. */
export function AnnualPl({ cycleId, year }: { cycleId: string; year: number }) {
  const state = useAsync(() => api.consolidated(cycleId), [cycleId])
  const title = `${year}년 연간 손익 전망`
  const pl = state.data ? annualPl(state.data.values, year) : null
  const bridge = pl ? plBridge(pl) : null
  return (
    <section className="home-section annual-pl" aria-label={title}>
      <header className="home-section-head"><div><h2>{title}</h2><p>전사 연결 · 실적 + 남은 달 추정 · 천원</p></div></header>
      {state.error != null && <p className="amount-note" role="alert">연간 손익을 불러오지 못했습니다. 아래 계정별 금액은 그대로 볼 수 있습니다.</p>}
      {pl && (
        <div className="annual-pl-body">
          <Stats>
            <PlStat label="연간 매출" line={pl.revenue} />
            <PlStat label="연간 영업비용" line={pl.cost} costLike />
            <PlStat label="연간 영업이익" line={pl.profit} />
          </Stats>
          {bridge
            ? <WaterfallChart steps={bridge} label={`${title} 손익 브리지`} labels={BRIDGE_LABELS} />
            : <p className="amount-note">영업이익 계정이 아직 없습니다. 연결 합산에 영업이익이 들어오면 손익 브리지를 그립니다.</p>}
        </div>
      )}
    </section>
  )
}
