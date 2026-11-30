// tsconfig가 @types/node 없이 vite/client만 쓰므로, 시험이 쓰는 Node 기능만 선언한다.
declare module 'node:fs' {
  export function readFileSync(path: string, encoding: 'utf8'): string
}

// vitest가 채워 주는 시험 파일 폴더. 시험을 어느 폴더에서 실행해도 BE 파일 경로가 같도록 쓴다.
interface ImportMeta {
  readonly dirname: string
}
