import type { ComponentType, ReactNode, SVGProps } from 'react'

export type IconName = 'home' | 'guide' | 'submissions' | 'upload' | 'ledgers' | 'baseline' | 'gap' | 'aggregates' | 'scenarios' | 'settings' | 'users' | 'validation' | 'search' | 'check' | 'close' | 'download' | 'send' | 'monitor' | 'sun' | 'moon' | 'chevron-left' | 'chevron-right' | 'bell' | 'sparkles' | 'insights' | 'help' | 'alert' | 'sort' | 'sort-asc' | 'sort-desc' | 'refresh'

// 24 격자, 선 굵기 1.7. 글자 옆에서 뜻을 거드는 용도라 장식 없이 한 가지 굵기만 쓴다.
const SHAPES: Record<IconName, ReactNode> = {
  home: <path d="m4 11 8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1v-8Z" />,
  guide: <path d="M12 7a3 3 0 0 0-3-3H4v13h5a3 3 0 0 1 3 3m0-13a3 3 0 0 1 3-3h5v13h-5a3 3 0 0 0-3 3m0-13v13" />,
  submissions: <path d="M4 6h10M4 12h10M4 18h6m6-1 2 2 3.5-4" />,
  upload: <path d="M12 16V5m0 0L8 9m4-4 4 4M5 19h14" />,
  ledgers: <><path d="M6 7v10m4-12h9m-9 7h9m-9 7h6" /><circle cx="6" cy="5" r="1.6" /><circle cx="6" cy="12" r="1.6" /><circle cx="6" cy="19" r="1.6" /></>,
  baseline: <path d="m12 3 7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6l7-3Zm-3 9 2 2 4-4" />,
  gap: <path d="M3 20h18M6 20v-9m6 9V5m6 15v-6" />,
  aggregates: <path d="M17 5H7l6 7-6 7h10" />,
  scenarios: <path d="m12 4 8 4-8 4-8-4 8-4Zm-8 8 8 4 8-4M4 16l8 4 8-4" />,
  settings: <><path d="M4 7h9m4 0h3M4 17h3m4 0h9" /><circle cx="15" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></>,
  users: <><circle cx="9" cy="8" r="3" /><path d="M3 19c0-3 2.7-5 6-5s6 2 6 5m1-13.5a3 3 0 0 1 0 5m2 4c1.8.6 3 2.1 3 4.5" /></>,
  validation: <><circle cx="12" cy="12" r="8" /><path d="m8.5 12 2.5 2.5 4.5-5" /></>,
  search: <><circle cx="11" cy="11" r="6" /><path d="m20 20-4.5-4.5" /></>,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  download: <path d="M12 4v11m0 0-4-4m4 4 4-4M5 19h14" />,
  monitor: <path d="M4 5h16v11H4V5Zm5 15h6m-3-4v4" />,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4m0-12.8L17 7M7 17l-1.4 1.4" /></>,
  'chevron-left': <path d="m15 6-6 6 6 6" />,
  'chevron-right': <path d="m9 6 6 6-6 6" />,
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />,
  send: <path d="M20 4 3 11l6 3m11-10-8 16-3-6m11-10L9 14" />,
  bell: <path d="M15 17H5a1 1 0 0 1-.8-1.6L6 13V9.5a6 6 0 1 1 12 0V13l1.8 2.4A1 1 0 0 1 19 17h-4Zm-5 0a2 2 0 0 0 4 0" />,
  sparkles: <path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3Zm6.5 11.5.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1ZM5 15l.7 1.8L7.5 17.5l-1.8.7L5 20l-.7-1.8-1.8-.7 1.8-.7L5 15Z" />,
  insights: <><path d="M3 20h18" /><path d="m5 15 4.5-4.5 3.5 3 6-6.5" /><path d="M15 7h4v4" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.6 9.4a2.5 2.5 0 0 1 4.7.9c0 1.6-2.3 2-2.3 3.2" /><circle cx="12" cy="16.8" r="0.6" fill="currentColor" stroke="none" /></>,
  alert: <><circle cx="12" cy="12" r="9" /><path d="M12 8v5" /><circle cx="12" cy="16.3" r="0.6" fill="currentColor" stroke="none" /></>,
  sort: <path d="m8 9 4-4 4 4M16 15l-4 4-4-4" />,
  'sort-asc': <path d="m8 14 4-4 4 4" />,
  'sort-desc': <path d="m8 10 4 4 4-4" />,
  refresh: <path d="M20 11a8 8 0 1 0 2 5.3M20 4v7h-7" />,
}

/** 선 아이콘. 항상 글자 옆에서 뜻을 거드는 용도라 낭독기에서는 숨긴다. */
export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  )
}

type SvgComponent = ComponentType<SVGProps<SVGSVGElement>>

/** Astryx 컴포넌트(내비 항목 등)에 넘기는 같은 아이콘. 크기는 Astryx가 정하므로 선 모양만 준다. 모듈에서 한 번 만들어 렌더마다 새 컴포넌트가 생기지 않게 한다. */
export const ICON_COMPONENTS = Object.fromEntries(
  (Object.keys(SHAPES) as IconName[]).map((name) => [
    name,
    (props: SVGProps<SVGSVGElement>) => (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
        {SHAPES[name]}
      </svg>
    ),
  ]),
) as Record<IconName, SvgComponent>
