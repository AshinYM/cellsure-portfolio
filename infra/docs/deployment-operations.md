# CellSure 배포 점검과 복구 리허설

CELL-24·25·68·123 / API-AUTH-03, FR-M8-01·05, NFR-11.
배포 설정 검토와 운영자의 점검 절차를 함께 기록한다. 서비스 목표 수치와 백업 정책은 D-24에서 확정한다.

## 1. 배포 전후 점검

제품 배포는 [캠퍼스 러너 등록과 ECR 연결](product-images.md)을 완료한 뒤 GitHub Actions의
`Campus ECR and EKS deployment`에서 진행한다. 변경 내용과 CI를 검토하고
[제품 배포 조건](../k8s/product/README.md)에 따라 RDS·Flyway 영향과 S3 연결을 확인한다.
베이스 이미지 변경은 병합 전에 Trivy 등으로 검사한다. 운영 파일 업로드가 없는 시간에 병합한다.

작업은 FE·BE의 테스트와 이미지를 준비하고 GitHub OIDC로 ECR에 게시한다.
첫 전환과 운영 매니페스트 또는 캠퍼스 허용 대역 변경 시 서버 dry-run 후 Kustomize 결과를 적용한다.
그 외에는 BE 이미지 교체와 Ready 확인을 마친 뒤 FE 이미지를 교체한다.
`production`에는 배포 시 채우는 자리표시자가 있으므로 러너의 렌더링 절차를 사용한다.

Actions Summary에서 배포 SHA, 서비스별 ECR 태그·digest, FE·BE rollout, `/healthz`의 `ok`,
익명 `/api/v1/me`의 HTTP 401을 확인한다. Google 로그인과 합성 파일 업로드·다운로드는
캠퍼스 브라우저에서 별도로 확인한다. Secret·PVC 작업이나 쿼터 변경은 팀 프로젝트 포털에 신청한다.

### 배포 전에 확인할 팀 쿼터

```sh
kubectl --context g1-3 -n g1-3 describe quota team-quota
kubectl --context g1-3 -n g1-3 get limitrange team-defaults -o yaml
kubectl --context g1-3 -n g1-3 top pods
```

2026-11-20에 조회한 쿼터와 FE·BE 리소스 설정을 대조했고, 2026-12-02에 쿼터가 2배로 늘어난 것을 다시 조회했다.
팀 사용량에는 FE·BE 외에 기존 PostgreSQL Pod 1개가 포함된다. 쿼터의 Used는 설정값 합계이며,
`kubectl top pods`는 워크로드의 실제 CPU·메모리 사용량을 확인할 때 사용한다.

| 범위 | CPU request | 메모리 request | CPU limit | 메모리 limit |
| --- | ---: | ---: | ---: | ---: |
| 팀 한도(12/2 조회) | 4000m | 16Gi | 8000m | 32Gi |
| 팀 한도(11/20 조회, 이전 값) | 2000m | 4096Mi | 4000m | 8192Mi |
| 팀 사용량 조회값(11/20, FE·BE·PostgreSQL) | 550m | 1344Mi | 1400m | 2176Mi |
| 팀 사용량 조회값(12/2, 위 + AX) | 975m | 2208Mi | 2900m | 3904Mi |
| FE·BE 롤링 중 새 Pod가 각각 1개 붙는 경우 | 900m | 2176Mi | 2300m | 3328Mi |
| 컨테이너 기본값 `team-defaults` | 100m | 128Mi | 500m | 512Mi |

FE·BE는 각각 복제본 1개와 `maxSurge: 25%`, `maxUnavailable: 25%`로 확인됐다.
현재 조회값으로는 두 롤링 배포가 겹쳐도 팀 한도 안이다. 시험이 쓰는 한도·롤링 값은 `infra/scripts/tests/team_quota.py` 한 곳에 두고, 쿼터가 바뀌면 이 표와 함께 고친다. 확인용 Pod나 AI Pod를 추가하는 날은
그 Pod 몫까지 계산하고 배포 직전 Used와 Hard를 다시 비교한다.

### 추가 서비스와 GPU

운영 overlay에는 FE·BE가 있다. 별도 AI 서비스를 논의할 때는 캠퍼스 예시인
requests `200m/384Mi`, limits `500m/768Mi`에서 시작해 실제 측정값으로 조정한다.
팀 도메인의 외부 노출은 Ingress를 사용하고, 같은 네임스페이스의 내부 호출은 Service 이름을 사용한다.
Secret 값은 캠퍼스에서 승인된 절차로 주입하고 매니페스트에는 이름만 남긴다.

