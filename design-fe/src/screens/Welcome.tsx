import { Step, Stepper } from '@astryxdesign/core/Stepper'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router'
import mascot from '../assets/mascot.png'
import { useSession } from '../app/session'
import { Status } from '../components/ui'
import { label, WORKFLOW } from '../domain/codes'

/** 사용 안내를 한 번 봤는지. 처음 들어오면 어느 주소든 이 화면부터 보이고, 그 뒤로는 업무 홈이 첫 화면이다. */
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
  { title: '달라진 칸에 소명 쓰기', text: '계획이나 승인본과 달라진 칸(갭)을 묶어 왜 달라졌는지 적습니다.', to: '/submissions', link: '제출 현황에서 소명 작성' },
  { title: '검토 요청하기', text: '경영기획이 읽고 승인하거나 반려합니다. 반려되면 엑셀을 고쳐 새 버전으로 올립니다.', to: '/submissions', link: '진행 상태 보기' },
]

const PLANNING_TASKS: Task[] = [
  { title: '제출 현황 보기', text: '어느 조직이 냈는지, 검토를 기다리는 제출이 몇 건인지 봅니다. 소명이 늦으면 Ping으로 요청합니다.', to: '/submissions', link: '제출 현황 열기' },
  { title: '갭과 소명 검토하기', text: '달라진 칸과 조직의 소명을 읽고, 파일 전체를 승인하거나 반려합니다.', to: '/submissions', link: '검토할 제출 찾기' },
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
        <dt><Status status={WORKFLOW.PENDING} /></dt><dd>올렸고, 경영기획의 판단을 기다립니다.</dd>
        <dt><Status status={WORKFLOW.APPROVED} /></dt><dd>승인되어 전사 집계에 반영됩니다.</dd>
        <dt><Status status={WORKFLOW.REJECTED} /></dt><dd>반려되었습니다. 사유를 보고 새 버전을 올립니다.</dd>
        <dt><Status status={WORKFLOW.SUPERSEDED} /></dt><dd>검토 전에 새 파일이 올라와 기록으로만 남았습니다.</dd>
        <dt><Status status={null} hasVersion={false} /></dt><dd>이번 회차에 아직 파일을 내지 않았습니다.</dd>
      </dl>
    </div>
  )
}

const STEP_NAMES = ['서비스 소개', '내가 할 일', '화면 읽는 법', '용어']
const HOME = '/home'

/** 안내를 마치고 갈 곳. 처음 들어오려던 앱 안의 주소가 있으면 그곳, 없으면 업무 홈이다. */
function destinationOf(state: unknown): string {
  const from = (state as { from?: unknown } | null)?.from
  return typeof from === 'string' && from.startsWith('/') && !from.startsWith('//') && from !== '/' ? from : HOME
}

/**
 * 사용 안내(온보딩). 서비스가 무엇인지 → 내 역할로 무엇을 어떤 순서로 하는지 → 화면의 표식과 상태 → 용어, 네 단계로 넘겨 본다.
 * 단계 표시를 눌러 바로 건너갈 수 있고, 단계가 바뀌면 제목으로 초점을 옮겨 낭독기가 새 단계를 읽는다.
 */
export function Welcome() {
  const { identity, isPlanning, orgName } = useSession()
  const [step, setStep] = useState(0)
  const destination = destinationOf(useLocation().state)
  const heading = useRef<HTMLHeadingElement>(null)
  const isLast = step === STEP_NAMES.length - 1
  const scope = isPlanning ? '전체 조직의 제출을 검토하고 전사 추정을 관리합니다' : `${identity.memberships.filter((m) => m.organization_member_active).map((m) => orgName(m.organization_id)).join(', ')}의 파일을 올리고 소명을 씁니다`
  useEffect(() => {
    document.title = '사용 안내 · CellSure'
    try {
      localStorage.setItem(ONBOARDED_KEY, '1')
    } catch {
      // 저장하지 못하면 다음에도 안내가 먼저 보일 뿐이다.
    }
  }, [])
  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
  }, [step])
  return (
    <div className="main welcome">
      <Stepper activeStep={step} label="사용 안내 단계" onStepClick={setStep}>
        {STEP_NAMES.map((name, index) => <Step key={name} step={index} label={name} />)}
      </Stepper>

      {step === 0 && (
        <header className="hero">
          <div>
            <p className="eyebrow">CellSure 사용 안내</p>
            <h1 ref={heading} tabIndex={-1}>엑셀의 숫자가 어디서 왔고<br />왜 달라졌는지 끝까지 잇습니다</h1>
            <p>회신 엑셀의 숫자를 읽어 계획·승인본과 달라진 칸을 찾고, 그 이유(소명)와 승인, 전사 추정까지 한곳에서 이어 갑니다.</p>
            <p className="who">{identity.user.app_user_display_name}님은 {label(identity.user.app_user_role)}입니다. {scope}.</p>
          </div>
          <img src={mascot} alt="" width="200" height="131" />
        </header>
      )}

      {step === 1 && (
        <section className="section">
          <h1 ref={heading} tabIndex={-1}>내가 할 일<small>{label(identity.user.app_user_role)}의 순서입니다</small></h1>
          <ol className="steps">
            {(isPlanning ? PLANNING_TASKS : ORG_TASKS).map((task) => (
              <li key={task.title}>
                <h3>{task.title}</h3>
                <p>{task.text}</p>
                <Link to={task.to}>{task.link} →</Link>
              </li>
            ))}
          </ol>
        </section>
      )}

      {step === 2 && (
        <section className="section">
          <h1 ref={heading} tabIndex={-1}>화면 읽는 법<small>색만이 아니라 무늬와 글자 표식으로 구분합니다</small></h1>
          <ReadingGuide />
        </section>
      )}

      {step === 3 && (
        <section className="section">
          <h1 ref={heading} tabIndex={-1}>용어</h1>
          <dl className="terms">
            {TERMS.map(([term, meaning]) => <div key={term}><dt>{term}</dt><dd>{meaning}</dd></div>)}
          </dl>
        </section>
      )}

      <div className="wizard-nav">
        {!isLast && <Link className="btn quiet" to={destination}>건너뛰기</Link>}
        {step > 0 && <button type="button" className="btn" onClick={() => setStep(step - 1)}>이전</button>}
        {isLast
          ? <Link className="btn primary" to={destination}>{destination === HOME ? '업무 홈으로 시작하기' : '보려던 화면으로 시작하기'}</Link>
          : <button type="button" className="btn primary" onClick={() => setStep(step + 1)}>다음</button>}
      </div>
    </div>
  )
}
