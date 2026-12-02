"""10장: 보완 소명 근거 검사와 Agent 루프의 도구 호출 전 검사(모델·BE 없이)."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from cellsure_ax import step03_mcp_agent
from cellsure_ax.guardrails import check_reason_basis

FACTS = "외주 용역 2월분 청구가 검수 지연으로 이연됨. 3월 청구 예정이라 일시적. 연간 계획 영향 없음."


def basis(**quotes):
    return [{"item": k, "quote": v} for k, v in quotes.items()]


class ReasonBasisTest(unittest.TestCase):
    def test_세_항목_모두_원문_근거가_있으면_통과(self):
        b = basis(cause="검수 지연으로 이연됨", persistence="3월 청구 예정이라 일시적", plan_impact="연간 계획 영향 없음")
        self.assertIsNone(check_reason_basis(b, [FACTS]))

    def test_항목이_빠지면_확인_필요로_돌려보낸다(self):
        out = check_reason_basis(basis(cause="검수 지연으로 이연됨"), ["외주 용역 2월분 청구가 검수 지연으로 이연됨."])
        self.assertEqual(out["error"], "BASIS_MISSING")
        self.assertIn("[확인 필요]", out["message"])

    def test_원문에_없는_근거는_지어낸_것으로_본다(self):
        b = basis(cause="검수 지연으로 이연됨", persistence="일시적인 감소", plan_impact="연간 총액 영향은 크지 않음")
        self.assertEqual(check_reason_basis(b, ["외주 용역 2월분 청구가 검수 지연으로 이연됨."])["error"], "BASIS_NOT_FOUND")

    def test_계정_표시를_붙이거나_이어_붙인_인용도_조각마다_대조한다(self):
        facts = ["A4000 감소: 사무실 1개 층 반납으로 임차료 감소, 3월 이후에도 계속, 연간 계획 대비 절감 예상."]
        b = basis(cause="A4000 감소: 사무실 1개 층 반납으로 임차료 감소", persistence="A4000: 3월 이후에도 계속",
                  plan_impact="연간 계획 대비 절감 예상")
        self.assertIsNone(check_reason_basis(b, facts))

    def test_인용_끝의_문장부호는_원문과_달라도_같은_구절이다(self):
        facts = ["A2000 증가: 챗봇 라이선스 연 단위 선결제, 연간 계획 반영분이라 연간 영향 없음, 3월부터 미발생."]
        b = basis(cause="챗봇 라이선스 연 단위 선결제.", persistence="3월부터 미발생",
                  plan_impact="연간 계획 반영분이라 연간 영향 없음.")
        self.assertIsNone(check_reason_basis(b, facts))

    def test_조각_하나라도_원문에_없으면_지어낸_것이다(self):
        facts = ["사무실 1개 층 반납으로 임차료 감소."]
        b = basis(cause="사무실 1개 층 반납으로 임차료 감소, 3월 이후에도 계속", persistence="임차료 감소",
                  plan_impact="임차료 감소")
        self.assertEqual(check_reason_basis(b, facts)["error"], "BASIS_NOT_FOUND")

    def test_짧은_조각만으로는_근거가_되지_않는다(self):
        b = basis(cause="감소", persistence="계속", plan_impact="없음")
        self.assertEqual(check_reason_basis(b, ["감소 계속 없음"])["error"], "BASIS_NOT_FOUND")

    def test_이전_소명도_근거가_될_수_있다(self):
        b = basis(cause="검수 지연으로 이연됨", persistence="일시적이며", plan_impact="연간 계획 영향 없음")
        self.assertIsNone(check_reason_basis(b, ["검수 지연으로 이연됨", "이전 소명: 일시적이며 연간 계획 영향 없음"]))

    def test_원인과_일시성이_한_문장이면_같은_문장을_써도_된다(self):
        facts = ["청구가 검수 지연으로 3월로 이연됨, 3월 청구 예정이라 일시적. 연간 계획 영향 없음."]
        same = "청구가 검수 지연으로 3월로 이연됨, 3월 청구 예정이라 일시적"
        self.assertIsNone(check_reason_basis(basis(cause=same, persistence=same, plan_impact="연간 계획 영향 없음"), facts))

    def test_원인_구절을_지속성·계획_근거로_재사용하면_받지_않는다(self):
        facts = ["고객센터 외주 용역 2월분 청구가 검수 지연으로 이연됨."]
        b = basis(cause="고객센터 외주 용역 2월분 청구가 검수 지연으로 이연됨", persistence="검수 지연으로 이연됨",
                  plan_impact="고객센터 외주 용역 2월분 청구가 검수 지연으로 이연됨")
        out = check_reason_basis(b, facts)
        self.assertEqual(out["error"], "BASIS_OFF_TOPIC")
        self.assertIn("[확인 필요", out["message"])

    def test_일회성도_지속성을_말하는_구절이다(self):
        facts = ["판촉 캠페인을 5월로 앞당겨 집행했어. 일회성 비용이야. 연간 계획 총액은 유지해."]
        b = basis(cause="판촉 캠페인을 5월로 앞당겨 집행했어", persistence="일회성 비용이야", plan_impact="연간 계획 총액은 유지해")
        self.assertIsNone(check_reason_basis(b, facts))


class FakeModel:
    """첫 응답은 도구 호출, 둘째는 최종 답을 돌려주는 가짜 OpenAI 클라이언트."""
    def __init__(self, tool, args):
        self.replies = [self._call(tool, args), self._text("끝")]
        async def create(**kw):
            return self.replies.pop(0)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    @staticmethod
    def _wrap(message):
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    def _call(self, tool, args):
        call = SimpleNamespace(id="c1", function=SimpleNamespace(name=tool, arguments=json.dumps(args)))
        msg = SimpleNamespace(content=None, tool_calls=[call],
                              model_dump=lambda **kw: {"role": "assistant", "tool_calls": [
                                  {"id": "c1", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]})
        return self._wrap(msg)

    def _text(self, text):
        return self._wrap(SimpleNamespace(content=text, tool_calls=None,
                                          model_dump=lambda **kw: {"role": "assistant", "content": text}))


class FakeServer:
    called = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def list_tools(self):
        return SimpleNamespace(tools=[SimpleNamespace(name="propose_reason_submission", description="", input_schema={})])

    async def call_tool(self, name, args):
        FakeServer.called.append(name)
        return SimpleNamespace(structured_content={"pending_id": 1}, content=[])


class ToolGuardInLoopTest(unittest.TestCase):
    def run_loop(self, guard):
        FakeServer.called = []
        with mock.patch.object(step03_mcp_agent.llm, "make_client", lambda: FakeModel("propose_reason_submission", {"x": 1})), \
                mock.patch.object(step03_mcp_agent, "Client", lambda target: FakeServer()):
            return asyncio.run(step03_mcp_agent.run("q", "u", verbose=False, server=object(),
                                                    tool_guards={"propose_reason_submission": guard}))

    def test_검사에_걸리면_도구를_부르지_않고_오류를_결과로_준다(self):
        out = self.run_loop(lambda args: {"error": "BASIS_MISSING"})
        self.assertEqual(FakeServer.called, [])
        self.assertEqual(json.loads(out["trace"][0]["result"])["error"], "BASIS_MISSING")

    def test_검사를_통과하면_도구를_부른다(self):
        out = self.run_loop(lambda args: None)
        self.assertEqual(FakeServer.called, ["propose_reason_submission"])
        self.assertEqual(json.loads(out["trace"][0]["result"])["pending_id"], 1)


if __name__ == "__main__":
    unittest.main()
