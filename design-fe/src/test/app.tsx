import { render } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { AppRoutes } from '../app/App'
import { SessionProvider } from '../app/session'
import { Shell } from '../app/Shell'
import { installMockServer, type MockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { ToastProvider } from '../components/ui'
import { ONBOARDED_KEY } from '../screens/Welcome'
import { INBOX_PROMPTED_KEY } from '../app/InboxPrompt'

function Location() {
  const location = useLocation()
  return <output data-testid="location">{location.pathname + location.search}</output>
}

/** 목 서버 위에 앱 전체를 띄운다. 화면 테스트는 실제와 같은 틀·세션·라우팅을 거친다. 받은 알림 모달은 showInboxPrompt일 때만 띄운다. */
export function renderApp(path: string, userId = 'u-p1', server: MockServer = installMockServer(), isFirstVisit = false, showInboxPrompt = false): MockServer {
  localStorage.setItem(MOCK_USER_KEY, userId)
  if (!showInboxPrompt) sessionStorage.setItem(INBOX_PROMPTED_KEY, '1')
  if (!isFirstVisit) localStorage.setItem(ONBOARDED_KEY, '1')
  render(
    <MemoryRouter initialEntries={[path]}>
      <ToastProvider>
        <SessionProvider>
          <Shell>
            <AppRoutes />
          </Shell>
          <Location />
        </SessionProvider>
      </ToastProvider>
    </MemoryRouter>,
  )
  return server
}

export function versionId(server: MockServer, ledgerId: string, versionNo: number): string {
  return server.db.versions.find((v) => v.ledger_id === ledgerId && v.document_version_version_no === versionNo)!.document_version_id
}
