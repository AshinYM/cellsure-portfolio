# CellSure 팀원 개발 시작 안내

작성일: 2026-11-09 · 대상: FE·BE 등 로컬 개발을 시작하는 팀원 · 팀 내부 공유용

## 1. 어디까지 준비됐나요?

로컬 PostgreSQL 실행 도구, Java 21 런타임, CI 설정과 EKS 테스트 배포 경로가 준비됐습니다. 팀 공통 Harbor·ArgoCD·GitHub Secrets와 hello 테스트 배포는 이미 설정했으므로 팀원이 반복해서 만들지 않습니다.

팀원은 **저장소 받기 → 개발 도구 설치 → 로컬 DB 실행 → 작업 브랜치에서 앱 개발** 순서로 시작합니다. 이 과정에는 AWS 계정 설정이나 EKS·Harbor·ArgoCD 접속이 필요하지 않습니다.

현재 main 확인 기준으로 실행 가능한 FE·BE 초기 프로젝트는 아직 없습니다. 아래 DB 실행은 앱 실행과 별개입니다. 이후 초기 프로젝트가 들어오면 해당 폴더 README를 우선 확인합니다.

## 2. 저장소 받기

Private 저장소이므로 먼저 GitHub에서 팀 저장소 접근 권한을 확인합니다. Git이 설치된 터미널에서 실행합니다.

```bash
git clone https://github.com/SKALA4-YS/CELLSURE.git
cd CELLSURE
```

이미 받은 팀원은 작업 중인 변경을 커밋하거나 안전하게 보관한 뒤 main을 갱신합니다.

```bash
git switch main
git pull --ff-only origin main
```

저장소: https://github.com/SKALA4-YS/CELLSURE

## 3. 개발 도구 설치

| 대상 | 필요한 도구 | 확인 명령 |
| --- | --- | --- |
| 공통 | Git | `git --version` |
| DB를 실행하는 팀원 | Docker Desktop, Docker Compose v2 이상 | `docker version`, `docker compose version` |
| DB 실행 도구 사용 | Python 3 | `python3 --version` |
| FE | Node.js 24.22.2, npm 11.19.1 | `node --version`, `npm --version` |
| BE | JDK 21 | `java -version` |

도구 설치 경로:

- Git: https://git-scm.com/downloads
- Docker Desktop: https://www.docker.com/products/docker-desktop/
- Python: https://www.python.org/downloads/
- Node.js: https://nodejs.org/en/download
- JDK 21: https://adoptium.net/temurin/releases/?version=21

Docker Desktop은 설치 후 **앱을 실행**해야 합니다. `docker version`에서 Client와 Server가 모두 확인돼야 DB를 실행할 수 있습니다. FE 도구 버전은 저장소의 `design-fe/.nvmrc`·`.node-version` 기준입니다. nvm 사용자는 `design-fe/`에서 `nvm install`, `nvm use`로 맞출 수 있습니다.

Windows에서는 Python 실행 명령이 `py -3`일 수 있습니다. `python3`가 인식되지 않으면 아래 명령의 `python3`를 `py -3`으로 바꿉니다. Docker Desktop의 Linux 컨테이너 실행 환경을 사용합니다.

## 4. 로컬 DB 실행

**`CELLSURE` 저장소 루트**에서 순서대로 실행합니다.

```bash
python3 infra/dev/manage.py init
python3 infra/dev/manage.py config
python3 infra/dev/manage.py up
python3 infra/dev/manage.py status
```

| 명령 | 하는 일 |
| --- | --- |
| `init` | 자기 PC의 로컬 설정과 무작위 DB 비밀번호 생성. 기존 파일은 보존 |
| `config` | Docker Compose 설정 검사 |
| `up` | DB 컨테이너 실행 및 준비 상태 대기 |
| `status` | DB 컨테이너 상태 확인 |

첫 실행에는 PostgreSQL 이미지를 내려받으므로 인터넷 연결과 시간이 필요합니다. `status` 결과에서 DB가 실행 중이며 `healthy`인지 확인합니다.

이 DB는 **각 팀원 PC의 독립된 개발 DB**입니다. 다른 팀원의 DB나 EKS DB와 자동으로 공유되지 않습니다. 업무 테이블·마이그레이션·샘플 데이터는 이 명령으로 자동 적재하지 않습니다.

### DB 접속 정보

DBeaver 등 DB 도구 또는 BE의 개인 로컬 설정에서 사용합니다.

| 항목 | 값 |
| --- | --- |
| DB 종류 | PostgreSQL |
| Host | `127.0.0.1` |
| Port | `15432` |
| Database | `cellsure_dev` |
| User | `cellsure` |
| Password | 자기 PC의 `infra/dev/.secrets/postgres_password` 파일 내용 |

