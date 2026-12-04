import { useId, useState, type FormEvent } from 'react'
import { api, type AggregateView } from '../api/endpoints'
import type { Cycle, Scenario } from '../api/schema'
import { useSession } from '../app/session'
import { Dialog, Field, useAction, useToast } from '../components/ui'
import { formatMonthLong } from '../domain/format'

export function ScenarioSaveDialog({ cycle, current, onClose, onSaved }: {
  cycle: Cycle; current: AggregateView; onClose: () => void; onSaved: (scenario: Scenario) => void
}) {
  const formId = useId()
  const { templates } = useSession()
  const [name, setName] = useState('')
  const save = useAction()
  const notify = useToast()
  const templateId = current.used_versions[0]?.ledger.template_id ?? templates[0]?.template_id
  const scenarioName = name.trim()
  const approvedCount = current.used_versions.filter(({ version }) => version != null).length

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (save.busy || !scenarioName || !templateId) return
    void save.run(async () => {
      const { scenario } = await api.saveScenario({
        scenario_name: scenarioName,
        collection_cycle_id: cycle.collection_cycle_id,
        template_id: templateId,
      })
      notify(`“${scenario.scenario_name}”으로 지금 상태를 저장했습니다.`)
      onSaved(scenario)
    })
  }

  return (
    <Dialog title="시나리오 저장" onClose={onClose} closeDisabled={save.busy} actions={
      <button type="submit" form={formId} className="btn primary" disabled={save.busy || !scenarioName || !templateId}>
        {save.busy ? '저장하는 중…' : '현재 상태 저장'}
      </button>
    }>
      <form id={formId} onSubmit={submit} noValidate>
        <Field label="시나리오 이름" error={save.error}>
          {(props) => <input {...props} type="text" placeholder="예: 11월 마감 전 집계" required disabled={save.busy} value={name}
            onChange={(event) => {
              setName(event.target.value)
              save.clear()
            }} />}
        </Field>
        <div className="scenario-save-context">
          <strong>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</strong>
          <span>승인본 반영 원장 {approvedCount}/{current.used_versions.length}건</span>
        </div>
        <p className="hint muted">저장 시점의 원장 승인 버전과 Contingency를 함께 기록합니다.</p>
        {!templateId && <p className="form-error" role="alert">저장에 사용할 양식이 없습니다.</p>}
      </form>
    </Dialog>
  )
}
