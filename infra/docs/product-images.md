# 제품 이미지 CI와 Harbor

CELL-24·CELL-123의 제품 이미지 공급 단계다. FE·BE 앱 소스나 운영 DB를 변경하지 않는다.
실제 배포 설정은 [제품 배포 준비](../k8s/product/README.md)를 따른다.

## 실행 범위

| 실행 | FE·BE 테스트·로컬 이미지 | Harbor push | 클러스터 배포 |
| --- | --- | --- | --- |
| 관련 경로가 바뀐 PR | 실행 | 실행하지 않음 | 실행하지 않음 |
| 관련 경로가 바뀐 main push | 실행 | 테스트·빌드 성공 후 실행 | 실행하지 않음 |
| Actions에서 main 수동 실행 | 실행 | 테스트·빌드 성공 후 실행 | 실행하지 않음 |
| 다른 브랜치에서 수동 실행 | 실행 | 실행하지 않음 | 실행하지 않음 |

`Frontend React Vite`와 `Backend Java 21 Gradle`을 재사용한다. 각 서비스의 변경 경로가
달라 한쪽만 실행될 수 있다. 같은 소스 revision의 두 이미지를 준비하려면 main에서
두 워크플로를 수동 실행하고 둘 다 성공했는지 확인한다. 수동 실행 전에도 AGENTS의
Actions 사용량 고지를 따른다.

프론트는 Node24.22.2의 lockfile 설치·전체 테스트·실제 API 번들·Nginx 런타임을 검증한다.
백엔드는 Java21·CI 임시 PostgreSQL17.11에서 테스트·bootJar·런타임 이미지를 만든다.
두 이미지는 linux/amd64이며 UID101/10001로 실행한다. 운영 RDS PostgreSQL18의 권한·
마이그레이션·통합 검증은 별도다. PR의 게시 단계가 SKIPPED인 것은 의도한 동작이며
실제 Harbor 인증·push 성공 근거로 사용하지 않는다.

## 인증과 태그

기존 GitHub Actions Secrets를 사용한다.

| Secret | 용도 |
| --- | --- |
| HARBOR_USERNAME | 팀 CI robot 사용자명 |
| HARBOR_PASSWORD | 해당 robot의 비밀값 |

실제 값은 저장소·명령 인자·로그에 넣지 않는다. 게시 단계에서만 Secret을 주입하고
비밀번호는 Docker 로그인 표준입력으로 전달한다. 별도 임시 DOCKER_CONFIG를 쓰고
실패 시에도 폴더를 정리한다. Harbor 게시 인증에는 팀 CI robot 계정을 사용한다.

게시 도구는 팀 저장소·main·push/workflow_dispatch를 확인하고, checkout SHA와 실행 SHA,
이미지 linux/amd64·비루트 UID를 확인한다. PR·fork·다른 ref는 게시 전에 거부한다.

이미지는 아래 태그를 사용한다.

```text
harbor.skala-gj.com/g1-3/frontend:<전체커밋SHA>-<run_id>-<run_attempt>
harbor.skala-gj.com/g1-3/backend:<전체커밋SHA>-<run_id>-<run_attempt>
```

재실행마다 attempt가 달라져 기존 태그를 덮어쓰지 않는다. push가 반환한 digest를
확인하고 `이미지@sha256:...` manifest 조회까지 성공해야 게시 성공을 기록한다.
성공 실행의 Summary에는 tag·digest·불변 참조·source SHA가 남는다. 새 artifact·캐시를
업로드하지 않는다. CI 내부 Docker 이미지·빌드 레이어는 해당 runner 안에서만 사용한다.

## 캠퍼스에서 제품 배포하기

1. 두 서비스의 성공한 main 실행과 이미지 digest를 확인한다.
2. [배포 예시](../k8s/product/README.md)의 검토 경로에서 해당 서비스를 digest 참조로
   교체한다. 같은 이미지의 태그만 다시 덮어쓰지 않는다.
3. 배포 설정 PR에 이미지 source SHA·digest·CI 링크와 RDS/S3 준비 상태를 적고 변경 내용과 검사 결과를 확인한다.
4. 최종 main 병합 후 캠퍼스 네트워크에서 해당 배포 커밋을 체크아웃하고
   [kubectl 배포 절차](deployment-operations.md#1-배포-전후-점검)에 따라 production overlay를 적용한다.

이미지 게시 도구는 Harbor 이미지 게시와 검증을 담당한다.
main 최종 병합과 테스트·빌드 검증은 [저장소 협업 규칙](../../CONTRIBUTING.md)을 따른다.

## 확인과 문제 해결

```sh
python3 -m unittest discover -s infra/scripts/tests
```

- Harbor 게시 단계 실패: Secret 이름·robot 권한/만료·네트워크·팀 프로젝트10GiB 용량을 확인한다.
  CLI의 원문 오류는 비밀값 노출 방지를 위해 게시 도구가 출력하지 않는다.
- 오래된 이미지 정리는 사용 중인 digest를 먼저 확인한 뒤 별도로 수행한다. 이 CI는 태그를 삭제하지 않는다.
- Summary에 digest가 없다면 실제 게시 완료로 처리하지 않는다. PR CI 성공만으로 게시됐다고 판단하지 않는다.
- 이 워크플로 변경을 main에 병합한 뒤 최초 main 게시 성공을 확인해야 실제 연결 검증이 끝난다.

공식 참고: [Docker push](https://docs.docker.com/reference/cli/docker/image/push/) ·
[Docker login](https://docs.docker.com/reference/cli/docker/login/) ·
[GitHub 실행 조건](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)
