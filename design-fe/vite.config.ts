import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// 백엔드 주소는 미정(runtime-contract "프론트 API 주소")이라 환경변수로 받는다.
const apiProxyTarget = process.env.CELLSURE_API_PROXY ?? 'http://localhost:8080'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': apiProxyTarget } },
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
