import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import deploy_campus


SHA = 'a' * 40
DIGEST = 'sha256:' + 'b' * 64
CONFIG = {
    'githubRepo': ['SKALA4-YS/CELLSURE'],
    'branch': 'main',
    'awsAccountId': '123456789012',
    'roleArn': 'arn:aws:iam::123456789012:role/gha-g1-3',
    'region': 'ap-northeast-2',
    'eksCluster': 'skala-gj',
    'namespace': 'g1-3',
    'ecrRepository': 'teams/g1-3/app',
    'classroomCidr': ['192.0.2.0/24', '198.51.100.1/32'],
}
IMAGES = {service: f'example.invalid/app:{service}-{SHA}@{DIGEST}'
          for service in deploy_campus.SERVICES}
TEMPLATE = 'cellsure-backend:release-required cellsure-frontend:release-required CAMPUS_CIDR_REQUIRED'


def workload(service, image):
    return {'spec': {'template': {'spec': {'containers': [{'name': service, 'image': image}]}}}}


class CampusDeployTests(unittest.TestCase):
    def test_config_rejects_wrong_repository_and_open_ingress(self):
        for change in ({'githubRepo': ['another/repo']}, {'classroomCidr': ['0.0.0.0/0']}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                deploy_campus.load_config(json.dumps(CONFIG | change))

    def test_config_rejects_missing_branch(self):
        with self.assertRaises(ValueError):
            deploy_campus.load_config(json.dumps({k: v for k, v in CONFIG.items() if k != 'branch'}))

    def test_kustomize_render_pins_both_images_and_replaces_harbor_pull_secret(self):
        template = subprocess.check_output(
            ['kubectl', 'kustomize', deploy_campus.PRODUCTION], text=True,
        )
        rendered = deploy_campus.render_manifest(template, IMAGES, CONFIG['classroomCidr'])
        for service in deploy_campus.SERVICES:
            self.assertIn(f'image: {IMAGES[service]}', rendered)
        self.assertIn('ingressClassName: nginx', rendered)
        self.assertIn('192.0.2.0/24,198.51.100.1/32', rendered)
        self.assertNotIn('harbor-cred', rendered)
        self.assertNotIn('harbor.skala', rendered)
        self.assertIn('secretName: team-tls', rendered)
        self.assertIn('serviceAccountName: s3-access', rendered)

    def test_already_published_immutable_tag_is_reused(self):
        with patch.object(deploy_campus, 'image_digest', return_value=DIGEST), \
             patch.object(deploy_campus, 'run') as run:
            image = deploy_campus.publish_image(CONFIG, 'backend', SHA)
        self.assertTrue(image.endswith(f':backend-{SHA}@{DIGEST}'))
        run.assert_not_called()

    def test_missing_tag_is_pushed_under_a_service_specific_tag(self):
        with patch.object(deploy_campus, 'image_digest', side_effect=[None, DIGEST]), \
             patch.object(deploy_campus, 'run') as run:
            image = deploy_campus.publish_image(CONFIG, 'frontend', SHA)
        self.assertEqual('push', run.call_args_list[1].args[1])
        self.assertEqual(image.split('@')[0], run.call_args_list[1].args[2])

    def test_config_digest_does_not_change_with_app_image(self):
        self.assertEqual(
            deploy_campus.manifest_revision('template', CONFIG['classroomCidr']),
            deploy_campus.manifest_revision('template', list(CONFIG['classroomCidr'])),
        )
        self.assertNotEqual(
            deploy_campus.manifest_revision('template', CONFIG['classroomCidr']),
            deploy_campus.manifest_revision('template', ['192.0.2.0/25']),
        )

    def test_first_release_dry_runs_and_records_revision_after_smoke_test(self):
        calls = []
        active = {}

        def kubectl(*args, **kwargs):
            if args[1] == 'kustomize':
                return TEMPLATE
            command = args[3:]
            calls.append(command)
            if command[0] == 'get':
                return json.dumps(active.get(command[1], {}))
            if command == ('apply', '-f', '-'):
                for service, image in IMAGES.items():
                    active[deploy_campus.deployment_name(service)] = workload(service, image)
            return ''

        with patch.object(deploy_campus, 'run', side_effect=kubectl), \
             patch.object(deploy_campus, 'smoke_test', side_effect=lambda: calls.append(('smoke',))):
            deploy_campus.rollout(CONFIG, IMAGES, SHA)

        self.assertLess(calls.index(('apply', '--dry-run=server', '-f', '-')),
                        calls.index(('apply', '-f', '-')))
        self.assertEqual(('smoke',), calls[-2])
        self.assertEqual('annotate', calls[-1][0])

    def test_unchanged_manifest_rolls_out_backend_before_updating_frontend(self):
        annotations = {
            deploy_campus.CONFIG_REVISION: deploy_campus.manifest_revision(TEMPLATE, CONFIG['classroomCidr']),
            deploy_campus.INGRESS_ALLOWLIST: ','.join(CONFIG['classroomCidr']),
        }
        ingress = {'metadata': {'annotations': annotations}, 'spec': {'ingressClassName': 'nginx'}}

        def kubectl(*args, **kwargs):
            if args[1] == 'kustomize':
                return TEMPLATE
            if args[3] == 'get':
                if args[4] == deploy_campus.INGRESS:
                    return json.dumps(ingress)
                service = args[4].removeprefix('deployment/cellsure-')
                return json.dumps(workload(service, IMAGES[service]))
            return ''

        with patch.object(deploy_campus, 'run', side_effect=kubectl) as run, \
             patch.object(deploy_campus, 'smoke_test'):
            deploy_campus.rollout(CONFIG, IMAGES, SHA)
        writes = [call.args[3:6] for call in run.call_args_list if call.args[1] == '-n'
                  and call.args[3] != 'get']
        self.assertEqual([
            ('set', 'image', 'deployment/cellsure-backend'),
            ('rollout', 'status', 'deployment/cellsure-backend'),
            ('set', 'image', 'deployment/cellsure-frontend'),
            ('rollout', 'status', 'deployment/cellsure-frontend'),
        ], writes)

    def test_older_sha_is_rejected_before_rollout(self):
        previous = 'c' * 40
        cluster = {'backend': workload('backend', f'example.invalid/app:backend-{previous}@{DIGEST}')}
        with patch.dict(deploy_campus.os.environ, {'GH_TOKEN': 'fake'}), \
             patch.object(deploy_campus, 'urlopen') as open_url:
            open_url.return_value.__enter__.return_value.read.return_value = b'{"status":"behind"}'
            with self.assertRaisesRegex(RuntimeError, 'newer or diverging'):
                deploy_campus.require_forward_release(cluster, IMAGES, SHA)

    def test_deploy_rejects_wrong_aws_account_before_ecr_or_eks(self):
        env = {'GITHUB_EVENT_NAME': 'push', 'GITHUB_REPOSITORY': deploy_campus.REPOSITORY,
               'GITHUB_REF': 'refs/heads/main'}
        with patch.dict(deploy_campus.os.environ, env, clear=True), \
             patch.object(deploy_campus, 'run', side_effect=[SHA, '999999999999\n']) as run, \
             patch.object(deploy_campus, 'active_docker_host', side_effect=AssertionError('Docker was reached')):
            with self.assertRaisesRegex(RuntimeError, 'AWS caller account does not match'):
                deploy_campus.deploy(CONFIG, SHA)
        self.assertEqual([
            ('git', 'rev-parse', 'HEAD'),
            ('aws', 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text',
             '--region', CONFIG['region']),
        ], [call.args for call in run.call_args_list])

    def test_deploy_keeps_docker_desktop_socket_when_isolating_registry_login(self):
        socket = 'unix:///test-user/.docker/run/docker.sock'
        with tempfile.TemporaryDirectory() as temporary:
            env = {
                'GITHUB_EVENT_NAME': 'push', 'GITHUB_REPOSITORY': deploy_campus.REPOSITORY,
                'GITHUB_REF': 'refs/heads/main', 'GITHUB_STEP_SUMMARY': str(Path(temporary) / 'summary'),
                'DOCKER_CONFIG': '/test-user/.docker', 'DOCKER_CONTEXT': 'desktop-linux',
            }

            def command(*args, **kwargs):
                if args[:2] == ('git', 'rev-parse'):
                    return SHA + '\n'
                if args[:3] == ('aws', 'sts', 'get-caller-identity'):
                    return CONFIG['awsAccountId'] + '\n'
                if args == ('docker', 'context', 'show'):
                    return 'desktop-linux\n'
                if args[:3] == ('docker', 'context', 'inspect'):
                    self.assertEqual(args[3], 'desktop-linux')
                    return socket + '\n'
                if args[:3] == ('aws', 'ecr', 'get-login-password'):
                    return 'test-password'
                return ''

            def publish(config, service, sha):
                self.assertNotIn('DOCKER_CONTEXT', deploy_campus.os.environ)
                directory = Path(deploy_campus.os.environ['DOCKER_CONFIG'])
                self.assertNotEqual(str(directory), env['DOCKER_CONFIG'])
                self.assertEqual(deploy_campus.os.environ['DOCKER_HOST'], socket)
                settings = json.loads((directory / 'config.json').read_text())
                auth = settings['auths'][deploy_campus.registry(config)]['auth']
                self.assertEqual(base64.b64decode(auth), b'AWS:test-password')
                return IMAGES[service]

            with patch.dict(deploy_campus.os.environ, env, clear=True), \
                 patch.object(deploy_campus, 'run', side_effect=command) as run, \
                 patch.object(deploy_campus, 'publish_image', side_effect=publish) as publish_mock, \
                 patch.object(deploy_campus, 'rollout'):
                deploy_campus.deploy(CONFIG, SHA)
                self.assertFalse(Path(deploy_campus.os.environ['DOCKER_CONFIG']).exists())
            self.assertEqual(publish_mock.call_count, 2)
            self.assertNotIn(('docker', 'login'), [call.args[:2] for call in run.call_args_list])

    def test_ax_publish_requires_a_manual_main_run_before_any_aws_call(self):
        cases = [
            {'GITHUB_EVENT_NAME': 'push', 'GITHUB_REF': 'refs/heads/main'},
            {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REF': 'refs/heads/feature'},
        ]
        for case in cases:
            env = case | {'GITHUB_REPOSITORY': deploy_campus.REPOSITORY}
            with self.subTest(case=case), patch.dict(deploy_campus.os.environ, env, clear=True), \
                 patch.object(deploy_campus, 'run', side_effect=AssertionError('command was run')):
                with self.assertRaisesRegex(ValueError, 'manual run on main'):
                    deploy_campus.publish_ax(CONFIG, SHA)

    def test_ax_publish_pushes_only_the_ax_image_and_never_touches_eks(self):
        with tempfile.TemporaryDirectory() as temporary:
            summary = Path(temporary) / 'summary'
            env = {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REPOSITORY': deploy_campus.REPOSITORY,
                   'GITHUB_REF': 'refs/heads/main', 'GITHUB_STEP_SUMMARY': str(summary)}

            def command(*args, **kwargs):
                if args[:2] == ('git', 'rev-parse'):
                    return SHA + '\n'
                if args[:3] == ('aws', 'sts', 'get-caller-identity'):
                    return CONFIG['awsAccountId'] + '\n'
                if args[:3] == ('aws', 'ecr', 'get-login-password'):
                    return 'test-password'
                self.assertNotIn(args[0], ('kubectl',), args)
                self.assertNotEqual(args[:2], ('aws', 'eks'), args)
                return ''

            image = f'{deploy_campus.registry(CONFIG)}/{CONFIG["ecrRepository"]}:ax-{SHA}@{DIGEST}'
            with patch.dict(deploy_campus.os.environ, env, clear=True), \
                 patch.object(deploy_campus, 'run', side_effect=command), \
                 patch.object(deploy_campus, 'active_docker_host', return_value='unix:///docker.sock'), \
                 patch.object(deploy_campus, 'publish_image', return_value=image) as publish, \
                 patch.object(deploy_campus, 'rollout', side_effect=AssertionError('rollout')), \
                 contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(image, deploy_campus.publish_ax(CONFIG, SHA))
            publish.assert_called_once_with(CONFIG, 'ax', SHA)
            text = summary.read_text()
            self.assertIn(f':ax-{SHA}@{DIGEST}', text)
            self.assertNotIn(CONFIG['awsAccountId'], text)
            # 실행 요약을 못 보는 곳에서도 digest를 확인할 수 있게 로그에 남긴다(계정 ID 제외).
            self.assertIn(f':ax-{SHA}@{DIGEST}', log.getvalue())
            self.assertNotIn(CONFIG['awsAccountId'], log.getvalue())




class AnalysisPublishTests(unittest.TestCase):
    """연간 인사이트 분석 이미지도 AX와 같이 main 수동 실행에서 게시만 하고 쿠버네티스는 건드리지 않는다."""

    def test_analysis_publish_requires_a_manual_main_run_before_any_aws_call(self):
        env = {'GITHUB_EVENT_NAME': 'push', 'GITHUB_REF': 'refs/heads/main', 'GITHUB_REPOSITORY': deploy_campus.REPOSITORY}
        with patch.dict(deploy_campus.os.environ, env, clear=True), \
             patch.object(deploy_campus, 'run', side_effect=AssertionError('command was run')):
            with self.assertRaisesRegex(ValueError, 'manual run on main'):
                deploy_campus.publish_analysis(CONFIG, SHA)

    def test_analysis_publish_pushes_only_the_analysis_image_and_never_touches_eks(self):
        with tempfile.TemporaryDirectory() as temporary:
            summary = Path(temporary) / 'summary'
            env = {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REPOSITORY': deploy_campus.REPOSITORY,
                   'GITHUB_REF': 'refs/heads/main', 'GITHUB_STEP_SUMMARY': str(summary)}

            def command(*args, **kwargs):
                if args[:2] == ('git', 'rev-parse'):
                    return SHA + '\n'
                if args[:3] == ('aws', 'sts', 'get-caller-identity'):
                    return CONFIG['awsAccountId'] + '\n'
                if args[:3] == ('aws', 'ecr', 'get-login-password'):
                    return 'test-password'
                self.assertNotIn(args[0], ('kubectl',), args)
                self.assertNotEqual(args[:2], ('aws', 'eks'), args)
                return ''

            image = f'{deploy_campus.registry(CONFIG)}/{CONFIG["ecrRepository"]}:analysis-{SHA}@{DIGEST}'
            with patch.dict(deploy_campus.os.environ, env, clear=True), \
                 patch.object(deploy_campus, 'run', side_effect=command), \
                 patch.object(deploy_campus, 'active_docker_host', return_value='unix:///docker.sock'), \
                 patch.object(deploy_campus, 'publish_image', return_value=image) as publish, \
                 patch.object(deploy_campus, 'rollout', side_effect=AssertionError('rollout')), \
                 contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(image, deploy_campus.publish_analysis(CONFIG, SHA))
            publish.assert_called_once_with(CONFIG, 'analysis', SHA)
            self.assertIn(f':analysis-{SHA}@{DIGEST}', summary.read_text())
            self.assertIn('infra/k8s/product/annual-insights', summary.read_text())
            self.assertNotIn(CONFIG['awsAccountId'], summary.read_text() + log.getvalue())


if __name__ == '__main__':
    unittest.main()
