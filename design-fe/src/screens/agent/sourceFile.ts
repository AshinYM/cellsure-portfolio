import { useEffect, useState } from 'react'
import { api } from '../../api/endpoints'
import type * as S from '../../api/schema'

/**
 * 출처 줄의 근거 ID(`reason-<소명 ID>-<계정>`, 분석 QnA #715)로 업로드 원본 파일명을 찾는다.
 * 소명 ID → 회차 소명 목록(API-GP-06, 검토 대기 제출본 포함)의 document_version_id → 원장 계보의 file_asset_original_name.
 * 같은 회차·버전은 화면 전체에서 한 번만 부른다. 찾지 못하면 null(출처 문구만 보인다). S3 키는 쓰지 않는다.
 */
const reasonCache = new Map<string, Promise<readonly S.Reason[]>>()
let fileCache = new Map<string, Promise<string | null>>()

function cycleReasons(cycleId: string): Promise<readonly S.Reason[]> {
  const known = reasonCache.get(cycleId)
  if (known) return known
  const pending = api.gapAnalysisReasons(cycleId).then((views) => views.map((view) => view.reason)).catch((error: unknown) => {
    // 경영기획이 아니거나 회차가 없으면 파일명 없이 출처 문구만 보인다. 원인은 개발 콘솔에 남긴다.
    console.warn('출처 소명 목록을 읽지 못했습니다.', cycleId, error)
    return []
  })
  reasonCache.set(cycleId, pending)
  return pending
}

function versionFileName(versionId: string, cache: typeof fileCache): Promise<string | null> {
  const known = cache.get(versionId)
  if (known) return known
  const pending = (async () => {
    const { version } = await api.recognition(versionId)
    const lineage = await api.lineage(version.ledger_id)
    return lineage.files.find((file) => file.file_asset_id === version.file_asset_id)?.file_asset_original_name ?? null
  })().catch((error: unknown) => {
    console.warn('출처 파일명을 찾지 못했습니다.', versionId, error)
    return null
  })
  cache.set(versionId, pending)
  return pending
}

/** 근거 ID가 가리키는 소명. 운영 소명 ID는 숫자라 `reason-41-…`, 목 서버는 `reason-reason-3-…`이므로 알려진 ID 중 가장 긴 접두어로 고른다. */
function reasonOf(reasons: readonly S.Reason[], docId: string): S.Reason | undefined {
  return reasons.filter((reason) => docId.startsWith(`reason-${reason.gap_reason_id}-`))
    .sort((a, b) => b.gap_reason_id.length - a.gap_reason_id.length)[0]
}

export async function sourceFileName(cycleId: string, docId: string): Promise<string | null> {
  const files = fileCache
  const reason = reasonOf(await cycleReasons(cycleId), docId)
  return reason ? versionFileName(reason.document_version_id, files) : null
}

/** 이전 접근 범위의 조회가 끝나도 새 캐시에 방금 조회한 이름을 넣지 않는다. */
export function clearSourceFileCache(): void {
  reasonCache.clear()
  fileCache = new Map()
}

/** 근거 ID들이 가리키는 업로드 파일명. 같은 파일은 한 번만, 처음 나온 순서대로 돌려준다. */
export function useSourceFiles(cycleId: string | null, docIds: readonly string[]): string[] {
  const key = cycleId && docIds.length > 0 ? `${cycleId}\n${docIds.join('\n')}` : ''
  const [found, setFound] = useState<{ key: string; names: string[] }>({ key: '', names: [] })
  useEffect(() => {
    if (!key || !cycleId) return
    let alive = true
    void Promise.all(docIds.map((docId) => sourceFileName(cycleId, docId))).then((names) => {
      const unique = [...new Set(names.filter((name): name is string => Boolean(name)))]
      if (alive) setFound({ key, names: unique })
    })
    return () => { alive = false }
    // key가 cycleId·docIds를 모두 담는다.
  }, [key])
  return found.key === key ? found.names : []
}
