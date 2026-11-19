"""Durable problem/recovery events without leaking request bodies or tokens."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from test_deployment_check import checks, cli_args

SPEC = importlib.util.spec_from_file_location(
    'ops_watch', Path(__file__).resolve().parents[1] / 'ops_watch.py')
watch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watch)


def report(state, at='2026-11-18T00:00:00Z'):
    return {'at': at, 'context': 'g1-3', 'namespace': 'g1-3',
            'checks': [{'name': 'api-auth', 'state': state,
                        'detail': 'SYNTHETIC_PRIVATE_VALUE'}]}


class OpsWatchTests(unittest.TestCase):
    def test_latency_threshold_counts_only_valid_responses(self):
        row = {'name': 'frontend-http', 'state': 'PASS', 'elapsed_ms': 125}
        self.assertEqual([], watch.latency_checks([row], None))
        self.assertEqual('FAIL', watch.latency_checks([row], 100)[0]['state'])
        self.assertEqual('PASS', watch.latency_checks([row], 150)[0]['state'])
        self.assertEqual('UNKNOWN', watch.latency_checks([{**row, 'state': 'FAIL'}], 100)[0]['state'])

    def test_initial_problem_repeated_failure_and_recovery(self):
        first = watch.evaluate(report('FAIL'), None)
        self.assertEqual('problem', first['events'][0]['type'])
        self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', str(first))
        second = watch.evaluate(report('FAIL', '2026-11-18T00:01:00Z'), first['state'])
        self.assertEqual([], second['events'])
        recovered = watch.evaluate(report('PASS'), second['state'])
        self.assertEqual('recovered', recovered['events'][0]['type'])

    def test_unknown_is_not_healthy_and_initial_pass_does_not_notify(self):
        self.assertEqual([], watch.evaluate(report('PASS'), None)['events'])
        self.assertEqual('problem', watch.evaluate(report('UNKNOWN'), None)['events'][0]['type'])

    def test_failed_delivery_does_not_advance_state_and_event_id_is_stable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'watch.json'
            calls = []
            def fail(event):
                calls.append(event)
                return False
            result = watch.cycle(report('FAIL'), path, fail)
            self.assertFalse(result['delivery_ok'])
            self.assertFalse(path.exists())
            success = watch.cycle(report('FAIL', '2026-11-18T00:01:00Z'), path,
                                  lambda event: calls.append(event) or True)
            self.assertTrue(success['delivery_ok'])
            self.assertEqual(calls[0]['id'], calls[1]['id'])
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', path.read_text())

    def test_unrelated_file_symlink_and_wrong_scope_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            for content in ['{"important":"keep"}',
                            '{"cellsure_ops_watch":1,"scope":"other"}']:
                path.write_text(content)
                with self.assertRaises(ValueError):
                    watch.cycle(report('FAIL'), path)
                self.assertEqual(content, path.read_text())
            link = Path(directory) / 'link.json'
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                watch.cycle(report('FAIL'), link)

    def test_new_restart_and_oom_are_reported_but_old_restart_count_is_not_a_new_incident(self):
        first = {**report('PASS'), 'pod_signals': [{'service': 'backend', 'uid': 'synthetic-pod',
                  'restarts': 3, 'oom_killed': False}]}
        baseline = watch.evaluate(first, None)
        self.assertFalse(any(x['check'] == 'backend-restarts' for x in baseline['events']))
        next_report = {**report('PASS', '2026-11-18T00:01:00Z'), 'pod_signals': [{
            'service': 'backend', 'uid': 'synthetic-pod', 'restarts': 4, 'oom_killed': True}]}
        failure = watch.evaluate(next_report, baseline['state'])
        names = {x['check'] for x in failure['events'] if x['type'] == 'problem'}
        self.assertIn('backend-restarts', names)
        self.assertIn('backend-oom', names)
        recovered = watch.evaluate(next_report, failure['state'])
        self.assertTrue(any(x['check'] == 'backend-oom' and x['type'] == 'recovered'
                            for x in recovered['events']))

    def test_restart_baseline_survives_unavailable_cluster_then_recovers(self):
        pod = {'service': 'backend', 'uid': 'same-pod', 'restarts': 3, 'oom_killed': False}
        first = watch.evaluate({**report('PASS'), 'pod_signals': [pod]}, None)
        outage = watch.evaluate({**report('UNKNOWN'), 'pod_signals': None}, first['state'])
        self.assertEqual([pod], outage['state']['pod_signals'])
        resumed = watch.evaluate({**report('PASS'), 'pod_signals': [
            {**pod, 'restarts': 5, 'oom_killed': True}]}, outage['state'])
        events = {(e['check'], e['type']) for e in resumed['events']}
        self.assertTrue({('api-auth', 'recovered'), ('backend-restarts', 'problem'),
                         ('backend-oom', 'problem')} <= events)

    def test_watch_cli_omits_unconfigured_checks_and_reports_unmeasurable_latency(self):
        sample = report('FAIL')
        sample['checks'] += [
            {'name': 'argocd', 'state': 'UNKNOWN'},
            {'name': 'backend-readiness', 'state': 'UNKNOWN'},
            {'name': 'frontend-http', 'state': 'PASS', 'elapsed_ms': 125}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            args = ['ops_watch.py', '--state', str(path), '--latency-ms', '100', *cli_args()]
            with patch('sys.argv', args), patch.dict('sys.modules', {'deployment_check': checks}), \
                    patch.object(checks, 'observe', return_value=sample), \
                    redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(0, watch.main())
            events = [json.loads(line) for line in stdout.getvalue().splitlines()]
            self.assertEqual({'api-auth': 'FAIL', 'api-auth-latency': 'UNKNOWN',
                              'frontend-http-latency': 'FAIL'},
                             {e['check']: e['state'] for e in events})
            self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', stdout.getvalue())
            self.assertTrue(path.exists())

    def test_webhook_rejects_redirects_and_reports_transport_failure(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.status = 202
        with patch.dict(os.environ, {'SYNTHETIC_WATCH_URL': 'https://example.test/watch'}), \
                patch.object(watch, 'build_opener', return_value=opener) as build:
            send = watch.webhook_sink('SYNTHETIC_WATCH_URL')
            self.assertTrue(send({'type': 'problem', 'state': 'FAIL'}))
            self.assertIs(watch.NoRedirect, build.call_args.args[0])
            self.assertIsNone(watch.NoRedirect().redirect_request(None, None, 302, '', {}, ''))
            request = opener.open.call_args.args[0]
            self.assertEqual('POST', request.get_method())
            self.assertEqual({'type': 'problem', 'state': 'FAIL'}, json.loads(request.data))
            for failure in [HTTPError('https://example.test/watch', 302, 'Moved', {}, None),
                            URLError('unavailable')]:
                opener.open.side_effect = failure
                self.assertFalse(send({'type': 'problem'}))

    def test_watch_cli_does_not_persist_when_delivery_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            args = ['ops_watch.py', '--state', str(path), '--webhook-env', 'TEST_URL', *cli_args()]
            with patch('sys.argv', args), patch.dict('sys.modules', {'deployment_check': checks}), \
                    patch.object(checks, 'observe', return_value=report('FAIL')), \
                    patch.object(watch, 'webhook_sink', return_value=lambda _: False), \
                    redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(2, watch.main())
            self.assertFalse(path.exists())
            self.assertEqual('delivery_unavailable', json.loads(stdout.getvalue())['monitor'])

    def test_invalid_watch_options_fail_before_observation(self):
        for flag, value in [('--interval', '0'), ('--latency-ms', '0'),
                            ('--webhook-env', 'invalid-name')]:
            args = ['ops_watch.py', '--state', 'unused.json', flag, value, *cli_args()]
            with self.subTest(flag=flag), patch('sys.argv', args), \
                    patch.dict('sys.modules', {'deployment_check': checks}), \
                    patch.object(checks, 'observe') as observe, \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                watch.main()
            observe.assert_not_called()


if __name__ == '__main__':
    unittest.main()
