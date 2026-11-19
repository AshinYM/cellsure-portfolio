"""Deployment decisions, unavailable inputs and credential-safe observations."""
import copy
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

SPEC = importlib.util.spec_from_file_location(
    'deployment_check', Path(__file__).resolve().parents[1] / 'deployment_check.py')
checks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checks)
IMAGES = {s: f'harbor.skala-gj.com/g1-3/{s}@sha256:' + c * 64
          for s, c in [('frontend', 'a'), ('backend', 'b')]}
ORIGIN = 'https://g1-3.skala-gj.com'
REVISION = 'd' * 40


def cli_args(*extra):
    return ['--context', 'g1-3', '--namespace', 'g1-3', '--base-url', ORIGIN,
            '--frontend-image', IMAGES['frontend'], '--backend-image', IMAGES['backend'],
            *extra]


def resources():
    items = []
    for service, image in IMAGES.items():
        name = 'cellsure-' + service
        items.append({'kind': 'Deployment', 'metadata': {
            'name': name, 'namespace': 'g1-3', 'generation': 2},
            'spec': {'replicas': 1, 'template': {'spec': {'containers': [
                {'name': service, 'image': image}]}}},
            'status': {'observedGeneration': 2, 'updatedReplicas': 1,
                       'readyReplicas': 1, 'availableReplicas': 1}})
        items.append({'kind': 'Pod', 'metadata': {'namespace': 'g1-3',
            'name': name + '-synthetic', 'labels': {'app': name}},
            'spec': {'containers': [{'name': service, 'image': image}]},
            'status': {'phase': 'Running', 'containerStatuses': [{
                'name': service, 'ready': True, 'imageID': image}]}})
        items.append({'kind': 'Service', 'metadata': {
            'namespace': 'g1-3', 'name': name}, 'spec': {'selector': {'app': name},
            'ports': [{'port': 80 if service == 'frontend' else 8080}]}})
    items.append({'kind': 'Ingress', 'metadata': {
        'namespace': 'g1-3', 'name': 'cellsure-web'}, 'spec': {
        'tls': [{'hosts': ['g1-3.skala-gj.com'], 'secretName': 'team-tls'}],
        'rules': [{'host': 'g1-3.skala-gj.com', 'http': {'paths': [
            {'path': path, 'backend': {'service': {'name': 'cellsure-' + name,
                'port': {'number': port}}}}
            for path, name, port in [('/', 'frontend', 80), ('/api', 'backend', 8080)]
        ]}}]}})
    return items


