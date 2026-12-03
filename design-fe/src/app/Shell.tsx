import { AppShell } from '@astryxdesign/core/AppShell'
import { InternationalizationProvider } from '@astryxdesign/core/i18n'
import { LinkProvider } from '@astryxdesign/core/Link'
import koKR from '@astryxdesign/core/locales/ko-KR.generated.js'
import { SideNav, SideNavHeading, SideNavItem, SideNavSection } from '@astryxdesign/core/SideNav'
import { Theme as AstryxTheme } from '@astryxdesign/core/theme'
import { TopNav } from '@astryxdesign/core/TopNav'
import { neutralTheme } from '@astryxdesign/theme-neutral/built'
import { useEffect, useId, useState, type ComponentProps, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { api } from '../api/endpoints'
import { INBOX_UPDATED_EVENT } from '../api/inbox'
import mascotMark from '../assets/mascot-mark.png'
import { Icon, ICON_COMPONENTS, type IconName } from '../components/Icon'
import { PageTitleSlot } from '../components/ui'
import { label } from '../domain/codes'
import { useTheme, type Theme } from './hooks'
import { InboxPrompt } from './InboxPrompt'
import { NAV, type NavGroup } from './nav'
import { hasOnboarded, ONBOARDED_KEY, Welcome } from '../screens/Welcome'
import { LogoutButton, useSession } from './session'

/** Astryx 링크(내비 항목 등)를 라우터 링크로 그려 화면을 새로 불러오지 않고 옮긴다. */
function RouterLink({ href, ...rest }: Omit<ComponentProps<typeof Link>, 'to'> & { href: string }) {
  return <Link to={href} {...rest} />
}

/** 지금 주소가 이 항목의 화면(또는 그 하위 화면)인지. */
const isCurrent = (pathname: string, to: string) => pathname === to || pathname.startsWith(`${to}/`)

function useUnreadInboxCount(pathname: string): number {
  const [count, setCount] = useState(0)
  useEffect(() => {
    let latest = 0
    const refresh = () => {
      const request = ++latest
      api.inbox({ unreadOnly: true }).then(
        (items) => { if (request === latest) setCount(items.length) },
        () => { if (request === latest) console.warn('안 읽은 알림 수를 조회하지 못했습니다.') },
      )
    }
    refresh()
    window.addEventListener(INBOX_UPDATED_EVENT, refresh)
    return () => {
      latest += 1
      window.removeEventListener(INBOX_UPDATED_EVENT, refresh)
    }
  }, [pathname])
  return count
}

/** 왼쪽 내비. 한 줄 설명은 낭독기에 링크 설명으로 읽힌다. */
function Navigation({ groups, pathname, unreadCount, footer }: { groups: NavGroup[]; pathname: string; unreadCount: number; footer: ReactNode }) {
  const id = useId()
  const items = groups.flatMap((navGroup) => navGroup.items)
  const aboutId = (to: string) => `${id}-${items.findIndex((item) => item.to === to)}`
  return (
    <>
      <SideNav
        aria-label="주 메뉴"
        header={<SideNavHeading className="shell-wordmark" heading="CellSure" headingHref="/" icon={<img src={mascotMark} alt="" width="28" height="18" />} />}
        footer={footer}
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
                endContent={
                  item.to === '/inbox' && unreadCount > 0
                    ? <span className="nav-badge" aria-label={`안 읽은 알림 ${unreadCount}건`}>{unreadCount > 99 ? '99+' : unreadCount}</span>
                    : undefined
                }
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

/** 상단 띠의 관리 메뉴(설정·사용자 관리). 사이드바에는 두지 않는다. */
function BandMenu({ items, pathname }: { items: NavGroup['items']; pathname: string }) {
  if (items.length === 0) return null
  return (
    <nav className="band-menu" aria-label="관리 메뉴">
      {items.map((item) => (
        <Link key={item.to} to={item.to} className="band-link" aria-current={isCurrent(pathname, item.to) ? 'page' : undefined}>
          <Icon name={item.icon} size={15} />{item.name}
        </Link>
      ))}
    </nav>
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

/** 오른쪽 위 계정 메뉴: 내가 누구인지. */
function UserMenu({ scope }: { scope: string }) {
  const { identity, reload } = useSession()
  const id = useId()
  const name = identity.user.app_user_display_name
  return (
    <>
      <button type="button" className="userbtn" popoverTarget={id} aria-labelledby={`${id}-account`}>
        <span className="avatar" aria-hidden="true">{name.slice(0, 1)}</span>
        <span className="who" id={`${id}-account`}><b>{name}</b><span>{label(identity.user.app_user_role)} · {scope}</span></span>
      </button>
      <div id={id} popover="auto" className="menu account-menu">
        <p className="menu-who"><b>{name}</b>{label(identity.user.app_user_role)} · {scope}</p>
        <LogoutButton onDone={reload} className="btn quiet" />
      </div>
    </>
  )
}

/** 화면 틀: 왼쪽 내비 + 상단 바 + 본문. Astryx AppShell이 본문 랜드마크(main)와 본문 바로가기를 만든다. */
export function Shell({ children }: { children: ReactNode }) {
  const { identity, isPlanning, orgName } = useSession()
  const [theme, setTheme] = useTheme()
  const { pathname } = useLocation()
  const unreadCount = useUnreadInboxCount(pathname)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  useEffect(() => setMobileNavOpen(false), [pathname])
  const visible = NAV.filter((navGroup) => isPlanning || !navGroup.planningOnly)
  const groups = visible.filter((navGroup) => !navGroup.band)
  const bandItems = visible.filter((navGroup) => navGroup.band).flatMap((navGroup) => navGroup.items)
  const navigate = useNavigate()
  const [showGuide, setShowGuide] = useState(() => !hasOnboarded())
  function closeGuide() {
    setShowGuide(false)
    try {
      localStorage.setItem(ONBOARDED_KEY, '1')
    } catch {
      // 브라우저가 저장을 차단해도 현재 안내는 닫힌다.
    }
    if (pathname === '/welcome') navigate('/home', { replace: true })
  }
  const scope = isPlanning ? '전체 조직' : identity.memberships.filter((m) => m.organization_member_active).map((m) => orgName(m.organization_id)).join(', ')
  const [titleSlot, setTitleSlot] = useState<HTMLElement | null>(null)
  const topNav = (
    <TopNav
      label="상단 바"
      endContent={
        <div className="bar-end">
          {/* 제목 자리는 좁은 화면에서도 띠에 남는 오른쪽 영역 맨 앞에 두고 왼쪽 끝으로 민다 */}
          <div className="band-title" ref={setTitleSlot} />
          <BandMenu items={bandItems} pathname={pathname} />
          <button type="button" className="btn quiet guide-trigger" onClick={(event) => { event.currentTarget.focus(); setShowGuide(true) }}><Icon name="guide" size={16} />사용 안내</button>
          <ThemeSwitch theme={theme} setTheme={setTheme} />
        </div>
      }
    />
  )
  return (
    <InternationalizationProvider locale="ko-KR" messages={{ 'ko-KR': koKR }}>
      <LinkProvider component={RouterLink}>
        <AstryxTheme theme={neutralTheme} mode={theme}>
          <AppShell topNav={topNav} mobileNav={{ breakpoint: 'lg', isOpen: mobileNavOpen, onOpenChange: setMobileNavOpen }} sideNav={<Navigation groups={groups} pathname={pathname} unreadCount={unreadCount} footer={<UserMenu scope={scope} />} />}>
            <PageTitleSlot.Provider value={titleSlot}>{children}</PageTitleSlot.Provider>
            {(showGuide || pathname === '/welcome') && <Welcome onClose={closeGuide} />}
            {!showGuide && pathname === '/home' && <InboxPrompt />}
          </AppShell>
        </AstryxTheme>
      </LinkProvider>
    </InternationalizationProvider>
  )
}
