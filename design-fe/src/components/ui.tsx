import { Component, createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation } from 'react-router'
import { ApiError, errorMessage } from '../api/client'
import mascot from '../assets/mascot-mark.png'
import { navItemOf } from '../app/nav'
import { Icon } from './Icon'
import type { AsyncState } from '../app/hooks'
import { workflowView } from '../domain/codes'
import { accountPolarity, deltaSentiment, formatDelta, type DeltaPolarity } from '../domain/format'

interface PageProps {
  title: string
  /** 기존 호출 호환용. 화면 설명은 머리글에 표시하지 않는다. */
  purpose?: ReactNode
  /** 지금 보고 있는 대상(회차, 원장, 버전 상태 등) */
  context?: ReactNode
  actions?: ReactNode
  /** 격자 화면은 창 높이를 꽉 채우고 격자 안에서만 스크롤한다 */
  fill?: boolean
  children: ReactNode
}

/** 공통 틀이 상단 띠에 마련한 제목 자리. 있으면 화면 아이콘·제목을 그 자리에 그린다(12/3 디자인 개편). */
export const PageTitleSlot = createContext<HTMLElement | null>(null)

// 처음 열 때는 포커스를 옮기지 않고, 화면을 옮겨 다닐 때만 제목으로 옮긴다.
let hasNavigated = false

/** 머리글은 아이콘·메뉴 이름만, 업무 맥락과 작업은 본문에 둔다. */
export function Page({ title, context, actions, fill, children }: PageProps) {
  const heading = useRef<HTMLHeadingElement>(null)
  const { pathname } = useLocation()
  const nav = navItemOf(pathname)
  const name = pathname === nav?.to ? nav.name : title
  const titleSlot = useContext(PageTitleSlot)
  useEffect(() => {
    document.title = `${name} · CellSure`
    if (hasNavigated) heading.current?.focus({ preventScroll: true })
    hasNavigated = true
  }, [name])
  const head = (
    <div className="page-head">
      {nav && <span className="page-icon"><Icon name={nav.icon} size={20} /></span>}
      <div className="page-head-body">
        <h1 ref={heading} tabIndex={-1}>{name}</h1>
      </div>
    </div>
  )
  return (
    <div className={fill ? 'main fill' : 'main'}>
      {titleSlot ? createPortal(head, titleSlot) : head}
      {(context || actions) && <div className="page-toolbar">
        {context && <p className="context">{context}</p>}
        {actions && <div className="actions">{actions}</div>}
      </div>}
      {children}
    </div>
  )
}

export function Status({ status, hasVersion = true }: { status: string | null | undefined; hasVersion?: boolean }) {
  const view = workflowView(status, hasVersion)
  return <span className="status" data-tone={view.tone}>{view.label}</span>
}

/** 재무 증감. 계정 성격(수익↑ 좋음, 비용↑ 나쁨)이나 계정명을 주면 의미색을, 미지정이면 중립색을 쓴다(C-07). */
export function Delta({ value, polarity, account }: { value: string | null | undefined; polarity?: DeltaPolarity; account?: string | null }) {
  const resolved = polarity ?? (account ? accountPolarity(account) : 'neutral')
  const sentiment = deltaSentiment(value, resolved)
  return <span className={`delta-${sentiment}`}>{formatDelta(value)}</span>
}

export function Banner({ tone = 'warn', children }: { tone?: 'warn' | 'info'; children: ReactNode }) {
  return (
    <div className={tone === 'info' ? 'banner info' : 'banner'} role={tone === 'warn' ? 'alert' : 'note'}>
      {tone === 'warn' && <span className="banner-icon"><Icon name="alert" size={16} /></span>}
      <div className="banner-body">{children}</div>
    </div>
  )
}

interface EmptyProps {
  title: string
  /** 왜 비어 있는지 한 문장으로 설명한다 */
  description?: ReactNode
  /** 다음 행동(버튼 또는 링크) */
  action?: ReactNode
  /** 패널 안 등 좁은 영역에 쓸 때 여백을 줄인다 */
  compact?: boolean
  children?: ReactNode
}

/** 빈 상태 공용 패턴(DS-07): 원인 설명과 다음 행동 CTA를 일관된 구조로 제공한다. */
export function Empty({ title, description, action, compact, children }: EmptyProps) {
  return (
    <div className={compact ? 'state compact' : 'state'}>
      <img src={mascot} alt="" width="72" height="47" />
      <h2>{title}</h2>
      {description && <p className="state-desc">{description}</p>}
      {children}
      {action && <div className="state-action">{action}</div>}
    </div>
  )
}

