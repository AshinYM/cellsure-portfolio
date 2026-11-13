/** 서버에서 받은 파일을 브라우저 내려받기로 넘긴다. */
export function saveBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  // 저장이 시작되기 전에 주소를 풀면 일부 브라우저에서 내려받기가 끊긴다.
  setTimeout(() => URL.revokeObjectURL(url), 1_000)
}
