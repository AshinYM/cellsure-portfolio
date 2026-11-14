import type { IconName } from '../components/Icon'

export type NavItem = { to: string; name: string; about: string; icon: IconName }
export type NavGroup = { title: string; planningOnly?: boolean; items: NavItem[] }

/** 화면 묶음 이름. 내비와 상단 바의 경로가 같은 말을 쓴다. */
export const GROUP = { START: '시작', WORK: '제출과 버전', PLANNING: '경영기획', CHECK: '점검' } as const

/** 왼쪽 내비. 이름은 화면 제목과 같다. 한 줄 설명은 마우스를 올리면 보이고 낭독기에는 링크 설명으로 읽힌다. */
export const NAV: NavGroup[] = [
  { title: GROUP.START, items: [{ to: '/home', name: '업무 홈', about: '지금 할 일과 이번 회차 상태', icon: 'home' }] },
  {
    title: GROUP.WORK,
    items: [
      { to: '/submissions', name: '제출 현황', about: '누가 냈고 무엇이 남았는지', icon: 'submissions' },
      { to: '/upload', name: '파일 업로드', about: '회신 엑셀을 새 버전으로 올리기', icon: 'upload' },
      { to: '/ledgers', name: '원장·버전 계보', about: '버전 이력과 현재 반영 버전', icon: 'ledgers' },
      { to: '/baseline', name: '기준 버전 조회', about: '승인된 숫자만 읽기 전용으로', icon: 'baseline' },
    ],
  },
  {
    title: GROUP.PLANNING,
    planningOnly: true,
    items: [
      { to: '/gap-analysis', name: '갭 분석', about: '조직·월별 갭과 사유 모아 보기', icon: 'gap' },
      { to: '/aggregates', name: '전사 집계', about: '승인분 합계와 Contingency', icon: 'aggregates' },
      { to: '/scenarios', name: '시나리오', about: '시점별 집계를 저장하고 비교', icon: 'scenarios' },
      { to: '/settings', name: '설정', about: '갭 기준과 Ping 수신자', icon: 'settings' },
      { to: '/users', name: '사용자 관리', about: '역할과 담당 조직 지정', icon: 'users' },
      // 고도화 화면(UI-16). 지금은 화면 구성만 보인다.
      { to: '/agent', name: 'Agent 미리보기', about: '고도화 화면의 구성 예시', icon: 'agent' },
    ],
  },
  // 열람자 미결(FN-QA-02)이라 우선 모두에게 보인다.
  { title: GROUP.CHECK, items: [{ to: '/validation', name: '검증 결과', about: '인식 정확도 측정 기록', icon: 'validation' }] },
]

/** 지금 주소의 내비 항목. 화면 제목 옆 아이콘에 쓴다. */
export function navItemOf(pathname: string): NavItem | undefined {
  return NAV.flatMap((group) => group.items).find((item) => pathname === item.to || pathname.startsWith(`${item.to}/`))
}

/** 상단 바에 적는 경로: [묶음, 화면]. 내비에 없는 화면(버전 작업 공간 등)은 따로 정한다. */
export function crumbOf(pathname: string): [group: string, page: string] {
  if (pathname.startsWith('/versions/')) return [GROUP.WORK, '버전 작업 공간']
  if (pathname.endsWith('/compare')) return [GROUP.WORK, '두 버전 비교']
  if (pathname === '/welcome') return [GROUP.START, '사용 안내']
  for (const group of NAV) {
    const item = group.items.find((i) => pathname === i.to || pathname.startsWith(`${i.to}/`))
    if (item) return [group.title, item.name]
  }
  return ['CellSure', '']
}