/** CellSure 핵심 업무 용어 설명 사전. 툴팁과 사용 안내에서 같은 정의를 쓴다. */
export const TERM_DEFINITIONS = {
  갭: '설정한 기준을 넘게 달라진 칸입니다. 연초 계획과 견주면 계획 대비 갭, 직전 승인본과 견주면 추정 변경 갭입니다.',
  소명: '조직 담당자가 기준 초과 갭 칸을 묶어 적는 변동 이유입니다. 경영기획은 원문을 보존하고 정리본을 따로 남깁니다.',
  Ping: '소명이 늦을 때 경영기획이 조직 책임 정·부에게 보내는 소명 요청 알림입니다.',
  원장: '조직 + 양식 + 경영계획 연도로 정해지는 한 묶음입니다. 회신 파일은 이 원장에 버전으로 쌓입니다.',
  계보: '한 원장에 올라온 버전들이 어떤 직전 버전과 비교 기준에서 이어졌는지 보여 주는 이력입니다.',
  '기준 버전': '가장 최근에 승인되어 전사 집계와 다음 업로드 비교의 기준이 되는 확정 버전입니다.',
  Contingency: '조직 추정과 별도로 경영기획이 관리하는 전사 조정 금액입니다. 승인 절차 없이 전사 집계에 바로 반영됩니다.',
} as const

export type TermKey = keyof typeof TERM_DEFINITIONS

interface TermTooltipProps {
  term: TermKey | (string & {})
  /** 사전 정의 대신 화면 맥락에 맞는 설명을 쓸 때 지정한다 */
  description?: string
  /** 트리거 옆에 용어 글자를 함께 표시할지 */
  showLabel?: boolean
}

/** 업무 용어 설명 툴팁. 마우스 호버·포커스·클릭으로 열고 Escape나 바깥 클릭으로 닫는다. */
/** 말풍선이 본문 영역(.main) 왼쪽이나 화면 오른쪽 밖으로 나간 만큼 되돌릴 거리(px)와, 위로 잘려 아래로 펼칠지. */
function bubblePlacement(bubble: HTMLElement): { shift: number; below: boolean } {
  const box = bubble.getBoundingClientRect()
  const main = bubble.closest('.main')?.getBoundingClientRect()
  const minLeft = (main?.left ?? 0) + BUBBLE_GUTTER
  const maxRight = window.innerWidth - BUBBLE_GUTTER
  const below = box.top < Math.max(0, main?.top ?? 0) + BUBBLE_GUTTER
  if (box.left < minLeft) return { shift: minLeft - box.left, below }
  if (box.right > maxRight) return { shift: maxRight - box.right, below }
  return { shift: 0, below }
}
const BUBBLE_GUTTER = 8

export function TermTooltip({ term, description, showLabel = false }: TermTooltipProps) {
  const [open, setOpen] = useState(false)
  const [placement, setPlacement] = useState({ shift: 0, below: false })
  const tipId = useId()
  const wrapRef = useRef<HTMLSpanElement>(null)
  const bubbleRef = useRef<HTMLSpanElement>(null)

  // 가운데 정렬한 말풍선이 사이드바 밑이나 화면 밖으로 잘리지 않게 연 직후 위치를 맞춘다(QA #13).
  useLayoutEffect(() => {
    if (!open || !bubbleRef.current) return
    setPlacement(bubblePlacement(bubbleRef.current))
    return () => setPlacement({ shift: 0, below: false })
  }, [open])
  const text = description ?? TERM_DEFINITIONS[term as TermKey] ?? ''

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  if (!text) return showLabel ? <span>{term}</span> : null

  return (
    <span
      ref={wrapRef}
      className="term-tip"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      {showLabel && <span className="term-label">{term}</span>}
      <button
        type="button"
        className="term-trigger"
        aria-label={`${term} 설명 보기`}
        aria-expanded={open}
        aria-describedby={open ? tipId : undefined}
        onClick={() => setOpen(true)}
        onFocus={() => setOpen(true)}
        onBlur={(event) => { if (!wrapRef.current?.contains(event.relatedTarget as Node | null)) setOpen(false) }}
        onKeyDown={(event) => { if (event.key === 'Escape') setOpen(false) }}
      >
        <Icon name="help" size={14} />
      </button>
      {open && (
        <span id={tipId} ref={bubbleRef} role="tooltip" className={placement.below ? 'term-bubble term-bubble-below' : 'term-bubble'} style={placement.shift ? { marginLeft: placement.shift } : undefined}>
          <b>{term}</b>
          <span>{text}</span>
        </span>
      )}
    </span>
  )
}

export interface UnderlineTabItem {
  key: string
  label: string
  active: boolean
  count?: number
  to?: string
  onClick?: () => void
}

