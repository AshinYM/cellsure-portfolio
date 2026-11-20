# EKS PostgreSQL for CellSure

RDS 대신 Namespace `g1-3` 안에서 PostgreSQL 17.11 단일 인스턴스를 실행하는 목표 설정이다. Backend는 내부 Service `cellsure-postgres:5432`로 접속한다. 데이터는 기존 팀 가이드의 `ebs-sc` StorageClass를 사용하는 8Gi PVC에 둔다. DB는 외부 Ingress로 공개하지 않는다.

## 설정

`cellsure-postgres-credentials` Secret을 먼저 Namespace `g1-3`에 준비한다. 필요한 key는 `POSTGRES_PASSWORD` 하나다. 실제 비밀번호를 Git·채팅·로그에 기록하거나 출력하지 않는다. Secret 생성·운영 절차는 팀 합의된 비밀 관리 방법으로 처리한다. 현재 제공된 클러스터 Secret의 암호화 설정 여부는 별도로 확인한다.

클러스터 가이드의 Harbor pull Secret `harbor-cred`를 사용한다. PostgreSQL 이미지는 공식 amd64 변형을 팀 Harbor로 복사하고 `g1-3/postgres:17.11-amd64` 태그로 올린다.

```sh
docker pull postgres:17.11-bookworm@sha256:73bedc9eaa0121b92b9b26bb52e5141b3f6f37479c7ef913c0160455763ca80a
docker tag postgres:17.11-bookworm@sha256:73bedc9eaa0121b92b9b26bb52e5141b3f6f37479c7ef913c0160455763ca80a harbor.skala-gj.com/g1-3/postgres:17.11-amd64
docker push harbor.skala-gj.com/g1-3/postgres:17.11-amd64
```

반드시 amd64 manifest digest를 사용한다. Apple Silicon에서 단순히 `--platform linux/amd64`로 pull해도 로컬 이미지 저장소가 arm64를 가리킬 수 있으므로, 위처럼 amd64 전용 manifest digest로 확인·고정한다. 배포 매니페스트도 Harbor가 반환한 digest에 고정한다. 이미지를 갱신할 때는 새 태그와 digest를 확인하고 StatefulSet을 함께 수정한다.

## 배포

이 경로는 RDS를 사용하는 제품 배포와 별도로 관리한다. PostgreSQL 변경이 승인되면 캠퍼스 네트워크에서 승인된 Git 커밋을 체크아웃하고, 매니페스트 렌더링과 서버 측 dry-run을 확인한다.

```sh
kubectl kustomize infra/k8s/postgres
kubectl --context g1-3 --namespace g1-3 apply --dry-run=server -k infra/k8s/postgres
```

운영자에게 아래 조건을 확인한 뒤 승인 범위에 맞춰 이 경로에 `kubectl apply -k`를 사용한다.

- namespace의 `ebs-sc` StorageClass가 사용 가능하고 EBS/PVC 사용이 허용됨
- `harbor-cred` Secret이 있고 위 PostgreSQL 이미지가 Harbor에 push됨
- Secret 준비 완료
- 팀 쿼터 내 CPU 200m/500m, 메모리 512Mi/1Gi 및 저장 공간 8Gi 할당

## 접속과 점검

Backend Deployment에 다음 비밀 없는 환경 설정을 연결한다. 비밀번호는 동일 Secret을 `secretKeyRef`로 주입한다.

| 항목 | 값 |
| --- | --- |
| Host | `cellsure-postgres` |
| Port | `5432` |
| Database | `cellsure` |
| User | `cellsure` |
| Password | Secret `cellsure-postgres-credentials`, key `POSTGRES_PASSWORD` |

캠퍼스에서 설정을 적용한 뒤 다음을 점검한다.

```sh
kubectl --context g1-3 --namespace g1-3 rollout status statefulset/cellsure-postgres --timeout=180s
kubectl --context g1-3 --namespace g1-3 get statefulset,pod,service,pvc -l app.kubernetes.io/name=cellsure-postgres
```

## 데이터와 복구

StatefulSet과 PVC의 설정은 Git에서 관리한다. Pod 재생성 때 PVC가 다시 붙는다. 백업은 앱 합성 데이터의 DB dump를 별도로 보관하고, 새 빈 DB에 복원해 행과 값이 일치하는지 확인하는 방식으로 검증한다. EKS 노드 일일 중지와 재기동 뒤에도 PVC가 다시 연결되는지 검증한다. 8Gi 초과가 예상되면 사용량 근거로 운영진과 조정하고 임의로 PVC 크기를 늘리지 않는다.

이 설정은 StatefulSet 단일 복제본과 PVC를 포함한다. 자동 백업·고가용성·시점 복구를 제공하지 않는다. pgvector 확장은 이번 MVP DB에 설치하지 않는다. AI/Data가 고도화에서 필요성을 확인하면 별도 확장·이미지·마이그레이션 검토를 한다.