class DeploymentCheckTests(unittest.TestCase):
    def test_ready_workloads_and_exact_runtime_images_pass_without_mutating_input(self):
        items = resources()
        before = copy.deepcopy(items)
        result = checks.assess_resources(items, IMAGES, 'g1-3', 'g1-3.skala-gj.com')
        self.assertTrue(all(c['state'] == 'PASS' for c in result))
        self.assertEqual(items, before)

    def test_zero_replicas_and_missing_products_are_not_success(self):
        for items in [[], resources()]:
            if items:
                items[0]['spec']['replicas'] = 0
            result = checks.assess_resources(items, IMAGES, 'g1-3', 'g1-3.skala-gj.com')
            self.assertTrue(any(c['state'] == 'FAIL' for c in result))

    def test_missing_deployment_keeps_the_same_check_names_for_recovery(self):
        good = checks.assess_resources(resources(), IMAGES, 'g1-3', 'g1-3.skala-gj.com')
        missing = checks.assess_resources([], IMAGES, 'g1-3', 'g1-3.skala-gj.com')
        self.assertEqual([c['name'] for c in good], [c['name'] for c in missing])

    def test_previous_generation_ready_and_wrong_runtime_digest_fail(self):
        for mutation in ['old_generation', 'wrong_digest']:
            items = resources()
            if mutation == 'old_generation':
                items[0]['status']['observedGeneration'] = 1
            else:
                items[1]['status']['containerStatuses'][0]['imageID'] = 'sha256:' + 'c' * 64
            result = checks.assess_resources(items, IMAGES, 'g1-3', 'g1-3.skala-gj.com')
            self.assertTrue(any(c['state'] == 'FAIL' for c in result))

    def test_rollout_waits_for_extra_nonterminating_pods_even_at_the_same_digest(self):
        items = resources()
        extra = copy.deepcopy(items[1])
        extra['metadata']['name'] = 'cellsure-frontend-old'
        items.append(extra)
        result = checks.assess_resources(items, IMAGES, 'g1-3', 'g1-3.skala-gj.com')
        self.assertEqual('FAIL', next(c['state'] for c in result
                                     if c['name'] == 'cellsure-frontend-runtime'))
        extra['metadata']['deletionTimestamp'] = '2026-11-18T00:00:00Z'
        result = checks.assess_resources(items, IMAGES, 'g1-3', 'g1-3.skala-gj.com')
        self.assertEqual('PASS', checks.verdict(result))

    def test_in_cluster_truncated_and_malformed_lists_cannot_confirm_readiness(self):
        opener = MagicMock()
        file_contents = ['g1-3', 'synthetic-auth-token']
        for body in [{'items': [], 'metadata': {'continue': 'more'}}, {'items': [None]}]:
            opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(body)
            with self.subTest(body=body), patch.object(checks.Path, 'read_text', side_effect=file_contents), \
                    patch.object(checks.ssl, 'create_default_context'), \
                    patch.object(checks, 'build_opener', return_value=opener):
                self.assertIsNone(checks.in_cluster_resources('g1-3'))

    def test_in_cluster_lists_only_expected_resources_and_scopes_token_to_api(self):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = (
            b'{"items":[{"metadata":{"name":"synthetic"}}]}')
        with patch.object(checks.Path, 'read_text', side_effect=['g1-3', 'synthetic-auth-token']), \
                patch.object(checks.ssl, 'create_default_context'), \
                patch.object(checks, 'build_opener', return_value=opener):
            snapshot = checks.cluster_snapshot('in-cluster', 'g1-3', True)
        self.assertEqual(['Deployment', 'Pod', 'Service', 'Ingress'],
                         [x['kind'] for x in snapshot['items']])
        for call in opener.open.call_args_list:
            request = call.args[0]
            self.assertTrue(request.full_url.startswith('https://kubernetes.default.svc/'))
            self.assertIn('/namespaces/g1-3/', request.full_url)
            self.assertEqual('GET', request.get_method())
            self.assertEqual('Bearer synthetic-auth-token', request.get_header('Authorization'))
        with patch.object(checks.Path, 'read_text', return_value='other-namespace'), \
                patch.object(checks, 'build_opener') as build:
            self.assertIsNone(checks.in_cluster_resources('g1-3'))
            build.assert_not_called()

    def test_cli_success_requires_all_probes_and_does_not_expose_http_body(self):
        responses = [
            {'status': 200, 'body': b'ok'},
            {'status': 401, 'body': b'{"error":{"code":"UNAUTHENTICATED","detail":"synthetic-only"}}'},
            {'status': 200, 'body': b'{"status":"UP"}'},
        ]
        app = {'status': {'sync': {'status': 'Synced', 'revision': REVISION},
                          'health': {'status': 'Healthy'}}}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'report.json'
            args = cli_args('--argo-app', 'cellsure', '--gitops-revision', REVISION,
                            '--readiness-path', '/ready', '--output', str(output))
            with patch('sys.argv', ['deployment_check.py', *args]), \
                    patch.object(checks, 'read_json', side_effect=[{'items': resources()}, app]), \
                    patch.object(checks, 'http_snapshot', side_effect=responses) as http:
                self.assertEqual(0, checks.main())
            self.assertEqual([ORIGIN + p for p in ['/healthz', '/api/v1/me', '/ready']],
                             [call.args[0] for call in http.call_args_list])
            saved = output.read_text()
            self.assertEqual('PASS', json.loads(saved)['result'])
            self.assertNotIn('synthetic-only', saved)
            self.assertEqual(0o600, output.stat().st_mode & 0o777)
            with self.assertRaises(FileExistsError):
                checks.write_report(output, {})
            self.assertEqual(saved, output.read_text())

    def test_cli_network_loss_keeps_workload_check_names_and_returns_not_ready(self):
        with patch('sys.argv', ['deployment_check.py', *cli_args()]), \
                patch.object(checks.subprocess, 'run', side_effect=subprocess.TimeoutExpired('kubectl', 1)), \
                patch.object(checks, 'http_snapshot', return_value=None), \
                redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(2, checks.main())
        data = json.loads(stdout.getvalue())
        names = {x['name'] for x in data['checks']}
        self.assertIn('cellsure-backend-runtime', names)
        self.assertIn('cluster', names)
        self.assertTrue(all(x['state'] == 'UNKNOWN' for x in data['checks']))
        self.assertIsNone(data['pod_signals'])
        self.assertEqual('NOT_READY', data['result'])

    def test_cli_rejects_unapproved_readiness_path_shapes(self):
        for path in ['//other.test/ready', '/api/../ready']:
            with self.subTest(path=path), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                checks.arguments(cli_args('--readiness-path', path))

    def test_http_transport_failures_are_distinct_from_http_status_errors(self):
        opener = MagicMock()
        error_body = io.BytesIO(b'not ready')
        opener.open.side_effect = [HTTPError(ORIGIN, 503, 'Unavailable', {}, error_body),
                                   URLError('offline')]
        with patch.object(checks, 'build_opener', return_value=opener):
            response = checks.http_snapshot(ORIGIN + '/ready')
            self.assertEqual(503, response['status'])
            self.assertTrue(error_body.closed)
            self.assertIsNone(checks.http_snapshot(ORIGIN + '/ready'))

    def test_api_rewrite_wrong_namespace_and_service_selector_are_rejected(self):
        for mutation in ['namespace', 'selector', 'rewrite']:
            items = resources()
            if mutation == 'namespace':
                items[0]['metadata']['namespace'] = 'other'
            elif mutation == 'selector':
                items[2]['spec']['selector']['app'] = 'other'
            else:
                items[-1]['metadata']['annotations'] = {
                    'nginx.ingress.kubernetes.io/rewrite-target': '/'}
            result = checks.assess_resources(items, IMAGES, 'g1-3', 'g1-3.skala-gj.com')
            self.assertTrue(any(c['state'] == 'FAIL' for c in result))

    def test_unavailable_cluster_is_unknown_and_never_echoes_cli_credentials(self):
        failure = subprocess.CompletedProcess([], 1, '', 'SYNTHETIC_PRIVATE_VALUE')
        with patch.object(checks.subprocess, 'run', return_value=failure) as run:
            result = checks.cluster_snapshot('g1-3', 'g1-3')
        self.assertEqual('UNKNOWN', result['state'])
        self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', json.dumps(result))
        self.assertIn('get', run.call_args.args[0])
        self.assertNotIn('secrets', run.call_args.args[0])

    def test_missing_health_contract_and_argo_are_unverified_not_green(self):
        result = checks.assess_argo(None, None)
        self.assertEqual('UNKNOWN', result['state'])
        self.assertEqual('NOT_READY', checks.verdict([
            {'state': 'PASS'}, {'state': 'UNKNOWN'}]))

    def test_synced_but_unhealthy_and_wrong_revision_are_not_pass(self):
        app = {'status': {'sync': {'status': 'Synced', 'revision': 'a' * 40},
                          'health': {'status': 'Degraded'}}}
        self.assertEqual('FAIL', checks.assess_argo(app, 'a' * 40)['state'])
        app['status']['health']['status'] = 'Healthy'
        self.assertEqual('FAIL', checks.assess_argo(app, 'b' * 40)['state'])
        self.assertEqual('PASS', checks.assess_argo(app, 'a' * 40)['state'])

    def test_image_tags_and_credential_bearing_urls_are_rejected_before_network(self):
        with self.assertRaises(ValueError):
            checks.validate_image('frontend', 'harbor.skala-gj.com/g1-3/frontend:latest')
        for url in ['https://user:private@example.test', 'http://example.test',
                    'https://example.test/?token=private', 'https://example.test/#private']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                checks.validate_base_url(url)

    def test_healthy_http_requires_contract_body_and_no_redirects(self):
        self.assertEqual('FAIL', checks.assess_http('frontend-http', {
            'status': 200, 'body': b'<html>SPA fallback</html>'}, 'ok')['state'])
        self.assertEqual('PASS', checks.assess_http('frontend-http', {
            'status': 200, 'body': b'ok\n'}, 'ok')['state'])
        self.assertEqual('FAIL', checks.assess_http('api-auth', {
            'status': 302, 'body': b''}, 'unauthenticated')['state'])
        self.assertEqual('PASS', checks.assess_http('api-auth', {
            'status': 401, 'body': b'{"error":{"code":"UNAUTHENTICATED"}}'},
            'unauthenticated')['state'])


if __name__ == '__main__':
    unittest.main()
