"""Harbor publishing gates and credential handling, without registry calls."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / 'publish_image.py'
SPEC = importlib.util.spec_from_file_location('image_publisher', SCRIPT)
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)
SHA = 'a' * 40
DIGEST = 'sha256:' + 'b' * 64


class PublishImageTests(unittest.TestCase):
    def environment(self, **changes):
        return {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'SKALA4-YS/CELLSURE',
                'GITHUB_EVENT_NAME': 'push', 'GITHUB_REF': 'refs/heads/main',
                'GITHUB_SHA': SHA, 'GITHUB_RUN_ID': '12345', 'GITHUB_RUN_ATTEMPT': '1',
                'HARBOR_USERNAME': 'robot$g1-3+ci', 'HARBOR_PASSWORD': 'synthetic-test-only',
                **changes}

    def runner(self, command, **kwargs):
        if command[0] == 'git':
            return subprocess.CompletedProcess(command, 0, SHA + '\n', '')
        self.calls.append((command, kwargs))
        if command[1:3] == ['image', 'inspect']:
            user = '10001:10001' if command[-1] == 'cellsure-backend:ci' else '101:101'
            return subprocess.CompletedProcess(command, 0, json.dumps([
                {'Os': 'linux', 'Architecture': 'amd64', 'Config': {'User': user}}]), '')
        if command[1] == 'login':
            self.configs.append(Path(kwargs['env']['DOCKER_CONFIG']))
            self.assertTrue(self.configs[-1].is_dir())
            self.assertEqual(kwargs['input'], 'synthetic-test-only')
        stdout = f'layer: Pushed\n{SHA}-12345-1: digest: {DIGEST} size: 1234\n' if command[1] == 'push' else '{}'
        return subprocess.CompletedProcess(command, 0, stdout, '')

    def setUp(self):
        self.calls, self.configs = [], []

    def test_main_success_records_digest_and_removes_temporary_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            env = self.environment(GITHUB_OUTPUT=str(Path(directory) / 'output'),
                                   GITHUB_STEP_SUMMARY=str(Path(directory) / 'summary'))
            with patch.object(publisher.subprocess, 'run', side_effect=self.runner):
                result = publisher.publish('frontend', env)
            self.assertEqual(result['reference'], f'harbor.skala-gj.com/g1-3/frontend@{DIGEST}')
            self.assertIn(DIGEST, (Path(directory) / 'output').read_text())
            self.assertIn(SHA, (Path(directory) / 'summary').read_text())
            self.assertNotIn('synthetic-test-only', (Path(directory) / 'summary').read_text())
        self.assertTrue(self.configs)
        self.assertTrue(all(not p.exists() for p in self.configs))
        push = [args for args, _ in self.calls if args[1] == 'push'][0]
        self.assertEqual(push[-1], f'harbor.skala-gj.com/g1-3/frontend:{SHA}-12345-1')
        self.assertTrue(any(args[1:3] == ['manifest', 'inspect'] and args[-1].endswith(DIGEST)
                            for args, _ in self.calls))
        self.assertTrue(all('synthetic-test-only' not in ' '.join(args) for args, _ in self.calls))

    def test_pull_requests_forks_and_non_main_refs_never_invoke_tools(self):
        cases = [{'GITHUB_EVENT_NAME': 'pull_request'}, {'GITHUB_REF': 'refs/heads/feature/x'},
                 {'GITHUB_REPOSITORY': 'outside/fork'}, {'GITHUB_ACTIONS': 'false'},
                 {'GITHUB_EVENT_NAME': 'pull_request_target'}]
        for changes in cases:
            with self.subTest(changes=changes), patch.object(publisher.subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    publisher.publish('frontend', self.environment(**changes))
                run.assert_not_called()

    def test_missing_or_injected_context_and_wrong_robot_never_invoke_tools(self):
        cases = [{'GITHUB_SHA': ''}, {'GITHUB_SHA': 'main'}, {'GITHUB_RUN_ID': '1\nanything'},
                 {'GITHUB_RUN_ATTEMPT': '0'}, {'HARBOR_USERNAME': 'team-admin'},
                 {'HARBOR_PASSWORD': ''}, {'HARBOR_PASSWORD': 'bad\nvalue'}]
        for changes in cases:
            with self.subTest(changes=changes), patch.object(publisher.subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    publisher.publish('frontend', self.environment(**changes))
                run.assert_not_called()

    def test_manual_main_run_is_allowed_and_attempt_changes_tag(self):
        first = publisher.target('backend', self.environment(GITHUB_EVENT_NAME='workflow_dispatch'))
        second = publisher.target('backend', self.environment(GITHUB_RUN_ATTEMPT='2'))
        self.assertTrue(first.endswith('-12345-1'))
        self.assertTrue(second.endswith('-12345-2'))
        self.assertNotEqual(first, second)

    def test_backend_uses_its_own_image_and_non_root_uid(self):
        with patch.object(publisher.subprocess, 'run', side_effect=self.runner):
            result = publisher.publish('backend', self.environment())
        self.assertTrue(result['reference'].startswith('harbor.skala-gj.com/g1-3/backend@'))

    def test_root_image_never_logs_in_or_pushes(self):
        responses = [subprocess.CompletedProcess([], 0, SHA, ''),
                     subprocess.CompletedProcess([], 0, json.dumps([
                         {'Os': 'linux', 'Architecture': 'amd64', 'Config': {'User': '0'}}]), '')]
        with patch.object(publisher.subprocess, 'run', side_effect=responses) as run:
            with self.assertRaises(ValueError):
                publisher.publish('frontend', self.environment())
        self.assertEqual(run.call_count, 2)

    def test_rejects_unexpected_service(self):
        with patch.object(publisher.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                publisher.publish('../../other-project', self.environment())
            run.assert_not_called()

    def test_mismatched_checkout_never_logs_in(self):
        with patch.object(publisher.subprocess, 'run', return_value=
                          subprocess.CompletedProcess([], 0, 'c' * 40, '')):
            with self.assertRaises(ValueError):
                publisher.publish('frontend', self.environment())

    def test_arm_image_never_logs_in_or_pushes(self):
        responses = [subprocess.CompletedProcess([], 0, SHA, ''),
                     subprocess.CompletedProcess([], 0, json.dumps([
                         {'Os': 'linux', 'Architecture': 'arm64', 'Config': {'User': '101:101'}}]), '')]
        with patch.object(publisher.subprocess, 'run', side_effect=responses) as run:
            with self.assertRaises(ValueError):
                publisher.publish('frontend', self.environment())
        self.assertEqual(run.call_count, 2)

    def test_registry_failure_never_exposes_credentials_or_writes_success(self):
        def fail_push(command, **kwargs):
            if command[:2] == ['docker', 'push']:
                return subprocess.CompletedProcess(command, 1, '', 'denied: synthetic-test-only')
            return self.runner(command, **kwargs)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'output'
            with patch.object(publisher.subprocess, 'run', side_effect=fail_push):
                with self.assertRaises(RuntimeError) as error:
                    publisher.publish('frontend', self.environment(GITHUB_OUTPUT=str(output)))
            self.assertNotIn('synthetic-test-only', str(error.exception))
            self.assertFalse(output.exists())
        self.assertTrue(all(not p.exists() for p in self.configs))

    def test_push_without_digest_does_not_record_success(self):
        def no_digest(command, **kwargs):
            if command[:2] == ['docker', 'push']:
                return subprocess.CompletedProcess(command, 0, 'layer: Pushed\n', '')
            return self.runner(command, **kwargs)
        with patch.object(publisher.subprocess, 'run', side_effect=no_digest):
            with self.assertRaises(RuntimeError):
                publisher.publish('frontend', self.environment())


if __name__ == '__main__':
    unittest.main()
