"""14장 가명화 시험. 이름은 모두 가짜다."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from cellsure_ax import gateway as gw
from cellsure_ax.pseudonym import Pseudonymizer, terms_from
from cellsure_ax import audit_sink

_audit_tmp = tempfile.TemporaryDirectory()


def setUpModule():
    # 감사 기록이 개발자의 var/audit.db에 쌓이지 않게 임시 저장소를 쓴다
    audit_sink._store = audit_sink.AuditStore(Path(_audit_tmp.name) / "audit.db")


def tearDownModule():
    audit_sink._store = None
    _audit_tmp.cleanup()

TERMS = [
    {"kind": "ORG", "text": "조직B"},
    {"kind": "ORG", "text": "조직B 첨부1 2026"},
    {"kind": "ORG", "text": "사업부X"},
    {"kind": "CODE", "text": "X01"},
    {"kind": "PERSON", "text": "김가명"},
    {"kind": "EMAIL", "text": "kim@corp.example"},
    {"kind": "ORG", "text": "조직B"},   # 중복은 무시
    {"kind": "ORG", "text": "가"},      # 한 글자는 무시
]


class TermsReloadTest(unittest.TestCase):
    def test_동기화한_가명_목록을_다시_읽고_깨진_파일을_거부한다(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "terms.json"
            path.write_text('{"terms": []}')
            first = Pseudonymizer.load(path)
            updated = path.with_suffix(".next")
            updated.write_text('{"terms": [{"kind": "CONTRACT", "text": "새모의계약"}]}')
            updated.replace(path)
            self.assertNotIn("새모의계약", first.current().session().mask("새모의계약"))
            path.write_text("malformed")
            with self.assertRaises(ValueError):
                first.current()


class ContactMaskTest(unittest.TestCase):
    def test_거래처_계약명과_연락처를_가리되_금액은_유지한다(self):
        terms = [{"kind": "COUNTERPARTY", "text": "합성거래처"},
                 {"kind": "CONTRACT", "text": "모의계약"}]
        masker = Pseudonymizer(terms)
        session = masker.session()
        original = "합성거래처 모의계약 010-1234-5678 사번 A12345 계좌 123-456-789012 382,485천원"
        masked = session.mask(original)
        for private in ("합성거래처", "모의계약", "010-1234-5678", "A12345", "123-456-789012"):
            self.assertNotIn(private, masked)
        self.assertIn("382,485천원", masked)
        self.assertEqual(masker.leaks({"content": masked}), 0)
        self.assertEqual(session.unmask(masked), original)


class PseudonymizerTest(unittest.TestCase):

    def setUp(self):
        self.p = Pseudonymizer(TERMS)
        self.s = self.p.session()

    def test_가린_글에는_이름이_없고_되돌리면_원래_글이다(self):
        text = "조직B는 사업부X 소속이고 담당 김가명(kim@corp.example, 코드 X01)이 조직B 첨부1 2026을 올렸다."
        masked = self.s.mask(text)

        for name in ("조직B", "사업부X", "김가명", "kim@corp.example", "X01"):
            self.assertNotIn(name, masked)
        self.assertIn("ORG_001는", masked)          # 한글 조사가 붙어도 바꾼다
        self.assertEqual(self.s.unmask(masked), text)

    def test_긴_말을_먼저_바꾸고_코드는_더_긴_코드_안에서_바꾸지_않는다(self):
        self.assertEqual(self.s.mask("조직B 첨부1 2026"), "ORG_002")
        self.assertEqual(self.s.mask("X010, AX01, X01"), "X010, AX01, CODE_001")

    def test_같은_이름은_요청이_달라도_같은_가명이다(self):
        self.assertEqual(self.p.session().mask("조직B"), self.p.session().mask("조직B"))

    def test_목록에_없는_이메일도_가리고_그_요청_안에서만_되돌린다(self):
        masked = self.s.mask("new@other.example 에게")
        self.assertEqual(masked, "EMAIL_002 에게")
        self.assertEqual(self.s.unmask(masked), "new@other.example 에게")
        self.assertEqual(self.p.session().unmask("EMAIL_002"), "EMAIL_002")

    def test_모델이_지어낸_가명은_그대로_둔다(self):
        self.assertEqual(self.s.unmask("ORG_099와 ORG_001"), "ORG_099와 조직B")

    def test_요청의_본문_조각_도구_호출_인자를_모두_가리고_원본은_건드리지_않는다(self):
        body = {"model": "ax-default", "messages": [
            {"role": "system", "content": "부서: 사업부X (조직B)"},
            {"role": "user", "content": [{"type": "text", "text": "김가명이 물었다"}]},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function",
                 "function": {"name": "propose_aggregate_decision", "arguments": json.dumps(
                     {"content": "조직B 첨부1 2026: 파일을 올려 주세요"}, ensure_ascii=False)}}]},
            {"role": "tool", "tool_call_id": "c1", "content": '{"ledger_name": "조직B 첨부1 2026"}'},
        ]}
        sent = self.s.mask_request(body)

        dumped = json.dumps(sent, ensure_ascii=False)
        for name in ("조직B", "사업부X", "김가명"):
            self.assertNotIn(name, dumped)
        self.assertIn("조직B", body["messages"][0]["content"])   # 원본 그대로
        json.loads(sent["messages"][2]["tool_calls"][0]["function"]["arguments"])   # 인자는 여전히 JSON

    def test_응답의_본문과_도구_호출_인자를_되돌린다(self):
        response = {"choices": [{"message": {"role": "assistant", "content": "ORG_001 보류", "tool_calls": [
            {"id": "c2", "type": "function", "function": {"name": "propose_aggregate_decision",
                                                         "arguments": '{"content": "ORG_002: 파일을 올려 주세요"}'}}]}}]}
        back = self.s.unmask_response(response)["choices"][0]["message"]

        self.assertEqual(back["content"], "조직B 보류")
        self.assertEqual(json.loads(back["tool_calls"][0]["function"]["arguments"]),
                         {"content": "조직B 첨부1 2026: 파일을 올려 주세요"})

    def test_BE_응답과_부서_등록부로_목록을_만든다(self):
        terms = terms_from(
            organizations=[{"organization_name": "조직B", "organization_key": "X01"}],
            users=[{"user": {"app_user_display_name": "김가명", "app_user_email": "kim@corp.example"}, "memberships": []}],
            departments=[{"division_name": "사업부X", "headquarters": ["어느본부"]}])
        self.assertEqual({(t["kind"], t["text"]) for t in terms}, {
            ("ORG", "사업부X"), ("ORG", "어느본부"), ("ORG", "조직B"), ("CODE", "X01"),
            ("PERSON", "김가명"), ("EMAIL", "kim@corp.example")})


EXTERNAL = gw.Upstream("EXTERNAL", "https://api.openai.com/v1", "sk-real", "gpt-5.4-mini")
BODY = {"model": "ax-default", "messages": [{"role": "user", "content": "조직B 2월 실적을 김가명에게 알려 줘"}]}


class GatewayMaskingTest(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "g.jsonl"
        patcher = mock.patch.object(gw, "LOG_PATH", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sent = []

    def client(self, data_class="REAL", masker=True):
        async def forward(upstream, payload):
            self.sent.append((upstream.name, payload))
            said = payload["messages"][-1]["content"]
            return 200, {"choices": [{"message": {"role": "assistant", "content": f"받음: {said}"}}],
                         "usage": {"prompt_tokens": 9, "completion_tokens": 4}}
        g = gw.Gateway({"k": {"agent": "dept-agent", "rpm": 60}}, data_class, EXTERNAL, forward=forward,
                       masker=Pseudonymizer(TERMS) if masker else None)
        return TestClient(gw.create_app(g))

    def post(self, c, body=BODY):
        return c.post("/v1/chat/completions", json=body, headers={"Authorization": "Bearer k"})

    def test_실데이터는_가린_뒤_외부로_가고_Agent는_진짜_이름을_받는다(self):
        r = self.post(self.client())

        route, payload = self.sent[0]
        self.assertEqual(route, "EXTERNAL")
        self.assertEqual(payload["messages"][0]["content"], "ORG_001 2월 실적을 PERSON_001에게 알려 줘")
        self.assertEqual(r.json()["choices"][0]["message"]["content"], "받음: 조직B 2월 실적을 김가명에게 알려 줘")

    def test_기록에는_바꾼_횟수만_남고_이름은_남지_않는다(self):
        self.post(self.client())
        entry = json.loads(self.log.read_text())
        self.assertEqual((entry["route"], entry["masked_terms"]), ("EXTERNAL", 2))
        self.assertNotIn("조직B", self.log.read_text())
        self.assertNotIn("ORG_001", self.log.read_text())

    def test_가명화가_꺼져_있으면_실데이터는_여전히_거절한다(self):
        r = self.post(self.client(masker=False))
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.sent, [])

    def test_합성_데이터는_가리지_않는다(self):
        self.post(self.client(data_class="SYNTHETIC"))
        self.assertIn("조직B", self.sent[0][1]["messages"][0]["content"])
        self.assertNotIn("masked_terms", json.loads(self.log.read_text()))

    def test_가린_뒤에도_이름이_남으면_보내지_않는다(self):
        body = {**BODY, "tools": [{"type": "function", "function": {"name": "f", "description": "조직B 전용"}}]}
        r = self.post(self.client(), body)

        self.assertEqual((r.status_code, r.json()["error"]["code"]), (500, "mask_incomplete"))
        self.assertEqual(self.sent, [])
        self.assertEqual(json.loads(self.log.read_text())["error"], "mask_incomplete")

    def embeddings(self, body):
        async def forward_embeddings(upstream, payload):
            self.sent.append((upstream.name, payload))
            return 200, {"data": [{"embedding": [0.1]}], "usage": {"prompt_tokens": 3, "total_tokens": 3}}
        g = gw.Gateway({"k": {"agent": "dept-agent", "rpm": 60}}, "REAL", EXTERNAL,
                       forward_embeddings=forward_embeddings, masker=Pseudonymizer(TERMS))
        return TestClient(gw.create_app(g)).post("/v1/embeddings", json=body, headers={"Authorization": "Bearer k"})

    def test_실데이터_임베딩_입력은_가린_뒤_보내고_벡터는_그대로_돌려준다(self):
        r = self.embeddings({"model": "ax-embedding", "input": "조직B 실적을 김가명이 소명"})
        listed = self.embeddings({"model": "ax-embedding", "input": ["조직B 보수", "김가명 확인"]})

        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.sent[0][1]["input"], "ORG_001 실적을 PERSON_001이 소명")
        self.assertEqual(r.json()["data"], [{"embedding": [0.1]}])
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(self.sent[1][1]["input"], ["ORG_001 보수", "PERSON_001 확인"])
        entry = json.loads(self.log.read_text().splitlines()[0])
        self.assertEqual(entry["masked_terms"], 2)

    def test_임베딩_요청에_가리지_못한_이름이_남으면_보내지_않는다(self):
        r = self.embeddings({"model": "ax-embedding", "input": "설비 보수", "user": "조직B"})

        self.assertEqual((r.status_code, r.json()["error"]["code"]), (500, "mask_incomplete"))
        self.assertEqual(r.headers["x-should-retry"], "false")
        self.assertEqual(self.sent, [])

    def test_가명_목록_없이_켜거나_가리지_않는_외부_허용은_시작하지_않는다(self):
        with mock.patch.dict(os.environ, {"AX_REAL_EXTERNAL": "masked",
                                          "AX_PSEUDONYM_TERMS": str(self.dir / "없음.json")}):
            with self.assertRaises(SystemExit):
                gw.Gateway.from_env()
        with mock.patch.dict(os.environ, {"AX_REAL_EXTERNAL": "plain"}):
            with self.assertRaises(SystemExit):
                gw.Gateway.from_env()

        terms = self.dir / "terms.json"
        terms.write_text(json.dumps({"version": 1, "terms": TERMS}, ensure_ascii=False))
        with mock.patch.dict(os.environ, {"AX_REAL_EXTERNAL": "masked", "AX_PSEUDONYM_TERMS": str(terms)}):
            self.assertEqual(len(gw.Gateway.from_env().masker.forward), 6)


if __name__ == "__main__":
    unittest.main()