`ebs-sc`의 팀 한도는 5개·20Gi이고 11/20 현재 기존 PostgreSQL이 PVC 1개·8Gi를 사용한다.
GPU는 별도 `team-gpu` 쿼터로 조회한다. GPU 노드에서 학습을 이어가려면 체크포인트를
운영진이 제공한 공유 EFS 또는 S3에 저장한다. 예시의 `emptyDir`는 Pod 교체 후 학습 재개에 쓸 수 없다.

```sh
kubectl --context g1-3 -n g1-3 describe quota team-storage
kubectl --context g1-3 -n g1-3 describe quota team-gpu
```

## 2. BE 헬스체크 연결

[백엔드 배포 예시](../k8s/backend.yaml.example)는 8080 포트에서 두 Actuator 경로를 사용한다.

| 프로브 | GET 경로 | 판정 |
| --- | --- | --- |
| Readiness | `/actuator/health/readiness` | 앱과 DB가 준비되면 200. 준비되지 않으면 503으로 트래픽을 중단 |
| Startup·liveness | `/actuator/health/liveness` | 앱 자체 상태 확인. DB 연결 일시 장애는 재시작 조건에서 제외 |

정상 응답은 `{"status":"UP"}`이며 상세 정보는 노출하지 않는다. Kubernetes는 Pod에 직접 GET을 요청한다.
제품 Ingress는 기존 `/api` 라우팅을 유지한다. 배포 후 Pod Ready 상태와 이벤트로 내부 probe를 확인한다.
외부 배포 점검의 `--readiness-path`에는 공개 주소에서 접근 가능한 별도 계약이 있을 때만 그 경로를 지정한다.

이 설정은 헬스 API가 포함된 승인 이미지와 짝을 이룬다.
롤백할 때는 이전 이미지 digest와 당시의 배포 설정을 함께 선택한다.
다른 헬스 계약의 검토용 패치가 필요하면 `infra/scripts/probe_patch.py`를 사용한다.

### 환경변수 설정 갱신과 백엔드 재시작

운영 `cellsure-backend`는 `cellsure-google-oauth`와 `rds-credentials` Secret,
`s3-config` ConfigMap의 값을 환경변수로 읽는다. 이 리소스의 값을 바꿔도 기존 Pod의
환경변수에는 반영되지 않는다. 설정을 실제로 바꾼 경우에만 아래 절차로 새 Pod를 띄운다.

1. 캠퍼스 네트워크에서 작업한다. 업로드가 없는 시간대를 잡고 사용 중인 팀원에게
   작업 시간과 재로그인 가능성을 알린다. 격리 리허설에서는 Pod 교체 후 기존 Google 세션으로
   호출한 `/api/v1/me`가 401을 반환했다. 실행 중인 업로드가 있으면 완료된 뒤 진행한다.
   변경 담당자는 대상 리소스와 복구 가능한 이전 설정을 확인한다. 실제 값은 승인된 비밀 관리
   경로에서 관리하며, 작업 기록에는 리소스 이름과 변경 시각만 적는다.
2. 승인된 설정을 반영한 뒤 `g1-3`의 백엔드만 재시작한다. 새 Pod가 Ready가 되고
   기존에 승인한 이미지 digest로 기동했는지 확인한다.

   ```sh
   kubectl --context g1-3 -n g1-3 rollout restart deployment/cellsure-backend
   kubectl --context g1-3 -n g1-3 rollout status deployment/cellsure-backend --timeout=180s
   kubectl --context g1-3 -n g1-3 get pods -l app=cellsure-backend \
     -o 'custom-columns=NAME:.metadata.name,READY:.status.containerStatuses[*].ready,IMAGEID:.status.containerStatuses[*].imageID'
   ```

