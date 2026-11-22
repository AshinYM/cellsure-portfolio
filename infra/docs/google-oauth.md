# Google 로그인 배포 설정

CELL-133 / FR-M8-01·02의 Google 로그인 설정이다. 앱은 제공 AWS EKS의
Namespace `g1-3`에서 실행하고 Google에는 OAuth 웹 클라이언트만 등록한다.

## 인증 정보

운영 콜백은 아래 주소를 Google Auth Platform의 승인된 리디렉션 URI에 등록한다.

```text
https://g1-3.skala-gj.com/api/v1/auth/google/callback
```

인증 정보는 Git 밖에서 관리하는 Kubernetes Secret `cellsure-google-oauth`에 둔다.
실제 값과 다운로드한 JSON은 저장소·이미지·로그에 넣지 않는다.

| Secret key | 용도 |
| --- | --- |
| `GOOGLE_CLIENT_ID` | Google 웹 OAuth 클라이언트 ID |
| `GOOGLE_CLIENT_SECRET` | Google 웹 OAuth 클라이언트 비밀키 |
| `CELLSURE_INITIAL_PLANNER_EMAILS` | 최초 가입 시 경영기획 역할을 부여할 이메일 목록 |

기존 사용자의 역할은 이메일 목록 변경만으로 바뀌지 않는다. 운영에서는
`SESSION_COOKIE_SECURE=true`, `CELLSURE_DEV_USER_HEADER=false`를 사용한다.

## 백엔드 연결

[운영 백엔드 매니페스트](../k8s/product/first-release/backend.yaml)의 `env`가 이 Secret을 참조한다.
Google 로그인 구현이 포함된 이미지는 [제품의 운영 Kustomize 경로](../k8s/product/production/)에서 배포한다.

Ingress의 `/api`는 백엔드 Service로 경로를 보존해서 전달한다. 앱은
`server.forward-headers-strategy=framework`로 외부 HTTPS 주소를 인식해야 한다.
배포 뒤 `/api/v1/auth/google`의 Google 이동, callback, 세션, 최초 역할을 확인한다.
Secret 값을 갱신한 뒤 [백엔드 재시작 절차](deployment-operations.md#환경변수-설정-갱신과-백엔드-재시작)에 따라
새 Pod의 준비 상태와 실제 Google 로그인을 확인한다.
