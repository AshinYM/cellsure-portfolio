import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'
// 순서가 곧 우선순위다: 초기화 → Astryx 컴포넌트 → 테마 → 우리 스타일(레이어 밖이라 가장 우선).
import '@astryxdesign/core/reset.css'
import '@astryxdesign/core/astryx.css'
import '@astryxdesign/theme-neutral/theme.css'
import './styles/app.css'

// `npm run dev`는 목 서버로, `npm run dev:api`(모드 api)는 실제 백엔드로 띄운다. VITE_API_MOCK=0/1이 있으면 그것이 우선한다.
const MOCK_DELAY_MS = 150
const flag = import.meta.env.VITE_API_MOCK as string | undefined
const useMock = flag === undefined ? import.meta.env.DEV && import.meta.env.MODE !== 'api' : flag === '1'

async function start(): Promise<void> {
  if (useMock) (await import('./api/mock/server')).installMockServer(MOCK_DELAY_MS)
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App mock={useMock} />
    </StrictMode>,
  )
}

void start()
