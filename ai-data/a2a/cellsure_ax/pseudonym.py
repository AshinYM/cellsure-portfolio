"""14장: 외부 모델로 보내기 전에 가리고(가명화), 답이 오면 되돌린다.

11/25 전제 변경: 운영에서도 외부 LLM을 쓴다(로컬 모델 없음). 대신 실데이터는
1. 승인된 외부 모델로만 보내고, 2. 보내기 전에 조직·사람·코드를 가명으로 바꾸고, 3. 호출을 기록한다.
가명화는 Gateway(5장)가 한다. Agent·MCP는 바뀌지 않는다. Agent는 언제나 진짜 이름을 보고, 모델만 가명을 본다.

가리는 것(가명 목록 = var/pseudonym_terms.json, Git에 넣지 않음)
- ORG     조직명·사업부명·실본부명            → ORG_001
- CODE    조직코드(사업부코드)                → CODE_001
- PERSON  사용자 이름                          → PERSON_001
- EMAIL   목록의 이메일 + 목록에 없는 이메일 형식 → EMAIL_001
가리지 않는 것: 금액·계정·기간. 갭을 판단하는 데 필요하다. 더 가릴 항목은 PM이 정한다(--extra로 추가).

같은 이름은 언제나 같은 가명이다(목록 순서로 정한다). 그래서 대화가 여러 번 오가도 모델이 같은 대상을 같은 이름으로 본다.

목록 만들기: python -m cellsure_ax.pseudonym build --user <사용자 목록을 볼 수 있는 계정> [--extra 추가.txt]
"""

import argparse
import copy
import json
import re
from tempfile import NamedTemporaryFile
from pathlib import Path

TERMS_PATH = Path(__file__).resolve().parent.parent / "var" / "pseudonym_terms.json"
KINDS = ("ORG", "CODE", "PERSON", "EMAIL", "COUNTERPARTY", "CONTRACT", "PHONE", "EMPLOYEE", "ACCOUNT")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CONTACT_PATTERNS = {
    "EMAIL": EMAIL_RE,
    "PHONE": re.compile(r"(?<!\d)(?:\+82[- ]?1[016789]|01[016789])[- ]?\d{3,4}[- ]?\d{4}(?!\d)"),
    "EMPLOYEE": re.compile(r"(사번(?:\s*[:：])?\s*)[A-Za-z]*[0-9]{4,12}(?![A-Za-z0-9])"),
    "ACCOUNT": re.compile(r"((?:계좌번호|계좌)(?:\s*[:：])?\s*)(?:[0-9]{2,6}-){1,4}[0-9]{2,8}(?![0-9])|"
                          r"((?:계좌번호|계좌)(?:\s*[:：])?\s*)[0-9]{8,18}(?![0-9])"),
}
TOKEN_RE = re.compile(rf"(?<![A-Za-z0-9_])(?:{'|'.join(KINDS)})_\d{{3,}}(?!\d)")
MIN_LEN = 2   # 한 글자는 다른 말 속에 너무 흔하다


def _edge(term):
    # 영숫자로 시작·끝나는 말은 더 긴 영숫자 안에서 바꾸지 않는다(CODE "X01"이 "X010" 안에서 바뀌지 않게).
    # 한글 이름은 뒤에 조사가 붙으므로 한글 쪽 경계는 두지 않는다.
    start = r"(?<![A-Za-z0-9])" if term[0].isascii() and term[0].isalnum() else ""
    end = r"(?![A-Za-z0-9])" if term[-1].isascii() and term[-1].isalnum() else ""
    return start + re.escape(term) + end


