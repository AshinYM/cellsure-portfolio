// tsconfig가 @types/node 없이 vite/client만 쓰므로, 시험이 쓰는 readFileSync만 선언한다.
declare module 'node:fs' {
  export function readFileSync(path: string, encoding: 'utf8'): string
}
