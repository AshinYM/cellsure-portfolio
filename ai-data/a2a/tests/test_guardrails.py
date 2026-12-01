"""가드레일 시험: Agent의 말이 아니라 도구 기록으로 제안을 확인한다."""

import json
import unittest

from cellsure_ax.guardrails import check_claims, proposals


def call(tool, result, **args):
    return {"tool": tool, "args": args, "result": json.dumps(result)}


class GuardrailTest(unittest.TestCase):

    def test_성공한_제안만_센다(self):
        trace = [call("get_gaps", {"gaps": []}),
                 call("propose_reason_submission", {"pending_id": 7, "status": "PENDING"}, document_version_id="1"),
                 call("propose_reason_submission", {"error": "FORBIDDEN"})]
        self.assertEqual([p["pending_id"] for p in proposals(trace)], [7])

    def test_도구를_안_부르고_제안했다고_하면_경고한다(self):
        # 7장 실제 사례: 갭 셀 ID 2155를 pending_id로 지어냄
        problems = check_claims("제출 준비용 초안을 만들었습니다. pending_id: 2155", [call("get_gaps", {})])
        self.assertEqual(len(problems), 2)
        self.assertIn("2155", problems[0])

    def test_실제_제안과_답이_맞으면_문제없다(self):
        trace = [call("propose_review_decision", {"pending_id": 3}, decision="APPROVE")]
        self.assertEqual(check_claims("권고: 승인\npending_id: 3", trace), [])


if __name__ == "__main__":
    unittest.main()


class GapDirectionTest(unittest.TestCase):
    """금액 바로 뒤의 증가·감소 표현이 갭 부호와 맞는가(CELL-187, 평가 P03)."""

    def wrong(self, text, delta="-22949"):
        from cellsure_ax.guardrails import wrong_gap_directions
        return wrong_gap_directions([{"gap_cell_id": "10", "delta_thousand_krw": delta}], text)

    def test_감소_갭을_증가로_쓰면_잡는다(self):
        self.assertEqual(self.wrong("직전 승인본 대비 22,949천원(-6.0%) 증가했습니다.")[0]["written"], "증가")

    def test_방향이_맞으면_통과한다(self):
        self.assertEqual(self.wrong("22,949천원 감소했습니다. 이후 예산에서 늘릴 계획입니다."), [])
        self.assertEqual(self.wrong("47,599천원 늘었습니다.", delta="47599"), [])

    def test_방향_말이_없거나_다음_문장에_있으면_보지_않는다(self):
        self.assertEqual(self.wrong("변동액은 22,949천원입니다. 비용은 증가 추세입니다."), [])

    def test_쉼표_없이_쓴_금액도_본다(self):
        self.assertEqual(self.wrong("22949천원 증가")[0]["gap_cell_id"], "10")

    def test_다른_숫자의_일부는_같은_금액으로_보지_않는다(self):
        self.assertEqual(self.wrong("122,949천원 증가"), [])