/** 1차 하위 뷰 전환용 밑줄형 탭(C-04). 세그먼트(.seg)는 2차 필터에만 쓰고 1차 탭은 이 컴포넌트로 통일한다. */
export function UnderlineTabs({ label, items }: { label: string; items: readonly UnderlineTabItem[] }) {
  const isNav = items.every((item) => item.to != null)
  if (isNav) {
    return (
      <nav className="underline-tabs" aria-label={label}>
        {items.map((item) => (
          <Link key={item.key} to={item.to!} aria-current={item.active ? 'page' : undefined}>
            <span>{item.label}</span>
            {item.count != null && <span className="tab-count">{item.count}</span>}
          </Link>
        ))}
      </nav>
    )
  }
  return (
    <div className="underline-tabs" role="tablist" aria-label={label}>
      {items.map((item) =>
        item.to != null ? (
          <Link key={item.key} to={item.to} aria-current={item.active ? 'page' : undefined}>
            <span>{item.label}</span>
            {item.count != null && <span className="tab-count">{item.count}</span>}
          </Link>
        ) : (
          <button key={item.key} type="button" role="tab" aria-selected={item.active} onClick={item.onClick}>
            <span>{item.label}</span>
            {item.count != null && <span className="tab-count">{item.count}</span>}
          </button>
        ),
      )}
    </div>
  )
}

export type SortDirection = 'asc' | 'desc' | null

/** 표 열 정렬 헤더(C-09). aria-sort와 오름/내림차순 아이콘을 일관되게 제공한다. */
export function SortHeader({ label, direction, onToggle, align = 'left' }: { label: string; direction: SortDirection; onToggle: () => void; align?: 'left' | 'right' }) {
  const ariaSort = direction === 'asc' ? 'ascending' : direction === 'desc' ? 'descending' : 'none'
  const icon = direction === 'asc' ? 'sort-asc' : direction === 'desc' ? 'sort-desc' : 'sort'
  return (
    <th scope="col" className={align === 'right' ? 'num sort-col' : 'sort-col'} aria-sort={ariaSort}>
      <button type="button" className={align === 'right' ? 'sort-btn right' : 'sort-btn'} onClick={onToggle}>
        <span>{label}</span>
        <Icon name={icon} size={14} />
      </button>
    </th>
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
  closeDisabled?: boolean
}

/**
 * 화면 안 확인 상자. 브라우저 confirm 대신 쓴다. 포커스 가두기와 Esc는 <dialog>가 맡는다.
 * close 이벤트는 늦게 도착한다. 개발 모드(StrictMode)는 효과를 한 번 더 돌려 "닫았다가 다시 연" 뒤에 첫 닫힘 신호가 오므로, 지금 열려 있으면 무시한다.
 */
export function Dialog({ title, onClose, children, actions, className, cancelLabel = '취소', closeDisabled = false }: DialogProps) {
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
    <dialog ref={ref} className={className ? `dialog ${className}` : 'dialog'} aria-labelledby={titleId} onClose={(event) => { if (!event.currentTarget.open && !closeDisabled) onClose() }} onCancel={(event) => { if (closeDisabled) event.preventDefault(); else onClose() }}>
      <div className="dialog-head">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="dialog-close" aria-label={`${title} 닫기`} disabled={closeDisabled} onClick={onClose}>
          <Icon name="close" size={16} />
        </button>
      </div>
      {children}
      <div className="dialog-actions">
        {cancelLabel != null && <button type="button" className="btn quiet" disabled={closeDisabled} onClick={onClose}>{cancelLabel}</button>}
        {actions}
      </div>
    </dialog>
  )
}

const ToastContext = createContext<(message: string) => void>(() => {})
const TOAST_MS = 4000
const TOAST_MAX = 3

type ToastItem = { id: number; message: string }

function ToastRow({ item, onDismiss }: { item: ToastItem; onDismiss: (id: number) => void }) {
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    if (paused) return
    const timer = setTimeout(() => onDismiss(item.id), TOAST_MS)
    return () => clearTimeout(timer)
  }, [item.id, onDismiss, paused])
  return (
    <div
      className="toast"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <span className="toast-icon"><Icon name="check" size={16} /></span>
      <span className="toast-text">{item.message}</span>
      <button type="button" className="toast-close" aria-label="알림 닫기" onClick={() => onDismiss(item.id)}>
        <Icon name="close" size={14} />
      </button>
    </div>
  )
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const seq = useRef(0)
  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((item) => item.id !== id))
  }, [])
  const notify = useCallback((next: string) => {
    seq.current += 1
    const id = seq.current
    setItems((prev) => [...prev, { id, message: next }].slice(-TOAST_MAX))
  }, [])
  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div className="toast-stack" role="status" aria-live="polite" aria-atomic="false">
        {items.map((item) => <ToastRow key={item.id} item={item} onDismiss={dismiss} />)}
      </div>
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
