"""Rollback rehearsal can only touch its own isolated frontend containers."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    'rollback_rehearsal', Path(__file__).resolve().parents[1] / 'rollback_rehearsal.py')
drill = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(drill)
IMAGE = 'harbor.skala-gj.com/g1-3/frontend@sha256:' + 'a' * 64
CANDIDATE = IMAGE[:-64] + 'b' * 64


class DockerFixture:
    def __init__(self, *, wrong_rollback=False, cleanup_failure=False, fault_code=1):
        self.wrong_rollback = wrong_rollback
        self.cleanup_failure = cleanup_failure
        self.fault_code = fault_code
        self.containers = {}
        self.networks = {}
        self.stages = []

    def __call__(self, cmd, **kwargs):
        action = cmd[1]
        if action == 'pull':
            return ''
        if action == 'run':
            name = cmd[cmd.index('--name') + 1]
            stage = name.rsplit('-', 1)[-1]
            self.stages.append(stage)
            fault = '/bin/false' in cmd
            self.containers[name] = {
                'State': {'Running': not fault, 'Status': 'exited' if fault else 'running',
                          'ExitCode': self.fault_code if fault else 0},
                'Config': {'Image': cmd[-1],
                           'Labels': {'cellsure.rehearsal': cmd[cmd.index('--label') + 1].split('=')[1]}}}
            return ''
        if action == 'exec':
            if cmd[-1].endswith('/healthz'):
                return 'ok\n'
            if cmd[2].endswith('-rollback') and self.wrong_rollback:
                return '<html>wrong revision</html>'
            return '<html>' + self.containers[cmd[2]]['Config']['Image'] + '</html>'
        if cmd[1:3] == ['container', 'inspect']:
            return json.dumps([self.containers[cmd[-1]]])
        if action == 'rm':
            if self.cleanup_failure and cmd[-1].endswith('-fault'):
                raise RuntimeError('simulated Docker removal failure')
            del self.containers[cmd[-1]]
            return ''
        if cmd[1:3] == ['network', 'create']:
            self.networks[cmd[-1]] = cmd[cmd.index('--label') + 1].split('=')[1]
            return ''
        if cmd[1:3] == ['network', 'inspect']:
            return json.dumps([{'Labels': {'cellsure.rehearsal': self.networks[cmd[-1]]},
                                'Containers': self.containers}])
        if cmd[1:3] == ['network', 'rm']:
            del self.networks[cmd[-1]]
            return ''
        raise AssertionError(f'Unexpected Docker command: {cmd[:3]}')


class RollbackRehearsalTests(unittest.TestCase):
    def test_backend_tags_and_foreign_registries_are_rejected(self):
        for image in [IMAGE.replace('frontend', 'backend'), IMAGE.split('@')[0] + ':latest',
                      IMAGE.replace('harbor.skala-gj.com', 'outside.test')]:
            with self.subTest(image=image), self.assertRaises(ValueError):
                drill.validate_image(image)

    def test_owned_container_must_match_run_and_image_before_removal(self):
        info = {'Config': {'Image': IMAGE, 'Labels': {'cellsure.rehearsal': 'run-a'}}}
        with patch.object(drill, 'inspect_container', return_value=info), \
                patch.object(drill, 'tool') as tool:
            with self.assertRaises(ValueError):
                drill.remove_owned('container', 'run-b', IMAGE)
            tool.assert_not_called()
            drill.remove_owned('container', 'run-a', IMAGE)
            self.assertEqual(['docker', 'rm', '--force', 'container'], tool.call_args.args[0])

    def test_runtime_has_no_published_port_or_database_or_secret_mounts(self):
        args = drill.run_arguments('synthetic-run', IMAGE, False)
        self.assertNotIn('--publish', args)
        self.assertIn('--read-only', args)
        self.assertIn('ALL', args)
        self.assertIn('--network', args)
        self.assertNotIn('--env', args)
        self.assertNotIn('--volume', args)
        self.assertNotIn('--privileged', args)
        broken = drill.run_arguments('synthetic-run', IMAGE, True)
        self.assertIn('/bin/false', broken)

    def test_cli_failures_do_not_echo_docker_credentials(self):
        response = subprocess.CompletedProcess([], 1, '', 'SYNTHETIC_PRIVATE_VALUE')
        with patch.object(drill.subprocess, 'run', return_value=response):
            with self.assertRaises(RuntimeError) as error:
                drill.tool(['docker', 'inspect', 'synthetic'])
        self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', str(error.exception))

    def test_cli_passes_only_when_old_content_is_restored_and_owned_resources_are_removed(self):
        docker = DockerFixture()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'report.json'
            args = ['rollback_rehearsal.py', '--previous-image', IMAGE,
                    '--candidate-image', CANDIDATE, '--confirm-isolated', '--output', str(out)]
            with patch('sys.argv', args), patch.object(drill, 'tool', side_effect=docker), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(0, drill.main())
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    drill.main()
            saved = json.loads(out.read_text())
            self.assertEqual('PASS', saved['result'])
            self.assertTrue(saved['cleanup_complete'])
            baseline, _, fault, restored = saved['stages']
            self.assertEqual(hashlib.sha256(f'<html>{IMAGE}</html>'.encode()).hexdigest(),
                             restored['index_sha256'])
            self.assertEqual(baseline['index_sha256'], restored['index_sha256'])
            self.assertIsNone(fault['index_sha256'])
            self.assertEqual(['baseline', 'candidate', 'fault', 'rollback'], docker.stages)
        self.assertFalse(docker.containers or docker.networks)

    def test_rehearsal_rejects_unexpected_fault_or_wrong_rollback_body_and_cleans_up(self):
        for options, failed_stage in [({'fault_code': 137}, 'fault'),
                                      ({'wrong_rollback': True}, 'rollback')]:
            docker = DockerFixture(**options)
            with self.subTest(options=options), patch.object(drill, 'tool', side_effect=docker):
                report = drill.rehearse(IMAGE, CANDIDATE)
                self.assertEqual('FAIL', report['result'])
                self.assertEqual(failed_stage, report['stages'][-1]['stage'])
                self.assertFalse(report['stages'][-1]['passed'])
                self.assertTrue(report['cleanup_complete'])
                self.assertFalse(docker.containers or docker.networks)

    def test_rehearsal_reports_resource_left_behind_after_failed_cleanup(self):
        docker = DockerFixture(cleanup_failure=True)
        with patch.object(drill, 'tool', side_effect=docker):
            report = drill.rehearse(IMAGE, CANDIDATE)
        self.assertEqual('FAIL', report['result'])
        self.assertFalse(report['cleanup_complete'])
        self.assertEqual(['fault'], [name.rsplit('-', 1)[-1] for name in docker.containers])
        self.assertEqual(1, len(docker.networks))

    def test_health_poll_tolerates_one_transient_wget_failure(self):
        with patch.object(drill, 'inspect_container', return_value={'State': {'Running': True}}), \
                patch.object(drill.time, 'sleep'), \
                patch.object(drill, 'tool', side_effect=[RuntimeError(), 'ok\n', '<html/>']):
            digest = drill.frontend_fingerprint('synthetic')
        self.assertEqual(hashlib.sha256(b'<html/>').hexdigest(), digest)


if __name__ == '__main__':
    unittest.main()
