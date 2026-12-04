import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Icon, type IconName } from './Icon'

/* 화면 공통 카드 네 가지. 조회 조건(검색 카드) → 숫자 카드 줄 → 차트 카드 → 표 카드 순서로 쌓는다.
 * 색은 CellSure 토큰만 쓰고, 강조 카드는 한 줄에 하나만 둔다. */

/** 조회 조건(회차·조직·연도 선택 등)을 한 줄로 묶은 흰 카드. */
export function FilterCard({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return <div role="search" className={`filter-card${className ? ` ${className}` : ''}`} aria-label={label}>{children}</div>
}

export interface StatCardItem {
  label: string
  value: ReactNode
  unit?: string
  /** 오른쪽 아래의 선 아이콘. 뜻을 거드는 장식이라 낭독기에는 읽히지 않는다. */
  icon?: IconName
  /** 그 줄에서 가장 먼저 볼 숫자. 한 줄에 하나만 둔다. */
  emphasis?: boolean
  /** 갭·미제출처럼 주의가 필요한 숫자 */
  tone?: 'gap'
  note?: ReactNode
  /** 카드 전체가 이 화면으로 가는 링크가 된다. */
  to?: string
}

function StatCardBody({ item }: { item: StatCardItem }) {
  return <>
    <span className="stat-card-label">{item.label}</span>
    <span className="stat-card-value">{item.value}{item.unit && <small>{item.unit}</small>}</span>
    {item.note && <span className="stat-card-note">{item.note}</span>}
    {item.icon && <span className="stat-card-icon"><Icon name={item.icon} size={40} /></span>}
  </>
}

/** 숫자 카드 줄. 첫 카드(강조)는 채운 색, 나머지는 흰 카드다. */
export function StatCards({ label, items }: { label: string; items: StatCardItem[] }) {
  return (
    <ul className="stat-cards" aria-label={label}>
      {items.map((item) => (
        <li key={item.label} className="stat-card" data-emphasis={item.emphasis ? 'true' : undefined} data-tone={item.tone}>
          {item.to ? <Link to={item.to} className="stat-card-link"><StatCardBody item={item} /></Link> : <StatCardBody item={item} />}
        </li>
      ))}
    </ul>
  )
}

/** 카드 머리: 제목 앞 색 막대, 보조 설명, 오른쪽 끝의 더 보기·작업. */
function CardHead({ id, title, caption, end }: { id: string; title: string; caption?: ReactNode; end?: ReactNode }) {
  return (
    <div className="card-head">
      <div>
        <h2 id={id}>{title}</h2>
        {caption && <p className="card-caption">{caption}</p>}
      </div>
      {end && <div className="card-head-end">{end}</div>}
    </div>
  )
}

export interface LegendItem { label: string; tone: string }

/** 차트 카드: 제목·기간, 차트, 아래쪽 범례. */
export function ChartCard({ title, caption, legend, actions, children }: { title: string; caption?: ReactNode; legend?: LegendItem[]; actions?: ReactNode; children: ReactNode }) {
  const id = useId()
  return (
    <section className="board-card chart-card" aria-labelledby={id}>
      <CardHead id={id} title={title} caption={caption} end={actions} />
      {children}
      {legend && legend.length > 0 && (
        <ul className="stack-legend chart-card-legend" aria-label="범례">
          {legend.map((item) => <li key={item.label}><i data-tone={item.tone} />{item.label}</li>)}
        </ul>
      )}
    </section>
  )
}

/** 표 카드: 제목과 더 보기 링크, 그 아래 표나 목록. */
export function TableCard({ title, caption, moreTo, moreLabel, actions, className, children }: { title: string; caption?: ReactNode; moreTo?: string; moreLabel?: string; actions?: ReactNode; className?: string; children: ReactNode }) {
  const id = useId()
  const more = moreTo && <Link to={moreTo} className="card-more" aria-label={moreLabel ?? `${title} 더 보기`}>더 보기</Link>
  return (
    <section className={`board-card table-card${className ? ` ${className}` : ''}`} aria-labelledby={id}>
      <CardHead id={id} title={title} caption={caption} end={(actions || more) && <>{actions}{more}</>} />
      {children}
    </section>
  )
}
