import { Panel } from './ui'

const terms = [
  ['계획', '목표, 예산', '연초에 확정한 경영계획 금액'],
  ['실적', '결과, 확정치', '마감된 실제 금액. 아직 마감 전인 숫자는 "추정"으로 따로 표시'],
  ['당월 / 누계', '월, 연누적, YTD', '누계 = 1월부터 당월까지 합계'],
  ['달성률', '상대차이, 증감률', '매출·영업이익: `실적 ÷ 계획 × 100`. 100% 이상이면 계획 달성'],
  ['집행률', '비용 달성률', '영업비용: `실적 ÷ 계획 × 100`. 100% 이하면 계획 안에서 씀, 넘으면 초과'],
  ['계획 대비 증감', '차이, 갭', '`실적 − 계획`. 항목 그대로의 증감 (비용 +100 = 100 더 씀)'],
  ['영업이익 영향', '손익차이, 이익 영향', '영업이익에 더해지거나 깎인 금액. 매출 `실적 − 계획`, 비용 `계획 − 실적`'],
  ['계정 실적', '—', '한 조직·한 계정의 당월 실적 금액'],
  ['전년 동기 대비', 'YoY, 전년비', '2025년 같은 기간 실적과 비교한 증감률 (당월 · 누계)'],
  ['직전 분기 대비', 'QoQ, 전분기비', '분기 첫 달·마지막 달에만 표시. 직전 분기와 그 전 분기 실적 비교'],
  ['월별 추이', '12개월 추세', '실제 값의 흐름. "추세"는 방향을 판단할 때만 씀'],
  ['영업이익 증감 요인', '변동 요인, 브리지', '계획 영업이익에서 실적까지 계정별로 더하고 뺀 금액'],
  ['영업이익', '—', '`매출 − 영업비용`. 조직 단위 영업이익은 공통비 배분 기준이 없어 전사만 표시'],
] as const

/** 백틱으로 감싼 부분은 계산식이라 code로 보여 준다. */
function Meaning({ text }: { text: string }) {
  return <>{text.split('`').map((part, index) => index % 2 ? <code key={index}>{part}</code> : part)}</>
}

export function Glossary() {
  return (
    <Panel title="용어 정리" subtitle="화면 전체에서 아래 용어 하나만 씁니다.">
      <div className="insights-card-body insights-scroll">
        <table className="monthly-glossary">
          <thead><tr><th scope="col">쓰는 말</th><th scope="col">쓰지 않는 말</th><th scope="col">뜻 · 계산</th></tr></thead>
          <tbody>{terms.map(([term, avoid, meaning]) => <tr key={term}><th scope="row">{term}</th><td>{avoid}</td><td><Meaning text={meaning} /></td></tr>)}</tbody>
        </table>
      </div>
    </Panel>
  )
}
