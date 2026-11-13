import { useId, useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router'
import { MOCK_DB_KEY } from '../api/mock/shared'
import mascotMark from '../assets/mascot-mark.png'
import { Icon } from '../components/Icon'
import { Dialog } from '../components/ui'
import { label } from '../domain/codes'
import { formatMonthLong } from '../domain/format'
import { Finder } from './Finder'
import { useTheme, type Theme } from './hooks'
import { MockUserSwitch } from './MockUser'
import { crumbOf, NAV, type NavItem } from './nav'
import { useCurrentCycle, useSession } from './session'

/** 이름은 링크의 이름으로, 한 줄 설명은 링크의 설명(낭독기)과 말풍선(마우스)으로 읽힌다. */
function NavEntry({ item }: { item: NavItem }) {
  const id = useId()
  return (
    <NavLink to={item.to} title={item.about} aria-labelledby={`${id}-name`} aria-describedby={`${id}-about`}>
      <Icon name={item.icon} />
      <span id={`${id}-name`}>{item.name}</span>
      <span className="sr-only" id={`${id}-about`}>{item.about}</span>
    </NavLink>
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

/** 오른쪽 위 계정 메뉴: 내가 누구인지와 화면 테마. 목 서버일 때는 시연 도구(사용자 전환, 초기화)도 여기에 모은다. */
function UserMenu({ mock, scope }: { mock: boolean; scope: string }) {
  const { identity } = useSession()
  const [theme, setTheme] = useTheme()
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
        <label>
          <span>화면 테마</span>
          <select value={theme} onChange={(event) => setTheme(event.target.value as Theme)}>
            <option value="system">시스템 설정</option>
            <option value="light">라이트</option>
            <option value="dark">다크</option>
          </select>
        </label>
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

/** 화면 틀: 왼쪽 내비 + 상단 바(지금 어디인지 · 어느 회차인지 · 누구인지) + 본문. */
export function Shell({ children, mock }: { children: ReactNode; mock: boolean }) {
  const { identity, isPlanning, orgName } = useSession()
  const cycle = useCurrentCycle()
  const [group, page] = crumbOf(useLocation().pathname)
  const groups = NAV.filter((navGroup) => isPlanning || !navGroup.planningOnly)
  const scope = isPlanning ? '전체 조직' : identity.memberships.filter((m) => m.organization_member_active).map((m) => orgName(m.organization_id)).join(', ')
  return (
    <div className="shell">
      <aside className="side">
        <Link className="brand" to="/" aria-label="CellSure 처음 화면">
          <img src={mascotMark} alt="" width="28" height="18" />
          <span className="wordmark">Cell<i>Sure</i></span>
        </Link>
        <nav aria-label="주 메뉴">
          {groups.map((navGroup) => (
            <div key={navGroup.title} role="group" aria-label={navGroup.title}>
              <p className="nav-title" aria-hidden="true">{navGroup.title}</p>
              {navGroup.items.map((item) => <NavEntry key={item.to} item={item} />)}
            </div>
          ))}
        </nav>
      </aside>
      <div className="body">
        <header className="topbar">
          <p className="crumb"><span>{group}</span>{page && <><i aria-hidden="true">/</i><b>{page}</b></>}</p>
          <div className="right">
            <Finder items={groups.flatMap((navGroup) => navGroup.items)} />
            {mock && <span className="chip demo">시연용 목 데이터</span>}
            {cycle && <span className="chip" title="지금 보고 있는 회차">{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</span>}
            <Link className="btn quiet" to="/welcome"><Icon name="guide" size={16} />사용 안내</Link>
            <UserMenu mock={mock} scope={scope} />
          </div>
        </header>
        {children}
      </div>
    </div>
  )
}
