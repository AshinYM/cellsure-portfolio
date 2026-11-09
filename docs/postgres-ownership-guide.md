# CellSure PostgreSQL 운영·역할 안내

작성일: 2026-11-09 · 보관용 운영 메모 · 대상: 인프라 담당자와 BE 담당자

## 목적

이 문서는 로컬 개발 DB와 EKS 공유 DB의 차이, 운영 담당과 확인 항목을 정리한다. 팀원이 각자 알아서 공용 DB를 설정하거나 운영하는 방식이 아니라, **각자 로컬 DB로 개발하고 지정된 담당자가 공유 EKS DB를 운영**하는 방식으로 시작한다.

EKS 접속과 hello 테스트 배포를 확인했고, PostgreSQL 17.11을 EKS에 배포했다. `cellsure-postgres` Pod는 Ready이며 내부 Service로 인증된 SQL 접속을 확인했다. 8Gi PVC는 Bound이고, 비밀번호 Secret은 클러스터에만 저장했다. Backend 앱 연결과 백업·복구 검증은 남아 있다.

## DB 환경 구분

| 구분 | 용도 | 어디서 실행되나 | 누가 관리하나 |
| --- | --- | --- | --- |
| 로컬 PostgreSQL | 개발·개인 테스트 | 팀원 각자의 PC, Docker Compose | 각 개발자. 저장소의 `infra/dev/` 안내 사용 |
| EKS PostgreSQL | 팀 통합 시연·공유 확인 | Namespace `g1-3` 내부, PostgreSQL 17.11 | 인프라 담당, BE 백업 담당 |

로컬 DB는 각자 독립된 데이터베이스다. 로컬에서 만든 데이터가 EKS에 자동으로 올라가지 않는다. 개발 중에는 합성 데이터를 사용하고, EKS 공유 DB에는 통합 확인에 필요한 데이터만 넣는다.

## 역할

### 인프라 담당 — 주 운영자

- `infra/k8s/postgres/`의 PVC, Service, StatefulSet 설정과 ArgoCD 연결을 관리한다.
- Harbor에 PostgreSQL 이미지를 보관하고 배포 이미지 버전을 기록한다.
- `cellsure-postgres-credentials` Secret 생성·교체 절차를 관리한다. 비밀번호는 Git, 문서, 채팅, 스크린샷에 넣지 않는다.
- Pod·PVC·쿼터 상태를 확인하고, 재시작·노드 중지 후 데이터 재연결을 점검한다.
- 백업 위치와 주기를 정하고 백업 및 복구 기록을 보관한다.
- 장애 발생 시 BE 백업 담당과 원인을 확인하고, 데이터 복구 여부를 결정한다.

### BE 담당 — 앱·DB 백업 담당

- Backend의 DB 연결 설정과 스키마 마이그레이션을 관리한다.
- EKS에서는 내부 주소 `cellsure-postgres:5432`를 사용한다. DB 이름과 사용자는 `cellsure`다.
- DB 비밀번호를 앱 이미지나 코드에 넣지 않고, 배포 환경에서 Secret 참조로 주입한다.
- 스키마 변경 전 백업 필요성을 확인하고, 변경 후 핵심 API와 데이터 기록을 점검한다.
- 주 운영자가 부재할 때 정해진 절차에 따라 상태 확인과 백업·복구를 지원한다.

### 나머지 팀원

- 저장소의 팀원 개발 안내에 따라 각자 로컬 DB를 실행한다.
- 로컬 DB를 공유하거나 인터넷에 공개하지 않는다.
- DB가 필요한 화면/API 개발은 Backend 계약과 합성 데이터를 사용한다.
- EKS DB에 직접 접속하거나 데이터를 수정할 필요가 있으면 인프라·BE 담당과 먼저 조율한다.

한 사람이 휴가·부재 중이어도 복구할 수 있도록 BE 담당자 한 명을 백업 운영자로 지정한다. 실제 이름과 연락 방법은 팀 내부에서 정하고 이 문서에는 비밀번호나 토큰을 적지 않는다.

## BE가 앱에서 연결할 값

| 설정 | EKS 값 |
| --- | --- |
| Host | `cellsure-postgres` |
| Port | `5432` |
| Database | `cellsure` |
| Username | `cellsure` |
| Password | Secret `cellsure-postgres-credentials`의 `POSTGRES_PASSWORD` |

서비스는 ClusterIP라 클러스터 내부 앱에서만 접근한다. DB용 외부 도메인이나 Ingress는 만들지 않는다. 로컬 개발은 `docs/team-local-setup.md`에 적힌 localhost 접속값을 사용한다.

## 운영 순서

### 첫 배포 전

