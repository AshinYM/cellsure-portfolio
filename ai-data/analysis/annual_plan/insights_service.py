"""BE 전용 연간 분석 진입점. 기본은 루프백이고, 클러스터 배포에서만 CELLSURE_ANNUAL_ANALYSIS_HOST로 주소를 연다."""
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError

from cellsure_ax.cellsure_api import ApiError, CellSureApi

from .insights import CycleNotFound, read_insights


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/annual-insights":
            self._respond(404, {})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256:
                raise ValueError("invalid size")
            payload = json.loads(self.rfile.read(size))
            user, cycle = payload["user_id"], payload["cycle_id"]
            if not all(isinstance(value, str) and value.isascii() and value.isdecimal() for value in (user, cycle)):
                raise ValueError("invalid ids")
        except (ValueError, KeyError, TypeError):
            self._respond(400, {})
            return
        try:
            api = CellSureApi(user)
            identity = api.get("/me")["user"]
            if identity["app_user_role"] != "PLANNER" or not identity["app_user_active"]:
                self._respond(403, {})
                return
            self._respond(200, read_insights(api, cycle))
        except CycleNotFound:
            self._respond(404, {})
        except (ApiError, URLError, KeyError, ValueError, TypeError):
            logging.warning("연간 분석 원천 조회 또는 데이터 검증 실패")
            self._respond(503, {})

    def _respond(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8087


def bind_address(env):
    """기본은 루프백. 클러스터에서는 별도 Pod의 BE가 부르므로 배포 설정이 주소를 정한다(NetworkPolicy가 BE만 허용)."""
    host = env.get("CELLSURE_ANNUAL_ANALYSIS_HOST") or DEFAULT_HOST
    return host, int(env.get("CELLSURE_ANNUAL_ANALYSIS_PORT") or DEFAULT_PORT)


def main():
    with ThreadingHTTPServer(bind_address(os.environ), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
