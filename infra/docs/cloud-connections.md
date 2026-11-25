# RDS·S3 배포 설정 연결

CELL-77 / FR-M8-05의 원본 파일 보관·DB 버전 연결에 사용할 인프라 설정이다.
Google 로그인(CELL-133 / FR-M8-01·02)은 [별도 안내](google-oauth.md)를 따른다.

## 준비된 리소스

2026-11-16 Namespace `g1-3`에서 아래 리소스의 존재와 필요한 key를 확인했다.
실제 DB 주소·사용자명·비밀번호·OAuth 비밀키는 Git에 넣지 않는다.

| 리소스 | 제공 항목 | 백엔드에서 사용할 이름 |
| --- | --- | --- |
| Secret `rds-credentials` | JDBC URL | `SPRING_DATASOURCE_URL` |
| Secret `rds-credentials` | DB 사용자명 | `SPRING_DATASOURCE_USERNAME` |
| Secret `rds-credentials` | DB 비밀번호 | `SPRING_DATASOURCE_PASSWORD` |
| ConfigMap `s3-config` | 버킷 이름 | `S3_BUCKET` |
| ConfigMap `s3-config` | 리전 | `AWS_REGION` |
| ServiceAccount `s3-access` | 팀 S3 접근용 IRSA | Pod의 `serviceAccountName` |
| Secret `harbor-cred` | 구형 Harbor 배포의 이미지 pull 인증 | 구형 Pod의 `imagePullSecrets` |

[백엔드 검토 템플릿](../k8s/backend.yaml.example)은 위 Secret·ConfigMap을 key별로
참조하고 기존 서비스 계정을 사용한다. 리소스를 재생성하거나 비밀값을 복사하지 않는다.
namespace·image는 교체가 필요한 자리표시자이므로 그대로 적용하지 않는다.
제품 배포는 [운영 Kustomize](../k8s/product/production/)에서 위 RDS·S3 참조를 사용한다.
운영 노드는 클러스터 권한으로 ECR 이미지를 가져온다.

## RDS 연결 상태

- 기존 DB Pod의 클라이언트로 읽기 전용 접속에 성공했다. 서버는 PostgreSQL18이며
  TLS 사용을 확인했다. 확인 시 `public` 스키마의 기본 테이블은 0개였다.
- 이 확인에서 데이터·스키마를 변경하지 않았다. 제품 백엔드의 기동·Flyway 마이그레이션·
  PostgreSQL18 호환성은 아직 검증하지 않았다. 현재 CI의 PostgreSQL17.11 검증과 구분한다.
- `SPRING_DATASOURCE_*`는 Spring Boot의 datasource 설정에 직접 주입한다.
  로컬 개발용 `DB_*` 기본값이나 기존 PostgreSQL Secret으로 운영 접속을 대체하지 않는다.
- 기존 DB/PVC는 유지한다. 데이터 이전·백업·복구를 검증하기 전에 삭제하지 않는다.
  제공 RDS의 복제·자동백업·보관기간·팀 단위 복구 조건도 별도 확인한다.

## S3 연결 시 사용할 설정

`S3_BUCKET`·`AWS_REGION` 주입과 `s3-access` 사용을 준비했다. 장기 Access Key를
추가하지 않고 AWS SDK의 기본 자격 증명 체인에서 IRSA 웹 자격 증명을 사용한다.
Java SDK를 선택할 때 해당 인증 방식에 필요한 모듈도 확인한다.
참고: [EKS의 Java SDK·IRSA 조건](https://docs.aws.amazon.com/eks/latest/userguide/iam-roles-for-service-accounts-minimum-sdk.html).

템플릿의 `automountServiceAccountToken: false`는 Kubernetes API용 기본 토큰의
자동 마운트를 끈다. IRSA에는 EKS 웹훅이 별도로 주입하는 토큰·환경변수가 필요하며,
실제 Pod에서 주입 여부와 S3 권한을 검증해야 한다.

현재 백엔드는 `S3_BUCKET`을 지정하면 `S3FileStorage`를 선택하고, 비어 있으면 `LocalFileStorage`를 사용한다.
운영과 같은 백엔드 이미지로 격리 리허설에서 합성 파일의 업로드·DB 버전 연결·Pod 교체 후 원본 다운로드를 검증했다.

## 배포 전 확인

1. 실제 namespace·이미지 digest·자원 한도와 위 리소스 참조를 확정한다.
2. 대상 이미지에 Google 로그인·S3 저장 구현이 포함됐는지 확인한다.
3. RDS의 호환성·마이그레이션과 기존 데이터 이전·복구 절차를 검증한다.
4. S3는 합성 파일로 저장·조회·DB 버전 연결을 검증한다. 현업 원본은 확인에 쓰지 않는다.
5. 제품앱 배포 후 실제 로그인·역할·업로드 흐름을 검증한다.

Secret·ConfigMap 값을 바꿔도 환경변수를 쓰는 기존 Pod에는 자동 반영되지 않는다.
변경된 설정을 반영할 때는 [백엔드 재시작 절차](deployment-operations.md#환경변수-설정-갱신과-백엔드-재시작)에 따라
새 Pod의 준비 상태와 변경한 기능을 확인한다.
