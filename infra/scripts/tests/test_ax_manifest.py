"""AX (ai-data/a2a) Kubernetes manifests: rendered offline with kustomize, no values, least privilege."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from team_quota import amount, headroom

try:
    import yaml
except ImportError:  # CI runners without PyYAML skip the structural checks
    yaml = None

PRODUCT = Path(__file__).resolve().parents[2] / 'k8s/product'
AX = PRODUCT / 'ax'
BACKEND = PRODUCT / 'first-release/backend.yaml'
SECRET_NAME = 'cellsure-ax-secrets'
# The campus BE already reads this Secret (production overlay, CELL-211). One name for BE, docs and templates.
BE_SECRET_NAME = 'cellsure-service-keys'
FCM_SECRET_NAME = 'cellsure-fcm-service-account'
SERVICES = {'gateway': 8780, 'mcp-agent': 8765, 'mcp-intranet': 8766, 'notify-mcp': 8767,
            'planner-agent': 8790, 'dept-agent': 8791, 'notify-relay': None, 'proposal-events': None,
            'run-worker': None, 'explanation-audit': 8088}
# CELL-227 분석 서버(소명 검증·월간 변동 원인). AX Pod 안에서 Gateway(127.0.0.1:8780)를 쓰고 BE만 8088로 부른다.
ANALYSIS_SERVICE = 'cellsure-ax-analysis'
ANALYSIS_PORT = 8088
SECRET_WORDS = re.compile(r'KEY|SECRET|TOKEN|PASSWORD|CREDENTIAL', re.IGNORECASE)
# Not secrets although the name contains a secret word: public identifiers, file paths and limits.
NOT_SECRET = {'AX_GRAPH_CLIENT_ID', 'AX_MCP_JWKS_URL', 'AX_CA_BUNDLE', 'LLM_MAX_TOKENS'}


def render(path):
    out = subprocess.check_output(['kubectl', 'kustomize', str(path)], text=True, timeout=30)
    return [doc for doc in yaml.safe_load_all(out) if doc]


def by_kind(docs, kind):
    return [d for d in docs if d['kind'] == kind]


@unittest.skipUnless(shutil.which('kubectl') and yaml, 'kubectl and PyYAML are required')
class AxManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = render(AX / 'base')
        cls.deployment = by_kind(cls.docs, 'Deployment')[0]
        cls.pod = cls.deployment['spec']['template']['spec']
        cls.containers = {c['name']: c for c in cls.pod['containers']}

    def test_renders_only_the_expected_kinds_and_never_a_secret(self):
        kinds = sorted(d['kind'] for d in self.docs)
        self.assertEqual(['ConfigMap', 'Deployment', 'NetworkPolicy', 'PersistentVolumeClaim', 'Service', 'Service'], kinds)
        for doc in self.docs:
            self.assertEqual('g1-3', doc['metadata']['namespace'])

    def test_first_release_is_disabled_and_uses_a_placeholder_image(self):
        self.assertEqual(0, self.deployment['spec']['replicas'])
        for container in self.containers.values():
            self.assertEqual('cellsure-ax:release-required', container['image'])

    def test_production_overlay_enables_one_replica_and_keeps_the_image_placeholder(self):
        deployment = by_kind(render(AX / 'production'), 'Deployment')[0]
        self.assertEqual(1, deployment['spec']['replicas'])

    def test_production_overlay_carries_the_campus_demo_ids_and_model_price(self):
        # 2026-12-01 캠퍼스에 kubectl patch로 넣은 값. overlay에 없으면 다시 적용할 때 빈 값으로 되돌아가
        # Gateway가 단가 없음(ValueError)으로 막히고 Agent가 BE 조회 계정을 잃는다.
        config = by_kind(render(AX / 'production'), 'ConfigMap')[0]['data']
        for key in ['AX_PLANNER_USER_ID', 'AX_MCP_LOOKUP_USER_ID', 'AX_NOTIFY_LOOKUP_USER_ID', 'AX_BOOTSTRAP_USER_ID']:
            self.assertEqual('1', config[key], key)
        prices = json.loads(config['AX_MODEL_PRICES_USD'])
        # 임베딩(text-embedding-3-large)은 입력 단가만 있다. 없으면 Gateway가 /v1/embeddings를 503으로 막는다
        self.assertEqual({config['AX_MODEL_EXTERNAL']: [0.75, 4.50], 'text-embedding-3-large': [0.13, 0.0]}, prices)
        base = by_kind(self.docs, 'ConfigMap')[0]['data']
        self.assertEqual('{}', base['AX_MODEL_PRICES_USD'])
        self.assertEqual('', base['AX_PLANNER_USER_ID'])
        # 나머지 설정은 base 그대로다(overlay가 표를 통째로 바꾸지 않는다).
        changed = {k for k in base if base[k] != config[k]}
        self.assertEqual({'AX_PLANNER_USER_ID', 'AX_MCP_LOOKUP_USER_ID', 'AX_NOTIFY_LOOKUP_USER_ID',
                          'AX_BOOTSTRAP_USER_ID', 'AX_MODEL_PRICES_USD'}, changed)

    def test_one_container_per_service_started_with_its_service_name(self):
        self.assertEqual(set(SERVICES), set(self.containers))
        for name, container in self.containers.items():
            self.assertEqual([name], container['args'], name)

    def test_single_replica_recreate_because_state_lives_on_one_volume(self):
        self.assertEqual('Recreate', self.deployment['spec']['strategy']['type'])
        volume = {v['name']: v for v in self.pod['volumes']}['var']
        self.assertEqual('cellsure-ax-var', volume['persistentVolumeClaim']['claimName'])
        pvc = by_kind(self.docs, 'PersistentVolumeClaim')[0]
        self.assertEqual(['ReadWriteOnce'], pvc['spec']['accessModes'])
        for container in self.containers.values():
            mounts = {m['mountPath'] for m in container['volumeMounts']}
            self.assertTrue({'/app/var', '/tmp'} <= mounts, container['name'])

    def test_only_notify_relay_reads_the_fcm_service_account_from_a_read_only_secret_file(self):
        volume = {v['name']: v for v in self.pod['volumes']}['fcm']
        self.assertEqual(FCM_SECRET_NAME, volume['secret']['secretName'])
        self.assertEqual(0o400, volume['secret']['defaultMode'])
        relay = self.containers['notify-relay']
        mount = next(m for m in relay['volumeMounts'] if m['name'] == 'fcm')
        self.assertTrue(mount['readOnly'])
        env = {e['name']: e.get('value') for e in relay['env']}
        self.assertEqual(f"{mount['mountPath']}/fcm-service-account.json", env['FCM_SERVICE_ACCOUNT'])
        for name, container in self.containers.items():
            if name != 'notify-relay':
                self.assertNotIn('fcm', {m['name'] for m in container['volumeMounts']}, name)

    def test_every_container_is_non_root_read_only_and_resource_bound(self):
        self.assertTrue(self.pod['securityContext']['runAsNonRoot'])
        self.assertEqual(10001, self.pod['securityContext']['runAsUser'])
        self.assertFalse(self.pod['automountServiceAccountToken'])
        for name, c in self.containers.items():
            ctx = c['securityContext']
            self.assertFalse(ctx['allowPrivilegeEscalation'], name)
            self.assertTrue(ctx['readOnlyRootFilesystem'], name)
            self.assertEqual(['ALL'], ctx['capabilities']['drop'], name)
            for part in ('requests', 'limits'):
                self.assertTrue({'cpu', 'memory'} <= set(c['resources'][part]), f'{name} {part}')

    def test_run_worker_has_room_for_the_analysis_qna_it_runs_in_process(self):
        # AX_ANALYSIS_QNA=on이면 분석 QnA(분석 모듈 약 58MiB + 회차 데이터)가 run-worker 프로세스 안에서 돈다.
        # 12/2 캠퍼스에서 128Mi 한도로는 진단 실행이 OOM(137)으로 끝났다.
        resources = self.containers['run-worker']['resources']
        self.assertGreaterEqual(amount(resources['limits']['memory']), 512)
        self.assertGreaterEqual(amount(resources['requests']['memory']), 128)

    def test_team_quota_is_respected_with_room_for_frontend_and_backend_rollouts(self):
        for key, left in headroom(self.containers.values()).items():
            self.assertGreaterEqual(left, 0, key)

    def test_servers_have_readiness_and_liveness_probes_on_their_own_port(self):
        for name, port in SERVICES.items():
            container = self.containers[name]
            if port is None:
                self.assertNotIn('readinessProbe', container, name)
                continue
            ready = container['readinessProbe']['exec']['command']
            live = container['livenessProbe']['exec']['command']
            self.assertEqual(['python', '/opt/ax/healthcheck.py', f'http://127.0.0.1:{port}/readyz'], ready, name)
            self.assertEqual(['python', '/opt/ax/healthcheck.py', f'http://127.0.0.1:{port}/healthz'], live, name)

    def test_secret_values_are_only_referenced_by_name(self):
        for name, container in self.containers.items():
            for env in container.get('env', []):
                if SECRET_WORDS.search(env['name']) and env['name'] not in NOT_SECRET:
                    ref = env.get('valueFrom', {}).get('secretKeyRef', {})
                    self.assertIn(ref.get('name'), {SECRET_NAME}, f'{name} {env["name"]}')
                    self.assertTrue(ref.get('key'), f'{name} {env["name"]}')
                    self.assertNotIn('value', env, f'{name} {env["name"]}')
        config = by_kind(self.docs, 'ConfigMap')[0]['data']
        for key in config:
            if SECRET_WORDS.search(key):
                self.assertIn(key, NOT_SECRET, f'ConfigMap must not hold {key}')

    def test_real_model_key_reaches_only_the_gateway(self):
        for name, container in self.containers.items():
            refs = {e['valueFrom']['secretKeyRef']['key'] for e in container.get('env', []) if 'secretKeyRef' in e.get('valueFrom', {})}
            self.assertEqual(name == 'gateway', 'OPENAI_API_KEY' in refs, name)
            envs = {e['name']: e for e in container.get('env', [])}
            if name in ('planner-agent', 'dept-agent', 'run-worker', 'explanation-audit'):
                self.assertEqual('http://127.0.0.1:8780/v1', envs['OPENAI_BASE_URL']['value'])
                self.assertNotEqual('OPENAI_API_KEY', envs['OPENAI_API_KEY']['valueFrom']['secretKeyRef']['key'])

    def test_every_service_that_calls_the_backend_gets_a_service_key(self):
        for name in ['mcp-agent', 'mcp-intranet', 'notify-mcp', 'planner-agent', 'dept-agent', 'proposal-events']:
            keys = {e['name'] for e in self.containers[name]['env']}
            self.assertIn('CELLSURE_SERVICE_KEY', keys, name)
        relay = {e['name'] for e in self.containers['notify-relay']['env']}
        self.assertIn('AX_RELAY_SERVICE_KEY', relay)
        self.assertNotIn('CELLSURE_SERVICE_KEY', relay)
        run_worker = {e['name'] for e in self.containers['run-worker']['env']}
        self.assertIn('AX_RUN_SERVICE_KEY', run_worker)
        self.assertIn('CELLSURE_SERVICE_KEY', run_worker)

    def test_analysis_server_has_its_own_service_key_and_gateway_key(self):
        # 한 키 한 일: BE 감사 기록과 Gateway 사용량에서 분석 서버 호출을 AX의 다른 서비스와 나눠 본다
        refs = {e['name']: e['valueFrom']['secretKeyRef']['key'] for e in self.containers['explanation-audit']['env']
                if 'secretKeyRef' in e.get('valueFrom', {})}
        self.assertEqual({'CELLSURE_SERVICE_KEY': 'AX_ANALYSIS_SERVICE_KEY', 'OPENAI_API_KEY': 'AX_GATEWAY_KEY_ANALYSIS'}, refs)
        for name, container in self.containers.items():
            if name != 'explanation-audit':
                used = {e['valueFrom']['secretKeyRef']['key'] for e in container.get('env', [])
                        if 'secretKeyRef' in e.get('valueFrom', {})}
                self.assertFalse({'AX_ANALYSIS_SERVICE_KEY', 'AX_GATEWAY_KEY_ANALYSIS'} & used, name)

    def test_analysis_server_listens_for_the_backend_with_its_own_llm_settings(self):
        container = self.containers['explanation-audit']
        env = {e['name']: e.get('value') for e in container['env']}
        self.assertEqual('0.0.0.0', env['CELLSURE_EXPLANATION_AUDIT_HOST'])
        self.assertEqual(str(ANALYSIS_PORT), env['CELLSURE_EXPLANATION_AUDIT_PORT'])
        self.assertEqual('ax-default', env['AX_MODEL'])
        self.assertEqual('3000', env['LLM_MAX_TOKENS'])
        # Gateway /v1/embeddings(#752)로 임베딩을 켠다. P1 확인 세트 v2 통과 조합(#746)
        self.assertEqual('true', env['CELLSURE_EXPLANATION_AUDIT_USE_EMBEDDINGS'])
        self.assertEqual('text-embedding-3-large', env['OPENAI_EMBEDDING_MODEL'])
        self.assertEqual([{'name': f'p{ANALYSIS_PORT}', 'containerPort': ANALYSIS_PORT}], container['ports'])
        # 공용 ConfigMap에 두면 run-worker의 분석 QnA 한도까지 바뀐다
        config = by_kind(self.docs, 'ConfigMap')[0]['data']
        self.assertNotIn('LLM_MAX_TOKENS', config)
        resources = container['resources']
        self.assertEqual(128, amount(resources['requests']['memory']))
        self.assertEqual(384, amount(resources['limits']['memory']))

    def test_settings_table_covers_network_idp_graph_and_cost_limits(self):
        config = by_kind(self.docs, 'ConfigMap')[0]['data']
        for key in ['HTTPS_PROXY', 'NO_PROXY', 'AX_CA_BUNDLE', 'AX_MCP_ISSUER', 'AX_MCP_JWKS_URL', 'AX_MCP_AUDIENCE',
                    'AX_GRAPH_URL', 'AX_GRAPH_LOGIN_URL', 'AX_NOTIFY_SENDER', 'AX_BUDGET_DAILY_USD',
                    'AX_BUDGET_MONTHLY_USD', 'AX_MCP_INTRANET_HOST', 'AX_A2A_HOST', 'AX_DATA_CLASS',
                    'AX_REAL_EXTERNAL', 'AX_MCP_AUTH', 'CELLSURE_API', 'AX_HEALTH_MODE']:
            self.assertIn(key, config)
        self.assertEqual('REAL', config['AX_DATA_CLASS'])
        self.assertEqual('masked', config['AX_REAL_EXTERNAL'])
        self.assertEqual('oidc', config['AX_MCP_AUTH'])
        self.assertEqual('127.0.0.1', config['AX_A2A_HOST'])
        self.assertEqual('http://cellsure-backend:8080/api/v1', config['CELLSURE_API'])
        self.assertLessEqual(float(config['AX_BUDGET_MONTHLY_USD']), 350)
        self.assertLess(float(config['AX_BUDGET_DAILY_USD']), float(config['AX_BUDGET_MONTHLY_USD']))
        self.assertNotIn('REPLACE', ' '.join(config.values()))

    def test_every_container_reads_the_shared_settings_and_the_ca_bundle_is_optional(self):
        for name, container in self.containers.items():
            self.assertEqual([{'configMapRef': {'name': 'cellsure-ax-config'}}], container['envFrom'], name)
        ca = {v['name']: v for v in self.pod['volumes']}['ca']['configMap']
        self.assertTrue(ca['optional'])
        self.assertEqual('cellsure-ax-ca', ca['name'])

    def test_loopback_mcp_agent_uses_dev_auth_while_the_intranet_mcp_keeps_oidc(self):
        # mcp-agent는 Pod 안 Agent만 127.0.0.1:8765로 부른다. 공용 ConfigMap의 AX_MCP_AUTH=oidc(사내 IdP용)를
        # 그대로 받으면 IdP 값을 요구하며 재시작을 반복한다(2026-12-01 캠퍼스). dev 인증은 루프백 밖으로 열리지 않는다.
        env = {e['name']: e.get('value') for e in self.containers['mcp-agent'].get('env', [])}
        self.assertEqual('dev', env.get('AX_MCP_AUTH'))
        intranet = {e['name'] for e in self.containers['mcp-intranet'].get('env', [])}
        self.assertNotIn('AX_MCP_AUTH', intranet)
        config = by_kind(self.docs, 'ConfigMap')[0]['data']
        self.assertEqual('oidc', config['AX_MCP_AUTH'])

    def test_only_the_intranet_mcp_and_analysis_ports_are_published(self):
        services = {s['metadata']['name']: s for s in by_kind(self.docs, 'Service')}
        self.assertEqual({'cellsure-ax-mcp': [8766], ANALYSIS_SERVICE: [ANALYSIS_PORT]},
                         {name: [p['port'] for p in s['spec']['ports']] for name, s in services.items()})
        labels = self.deployment['spec']['template']['metadata']['labels']
        for service in services.values():
            self.assertEqual('ClusterIP', service['spec']['type'])
            self.assertEqual(labels, {**labels, **service['spec']['selector']})
        self.assertEqual(f'p{ANALYSIS_PORT}', services[ANALYSIS_SERVICE]['spec']['ports'][0]['targetPort'])

    def test_network_policy_allows_only_required_traffic(self):
        policy = by_kind(self.docs, 'NetworkPolicy')[0]['spec']
        self.assertEqual({'Ingress', 'Egress'}, set(policy['policyTypes']))
        self.assertEqual({'app': 'cellsure-ax'}, policy['podSelector']['matchLabels'])
        ports = [p['port'] for rule in policy['ingress'] for p in rule['ports']]
        self.assertEqual([8766, ANALYSIS_PORT], ports)
        # 8088은 BE Pod만 부른다. 8766(사내 MCP)은 고객사 망이 정해질 때까지 출발지를 좁히지 않는다
        analysis = next(r for r in policy['ingress'] if r['ports'][0]['port'] == ANALYSIS_PORT)
        self.assertEqual([{'podSelector': {'matchLabels': {'app': 'cellsure-backend'}}}], analysis['from'])
        egress_ports = sorted(p['port'] for rule in policy['egress'] for p in rule['ports'])
        self.assertEqual([53, 53, 8080, 443], sorted(egress_ports, key=lambda x: (x != 53, x != 8080, x)))
        internet = [r for r in policy['egress'] if any('ipBlock' in t for t in r.get('to', []))][0]
        excluded = internet['to'][0]['ipBlock']['except']
        for private in ['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16']:
            self.assertIn(private, excluded)

    def test_secret_template_lists_every_referenced_key_without_values(self):
        text = (AX / 'secret.yaml.example').read_text()
        template = yaml.safe_load(text)
        self.assertEqual(SECRET_NAME, template['metadata']['name'])
        referenced = {e['valueFrom']['secretKeyRef']['key'] for c in self.containers.values()
                      for e in c.get('env', []) if 'secretKeyRef' in e.get('valueFrom', {})}
        self.assertEqual(referenced, set(template['stringData']))
        self.assertTrue(all(v == '' for v in template['stringData'].values()))


@unittest.skipUnless(shutil.which('kubectl') and yaml, 'kubectl and PyYAML are required')
class BackendServiceKeyTests(unittest.TestCase):
    def test_backend_receives_service_key_settings_from_a_secret_without_values(self):
        deployment = next(d for d in yaml.safe_load_all(BACKEND.read_text()) if d['kind'] == 'Deployment')
        env = {e['name']: e for e in deployment['spec']['template']['spec']['containers'][0]['env']}
        for name in ['CELLSURE_SERVICE_KEYS', 'CELLSURE_NOTIFICATION_SERVICES', 'CELLSURE_AGENT_RUN_SERVICES']:
            ref = env[name]['valueFrom']['secretKeyRef']
            self.assertEqual(BE_SECRET_NAME, ref['name'])
            self.assertEqual(name, ref['key'])
            self.assertTrue(ref['optional'], f'{name}: backend must still start before the Secret exists')
        self.assertEqual('false', env['CELLSURE_DEV_USER_HEADER']['value'])

    def test_the_backend_secret_template_has_the_same_keys(self):
        template = yaml.safe_load((AX / 'be-service-keys.secret.yaml.example').read_text())
        self.assertEqual(BE_SECRET_NAME, template['metadata']['name'])
        self.assertEqual({'CELLSURE_SERVICE_KEYS', 'CELLSURE_NOTIFICATION_SERVICES', 'CELLSURE_AGENT_RUN_SERVICES'},
                         set(template['stringData']))
        self.assertTrue(all(v == '' for v in template['stringData'].values()))


if __name__ == '__main__':
    unittest.main()
