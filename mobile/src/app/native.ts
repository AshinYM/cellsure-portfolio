import { App } from '@capacitor/app'
import { Browser } from '@capacitor/browser'
import { Capacitor } from '@capacitor/core'
import { Preferences } from '@capacitor/preferences'
import { PushNotifications } from '@capacitor/push-notifications'

// Capacitor 플러그인 얇은 포장. 화면·세션 코드는 이 파일만 부르고, 시험은 이 파일을 가짜로 바꾼다.
// 브라우저(npm run dev)에서는 Preferences가 localStorage로 동작하고, 나머지는 하지 않는다.

export const isNative = (): boolean => Capacitor.isNativePlatform()

export async function load(key: string): Promise<string | null> {
  return (await Preferences.get({ key })).value
}

export async function save(key: string, value: string | null): Promise<void> {
  if (value == null) await Preferences.remove({ key })
  else await Preferences.set({ key, value })
}

/** 시스템 브라우저(Custom Tabs)로 연다. Google은 앱 안 WebView 로그인을 막는다 */
export async function openExternal(url: string): Promise<void> {
  if (isNative()) await Browser.open({ url })
  else window.open(url, '_blank', 'noopener')
}

export async function closeExternal(): Promise<void> {
  if (isNative()) await Browser.close().catch(() => undefined)
}

/** cellsure://auth?code=… 같은 앱 딥링크 */
export function onAppUrl(handler: (url: string) => void): () => void {
  if (!isNative()) return () => undefined
  const listener = App.addListener('appUrlOpen', (event) => handler(event.url))
  return () => void listener.then((l) => l.remove())
}

/** Android 뒤로 단추. 처리했으면 true */
export function onBack(handler: () => boolean): () => void {
  if (!isNative()) return () => undefined
  const listener = App.addListener('backButton', () => {
    if (!handler()) void App.exitApp()
  })
  return () => void listener.then((l) => l.remove())
}

export function onResume(handler: () => void): () => void {
  if (!isNative()) return () => undefined
  const listener = App.addListener('resume', handler)
  return () => void listener.then((l) => l.remove())
}

/** 푸시를 켤 수 있는 빌드인지. google-services.json을 넣고 VITE_PUSH=on으로 빌드했을 때만(없으면 Firebase가 없다) */
export const pushAvailable = (): boolean => isNative() && import.meta.env.VITE_PUSH === 'on'

export interface PushHandlers {
  onToken: (token: string) => void
  onOpen: (link: string | null) => void
  onError: (message: string) => void
}

export async function startPush(handlers: PushHandlers): Promise<() => void> {
  if (!pushAvailable()) return () => undefined
  const permission = await PushNotifications.requestPermissions()
  if (permission.receive !== 'granted') {
    handlers.onError('알림 권한이 꺼져 있어요. 휴대폰 설정에서 CellSure 알림을 켜 주세요.')
    return () => undefined
  }
  // 잠금 화면에도 뜨는 높은 중요도 채널. 이름은 AX fcm.CHANNEL_ID와 같다
  await PushNotifications.createChannel({ id: 'cellsure_confirm', name: '확인 요청', importance: 5, visibility: 1 })
  const listeners = await Promise.all([
    PushNotifications.addListener('registration', (t) => handlers.onToken(t.value)),
    PushNotifications.addListener('registrationError', (e) => handlers.onError(String(e.error))),
    PushNotifications.addListener('pushNotificationActionPerformed', (a) =>
      handlers.onOpen((a.notification.data as { link?: string } | undefined)?.link ?? null)),
  ])
  await PushNotifications.register()
  return () => listeners.forEach((l) => void l.remove())
}

export async function stopPush(): Promise<void> {
  if (pushAvailable()) await PushNotifications.unregister().catch(() => undefined)
}
