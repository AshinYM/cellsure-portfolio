# 결함 조치 기록 — infra

작성 규칙과 양식은 [README](README.md)를 따릅니다. 새 기록은 이 파일 맨 아래에 이어 붙입니다.

## 2026-11-09 · Infra · PostgreSQL Pod가 arm64 이미지라 EKS 노드에서 기동 실패
- 관련 ID: PR #8, 커밋 fa2a269 (소급 기록, 출처: 커밋 fa2a269 diff. PR 본문은 비어 있음)
- 발생 현상: ArgoCD 앱과 PVC는 만들어졌지만 PostgreSQL Pod가 EKS amd64 노드에서 시작하지 못함. Apple Silicon에서 `--platform linux/amd64`로 pull해도 로컬 이미지가 arm64를 가리킨 채 Harbor로 올라감
- 대상: `infra/k8s/postgres/statefulset.yaml`, Harbor `postgres` 이미지, `docs/postgres-ownership-guide.md`
- 목적: 클러스터에서 앱용 PostgreSQL 기동
- 원래 의도한 결과: amd64 이미지로 정상 기동
- 해결방법 제안: 공식 이미지의 amd64 전용 manifest digest로 받아 별도 태그로 올리고 매니페스트를 digest에 고정
- 실제 해결방법: `17.11-amd64` 태그와 amd64 digest로 교체, 안내 문서에 digest 확인 절차 추가
- 검증 결과: 기록 없음(당시 문서에 "정상 기동·앱 연결 검증은 남아 있음"으로 적힘)

## 2026-11-09 · Infra · 배포 워크플로의 argocd 다운로드가 릴리스 URL 게이트웨이 오류로 실패
- 관련 ID: 커밋 b0b0487 (소급 기록, 출처: 커밋 b0b0487 diff)
- 발생 현상: `hello-deploy.yml`에서 GitHub 릴리스 URL로 argocd CLI를 `curl` 다운로드할 때 게이트웨이 오류로 실패
- 대상: `.github/workflows/hello-deploy.yml`
- 목적: 배포 job에서 argocd CLI 준비
- 원래 의도한 결과: 정해진 버전(v3.6.1 linux-amd64)을 안정적으로 내려받음
- 해결방법 제안: 릴리스 URL 대신 GitHub API의 릴리스 자산 다운로드 사용
- 실제 해결방법: `gh api`로 공식 릴리스 자산 ID를 받도록 변경, `GH_TOKEN` 지정
- 검증 결과: 기록 없음

## 2026-11-12 · Infra · 백엔드 CI가 잘못된 경로를 봐 빌드·테스트를 건너뜀
- 관련 ID: PR #46 (소급 기록, 출처: PR #46)
- 발생 현상: 백엔드는 `be/cellsure/`에 있는데 CI가 `be/`에서 프로젝트를 찾아 빌드·테스트를 SKIPPED로 처리하고 성공으로 보임
- 대상: `.github/workflows/backend.yml`, `infra/scripts/build_backend.py`
- 목적: PR마다 백엔드 테스트·bootJar·런타임 이미지 빌드 실행
- 원래 의도한 결과: 실제 프로젝트에서 테스트하고, 파일 누락·테스트 실패는 실패로 표시
- 해결방법 제안: 경로를 `be/cellsure/`로 고치고 건너뛰기 단계를 없애며, DB 통합 테스트용 임시 PostgreSQL 서비스 연결
- 실제 해결방법: 제안대로 수정. 잘못된 경로·테스트 실패·이미지 패키징 회귀 테스트 3개 추가
- 검증 결과: Python 회귀 테스트 3개 통과, 임시 PostgreSQL에서 `clean test bootJar` 테스트 17개 실패·SKIPPED 0, Docker 이미지 빌드 성공

## 2026-11-12 · Infra · CI 임시 DB 포트 값을 job 수준에서 읽지 못함
- 관련 ID: 커밋 90ffde5 (소급 기록, 출처: 커밋 90ffde5 diff)
- 발생 현상: `DB_PORT: ${{ job.services.postgres.ports[5432] }}`를 job 수준 `env`에 두어, 서비스 포트가 정해지기 전이라 값을 읽지 못함
- 대상: `.github/workflows/backend.yml`
- 목적: 테스트가 CI 임시 PostgreSQL 포트로 접속
- 원래 의도한 결과: 테스트 단계에서 할당된 포트가 `DB_PORT`로 전달됨
- 해결방법 제안: 해당 값을 step 수준 `env`로 옮김
- 실제 해결방법: 제안대로 수정
- 검증 결과: 기록 없음

