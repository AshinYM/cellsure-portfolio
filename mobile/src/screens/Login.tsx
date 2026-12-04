import { useState, type FormEvent, type ReactNode } from 'react'
import { useSession } from '../app/session'
import { GoogleMark } from '../components/Icon'
import mascot from '../assets/mascot.png'

/** 개발용 로그인을 보일지. 개발 서버(npm run dev)나 VITE_DEV_LOGIN=on으로 만든 시연 APK에서만 */
const showDevLogin = import.meta.env.DEV || import.meta.env.VITE_DEV_LOGIN === 'on'

function LoginHero() {
  return (
    <div className="hero">
      <img src={mascot} alt="CellSure 마스코트" />
      <h1 className="wordmark">Cell<i>Sure</i></h1>
      <p>Agent가 묻는 확인을<br />어디서든 바로 처리하세요</p>
    </div>
  )
}

function DevLoginForm({ userId, busy, onUserIdChange, onSubmit }: {
  userId: string
  busy: boolean
  onUserIdChange: (value: string) => void
  onSubmit: (event: FormEvent) => void
}) {
  return (
    <form className="stack" onSubmit={onSubmit}>
      <div className="field">
        <label htmlFor="dev-user">app_user_id (BE를 CELLSURE_DEV_USER_HEADER=true로 띄웠을 때)</label>
        <input id="dev-user" type="number" inputMode="numeric" value={userId} onChange={(e) => onUserIdChange(e.target.value)} />
      </div>
      <button type="submit" className="btn" disabled={busy || !userId.trim()}>개발용으로 들어가기</button>
    </form>
  )
}

type ServerField = 'api' | 'web'

function ServerPanel({ value, onChange, onSave, children }: {
  value: Record<ServerField, string>
  onChange: (field: ServerField, next: string) => void
  onSave: () => void
  children: ReactNode
}) {
  return (
    <details>
      <summary>서버 주소{showDevLogin ? ' · 개발용 로그인' : ''}</summary>
      <div className="stack">
        <div className="field">
          <label htmlFor="api">CellSure API</label>
          <input id="api" type="url" inputMode="url" value={value.api} onChange={(e) => onChange('api', e.target.value)} />
          <span className="hint">에뮬레이터에서 맥의 BE는 http://10.0.2.2:8080/api/v1, 실제 휴대폰은 같은 와이파이의 맥 IP입니다.</span>
        </div>
        <div className="field">
          <label htmlFor="web">CellSure 웹</label>
          <input id="web" type="url" inputMode="url" value={value.web} onChange={(e) => onChange('web', e.target.value)} />
        </div>
        <button type="button" className="btn" onClick={onSave}>주소 저장</button>
        {children}
      </div>
    </details>
  )
}

/** M-01 로그인. 웹과 같은 Google 계정. 앱 안에서가 아니라 시스템 브라우저에서 로그인한다 */
export function Login() {
  const session = useSession()
  const [userId, setUserId] = useState('')
  const [api, setApi] = useState(session.apiBase)
  const [web, setWeb] = useState(session.webBase)
  const [busy, setBusy] = useState(false)

  async function dev(event: FormEvent) {
    event.preventDefault()
    if (!userId.trim()) return
    setBusy(true)
    await session.devLogin(userId)
    setBusy(false)
  }

  return (
    <main className="login">
      <LoginHero />
      <div className="actions">
        {session.error && <p className="notice" role="alert">{session.error}</p>}
        <button type="button" className="btn primary large block" onClick={() => void session.startGoogleLogin()}>
          <GoogleMark size={18} />
          Google 계정으로 계속하기
        </button>
        <p className="fine">웹과 같은 회사 계정입니다. 역할은 관리자가 정합니다.<br />역할이 없으면 확인 건이 보이지 않아요.</p>
        <ServerPanel value={{ api, web }} onChange={(field, v) => (field === 'api' ? setApi : setWeb)(v)} onSave={() => void session.setServers(api, web)}>
          {showDevLogin && <DevLoginForm userId={userId} busy={busy} onUserIdChange={setUserId} onSubmit={(e) => void dev(e)} />}
        </ServerPanel>
      </div>
    </main>
  )
}
