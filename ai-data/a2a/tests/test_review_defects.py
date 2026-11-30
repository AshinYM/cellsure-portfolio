"""CELL-217: 리뷰 결함 회귀 시험. 외부 서비스는 호출하지 않는다."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from cellsure_ax import a2a, agent_runs, gateway, mcp_server, pending, spend, store
from cellsure_ax.cellsure_api import ApiError


class GatewayReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.budget = spend.SpendLimit(store.Db(str(Path(tmp.name) / 'spend.db')), 0, 350, .8, {'model': [1, 1]}, 0)
        self.upstream = gateway.Upstream('EXTERNAL', 'https://invalid.example', '', 'model')

    def test_동시_요청은_업스트림을_직렬화하지_않는다(self):
        async def run():
            entered = 0
            both = asyncio.Event()
            async def forward(upstream, payload):
                nonlocal entered
                entered += 1
                if entered == 2:
                    both.set()
                await asyncio.wait_for(both.wait(), .2)
                return 200, {'usage': {'prompt_tokens': 1, 'completion_tokens': 1}}
            g = gateway.Gateway({}, 'SYNTHETIC', self.upstream, forward=forward, budget=self.budget)
            results = await asyncio.gather(*(g.call(self.upstream, {}, {}) for _ in range(2)))
            self.assertEqual([r[0] for r in results], [200, 200])
        asyncio.run(run())

    def test_비용_기록_실패는_성공한_응답을_실패로_바꾸지_않는다(self):
        async def forward(*args):
            return 200, {'usage': {'prompt_tokens': 1}}
        g = gateway.Gateway({}, 'SYNTHETIC', self.upstream, forward=forward, budget=self.budget)
        with mock.patch.object(self.budget, 'record', side_effect=OSError('private detail')), mock.patch.object(gateway.obs, 'log') as log:
            self.assertEqual(asyncio.run(g.call(self.upstream, {}, {}))[0], 200)
        self.assertNotIn('private detail', str(log.call_args_list))

    def test_토큰_추정은_UTF8_바이트보다_실제_토큰에_가깝다(self):
        payload = {'messages': [{'role': 'user', 'content': 'a' * 1000}]}
        self.assertLess(spend.estimate_tokens(payload), 400)
        korean = spend.estimate_tokens({'content': '가' * 100})
        self.assertGreater(korean, 100)
        self.assertLess(korean, 300)

    def test_요청_하나가_TPM을_넘으면_재시도하지_않는다(self):
        self.budget.tpm = 10
        g = gateway.Gateway({'key': {'agent': 'test'}}, 'SYNTHETIC', self.upstream, budget=self.budget)
        with mock.patch.object(g, '_log'):
            r = TestClient(gateway.create_app(g)).post('/v1/chat/completions',
                headers={'Authorization': 'Bearer key'}, json={'model': 'ax-default', 'messages': [{'role': 'user', 'content': 'a' * 1000}]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.headers.get('x-should-retry'), 'false')

    def test_누적_TPM은_시간이_지나면_다시_시도할_수_있다(self):
        self.budget.tpm = 10
        self.budget.record('model', 'test', {'prompt_tokens': 9})
        self.assertEqual(self.budget.check('model', 2)[:2], (429, 'token_rate_limited'))


class RunReviewTest(unittest.TestCase):
    def test_제안_전송_후_오류나_취소는_실행을_재시도하지_않는다(self):
        for failure in (TimeoutError(), ApiError(503, 'UNAVAILABLE', 'private')):
            with self.subTest(error=type(failure).__name__):
                api = mock.Mock()
                api.post.return_value = {}
                async def execute(run, history):
                    await asyncio.to_thread(pending.propose, api, 'SUBMIT_REASON', 'agent', 'summary', {})
                    raise failure
                worker = agent_runs.RunWorker(mock.Mock(), execute, log=lambda _: None)
                run = {'agent_run_id': '1', 'requester_app_user_id': '8', 'attempt_count': 1, 'agent_run_kind': 'DRAFT_REASON'}
                with mock.patch.object(pending, '_row', return_value={'pending_id': 7}):
                    result = asyncio.run(worker.execute_one(run, 1))
                self.assertIsNotNone(result)
                self.assertEqual(result['status'], 'FAILED')
                self.assertEqual(result['error_code'], 'PROPOSAL_OUTCOME_UNCERTAIN')

    def test_제안_전송_응답이_불명확해도_재시도하지_않는다(self):
        async def execute(run, history):
            api = mock.Mock()
            api.post.side_effect = ApiError(503, 'UNAVAILABLE', '')
            pending.propose(api, 'SUBMIT_REASON', 'agent', 'summary', {})
        worker = agent_runs.RunWorker(mock.Mock(), execute, log=lambda _: None)
        result = asyncio.run(worker.execute_one({'attempt_count': 1, 'agent_run_kind': 'DRAFT_REASON'}, 1))
        self.assertEqual(result['status'], 'FAILED')

    def test_제안_후_실제_wait_for_시간초과도_FAILED로_끝낸다(self):
        async def execute(run, history):
            pending.propose(mock.Mock(), 'SUBMIT_REASON', 'agent', 'summary', {})
            await asyncio.sleep(10)
        worker = agent_runs.RunWorker(mock.Mock(), execute, log=lambda _: None)
        with mock.patch.object(pending, '_row', return_value={'pending_id': 7}):
            result = asyncio.run(worker.execute_one({'attempt_count': 1, 'agent_run_kind': 'DRAFT_REASON'}, .01))
        self.assertEqual(result['error_code'], 'PROPOSAL_OUTCOME_UNCERTAIN')

    def test_새_워커가_재배정받은_쓰기_실행은_제안을_다시_만들지_않는다(self):
        execute = mock.AsyncMock()
        worker = agent_runs.RunWorker(mock.Mock(), execute, log=lambda _: None)
        result = asyncio.run(worker.execute_one({'agent_run_kind': 'DRAFT_REASON', 'attempt_count': 2}, 1))
        self.assertEqual(result['status'], 'FAILED')
        execute.assert_not_awaited()


class OtherReviewTest(unittest.TestCase):
    def test_최종_Task_저장_실패에도_live에서_제거한다(self):
        async def handler(task, msg):
            pass
        server = a2a.A2AServer({'url': 'http://test/'}, handler)
        task = {'id': '1', 'status': {}, 'artifacts': [], 'history': []}
        server.live['1'] = task
        with mock.patch.object(server.tasks, 'put', side_effect=[None, OSError('disk')]):
            with self.assertRaises(OSError):
                asyncio.run(server._run(task, {}))
        self.assertNotIn('1', server.live)

    def test_소명_조회_실패를_소명_누락으로_바꾸지_않는다(self):
        gaps = {'status': 'PENDING_REVIEW', 'gaps': [{'gap_cell_id': '1'}, {'gap_cell_id': '2'}]}
        with mock.patch.object(mcp_server.tools, 'get_gaps', return_value=gaps), \
             mock.patch.object(mcp_server.tools, 'get_reasons', side_effect=ApiError(503, 'UNAVAILABLE', '조회 실패')):
            result = mcp_server._check_reason_proposal(object(), '1', ['1'], '충분한 길이의 소명 본문')
        self.assertEqual(result['error'], 'UNAVAILABLE')
