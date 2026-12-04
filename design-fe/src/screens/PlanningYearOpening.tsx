import { useRef, useState } from 'react'
import { api } from '../api/endpoints'
import { useSession } from '../app/session'
import { Dialog, useAction, useToast } from '../components/ui'

/** API-SY-07이 받는 연도 범위. 그 밖은 서버가 400으로 막는다. */
const MIN_YEAR = 2000
const MAX_YEAR = 2100
const YEAR_PATTERN = /^\d{4}$/

const isValidYear = (value: string) => YEAR_PATTERN.test(value) && Number(value) >= MIN_YEAR && Number(value) <= MAX_YEAR

/** 등록된 가장 늦은 회차 연도의 다음 해. 회차가 없으면 올해. */
function suggestedYear(years: number[]): number {
  return years.length > 0 ? Math.max(...years) + 1 : new Date().getFullYear()
}

/**
 * 계획연도 개설(API-SY-07). 경영기획이 새 연도의 첨부1 원장·1~12월 미개시 회차·제출 대상을 한 번에 만든다.
 * 이미 있는 것은 서버가 건너뛰고, 만들 것이 없으면 409 안내를 대화상자에 그대로 보여 준다. 성공하면 세션 회차를 다시 읽는다.
 */
export function PlanningYearOpening() {
  const session = useSession()
  const [open, setOpen] = useState(false)
  const [year, setYear] = useState('')
  const action = useAction()
  const pending = useRef(false)
  const notify = useToast()

  const start = () => {
    action.clear()
    setYear(String(suggestedYear(session.cycles.map((c) => c.collection_cycle_planning_year))))
    setOpen(true)
  }
  const close = () => { if (!pending.current) setOpen(false) }
  const confirm = () => {
    if (!isValidYear(year) || pending.current) return
    pending.current = true
    void action.run(async () => {
      try {
        const result = await api.openPlanningYear({ planning_year: Number(year) })
        notify(`${result.planning_year}년 계획연도를 열었습니다. 원장 ${result.ledgers_created}개, 회차 ${result.cycles_created}개, 제출 대상 ${result.cycle_targets_created}개를 새로 만들었습니다.`)
        setOpen(false)
        session.reload()
      } finally { pending.current = false }
    })
  }

  return <>
    <button type="button" className="btn tonal" onClick={start}>계획연도 개설</button>
    {open && <Dialog title="계획연도를 개설할까요?" onClose={close} closeDisabled={action.busy} actions={
      <button type="button" className="btn primary" disabled={action.busy || !isValidYear(year)} onClick={confirm}>{action.busy ? '개설하는 중…' : '개설'}</button>
    }>
      <p>활성 조직마다 그해 첨부1 원장, 1~12월 미개시 회차, 제출 대상을 만듭니다. 이미 있는 것은 그대로 두고 빠진 것만 채웁니다.</p>
      <p>1월 회차는 그해 원장의 계획 기준선이 모두 승인되면 열립니다. 개설은 되돌릴 수 없습니다.</p>
      <label>계획연도
        <input type="number" inputMode="numeric" min={MIN_YEAR} max={MAX_YEAR} value={year} disabled={action.busy}
          onChange={(event) => { action.clear(); setYear(event.target.value) }} />
      </label>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
    </Dialog>}
  </>
}
