import { Component, createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { ApiError, errorMessage } from '../api/client'
import mascot from '../assets/mascot-mark.png'
import { navItemOf } from '../app/nav'
import { Icon } from './Icon'
import type { AsyncState } from '../app/hooks'
import { workflowView } from '../domain/codes'
import { deltaTone, formatDelta } from '../domain/format'

interface PageProps {
  title: string
  /** 화면 목적을 설명할 필요가 있을 때 한 문장으로 적는다 */
  purpose?: ReactNode
  /** 지금 보고 있는 대상(회차, 원장, 버전 상태 등) */
  context?: ReactNode
  actions?: ReactNode
  /** 격자 화면은 창 높이를 꽉 채우고 격자 안에서만 스크롤한다 */
  fill?: boolean
  children: ReactNode
}

// 처음 열 때는 포커스를 옮기지 않고, 화면을 옮겨 다닐 때만 제목으로 옮긴다.
let hasNavigated = false

/** 화면 틀. 머리글은 제목 → 목적 → 맥락 순으로 크기와 색이 내려간다(어느 묶음의 화면인지는 상단 바가 보인다). 화면이 바뀌면 제목으로 포커스를 옮겨 낭독기가 새 화면을 읽게 한다. */
export function Page({ title, purpose, context, actions, fill, children }: PageProps) {
  const heading = useRef<HTMLHeadingElement>(null)
  const icon = navItemOf(useLocation().pathname)?.icon
  useEffect(() => {
    document.title = `${title} · CellSure`
    if (hasNavigated) heading.current?.focus({ preventScroll: true })
    hasNavigated = true
  }, [title])
  return (
    <div className={fill ? 'main fill' : 'main'}>
      <div className="page-head">
        {icon && <span className="page-icon"><Icon name={icon} size={20} /></span>}
        <div>
          <h1 ref={heading} tabIndex={-1}>{title}</h1>
          {purpose && <p className="purpose">{purpose}</p>}
          {context && <p className="context">{context}</p>}
        </div>
        {actions && <div className="actions">{actions}</div>}
      </div>
      {children}
    </div>
  )
}

export function Status({ status, hasVersion = true }: { status: string | null | undefined; hasVersion?: boolean }) {
  const view = workflowView(status, hasVersion)
  return <span className="status" data-tone={view.tone}>{view.label}</span>
}

export function Delta({ value }: { value: string | null | undefined }) {
  return <span className={`delta-${deltaTone(value)}`}>{formatDelta(value)}</span>
}

export function Banner({ tone = 'warn', children }: { tone?: 'warn' | 'info'; children: ReactNode }) {
  return <div className={tone === 'info' ? 'banner info' : 'banner'} role={tone === 'warn' ? 'alert' : 'note'}>{children}</div>
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state">
      <img src={mascot} alt="" width="72" height="47" />
      <h2>{title}</h2>
      {children}
    </div>
  )
}

/** 마스코트의 한마디. 지금 상황을 한두 문장으로 말하고 다음 행동으로 잇는다. 숫자를 읽는 표 안이 아니라 안내가 필요한 자리(업무 홈, 처리 중, 빈 목록)에만 쓴다. */
export function Guide({ label, children, actions }: { label: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="guide" role="status" aria-label={label}>
      <img src={mascot} alt="" width="72" height="47" />
      <div className="guide-say">{children}</div>
      {actions && <div className="row-actions">{actions}</div>}
    </div>
  )
}

export function Skeleton() {
  return <div className="skeleton" role="status" aria-label="불러오는 중"><i /><i /><i /><i /></div>
}

/** 불러오기·오류·권한 없음을 한곳에서 처리한다. 실패를 빈 화면이나 정상 결과처럼 보이지 않게 한다. */
export function Async<T>({ state, children }: { state: AsyncState<T>; children: (data: T) => ReactNode }) {
  if (state.data !== undefined) {
    return (
      <>
        {state.error != null && <Banner><span><b>최신 내용을 불러오지 못했습니다.</b> 아래는 이전에 불러온 내용입니다. {errorMessage(state.error)}</span><button type="button" className="btn" onClick={state.reload}>다시 시도</button></Banner>}
        {children(state.data)}
      </>
    )
  }
  if (state.loading) return <Skeleton />
  const status = state.error instanceof ApiError ? state.error.status : 0
  if (status === 401) {
    return (
      <div className="state" role="alert">
        <h2>로그인이 풀렸습니다</h2>
        <p>다시 로그인하면 보던 화면으로 돌아옵니다.</p>
        <a className="btn primary" href="/api/v1/auth/google">다시 로그인</a>
      </div>
    )
  }
  const forbidden = status === 403
  return (
    <div className="state" role="alert">
      <h2>{forbidden ? '볼 수 없는 자료입니다' : '불러오지 못했습니다'}</h2>
      <p>{errorMessage(state.error)}</p>
      {forbidden ? <Link className="btn" to="/">업무 홈으로</Link> : <button type="button" className="btn" onClick={state.reload}>다시 시도</button>}
    </div>
  )
}

