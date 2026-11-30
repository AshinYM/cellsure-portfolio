import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// 백엔드 주소는 미정(runtime-contract "프론트 API 주소")이라 환경변수로 받는다.
const apiProxyTarget = process.env.CELLSURE_API_PROXY ?? 'http://localhost:8080'
// 로컬 백엔드를 CELLSURE_DEV_USER_HEADER=true로 띄웠을 때 Google 로그인 없이 들어갈 사용자(app_user_id).
// 개발 서버 프록시에서만 붙이므로 브라우저 번들에는 들어가지 않는다.
const devUserId = process.env.CELLSURE_DEV_USER_ID

export default defineConfig({
  plugins: [react()],
  // 브라우저의 console.log·warn·error와 처리되지 않은 오류를 개발 서버 터미널에도 찍는다(개발 단계, 11/17 PM 결정).
  server: { forwardConsole: { logLevels: ['error', 'warn', 'info', 'log', 'debug'] }, proxy: { '/api': { target: apiProxyTarget, ...(devUserId ? { headers: { 'X-User-Id': devUserId } } : {}) } } },
  build: {
    rolldownOptions: {
      output: {
        // 한 덩어리(약 708KB)였던 진입 청크에서 React와 Astryx를 떼어 500KB 경고 아래로 둔다. 화면 코드가 바뀌어도 둘은 캐시에 남는다.
        codeSplitting: {
          groups: [
            { name: 'react-vendor', test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
            { name: 'astryx-vendor', test: /node_modules[\\/]@astryxdesign[\\/]/, maxSize: 450 * 1024 },
          ],
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    coverage: {
      provider: 'v8',
      include: ['src/**'],
      exclude: ['src/api/schema.ts', 'src/main.tsx', 'src/test/**', 'src/**/*.test.*'],
      thresholds: { lines: 80, functions: 80, statements: 80, branches: 70 },
    },
  },
})
