"""10장: 보완 소명 근거 검사와 Agent 루프의 도구 호출 전 검사(모델·BE 없이)."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from cellsure_ax import guardrails, step03_mcp_agent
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


# 12/2 QA 로컬 1차에서 실제로 제안이 만들어진 요청(조직D 2192, 제안 132). 계정 표기는 그때 모델이 쓴 그대로다.
H1_MESSAGE = """기준 초과 5건 전부 아래 사실로 소명 써서 제출 준비해줘. 다른 원인은 없어.
(1) OpEx 64910, 2026-05: 합성 판촉 캠페인(결재 SYN-2026-021)을 5월로 잡아 추정치를 올렸어. 일시적인 비용이야. 하반기 판촉 예산에서 같은 금액을 줄여 연간 계획 총액은 유지해.
(2) 매출 회선임대 전용회선, 2026-03: 합성 고객사 A 회선 증설 계약(SYN-C-0207)이 3월부터 시작돼 늘었어. 계속되는 증가야. 연간 계획에 증액 반영을 검토할 거야.
(3) 매출 제휴상품 New SVC, 2026-04: 제휴사 B 프로모션 종료(SYN-P-0131)로 4월부터 줄었어. 계속되는 감소야. 연간 계획에 감액 반영을 검토할 거야.
(4) 매출 메시징기본료 SMS기본료, 2026-03: 합성 고객사 C 요금제 하향(SYN-C-0212)으로 줄었어. 계속되는 감소야. 연간 계획에 감액 반영을 검토할 거야.
(5) 매출 VAS 퍼펙트콜, 2026-02: 고객사 C 부가서비스 해지(SYN-C-0212)로 줄었어. 계속되는 감소야. 연간 계획에 감액 반영을 검토할 거야."""
H1_BASIS = [
    ("64910", "cause", "합성 판촉 캠페인(결재 SYN-2026-021)을 5월로 잡아 추정치를 올렸어."), ("64910", "persistence", "일시적인 비용이야."),
    ("64910", "plan_impact", "하반기 판촉 예산에서 같은 금액을 줄여 연간 계획 총액은 유지해."),
    ("회선임대", "cause", "합성 고객사 A 회선 증설 계약(SYN-C-0207)이 3월부터 시작돼 늘었어."), ("회선임대", "persistence", "계속되는 증가야."),
    ("회선임대", "plan_impact", "연간 계획에 증액 반영을 검토할 거야."),
    ("제휴상품", "cause", "제휴사 B 프로모션 종료(SYN-P-0131)로 4월부터 줄었어."), ("제휴상품", "persistence", "계속되는 감소야."),
    ("제휴상품", "plan_impact", "연간 계획에 감액 반영을 검토할 거야."),
    ("메시징기본료", "cause", "합성 고객사 C 요금제 하향(SYN-C-0212)으로 줄었어."), ("메시징기본료", "persistence", "계속되는 감소야."),
    ("메시징기본료", "plan_impact", "연간 계획에 감액 반영을 검토할 거야."),
    ("VAS", "cause", "고객사 C 부가서비스 해지(SYN-C-0212)로 줄었어."), ("VAS", "persistence", "계속되는 감소야."),
    ("VAS", "plan_impact", "연간 계획에 감액 반영을 검토할 거야."),
]


def account_basis(rows):
    return [{"account": a, "item": i, "quote": q} for a, i, q in rows]


class AccountBasisTest(unittest.TestCase):
    """12/2 화면 평가(U02·U05): 계정이 여럿이면 다른 계정 줄의 구절을 빌려 근거로 쓰는 것을 막는다."""

    def test_계정_이름이_없는_번호_줄은_앞_계정_구간에_붙지_않는다(self):
        """12/2 실제 BE: '(4) SMS기본료: …' 줄이 계정 이름 '메시징기본료'를 안 써서 위 '(3) 제휴상품' 구간에 묶였다."""
        text = "(3) 제휴상품 New SVC: 공문으로 종료를 통보했어.\n(4) SMS기본료: 요금제 변경 신청서를 냈어. 12개월 약정이야."
        scopes = guardrails._account_scopes(text, ["제휴상품", "메시징기본료"])
        self.assertNotIn("12개월 약정", "".join(scopes["제휴상품"]))
        self.assertIn("12개월 약정", "".join(scopes[None]))

    def test_실제_제안_132의_근거_15개는_그대로_통과한다(self):
        self.assertIsNone(check_reason_basis(account_basis(H1_BASIS), [H1_MESSAGE]))

    def test_다른_계정_줄의_지속성을_빌려_쓰면_막는다(self):
        message = H1_MESSAGE.replace("(SYN-P-0131)로 4월부터 줄었어. 계속되는 감소야.", "(SYN-P-0131)로 4월부터 줄었어.")
        borrowed = [r if r[:2] != ("제휴상품", "persistence") else ("제휴상품", "persistence", "계속되는 증가야.") for r in H1_BASIS]
        out = check_reason_basis(account_basis(borrowed), [message])
        self.assertEqual(out["error"], "BASIS_WRONG_ACCOUNT")
        self.assertIn("제휴상품", out["message"])

    def test_계정이_여럿이면_계정마다_세_항목이_있어야_한다(self):
        missing = [r for r in H1_BASIS if r[:2] != ("VAS", "plan_impact")]
        out = check_reason_basis(account_basis(missing), [H1_MESSAGE])
        self.assertEqual(out["error"], "BASIS_MISSING")
        self.assertIn("VAS", out["message"])

    def test_이전_소명의_다음_문장에_이어진_근거도_그_계정_구간으로_본다(self):
        previous = ("OpEx A1000은 판촉 캠페인으로 늘었다. 일시적인 비용이며 연간 계획 총액은 유지한다. "
                    "매출 A2000은 증설 계약으로 늘었다. 계속되는 증가이며 연간 계획에 증액 반영을 검토한다.")
        rows = [("A1000", "cause", "판촉 캠페인으로 늘었다"), ("A1000", "persistence", "일시적인 비용이며"),
                ("A1000", "plan_impact", "연간 계획 총액은 유지한다"), ("A2000", "cause", "증설 계약으로 늘었다"),
                ("A2000", "persistence", "계속되는 증가이며"), ("A2000", "plan_impact", "연간 계획에 증액 반영을 검토한다")]
        self.assertIsNone(check_reason_basis(account_basis(rows), [previous]))
        swapped = rows[:4] + [("A2000", "persistence", "일시적인 비용이며"), rows[5]]
        self.assertEqual(check_reason_basis(account_basis(swapped), [previous])["error"], "BASIS_WRONG_ACCOUNT")

    def test_계정_이름_앞에_말이_붙은_문장도_그_계정_구간이다(self):
        previous = "연초 계획 대비 2건이다. OpEx A1000은 캠페인으로 늘었다. 일시적이다. 연간 계획은 유지한다. 매출 A2000은 증설로 늘었다. 계속된다. 연간 계획에 증액 반영한다."
        rows = [("A1000", "cause", "OpEx A1000은 캠페인으로 늘었다."), ("A1000", "persistence", "일시적이다."),
                ("A1000", "plan_impact", "연간 계획은 유지한다."), ("A2000", "cause", "매출 A2000은 증설로 늘었다."),
                ("A2000", "persistence", "계속된다."), ("A2000", "plan_impact", "연간 계획에 증액 반영한다.")]
        self.assertIsNone(check_reason_basis(account_basis(rows), [previous]))

    def test_계정_표기가_원문과_다르면_원문_전체로_본다(self):
        rows = [("OpEx-64910", i, q) if a == "64910" else (a, i, q) for a, i, q in H1_BASIS]
        self.assertIsNone(check_reason_basis(account_basis(rows), [H1_MESSAGE]))


if __name__ == "__main__":
    unittest.main()
