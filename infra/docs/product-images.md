# 제품 이미지 CI와 캠퍼스 ECR 배포

CELL-24·CELL-123 / FR-M8-01·05.

| 실행 조건 | FE·BE 검증 | ECR 게시 및 EKS 배포 |
| --- | --- | --- |
| 관련 PR 또는 기존 CI 수동 실행 | GitHub-hosted runner에서 각 서비스 테스트·이미지 빌드 | 해당 없음 |
| 배포 관련 파일이 바뀐 `main` push | 캠퍼스 러너에서 같은 커밋의 두 서비스 테스트·이미지 빌드 | 두 빌드 성공 후 실행 |

## 최초 설정

1. 광주캠퍼스 네트워크에 연결된 Apple Silicon 맥에 Docker Desktop, AWS CLI v2, kubectl, Python 3.10 이상을 준비한다.
   `uname -sm`에서 `Darwin arm64`를 확인하고, 러너를 실행할 계정에서 Docker Desktop을 켠다.
   GitHub 저장소 **Settings → Actions → Runners → New self-hosted runner**에서 **macOS / ARM64**를 선택한다.
   화면의 설치 명령을 맥에서 실행하고 `./config.sh`의 등록 명령 끝에 `--labels cellsure-campus`를 붙인다.
   `./run.sh`를 실행한 뒤 Runners 화면에서 `macOS`, `ARM64`, `cellsure-campus` 라벨과 Idle 상태를 확인한다.
2. **Settings → Secrets and variables → Actions → Variables**에서 저장소 변수 `CAMPUS_DEPLOY_CONFIG`에
   운영진이 전달한 팀 JSON을 등록한다. GitHub CLI가 인증돼 있다면 JSON 파일을 표준입력으로 넘길 수 있다.

   ```sh
   gh variable set CAMPUS_DEPLOY_CONFIG --repo SKALA4-YS/CELLSURE < "$CAMPUS_CONFIG_JSON"
   ```

   JSON에는 AWS 계정·역할·대상 클러스터·ECR·캠퍼스 대역이 들어 있다. Git에 올리지 않는다.
   AWS 인증은 OIDC로 발급한 단기 세션을 사용한다.
   ECR 게시 전 AWS STS가 반환한 계정을 설정과 대조하고 불일치하면 배포를 중단한다.
3. [배포 전후 점검](deployment-operations.md#1-배포-전후-점검)과 기존 운영 상태를 확인한 뒤
   워크플로 변경을 `main`에 반영한다. 배포 변수가 비어 있으면 작업이 생략되고,
   조건에 맞는 러너가 오프라인이면 대기한다. 배포가 끝날 때까지 맥과 Docker Desktop을 켜 둔다.

## 이미지와 배포 이력

백엔드 테스트에 쓰는 PostgreSQL은 Docker로 실행하고 임시 루프백 포트로 연결한다.
Gradle이 끝나면 테스트 컨테이너를 정리한다. EKS에서 실행할 FE·BE 이미지는 `linux/amd64`로 빌드한다.

팀 ECR 저장소에 `backend-<전체 Git SHA>`, `frontend-<전체 Git SHA>` 태그를 게시한다.
한 이미지가 이미 게시된 실행을 같은 SHA로 재시도하면 ECR의 기존 digest를 사용한다.
Deployment는 태그와 digest를 함께 참조한다. 태그는 변경사항을 찾을 때 쓰고,
digest는 실행할 이미지를 지정한다. 러너의 Summary에 두 이미지의 digest와 결과가 남는다.

첫 전환에서 클러스터가 허용하는 `nginx` Ingress 클래스와 캠퍼스 IP 제한을 적용한다.
기존 TLS·RDS·OAuth·S3 참조를 유지한다. 이후 운영 설정이 같으면 이미지와 rollout만 갱신한다.
새 GitHub Actions 아티팩트와 캐시는 생성하지 않는다.

## 실패 시 확인

- 대기 상태가 계속되면 러너 연결, 라벨, Docker 서비스, 캠퍼스 네트워크를 확인한다.
- OIDC 인증이 실패하면 팀 가이드의 저장소·`main`·캠퍼스 네트워크 조건과 Role 설정을 확인한다.
- ECR 게시가 실패하면 태그 조회·게시 권한과 저장소 할당을 캠퍼스 운영진에게 확인한다.
- 클러스터 적용이나 rollout이 실패하면 Actions의 오류와 Pod 상태를 확인한다.
  이미지가 올라갔더라도 rollout과 HTTP 확인을 마친 실행을 배포 성공으로 기록한다.

[GitHub OIDC 인증](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) ·
[ECR 태그 불변성](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-tag-mutability.html)
