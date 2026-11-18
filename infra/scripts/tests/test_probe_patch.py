"""Do not invent a BE health endpoint or couple liveness to database readiness."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    'probe_patch', Path(__file__).resolve().parents[1] / 'probe_patch.py')
probes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probes)
K8S_ROOT = Path(__file__).resolve().parents[2] / 'k8s'


class ProbePatchTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('kubectl'), 'kubectl is required for Kustomize rendering')
    def test_product_template_uses_http_probes_without_exposing_actuator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, path in {
                'backend.yaml': K8S_ROOT / 'backend.yaml.example',
                'ingress.yaml': K8S_ROOT / 'product/ingress.yaml.example',
            }.items():
                (root / name).write_text(path.read_text().replace(
                    'REPLACE_WITH_PROVIDED_NAMESPACE', 'g1-3'))
            settings = {'apiVersion': 'kustomize.config.k8s.io/v1beta1', 'kind': 'Kustomization',
                        'namespace': 'g1-3', 'resources': ['backend.yaml', 'ingress.yaml'],
                        'replicas': [{'name': 'cellsure-backend', 'count': 0}]}
            (root / 'kustomization.yaml').write_text(json.dumps(settings))
            command = ['kubectl', 'kustomize', str(root)]
            after = subprocess.check_output(command, text=True, timeout=15)
        self.assertNotIn('tcpSocket:', after)
        self.assertIn('replicas: 0', after)
        self.assertRegex(after, r'readinessProbe:\n +failureThreshold: 3\n +httpGet:\n +path: /actuator/health/readiness\n +port: http')
        for probe, retries in [('startup', 30), ('liveness', 3)]:
            self.assertRegex(after, fr'{probe}Probe:\n +failureThreshold: {retries}\n +httpGet:\n +path: /actuator/health/liveness\n +port: http')
        ingress = next(d for d in after.split('---') if 'kind: Ingress' in d)
        self.assertIn('path: /api', ingress)
        self.assertNotIn('/actuator', ingress)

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