1. 운영진 가이드에 나온 `ebs-sc`, `harbor-cred`, PVC·쿼터 사용 가능 여부를 확인한다.
2. 공식 PostgreSQL 이미지를 `linux/amd64`로 팀 Harbor에 복사한다. 기준 이미지와 태그는 `infra/k8s/postgres/README.md`에 따른다.
3. 비밀번호를 Git에 남기지 않는 방법으로 `cellsure-postgres-credentials` Secret을 Namespace `g1-3`에 만든다.
4. 매니페스트를 렌더링하고 서버 측 dry-run으로 확인한다.
5. ArgoCD 앱이 매니페스트를 추적하도록 연결하고, 검토 후 동기화한다.
6. StatefulSet·Pod·Service·PVC가 준비됐는지 확인한다.
7. BE에서 연결과 스키마 마이그레이션을 확인한 후 합성 데이터로 읽기·쓰기를 점검한다.
8. 백업을 한 번 만들고 별도 위치에 보관한 뒤, 빈 DB에 복원하는 절차를 확인한다.

현재 PostgreSQL ArgoCD 앱은 main의 매니페스트와 동기화되어 Healthy다. StatefulSet은 1/1 Ready, 8Gi PVC는 Bound이며 내부 Service를 통한 DB 인증 접속을 확인했다. Backend 앱 연결은 아직 확인하지 않았다. StatefulSet은 단일 복제본이며, PVC는 백업이 아니다. 자동 백업·고가용성·시점 복구가 설정됐다고 가정하지 않는다.

### 평상시 점검

- Pod가 Ready인지, 재시작이 반복되지 않는지 확인한다.
- PVC가 Bound인지와 사용량이 8Gi 한도에 가까워지는지 확인한다.
- 팀 쿼터의 CPU·메모리·스토리지 사용량을 확인한다.
- 정해둔 백업 주기에 따라 dump를 만들고, 백업 성공 여부와 보관 위치를 확인한다.
- EKS 노드가 매일 내려가는 환경이므로 다음 운영일에 Pod가 다시 Ready가 되고 PVC가 재부착됐는지 확인한다.
- PostgreSQL 이미지나 Secret을 바꿀 때 BE 담당에게 변경 시점과 연결 영향을 알린다.

### 장애·복구

1. 인프라 담당이 Pod 상태와 이벤트, PVC 상태, 쿼터, 최근 변경을 확인한다.
2. BE 담당이 앱 로그와 DB 연결 오류, 최근 마이그레이션을 확인한다.
3. 재시작만으로 해결되지 않으면 임의로 PVC를 삭제하거나 새 DB로 교체하지 않는다.
4. 백업 존재 여부와 마지막 정상 시점을 확인하고, 복구가 필요하면 BE 백업 담당과 함께 복원한다.
5. 복구 후 앱 연결, 핵심 데이터, 백업 재개 여부를 확인하고 원인·조치·데이터 손실 여부를 기록한다.

## 변경·보안 원칙

- DB 비밀번호, AWS 키, Harbor 자격 증명, ArgoCD 토큰은 문서나 Git에 기록하지 않는다.
- Secret은 비밀번호를 감추는 전달 방식일 뿐, 현재 클러스터의 저장 암호화 여부는 별도 확인이 필요하다.
- StatefulSet/PVC를 삭제하면 데이터가 사라지거나 복구가 어려울 수 있으므로 데이터 보존을 확인하지 않은 삭제·초기화를 하지 않는다.
- PVC 크기 변경, DB 버전 변경, 비밀번호 교체, 마이그레이션은 BE 담당과 사전 조율하고 변경 이력을 남긴다.
- 매니페스트 변경은 Git에서 수행하고, 실행 중인 Pod를 수동 편집해 설정을 바꾸지 않는다.
- 공유 DB에 실제 민감 데이터를 넣지 않는다. 데이터 사용 범위는 기획·보안 합의에 따른다.

## 운영 인수인계 체크리스트

새 운영자에게는 비밀값 대신 접근 절차와 현재 상태를 전달한다.

- [ ] 주 운영자와 백업 운영자 지정
- [ ] ArgoCD 앱과 매니페스트 경로 확인
- [ ] Harbor 이미지 태그와 원본 버전 확인
- [ ] Secret 이름·key 및 안전한 교체 절차 확인
- [ ] PVC 상태·사용량과 쿼터 확인
- [ ] 마지막 백업 시각·보관 위치·복원 확인 일자 기록
- [ ] 노드 중지 후 재기동 점검 결과 기록
- [ ] 미해결 장애·주의할 마이그레이션 기록

## 관련 문서

- [PostgreSQL 배포 매니페스트 안내](../infra/k8s/postgres/README.md)
- [팀원 로컬 개발 시작 안내](team-local-setup.md)
- [인프라 안내](../infra/README.md)
