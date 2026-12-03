import { useState, type FormEvent } from 'react'
import { api } from '../api/endpoints'
import type { GapPolicy, PingSettings, PolicyView } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Async, Banner, Empty, Field, Page, TermTooltip, useAction, useToast } from '../components/ui'
import { label } from '../domain/codes'
import { formatAmount, formatDateTime, formatMonthLong, percentToRatio, ratioToPercent } from '../domain/format'
import { daysToInput, daysToRule, describeDays, MAX_REMINDER_COUNT, MAX_REMINDER_DAY, parseDays, ruleToDays } from '../domain/reminderDays'

const THRESHOLD = /^\d+(\.\d+)?$/
/** 증감률은 API에서 비율(0.05)로 오가고 화면에서는 %(5)로 읽고 쓴다. 금액 임계는 천원이다(화면 명세 0.2, AD-09). */
const shownRate = (ratio: string | null) => (ratio == null ? '미설정' : `${ratioToPercent(ratio)}%`)
const shownAmount = (amount: string | null) => (amount == null ? '미설정' : `${formatAmount(amount)}천원`)

const DAYS_HINT = `쉼표로 구분해 ${MAX_REMINDER_COUNT}개까지, 0~${MAX_REMINDER_DAY}일. 일수마다 한 번씩 보냅니다.`

/** 갭 기준. 바꾸면 다음 회차부터 적용하고, 현재 회차 기준은 읽기 전용이다(P M2-6). 기준값은 비워서 시작한다. */
function GapPolicyForm({ view, cycleId, reload }: { view: PolicyView; cycleId: string; reload: () => void }) {
  const initialRate = view.planned_policy?.gap_policy_rate_threshold == null ? '' : ratioToPercent(view.planned_policy.gap_policy_rate_threshold)
  const initialAmount = view.planned_policy?.gap_policy_amount_threshold ?? ''
  const [rate, setRate] = useState(initialRate)
  const [amount, setAmount] = useState(initialAmount)
  const save = useAction()
  const notify = useToast()
  const dirty = rate !== initialRate || amount !== initialAmount
  // BE는 기준값을 하나 이상 요구한다. 둘 다 비면 저장하지 않는다.
  const invalid = [rate, amount].some((value) => value !== '' && !THRESHOLD.test(value)) || (rate === '' && amount === '')
  const ratePlaceholder = view.current_policy.gap_policy_rate_threshold != null ? `예: ${ratioToPercent(view.current_policy.gap_policy_rate_threshold)}` : '예: 5'
  const amountPlaceholder = view.current_policy.gap_policy_amount_threshold != null ? `예: ${view.current_policy.gap_policy_amount_threshold}` : '예: 20000'
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void save.run(async () => {
      await api.saveGapPolicy(cycleId, { gap_policy_rate_threshold: rate ? percentToRatio(rate) : null, gap_policy_amount_threshold: amount || null })
      notify('갭 기준을 저장했습니다. 다음 회차부터 적용됩니다.')
      reload()
    })
  }
  return (
    <form onSubmit={submit} noValidate>
      <dl className="settings-current">
        <dt>현재 회차</dt>
        <dd className="policy-current">
          <span>{formatMonthLong(view.current_cycle.collection_cycle_collection_month)}</span>
          <span className="muted" aria-hidden="true">·</span>
          <span>증감률 {shownRate(view.current_policy.gap_policy_rate_threshold)} · 금액 {shownAmount(view.current_policy.gap_policy_amount_threshold)}</span>
          <span className="muted">(읽기 전용)</span>
        </dd>
      </dl>
      <h3 className="settings-subheading">다음 회차 기준</h3>
      <div className="settings-fields">
        <Field label="다음 회차부터 — 증감률(%)" error={rate !== '' && !THRESHOLD.test(rate) ? '0 이상의 숫자로 적으세요.' : null}>
          {(props) => <input {...props} className="input-compact" type="text" inputMode="decimal" aria-label="다음 회차부터 — 증감률(%)" placeholder={ratePlaceholder} value={rate} onChange={(event) => setRate(event.target.value)} />}
        </Field>
        <Field label="다음 회차부터 — 금액(천원)" hint="증감률과 금액 중 하나라도 기준을 초과하면 갭으로 봅니다. 기준값이 0이면 금액 기준만 봅니다." error={amount !== '' && !THRESHOLD.test(amount) ? '0 이상의 숫자로 적으세요.' : save.error}>
          {(props) => <input {...props} className="input-compact" type="text" inputMode="decimal" aria-label="다음 회차부터 — 금액(천원)" placeholder={amountPlaceholder} value={amount} onChange={(event) => setAmount(event.target.value)} />}
        </Field>
      </div>
      <div className="settings-actions">
        <button type="submit" className={dirty && !invalid ? 'btn primary' : 'btn'} disabled={save.busy || invalid || !dirty}>{save.busy ? '저장하는 중…' : '갭 기준 저장'}</button>
      </div>
    </form>
  )
}

