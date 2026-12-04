import { useState, type FormEvent, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { GapPolicy, PingSettings, PolicyView } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle } from '../app/session'
import { Async, Dialog, Empty, Field, Page, UnderlineTabs, useAction, useToast } from '../components/ui'
import { formatAmount, formatMonthLong, percentToRatio, ratioToPercent } from '../domain/format'
import { daysToInput, daysToRule, describeDays, MAX_REMINDER_COUNT, MAX_REMINDER_DAY, parseDays, ruleToDays } from '../domain/reminderDays'
import { ChangeHistory, RecipientTable } from './SettingsTables'

const THRESHOLD = /^\d+(\.\d+)?$/
/** 갭 기준 칸은 0보다 큰 숫자만 받는다(0이면 모든 변동이 갭이 된다, QA #7·D-05 FE 추천안). 빈칸은 그 기준을 쓰지 않는다는 뜻이다. */
const thresholdError = (value: string) => value !== '' && !(THRESHOLD.test(value) && Number(value) > 0) ? '0보다 큰 숫자로 적으세요.' : null
const GAP_RULE_NOTE = '증감률과 금액 중 하나라도 기준을 초과하면 갭으로 봅니다. 한 칸만 적으면 그 기준만 봅니다.'
/** 증감률은 API에서 비율(0.05)로 오가고 화면에서는 %(5)로 읽고 쓴다. 금액 임계는 천원이다(화면 명세 0.2, AD-09). */
const shownRate = (ratio: string | null) => (ratio == null ? '미설정' : `${ratioToPercent(ratio)}%`)
const shownAmount = (amount: string | null) => (amount == null ? '미설정' : formatAmount(amount))

const DAYS_HINT = `쉼표로 구분해 ${MAX_REMINDER_COUNT}개까지, 0~${MAX_REMINDER_DAY}일. 일수마다 한 번씩 보냅니다.`

const VIEWS = [
  { key: 'rules', label: '갭 기준·리마인드', to: '/settings' },
  { key: 'recipients', label: '조직별 수신자', to: '?view=recipients' },
  { key: 'history', label: '변경 이력', to: '?view=history' },
] as const
type SettingsView = (typeof VIEWS)[number]['key']
type SettingsEditor = { cycleId: string; reload: () => void; saving: boolean; run: ReturnType<typeof useAction>['run'] }

const policyRateInput = (policy: GapPolicy | null) => policy?.gap_policy_rate_threshold == null ? '' : ratioToPercent(policy.gap_policy_rate_threshold)
const policyAmountInput = (policy: GapPolicy | null) => policy?.gap_policy_amount_threshold ?? ''

function CurrentSettings({ title, month, values }: {
  title: string; month: string; values: { label: string; value: string }[]
}) {
  return (
    <div className="table-wrap settings-current">
      <table className="data">
        <caption>{title}</caption>
        <tbody>
          <tr><th scope="row">현재 회차</th><td>{formatMonthLong(month)}</td></tr>
          {values.map(({ label, value }) => <tr key={label}><th scope="row">{label}</th><td>{value}</td></tr>)}
        </tbody>
      </table>
    </div>
  )
}

function SettingsHelp({ title, children }: { title: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className="btn" aria-label={title} aria-haspopup="dialog" onClick={() => setOpen(true)}>입력 안내</button>
      {open && <Dialog title={title} cancelLabel="닫기" onClose={() => setOpen(false)}>{children}</Dialog>}
    </>
  )
}

