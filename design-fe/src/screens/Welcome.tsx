import { Step, Stepper } from '@astryxdesign/core/Stepper'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { Link } from 'react-router'
import mascot from '../assets/mascot.png'
import { useSession } from '../app/session'
import { Dialog, Status } from '../components/ui'
import { label, WORKFLOW } from '../domain/codes'

/** 사용 안내를 한 번 봤는지. 처음 들어오면 처음 들어온 화면 위에서 안내가 열린다. */
export const ONBOARDED_KEY = 'cellsure.onboarded'

export function hasOnboarded(): boolean {
  try {
    return localStorage.getItem(ONBOARDED_KEY) != null
  } catch {
    return true // 저장소를 막아 둔 브라우저에서는 매번 안내로 보내지 않는다.
  }
}

type Task = { title: string; text: string; to: string; link: string }

const ORG_TASKS: Task[] = [
  { title: '회신 엑셀 올리기', text: '받은 양식에 숫자를 채운 엑셀을 원장의 새 버전으로 올립니다.', to: '/upload', link: '파일 업로드 열기' },
  { title: '읽힌 숫자 확인하기', text: '올린 엑셀이 어떤 숫자로 읽혔는지, 사람이 봐야 할 칸(확인 필요)이 있는지 봅니다.', to: '/submissions', link: '제출 현황에서 버전 열기' },
  { title: '달라진 칸에 소명 쓰기', text: '기준 초과 갭이 있으면 소명 전이 됩니다. 갭 칸을 묶어 왜 달라졌는지 적습니다.', to: '/submissions', link: '제출 현황에서 소명 작성' },
  { title: '검토 요청하기', text: '기준 초과 갭에 소명을 모두 붙여 요청하면 검토 큐로 갑니다(0건이면 바로 진입). 반려되면 소명을 보완해 재요청하거나, 엑셀 수정이 필요하면 새 버전을 올립니다.', to: '/submissions', link: '진행 상태 보기' },
]

const PLANNING_TASKS: Task[] = [
  { title: '제출 현황 보기', text: '검토 큐에 들어온 제출과 소명 전인 조직을 구분해 봅니다. 소명이 늦으면 Ping으로 요청합니다.', to: '/submissions', link: '제출 현황 열기' },
  { title: '갭과 소명 검토하기', text: '검토 큐에 있는 제출의 갭과 소명을 읽고, 파일 전체를 승인하거나 반려합니다.', to: '/submissions', link: '검토할 제출 찾기' },
  { title: '전사 집계 보기', text: '승인된 숫자만 합치고 Contingency를 더해 지금 시점의 전사 추정을 봅니다.', to: '/aggregates', link: '전사 집계 열기' },
  { title: '시점별로 비교하기', text: '집계를 시나리오로 저장해 두고, 두 시점에서 무엇이 달라졌는지 비교합니다.', to: '/scenarios', link: '시나리오 열기' },
]

const TERMS: Array<[term: string, meaning: string]> = [
  ['원장', '조직 + 양식 + 경영계획 연도로 정해지는 한 묶음입니다. 회신 파일은 이 원장에 버전으로 쌓입니다.'],
  ['버전', '원장에 올린 회신 파일 하나입니다. 숫자가 틀렸으면 화면에서 고치지 않고 새 버전을 올립니다.'],
  ['현재 반영 버전', '그 원장에서 가장 최근에 승인된 버전입니다. 전사 집계에 쓰이고, 다음 업로드의 비교 기준이 됩니다.'],
  ['갭', '설정한 기준을 넘게 달라진 칸입니다. 연초 계획과 견주면 계획 대비 갭, 직전 승인본의 추정과 견주면 추정 변경 갭입니다.'],
  ['확인 필요', '오타로 보이는 값처럼 사람이 한 번 봐야 하는 칸입니다. 갭이 아니며 승인을 막지 않습니다.'],
  ['소명', '조직 담당자가 갭 셀을 묶어 적는 이유입니다. 경영기획은 원문을 그대로 두고 소명 정리본을 따로 남깁니다.'],
  ['소명 전', '기준 초과 갭이 있는 월별 버전의 검토 요청 전 단계입니다. 조직이 소명을 쓰는 중이며 검토 요청 뒤에는 읽기 전용이 됩니다.'],
  ['검토 큐', '경영기획이 승인·반려할 검토 대기 대상입니다. 기준 초과 갭에 소명을 모두 붙여 검토를 요청하거나 기준 초과 갭이 0건이면(기준선 포함) 들어갑니다.'],
  ['Ping', '소명이 늦을 때 경영기획이 조직의 책임 정·부에게 보내는 소명 요청 메일입니다.'],
  ['Contingency', '조직 추정과 따로 관리하는 전사 조정 금액입니다. 승인 없이 전사 집계에 바로 반영됩니다.'],
  ['시나리오', '어느 시점의 전사 집계(쓰인 승인 버전과 Contingency)를 이름 붙여 저장한 것입니다.'],
]

