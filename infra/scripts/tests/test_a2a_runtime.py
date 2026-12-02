"""AX image entrypoint and health check: service selection, proxy/CA settings, probe logic."""
import importlib.util
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import socket
import tempfile
import threading
import unittest

CONTAINER = Path(__file__).resolve().parents[2] / 'containers/a2a'


def load(name):
    spec = importlib.util.spec_from_file_location(f'a2a_{name}', CONTAINER / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EntrypointTests(unittest.TestCase):
    def setUp(self):
        self.entry = load('entrypoint')

    def test_every_documented_service_has_a_python_module_command(self):
        expected = {'gateway', 'mcp-agent', 'mcp-intranet', 'notify-mcp', 'planner-agent',
                    'dept-agent', 'notify-relay', 'proposal-events', 'run-worker', 'pseudonym-build',
                    'explanation-audit'}
        self.assertEqual(expected, set(self.entry.SERVICES))
        for name in expected - {'explanation-audit'}:
            argv, _ = self.entry.build_command(name, {'AX_MCP_AUTH': 'oidc', 'AX_BOOTSTRAP_USER_ID': '7'})
            self.assertEqual('-m', argv[0], name)
            self.assertTrue(argv[1].startswith('cellsure_ax.'), name)

    def test_analysis_server_runs_the_flat_analysis_module_with_both_packages_importable(self):
        # CELL-227: explanation_audit_service는 분석 모듈을 flat import하고 BE 클라이언트는 cellsure_ax에 있다
        argv, env = self.entry.build_command('explanation-audit', {'AX_ANALYSIS_PATH': '/app/analysis', 'PATH': '/bin'})
        self.assertEqual(['-m', 'explanation_audit_service'], argv)
        self.assertEqual(['/app/analysis', '/app'], env['PYTHONPATH'].split(':'))
        self.assertEqual('/bin', env['PATH'])

    def test_analysis_server_refuses_to_start_without_the_analysis_path(self):
        with self.assertRaises(SystemExit) as error:
            self.entry.build_command('explanation-audit', {})
        self.assertIn('AX_ANALYSIS_PATH', str(error.exception))

    def test_unknown_service_is_rejected_with_the_valid_names(self):
        with self.assertRaises(SystemExit) as error:
            self.entry.build_command('shell', {})
        self.assertIn('gateway', str(error.exception))

    def test_agent_facing_servers_stay_on_loopback(self):
        for name, port in [('mcp-agent', '8765'), ('notify-mcp', '8767')]:
            argv, _ = self.entry.build_command(name, {'AX_MCP_INTRANET_HOST': '0.0.0.0'})
            self.assertEqual('127.0.0.1', argv[argv.index('--host') + 1], name)
            self.assertEqual(port, argv[argv.index('--port') + 1], name)

    def test_intranet_mcp_bind_address_comes_from_settings(self):
        env = {'AX_MCP_AUTH': 'oidc', 'AX_MCP_INTRANET_HOST': '10.0.0.5', 'AX_MCP_INTRANET_PORT': '9000'}
        argv, _ = self.entry.build_command('mcp-intranet', env)
        self.assertEqual('10.0.0.5', argv[argv.index('--host') + 1])
        self.assertEqual('9000', argv[argv.index('--port') + 1])
        default, _ = self.entry.build_command('mcp-intranet', {'AX_MCP_AUTH': 'oidc'})
        self.assertEqual('0.0.0.0', default[default.index('--host') + 1])
        self.assertEqual('8766', default[default.index('--port') + 1])

    def test_intranet_mcp_refuses_to_start_without_oidc(self):
        for env in [{}, {'AX_MCP_AUTH': 'dev'}]:
            with self.assertRaises(SystemExit) as error:
                self.entry.build_command('mcp-intranet', env)
            self.assertIn('AX_MCP_AUTH=oidc', str(error.exception))

    def test_pseudonym_build_is_a_one_shot_that_needs_the_lookup_user(self):
        argv, _ = self.entry.build_command('pseudonym-build', {'AX_BOOTSTRAP_USER_ID': '12'})
        self.assertEqual(['-m', 'cellsure_ax.pseudonym', 'build', '--user', '12'], argv)
        for env in [{}, {'AX_BOOTSTRAP_USER_ID': 'x; rm -rf /'}]:
            with self.assertRaises(SystemExit):
                self.entry.build_command('pseudonym-build', env)

    def test_intranet_mcp_idles_instead_of_crashing_until_enabled(self):
        idled, calls = [], []
        self.entry.main(['mcp-intranet'], {'AX_MCP_AUTH': 'oidc'}, exec_fn=lambda *a: calls.append(a),
                        idle_fn=lambda: idled.append(True))
        self.assertEqual([True], idled)
        self.assertEqual([], calls)
        self.entry.main(['mcp-intranet'], {'AX_MCP_AUTH': 'oidc', 'AX_MCP_INTRANET_ENABLED': 'true'},
                        exec_fn=lambda *a: calls.append(a), idle_fn=lambda: idled.append(True))
        self.assertEqual(1, len(calls))
        self.assertEqual([True], idled)

    def test_invalid_intranet_port_fails_before_start(self):
        with self.assertRaises(SystemExit):
            self.entry.build_command('mcp-intranet', {'AX_MCP_AUTH': 'oidc', 'AX_MCP_INTRANET_PORT': 'abc'})

    def test_proxy_setting_always_bypasses_loopback(self):
        _, env = self.entry.build_command('gateway', {'HTTPS_PROXY': 'http://proxy.internal:3128',
                                                      'NO_PROXY': 'cellsure-backend,.svc'})
        for host in ['127.0.0.1', 'localhost', 'cellsure-backend', '.svc']:
            self.assertIn(host, env['NO_PROXY'].split(','))
        self.assertEqual(env['NO_PROXY'], env['no_proxy'])

    def test_no_proxy_is_untouched_when_no_proxy_is_configured(self):
        _, env = self.entry.build_command('gateway', {})
        self.assertNotIn('NO_PROXY', env)

    def test_existing_ca_bundle_is_used_by_every_http_client(self):
        with tempfile.NamedTemporaryFile(suffix='.pem') as bundle:
            _, env = self.entry.build_command('gateway', {'AX_CA_BUNDLE': bundle.name})
        for key in ['SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE']:
            self.assertEqual(bundle.name, env[key])

    def test_missing_ca_bundle_keeps_the_default_trust_store(self):
        _, env = self.entry.build_command('gateway', {'AX_CA_BUNDLE': '/nonexistent/ca.pem'})
        self.assertNotIn('SSL_CERT_FILE', env)

    def test_main_replaces_the_process_with_python_and_never_uses_a_shell(self):
        calls = []
        self.entry.main(['gateway'], {'PATH': '/bin'},
                        exec_fn=lambda exe, argv, env: calls.append((exe, argv, env)))
        exe, argv, env = calls[0]
        self.assertEqual(exe, argv[0])
        self.assertEqual(['-m', 'cellsure_ax.gateway'], argv[1:])
        self.assertEqual('/bin', env['PATH'])

    def test_main_without_a_service_name_is_an_error(self):
        with self.assertRaises(SystemExit):
            self.entry.main([], {}, exec_fn=lambda *a: None)


class QuietHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        status = 200 if self.path == '/healthz' else 503 if self.path == '/readyz' else 404
        self.send_response(status)
        self.end_headers()

    def log_message(self, *args):
        pass


class HealthcheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.health = load('healthcheck')
        cls.server = HTTPServer(('127.0.0.1', 0), QuietHandler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def url(self, path):
        return f'http://127.0.0.1:{self.port}{path}'

    def test_ok_status_passes(self):
        self.assertEqual(0, self.health.main([self.url('/healthz')], {}))

    def test_server_error_status_fails(self):
        self.assertEqual(1, self.health.main([self.url('/readyz')], {}))

    def test_missing_endpoint_fails_in_http_mode(self):
        self.assertEqual(1, self.health.main([self.url('/nothing')], {}))

    def test_tcp_mode_passes_when_the_port_is_open_even_without_endpoint(self):
        self.assertEqual(0, self.health.main([self.url('/nothing')], {'AX_HEALTH_MODE': 'tcp'}))

    def test_unreachable_port_fails_in_both_modes(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            closed = sock.getsockname()[1]
        url = f'http://127.0.0.1:{closed}/healthz'
        self.assertEqual(1, self.health.main([url], {}))
        self.assertEqual(1, self.health.main([url], {'AX_HEALTH_MODE': 'tcp'}))

    def test_url_can_come_from_the_environment_and_absence_passes(self):
        self.assertEqual(0, self.health.main([], {'AX_HEALTH_URL': self.url('/healthz')}))
        self.assertEqual(0, self.health.main([], {}))

    def test_disabled_optional_service_always_passes_its_probe(self):
        env = {'AX_HEALTH_REQUIRES': 'AX_MCP_INTRANET_ENABLED'}
        self.assertEqual(0, self.health.main([self.url('/readyz')], env))
        self.assertEqual(1, self.health.main([self.url('/readyz')], {**env, 'AX_MCP_INTRANET_ENABLED': 'true'}))

    def test_only_http_urls_are_probed(self):
        self.assertEqual(1, self.health.main(['file:///etc/passwd'], {}))

    def test_proxy_environment_is_ignored_for_local_probes(self):
        env = {'HTTP_PROXY': 'http://127.0.0.1:1', 'http_proxy': 'http://127.0.0.1:1'}
        import os
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            self.assertEqual(0, self.health.main([self.url('/healthz')], {}))
        finally:
            for key, value in saved.items():
                os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)


if __name__ == '__main__':
    unittest.main()