type RecipientTableProps = { memberships: PingSettings['memberships']; receive: ReadonlyMap<string, boolean>; onChange: (next: Map<string, boolean>) => void }

/** 조직별 담당자와 Ping 수신 여부 체크 표. */
function RecipientTable({ memberships, receive, onChange }: RecipientTableProps) {
  const { organizations, userName } = useSession()
  return (
    <>
      <div className="table-wrap">
        <table className="data" aria-label="조직별 Ping 수신자">
          <thead><tr><th>조직</th><th>담당자</th><th>책임</th><th>Ping 수신</th></tr></thead>
          <tbody>
            {organizations.flatMap((organization) => memberships.filter((m) => m.organization_id === organization.organization_id).map((member, index) => (
              <tr key={member.organization_member_id}>
                <th scope="row">{index === 0 ? organization.organization_name : ''}</th>
                <td>{userName(member.app_user_id)}</td>
                <td>{label(member.organization_member_responsibility)}</td>
                <td className="cell-check"><label><input type="checkbox" aria-label={`${userName(member.app_user_id)} Ping 수신`} checked={receive.get(member.organization_member_id) ?? false} onChange={(event) => onChange(new Map(receive).set(member.organization_member_id, event.target.checked))} /></label></td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
      <NoRecipientWarning memberships={memberships} receive={receive} />
    </>
  )
}

/** 활성 책임 정·부가 모두 수신을 끈 조직. 저장은 막지 않는다(자동 Ping·리마인드 0건, 수동 Ping은 BE가 거절, 11/30 PM). */
function NoRecipientWarning({ memberships, receive }: Pick<RecipientTableProps, 'memberships' | 'receive'>) {
  const { organizations } = useSession()
  const empty = organizations.filter((organization) => {
    const active = memberships.filter((m) => m.organization_id === organization.organization_id && m.organization_member_active)
    return active.length > 0 && !active.some((m) => receive.get(m.organization_member_id))
  })
  if (empty.length === 0) return null
  return (
    <Banner>
      <span>
        {empty.map((organization) => <span key={organization.organization_id} style={{ display: 'block' }}>{organization.organization_name}: Ping을 받을 사람이 없습니다.</span>)}
        자동 Ping과 리마인드가 보내지지 않고 수동 Ping은 거절됩니다. 그래도 저장할 수 있습니다.
      </span>
    </Banner>
  )
}

/** Ping 수신자와 리마인드. 리마인드 일수는 저장하면 새 정책 개정이 되고 BE가 1시간 안에 열린 회차에 적용한다(CELL-204). 종류마다 일수를 여러 개 둘 수 있다(CELL-206). */
function PingForm({ settings, planned, cycleId, reload }: { settings: PingSettings; planned: GapPolicy | null; cycleId: string; reload: () => void }) {
  // 실제로 적용되는 값은 회차 정책이 아니라 최신 정책(planned)이다.
  const rules = (planned?.gap_policy_ping_rules ?? settings.policy.gap_policy_ping_rules) as Record<string, unknown>
  const afterDays = ruleToDays(rules.remind_after_days)
  const beforeDays = ruleToDays(rules.remind_before_due_days)
  const initialAfter = daysToInput(afterDays)
  const initialBefore = daysToInput(beforeDays)
  const [after, setAfter] = useState(initialAfter)
  const [before, setBefore] = useState(initialBefore)
  const parsedAfter = parseDays(after)
  const parsedBefore = parseDays(before)
  const [receive, setReceive] = useState(() => new Map(settings.memberships.map((m) => [m.organization_member_id, m.organization_member_receive_ping])))
  const save = useAction()
  const notify = useToast()
  const receiveChanged = settings.memberships.some((m) => (receive.get(m.organization_member_id) ?? false) !== m.organization_member_receive_ping)
  const dirty = after !== initialAfter || before !== initialBefore || receiveChanged
  const invalid = 'error' in parsedAfter || 'error' in parsedBefore
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void save.run(async () => {
      await api.savePingSettings(cycleId, {
        recipients: settings.memberships.map((m) => ({ organization_member_id: m.organization_member_id, organization_member_receive_ping: receive.get(m.organization_member_id) ?? false, organization_member_row_version: m.organization_member_row_version })),
        gap_policy_ping_rules: {
          ...('days' in parsedAfter && daysToRule(parsedAfter.days) !== undefined && { remind_after_days: daysToRule(parsedAfter.days) }),
          ...('days' in parsedBefore && daysToRule(parsedBefore.days) !== undefined && { remind_before_due_days: daysToRule(parsedBefore.days) }),
        },
      })
      notify('Ping 수신자와 리마인드를 저장했습니다.')
      reload()
    })
  }
  return (
    <form onSubmit={submit} noValidate>
      <h3 className="settings-subheading">리마인드 일정</h3>
      <p className="settings-current">현재 리마인드: {afterDays.length === 0 ? 'Ping 뒤 꺼짐' : `Ping 뒤 ${describeDays(afterDays)}`} · {beforeDays.length === 0 ? '마감 전 꺼짐' : `마감 ${describeDays(beforeDays)} 전`}. 저장하면 1시간 안에 열린 회차에 적용됩니다. 칸을 비우면 그 리마인드를 끕니다.</p>
      <div className="settings-fields">
        <Field label="Ping 뒤 소명이 없으면 며칠 뒤 리마인드(일)" hint={DAYS_HINT} error={'error' in parsedAfter ? parsedAfter.error : null}>{(props) => <input {...props} className="input-compact" type="text" inputMode="numeric" aria-label="Ping 뒤 소명이 없으면 며칠 뒤 리마인드(일)" placeholder="예: 3, 7" value={after} onChange={(event) => setAfter(event.target.value)} />}</Field>
        <Field label="정산 마감 며칠 전 리마인드(일)" hint={DAYS_HINT} error={'error' in parsedBefore ? parsedBefore.error : null}>{(props) => <input {...props} className="input-compact" type="text" inputMode="numeric" aria-label="정산 마감 며칠 전 리마인드(일)" placeholder="예: 7, 3" value={before} onChange={(event) => setBefore(event.target.value)} />}</Field>
      </div>
      <h3 className="settings-subheading">조직별 수신자</h3>
      <RecipientTable memberships={settings.memberships} receive={receive} onChange={setReceive} />
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
      <div className="settings-actions">
        <button type="submit" className={dirty && !invalid ? 'btn primary' : 'btn'} disabled={save.busy || invalid || !dirty}>{save.busy ? '저장하는 중…' : 'Ping 설정 저장'}</button>
      </div>
    </form>
  )
}

/** 설정(UI-15): 갭 기준과 Ping. */
export function Settings() {
  const cycle = useCurrentCycle()
  return (
    <Page title="전사 설정" purpose="전사 모든 조직에 적용되는 갭 판단 기준과 소명 요청(Ping) 수신자·리마인드 일정을 설정합니다.">
      {cycle ? <CycleSettings cycleId={cycle.collection_cycle_id} /> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}

function CycleSettings({ cycleId }: { cycleId: string }) {
  const { userName } = useSession()
  const state = useAsync(() => Promise.all([api.gapPolicies(cycleId), api.pingSettings(cycleId)]), [cycleId])
  return (
    <Async state={state}>
      {([policy, ping]) => (
        <div className="settings-stack">
          <nav className="settings-nav" aria-label="설정 바로가기">
            <a className="btn" href="#settings-gap">갭 기준</a>
            <a className="btn" href="#settings-ping">Ping 수신자와 리마인드</a>
            <a className="btn" href="#settings-history">변경 이력</a>
          </nav>
          <section className="panel settings-section" id="settings-gap" aria-labelledby="settings-gap-title" tabIndex={-1}>
            <h2 id="settings-gap-title">갭 기준 <TermTooltip term="갭" /></h2>
            <GapPolicyForm key={policy.planned_policy?.gap_policy_id ?? 'none'} view={policy} cycleId={cycleId} reload={state.reload} />
          </section>
          <section className="panel settings-section" id="settings-ping" aria-labelledby="settings-ping-title" tabIndex={-1}>
            <h2 id="settings-ping-title">Ping 수신자와 리마인드 <TermTooltip term="Ping" /></h2>
            <PingForm key={`${policy.planned_policy?.gap_policy_id ?? 'none'}:${ping.memberships.map((m) => m.organization_member_row_version).join()}`} settings={ping} planned={policy.planned_policy} cycleId={cycleId} reload={state.reload} />
          </section>
          <section className="panel settings-section" id="settings-history" aria-labelledby="settings-history-title" tabIndex={-1}>
            <h2 id="settings-history-title">변경 이력</h2>
            {ping.audit_events.length === 0 ? <p className="muted">아직 변경 이력이 없습니다.</p> : (
              <dl className="kv">
                {ping.audit_events.map((event) => (
                  <div key={event.audit_event_id} className="settings-history-row">
                    <dt>{formatDateTime(event.audit_event_occurred_at)}</dt>
                    <dd>{event.audit_event_action === 'PING_SETTINGS_UPDATED' ? 'Ping 설정 변경' : event.audit_event_action} <span className="muted">· {userName(event.app_user_id)}</span></dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        </div>
      )}
    </Async>
  )
}