/** 갭 기준. 바꾸면 다음 회차부터 적용하고, 현재 회차 기준은 읽기 전용이다(P M2-6). 기준값은 비워서 시작한다. */
function GapPolicyForm({ view, editor }: { view: PolicyView; editor: SettingsEditor }) {
  const initialRate = policyRateInput(view.planned_policy)
  const initialAmount = policyAmountInput(view.planned_policy)
  const [draftRate, setDraftRate] = useState<string>()
  const [draftAmount, setDraftAmount] = useState<string>()
  const rate = draftRate ?? initialRate
  const amount = draftAmount ?? initialAmount
  const notify = useToast()
  const dirty = rate !== initialRate || amount !== initialAmount
  // BE는 기준값을 하나 이상 요구한다. 둘 다 비면 저장하지 않는다.
  const invalid = [rate, amount].some((value) => thresholdError(value) !== null) || (rate === '' && amount === '')
  const ratePlaceholder = view.current_policy.gap_policy_rate_threshold != null ? `예: ${ratioToPercent(view.current_policy.gap_policy_rate_threshold)}` : '예: 5'
  const amountPlaceholder = view.current_policy.gap_policy_amount_threshold != null ? `예: ${view.current_policy.gap_policy_amount_threshold}` : '예: 20000'
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (editor.saving || invalid || !dirty) return
    void editor.run(async () => {
      await api.saveGapPolicy(editor.cycleId, { gap_policy_rate_threshold: rate ? percentToRatio(rate) : null, gap_policy_amount_threshold: amount || null })
      setDraftRate(undefined)
      setDraftAmount(undefined)
      notify('갭 기준을 저장했습니다. 다음 회차부터 적용됩니다.')
      editor.reload()
    })
  }
  return (
    <form onSubmit={submit} noValidate>
      <fieldset className="settings-editor" disabled={editor.saving}>
        <CurrentSettings title="현재 갭 기준" month={view.current_cycle.collection_cycle_collection_month} values={[
          { label: '증감률 기준', value: shownRate(view.current_policy.gap_policy_rate_threshold) },
          { label: '금액 기준(천원)', value: shownAmount(view.current_policy.gap_policy_amount_threshold) },
        ]} />
        <h3 className="settings-subheading">다음 회차 기준</h3>
        <div className="settings-fields">
          <Field label="증감률(%)" error={thresholdError(rate)}>
            {(props) => <input {...props} type="text" inputMode="decimal" aria-label="다음 회차부터 — 증감률(%)"
              placeholder={ratePlaceholder} value={rate} onChange={(event) => setDraftRate(event.target.value === initialRate ? undefined : event.target.value)} />}
          </Field>
          <Field label="금액(천원)" error={thresholdError(amount)}>
            {(props) => <input {...props} type="text" inputMode="decimal" aria-label="다음 회차부터 — 금액(천원)"
              placeholder={amountPlaceholder} value={amount} onChange={(event) => setDraftAmount(event.target.value === initialAmount ? undefined : event.target.value)} />}
          </Field>
        </div>
        <div className="settings-actions">
          <button type="submit" className={dirty && !invalid ? 'btn primary' : 'btn'} disabled={editor.saving || invalid || !dirty}>갭 기준 저장</button>
        </div>
      </fieldset>
    </form>
  )
}

function pingReminderDays(policy: GapPolicy) {
  const rules = policy.gap_policy_ping_rules
  return { afterDays: ruleToDays(rules.remind_after_days), beforeDays: ruleToDays(rules.remind_before_due_days) }
}

/** 수신자와 리마인드는 API-NT-03의 한 요청으로 저장한다. */
/** 담당자가 있는데 아무도 Ping을 받지 않는 조직 수. 그런 조직이 있으면 저장하지 않는다(QA #11, UI-15 12/4 변경). */
function silentOrganizationCount(memberships: PingSettings['memberships'], receive: ReadonlyMap<string, boolean>) {
  const receives = new Map<string, boolean>()
  for (const member of memberships) {
    if (!member.organization_member_active) continue
    receives.set(member.organization_id, (receives.get(member.organization_id) ?? false) || (receive.get(member.organization_member_id) ?? false))
  }
  return [...receives.values()].filter((received) => !received).length
}

const silentMessage = (view: SettingsView, count: number) => view === 'recipients'
  ? `수신자 없음으로 표시된 조직 ${count}곳은 아무도 소명 요청 알림(Ping)을 받지 못합니다. 조직마다 한 명 이상 체크해야 저장할 수 있습니다.`
  : `수신자가 없는 조직이 ${count}곳 있어 저장할 수 없습니다. 조직별 수신자 탭에서 조직마다 한 명 이상 체크하세요.`

