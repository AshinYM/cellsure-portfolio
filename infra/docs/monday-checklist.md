# 11/9 EKS 제공 후 확인·실행 순서

현재 클러스터 접속·배포는 하지 않았습니다. **별도 EC2는 제공되지 않으며 제공 EKS를 사용합니다.** 개인 AWS 자원이나 LoadBalancer를 임의 생성하지 않습니다.

## 운영진에게 확인할 정보

| 영역 | 확인할 내용 | 기록 |
| --- | --- | --- |
| 접속 | kubeconfig 제공·VPN·명시적 context·namespace·사용 기간 | 미제공 |
| 권한 | Deployment/Service/ConfigMap/Secret/PVC 생성·로그·exec·Port-forward | 미확인 |
| 자원 | CPU/RAM quota·LimitRange·Pod 수·기본 request/limit | 미확인 |
| 저장 | StorageClass·PVC 용량/접근 모드·볼륨 유지·스냅샷/백업 저장 위치 | 미확인 |
| 중지/재시작 | 평일 09~19시, 19시 처리·유예·09시 시작, 데이터/Pod/Job 유지 범위 | 시간 제한만 확인 |
| DB | EKS 내부 사용·외부 관리형 DB 허용, 네트워크·권한·백업 책임 | 미확인 |
| 이미지 | registry·저장 경로·인증·Push/Pull 권한·빌드 방식·CPU 아키텍처 | 미확인 |
| 외부 접속 | 제공 Ingress·도메인·TLS·경로·OAuth callback 주소 | 미확인 |
| S3 | 버킷·리전·IAM/서비스 계정 연동·암호화·업/다운로드 권한 | 미확인 |
| GPU | 11/16 시작 예정, 노드/GPU/VRAM·할당 기간·영속 모델 경로·이후 시연 방식 | 사양 미확인 |
| 운영 | 로그 보관·조회 범위, 종료 시 작업 처리·장애 문의·백업/복원 | 미확인 |

## 정보 수령 후 실행

1. 접속 파일은 저장소 밖에 보관하고 전달된 context·namespace를 확인합니다. 다른 교육 클러스터의 현재 context를 그대로 쓰지 않습니다.
2. `bash infra/scripts/eks-preflight.sh PROVIDED_CONTEXT PROVIDED_NAMESPACE`로 읽기 전용 점검을 합니다. 이 스크립트는 Secret 내용·raw kubeconfig를 출력하거나 리소스를 생성하지 않습니다. `UNAVAILABLE`은 정상 완료가 아니라 권한/연결 추가 확인 사항입니다.
3. quota·registry·CPU 아키텍처를 확인한 후 배포 단위와 이미지 태그/digest를 정합니다. Java 21 런타임 이미지는 준비됐지만 앱 기동 검증은 별도입니다.
4. 실제 앱의 실행 포트·필수 설정·상태 확인 경로·종료 정책을 맞춥니다. `infra/k8s/backend.yaml.example`은 검토 예시이며 namespace/image/자원/권한을 수정하기 전 적용하지 않습니다.
5. 제공 namespace에 최소 앱을 배포하고 rollout·Pod 로그·Service/Port-forward를 확인합니다. 제공 외부 접속 방식이 정해진 뒤 Ingress·TLS·OAuth callback을 연결합니다.
6. PVC/DB 방식을 정한 뒤 테스트 데이터로 Pod 재생성·예정된 중지/재시작·백업 복원 후 수치 일치를 검증합니다. 현재 로컬 Docker 검증이 EKS 데이터 유지를 증명하지는 않습니다.
7. 중단된 파싱·메일 작업의 재개·중복 방지·종료 유예를 BE/CORE와 실제 앱에서 검증합니다. DB·원본 파일·모델 파일의 저장 위치를 각각 기록합니다.

## 배포 예시의 한계

예시는 Deployment 1개와 ClusterIP Service만 포함하며 DB·PVC·Ingress·GPU·IAM을 생성하지 않습니다. 예시 CPU/RAM과 포트는 제안값입니다. TCP startup/readiness는 포트가 열렸는지만 확인하므로 실제 앱의 준비 상태·DB 연결·의존성 정책과 함께 HTTP probe를 설계해야 합니다. liveness를 임의로 DB 상태와 묶어 재시작 루프를 만들지 않습니다.

`automountServiceAccountToken: false`는 기본 API 접근을 막는 예시입니다. S3용 workload identity/IRSA/Pod Identity 제공 방식에 따라 서비스 계정·토큰 정책을 다시 확인합니다. Kubernetes Secret을 쓰는 것만으로 민감 수치·소명·검색 데이터의 필드 암호화가 완료되지는 않습니다.
