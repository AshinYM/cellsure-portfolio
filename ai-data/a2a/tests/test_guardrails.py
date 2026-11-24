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
