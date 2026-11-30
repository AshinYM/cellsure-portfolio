"""The initial product revision can be registered without starting a Pod or exposing a route."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

PRODUCT = Path(__file__).resolve().parents[2] / 'k8s/product'
RELEASE = PRODUCT / 'first-release'


class FirstReleaseTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('kubectl'), 'kubectl is required for Kustomize rendering')
    def test_first_sync_creates_only_disabled_workloads_and_internal_services(self):
        rendered = subprocess.check_output(['kubectl', 'kustomize', str(RELEASE)], text=True, timeout=15)
        resources = rendered.split('\n---\n')
        kinds = sorted(re.search(r'^kind: (\S+)', r, re.MULTILINE).group(1) for r in resources)
        self.assertEqual(['Deployment', 'Deployment', 'Service', 'Service'], kinds)
        self.assertEqual(4, rendered.count('namespace: g1-3\n'))
        self.assertEqual(2, rendered.count('replicas: 0\n'))
        self.assertEqual(2, rendered.count('type: ClusterIP\n'))
        self.assertNotIn('REPLACE_WITH', rendered)
        for service in ['frontend', 'backend']:
            self.assertRegex(rendered, rf'image: harbor\.skala-gj\.com/g1-3/{service}@sha256:[a-f0-9]{{64}}')
        self.assertIn('path: /actuator/health/readiness', rendered)
        self.assertIn('name: rds-credentials', rendered)

    def test_manual_argo_application_tracks_the_workload_path(self):
        app = json.loads((PRODUCT / 'application.first-release.yaml.example').read_text())
        spec = app['spec']
        self.assertEqual('g1-3', spec['project'])
        self.assertEqual('g1-3', spec['destination']['namespace'])
        self.assertEqual('main', spec['source']['targetRevision'])
        self.assertEqual('infra/k8s/product/first-release', spec['source']['path'])
        self.assertNotIn('automated', spec.get('syncPolicy', {}))

    @unittest.skipUnless(shutil.which('kubectl'), 'kubectl is required for Kustomize rendering')
    def test_production_routes_tls_traffic_to_the_running_product(self):
        rendered = subprocess.check_output(
            ['kubectl', 'kustomize', str(PRODUCT / 'production')], text=True, timeout=15,
        )
        resources = rendered.split('\n---\n')
        kinds = sorted(re.search(r'^kind: (\S+)', resource, re.MULTILINE).group(1) for resource in resources)
        self.assertEqual(['Deployment', 'Deployment', 'Ingress', 'Service', 'Service'], kinds)
        self.assertEqual(5, rendered.count('namespace: g1-3\n'))
        self.assertEqual(2, rendered.count('replicas: 1\n'))
        ingress = next(resource for resource in resources if '\nkind: Ingress\n' in resource)
        self.assertRegex(ingress, r'(?m)^  - host: g1-3\.skala-gj\.com$')
        self.assertIn('secretName: team-tls', ingress)
        routes = re.findall(
            r'\n          service:\n            name: (\S+)\n            port:\n'
            r'              number: (\d+)\n        path: (\S+)\n        pathType: Prefix',
            ingress,
        )
        self.assertEqual([('cellsure-backend', '8080', '/api'), ('cellsure-frontend', '80', '/')], routes)

    @unittest.skipUnless(shutil.which('kubectl'), 'kubectl is required for Kustomize rendering')
    def test_production_backend_reads_service_keys_from_secret(self):
        rendered = subprocess.check_output(
            ['kubectl', 'kustomize', str(PRODUCT / 'production')], text=True, timeout=15,
        )
        backend = next(r for r in rendered.split('\n---\n') if 'name: cellsure-backend\n  namespace' in r and 'kind: Deployment' in r)
        for key in ('CELLSURE_SERVICE_KEYS', 'CELLSURE_NOTIFICATION_SERVICES', 'CELLSURE_AGENT_RUN_SERVICES'):
            self.assertRegex(
                backend,
                rf'- name: {key}\n\s+valueFrom:\n\s+secretKeyRef:\n\s+key: {key}\n\s+name: cellsure-service-keys\n',
            )
        self.assertNotRegex(backend, r'- name: CELLSURE_SERVICE_KEYS\n\s+value:')


if __name__ == '__main__':
    unittest.main()
