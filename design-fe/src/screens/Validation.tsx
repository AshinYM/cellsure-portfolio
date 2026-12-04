import { useId } from 'react'
import { Link } from 'react-router'
import { api } from '../api/endpoints'
import type { Ledger, Metric, Version } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Banner, Empty, Page } from '../components/ui'
import { label } from '../domain/codes'
import { formatAmount, formatDateTime, formatRate, ledgerLabel } from '../domain/format'

/** 측정 상태(API-QA-01). 사례 없음·미측정은 비율이 없으니 0%로 보이지 않게 상태로 구분한다. */
const STATUS: Record<string, string> = { measured: '측정', no_case: '사례 없음', unmeasured: '미측정', reference: '참고' }

const DATASET_LABELS: Record<string, string> = {
  S02_연간60: '첨부1 연간 5개 조직 검증 세트',
  S03_첨부2: '첨부2 자회사 검증 세트',
  S03_첨부3: '첨부3 투자비 검증 세트',
  G01_경계1: '경계 월 판별 검증 세트',
}

function datasetDisplayName(datasetId: string): string {
  return DATASET_LABELS[datasetId] ?? datasetId
}

/** 내부 문서 번호·개발 클래스명·영문 enum을 현업이 읽을 수 있는 표현으로 정리한다(G-41). */
function formatNote(note: string | null): string {
  if (!note) return '—'
  return note
    .replace(/D-08 공식 인식률 분모 기준은 첨부1\(OpEx·매출\) 전용이라 unmeasured로 둠\.?\s*/g, '공식 인식률 기준은 첨부1(OpEx·매출) 전용이라 미측정으로 둡니다. ')
    .replace(/참고:\s*BE\s+Attachment\d+Reader\s+후보 칸 기준/g, '참고: 양식 판독 기준')
    .replace(/분모는 2026-11-19 확정\(D-08\),\s*BE 후보 칸 수정 반영 후 재측정 대기\./g, '공식 분모 기준 확정 후 재측정 대기 중입니다.')
    .replace(/\(수정 반영 후 기준,\s*덤프\s*[\d,]+칸에서[^)]*\)/g, '')
    .replace(/BE 후보 칸 수/g, '시스템 후보 칸 수')
    .replace(/,\s*SR-M\d+/g, '')
    .replace(/S02에서 만들지 않은/g, '검증 세트에 포함되지 않은')
    .replace(/BE 보고 인식률과 분모가 달라 수치가 다를 수 있다/g, '제출 화면의 인식률과 분모 기준이 달라 수치가 다를 수 있습니다.')
    .replace(/\bunmeasured\b/g, '미측정')
    .replace(/\bD-08\b/g, '공식 기준')
    .replace(/\bBE\s+Attachment\d+Reader\b/g, '양식 판독기')
    .replace(/\bAttachment\d+Reader\b/g, '양식 판독기')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

const formatCount = (value: number | null | undefined) => (value == null ? '—' : formatAmount(String(value)))

type FileGroup = { key: string; datasetId: string; templateId: string | null; versionId: string | null; history: Metric[] }

const newestFirst = (a: Metric, b: Metric) => Date.parse(b.measured_at) - Date.parse(a.measured_at)
const METRIC_ORDER: Record<Metric['metric_name'], number> = {
  recognition_rate: 0, read_accuracy: 1, unit_conversion_accuracy: 2, negative_conversion_accuracy: 3,
}
const byMetric = (a: Metric, b: Metric) => METRIC_ORDER[a.metric_name] - METRIC_ORDER[b.metric_name] || newestFirst(a, b)

function groupBy<Item, Key>(items: readonly Item[], keyOf: (item: Item) => Key) {
  const groups = new Map<Key, Item[]>()
  for (const item of items) {
    const key = keyOf(item)
    groups.set(key, [...(groups.get(key) ?? []), item])
  }
  return groups
}

/** 측정한 파일(세트 + 문서 버전)별로 묶고, 묶음 순서는 최근 측정 순이다. */
function groupByFile(metrics: readonly Metric[]): FileGroup[] {
  const groups = groupBy(metrics, (metric) => `${metric.dataset_id}|${metric.document_version_id ?? ''}`)
  return [...groups.entries()]
    .map(([key, items]) => {
      const history = items.toSorted(newestFirst)
      return { key, datasetId: history[0].dataset_id, templateId: history[0].template_id, versionId: history[0].document_version_id, history }
    })
    .toSorted((a, b) => newestFirst(a.history[0], b.history[0]))
}

function Ratio({ metric }: { metric: Metric }) {
  if (metric.ratio == null) return <>—</>
  return <span className="validation-ratio"><span className="meter" aria-hidden="true"><i style={{ width: `${Number(metric.ratio) * 100}%` }} /></span><span>{formatRate(metric.ratio)}</span></span>
}