## 2026-11-16 · Infra · 동기화 확인 훅이 뚫리거나 잘못 막음
- 관련 ID: 커밋 e8340eb, PR #81 (소급 기록, 출처: 커밋 e8340eb, PR #81, PM 세션 기록 11/11)
- 발생 현상: PM 보고(11/11) "아무도 저장소를 건든 적이 없는데 왜 자꾸 sync 경고가 뜨냐". 조사 결과 내용이 같은 병합 커밋 차이로 반복 차단, 파트 기준 누락이 있었고, 반대로 저장소 밖 cwd·원격 조회 실패·무관한 질문이나 빈 답변으로 게이트가 풀리는 경우, `/clear`·fork 뒤 첫 도구가 막히는 경우, 자동 제목 커밋의 AI 서명 검사 누락도 확인
- 대상: `.githooks/check-sync`, `.githooks/commit-msg`, `.claude/settings.json`
- 목적: 원격에 새 변경이 있을 때만 사람에게 묻고, 답을 받기 전에는 작업을 막음
- 원래 의도한 결과: 실제로 뒤처졌을 때만 경고·차단하고, `동기화` 답변으로만 풀림
- 해결방법 제안: 파트 기준·추적 원격 브랜치를 비교하고 내용이 같은 차이는 제외, 세션별 검사 상태·답변을 Git 내부 파일에 남김
- 실제 해결방법: 제안대로 수정. SessionStart matcher를 `startup|resume|clear|compact|fork`로 넓힘. 답변은 원격 ref·커밋별로 유지하고 10분마다 재조회
- 검증 결과: `python3 -m unittest discover -s .githooks/tests` 69개(e8340eb)·73개(#81) 통과, `.claude/settings.json` 파싱 통과

## 2026-11-20 · Infra · 운영 이미지가 지원 종료 Alpine을 써 Critical·High 취약점 다수
- 관련 ID: CELL-24, PR #195 (소급 기록, 출처: PR #195)
- 발생 현상: 운영 FE nginx 베이스가 지원 종료된 Alpine. Trivy 검사에서 FE Critical 2건·High 52건, BE High 1건. FE 문서 응답에 브라우저 보호 헤더 없음
- 대상: `infra/containers` FE·BE 런타임 이미지, nginx 설정
- 목적: 운영 이미지의 알려진 취약점 제거와 기본 보안 헤더 적용
- 원래 의도한 결과: Critical·High 0건, CSP·프레임 차단·MIME 스니핑 방지 적용
- 해결방법 제안: FE는 nginx 1.30.7 Alpine slim 공식 digest, BE는 패치된 Temurin JRE digest로 교체
- 실제 해결방법: 제안대로 교체하고 보안 헤더 적용. digest별 취약점 검사 절차를 문서에 추가
- 검증 결과: linux/amd64 재빌드 후 Trivy Critical·High 0건, FE 195개·BE 413개(8개 건너뜀)·인프라 74개 테스트 통과, 로그인 화면 CSP 오류 없음

## 2026-11-23 · Infra · 캠퍼스 배포 워크플로가 팀 Apple Silicon 맥에서 실행되지 않음
- 관련 ID: CELL-24, CELL-123, PR #228 (소급 기록, 출처: PR #228)
- 발생 현상: #227의 캠퍼스 배포 워크플로가 Linux 러너를 기다리며 실행되지 않음. 배포 가능한 캠퍼스망 장비는 팀의 Apple Silicon 맥
- 대상: 캠퍼스 배포 워크플로, `infra/scripts/build_backend.py`·`deploy_campus.py`
- 목적: 캠퍼스 허용망에서 운영 배포 실행
- 원래 의도한 결과: 팀 맥 self-hosted runner에서 테스트·빌드·ECR 게시·EKS 롤아웃
- 해결방법 제안: `macos`·`arm64`·`cellsure-campus` 라벨 러너에서 실행, 테스트 DB는 임시 Docker 컨테이너, 이미지는 `linux/amd64`로 빌드
- 실제 해결방법: 제안대로 수정. ECR 자격 증명은 작업의 임시 Docker 설정에서만 사용
- 검증 결과: 캠퍼스망 맥에서 FE 202개·BE 479개(8개 건너뜀) 테스트, 이미지 `linux/amd64` 확인, 인프라 테스트 86개·actionlint 통과. 이전 Linux 러너 대기 작업은 취소

## 2026-11-24 · Infra · 운영 Ingress 클래스가 클러스터 admission 정책에 거부됨
- 관련 ID: CELL-24, PR #231 (소급 기록, 출처: PR #231)
- 발생 현상: #228 병합으로 실행된 첫 운영 배포에서 빌드·AWS 인증·ECR 게시는 됐으나, EKS 적용 전 서버 검사에서 admission 정책이 `nginx` 클래스만 허용한다고 거부
- 대상: 운영 Ingress 매니페스트, 배포 검증 기준
- 목적: 운영 Ingress를 클러스터에 적용
- 원래 의도한 결과: 서버 dry-run 통과 후 EKS 롤아웃
- 해결방법 제안: Ingress와 검증 기준을 클러스터가 허용하는 `nginx` 클래스로 변경
- 실제 해결방법: 제안대로 수정. 캠퍼스 IP 허용 규칙·TLS·기존 경로를 포함해 검증
- 검증 결과: 인프라 테스트 86개 통과, Kustomize 렌더링 확인, 기존 운영 페이지·헬스체크 200, 미인증 `/api/v1/me` 401. 병합 후 배포의 dry-run·롤아웃 결과는 이 기록 시점에 미확인

## 2026-11-24 · Infra · 운영 이미지에서 검증 결과 요약을 찾지 못함

- 관련 ID: CELL-149, CELL-148, API-QA-01, UI-08
- 발생 현상: 백엔드 이미지에 실행 JAR만 있어 검증 결과 서비스가 읽을 요약 JSON이 없다.
- 대상: 백엔드 이미지 빌드 컨텍스트, Dockerfile, 검증 결과 API
- 목적: 배포 이미지 안에서 AI/Data의 측정 요약을 읽을 수 있게 한다.
- 원래 의도한 결과: 경영기획의 검증 결과 API가 준비된 지표를 반환한다.
- 해결방법 제안: 이미지 빌드에서 Git으로 관리되는 측정 요약을 복사하고 앱에 읽을 경로를 지정한다.
- 실제 해결방법: `ai-data/measure_results/`의 추적된 JSON을 `/app/validation-results`에 포함하고 `CELLSURE_VALIDATION_RESULTS_DIR` 기본값을 해당 경로로 정했다.
- 검증 결과: 인프라 테스트 86개를 통과했다. PostgreSQL 18.7에서 백엔드 테스트 479개 통과, 합성 샘플 파일이 필요한 8개 건너뜀. 별도 빈 DB에서 Flyway V1·V2 및 읽기 전용 루트의 linux/amd64 이미지 기동이 성공했다. 경영기획 API HTTP 200과 Git 요약과 일치하는 지표 13행을 확인했다. 익명 401, 조직 담당자 403을 확인했다.
- PR #259의 첫 인프라 검사에서는 합성 JAR만 담은 런타임 검증 컨텍스트에 요약 디렉터리가 없어 빌드가 중단됐다. 검증에도 이미지 빌드와 같은 복사 로직을 사용하고 Java 21·UID 10001·읽기 전용 루트에서 요약 JSON을 읽을 수 있는지 확인했다.

## 2026-11-25 · Infra · 캠퍼스 배포의 AWS 계정 검증 누락

- **관련 ID** · CELL-148
- **발생 현상** · 고정한 AWS 인증 액션이 `allowed-account-ids` 입력을 지원하지 않아 배포 로그에 경고가 발생했다.
- **대상** · 캠퍼스 배포 워크플로와 ECR·EKS 배포 스크립트
- **목적** · OIDC 인증으로 받은 AWS 계정이 배포 설정과 일치하는지 확인한다.
- **원래 의도한 결과** · 기대 계정이 아니면 ECR 로그인이나 EKS 작업 전에 배포가 중단된다.
- **해결방법 제안** · 배포 시작 시 AWS STS의 호출자 계정을 조회해 캠퍼스 배포 설정과 비교한다.
- **실제 해결방법** · 스크립트에서 계정을 대조하고 불일치 시 계정 번호를 출력하지 않고 실패한다. 워크플로의 미지원 입력과 불필요해진 출력은 제거했다.
- **검증 결과** · 수정 전에는 다른 계정의 응답을 주어도 Docker 확인 단계에 진입했다. 수정 후에는 해당 경로가 사전에 차단되며 정상 계정에서는 이미지 게시 경로가 유지된다. 로컬 인프라 테스트 87개를 통과했다.

## 2026-11-25 · Infra · 캠퍼스 DB 사전 점검이 Job 삭제 권한 부재로 중단됨
- 관련 ID: CELL-149, PR #330 (소급 기록, 출처: 커밋 8b69ce9)
- 발생 현상: 캠퍼스 러너 역할에 Job 삭제 권한이 없어 읽기 전용 점검이 권한 확인과 정리 단계에서 중단됨
- 대상: `infra/scripts/campus_db_preflight.py`, `infra/scripts/tests/test_campus_db_preflight.py`
- 목적: 캠퍼스 RDS에 읽기 전용으로 접속해 PostgreSQL 버전과 Flyway 상태를 확인
- 원래 의도한 결과: 삭제 권한 없이도 점검 Job을 만들어 결과를 읽고 정리까지 끝남
- 해결방법 제안: 사전 권한 목록에서 `delete`를 빼고 Job 삭제 호출을 없앤 뒤 완료 Job의 TTL로 정리
- 실제 해결방법: `delete jobs.batch` 권한 확인과 삭제 호출을 제거하고 `ttlSecondsAfterFinished`를 300초에서 120초로 줄임. 점검 테스트를 TTL 방식에 맞게 수정
- 검증 결과: 커밋 시점의 실행 결과는 기록이 남아 있지 않음. 2026-11-27 로컬에서 인프라 테스트 92개 통과 확인(클러스터 접속 없음)

## 2026-11-25 · Infra · 사전 점검 결과를 Actions Summary 밖에서 확인할 수 없음
- 관련 ID: CELL-149, PR #331 (소급 기록, 출처: 커밋 75680bc)
- 발생 현상: 점검 결과가 Actions Summary에만 기록되어 Summary를 열 수 없는 환경에서는 PostgreSQL 버전과 Flyway 상태를 볼 수 없음
- 대상: `infra/scripts/campus_db_preflight.py`
- 목적: 캠퍼스 읽기 전용 점검 결과를 CLI로도 확인
- 원래 의도한 결과: 검증된 PostgreSQL 버전과 Flyway 상태가 Summary와 작업 로그 양쪽에 남음
- 해결방법 제안: Summary에 쓰는 보고 문자열을 표준 출력에도 출력
- 실제 해결방법: 보고 문자열을 변수로 만들어 Summary 기록과 `print`에 함께 사용. 원본 Job 로그는 기존처럼 가공된 증거만 출력
- 검증 결과: 커밋 시점의 실행 결과는 기록이 남아 있지 않음. 2026-11-27 로컬에서 인프라 테스트 92개 통과 확인(클러스터 접속 없음)

## 2026-11-26 · Infra · 최초 등록 전 백업 가능 여부를 점검이 확인하지 못함
- 관련 ID: CELL-149, CELL-148, PR #382 (소급 기록, 출처: 커밋 1ea02b7)
- 발생 현상: 캠퍼스 사전 점검이 DB 상태만 보고 Pod `exec` 권한을 확인하지 않아, 최초 등록 직전 `pg_dump` 백업을 팀 실행 경로로 만들 수 있는지 알 수 없음
- 대상: `infra/scripts/campus_db_preflight.py`, 테스트, `infra/docs/cloud-connections.md`
- 목적: 최초 등록 전 백업 가능 여부를 읽기 전용으로 미리 확인
- 원래 의도한 결과: 점검 보고에 Pod `exec` 권한(get·create) 결과가 나오고, 백업 절차 문서가 점검 한계를 설명
- 해결방법 제안: `kubectl auth can-i`로 권한만 조회하고, 조회 실패는 DB 점검 결과와 분리해 `unavailable`로 표시
- 실제 해결방법: `pod_exec_access`를 추가해 `allowed`·`denied`·`unavailable`을 보고에 포함. 이 결과가 덤프 파일 반출을 보증하지 않는다는 문구와 11/26 Flyway V1~V3 확인(run 45730478368)을 문서에 기록
- 검증 결과: 거부·실패 응답을 모의한 단위 테스트를 추가. 2026-11-27 로컬에서 인프라 테스트 92개 통과 확인. 실제 백업·덤프 반출은 실행하지 않았으며 미확인

## 2026-11-26 · Infra · 운영 배포에서 리마인드 스케줄러가 꺼져 있음
- 관련 ID: CELL-203, PR #393 (소급 기록, 출처: 커밋 9a407ad4)
- 발생 현상: 백엔드의 `ReminderScheduler`는 `cellsure.reminder.enabled=true`일 때만 만들어지는데 운영 매니페스트에 해당 설정이 없어 리마인드 알림이 자동 생성되지 않음
- 대상: `infra/k8s/product/production/kustomization.yaml`
- 목적: 운영 백엔드에서 제출 리마인드 스케줄러 실행
- 원래 의도한 결과: 운영 백엔드가 `CELLSURE_REMINDER_ENABLED=true`로 기동해 스케줄러가 동작
- 해결방법 제안: 운영 Kustomize의 백엔드 패치에 환경변수를 추가
- 실제 해결방법: 백엔드 컨테이너에 `CELLSURE_REMINDER_ENABLED=true`를 추가
- 검증 결과: 2026-11-27 로컬 `kubectl kustomize infra/k8s/product/production`(클러스터 접속 없음)에서 렌더링된 백엔드 env에 해당 값 확인. 운영 Pod의 실제 기동과 리마인드 실발송은 미확인

## 2026-11-27 · PM · AX 실행기 진입점과 서비스 키 참조 정렬
- 관련 ID: CELL-211, API-AX-10·11
- 발생 현상: 실행 워커 컨테이너가 구현에 없는 모듈을 지정했고 대리 인증 키와 Gateway 키 참조가 빠졌다.
- 대상: AX 이미지 진입점, AX Pod 매니페스트
- 목적: 운영 작업 요청을 가져가고 사람의 권한으로 필요한 조회를 수행한다.
- 원래 의도한 결과: 워커가 기동하고 권한별 서비스 키와 Gateway를 사용한다.
- 해결방법 제안: 실제 워커 모듈명과 역할별 Secret 참조를 맞춘다.
- 실제 해결방법: run-worker를 cellsure_ax.agent_runs에 연결하고 기존 Gateway 및 대리 인증 Secret을 참조했다.
- 검증 결과: Infra 로컬 테스트 142건 중 실패 0, 건너뜀 18. AX 프로덕션 kustomize 렌더링 확인.

## 2026-11-30 · Infra · BE 서비스 키 Secret 이름 불일치와 알림 중계기 FCM 미연결
- 관련 ID: CELL-211, CELL-216, CELL-224, API-NT-04·05, PR #488·#491
- 발생 현상: 운영 BE는 #488의 production 패치로 Secret `cellsure-service-keys`를 읽는데, #491로 들어온 기본 매니페스트·AX 안내 문서·예시·테스트는 `cellsure-be-service-keys`를 가리켰다. 두 이름이 서로 다른 파일에 있어 Git 충돌 없이 Kustomize가 조용히 합쳤다. 또 AX `notify-relay`에 Firebase 서비스 계정이 연결되지 않아 띄워도 앱 푸시가 꺼진다.
- 대상: `infra/k8s/product/first-release/backend.yaml`, `infra/k8s/product/ax/`(README·예시·`base/deployment.yaml`), `infra/docs/runtime-contract.md`, `infra/k8s/backend.yaml.example`, `infra/scripts/tests/test_ax_manifest.py`
- 목적: BE·AX 문서·템플릿이 캠퍼스에 실제로 있는 Secret 이름 하나를 쓰고, 알림 중계기가 앱 푸시를 보낼 수 있게 한다.
- 원래 의도한 결과: 문서대로 Secret을 만들거나 교체하면 BE가 그 값을 읽는다. AX Pod의 `notify-relay`가 `FCM_SERVICE_ACCOUNT`로 서비스 계정 파일을 읽는다.
- 해결방법 제안: 이미 캠퍼스에 있고 BE가 쓰는 `cellsure-service-keys`로 통일한다(운영 변경 없음). FCM은 Secret `cellsure-fcm-service-account`를 `notify-relay`에만 읽기 전용 마운트한다.
- 실제 해결방법: 위 대상의 `cellsure-be-service-keys`를 `cellsure-service-keys`로 바꾸고, `notify-relay`에 `/etc/ax/fcm` 읽기 전용 마운트(`defaultMode` 0400)와 `FCM_SERVICE_ACCOUNT`를 추가했다. production 렌더 결과는 바꾸지 않았다(BE 재시작 없음).
- 검증 결과: 테스트를 먼저 바꿔 3건 실패를 확인한 뒤 수정. PyYAML을 설치한 임시 환경에서 인프라 테스트 144개 통과(AX 매니페스트 19개 포함), 기본 환경 144개 통과·19개 건너뜀(PyYAML 없음). production 렌더가 main과 동일함을 diff로 확인. production·AX base 서버 dry-run 통과. 실제 AX Pod 기동과 앱 푸시는 미확인.

## 2026-12-01 · Infra · AX 매니페스트 테스트가 CI에서 실행되지 않음
- 관련 ID: CELL-211, PR #505·#513
- 발생 현상: `infra/scripts/tests/test_ax_manifest.py`(19개)는 PyYAML·kubectl이 없으면 건너뛰는데, 어느 워크플로도 이 파일을 실행하지 않아 AX 매니페스트 변경이 CI 검증 없이 병합될 수 있었다. 또 `publish-ax`의 이미지 digest가 실행 요약에만 남아 로그만 보는 곳에서는 확인할 수 없었다.
- 대상: `.github/workflows/infra.yml`, `infra/scripts/deploy_campus.py`, `infra/scripts/tests/test_campus_deploy.py`
- 목적: AX 매니페스트 구조 검사를 PR마다 실행하고, 게시한 AX 이미지 digest를 실행 로그에서도 확인한다.
- 원래 의도한 결과: `infra/**` PR에서 AX 매니페스트 19개 검사가 실제로 실행되고, 도구가 없으면 건너뛰지 않고 실패한다. `publish-ax` 로그에 `teams/g1-3/app:ax-<SHA>@sha256:…`가 찍힌다(레지스트리 호스트·계정 ID 제외).
- 해결방법 제안: `infra.yml`에 임시 venv로 PyYAML을 고정 버전으로 설치하고 kubectl 존재를 먼저 확인한 뒤 테스트를 실행한다. `publish_ax`가 레지스트리를 뺀 이미지 참조를 출력한다.
- 실제 해결방법: `infra.yml`에 "Check AX manifests with kustomize" 단계(`pyyaml==6.0.2`, `import yaml`·`kubectl version --client` 선확인)를 추가했다. `publish_ax`가 `AX image published: <저장소:태그@digest>`를 출력한다.
- 검증 결과: 로그 검사 테스트를 먼저 추가해 실패 1건을 확인한 뒤 구현해 `test_campus_deploy.py` 13개 통과. 새 CI 단계의 명령을 로컬에서 그대로 실행해 AX 매니페스트 19개 통과(건너뜀 0). GitHub 러너에서의 실행은 PR 전이라 미확인.

## 2026-12-01 · Infra · AX mcp-agent가 사내 IdP 설정을 요구하며 재시작 반복
- 관련 ID: CELL-211
- 발생 현상: 캠퍼스에서 AX를 복제본 1로 올리자 `mcp-agent` 컨테이너가 "사내 모드(AX_MCP_AUTH=oidc)에는 AX_MCP_ISSUER·AX_MCP_AUDIENCE·AX_MCP_JWKS_URL 환경변수가 필요합니다"로 종료되며 재시작을 반복했다.
- 대상: `infra/k8s/product/ax/base/deployment.yaml`, `infra/scripts/tests/test_ax_manifest.py`
- 목적: Pod 안 Agent가 쓰는 루프백 MCP(`127.0.0.1:8765`)를 IdP 결정과 무관하게 기동한다.
- 원래 의도한 결과: 공용 ConfigMap의 `AX_MCP_AUTH=oidc`는 고객사 IdP용 `mcp-intranet`에만 쓰이고, `mcp-agent`는 루프백 전용 개발 인증으로 뜬다.
- 해결방법 제안: `mcp-agent` 컨테이너에만 `AX_MCP_AUTH=dev`를 덮어쓴다. 코드(`intranet_auth.check_bind`)가 dev 인증을 루프백 밖으로 열지 못하게 막으므로 외부 노출은 없다.
- 실제 해결방법: `mcp-agent`의 `env`에 `AX_MCP_AUTH=dev`를 추가했다. `mcp-intranet`과 ConfigMap 값은 그대로 둔다. 캠퍼스에는 같은 값을 `kubectl set env`로 먼저 적용했다.
- 검증 결과: 테스트를 먼저 추가해 실패 1건을 확인한 뒤 수정. PyYAML 환경에서 인프라 테스트 147개 통과(AX 매니페스트 20개 포함). 캠퍼스 적용 후 `mcp-agent` `/readyz` 200, 재시작 0. AX는 9개 중 8개 Ready이며 gateway는 모델 단가(`AX_MODEL_PRICES_USD`) 미설정으로 별도 대기.

## 2026-12-02 · Infra · 캠퍼스 DB 등록 apply의 seed `$$` 손상
- 관련 ID: campus-db-registration 워크플로, run 46811197594
- 발생 현상: `apply`가 "Registration SQL failed and was rolled back"으로 실패했다. 롤백 전용 진단 Job에서 `seed.sql:52: ERROR: syntax error at or near "$"`를 확인했다.
- 대상: infra/scripts/campus_db_registration.py, infra/scripts/tests/test_campus_db_registration.py
- 목적: 조직 이름 파일을 반영하는 등록 SQL을 워크플로에서 실행한다.
- 원래 의도한 결과: 백업 뒤 seed SQL이 한 트랜잭션으로 적용된다.
- 해결방법 제안: Kubernetes가 env `value`의 `$$`를 `$`로, `$(NAME)`을 다른 변수로 바꾸므로 넘기는 글자를 이스케이프한다.
- 실제 해결방법: SEED_SQL·LAYOUT_1~3·ORG_*_NAME 값의 `$`를 `$$`로 바꿔 넘긴다(`literal`). Kubernetes 치환 규칙을 흉내 내는 시험을 추가했다.
- 검증 결과: 새 시험이 수정 전 실패(`DO $ BEGIN …`), 수정 후 통과. infra/scripts/tests 184건 통과. 같은 이스케이프로 만든 롤백 전용 진단 Job이 캠퍼스 DB에서 오류 없이 끝까지 실행됨(변경 없음).

## 2026-12-02 · Infra · AX run-worker 메모리 한도 부족(분석 QnA)
- 관련 ID: CELL-191, #609·#636
- 발생 현상: 캠퍼스 run-worker 안에서 분석 QnA 진단을 돌리자 회차 데이터를 읽는 중 프로세스가 exit 137(OOM)로 끝났다. run-worker 한도는 128Mi, 평상시 사용량은 66Mi였다.
- 대상: infra/k8s/product/ax/base/deployment.yaml, infra/scripts/tests/test_ax_manifest.py
- 목적: AX_ANALYSIS_QNA=on에서 분석 QnA가 run-worker 프로세스 안에서 돌 수 있게 한다.
- 원래 의도한 결과: 질문 하나를 처리하는 동안 run-worker가 재시작하지 않는다.
- 해결방법 제안: run-worker 메모리를 올리고 시험으로 하한을 고정한다.
- 실제 해결방법: run-worker requests 64Mi→128Mi, limits 128Mi→512Mi. AX 전체는 425m/928Mi, 1500m/2,112Mi로 팀 쿼터 안이다.
- 검증 결과: 새 시험이 수정 전 실패(128 < 512), 수정 후 infra 시험 185건 통과. 캠퍼스 반영 후 확인은 PR 본문에 적는다.

## 2026-12-04 · Infra · 캠퍼스 스냅숏 backup이 AX를 내리지 못하고 실패
- 관련 ID: campus-db-registration 워크플로 `backup` 모드(#782), run 47177606537
- 발생 현상: `backup`(label=test)이 2초 만에 "Could not bring back cellsure-ax; scale it up by hand."로 실패했다. AX는 1/1 그대로였고 재시작·scale 이벤트가 없었다. 처음 실패한 단계의 오류는 이 메시지에 덮여 로그에 남지 않았다.
- 대상: infra/scripts/campus_db_snapshot.py, infra/scripts/tests/test_campus_db_snapshot.py
- 목적: 시연 데이터 적재 직후 DB와 AX 저장소를 함께 백업하고, 리허설 전에 그 스냅숏으로 복원한다.
- 원래 의도한 결과: AX(복원 때는 BE도)를 0개로 내렸다가 복사·복원 뒤 원래 개수로 다시 올린다.
- 해결방법 제안: 캠퍼스 러너 계정은 배포에서 Deployment `patch`·`set image`·`apply`만 써 왔고 `deployments/scale` 하위 리소스 권한은 확인된 적이 없다. replicas를 Deployment patch로 바꾸고, 다시 올리기도 실패하면 처음 실패를 메시지에 함께 남긴다.
- 실제 해결방법: `kubectl scale` 대신 `kubectl patch deploy/<이름> --type=merge -p '{"spec":{"replicas":N}}'`로 내리고 올린다. 몸체·내리기에서 난 오류를 기억해 "Could not bring back" 메시지에 `First failure:`로 붙인다. 내리기 단계에서 실패하면 원래 개수로 되돌린 뒤 그 단계 오류를 그대로 낸다.
- 검증 결과: 시험 4건을 먼저 고치거나 추가해 실패(3 error·2 fail)를 확인한 뒤 구현, 스냅숏 시험 20건과 `verify_local.py` 인프라 검사 통과. 팀 kubeconfig로 같은 patch 명령의 서버 dry-run 통과(no change). 러너 계정의 실제 동작은 병합 뒤 backup 재실행으로 확인한다(scale 권한 부족이 원인이라는 것은 추정).

## 2026-12-04 · Infra · 캠퍼스 스냅숏 restore가 vector 확장 삭제 권한 부족으로 롤백
- 관련 ID: campus-db-registration 워크플로 `restore` 모드(#782), run 47180851487
- 발생 현상: test 스냅숏으로 `restore`를 돌리자 "pg_restore failed and was rolled back (single transaction); AX was not touched."로 실패했다. pre-restore 백업과 스키마 버전 확인(7·7)은 통과했고, BE·AX는 원래 개수로 돌아왔다.
- 대상: infra/scripts/campus_db_snapshot.py, infra/scripts/tests/test_campus_db_snapshot.py
- 목적: 리허설 직전에 시연 기준 스냅숏으로 DB를 되돌린다.
- 원래 의도한 결과: `pg_restore --clean --if-exists --single-transaction`이 앱 계정으로 끝까지 실행된다.
- 해결방법 제안: DB 접속 없는 진단 Job으로 덤프를 살펴보니 `DROP EXTENSION IF EXISTS vector`·`CREATE EXTENSION`·`COMMENT ON EXTENSION`이 들어 있었다. 읽기 전용 조회로 `vector` 소유자가 `rdsadmin`, 앱 계정이 `g1_3`, vector 타입 컬럼 0개임을 확인했다. 확장은 RDS가 관리하므로 복원 목록에서 뺀다.
- 실제 해결방법: `pg_restore --list` 결과에서 EXTENSION·COMMENT ON EXTENSION 항목(`RESTORE_SKIP`)을 뺀 목록을 만들고 `--use-list`로 복원한다. 빠진 항목은 `--clean`도 지우지 않아 기존 확장이 그대로 남는다. 뺀 개수를 `skipped|N`으로 남긴다.
- 검증 결과: 시험 2건을 먼저 추가해 실패를 확인한 뒤 구현, 스냅숏 시험 22건 통과. 실제 복원은 병합 뒤 test 스냅숏으로 다시 실행해 확인한다.

## 2026-12-04 · BE · 캠퍼스 회차 초기화(reset)가 검색 벡터 표 때문에 실패
- 관련 ID: BE 마이그레이션 V8, campus-db-registration 워크플로 `reset` 모드
- 발생 현상: V8이 만든 `search_document_vectors`가 초기화 SQL의 `TRUNCATE` 목록에 없었다. 이 표는 `search_documents`를 외래키로 참조하므로 PostgreSQL이 `cannot truncate a table referenced in a foreign key constraint`로 거부한다(표가 비어 있어도 실패). 단위 시험 `test_reset_clears_every_table_except_the_kept_reference_tables`도 `search_document_vectors` 누락으로 실패했다.
- 대상: infra/scripts/sql/campus_cycle_reset.sql
- 목적: 캠퍼스 DB의 회차·업로드 데이터를 비우고 등록 SQL로 다시 만든다.
- 원래 의도한 결과: 남기는 표(RESET_KEEPS)를 뺀 모든 표가 `CASCADE` 없이 한 번에 비워진다.
- 해결방법 제안: BE가 표를 추가하면 이 목록도 함께 봐야 한다. `CASCADE`는 남기는 표가 조용히 비는 것을 막는 이 SQL의 규칙과 시험이 금지하므로, 목록에 표를 명시한다.
- 실제 해결방법: `TRUNCATE` 목록의 `search_documents` 바로 앞에 `search_document_vectors`를 추가했다. 남기는 표 목록(RESET_KEEPS)과 상단 주석은 바뀌지 않는다(검색 문서 항목에 포함).
- 검증 결과: 수정 전 `python3 -m unittest discover -s infra/scripts/tests` 229건 중 실패 1(위 시험). 수정 후 229건 모두 통과. 실제 캠퍼스 DB에서 `reset`은 실행하지 않았다(병합 뒤 확인).