/**
 * 화면을 그리다 난 예외를 그 화면 안에 가둔다. 내비는 살아 있어 다른 화면으로 갈 수 있다. 오류 경계는 클래스로만 만들 수 있다.
 * resetKey(주소)가 바뀌면 오류 상태만 푼다. key로 통째로 다시 만들면 탭을 오갈 때 화면 상태가 사라진다.
 */
export class ErrorBoundary extends Component<{ resetKey: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  componentDidUpdate(previous: { resetKey: string }): void {
    if (this.state.failed && previous.resetKey !== this.props.resetKey) this.setState({ failed: false })
  }

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true }
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children
    return (
      <div className="main">
        <div className="state" role="alert">
          <h2>화면을 그리지 못했습니다</h2>
          <p>받은 자료가 화면이 기대한 형태와 다릅니다. 새로 고쳐도 같으면 담당자에게 알려 주세요.</p>
          <button type="button" className="btn" onClick={() => window.location.reload()}>새로 고침</button>
        </div>
      </div>
    )
  }
}

interface FieldProps {
  label: string
  hint?: ReactNode
  error?: string | null
  children: (props: { id: string; 'aria-describedby'?: string; 'aria-invalid'?: boolean }) => ReactNode
}

/** 라벨·도움말·오류를 입력과 연결한다. */
export function Field({ label, hint, error, children }: FieldProps) {
  const id = useId()
  const describedBy = [hint ? `${id}-hint` : '', error ? `${id}-error` : ''].filter(Boolean).join(' ') || undefined
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, 'aria-describedby': describedBy, 'aria-invalid': error ? true : undefined })}
      {hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}
      {error && <span className="error" id={`${id}-error`} role="alert">{error}</span>}
    </div>
  )
}

interface DialogProps {
  title: string
  onClose: () => void
  children: ReactNode
  actions?: ReactNode
  className?: string
  cancelLabel?: string | null
}

/**
 * 화면 안 확인 상자. 브라우저 confirm 대신 쓴다. 포커스 가두기와 Esc는 <dialog>가 맡는다.
 * close 이벤트는 늦게 도착한다. 개발 모드(StrictMode)는 효과를 한 번 더 돌려 "닫았다가 다시 연" 뒤에 첫 닫힘 신호가 오므로, 지금 열려 있으면 무시한다.
 */
export function Dialog({ title, onClose, children, actions, className, cancelLabel = '취소' }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const element = ref.current
    if (!element || element.open) return
    // 닫히면 상자를 연 단추로 포커스를 돌려준다. 브라우저가 해 주지 않는 경로(취소 단추로 닫기)가 있어 직접 한다.
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    if (typeof element.showModal === 'function') element.showModal()
    else element.setAttribute('open', '')
    if (opener?.matches('button, a[href]')) {
      const anchor = opener.getBoundingClientRect()
      const panel = element.getBoundingClientRect()
      if (panel.width && panel.height) {
        const x = Math.min(panel.width, Math.max(0, anchor.left + anchor.width / 2 - panel.left))
        const y = Math.min(panel.height, Math.max(0, anchor.top + anchor.height / 2 - panel.top))
        element.style.transformOrigin = `${x}px ${y}px`
      }
    }
    return () => {
      if (element.open && typeof element.close === 'function') element.close()
      if (opener?.isConnected) opener.focus()
    }
  }, [])
  return (
    <dialog ref={ref} className={className ? `dialog ${className}` : "dialog"} aria-labelledby={titleId} onClose={(event) => { if (!event.currentTarget.open) onClose() }} onCancel={onClose}>
      <h2 id={titleId}>{title}</h2>
      {children}
      <div className="dialog-actions">
        {cancelLabel != null && <button type="button" className="btn quiet" onClick={onClose}>{cancelLabel}</button>}
        {actions}
      </div>
    </dialog>
  )
}

const ToastContext = createContext<(message: string) => void>(() => {})
const TOAST_MS = 4000

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<string | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const notify = useCallback((next: string) => {
    clearTimeout(timer.current)
    setMessage(next)
    timer.current = setTimeout(() => setMessage(null), TOAST_MS)
  }, [])
  useEffect(() => () => clearTimeout(timer.current), [])
  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div role="status" aria-live="polite" aria-atomic="true">{message && <div className="toast" key={message}><span className="toast-icon"><Icon name="check" size={16} /></span><span>{message}</span></div>}</div>
    </ToastContext.Provider>
  )
}

export function useToast(): (message: string) => void {
  return useContext(ToastContext)
}

/** 저장·판단 같은 한 번의 요청. 진행 중 중복 실행을 막고 실패 메시지를 돌려준다. */
export function useAction(): { busy: boolean; error: string | null; run: (action: () => Promise<void>) => Promise<void>; clear: () => void } {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const run = useCallback(async (action: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }, [])
  const clear = useCallback(() => setError(null), [])
  return { busy, error, run, clear }
}
