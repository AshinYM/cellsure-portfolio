"""연간 인사이트 분석 서비스 매니페스트(FR-E4-01): kustomize로 오프라인 렌더, 값 없음, 최소 권한."""
from pathlib import Path
import shutil
import subprocess
import unittest

from team_quota import headroom

try:
    import yaml
except ImportError:  # CI runners without PyYAML skip the structural checks
    yaml = None

PRODUCT = Path(__file__).resolve().parents[2] / 'k8s/product'
ANALYSIS = PRODUCT / 'annual-insights'
PORT = 8087
SECRET_NAME = 'cellsure-annual-insights'


def render(path):
    out = subprocess.check_output(['kubectl', 'kustomize', str(path)], text=True, timeout=30)
    return [doc for doc in yaml.safe_load_all(out) if doc]


def by_kind(docs, kind):
    return [d for d in docs if d['kind'] == kind]


@unittest.skipUnless(shutil.which('kubectl') and yaml, 'kubectl and PyYAML are required')
class AnnualInsightsManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = render(ANALYSIS / 'base')
        cls.deployment = by_kind(cls.docs, 'Deployment')[0]
        cls.pod = cls.deployment['spec']['template']['spec']
        cls.container = cls.pod['containers'][0]
        cls.env = {e['name']: e for e in cls.container['env']}

    def test_renders_only_a_deployment_service_and_network_policy_in_the_team_namespace(self):
        self.assertEqual(['Deployment', 'NetworkPolicy', 'Service'], sorted(d['kind'] for d in self.docs))
        for doc in self.docs:
            self.assertEqual('g1-3', doc['metadata']['namespace'])

    def test_base_is_disabled_with_a_placeholder_image_and_production_enables_one_replica(self):
        self.assertEqual(0, self.deployment['spec']['replicas'])
        self.assertEqual(['cellsure-analysis:release-required'], [c['image'] for c in self.pod['containers']])
        production = by_kind(render(ANALYSIS / 'production'), 'Deployment')[0]
        self.assertEqual(1, production['spec']['replicas'])
        self.assertEqual('Recreate', production['spec']['strategy']['type'])

    def test_container_is_non_root_read_only_and_writes_only_to_a_temporary_volume(self):
        self.assertTrue(self.pod['securityContext']['runAsNonRoot'])
        self.assertFalse(self.pod['automountServiceAccountToken'])
        ctx = self.container['securityContext']
        self.assertFalse(ctx['allowPrivilegeEscalation'])
        self.assertTrue(ctx['readOnlyRootFilesystem'])
        self.assertEqual(['ALL'], ctx['capabilities']['drop'])
        self.assertEqual([{'name': 'temporary', 'mountPath': '/tmp'}], self.container['volumeMounts'])
        self.assertIn('emptyDir', self.pod['volumes'][0])

    def test_service_calls_the_backend_service_and_listens_on_its_port(self):
        self.assertEqual('http://cellsure-backend:8080/api/v1', self.env['CELLSURE_API']['value'])
        self.assertEqual(str(PORT), self.env['CELLSURE_ANNUAL_ANALYSIS_PORT']['value'])
        self.assertEqual('0.0.0.0', self.env['CELLSURE_ANNUAL_ANALYSIS_HOST']['value'])
        self.assertEqual([PORT], [p['containerPort'] for p in self.container['ports']])
        for probe in ('readinessProbe', 'livenessProbe'):
            self.assertEqual({'port': PORT}, self.container[probe]['tcpSocket'], probe)

    def test_service_key_is_only_referenced_by_name(self):
        key = self.env['CELLSURE_SERVICE_KEY']
        self.assertNotIn('value', key)
        self.assertEqual({'name': SECRET_NAME, 'key': 'CELLSURE_SERVICE_KEY'}, key['valueFrom']['secretKeyRef'])

    def test_only_backend_pods_may_call_it_and_it_may_only_reach_dns_and_the_backend(self):
        policy = by_kind(self.docs, 'NetworkPolicy')[0]['spec']
        self.assertEqual({'app': 'cellsure-annual-insights'}, policy['podSelector']['matchLabels'])
        self.assertEqual(['Ingress', 'Egress'], policy['policyTypes'])
        self.assertEqual([{'from': [{'podSelector': {'matchLabels': {'app': 'cellsure-backend'}}}],
                           'ports': [{'protocol': 'TCP', 'port': PORT}]}], policy['ingress'])
        targets = [rule['to'][0] for rule in policy['egress']]
        self.assertEqual({'kube-system'}, {t['namespaceSelector']['matchLabels']['kubernetes.io/metadata.name']
                                           for t in targets if 'namespaceSelector' in t})
        self.assertEqual([{'app': 'cellsure-backend'}], [t['podSelector']['matchLabels'] for t in targets if 'podSelector' in t])
        self.assertFalse([t for t in targets if 'ipBlock' in t], 'no internet egress: the service calls no LLM')

    def test_service_exposes_only_the_analysis_port_inside_the_cluster(self):
        service = by_kind(self.docs, 'Service')[0]['spec']
        self.assertEqual('ClusterIP', service['type'])
        self.assertEqual({'app': 'cellsure-annual-insights'}, service['selector'])
        self.assertEqual([PORT], [p['port'] for p in service['ports']])

    def test_team_quota_still_fits_with_ax_and_frontend_backend_rollouts(self):
        ax = by_kind(render(PRODUCT / 'ax/base'), 'Deployment')[0]['spec']['template']['spec']['containers']
        for key, left in headroom([*ax, self.container]).items():
            self.assertGreaterEqual(left, 0, key)

    def test_campus_fe_be_release_does_not_render_the_analysis_service(self):
        names = {d['metadata']['name'] for d in render(PRODUCT / 'production')}
        self.assertNotIn('cellsure-annual-insights', names)

    def test_campus_backend_calls_the_analysis_service_inside_the_cluster(self):
        backend = next(d for d in by_kind(render(PRODUCT / 'production'), 'Deployment')
                       if d['metadata']['name'] == 'cellsure-backend')
        env = {e['name']: e for e in backend['spec']['template']['spec']['containers'][0]['env']}
        self.assertEqual(f'http://{SECRET_NAME}:{PORT}/annual-insights',
                         env['CELLSURE_INSIGHTS_ANNUAL_ANALYSIS_URL']['value'])

    def test_campus_backend_calls_the_ax_analysis_server_for_audits_and_monthly_causes(self):
        # CELL-227: 소명 검증과 월간 변동 원인은 AX Pod의 분석 서버(Service cellsure-ax-analysis:8088). 경로는 입구마다 정해져 있다
        backend = next(d for d in by_kind(render(PRODUCT / 'production'), 'Deployment')
                       if d['metadata']['name'] == 'cellsure-backend')
        env = {e['name']: e for e in backend['spec']['template']['spec']['containers'][0]['env']}
        self.assertEqual('http://cellsure-ax-analysis:8088/explanation-audits',
                         env['CELLSURE_INSIGHTS_EXPLANATION_AUDIT_URL']['value'])
        self.assertEqual('http://cellsure-ax-analysis:8088/monthly-causes',
                         env['CELLSURE_INSIGHTS_MONTHLY_CAUSES_URL']['value'])


if __name__ == '__main__':
    unittest.main()
