import type { CapacitorConfig } from '@capacitor/cli'

// Android 앱 껍데기(Capacitor). 화면은 웹 FE와 같은 React + Vite로 만든 dist/를 연다.
const config: CapacitorConfig = {
  appId: 'com.g1_3.cellsure',
  appName: 'CellSure',
  webDir: 'dist',
  plugins: {
    // BE 호출을 WebView fetch 대신 네이티브 HTTP로 보낸다. 앱 화면의 주소(https://localhost)와 BE 주소가 달라도
    // CORS 없이 부를 수 있다. BE CORS 설정을 바꾸지 않으려는 것이다.
    CapacitorHttp: { enabled: true },
    PushNotifications: { presentationOptions: ['badge', 'sound', 'alert'] },
  },
}

export default config
