import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// 앱은 Capacitor WebView 안에서 dist/를 연다. 상대 경로로 묶어야 file 주소에서도 읽힌다.
export default defineConfig({
  base: './',
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    coverage: {
      provider: 'v8',
      include: ['src/**'],
      exclude: ['src/main.tsx', 'src/test/**', 'src/**/*.test.*', 'src/app/native.ts'],
      thresholds: { lines: 80, functions: 80, statements: 80, branches: 70 },
    },
  },
})
