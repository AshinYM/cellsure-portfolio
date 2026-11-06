# 백엔드

Spring Boot 기반 업무 API를 개발하는 영역입니다.

## 담당 범위

- 인증·접근 권한 처리
- 업무 로직과 API 제공
- DB·파일 저장소·파서 연동

**Java 21 + Gradle**을 사용합니다. Spring Boot·Gradle Wrapper 버전은 초기 생성 전에 확정합니다. 아직 실행 가능한 서버는 없습니다. Wrapper와 단일 실행 bootJar가 준비되면 [백엔드 빌드 스크립트](../infra/scripts/build_backend.py)와 CI가 연결됩니다. 자세한 [실행 조건](../infra/docs/runtime-contract.md)을 확인합니다.

실제 접속 정보와 비밀값은 소스에 넣지 않습니다. 연동 방식과 API 계약은 관련 담당자와 맞춥니다.

[자료 보안 규칙](../docs/security.md) · [커밋 규칙](../docs/git-commit-convention.md)
