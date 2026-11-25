"""6장: SDK 엔진 어댑터 시험(모델 없이). 결과 모양이 직접 구현과 같아야 채점·가드레일 코드를 그대로 쓴다."""

import json
import unittest
from types import SimpleNamespace

from agents import Agent
from agents.items import ToolCallItem, ToolCallOutputItem

from cellsure_ax import sdk_agent


class OutputTextTest(unittest.TestCase):
    def test_내용_블록에서_글자만_꺼낸다(self):
        self.assertEqual(sdk_agent._output_text({"type": "text", "text": '{"pending_id": 1}'}), '{"pending_id": 1}')
        self.assertEqual(sdk_agent._output_text([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]), "a\nb")
        self.assertEqual(sdk_agent._output_text('{"type": "text", "text": "x"}'), "x")
        self.assertEqual(sdk_agent._output_text("그냥 글"), "그냥 글")


class TraceTest(unittest.TestCase):
    def test_도구_호출과_결과를_call_id로_짝지어_직접_구현_모양으로(self):
        agent = Agent(name="a")
        call = ToolCallItem(agent=agent, raw_item=SimpleNamespace(call_id="c1", name="propose_review_decision",
                                                                    arguments=json.dumps({"decision": "REJECT"}), type="function_call"))
        output = ToolCallOutputItem(agent=agent, raw_item={"call_id": "c1", "type": "function_call_output"},
                                    output={"type": "text", "text": '{"pending_id": 3}'})
        trace = sdk_agent._trace(SimpleNamespace(new_items=[call, output]))
        self.assertEqual(trace, [{"step": 1, "tool": "propose_review_decision", "args": {"decision": "REJECT"},
                                  "result": '{"pending_id": 3}'}])


class GuardrailTest(unittest.TestCase):
    def test_tool_guards가_SDK_도구_입력_가드레일로_바뀐다(self):
        g = sdk_agent._guardrail({"propose_reason_submission": lambda args: {"error": "BASIS_MISSING"} if not args.get("basis") else None})
        data = lambda name, args: SimpleNamespace(context=SimpleNamespace(tool_name=name, tool_arguments=json.dumps(args)))
        blocked = g.guardrail_function(data("propose_reason_submission", {}))
        self.assertEqual(blocked.behavior["type"], "reject_content")
        self.assertIn("BASIS_MISSING", blocked.behavior["message"])
        self.assertEqual(g.guardrail_function(data("propose_reason_submission", {"basis": [1]})).behavior["type"], "allow")
        self.assertEqual(g.guardrail_function(data("get_gaps", {})).behavior["type"], "allow")


if __name__ == "__main__":
    unittest.main()
