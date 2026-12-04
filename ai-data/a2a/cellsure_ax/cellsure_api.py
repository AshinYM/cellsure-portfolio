"""CellSure BE REST API 클라이언트.

Agent 도구와 시연 준비 스크립트가 함께 쓴다. 표준 라이브러리만 쓴다.
- 인증 두 가지
  - 개발: 개발 BE(CELLSURE_DEV_USER_HEADER=true)의 X-User-Id 헤더.
  - 서비스(CELLSURE_SERVICE_KEY가 있을 때, 15장·BE CELL-198): X-Service-Key + X-On-Behalf-Of.
    운영 BE가 받는 방식이다. 서비스 계정은 조회(GET)와 Agent 제안 만들기(POST /agent-proposals, CELL-200),
    유사 소명 검색(POST /search-documents/search, 읽기)만 할 수 있어
    다른 쓰기는 보내기 전에 막는다.
  - 사람(CellSureApi.person): 서비스 키가 있어도 쓰지 않는다. 확정·버리기는 사람만 한다(4·17장).
- CSRF: BE가 csrf.spa()라서 POST·PUT에는 XSRF-TOKEN 쿠키 값을 X-XSRF-TOKEN 헤더로 같이 보낸다.
"""

import json
import os
import uuid
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from . import obs
from .netconf import open_url as urlopen, url_handlers

BASE_URL = os.environ.get("CELLSURE_API", "http://localhost:8080/api/v1")
REQUEST_TIMEOUT = 30   # 초. BE가 멈춰도 Agent·MCP가 영원히 기다리지 않게


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


class ServiceKeyApi:
    """사용자를 대신하지 않고 서비스 키(X-Service-Key)만으로 부르는 클라이언트.
    알림 중계(18장, API-NT-04·05)와 확정 이벤트 조회(19장, API-AX-06)가 쓴다. 서비스 키 요청이라 CSRF는 필요 없다."""

    def __init__(self, service_key, base_url=BASE_URL, timeout=20):
        self.service_key, self.base_url, self.timeout = service_key, base_url.rstrip("/"), timeout

    def _send(self, method, path, body=None):
        headers = {"X-Service-Key": self.service_key, **obs.outgoing_headers()}
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        try:
            with urlopen(Request(self.base_url + path, data=data, headers=headers, method=method),
                         timeout=self.timeout) as r:
                return json.load(r)["data"]
        except HTTPError as e:
            try:
                err = json.loads(e.read())["error"]
            except (ValueError, KeyError, TypeError):
                err = {"code": "UNKNOWN", "message": ""}
            raise ApiError(e.code, err.get("code"), err.get("message")) from None


# 서비스 키로 쓸 수 있는 유일한 경로(BE ServiceDelegationFilter와 같다). 제안을 만들 뿐 상태를 바꾸지 않는다.
SERVICE_WRITE_PATH = "/agent-proposals"
# 유사 소명 검색(RAG 12/4). 질문 벡터를 본문에 실어야 해 POST지만 읽기다(BE도 대리 POST 예외로 둔다).
SERVICE_SEARCH_PATH = "/search-documents/search"
SERVICE_POST_PATHS = frozenset({SERVICE_WRITE_PATH, SERVICE_SEARCH_PATH})


class CellSureApi:
    """한 사용자로 BE를 부르는 클라이언트. 권한은 BE가 그 사용자 기준으로 거른다."""

    def __init__(self, user_id, base_url=BASE_URL, service_key=None):
        self.user_id = str(user_id)
        self.base_url = base_url
        self.service_key = service_key or os.environ.get("CELLSURE_SERVICE_KEY")
        self._jar = CookieJar()
        self._opener = build_opener(HTTPCookieProcessor(self._jar), *url_handlers())

    @classmethod
    def person(cls, user_id, base_url=BASE_URL):
        """사람으로 부른다(개발 BE의 X-User-Id). 확정·버리기에 쓴다. 서비스 키는 환경변수에 있어도 쓰지 않는다."""
        api = cls(user_id, base_url)
        api.service_key = None
        return api

    def get(self, path):
        return self._send("GET", path)

    def post(self, path, body):
        return self._send("POST", path, json.dumps(body).encode(), "application/json")

    def upload(self, path, form, file_field, file_path: Path):
        boundary = uuid.uuid4().hex
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                 for k, v in form.items()]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"\r\n'
            "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n".encode()
            + file_path.read_bytes() + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        return self._send("POST", path, b"".join(parts), f"multipart/form-data; boundary={boundary}")

    def _xsrf(self):
        token = next((c.value for c in self._jar if c.name == "XSRF-TOKEN"), None)
        if token is None:  # 아무 GET이나 한 번 부르면 BE가 쿠키를 내려 준다.
            self._opener.open(Request(self.base_url + "/me", headers={"X-User-Id": self.user_id})).read()
            token = next(c.value for c in self._jar if c.name == "XSRF-TOKEN")
        return token

    def _identity(self):
        if self.service_key:
            return {"X-Service-Key": self.service_key, "X-On-Behalf-Of": self.user_id, **obs.outgoing_headers()}
        return {"X-User-Id": self.user_id, **obs.outgoing_headers()}

    def _send(self, method, path, data=None, content_type=None):
        if self.service_key and method != "GET" and not (method == "POST" and path in SERVICE_POST_PATHS):
            # BE도 막지만(403) 보내기 전에 분명히 알린다. 확정(쓰기)은 사람이 자기 로그인으로 한다(4장).
            raise ApiError(403, "SERVICE_READ_ONLY", "서비스 계정으로는 조회와 Agent 제안만 할 수 있습니다.")
        headers = self._identity()
        if method != "GET" and not self.service_key:   # 서비스 키 요청은 쿠키가 아니라 헤더로 인증해 CSRF 대상이 아니다
            headers["X-XSRF-TOKEN"] = self._xsrf()
        if content_type:
            headers["Content-Type"] = content_type
        try:
            with self._opener.open(Request(self.base_url + path, data=data, headers=headers, method=method),
                                   timeout=REQUEST_TIMEOUT) as r:
                return json.load(r)["data"]
        except HTTPError as e:
            try:
                err = json.loads(e.read())["error"]
            except (ValueError, KeyError, TypeError):
                err = {"code": "UNKNOWN", "message": ""}
            raise ApiError(e.code, err.get("code"), err.get("message")) from None
