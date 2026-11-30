/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** BE API 주소. 기본 http://10.0.2.2:8080/api/v1(에뮬레이터에서 맥의 localhost) */
  readonly VITE_CELLSURE_API?: string
  /** 웹 FE 주소(웹에서 이어 보기) */
  readonly VITE_CELLSURE_WEB?: string
  /** on이면 FCM 푸시를 켠다. android/app/google-services.json이 있어야 한다 */
  readonly VITE_PUSH?: string
  /** on이면 시연 APK에도 개발용 로그인(app_user_id)을 보인다 */
  readonly VITE_DEV_LOGIN?: string
}
