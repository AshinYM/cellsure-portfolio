import type { ReactNode } from 'react'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { ErrorBoundary, ToastProvider } from '../components/ui'
import { Agent } from '../screens/Agent'
import { Aggregates } from '../screens/Aggregates'
import { Baseline } from '../screens/Baseline'
import { Compare } from '../screens/Compare'
import { GapAnalysis } from '../screens/GapAnalysis'
import { Home } from '../screens/Home'
import { Ledgers } from '../screens/Ledgers'
import { Scenarios } from '../screens/Scenarios'
import { Settings } from '../screens/Settings'
import { Submissions } from '../screens/Submissions'
import { Upload } from '../screens/Upload'
import { Users } from '../screens/Users'
import { Validation } from '../screens/Validation'
import { hasOnboarded, Welcome } from '../screens/Welcome'
import { VersionWorkspace } from '../screens/version/VersionWorkspace'
import { SessionProvider, useSession } from './session'
import { Shell } from './Shell'

function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="main">
      <div className="state" role="alert">
        <h2>{title}</h2>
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
  const { pathname, search } = useLocation()
  // 처음 온 사람은 어느 주소로 들어와도 사용 안내를 먼저 본다.
  // 메일 링크처럼 특정 화면을 보러 왔다면 안내 뒤에 그 화면으로 돌려보낸다(UI-01).
  if (!hasOnboarded() && pathname !== '/welcome') return <Navigate to="/welcome" replace state={{ from: pathname + search }} />
  return (
    <ErrorBoundary resetKey={pathname}>
    <Routes>
      <Route path="/" element={<Navigate to="/home" replace />} />
      <Route path="/home" element={<Home />} />
      <Route path="/welcome" element={<Welcome />} />
      <Route path="/submissions" element={<Submissions />} />
      <Route path="/upload" element={<Upload />} />
      <Route path="/ledgers/:ledgerId/compare" element={<Compare />} />
      <Route path="/ledgers/:ledgerId?" element={<Ledgers />} />
      <Route path="/baseline" element={<Baseline />} />
      <Route path="/versions/:versionId/:tab?" element={<VersionWorkspace />} />
      <Route path="/validation" element={<Validation />} />
      <Route path="/gap-analysis" element={<PlanningOnly><GapAnalysis /></PlanningOnly>} />
      <Route path="/aggregates" element={<PlanningOnly><Aggregates /></PlanningOnly>} />
      <Route path="/scenarios" element={<PlanningOnly><Scenarios /></PlanningOnly>} />
      <Route path="/settings" element={<PlanningOnly><Settings /></PlanningOnly>} />
      <Route path="/users" element={<PlanningOnly><Users /></PlanningOnly>} />
      <Route path="/agent" element={<PlanningOnly><Agent /></PlanningOnly>} />
      <Route path="*" element={<Notice title="없는 화면입니다">주소를 다시 확인하세요.</Notice>} />
    </Routes>
    </ErrorBoundary>
  )
}

export function App({ mock }: { mock: boolean }) {
  return (
    <BrowserRouter>
      {/* 틀이나 세션에서 난 오류도 흰 화면 대신 안내로 보인다. */}
      <ErrorBoundary resetKey="app">
      <ToastProvider>
        <SessionProvider mock={mock}>
          <Shell mock={mock}>
            <AppRoutes />
          </Shell>
        </SessionProvider>
      </ToastProvider>
      </ErrorBoundary>
    </BrowserRouter>
  )
}