class Pseudonymizer:
    def __init__(self, terms):
        """terms: [{"kind": "ORG", "text": "조직B"}, ...]. 같은 글자가 두 번 오면 처음 것만 쓴다."""
        self.forward, counters = {}, dict.fromkeys(KINDS, 0)
        self.source = None
        self.version = None
        for t in terms:
            text, kind = t["text"].strip(), t["kind"]
            if kind not in KINDS or len(text) < MIN_LEN or text in self.forward:
                continue
            counters[kind] += 1
            self.forward[text] = f"{kind}_{counters[kind]:03d}"
        self.reverse = {v: k for k, v in self.forward.items()}
        self.counters = counters
        # 긴 말부터: "조직B 첨부1"이 목록에 있으면 "조직B"보다 먼저 바꾼다. 한 번에 바꿔 가명 안을 다시 바꾸지 않는다
        ordered = sorted(self.forward, key=len, reverse=True)
        self.pattern = re.compile("|".join(_edge(t) for t in ordered)) if ordered else None

    @classmethod
    def load(cls, path=TERMS_PATH):
        source = Path(path)
        stat = source.stat()
        instance = cls(json.loads(source.read_text(encoding="utf-8"))["terms"])
        instance.source, instance.version = source, (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        return instance

    def current(self):
        if self.source is None:
            return self
        stat = self.source.stat()
        version = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        return self if self.version == version else self.load(self.source)

    def session(self):
        return Session(self)

    def leaks(self, payload):
        """가린 뒤에도 남은 목록의 이름·이메일 형식 개수. 0이 아니면 보내지 않는다(가리는 곳을 빠뜨린 것)."""
        text = json.dumps(payload, ensure_ascii=False)
        return (len(self.pattern.findall(text)) if self.pattern else 0) + sum(
            len(pattern.findall(text)) for pattern in CONTACT_PATTERNS.values()
        )


class Session:
    """요청 하나. 목록에 없는 이메일은 이 요청 안에서만 가명을 준다."""

    def __init__(self, p: Pseudonymizer):
        self.p, self.extra, self.count = p, {}, 0
        self.counters = dict(p.counters)

    # ---- 글 하나 -----------------------------------------------------------
    def mask(self, text):
        if not isinstance(text, str) or not text:
            return text

        def known(m):
            self.count += 1
            return self.p.forward[m.group(0)]

        if self.p.pattern:
            text = self.p.pattern.sub(known, text)
        for kind, pattern in CONTACT_PATTERNS.items():
            text = pattern.sub(lambda match: self._contact(kind, match), text)
        return text

    def _contact(self, kind, match):
        prefix = next((group for group in match.groups() if group), "")
        value = match.group(0)[len(prefix):]
        token = self.p.forward.get(value) or self.extra.get(value)
        if token is None:
            self.counters[kind] += 1
            token = self.extra[value] = f"{kind}_{self.counters[kind]:03d}"
        self.count += 1
        return prefix + token

    def unmask(self, text):
        if not isinstance(text, str) or not text:
            return text
        reverse = {**self.p.reverse, **{v: k for k, v in self.extra.items()}}
        # 모델이 지어낸 가명(목록에 없는 번호)은 그대로 둔다
        return TOKEN_RE.sub(lambda m: reverse.get(m.group(0), m.group(0)), text)

    # ---- JSON 문자열(도구 호출 인자) ---------------------------------------
    def _walk_json(self, raw, fn):
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            return fn(raw)

        def walk(v):
            if isinstance(v, str):
                return fn(v)
            if isinstance(v, list):
                return [walk(x) for x in v]
            if isinstance(v, dict):
                return {k: walk(x) for k, x in v.items()}
            return v
        return json.dumps(walk(value), ensure_ascii=False)

    # ---- Chat Completions 요청·응답 ----------------------------------------
    def _message(self, msg, fn):
        msg = dict(msg)
        content = msg.get("content")
        if isinstance(content, str):
            msg["content"] = fn(content)
        elif isinstance(content, list):
            msg["content"] = [{**part, "text": fn(part["text"])} if isinstance(part, dict) and "text" in part
                              else part for part in content]
        if msg.get("tool_calls"):
            msg["tool_calls"] = [{**c, "function": {**c["function"],
                                                    "arguments": self._walk_json(c["function"].get("arguments"), fn)}}
                                 if c.get("function") else c for c in msg["tool_calls"]]
        return msg

    def mask_request(self, body):
        body = copy.deepcopy(body)
        body["messages"] = [self._message(m, self.mask) for m in body.get("messages", [])]
        return body

    # ---- Embeddings 요청 ---------------------------------------------------
    def mask_embeddings_request(self, body):
        """input(문자열 또는 문자열 목록)만 가린다. 응답은 숫자 벡터라 되돌릴 것이 없다."""
        body = copy.deepcopy(body)
        value = body.get("input")
        body["input"] = [self.mask(v) for v in value] if isinstance(value, list) else self.mask(value)
        return body

    def unmask_response(self, response):
        response = copy.deepcopy(response)
        for choice in response.get("choices") or []:
            if isinstance(choice.get("message"), dict):
                choice["message"] = self._message(choice["message"], self.unmask)
        return response


# ---- 목록 만들기 -------------------------------------------------------------

def terms_from(organizations, users, departments=(), extra=()):
    terms = []
    for d in departments:   # 9장 부서 등록부(엑셀 조직코드의 사업부명·실본부명)
        terms += [{"kind": "ORG", "text": d.get("division_name") or ""}]
        terms += [{"kind": "ORG", "text": h} for h in d.get("headquarters", [])]
    for o in organizations:
        terms += [{"kind": "ORG", "text": o.get("organization_name") or ""},
                  {"kind": "CODE", "text": o.get("organization_key") or ""}]
    for item in users:
        u = item.get("user", item)
        terms += [{"kind": "PERSON", "text": u.get("app_user_display_name") or ""},
                  {"kind": "EMAIL", "text": u.get("app_user_email") or ""}]
    terms += [{"kind": kind, "text": text} for kind, text in extra]
    return [t for t in terms if len(t["text"].strip()) >= MIN_LEN]


def read_extra(path):
    """한 줄에 '종류<TAB>말'. 예: ORG\t어느본부"""
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            kind, text = line.split("\t", 1)
            rows.append((kind.strip(), text.strip()))
    return rows


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="BE 조직·사용자와 부서 등록부로 가명 목록을 만든다")
    b.add_argument("--user", required=True, help="사용자 목록(/users)을 볼 수 있는 CellSure 계정 ID")
    b.add_argument("--extra", help="더 가릴 말(종류<TAB>말)")
    b.add_argument("--out", default=str(TERMS_PATH))
    a = p.parse_args()

    from . import departments as registry
    from .cellsure_api import CellSureApi
    api = CellSureApi(a.user)
    try:
        depts = registry.load()
    except FileNotFoundError:
        depts = []
    terms = terms_from(api.get("/organizations"), api.get("/users"), depts, read_extra(a.extra) if a.extra else ())
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=out.parent, encoding="utf-8", delete=False) as scratch:
        tmp = Path(scratch.name)
        try:
            json.dump({"version": 1, "terms": terms}, scratch, ensure_ascii=False, indent=1)
            scratch.flush()
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)
    counts = Pseudonymizer(terms).forward.values()
    print(f"가명 목록 {out}: " + ", ".join(f"{k} {sum(v.startswith(k) for v in counts)}" for k in KINDS))


if __name__ == "__main__":
    main()
