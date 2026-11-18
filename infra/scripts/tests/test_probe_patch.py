"""Do not invent a BE health endpoint or couple liveness to database readiness."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    'probe_patch', Path(__file__).resolve().parents[1] / 'probe_patch.py')
probes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probes)


class ProbePatchTests(unittest.TestCase):
    def test_readiness_requires_an_explicit_agreed_path(self):
        for path in [None, '', '//outside.test/health', '/health?token=private', '/a/../health']:
            with self.subTest(path=path), self.assertRaises(ValueError):
                probes.patch_for(path)

    def test_readiness_only_does_not_invent_a_liveness_probe(self):
        patch = probes.patch_for('/internal/ready')
        container = patch['spec']['template']['spec']['containers'][0]
        self.assertEqual('/internal/ready', container['readinessProbe']['httpGet']['path'])
        self.assertEqual('http', container['readinessProbe']['httpGet']['port'])
        self.assertNotIn('livenessProbe', container)
        self.assertNotIn('startupProbe', container)
        self.assertNotIn('replicas', patch['spec'])

    def test_liveness_is_separate_and_startup_guards_liveness(self):
        patch = probes.patch_for('/internal/ready', '/internal/live', 8081)
        container = patch['spec']['template']['spec']['containers'][0]
        self.assertEqual('/internal/live', container['livenessProbe']['httpGet']['path'])
        self.assertEqual('/internal/live', container['startupProbe']['httpGet']['path'])
        self.assertEqual(8081, container['startupProbe']['httpGet']['port'])
        with self.assertRaises(ValueError):
            probes.patch_for('/ready', '/ready')

    def test_cli_rejects_zero_port_and_preserves_an_existing_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'probe.json'
            args = ['probe_patch.py', '--readiness-path', '/internal/ready', '--output', str(output)]
            with patch('sys.argv', [*args, '--port', '0']), redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                probes.main()
            self.assertFalse(output.exists())
            with patch('sys.argv', [*args, '--port', '8081']), redirect_stdout(io.StringIO()):
                probes.main()
            saved = output.read_text()
            target = json.loads(saved)['spec']['template']['spec']['containers'][0]
            self.assertEqual(8081, target['readinessProbe']['httpGet']['port'])
            self.assertEqual(0o600, output.stat().st_mode & 0o777)
            with patch('sys.argv', args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                probes.main()
            self.assertEqual(saved, output.read_text())


if __name__ == '__main__':
    unittest.main()