3. 교체가 끝나면 변경한 설정에 맞는 기능을 확인한다. 미인증 `/api/v1/me`의 HTTP 401은 라우팅을
   확인하는 결과이며 로그인 성공은 브라우저에서 별도로 확인한다.

   | 변경 대상 | 정상 기준 |
   | --- | --- |
   | Google OAuth | 실제 Google 로그인 후 `/api/v1/me`가 HTTP 200이고 예상 역할로 화면에 접근할 수 있다. |
   | RDS | 새 Pod의 readiness가 정상이며, 읽기 전용 업무 조회가 성공한다. 접속 대상 자체도 바꿨다면 사전에 승인한 DB와 마이그레이션 상태를 대조한다. |
   | S3 | 변경된 설정을 적용한 승인된 검증 환경에서 합성 파일을 같은 문서 버전에서 내려받아 원본과 SHA-256을 비교한다. |

4. rollout이 시간 내 끝나지 않거나 기능 확인이 실패하면 Pod 이벤트와 변경한 설정의 참조를 확인한다.
   설정을 되돌릴 때는 리소스 담당자가 유효한 이전 Secret·ConfigMap 값을 복구한 뒤
   같은 재시작·검증 절차를 반복한다. `kubectl rollout undo`로 Deployment를 되돌려도
   별도 리소스인 Secret·ConfigMap 값은 복구되지 않는다. 이미 폐기한 OAuth 키라면 유효한 키로 복구한다.

## 3. 상태 감시

`ops_watch.py`에 context, namespace, HTTPS origin, FE·BE 이미지 digest와
`--state .cache/infra/watch.json`을 넘긴다.
`--watch --interval 60`을 추가하면 반복 실행한다. 기본 출력은 로컬 JSON 이벤트이며
문제/복구 전이와 새 Pod 재시작·OOM을 기록한다. 같은 상태를 재전송하지 않고,
대상 응답 시간은 점검 보고서에서 확인한다. 팀에서 응답 시간 기준을 정하면
`--latency-ms`로 정상 HTTP 응답의 지연 알림 기준을 지정한다.
이는 샘플 요청 기준이며 전체 서비스의 오류율이나 응답 시간 분포는 플랫폼 지표가 필요하다.
하나의 상태 파일은 한 프로세스가 사용한다.

상시 실행 검토본은 [감시 매니페스트](../k8s/ops/watch.yaml.example)에 있다.
제품 배포와 별개이며 replicas 0으로 제공한다. 네임스페이스에 제한된 ServiceAccount로
Deployment·Pod·Service·Ingress를 읽는다. 감시 이미지 로컬 빌드는
`python3 infra/scripts/build_ops_watch.py --tag cellsure-ops-watch:local`로 실행한다.
실행 위치·팀 권한·쿼터·이미지 게시·대상 digest·알림 수신처를 합의한 뒤 활성화한다.
Pod 교체 후에는 emptyDir 상태가 초기화된다. 보존이 필요하면 플랫폼 로그 보관과 알림 중복 방지를 검토한다.
현재 배포 방식에서는 감시 도구에 GitOps 인자를 넘기지 않는다. 공개 BE 헬스 경로가 없으면
Pod Ready와 미인증 API 응답을 점검한다.

외부 전송은 승인된 수신처가 있을 때 `--webhook-env`에 HTTPS URL을 담은 환경변수 **이름**을 명시한다.
보내는 내용은 이벤트 ID, 시각, 대상 범위, 점검 항목과 상태다.
재시도 시 동일 이벤트 ID를 수신 측에서 중복 제거할 수 있다.

## 4. 배포 이력 확인

Actions에서 배포 성공 실행의 Summary와 소스 커밋을 확인한다. 같은 SHA를 재시도하면
이미 게시된 ECR 태그의 digest를 재사용한다. 첫 전환 전에 현재 워크로드와
Ingress의 이전 설정 및 이미지 참조를 권한 있는 운영자가 확인해 복구에 사용할 수 있게 기록한다.

## 5. 캠퍼스 MVP 시연과 재실행

