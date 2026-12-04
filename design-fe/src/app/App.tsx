import { lazy, Suspense, useEffect, type ReactNode } from 'react'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { ErrorBoundary, Skeleton, ToastProvider } from '../components/ui'
import { Home } from '../screens/Home'
import { SessionProvider, useSession } from './session'
import { Shell } from './Shell'

const Aggregates = lazy(() => import('../screens/Aggregates').then((m) => ({ default: m.Aggregates })))
const AgentWorkspace = lazy(() => import('../screens/AgentWorkspace').then((m) => ({ default: m.AgentWorkspace })))
const Baseline = lazy(() => import('../screens/Baseline').then((m) => ({ default: m.Baseline })))
const Compare = lazy(() => import('../screens/Compare').then((m) => ({ default: m.Compare })))
const GapAnalysis = lazy(() => import('../screens/GapAnalysis').then((m) => ({ default: m.GapAnalysis })))
const Insights = lazy(() => import('../screens/Insights').then((m) => ({ default: m.Insights })))
const InboxRedirect = lazy(() => import('../screens/Inbox').then((m) => ({ default: m.InboxRedirect })))
const Ledgers = lazy(() => import('../screens/Ledgers').then((m) => ({ default: m.Ledgers })))
const Scenarios = lazy(() => import('../screens/Scenarios').then((m) => ({ default: m.Scenarios })))
const Settings = lazy(() => import('../screens/Settings').then((m) => ({ default: m.Settings })))
const Submissions = lazy(() => import('../screens/Submissions').then((m) => ({ default: m.Submissions })))
const Upload = lazy(() => import('../screens/Upload').then((m) => ({ default: m.Upload })))
const Users = lazy(() => import('../screens/Users').then((m) => ({ default: m.Users })))
const Validation = lazy(() => import('../screens/Validation').then((m) => ({ default: m.Validation })))
const VersionWorkspace = lazy(() => import('../screens/version/VersionWorkspace').then((m) => ({ default: m.VersionWorkspace })))

function Notice({ title, children }: { title: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · CellSure`
  }, [title])
  return (
    <div className="main">
      <div className="state" role="alert">
        <h1>{title}</h1>
        <p>{children}</p>
        <Link className="btn" to="/">업무 홈으로</Link>
      </div>
    </div>
  )
}

/** 경영기획 전용 화면. 메뉴를 숨기는 것과 별개로 주소를 직접 쳐도 막는다(서버도 403을 준다). */
function PlanningOnly({ children }: { children: ReactNode }) {
  return useSession().isPlanning ? <>{children}</> : <Notice title="볼 수 없는 화면입니다">이 화면은 경영기획 담당자만 볼 수 있습니다.</Notice>
}

export function AppRoutes() {
  // 주소가 바뀌면 오류 상태를 풀어, 한 화면의 오류가 다른 화면까지 막지 않게 한다.
  const { pathname } = useLocation()
  return (
    <ErrorBoundary resetKey={pathname}>
    <Suspense fallback={<div className="main"><Skeleton /></div>}>
    <Routes>
      <Route path="/" element={<Navigate to="/home" replace />} />
      <Route path="/home" element={<Home />} />
      <Route path="/welcome" element={<Home />} />
      <Route path="/submissions" element={<Submissions />} />
      <Route path="/upload" element={<Upload />} />
      <Route path="/ledgers/:ledgerId/compare" element={<Compare />} />
      <Route path="/ledgers/:ledgerId?" element={<Ledgers />} />
      <Route path="/baseline" element={<Baseline />} />
      <Route path="/versions/:versionId/:tab?" element={<VersionWorkspace />} />
      <Route path="/validation" element={<PlanningOnly><Validation /></PlanningOnly>} />
      <Route path="/gap-analysis" element={<PlanningOnly><GapAnalysis /></PlanningOnly>} />
      <Route path="/insights" element={<PlanningOnly><Insights /></PlanningOnly>} />
      <Route path="/aggregates" element={<PlanningOnly><Aggregates /></PlanningOnly>} />
      <Route path="/scenarios" element={<PlanningOnly><Scenarios /></PlanningOnly>} />
      <Route path="/settings" element={<PlanningOnly><Settings /></PlanningOnly>} />
      <Route path="/users" element={<PlanningOnly><Users /></PlanningOnly>} />
      <Route path="/agent" element={<AgentWorkspace />} />
      <Route path="/inbox" element={<InboxRedirect />} />
      <Route path="*" element={<Notice title="없는 화면입니다">주소를 다시 확인하세요.</Notice>} />
    </Routes>
    </Suspense>
    </ErrorBoundary>
  )
}

export function App() {
  return (
    <BrowserRouter>
      {/* 틀이나 세션에서 난 오류도 흰 화면 대신 안내로 보인다. */}
      <ErrorBoundary resetKey="app">
      <ToastProvider>
        <SessionProvider>
          <Shell>
            <AppRoutes />
          </Shell>
        </SessionProvider>
      </ToastProvider>
      </ErrorBoundary>
    </BrowserRouter>
  )
}
