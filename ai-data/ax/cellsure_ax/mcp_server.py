"""3장: CellSure MCP 서버. 2장의 조회 도구를 MCP 표준 도구로 노출한다.

2장과 달라진 점
- 도구 설명(JSON Schema)을 손으로 쓰지 않는다. 함수의 타입 힌트와 docstring에서 SDK가 만든다.
- 도구가 Agent 코드 밖(별도 프로세스)에 있다. 어떤 Agent·모델이든 MCP 클라이언트면 같은 도구를 쓴다.
- 누구 권한으로 부를지(사용자)를 요청마다 받는다.

사용자 식별(개발용)
- HTTP: 요청 헤더 X-CellSure-User → BE의 X-User-Id로 그대로 넘긴다.
- stdio: 환경변수 CELLSURE_USER_ID (MCP Inspector·데스크톱 앱에서 띄울 때).
- 운영에서는 이 자리를 OAuth 토큰 전달로 바꾼다(5장 Gateway). 지금은 BE의 개발용 헤더와 같은 수준의 신뢰다.

실행
  python -m cellsure_ax.mcp_server              # streamable HTTP, http://127.0.0.1:8765/mcp
  python -m cellsure_ax.mcp_server --stdio      # stdio
"""

import argparse
import os
from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import tools
from .cellsure_api import ApiError, CellSureApi

USER_HEADER = "x-cellsure-user"
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

server = MCPServer(
    name="cellsure",
    title="CellSure",
    instructions="CellSure 갭·소명 조회 도구. 금액 단위는 천원이며, 숫자는 도구 결과를 그대로 쓴다. "
                 "부른 사용자의 권한으로 조회되므로 볼 수 없는 원장은 FORBIDDEN이 된다.",
)


def _api(ctx: Context) -> CellSureApi:
    headers = ctx.headers or {}
    user = next((v for k, v in headers.items() if k.lower() == USER_HEADER), None) or os.environ.get("CELLSURE_USER_ID")
    if not user:
        # ToolError만 메시지가 클라이언트에 전달된다. 다른 예외는 SDK가 내용을 숨긴다(내부 정보 유출 방지).
        raise ToolError(f"사용자를 알 수 없습니다. {USER_HEADER} 헤더나 CELLSURE_USER_ID를 주세요.")
    return CellSureApi(user)


def _call(fn, ctx, **kwargs):
    # BE 오류(권한 등)는 예외로 던지지 않고 보통 결과로 돌려준다. 모델이 {"error": ...}를 읽고 사용자에게 설명한다.
    try:
        return fn(_api(ctx), **kwargs)
    except ApiError as e:
        return {"error": e.code, "message": e.message}


@server.tool(annotations=READ_ONLY)
def list_open_submissions(ctx: Context) -> list[dict] | dict:
    """열린 수집 회차에서 내 조직의 제출 현황을 본다. 최신 버전 ID·상태, 임계 초과 갭 수, 대기 중인 Ping(소명 요청) 수.
    어떤 버전을 봐야 할지 모를 때 가장 먼저 부른다."""
    return _call(tools.list_open_submissions, ctx)


@server.tool(annotations=READ_ONLY)
def get_gaps(
    document_version_id: Annotated[str, Field(description="list_open_submissions가 준 버전 ID")],
    ctx: Context,
) -> dict:
    """한 버전에서 임계를 넘어 소명이 필요한 갭 목록. 시트·계정·기간·비교 종류와 뜻·증감액(천원)·증감률(%)."""
    return _call(tools.get_gaps, ctx, document_version_id=document_version_id)


@server.tool(annotations=READ_ONLY)
def get_reasons(
    document_version_id: Annotated[str, Field(description="소명을 볼 버전 ID")],
    ctx: Context,
) -> list[dict] | dict:
    """한 버전에 이미 작성된 소명 목록과 연결된 갭 ID."""
    return _call(tools.get_reasons, ctx, document_version_id=document_version_id)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stdio", action="store_true")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    if a.stdio:
        server.run("stdio")
    else:
        server.run("streamable-http", host="127.0.0.1", port=a.port)


if __name__ == "__main__":
    main()