function PingForm({ settings, policy, month, view, editor }: { settings: PingSettings; policy: GapPolicy; month: string; view: SettingsView; editor: SettingsEditor }) {
  const { afterDays, beforeDays } = pingReminderDays(policy)
  const initialAfter = daysToInput(afterDays)
  const initialBefore = daysToInput(beforeDays)
  const [after, setAfter] = useState(initialAfter)
  const [before, setBefore] = useState(initialBefore)
  const [receive, setReceive] = useState(() => new Map(settings.memberships.map((m) => [m.organization_member_id, m.organization_member_receive_ping])))
  const notify = useToast()
  const parsedAfter = parseDays(after)
  const parsedBefore = parseDays(before)
  const changedOrganizations = new Set(settings.memberships
    .filter((m) => receive.get(m.organization_member_id) !== m.organization_member_receive_ping)
    .map((m) => m.organization_id))
  const reminderChanged = after !== initialAfter || before !== initialBefore
  // 탭마다 따로 저장한다(QA #12). 다른 탭의 값은 서버에 저장된 값을 그대로 보낸다(API-NT-03은 둘 다 받는다).
  const recipientsView = view === 'recipients'
  const savedReceive = new Map(settings.memberships.map((m) => [m.organization_member_id, m.organization_member_receive_ping]))
  const silent = silentOrganizationCount(settings.memberships, recipientsView ? receive : savedReceive)
  const dirty = recipientsView ? changedOrganizations.size > 0 : reminderChanged
  const reminderInvalid = !recipientsView && ('error' in parsedAfter || 'error' in parsedBefore)
  const invalid = reminderInvalid || silent > 0

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (editor.saving || invalid || !dirty) return
    const days = recipientsView || !('days' in parsedAfter) || !('days' in parsedBefore)
      ? { after: afterDays, before: beforeDays }
      : { after: parsedAfter.days, before: parsedBefore.days }
    const sentReceive = recipientsView ? receive : savedReceive
    const afterRule = daysToRule(days.after)
    const beforeRule = daysToRule(days.before)
    void editor.run(async () => {
      const saved = await api.savePingSettings(editor.cycleId, {
        recipients: settings.memberships.map((m) => ({
          organization_member_id: m.organization_member_id,
          organization_member_receive_ping: sentReceive.get(m.organization_member_id) ?? false,
          organization_member_row_version: m.organization_member_row_version,
        })),
        gap_policy_ping_rules: {
          ...(afterRule !== undefined && { remind_after_days: afterRule }),
          ...(beforeRule !== undefined && { remind_before_due_days: beforeRule }),
        },
      })
      if (recipientsView) {
        setReceive(new Map(saved.memberships.map((m) => [m.organization_member_id, m.organization_member_receive_ping])))
      } else {
        const savedDays = pingReminderDays(saved.policy)
        setAfter(daysToInput(savedDays.afterDays))
        setBefore(daysToInput(savedDays.beforeDays))
      }
      notify(recipientsView ? '수신자를 저장했습니다.' : '리마인드를 저장했습니다.')
      editor.reload()
    })
  }

  return (
    <section className="panel settings-section" aria-labelledby="settings-ping-title" hidden={view === 'history'}>
      <div className="settings-section-head">
        <h2 id="settings-ping-title">{recipientsView ? '조직별 수신자' : '리마인드 일정'}</h2>
        {view === 'rules' && <SettingsHelp title="리마인드 일정 입력 안내">
          <p>Ping 이후 소명이 없을 때와 정산 마감 전에 알림을 보냅니다.</p>
          <p>{DAYS_HINT} 칸을 비우면 해당 리마인드가 꺼집니다.</p>
          <p>저장 후 1시간 안에 열린 회차에 적용됩니다.</p>
        </SettingsHelp>}
      </div>
      <form onSubmit={submit} noValidate>
        <fieldset className="settings-editor" disabled={editor.saving}>
          {recipientsView ? (
            <RecipientTable cycleId={editor.cycleId} memberships={settings.memberships} receive={receive} onChange={setReceive} />
          ) : (
            <ReminderFields month={month} afterDays={afterDays} beforeDays={beforeDays} after={after} before={before} onAfter={setAfter} onBefore={setBefore} />
          )}
          {silent > 0 && <p className="form-error" role="alert">{silentMessage(view, silent)}</p>}
          <div className={recipientsView ? 'settings-actions settings-recipient-actions' : 'settings-actions'}>
            <span className="muted" role="status">
              {recipientsView ? changedOrganizations.size > 0 && `변경한 조직 ${changedOrganizations.size}곳` : reminderChanged && '리마인드 변경'}
            </span>
            <button type="submit" className={dirty && !invalid ? 'btn primary' : 'btn'} disabled={editor.saving || invalid || !dirty}>{recipientsView ? '수신자 저장' : '리마인드 저장'}</button>
          </div>
        </fieldset>
      </form>
    </section>
  )
}

