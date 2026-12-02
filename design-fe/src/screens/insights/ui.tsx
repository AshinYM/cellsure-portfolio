import type { ReactNode } from 'react'
import { formatAmount, formatDelta } from '../../domain/format'

export const amount = (value: number | null) => formatAmount(value?.toString())
export const delta = (value: number) => formatDelta(String(value))
const oneDecimal = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 })
/** 백만원 표시. 천 단위 콤마, 소수 한 자리까지. signed면 +/− 부호를 붙인다. */
export function millions(value: number, signed = true): string {
  const text = oneDecimal.format(Math.abs(value))
  if (!signed || text === '0') return text
  return (value > 0 ? '+' : '−') + text
}
export const amountTone = (value: number) => value < 0 ? 'insights-loss' : value > 0 ? 'insights-gain' : ''

export function Unit({ label = '천원' }: { label?: string }) {
  return <span className="insights-unit">단위: {label}</span>
}

export function Panel({ title, subtitle, unit, children }: {
  title: string
  subtitle?: ReactNode
  /** true면 천원, 문자열이면 그 단위를 표시한다. */
  unit?: boolean | string
  children: ReactNode
}) {
  return (
    <section className="insights-card" aria-label={title}>
      <header className="insights-card-head">
        <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
        {unit && <Unit label={typeof unit === 'string' ? unit : undefined} />}
      </header>
      {children}
    </section>
  )
}

export function Metrics({ items }: {
  items: readonly { label: string; value: string; tone?: string }[]
}) {
  return (
    <dl className="insights-metrics">
      {items.map(({ label, value, tone }) => (
        <div key={label}><dt>{label}</dt><dd className={`num ${tone ?? ''}`}>{value}</dd></div>
      ))}
    </dl>
  )
}

export function ChoiceGroup<T extends string>({ label, options, selected, onChange }: {
  label: string
  options: readonly { id: T; label: string }[]
  selected: T
  onChange: (id: T) => void
}) {
  return (
    <div className="seg insights-choices" role="group" aria-label={label}>
      {options.map(({ id, label: name }) => (
        <button key={id} type="button" aria-pressed={selected === id} onClick={() => onChange(id)}>{name}</button>
      ))}
    </div>
  )
}
