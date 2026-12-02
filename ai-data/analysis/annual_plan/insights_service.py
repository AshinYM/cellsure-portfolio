"""같은 호스트의 BE 전용 연간 분석 진입점. 외부 인터페이스에 바인딩하지 않는다."""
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


def main():
    port = int(os.environ.get("CELLSURE_ANNUAL_ANALYSIS_PORT", "8087"))
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