[CELL-123 시연 준비](https://tjgurdls9.atlassian.net/browse/CELL-123)에는 [CELL-149의 초기 등록](https://tjgurdls9.atlassian.net/browse/CELL-149)과 [CELL-170의 운영 검증](https://tjgurdls9.atlassian.net/browse/CELL-170) 결과를 사용한다.
캠퍼스 네트워크에서 팀 가이드의 일일 kubeconfig로 `g1-3`에 접속한다. 운영 시연의 기준은
최신 성공 배포의 Actions Summary에 기록된 SHA와 FE·BE 이미지 digest다. 최종 AWS 시연 환경은
[CELL-51](https://tjgurdls9.atlassian.net/browse/CELL-51)에서 확정한 뒤 같은 절차로 대조한다.

| 순서 | 작업 | 확인 기준 |
| --- | --- | --- |
| 1 | 시연 파일과 계정 준비 | AI/Data가 공유한 시연 시나리오의 2026년 계획 기준선(조직별)과 1월부터의 월별 회신을 준비한다. 조직 담당자 Google 계정과 경영기획 Google 계정으로 로그인한다. 시작 전 2026 회차가 1~12월 모두 미개시(`NOT_OPENED`)인지 확인한다. |
| 2 | 기준선 승인과 1월 오픈 | 조직 담당자가 자기 원장에 계획 기준선을 회차 없이 올리고, 경영기획이 승인한다. 첨부1 원장 전부의 기준선이 승인되는 순간 1월 회차가 자동으로 열린다(미개시·마감 회차에는 업로드가 409). |
| 3 | 월별 회신·검토·마감 | 1월 회차부터 월별 회신을 업로드한다. 파싱·갭·적재를 확인하고, 조직 담당자가 소명을 작성해 검토를 요청한다. 경영기획이 모든 조직을 승인한 뒤 제출 현황에서 회차를 마감하면 다음 달 회차가 자동으로 열린다. 지난 달을 정정할 때는 그 조직의 승인을 철회하며, 철회한 조직만 이번 달 업로드·승인이 보류된다. |
| 4 | 권한과 원본 검증 | 경영기획은 전체, 조직 담당자는 자기 조직을 조회할 수 있는지 확인한다. 합성 원본의 S3 보관과 Pod 교체 후 같은 버전의 파일 다운로드를 대조한다. |

### 캠퍼스에서 확인한 시연 데이터

- 조직 C의 1월 v1은 계획 기준선이고 9월 v2는 이번 회차 승인본이다. 두 파일 모두 2,064칸을 인식했다.
  9월에는 기준 초과 갭 48칸의 소명, 검토 요청, 승인, 집계 반영을 확인했다.
  집계의 BWA 9월 금액 600,073천원은 합성 원본 매출 시트 AS22와 일치했다. [CELL-170](https://tjgurdls9.atlassian.net/browse/CELL-170)
- 조직 C 담당자의 조직 B 버전 조회는 거부됐다. 두 승인본의 앱 다운로드는 합성 원본과 바이트가 일치했고
  업로드·승인 감사 기록은 버전별로 각각 1건이었다. [CELL-77](https://tjgurdls9.atlassian.net/browse/CELL-77?focusedCommentId=10147)

### 2026-11-30 배포 후 재개 확인

- 배포 `9d77fa1`에서 FE·BE의 선언 이미지와 실행 digest가 일치했고, 두 Pod는 각각 Ready 1/1·재시작 0회였다.
  `/healthz`는 HTTP 200·`ok`, 비인증 `/api/v1/me`는 HTTP 401이었다. [캠퍼스 배포 46361759595](https://github.com/SKALA4-YS/CELLSURE/actions/runs/46361759595)
- 경영기획 화면에서 조직 C의 계획 기준선 v1·현재 반영 v2와 2026년 9월 집계를 다시 열었다.
  조직 C의 BWA 합성값은 600,073천원이었고 `이번 회차 승인`으로 표시됐다. 같은 계보에서 1월·9월
  원본을 각각 내려받았으며, 두 파일 모두 승인 S02와 배포 전 다운로드 사본의 SHA-256과 일치했다.
  조직 담당자 권한에서의 교체 후 원본 대조도 앞선 배포에서 확인했다. [CELL-149](https://tjgurdls9.atlassian.net/browse/CELL-149)
- 11/27 한도 직전 오류 파일에서 발생한 HTTP 502와 OOM 재기동을 수정한 뒤, 배포 `d971215`에서
  크기 경계를 다시 검증했다. 20 MiB + 1바이트는 화면에서 전송이 차단됐고, 정확히 20 MiB는
  HTTP 400, 20 MiB - 4 KiB E24 변형은 HTTP 422를 반환했다. 해당 시험 중 백엔드 재시작은 0회였다.
  시연의 업무 흐름에는 승인된 원래 크기의 S02 파일을 사용한다. [CELL-148](https://tjgurdls9.atlassian.net/browse/CELL-148) · [캠퍼스 배포 46328985647](https://github.com/SKALA4-YS/CELLSURE/actions/runs/46328985647)

### 운영 확인 절차

- 시연 전 FE·BE Ready, 실행 이미지 digest, `/healthz`의 `ok`를 확인한다. Google로 로그인해
  조직 담당자와 경영기획의 역할 표시 및 접근 범위를 확인한다. BE가 준비되면 업무 화면으로 이동한다.
- 예정된 롤아웃 전후로 Pod UID·Ready·재시작 수를 확인한다. 교체가 끝나면 같은 승인 버전에서
  원본을 내려받아 승인 S02 및 교체 전 사본과 SHA-256을 대조한다. 세션이 만료됐으면 Google로 다시 로그인한다.
- Jira에 단계별 성공·실패, 배포 실행, 사용한 세트·회차, 결과와 화면 근거를 남긴다.
  캡처에서는 개인정보와 토큰을 가린다. 첫 실패 단계에서 중단하고 오류와 재현 경로를 기록한다.

### 같은 시연을 다시 시작할 때

1. **원장·버전 계보 → 조직 C 첨부1 2026**에서 v1이 연초 기준선인지, v2가 현재 반영 승인본인지
   확인한다. 기존 승인 상태가 정상이라면 이 두 버전의 조회 단계부터 시연을 재개한다.
2. 경영기획 화면의 **전사 집계**에서 2026년 9월과 BWA를 선택한다. 조직 C의 `이번 회차 승인` 표시와
   합성 기준값을 확인한다. 원본 보존을 보여줄 때는 계보에서 각 버전을 선택하고 **원본 엑셀 내려받기**를 사용한다.
3. 업로드부터 다시 보여줘야 하면 PM과 아직 미사용인 S02 조직 또는 승인된 격리 시연 환경을
   정한다. 사용하는 합성 파일과 조직 담당자 배정이 같은 조직인지 확인한다.
4. 운영 초기 등록과 백업 상태를 확인할 때는 [RDS 연결 상태와 팀 DB 백업](cloud-connections.md#rds-연결-상태)을 따른다.
   승인된 최초 등록 SQL은 같은 입력으로 재실행할 수 있다. 등록 결과 확인과 업무 시연 재실행은
   각각 다른 단계이므로 기존 승인 버전과 저장된 파일을 기준으로 재개 지점을 정한다.

### 캠퍼스 등록 SQL 적용(`campus-db-registration.yml`)

`be/cellsure/db/seed/campus_registration.sql`은 캠퍼스 러너에서 수동 워크플로로 적용한다. 팀 계정은 Job 생성·로그 조회만 되고 Pod exec는 막혀 있어 일회성 Job 안에서 백업과 적용을 함께 한다.

1. AI/Data가 1:1로 전달한 조직 키 파일을 러너 맥의 `~/cellsure-local-keys/S02_org-keys.psql`(폴더 700, 파일 600)에 둔다. 조직 이름을 바꿀 때만 같은 폴더에 `org-names.psql`(`\set org_a_name '<이름>'` 형식)을 둔다. 두 파일은 git·워크플로 로그에 올라가지 않는다.
2. `mode=check`로 실행한다. 읽기 전용 Job이 조직 수, 파일 키와 같은 조직 수, 자리표시(`ORG-A`~`ORG-E`) 수, 첫 경영기획 계정 수, 2026 원장·회차·제출 대상 수만 요약에 남긴다. `other_keys`가 0이 아니면(다른 키로 이미 등록) 적용하면 조직이 새로 생기므로 적용하지 않고 PM·AI/Data와 확인한다.
3. `mode=apply`, `confirm=apply-campus-registration`으로 실행한다. 다시 점검한 뒤 같은 Job에서 `pg_dump -Fc` → `pg_restore --list` → 팀 S3 `db-backups/campus-registration-<run>.dump`(SSE) 업로드·크기 대조를 마쳐야 등록 SQL을 한 트랜잭션으로 적용한다. 실패하면 SQL 전체가 되돌아간다.
4. 요약의 결과(조직 5, 파일 키 5, 원장 5, 회차 12, 제출 대상 60)를 확인하고, AI/Data에 적용 완료를 회신한 뒤 러너의 키·이름 파일을 지운다. Job은 끝난 뒤 5분 안에 TTL로 지워진다.

**회차 정리(`mode=reset`, 12/3 회차 가드레일)**: 등록 SQL은 이미 있는 회차를 건드리지 않는다. 옛 시드(9월만 OPEN)나 시험 업로드를 지우고 1~12월을 미개시(`NOT_OPENED`)로 다시 시작할 때만 쓴다. 되돌리려면 S3 백업으로 복원해야 하므로 PM·BE와 범위를 정한 뒤 실행한다.

1. V7(`NOT_OPENED`)이 적용됐는지 `campus-db-preflight`로 확인한다(Flyway `7`: ok).
2. `mode=check`로 현재 개수를 남긴다. 조직 이름을 함께 바꾸면 러너의 `org-names.psql`을 먼저 고친다.
3. `mode=reset`, `confirm=reset-campus-cycles-2026`으로 실행한다. apply와 같은 점검·백업·업로드 확인 뒤, 등록 SQL의 트랜잭션 안에서 `infra/scripts/sql/campus_cycle_reset.sql`이 원장·회차·제출 대상과 업로드에서 나온 모든 행(파싱·갭·소명·검토·조정·시나리오·알림·검색 문서·Agent 기록)을 비우고, 이어서 등록 SQL이 원장 5·회차 12(모두 미개시)·제출 대상 60을 다시 넣는다. 하나라도 실패하면 정리까지 모두 되돌아간다.
4. 조직·계정·조직 배정·양식·코드표·갭 정책·감사 기록·모바일 세션은 남는다. S3 원본 객체는 지우지 않는다. 요약에서 원장 5, 회차 12, 제출 대상 60을 확인한다.

**시연 스냅숏(`mode=backup`·`mode=restore`, 12/4 리허설)**: 시연 시작 상태를 DB와 AX 작업 저장소(`/app/var/ax.db`)를 함께 떠 두고, 리허설 뒤 그 상태로 되돌린다. AX는 a2a 작업 상태·처리한 이벤트 위치·알림 중복 방지를 `ax.db`에 두므로 DB만 되돌리면 같은 장면이 "이미 처리함"으로 건너뛸 수 있다. 조직 키 파일은 필요 없다.

1. 백업: `mode=backup`, `confirm=backup-campus-snapshot`, `label=<짧은 이름>`(예: `demo-start`, 영문 소문자·숫자·하이픈 32자 이하). AX를 0개로 내려 Pod가 사라진 뒤, 일회성 Job(AX와 같은 사용자 10001)이 `pg_dump -Fc`(읽기 전용)와 `pg_restore --list` 확인, AX 볼륨의 `ax.db`(있으면 `-wal`·`-shm`)를 tar로 묶어 S3 `db-backups/campus-snapshot-<label>-<run>.dump`·`.ax.tar`(SSE)에 올리고 크기를 대조한다. 성공·실패와 관계없이 AX를 원래 개수로 다시 올린다. 요약의 S3 키를 복원 때 쓴다.
2. 복원: `mode=restore`, `confirm=restore-campus-snapshot`, `snapshot_key=<1번 요약의 .dump 키>`. 백엔드와 AX를 차례로 0개로 내리고, 현재 상태를 `campus-snapshot-pre-restore-<run>`으로 먼저 백업한다. 그다음 대상 덤프와 AX 묶음을 받아 읽을 수 있는지(묶음에는 `ax.db*`만 있는지) 확인하고, `pg_restore --clean --if-exists --single-transaction --exit-on-error`(잠금 대기 30초)로 DB를 되돌린 뒤 `ax.db*`만 바꾼다. 끝나면 백엔드·AX를 원래 개수로 올리고 롤아웃을 기다린다.
3. 복원 전에 현재 DB와 스냅숏의 Flyway 최신 버전을 비교해 다르면(백업 뒤 BE 배포로 마이그레이션이 추가됨) 아무것도 바꾸지 않고 멈춘다. 이때는 `reset` 후 다시 적재한다. DB 복원이 실패하면 한 트랜잭션이라 그대로 남고 AX도 건드리지 않는다. AX 묶음 풀기만 실패하면 요약에 그렇게 나오므로 AX를 쓰기 전에 다시 복원한다.
4. 복원은 `audit.db`(감사 기록)·`gateway.jsonl`(LLM 호출 기록)·`departments.json`·가명 목록을 건드리지 않는다. 가장 최근 `reset` 이후에 뜬 스냅숏이면 조직·계정·원장 id가 같으므로 부서 등록부를 다시 만들 필요가 없다. `reset` 전에 뜬 스냅숏을 복원하거나 `reset`을 새로 하면 원장 id가 바뀌므로 다시 만든다.
5. 복원 중에는 화면이 백엔드 오류를 보이므로 시작 전에 팀에 공지한다. 리허설 중 올린 파일의 S3 원본 객체는 DB 참조만 사라진 채 남는다.

## 6. 롤백 리허설

```sh
python3 infra/scripts/rollback_rehearsal.py --previous-image "$OLD_FE_IMAGE" \
  --candidate-image "$FE_IMAGE" --confirm-isolated \
  --output .cache/infra/frontend-rollback.json
```

로컬 Docker에서 정상 이전 버전, 정상 후보, 의도한 종료 실패, 이전 버전 복귀를 순서대로 검증한다.
내부 네트워크의 전용 컨테이너에서만 HTTP를 호출하고 실행 종료 때 소유권을 확인해 정리한다.
복구 판정에는 정상 HTTP 응답과 이전 프론트 HTML 해시의 일치를 사용한다.
결과의 복귀 시간은 로컬 컨테이너 측정치다.

운영 롤백은 이전 이미지·매니페스트와 DB 호환 여부를 확인한 뒤 되돌리는 커밋을
`main`에 반영하고 1절과 같은 방법으로 배포한다. 긴급히 이전 Deployment 리비전으로 복구해야
한다면 팀 프로젝트 포털을 통해 권한 있는 운영자에게 요청하고 복구 대상과 이전 digest를 전달한다.
복구 후 실행 digest와 서비스 응답, 복구 시간을 기록한다. DB 복구는 별도 절차를 따른다.

## 7. 팀 RDS 스키마 복원 리허설

팀 RDS의 PostgreSQL 메이저 버전을 확인하고 해당 버전 이상의 `pg_dump`를 사용한다.
`rds-credentials`는 기존 접근 권한으로 실행 중에만 주입한다. TLS를 사용하고 세션을 읽기 전용으로
설정한 뒤 `pg_dump -Fc --schema-only --schema=public --no-owner --no-acl --lock-wait-timeout=5s`로
스키마를 내보낸다. 아카이브는 접근 권한을 제한해 저장하고 SHA-256을 기록한다.

별도 PostgreSQL 18 시험 인스턴스를 빈 상태로 시작한다. 원본 접속 정보와 네트워크를 공유하지 않도록 하고,
아카이브를 `pg_restore --exit-on-error --single-transaction --no-owner --no-acl`로 복원한다.
원본과 복원본의 `public` 테이블, 열 정의, 제약조건, 인덱스, 시퀀스 정의가 일치하는지 비교한다.
Flyway 적용 버전과 성공 여부는 원본 DB에서 읽기 전용으로 확인한다. 스키마 아카이브에는 Flyway 이력 행과
업무 행이 담기지 않으므로 복원본에 연결할 앱을 기동하려면 별도 데이터 복원 절차가 필요하다.

2026-11-18 운영 스키마를 네트워크가 차단된 PostgreSQL 18에 복원해 테이블 33개, 열 276개,
제약조건 384개, 인덱스 124개, 시퀀스 32개의 정의가 일치함을 확인했다. 실제 업무 데이터 수용 전에는
팀 데이터 덤프의 저장 위치·암호화·보관 기간과 AWS 관리형 복구 가능 시점·권한을 확인한다.

## 8. 팀 S3 권한 검증

임시 Pod에서 팀 `s3-access` ServiceAccount와 `s3-config`의 버킷·리전을 사용한다.
IRSA 웹 자격 증명으로 무작위 시험 경로에 합성 파일 하나를 저장하고, 같은 객체를 내려받아 바이트를 비교한다.
객체 버전 ID가 반환되면 그 버전으로 삭제하고, 버전 ID가 없으면 시험 키만 삭제한다. 임시 Pod도 정리한다.

2026-11-18 이 절차로 업로드·다운로드·바이트 일치·시험 객체 삭제를 확인했다. 제품 BE에서 S3 저장을
활성화하는 작업에는 백엔드 `FileStorage` 구현, 새 이미지, 합성 업로드와 원본 조회 및 DB 버전 연결 검증이 필요하다.
