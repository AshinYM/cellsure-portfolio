"""20장: 앱 푸시(FCM, CELL-216). 알림 중계기가 사내 알림과 함께 앱 기기로도 보낸다.

Firebase Cloud Messaging HTTP v1을 직접 부른다(새 SDK 없이).
1. 서비스 계정 JSON의 비밀 키로 JWT(RS256)를 서명해 Google OAuth 접근 토큰을 받는다(1시간, 만료 전에 다시)
2. POST https://fcm.googleapis.com/v1/projects/{project}/messages:send

규칙
- FCM_SERVICE_ACCOUNT(서비스 계정 JSON 경로)가 없으면 푸시를 끈다. 사내 알림은 그대로 간다
- 잠금 화면에 보이는 글에는 금액·소명·사유를 넣지 않는다. 제목은 정해진 문구, 본문은 조직·종류까지만
- 앱이 누르면 열 화면은 data.link(CellSure 안 경로)로 준다
- 서비스 계정 키는 출력·기록하지 않는다
"""

import json
import os
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
CHANNEL_ID = "cellsure_confirm"   # 앱이 만드는 Android 알림 채널(높은 중요도)


class FcmError(Exception):
    def __init__(self, status, code):
        super().__init__(f"FCM {status} {code}")
        self.status, self.code = status, code


class FcmSender:
    def __init__(self, account, opener=urlopen, clock=time.time):
        self.account, self.opener, self.clock = account, opener, clock
        self._token, self._expires = None, 0

    @classmethod
    def from_env(cls):
        path = os.environ.get("FCM_SERVICE_ACCOUNT")
        if not path:
            return None
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def _access_token(self):
        if self._token and self.clock() < self._expires - 60:
            return self._token
        import jwt   # PyJWT[crypto]. 서명할 때만 필요하다
        now = int(self.clock())
        assertion = jwt.encode({"iss": self.account["client_email"], "scope": SCOPE, "aud": TOKEN_URL,
                                "iat": now, "exp": now + 3600}, self.account["private_key"], algorithm="RS256")
        body = urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}).encode()
        with self.opener(Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"}), timeout=20) as r:
            out = json.load(r)
        self._token, self._expires = out["access_token"], now + int(out.get("expires_in", 3600))
        return self._token

    def send(self, token, title, body, data):
        """한 기기에 보낸다. FCM 메시지 이름을 돌려준다. 실패하면 FcmError(UNREGISTERED면 앱이 지워진 기기)."""
        message = {"message": {
            "token": token,
            "notification": {"title": title, "body": body},
            "data": {k: str(v) for k, v in data.items() if v is not None},
            "android": {"priority": "high", "notification": {"channel_id": CHANNEL_ID}},
        }}
        req = Request(SEND_URL.format(project=self.account["project_id"]), data=json.dumps(message).encode(),
                      method="POST", headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {self._access_token()}"})
        try:
            with self.opener(req, timeout=20) as r:
                return json.load(r).get("name")
        except HTTPError as e:
            try:
                details = json.loads(e.read()).get("error", {})
                code = next((d.get("errorCode") for d in details.get("details", []) if d.get("errorCode")),
                            details.get("status", "UNKNOWN"))
            except (ValueError, AttributeError):
                code = "UNKNOWN"
            raise FcmError(e.code, code) from None
