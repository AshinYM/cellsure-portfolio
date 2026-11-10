# 백엔드

Spring Boot 기반 업무 API를 개발하는 영역입니다.

## 담당 범위

- 인증·접근 권한 처리
- 업무 로직과 API 제공
- DB·파일 저장소·파서 연동

**Java 21 + Gradle**을 사용합니다. Spring Boot 프로젝트는 `be/cellsure`에 있습니다. 자세한 [실행 조건](../infra/docs/runtime-contract.md)을 확인합니다.

## 로컬 PostgreSQL 연결

기본값은 `localhost:5432/cellsure`이며, DB 사용자명은 실행 중인 OS 사용자명, 비밀번호는 빈 값입니다. DBeaver에서 만든 DB의 접속 정보가 다르면 다음 환경변수를 지정합니다.

| 변수 | 기본값 |
| --- | --- |
| `DB_HOST` | `localhost` |
| `DB_PORT` | `5432` |
| `DB_NAME` | `cellsure` |
| `DB_USERNAME` | OS 사용자명 |
| `DB_PASSWORD` | 빈 값 |

```sh
cd be/cellsure
./gradlew bootRun
```

비밀번호를 사용하는 DB라면 실행 환경에 `DB_PASSWORD`를 설정합니다. 저장소에 비밀번호를 기록하지 않습니다. `./gradlew test`도 실제 DB에 접속하므로 같은 접속 정보가 필요합니다.

첫 실행 때 Flyway가 `src/main/resources/db/migration/V1__initial_schema.sql`을 적용해 32개 업무 테이블과 제약조건·인덱스를 생성합니다. 이후에는 `flyway_schema_history`를 확인해 재실행하지 않습니다. 이미 테이블이 있는 DB에는 이 초기 마이그레이션을 바로 적용할 수 없으므로 먼저 기존 스키마와 이 DDL의 차이를 확인해야 합니다. JPA는 스키마를 자동 변경하지 않고 검증만 합니다.

실제 접속 정보와 비밀값은 소스에 넣지 않습니다. 연동 방식과 API 계약은 관련 담당자와 맞춥니다.

[자료 보안 규칙](../docs/security.md) · [커밋 규칙](../docs/git-commit-convention.md)
