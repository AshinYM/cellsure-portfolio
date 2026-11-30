export type Jump = (sheetId: string, address: string) => void

/** 격자에서 고른 셀 묶음. 값과 바꾸는 함수가 같이 다닌다. */
export type SelectionControl = { selected: ReadonlySet<string>; onChange: (next: Set<string>) => void }

/** 목록에서 강조한 소명. 값과 바꾸는 함수가 같이 다닌다. */
export type HighlightControl = { reasonId: string | null; onChange: (reasonId: string | null) => void }