위 값은 기본 로컬 설정 기준입니다. 비밀번호는 편집기로 자기 PC에서만 확인하고 채팅·노션·스크린샷·Git에 공유하지 않습니다. 해당 파일과 `infra/dev/.env`는 Git 제외 대상입니다. 비밀번호 파일을 변경해도 이미 생성된 DB의 비밀번호는 자동으로 바뀌지 않습니다.

DB는 localhost에만 열려 있습니다. 별도 공유 DB로 사용하려고 네트워크 공개 설정을 바꾸지 않습니다. 로컬 PostgreSQL 버전은 운영 DB 버전 확정과 별개입니다.

## 5. 자기 앱 개발 시작

작업 전에 main에서 목적에 맞는 브랜치를 만듭니다. 아래 이름은 예시이며 맡은 작업에 맞게 바꿉니다.

```bash
git switch -c feat/upload-screen
```

| 폴더 | 작업 영역 |
| --- | --- |
| `design-fe/` | React + Vite 사용자 화면 |
| `be/` | Spring Boot 업무 API |
| `ai-data/` | 파싱·정규화·평가 및 AI/Data 영역 |
| `infra/` | 공통 DB 실행·컨테이너·CI·배포 설정 |

### FE

FE 초기 프로젝트는 담당자가 한 번 생성해 공유합니다. 다른 팀원은 중복으로 새 프로젝트를 만들지 않고, 반영된 코드를 받습니다. 초기 생성 시 기존 README와 버전 설정을 보존하고 `package-lock.json`을 함께 커밋합니다.

**실제 `package.json`과 `package-lock.json`이 들어온 후** 다음 명령으로 설치·빌드합니다.

```bash
cd design-fe
npm ci
npm run build
```

개발 서버 실행 명령·포트는 초기 프로젝트의 `package.json`과 README를 따릅니다. 아직 정해지지 않은 실행 명령을 가정하지 않습니다. FE만 작업하며 DB를 직접 쓰지 않는 경우 로컬 DB 기동은 필수가 아닙니다. 비밀번호·API 키는 브라우저로 전달되는 프론트 코드나 환경변수에 넣지 않습니다.

### BE

BE 초기 프로젝트 담당자가 Java 21·Gradle Wrapper 프로젝트를 공유합니다. 다른 팀원은 동일한 Wrapper를 사용합니다. 기존 `be/README.md`를 보존합니다.

**Gradle Wrapper와 Spring Boot 프로젝트가 들어온 후** 저장소 루트에서 준비된 빌드 도구를 실행할 수 있습니다.

```bash
python3 infra/scripts/build_backend.py --tag cellsure-backend:local
```

이 명령은 테스트·bootJar·로컬 이미지 빌드를 수행하며 이미지를 Harbor에 올리거나 EKS에 배포하지 않습니다. Docker가 실행 중이어야 합니다. 앱 실행 명령·서버 포트·DB 환경변수 이름·헬스체크 경로는 BE 초기 프로젝트의 README와 합의된 실행 조건을 따릅니다. 실제 접속 비밀번호는 개인 로컬 설정으로 주입합니다.

## 6. 매일 작업하는 순서

1. 최신 팀 변경을 받고 작업 브랜치를 확인합니다. 수정 중인 파일이 있으면 먼저 보관합니다.
2. DB가 필요한 경우 Docker Desktop을 켜고 `python3 infra/dev/manage.py up`을 실행합니다.
3. 담당 앱의 README에 따라 앱을 실행하고 개발합니다.
4. 작업 파일만 선택해 커밋하고 브랜치를 Push한 뒤 PR을 만듭니다.
5. PR의 변경 내용과 해당 테스트·빌드 결과를 확인합니다. main 병합은 전담 Infra 담당자가 진행합니다. 팀원 리뷰는 필요할 때 요청합니다.

커밋·PR 제목은 `type(scope): 한글 설명` 형식으로, 50자 이내·명사형·끝 마침표 없이 작성합니다. 예: `feat(web): 파일 업로드 화면 추가`.

작업 후 DB를 멈출 때는 저장소 루트에서 실행합니다.

```bash
python3 infra/dev/manage.py down
```

이 명령은 DB 컨테이너를 정리하고 데이터 볼륨은 유지합니다. 다음 `up`에서 기존 데이터를 사용합니다. Docker의 볼륨 삭제·초기화는 데이터가 사라질 수 있으므로 일반 종료 용도로 사용하지 않습니다.

## 7. 막히면 확인할 것

