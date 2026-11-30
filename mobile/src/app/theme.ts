import { load, save } from './native'

// 웹 FE와 같은 방식: <html data-theme>가 없으면 시스템 설정, 있으면 그 값(light-dark()가 따라간다).

export type Theme = 'system' | 'light' | 'dark'
const KEY = 'cellsure.theme'

export function applyTheme(theme: Theme): void {
  if (theme === 'system') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = theme
}

export async function loadTheme(): Promise<Theme> {
  const saved = await load(KEY)
  const theme: Theme = saved === 'light' || saved === 'dark' ? saved : 'system'
  applyTheme(theme)
  return theme
}

export async function saveTheme(theme: Theme): Promise<void> {
  applyTheme(theme)
  await save(KEY, theme === 'system' ? null : theme)
}
