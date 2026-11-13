import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'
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
