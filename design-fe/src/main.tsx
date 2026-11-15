import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'
// 순서가 곧 우선순위다: 초기화 → Astryx 컴포넌트 → 테마 → 우리 스타일(레이어 밖이라 가장 우선).
import '@astryxdesign/core/reset.css'
import '@astryxdesign/core/astryx.css'
import '@astryxdesign/theme-neutral/theme.css'
import './styles/app.css'

// 백엔드가 붙기 전에는 목 서버로 띄운다. 실제 API로 보려면 VITE_API_MOCK=0 으로 실행한다.
const MOCK_DELAY_MS = 150
const flag = import.meta.env.VITE_API_MOCK as string | undefined
const useMock = flag === undefined ? import.meta.env.DEV : flag === '1'

async function start(): Promise<void> {
  if (useMock) (await import('./api/mock/server')).installMockServer(MOCK_DELAY_MS)
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App mock={useMock} />
    </StrictMode>,
  )
}

void start()