function FileHistory({ group, templateName }: { group: FileGroup; templateName: (id: string | null) => string }) {
  const headingId = useId()
  const displayTitle = datasetDisplayName(group.datasetId)
  return (
    <section className="panel validation-file" aria-labelledby={headingId}>
      <header className="validation-file-head">
        <h5 id={headingId}>{displayTitle}</h5>
        <p className="muted">
          <span>{templateName(group.templateId)}</span> · {group.versionId ? <Link to={`/versions/${group.versionId}/recognition`}>측정한 파일 열기</Link> : <span>파일 미연결</span>}
        </p>
      </header>
      <p className="validation-scroll-hint muted">좌우로 스크롤해 상태·설명·측정 시각 열을 확인하세요.</p>
      <div className="table-wrap validation-table-wrap" tabIndex={0} role="region" aria-label={`${displayTitle} 검증 지표`}>
        <table className="data validation-table">
          <colgroup>
            <col className="col-metric" />
            <col className="col-ratio" />
            <col className="col-num" />
            <col className="col-den" />
            <col className="col-status" />
            <col className="col-note" />
            <col className="col-at" />
          </colgroup>
          <thead><tr><th>지표</th><th className="num">비율</th><th className="num">맞은 칸</th><th className="num">전체 칸</th><th>상태</th><th>설명</th><th>측정 시각</th></tr></thead>
          <tbody>
            {group.history.toSorted(byMetric).map((m) => (
              <tr key={`${m.metric_name}-${m.measured_at}`}>
                <th scope="row">{label(m.metric_name)}</th>
                <td className="num strong"><Ratio metric={m} /></td>
                <td className="num">{formatCount(m.numerator)}</td>
                <td className="num">{formatCount(m.denominator)}</td>
                <td><span className={m.status === 'measured' ? 'tag ok' : 'tag'}>{STATUS[m.status] ?? m.status}</span></td>
                <td className="muted wrap">{formatNote(m.note)}</td>
                <td className="validation-measured-at">{formatDateTime(m.measured_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

type LinkedFile = FileGroup & { ledger?: Ledger; version?: Version }

async function loadValidationFiles(): Promise<LinkedFile[]> {
  const files = groupByFile(await api.validationResults())
  const versionIds = [...new Set(files.flatMap((file) => file.versionId ? [file.versionId] : []))]
  if (versionIds.length === 0) return files

  const [ledgerResult, ...recognitions] = await Promise.allSettled([
    api.ledgers(),
    ...versionIds.map((id) => api.recognition(id)),
  ] as const)
  const ledgers = ledgerResult.status === 'fulfilled' ? new Map(ledgerResult.value.map((ledger) => [ledger.ledger_id, ledger])) : new Map<string, Ledger>()
  const versions = new Map(recognitions.flatMap((result) => result.status === 'fulfilled' ? [[result.value.version.document_version_id, result.value.version] as const] : []))
  return files.map((file) => {
    const version = file.versionId ? versions.get(file.versionId) : undefined
    return { ...file, version, ledger: version ? ledgers.get(version.ledger_id) : undefined }
  })
}

function LedgerHistory({ files, name, templateName }: {
  files: LinkedFile[]; name: string; templateName: (id: string | null) => string
}) {
  const byVersion = groupBy(files, (file) => file.versionId)
  return (
    <section className="validation-group" aria-label={name}>
      <h3>{name}</h3>
      {[...byVersion.entries()].map(([id, group]) => {
        const number = group[0].version?.document_version_version_no
        const heading = number != null ? `버전 v${number}` : id ? '버전 확인 필요' : '버전 미연결'
        return (
          <section className="validation-group" key={id} aria-label={heading}>
            <h4>{heading}</h4>
            <div className="validation-files">
              {group.map((file) => <FileHistory key={file.key} group={file} templateName={templateName} />)}
            </div>
          </section>
        )
      })}
    </section>
  )
}

function ValidationHistory({ files, orgName, templateName }: {
  files: LinkedFile[]; orgName: (id: string) => string; templateName: (id: string | null) => string
}) {
  const byOrg = groupBy(files, (file) => file.ledger?.organization_id ?? (file.versionId ? '확인 필요' : '미연결'))
  return (
    <div className="validation-files">
      {files.some((file) => file.versionId && !file.ledger) && <Banner tone="info">일부 측정 기록의 조직·원장 연결 정보를 확인하지 못했습니다.</Banner>}
      {[...byOrg.entries()].map(([id, group]) => {
        const name = group[0].ledger ? orgName(id) : `조직 ${id}`
        return (
          <section className="validation-group" aria-label={name} key={id}>
            <h2>{name}</h2>
            {[...groupBy(group, (file) => file.ledger?.ledger_id).entries()].map(([ledgerId, entries]) => (
              <LedgerHistory
                key={ledgerId}
                name={(entries[0].ledger && ledgerLabel(entries[0].ledger.ledger_name)) ?? (entries[0].versionId ? '원장 확인 필요' : '원장 미연결')}
                files={entries}
                templateName={templateName}
              />
            ))}
          </section>
        )
      })}
    </div>
  )
}

/** 검증 결과(UI-08). 연결 가능한 측정 기록을 조직·원장·버전으로 묶는다. */
export function Validation() {
  const { templates, orgName } = useSession()
  const state = useAsync(loadValidationFiles, [])
  const templateName = (id: string | null) => templates.find((t) => t.template_id === id)?.template_name ?? (id ? id : '양식 미연결')
  return (
    <Page
      title="검증 결과"
      context="합성 데이터 인식 품질 측정 기록"
      actions={<Link className="btn" to="/submissions">제출본 인식 결과 보기</Link>}
    >
      <Async state={state}>
        {(files) => files.length
          ? <ValidationHistory files={files} orgName={orgName} templateName={templateName} />
          : <Empty title="측정 기록이 없습니다" />}
      </Async>
    </Page>
  )
}
