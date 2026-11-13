import type { ReactNode } from 'react'

/** 화면 맨 위 요약 지표 띠. 지표는 그 화면에서 판단에 쓰는 것만 두고, 숫자마다 무엇의 몇인지 설명을 붙인다. */
export function Stats({ children }: { children: ReactNode }) {
  return <div className="stats">{children}</div>
}

type StatProps = {
  label: string
  value: ReactNode
  unit?: string
  /** 숫자가 뜻하는 바를 한 줄로 */
  note?: ReactNode
  /** brand: 내가 할 일이 있음 · gap: 살펴봐야 함 */
  tone?: 'brand' | 'gap'
  /** 숫자를 거드는 작은 그림(막대 등) */
  children?: ReactNode
}

export function Stat({ label, value, unit, note, tone, children }: StatProps) {
  return (
    <div className="stat" role="group" aria-label={label} data-tone={tone}>
      <p className="stat-label">{label}</p>
      <p className="stat-value">{value}{unit && <span>{unit}</span>}</p>
      {children}
      {note && <p className="stat-note">{note}</p>}
    </div>
  )
}

export type Segment = { label: string; value: number; tone: 'approved' | 'pending' | 'rejected' | 'muted' | 'share' }

/** 구성 비율 막대. 색만으로 읽지 않도록 아래에 이름과 숫자를 적고, 낭독기에는 한 문장으로 읽힌다. */
export function StackBar({ label, segments, hideLegend }: { label: string; segments: Segment[]; hideLegend?: boolean }) {
  const shown = segments.filter((s) => s.value > 0)
  const total = shown.reduce((sum, s) => sum + s.value, 0)
  // 같은 색의 몫은 진하기로 나눈다(막대와 범례가 같은 진하기를 쓴다).
  const shade = (s: Segment, index: number) => (s.tone === 'share' ? Math.max(0.3, 1 - index * 0.22) : undefined)
  return (
    <div className="stack">
      <div className="stack-bar" role="img" aria-label={`${label}: ${shown.map((s) => `${s.label} ${s.value}`).join(', ')}`}>
        {shown.map((s, index) => <i key={s.label} data-tone={s.tone} style={{ width: `${(s.value / total) * 100}%`, opacity: shade(s, index) }} />)}
      </div>
      {!hideLegend && <ul className="stack-legend" aria-hidden="true">{shown.map((s, index) => <li key={s.label}><i data-tone={s.tone} style={{ opacity: shade(s, index) }} />{s.label} <b>{s.value}</b></li>)}</ul>}
    </div>
  )
}

/** 진행 막대(0~1). 옆에 숫자가 있으므로 그림은 낭독기에서 숨긴다. */
export function Progress({ ratio, tone }: { ratio: number; tone?: 'gap' }) {
  return <span className="progress" data-tone={tone} aria-hidden="true"><i style={{ width: `${Math.min(1, Math.max(0, ratio)) * 100}%` }} /></span>
}

/** 증감 막대: 가운데를 0으로 두고 늘면 오른쪽(테라코타), 줄면 왼쪽(그린). 목록에서 차이의 크기를 한눈에 견주게 한다. */
export function DeltaBar({ value, max }: { value: number; max: number }) {
  const width = max > 0 ? (Math.abs(value) / max) * 50 : 0
  return <span className="delta-bar" aria-hidden="true"><i data-dir={value < 0 ? 'down' : 'up'} style={{ width: `${width}%` }} /></span>
}
