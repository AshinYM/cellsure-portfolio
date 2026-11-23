# 제품 이미지 CI와 캠퍼스 ECR 배포

CELL-24·CELL-123 / FR-M8-01·05.

| 실행 조건 | FE·BE 검증 | ECR 게시 및 EKS 배포 |
| --- | --- | --- |
| 관련 PR 또는 기존 CI 수동 실행 | GitHub-hosted runner에서 각 서비스 테스트·이미지 빌드 | 해당 없음 |
| 배포 관련 파일이 바뀐 `main` push | 캠퍼스 러너에서 같은 커밋의 두 서비스 테스트·이미지 빌드 | 두 빌드 성공 후 실행 |

## 최초 설정

1. 광주캠퍼스 네트워크에 연결된 전용 Linux x64 PC에 Docker, AWS CLI v2, kubectl, Python 3.10 이상을 준비한다.
   GitHub 저장소 **Settings → Actions → Runners**에서 이 저장소 전용 self-hosted runner를 등록하고
   `cellsure-campus` 라벨을 추가한다. 등록 상태가 Idle인지 확인한다.
2. **Settings → Secrets and variables → Actions → Variables**에서 저장소 변수 `CAMPUS_DEPLOY_CONFIG`에
   운영진이 전달한 팀 JSON을 등록한다. GitHub CLI가 인증돼 있다면 JSON 파일을 표준입력으로 넘길 수 있다.

   ```sh
   gh variable set CAMPUS_DEPLOY_CONFIG --repo SKALA4-YS/CELLSURE < "$CAMPUS_CONFIG_JSON"
   ```

   JSON에는 AWS 계정·역할·대상 클러스터·ECR·캠퍼스 대역이 들어 있다. Git에 올리지 않는다.
   AWS 인증은 OIDC로 발급한 단기 세션을 사용한다.
3. [배포 전후 점검](deployment-operations.md#1-배포-전후-점검)과 기존 운영 상태를 확인한 뒤
   워크플로 변경을 `main`에 반영한다. 등록 전에는 배포 작업이 생략된다.
   등록을 마친 뒤 처음 들어오는 배포 관련 변경에서 전환이 실행된다.

## 이미지와 배포 이력

팀 ECR 저장소에 `backend-<전체 Git SHA>`, `frontend-<전체 Git SHA>` 태그를 게시한다.
한 이미지가 이미 게시된 실행을 같은 SHA로 재시도하면 ECR의 기존 digest를 사용한다.
Deployment는 태그와 digest를 함께 참조한다. 태그는 변경사항을 찾을 때 쓰고,
digest는 실행할 이미지를 지정한다. 러너의 Summary에 두 이미지의 digest와 결과가 남는다.

첫 전환에서 운영 Ingress를 `public-nginx`로 적용하고 캠퍼스 IP 제한을 설정한다.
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