| 증상 | 먼저 확인할 내용 |
| --- | --- |
| 저장소를 못 받음 | GitHub 로그인과 Private 저장소 접근 권한 |
| `python3`를 찾을 수 없음 | Python 설치·PATH. Windows는 `py -3 --version` 확인 |
| Docker 연결 오류 | Docker Desktop 실행 여부. `docker version`에서 Server 확인 |
| 포트 사용 중 오류 | 다른 로컬 DB나 컨테이너가 `15432`를 쓰는지 확인 |
| DB 비밀번호 오류 | 자기 PC의 비밀번호 파일·DB 이름·사용자·포트 확인. 기존 비밀번호 파일 보존 |
| `package.json`·`gradlew` 없음 | 초기 앱이 main에 들어왔는지 확인. DB 실행과 앱 생성은 별개 |
| CI 초록색인데 앱이 안 뜸 | 앱 미등록 시 build가 SKIPPED일 수 있음. 실제 build job 결과 확인 |

해결되지 않으면 담당 역할과 함께 사용 OS·작업 브랜치·실행 명령·비밀값을 제거한 오류 내용을 인프라 담당에게 전달합니다.

## 8. 배포 접속은 별도입니다

로컬 개발을 위해 AWS 키·Harbor 로봇 계정·ArgoCD CI 토큰을 개인 PC에 설정할 필요는 없습니다. 배포를 직접 담당하는 팀원만 별도 접속 안내를 따릅니다.

- 테스트 사이트: https://g1-3.skala-gj.com — 현재 hello 확인 페이지이며 제품 앱이 아닙니다.
- 제공 클라우드는 평일 08:30~23:00 운영이며 밤·주말에는 접속되지 않을 수 있습니다. 로컬 개발 환경은 이 시간 제한과 별개입니다.
- 실제 앱 배포 전에 hello를 제거하고 FE·BE 배포를 연결합니다.

### EKS 공유 PostgreSQL

팀 통합용 PostgreSQL은 EKS `g1-3` 네임스페이스에서 실행 중이며, 내부 Service를 통한 DB 접속을 확인했습니다. 개발 중에는 각자 로컬 DB를 기본으로 사용하고, EKS DB는 Backend 통합·시연용으로 사용합니다. EKS DB는 클러스터 내부 전용이라 개인 PC에서 직접 접속하지 않습니다.

| 설정 | 값 |
| --- | --- |
| Host | `cellsure-postgres` |
| Port | `5432` |
| Database | `cellsure` |
| Username | `cellsure` |
| Password | Secret `cellsure-postgres-credentials`의 `POSTGRES_PASSWORD` |

BE 담당은 배포 설정에서 표준 Spring Boot 환경변수를 연결합니다. 비밀번호 문자열을 코드·이미지·GitHub·채팅에 넣지 말고, Kubernetes Secret에서 가져옵니다.

```yaml
env:
  - name: SPRING_DATASOURCE_URL
    value: jdbc:postgresql://cellsure-postgres:5432/cellsure
  - name: SPRING_DATASOURCE_USERNAME
    value: cellsure
  - name: SPRING_DATASOURCE_PASSWORD
    valueFrom:
      secretKeyRef:
        name: cellsure-postgres-credentials
        key: POSTGRES_PASSWORD
```

이 설정은 **Backend Pod 배포용**입니다. 로컬 앱은 앞 절의 개인 DB 설정을 사용하고, EKS DB 주소를 로컬 앱에 그대로 넣지 않습니다. DB 스키마·마이그레이션과 실제 앱 연결 확인은 BE 담당 작업입니다.

RDS와 S3는 신청하지 않았습니다. PostgreSQL의 자동 백업은 구성하지 않았으므로, 데이터 보관이 필요한 통합 작업 전 백업·복구 절차를 담당자와 확인합니다.

관련 문서:

- 인프라 상세: https://github.com/SKALA4-YS/CELLSURE/blob/main/infra/README.md
- PostgreSQL 운영·역할 안내: https://github.com/SKALA4-YS/CELLSURE/blob/main/docs/postgres-ownership-guide.md
- FE 초기 설정: https://github.com/SKALA4-YS/CELLSURE/blob/main/design-fe/README.md
- BE 초기 설정: https://github.com/SKALA4-YS/CELLSURE/blob/main/be/README.md
- 협업 규칙: https://github.com/SKALA4-YS/CELLSURE/blob/main/CONTRIBUTING.md

이 문서는 팀 내부 Git 저장소에 올리거나 노션의 Markdown 가져오기로 등록할 수 있습니다. 문서의 초기 앱 등록 상태는 2026-11-09 확인 기준이며 이후 각 앱 README와 함께 갱신합니다.
