import type { ReactNode } from 'react'
import { formatAmount, formatDelta } from '../../domain/format'

export const amount = (value: number | null) => formatAmount(value?.toString())
export const delta = (value: number) => formatDelta(String(value))
export const amountTone = (value: number) => value < 0 ? 'insights-loss' : value > 0 ? 'insights-gain' : ''

export function Unit() {
  return <span className="insights-unit">단위: 천원</span>
}

export function Panel({ title, subtitle, unit, children }: {
  title: string
  subtitle?: string
  unit?: boolean
  children: ReactNode
}) {
  return (
    <section className="insights-card" aria-label={title}>
      <header className="insights-card-head">
        <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
        {unit && <Unit />}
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
