# 디자인 / FE

디자인 시스템과 React + Vite 기반 사용자 화면을 개발하는 영역입니다.

## 담당 범위

- 화면과 공용 UI 구성
- 디자인 토큰·컴포넌트 가이드 정리
- 백엔드 API 연동
- 로딩·오류·로그인 상태 처리

**React + Vite / Node 24.22.2 LTS / npm 11.19.1**로 통일합니다. `.node-version`과 `.nvmrc`는 같은 Node 버전이며 `.npmrc`는 정확한 의존성 버전 저장과 engines 검사를 사용합니다. TypeScript 여부와 React·Vite 버전은 앱 초기 생성 때 확정합니다. 아직 실행 가능한 앱은 없습니다.

PM이 메인 FE, 인프라 담당은 보조 FE입니다. 프로젝트 생성 시 기존 README·설정 파일을 보존하고 [package 설정 조각](../infra/templates/frontend-package.fragment.json)을 실제 `package.json`에 반영합니다. 설치 후 `package-lock.json`을 함께 커밋하며 팀원과 CI는 `npm ci`로 설치합니다. 빌드 명령은 `npm run build`, 기본 결과는 `dist/`입니다.

앱 생성 후 `python3 infra/scripts/build_frontend.py`로 버전·lockfile·정의된 lint/test:ci·빌드를 검사합니다. 앱이 없거나 설정이 덜 들어오면 성공으로 처리하지 않습니다. 프론트 CI는 앱 초기 생성 전에는 빌드를 SKIPPED로 표시합니다.

Node 24.22.2를 설치한 뒤 `node --version`, `npm --version`으로 각각 `v24.22.2`, `11.19.1`을 확인합니다. nvm 사용자는 이 폴더에서 `nvm install`, `nvm use`로 `.nvmrc`를 사용할 수 있습니다. [공식 Node 배포](https://nodejs.org/en/blog/release/v24.22.2)를 사용합니다.

현재 인프라 준비를 진행한 Apple Silicon Mac에는 다른 프로젝트의 전역 Node를 바꾸지 않고 저장소의 Git 제외 경로에 Node 24.22.2를 준비했습니다. 해당 Mac에서 저장소 루트 기준으로 이번 셸에서만 사용하려면 다음과 같습니다. 다른 팀원에게 이 로컬 캐시가 있다고 가정하지 않습니다.

```sh
export PATH="$PWD/.cache/infra/node-toolchain/node-v24.22.2-darwin-arm64/bin:$PATH"
node --version
npm --version
```

API 키·비밀번호 같은 비밀값을 프론트엔드 코드나 환경변수에 넣지 않습니다. 브라우저로 전달되는 값은 사용자가 볼 수 있습니다.

[자료 보안 규칙](../docs/security.md) · [커밋 규칙](../docs/git-commit-convention.md)
