import { AppShell } from '@astryxdesign/core/AppShell'
import { InternationalizationProvider } from '@astryxdesign/core/i18n'
import { LinkProvider } from '@astryxdesign/core/Link'
import koKR from '@astryxdesign/core/locales/ko-KR.generated.js'
import { SideNav, SideNavHeading, SideNavItem, SideNavSection } from '@astryxdesign/core/SideNav'
import { Theme as AstryxTheme } from '@astryxdesign/core/theme'
import { TopNav } from '@astryxdesign/core/TopNav'
import { neutralTheme } from '@astryxdesign/theme-neutral/built'
import { useId, useState, type ComponentProps, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { MOCK_DB_KEY } from '../api/mock/shared'
import mascotMark from '../assets/mascot-mark.png'
import { Icon, ICON_COMPONENTS, type IconName } from '../components/Icon'
import { Dialog } from '../components/ui'
import { label } from '../domain/codes'
import { formatMonthLong } from '../domain/format'
import { Finder } from './Finder'
import { useTheme, type Theme } from './hooks'
import { MockUserSwitch } from './MockUser'
import { crumbOf, NAV, type NavGroup } from './nav'
import { useCurrentCycle, useSession } from './session'

/** Astryx 링크(내비 항목 등)를 라우터 링크로 그려 화면을 새로 불러오지 않고 옮긴다. */
function RouterLink({ href, ...rest }: Omit<ComponentProps<typeof Link>, 'to'> & { href: string }) {
  return <Link to={href} {...rest} />
}

/** 지금 주소가 이 항목의 화면(또는 그 하위 화면)인지. */
const isCurrent = (pathname: string, to: string) => pathname === to || pathname.startsWith(`${to}/`)

/** 왼쪽 내비. 한 줄 설명은 낭독기에 링크 설명으로 읽히고, 눈으로는 화면 찾기(⌘K)에서 보인다. */
function Navigation({ groups, pathname }: { groups: NavGroup[]; pathname: string }) {
  const id = useId()
  const items = groups.flatMap((navGroup) => navGroup.items)
  const aboutId = (to: string) => `${id}-${items.findIndex((item) => item.to === to)}`
  return (
    <>
      <SideNav
        aria-label="주 메뉴"
        header={<SideNavHeading heading="CellSure" headingHref="/" icon={<img src={mascotMark} alt="" width="28" height="18" />} />}
      >
        {groups.map((navGroup) => (
          <SideNavSection key={navGroup.title} title={navGroup.title}>
            {navGroup.items.map((item) => (
              <SideNavItem
                key={item.to}
                label={item.name}
                href={item.to}
                icon={ICON_COMPONENTS[item.icon]}
                isSelected={isCurrent(pathname, item.to)}
                aria-describedby={aboutId(item.to)}
              />
            ))}
          </SideNavSection>
        ))}
      </SideNav>
      {/* 숨긴 글도 aria-describedby로 가리키면 설명으로 읽힌다. */}
      <div hidden>
        {items.map((item) => <span key={item.to} id={aboutId(item.to)}>{item.about}</span>)}
      </div>
    </>
  )
}

/** 목 DB를 시드로 되돌린다. 이 탭에서 올린 버전·소명·판단이 모두 사라지므로 확인을 받는다. */
function ResetDialog({ onClose }: { onClose: () => void }) {
  const reset = () => {
    sessionStorage.removeItem(MOCK_DB_KEY)
    window.location.assign('/')
  }
  return (
    <Dialog title="목 데이터를 처음 상태로 되돌립니다" onClose={onClose} actions={<button type="button" className="btn danger" onClick={reset}>초기화</button>}>
      <p>이 탭에서 올린 버전, 쓴 소명, 승인·반려 기록이 모두 사라지고 합성 시드로 돌아갑니다.</p>
    </Dialog>
  )
}

const THEMES: Array<[code: Theme, text: string, icon: IconName]> = [['system', '시스템 설정', 'monitor'], ['light', '라이트', 'sun'], ['dark', '다크', 'moon']]

/** 화면 테마. 메뉴 안에 숨기지 않고 상단 바에 늘 보이게 둔다. */
function ThemeSwitch({ theme, setTheme }: { theme: Theme; setTheme: (theme: Theme) => void }) {
  return (
    <div className="seg theme-switch" role="group" aria-label="화면 테마">
      {THEMES.map(([code, text, icon]) => (
        <button key={code} type="button" aria-pressed={theme === code} aria-label={text} title={text} onClick={() => setTheme(code)}><Icon name={icon} size={15} /></button>
      ))}
    </div>
  )
}

/** 오른쪽 위 계정 메뉴: 내가 누구인지. 목 서버일 때는 시연 도구(사용자 전환, 초기화)도 여기에 모은다. */
function UserMenu({ mock, scope }: { mock: boolean; scope: string }) {
  const { identity } = useSession()
  const [isResetting, setIsResetting] = useState(false)
  const id = useId()
  const name = identity.user.app_user_display_name
  return (
    <>
      <button type="button" className="userbtn" popoverTarget={id} aria-label={`${name} 계정 메뉴`}>
        <span className="avatar" aria-hidden="true">{name.slice(0, 1)}</span>
        <span className="who"><b>{name}</b><span>{label(identity.user.app_user_role)} · {scope}</span></span>
      </button>
      <div id={id} popover="auto" className="menu">
        <p className="menu-who"><b>{name}</b>{label(identity.user.app_user_role)} · {scope}</p>
        {mock && (
          <div className="demo-tools">
            <p>시연용 목 데이터입니다. 실제 서버가 아니며, 이 탭을 닫으면 사라집니다.</p>
            <MockUserSwitch current={identity.user.app_user_id} />
            <button type="button" className="btn" onClick={() => setIsResetting(true)}>목 데이터 초기화</button>
          </div>
        )}
      </div>
      {/* 확인 상자는 메뉴 밖에 둔다. 메뉴 안에 두면 메뉴가 닫힐 때 함께 가려진다. */}
      {isResetting && <ResetDialog onClose={() => setIsResetting(false)} />}
    </>
  )
}

/** 화면 틀: 왼쪽 내비 + 상단 바(지금 어디인지 · 어느 회차인지 · 누구인지) + 본문. Astryx AppShell이 본문 랜드마크(main)와 본문 바로가기를 만든다. */
export function Shell({ children, mock }: { children: ReactNode; mock: boolean }) {
  const { identity, isPlanning, orgName } = useSession()
  const cycle = useCurrentCycle()
  const [theme, setTheme] = useTheme()
  const { pathname } = useLocation()
  const groups = NAV.filter((navGroup) => isPlanning || !navGroup.planningOnly)
  // 볼 수 없는 화면(경영기획 전용)에서는 경로에 그 화면 이름을 적지 않는다.
  const isHidden = NAV.some((navGroup) => !groups.includes(navGroup) && navGroup.items.some((item) => isCurrent(pathname, item.to)))
  const [group, page] = isHidden ? ['CellSure', ''] : crumbOf(pathname)
  const scope = isPlanning ? '전체 조직' : identity.memberships.filter((m) => m.organization_member_active).map((m) => orgName(m.organization_id)).join(', ')
  const topNav = (
    <TopNav
      label="상단 바"
      startContent={<p className="crumb"><span>{group}</span>{page && <><i aria-hidden="true">/</i><b>{page}</b></>}</p>}
      endContent={
        <div className="bar-end">
          <Finder items={groups.flatMap((navGroup) => navGroup.items)} />
          {mock && <span className="chip demo">시연용 목 데이터</span>}
          {cycle && <span className="chip" title="지금 보고 있는 회차">{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</span>}
          <Link className="btn quiet" to="/welcome"><Icon name="guide" size={16} />사용 안내</Link>
          <ThemeSwitch theme={theme} setTheme={setTheme} />
          <UserMenu mock={mock} scope={scope} />
        </div>
      }
    />
  )
  return (
    <InternationalizationProvider locale="ko-KR" messages={{ 'ko-KR': koKR }}>
      <LinkProvider component={RouterLink}>
        <AstryxTheme theme={neutralTheme} mode={theme}>
          <AppShell topNav={topNav} sideNav={<Navigation groups={groups} pathname={pathname} />}>
            {children}
          </AppShell>
        </AstryxTheme>
      </LinkProvider>
    </InternationalizationProvider>
  )
}
