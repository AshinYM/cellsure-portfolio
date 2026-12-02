import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'
// 순서가 곧 우선순위다: 초기화 → Astryx 컴포넌트 → 테마 → 우리 스타일(레이어 밖이라 가장 우선).
import '@astryxdesign/core/reset.css'
import '@astryxdesign/core/astryx.css'
import '@astryxdesign/theme-neutral/theme.css'
// 설치 여부와 상관없이 같은 글꼴로 보이게 Pretendard를 함께 배포한다. 글자 범위별로 나뉘어 화면에 쓰인 범위만 받는다
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css'
import './styles/app.css'

function start(): void {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}

void start()