function ReadingGuide() {
  return (
    <div className="two-col">
      <dl className="read" aria-label="격자 표식">
        <dt><span className="swatch plan"><span className="mark">계</span> 120</span></dt><dd>연초 계획과 다른 칸(계획 대비 갭). 빗금 무늬.</dd>
        <dt><span className="swatch est"><span className="mark">추</span> 120</span></dt><dd>직전 승인본과 다른 칸(추정 변경 갭). 점 무늬.</dd>
        <dt><span className="swatch check"><span className="mark">!</span> 3O</span></dt><dd>확인 필요. 점선 테두리이며 소명 대상이 아닙니다.</dd>
        <dt><span className="swatch"><span className="mark neutral">소</span> 260</span></dt><dd>소명이 연결된 칸.</dd>
        <dt><span className="swatch hl"><span className="mark on">◆</span> 260</span></dt><dd>오른쪽에서 고른 소명에 묶인 칸.</dd>
      </dl>
      <dl className="read" aria-label="버전 상태">
        <dt><Status status={WORKFLOW.PENDING} /></dt><dd>소명 전(조직 작성) 또는 검토 큐(경영기획 판단 대기) 상태입니다.</dd>
        <dt><Status status={WORKFLOW.APPROVED} /></dt><dd>승인되어 전사 집계에 반영됩니다.</dd>
        <dt><Status status={WORKFLOW.REJECTED} /></dt><dd>반려되었습니다. 사유를 보고 소명을 보완해 검토를 재요청하고, 엑셀을 고쳐야 하면 새 버전을 올립니다.</dd>
        <dt><Status status={WORKFLOW.SUPERSEDED} /></dt><dd>검토 전에 새 파일이 올라와 기록으로만 남았습니다.</dd>
        <dt><Status status={null} hasVersion={false} /></dt><dd>이번 회차에 아직 파일을 내지 않았습니다.</dd>
      </dl>
    </div>
  )
}

const STEP_NAMES = ['서비스 소개', '내가 할 일', '화면 읽는 법', '용어']

type StepProps = { headingRef: RefObject<HTMLHeadingElement | null>; onClose: () => void }

function IntroStep({ headingRef }: StepProps) {
  const { identity, isPlanning, orgName } = useSession()
  const scope = isPlanning ? '전체 조직의 제출을 검토하고 전사 추정을 관리합니다' : `${identity.memberships.filter((m) => m.organization_member_active).map((m) => orgName(m.organization_id)).join(', ')}의 파일을 올리고 소명을 씁니다`
  return (
    <header className="hero">
      <div>
        <h3 ref={headingRef} tabIndex={-1}>엑셀의 숫자가 어디서 왔고<br />왜 달라졌는지 끝까지 잇습니다</h3>
        <p>회신 엑셀의 숫자를 읽어 계획·승인본과 달라진 칸을 찾고, 그 이유(소명)와 승인, 전사 추정까지 한곳에서 이어 갑니다.</p>
        <p className="who">{identity.user.app_user_display_name}님은 {label(identity.user.app_user_role)}입니다. {scope}.</p>
      </div>
      <img src={mascot} alt="" width="200" height="131" />
    </header>
  )
}

function TasksStep({ headingRef, onClose }: StepProps) {
  const { identity, isPlanning } = useSession()
  return (
    <section className="section">
      <h3 ref={headingRef} tabIndex={-1}>내가 할 일<small>{label(identity.user.app_user_role)}의 순서입니다</small></h3>
      <ol className="steps">
        {(isPlanning ? PLANNING_TASKS : ORG_TASKS).map((task) => (
          <li key={task.title}>
            <h4>{task.title}</h4>
            <p>{task.text}</p>
            <Link to={task.to} onClick={onClose}>{task.link} →</Link>
          </li>
        ))}
      </ol>
    </section>
  )
}

function ReadingStep({ headingRef }: StepProps) {
  return (
    <section className="section">
      <h3 ref={headingRef} tabIndex={-1}>화면 읽는 법<small>색만이 아니라 무늬와 글자 표식으로 구분합니다</small></h3>
      <ReadingGuide />
    </section>
  )
}

function TermsStep({ headingRef }: StepProps) {
  return (
    <section className="section">
      <h3 ref={headingRef} tabIndex={-1}>용어</h3>
      <dl className="terms">
        {TERMS.map(([term, meaning]) => <div key={term}><dt>{term}</dt><dd>{meaning}</dd></div>)}
      </dl>
    </section>
  )
}

const STEPS = [IntroStep, TasksStep, ReadingStep, TermsStep]

export function Welcome({ onClose }: { onClose: () => void }) {
  const [step, setStep] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const isLast = step === STEP_NAMES.length - 1
  const CurrentStep = STEPS[step]
  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
  }, [step])
  return (
    <Dialog title="사용 안내" className="welcome" onClose={onClose} cancelLabel={isLast ? null : '닫기'} actions={<>
      {step > 0 && <button type="button" className="btn" onClick={() => setStep(step - 1)}>이전</button>}
      {isLast
        ? <button type="button" className="btn primary" onClick={onClose}>완료</button>
        : <button type="button" className="btn primary" onClick={() => setStep(step + 1)}>다음</button>}
    </>}>
      <Stepper activeStep={step} label="사용 안내 단계" onStepClick={setStep} horizontalOptions={{ minimumStepWidth: 112, collapsedVariant: 'withLabel' }}>
        {STEP_NAMES.map((name, index) => <Step key={name} step={index} label={name} />)}
      </Stepper>
      <CurrentStep headingRef={heading} onClose={onClose} />
    </Dialog>
  )
}
