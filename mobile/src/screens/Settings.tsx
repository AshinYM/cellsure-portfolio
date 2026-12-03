import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { pushAvailable } from '../app/native'
import { usePush } from '../app/push'
import { useSession } from '../app/session'
import { loadTheme, saveTheme, type Theme } from '../app/theme'
import { TabBar } from './Inbox'

const ROLE: Record<string, string> = { PLANNER: '경영기획', ORG_MEMBER: '부서 담당자', UNASSIGNED: '역할 지정 대기' }

/** M-07 설정 */
export function Settings() {
  const session = useSession()
  const navigate = useNavigate()
  const push = usePush()
  const [theme, setTheme] = useState<Theme>('system')
  const [api, setApi] = useState(session.apiBase)
  const [web, setWeb] = useState(session.webBase)
  const [saved, setSaved] = useState(false)
  useEffect(() => void loadTheme().then(setTheme), [])
  const user = session.me?.user

  return (
    <div className="screen plain">
      <header className="topbar home" style={{ background: 'var(--bg)' }}><h1 style={{ fontSize: 'var(--fs-6)', fontWeight: 700 }}>설정</h1></header>
      <div className="content" style={{ paddingBottom: 24 }}>
        <div className="group-label">계정</div>
        <div className="group">
          <div className="item" style={{ minHeight: 68 }}>
            <span className="profile-avatar" aria-hidden="true">{user?.app_user_display_name.slice(0, 1) ?? '?'}</span>
            <div className="grow" style={{ display: 'grid', lineHeight: 1.3 }}>
              <b>{user?.app_user_display_name ?? '—'}</b>
              <span className="muted" style={{ fontSize: 'var(--fs-1)' }}>{ROLE[user?.app_user_role ?? ''] ?? user?.app_user_role} · {user?.app_user_email}</span>
            </div>
          </div>
        </div>

        <div className="group-label">알림</div>
        <div className="group">
          <div className="item">
            <label htmlFor="push" className="grow">새 확인 건 푸시</label>
            <input id="push" className="switch" type="checkbox" checked={push.enabled} disabled={!pushAvailable()}
              onChange={(e) => void push.setEnabled(e.target.checked)} />
          </div>
        </div>
        <p className="help">
          {pushAvailable()
            ? push.error ?? '끄면 이 기기 등록을 지웁니다. 웹의 Ping 수신 설정과는 따로입니다.'
            : '이 빌드는 푸시가 꺼져 있어요(Firebase 설정 없음). 앱을 열어 두면 20초마다 새 확인 건을 확인합니다.'}
        </p>

        <div className="group-label">화면</div>
        <div className="group">
          <div className="item">
            <label htmlFor="theme" className="grow">테마</label>
            <select id="theme" value={theme} onChange={(e) => { const t = e.target.value as Theme; setTheme(t); void saveTheme(t) }}>
              <option value="system">시스템</option>
              <option value="light">라이트</option>
              <option value="dark">다크</option>
            </select>
          </div>
        </div>

        <div className="group-label">서버</div>
        <div className="group">
          <div className="item stack">
            <div className="field"><label htmlFor="s-api">CellSure API</label>
              <input id="s-api" type="url" value={api} onChange={(e) => { setApi(e.target.value); setSaved(false) }} /></div>
            <div className="field"><label htmlFor="s-web">CellSure 웹</label>
              <input id="s-web" type="url" value={web} onChange={(e) => { setWeb(e.target.value); setSaved(false) }} /></div>
            <button type="button" className="btn" onClick={() => void session.setServers(api, web).then(() => setSaved(true))}>
              {saved ? '저장했어요' : '주소 저장'}
            </button>
          </div>
        </div>

        <div className="group-label">기타</div>
        <div className="group">
          <div className="item muted"><span className="grow">앱 버전</span><span style={{ fontSize: 'var(--fs-2)' }}>0.1.0 (시연)</span></div>
          <button type="button" className="item" style={{ width: '100%', border: 0, background: 'none', color: 'var(--gap-ink)', fontWeight: 600, textAlign: 'left', cursor: 'pointer' }}
            onClick={() => void session.logout().then(() => navigate('/threads', { replace: true }))}>로그아웃</button>
        </div>
      </div>
      <TabBar />
    </div>
  )
}
