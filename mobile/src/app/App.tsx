import { useEffect, type ReactNode } from 'react'
import { HashRouter, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router'
import { Inbox } from '../screens/Inbox'
import { Login } from '../screens/Login'
import { Settings } from '../screens/Settings'
import { Thread } from '../screens/Thread'
import { useWide } from './hooks'
import { onBack } from './native'
import { PushProvider } from './push'
import { SessionProvider, useSession } from './session'
import { loadTheme } from './theme'

// 화면: /threads(M-02) · /threads/:kind/:id(M-03) · /settings(M-07). 로그인 전에는 M-01.
// 넓은 화면(태블릿 가로, 840px 이상)은 목록과 대화방을 나란히 둔다(T-01).

export function App({ initial }: { initial?: Parameters<typeof SessionProvider>[0]['initial'] }) {
  useEffect(() => void loadTheme(), [])
  return (
    <HashRouter>
      <SessionProvider initial={initial}>
        <Gate />
      </SessionProvider>
    </HashRouter>
  )
}

function Gate() {
  const session = useSession()
  if (session.status === 'loading') return <div className="empty" style={{ height: '100%', alignContent: 'center' }}>CellSure</div>
  if (session.status === 'signed-out') return <Login />
  return (
    <PushProvider>
      <BackButton />
      <Routes>
        <Route path="/threads" element={<Threads />} />
        <Route path="/threads/:kind/:id" element={<Threads />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/threads" replace />} />
      </Routes>
    </PushProvider>
  )
}

/** Android 뒤로: 대화방이면 목록으로, 목록·설정이면 앱을 닫는다 */
function BackButton() {
  const location = useLocation()
  const navigate = useNavigate()
  useEffect(() => onBack(() => {
    if (location.pathname.startsWith('/threads/')) {
      navigate('/threads')
      return true
    }
    if (location.pathname === '/settings') {
      navigate('/threads')
      return true
    }
    return false
  }), [location.pathname, navigate])
  return null
}

function Threads() {
  const wide = useWide()
  const params = useParams()
  const kind: 'version' | 'cycle' | null = params.kind === 'version' || params.kind === 'cycle' ? params.kind : null
  const id = params.id && /^\d+$/.test(params.id) ? params.id : null
  const open = kind && id ? { kind, id } : null
  const activePath = open ? `/threads/${open.kind}/${open.id}` : undefined

  if (!wide) return open ? <Thread key={activePath} kind={open.kind} id={open.id} /> : <Inbox />
  return (
    <Split list={<Inbox activePath={activePath} />}>
      {open
        ? <Thread key={activePath} kind={open.kind} id={open.id} wide />
        : <div className="placeholder-pane">왼쪽에서 대화방을 고르세요.<br />확인할 게 있는 방이 위에 있어요.</div>}
    </Split>
  )
}

function Split({ list, children }: { list: ReactNode; children: ReactNode }) {
  return (
    <div className="split">
      <aside className="list-pane">{list}</aside>
      <main className="detail-pane">{children}</main>
    </div>
  )
}
