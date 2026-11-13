import type { ReactNode } from 'react'

export type IconName = 'guide' | 'submissions' | 'upload' | 'ledgers' | 'baseline' | 'gap' | 'aggregates' | 'scenarios' | 'settings' | 'users' | 'agent' | 'validation' | 'search' | 'check' | 'close' | 'download' | 'send'

// 24 격자, 선 굵기 1.7. 글자 옆에서 뜻을 거드는 용도라 장식 없이 한 가지 굵기만 쓴다.
const SHAPES: Record<IconName, ReactNode> = {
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
  agent: <path d="M5 6h14v9H10l-5 4V6Z" />,
  validation: <><circle cx="12" cy="12" r="8" /><path d="m8.5 12 2.5 2.5 4.5-5" /></>,
  search: <><circle cx="11" cy="11" r="6" /><path d="m20 20-4.5-4.5" /></>,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  download: <path d="M12 4v11m0 0-4-4m4 4 4-4M5 19h14" />,
  send: <path d="M20 4 3 11l6 3m11-10-8 16-3-6m11-10L9 14" />,
}

/** 선 아이콘. 항상 글자 옆에서 뜻을 거드는 용도라 낭독기에서는 숨긴다. */
export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  )
}
