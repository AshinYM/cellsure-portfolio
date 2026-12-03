import type { IconName } from '../components/Icon'

export type NavItem = { to: string; name: string; about: string; icon: IconName }
/** band: 사이드바가 아니라 상단 띠에 두는 묶음(설정·사용자 관리, 12/3 디자인 개편). */
export type NavGroup = { title: string; planningOnly?: boolean; band?: boolean; items: NavItem[] }

/** 화면 묶음 이름. 내비와 상단 바의 경로가 같은 말을 쓴다. */
export const GROUP = { START: '시작', WORK: '제출과 버전', PLANNING: '경영기획', CHECK: '점검', ADMIN: '관리' } as const

/** 왼쪽 내비. 한 줄 설명은 낭독기에 링크 설명으로 읽힌다. */
export const NAV: NavGroup[] = [
  { title: GROUP.START, items: [{ to: '/home', name: '업무 홈', about: '이번 회차의 금액과 검토할 제출', icon: 'home' }, { to: '/inbox', name: '받은 알림', about: 'Ping·리마인드·반려를 조직별 방으로', icon: 'bell' }] },
  {
    title: GROUP.WORK,
    items: [
      { to: '/submissions', name: '제출 현황', about: '누가 냈고 무엇이 남았는지', icon: 'submissions' },
      { to: '/upload', name: '파일 업로드', about: '회신 엑셀을 새 버전으로 올리기', icon: 'upload' },
      { to: '/ledgers', name: '원장·버전 계보', about: '버전 이력과 현재 반영 버전', icon: 'ledgers' },
      { to: '/baseline', name: '기준 버전 조회', about: '승인된 숫자만 읽기 전용으로', icon: 'baseline' },
      { to: '/agent', name: 'Agent', about: '에이전트 제안 확정과 소명·집계 작업 맡기기', icon: 'sparkles' },
    ],
  },
  {
    title: GROUP.PLANNING,
    planningOnly: true,
    items: [
      { to: '/gap-analysis', name: '갭 분석', about: '조직·월별 갭과 사유 모아 보기', icon: 'gap' },
      { to: '/insights', name: '인사이트', about: '월간 리포트, 소명 검증, 분석 대화와 차년도 계획 제안', icon: 'insights' },
      { to: '/aggregates', name: '전사 집계', about: '승인분 합계와 Contingency', icon: 'aggregates' },
      { to: '/scenarios', name: '시나리오', about: '시점별 집계를 저장하고 비교', icon: 'scenarios' },
    ],
  },
  { title: GROUP.CHECK, planningOnly: true, items: [{ to: '/validation', name: '검증 결과', about: '인식 정확도 측정 기록', icon: 'validation' }] },
  {
    title: GROUP.ADMIN,
    planningOnly: true,
    band: true,
    items: [
      { to: '/settings', name: '설정', about: '갭 기준과 Ping 수신자', icon: 'settings' },
      { to: '/users', name: '사용자 관리', about: '역할과 담당 조직 지정', icon: 'users' },
    ],
  },
]

/** 지금 주소의 내비 항목. 화면 제목 옆 아이콘에 쓴다. */
export function navItemOf(pathname: string): NavItem | undefined {
  return NAV.flatMap((group) => group.items).find((item) => pathname === item.to || pathname.startsWith(`${item.to}/`))
}

/** 지금 주소가 속한 화면 묶음. 상단 띠의 묶음 탭과 머리글 위 현재 위치에 쓴다. */
export function navGroupOf(pathname: string): NavGroup | undefined {
  return NAV.find((group) => group.items.some((item) => pathname === item.to || pathname.startsWith(`${item.to}/`)))
}
