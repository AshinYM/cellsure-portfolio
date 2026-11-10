# CellSure 개발문서

기획부터 화면 설계까지 개발 기준 문서를 모은 곳입니다. 2026-11-09 Jira·Notion과 맞춘 상태를 올렸습니다. 문서가 서로 다르면 **기획서**를 기준으로 합니다.

| 번호 | 문서 | 내용 |
| --- | --- | --- |
| 01 | [기획서](01_기획/CellSure_기획서_261107.md) | 서비스 범위·업무 흐름·결정 사항(기준 문서) |
| | [기획서 줄글 초안](01_기획/기획서_줄글_초안_261107.md) | 기획서의 서술형 원고 |
| 02 | [WBS v4](02_WBS/WBS_CellSure_v4.md) | 전체 작업 분해·일정·담당 |
| | [세부 WBS v1](02_WBS/WBS_CellSure_세부_v1.md) | Jira 백로그·보드용 세부 작업 |
| 03 | [요구사항명세서](03_명세/CellSure_요구사항명세서_초안_261107.md) | FR·NFR ID별 요구사항 |
| | [기능명세서 v0.7](03_명세/CellSure_기능명세서_초안_v0.1_261107.md) | 기능별 입력·처리·출력과 예외 |
| 04 | [ERD](04_ERD/CellSure_ERD) | 테이블 구조(Mermaid)와 변경 이력 |
| | [ERD 설명](04_ERD/CellSure_ERD_README) | 데이터 흐름 순서로 읽는 테이블 설명 |
| | [DDL](04_ERD/CellSure_ERD.sql) · [그림 PNG](04_ERD/CellSure_ERD_image.png) · [SVG](04_ERD/CellSure_ERD_image.svg) | PostgreSQL DDL과 ERD 그림 |
| | [생성도구](04_ERD/생성도구/) | ERD 그림 생성·검증 스크립트 |
| 05 | [API 명세 v0.1](05_API/CellSure_API명세_v0.1.md) | 엔드포인트별 요청·응답·오류 |
| | [OpenAPI](05_API/cellsure-openapi.yaml) | 같은 내용의 OpenAPI 3 정의 |
| 06 | [화면 목록·명세 v0.1](06_화면설계/CellSure_화면목록_v0.1.md) | 화면 ID별 구성·동작 |
| | [와이어프레임](06_화면설계/wireframe/index.html) · [목업](06_화면설계/cellsure-mockup/index.html) | 브라우저로 여는 HTML(저장소를 내려받아 로컬에서 열기) |
| | [FigJam 흐름](06_화면설계/figjam/01_flows_board.png) · [FigJam 화면](06_화면설계/figjam/02_screens_board.png) | FigJam 보드 내보내기(PNG·SVG) |

## 읽는 순서

1. 기획서로 범위와 용어를 확인합니다.
2. 맡은 작업을 WBS·세부 WBS에서 찾고 요구사항 ID를 확인합니다.
3. 요구사항 ID로 기능명세서 → API 명세 → ERD → 화면 명세를 따라갑니다.

## 참고

- WBS 엑셀(`[광주_1반_3팀]_0. WBS_CellSure_v4.xlsx`)은 저장소 규칙(`*.xlsx` 제외)에 따라 올리지 않았습니다. 같은 내용은 [WBS v4](02_WBS/WBS_CellSure_v4.md)에 있습니다.
- 문서를 고칠 때는 이 폴더를 수정해 PR로 올리고, Notion 페이지도 같이 갱신합니다.