function ReminderFields({ month, afterDays, beforeDays, after, before, onAfter, onBefore }: {
  month: string; afterDays: number[]; beforeDays: number[]; after: string; before: string
  onAfter: (value: string) => void; onBefore: (value: string) => void
}) {
  const fields = [
    { label: 'Ping 이후(일)', value: after, onChange: onAfter },
    { label: '정산 마감 전(일)', value: before, onChange: onBefore },
  ]
  return (
    <>
      <CurrentSettings title="현재 리마인드 일정" month={month} values={[
        { label: 'Ping 이후', value: afterDays.length ? describeDays(afterDays) : '꺼짐' },
        { label: '정산 마감 전', value: beforeDays.length ? describeDays(beforeDays) : '꺼짐' },
      ]} />
      <h3 className="settings-subheading">리마인드 일수 변경</h3>
      <div className="settings-fields">
        {fields.map(({ label, value, onChange }) => {
          const parsed = parseDays(value)
          return (
            <Field key={label} label={label} error={'error' in parsed ? parsed.error : null}>
              {(props) => <input {...props} type="text" inputMode="numeric"
                placeholder="예: 3, 7" value={value} onChange={(event) => onChange(event.target.value)} />}
            </Field>
          )
        })}
      </div>
    </>
  )
}

/** 설정(UI-15): 갭 기준, Ping 수신자와 리마인드, 변경 이력. */
export function Settings() {
  const cycle = useCurrentCycle()
  return (
    <Page title="설정" context={cycle && <b>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</b>}>
      {cycle ? <CycleSettings key={cycle.collection_cycle_id} cycleId={cycle.collection_cycle_id} /> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}

function CycleSettings({ cycleId }: { cycleId: string }) {
  const [query] = useSearchParams()
  const view = VIEWS.find((tab) => query.get('view') === tab.key)?.key ?? 'rules'
  const state = useAsync(() => Promise.all([api.gapPolicies(cycleId), api.pingSettings(cycleId)]), [cycleId])
  const save = useAction()
  const editor = { cycleId, reload: state.reload, saving: state.loading || save.busy, run: save.run }
  return (
    <>
      <UnderlineTabs label="설정" items={VIEWS.map((tab) => ({ ...tab, active: tab.key === view }))} />
      {save.busy && <p role="status" className="muted">저장하는 중…</p>}
      {save.error && <p role="alert" className="form-error">{save.error}</p>}
      <Async state={state}>
        {([policy, ping]) => {
          // 수신자 버전이나 리마인드가 바뀌면 서버에서 받은 값으로 편집기를 갱신한다.
          const pingPolicy = policy.planned_policy ?? ping.policy
          const days = pingReminderDays(pingPolicy)
          const pingKey = JSON.stringify([days, ping.memberships.map((m) => [m.organization_member_id, m.organization_member_row_version])])
          return (
            <div className={view === 'rules' ? 'settings-stack settings-rules' : 'settings-stack'}>
              <section className="panel settings-section" aria-labelledby="settings-gap-title" hidden={view !== 'rules'}>
                <div className="settings-section-head">
                  <h2 id="settings-gap-title">갭 기준</h2>
                  <SettingsHelp title="갭 기준 입력 안내"><p>{GAP_RULE_NOTE}</p></SettingsHelp>
                </div>
                <GapPolicyForm view={policy} editor={editor} />
              </section>
              <PingForm key={pingKey} settings={ping} policy={pingPolicy} month={policy.current_cycle.collection_cycle_collection_month} view={view} editor={editor} />
              {view === 'history' && <ChangeHistory events={ping.audit_events} />}
            </div>
          )
        }}
      </Async>
    </>
  )
}
