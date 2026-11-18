"""The optional always-on watcher is disabled and restricted to namespace reads."""
from contextlib import redirect_stderr
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location('build_ops_watch', ROOT / 'infra/scripts/build_ops_watch.py')
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class WatchRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.resources = json.loads((ROOT / 'infra/k8s/ops/watch.yaml.example').read_text())['items']

    def test_rbac_never_grants_secret_log_exec_or_write_access(self):
        role = next(x for x in self.resources if x['kind'] == 'Role')
        for rule in role['rules']:
            self.assertLessEqual(set(rule['verbs']), {'get', 'list'})
            self.assertFalse(set(rule['resources']) & {'secrets', 'pods/log', 'pods/exec', '*'})
        self.assertTrue(all(x['metadata']['namespace'] == 'g1-3' for x in self.resources))
        self.assertFalse(any(x['kind'] in ['ClusterRole', 'ClusterRoleBinding', 'Service', 'Ingress']
                             for x in self.resources))

    def test_watcher_is_off_read_only_non_root_and_has_no_delivery_destination(self):
        deployment = next(x for x in self.resources if x['kind'] == 'Deployment')
        self.assertEqual(0, deployment['spec']['replicas'])
        pod = deployment['spec']['template']['spec']
        container = pod['containers'][0]
        self.assertTrue(container['securityContext']['readOnlyRootFilesystem'])
        self.assertTrue(pod['securityContext']['runAsNonRoot'])
        self.assertNotIn('--webhook-env', container['args'])
        self.assertNotIn('envFrom', container)
        self.assertEqual('cellsure-ops-watch', pod['serviceAccountName'])

    def test_build_context_only_contains_the_runtime_sources(self):
        contexts = []

        def build(command, **kwargs):
            self.assertEqual(['docker', 'build', '--platform', 'linux/amd64', '--tag',
                              'cellsure-ops-watch:synthetic'], command[:-1])
            self.assertTrue(kwargs['check'])
            context = Path(command[-1])
            contexts.append(context)
            self.assertEqual({'Dockerfile', 'deployment_check.py', 'ops_watch.py'},
                             {p.name for p in context.iterdir()})
            self.assertEqual((ROOT / 'infra/scripts/ops_watch.py').read_bytes(),
                             (context / 'ops_watch.py').read_bytes())

        with patch('sys.argv', ['build_ops_watch.py', '--tag', 'cellsure-ops-watch:synthetic']), \
                patch.object(builder.subprocess, 'run', side_effect=build) as run:
            builder.main()
        run.assert_called_once()
        self.assertFalse(contexts[0].exists())

    def test_build_refuses_registry_tag_and_cleans_context_after_failure(self):
        with patch.object(builder.subprocess, 'run') as run, self.assertRaises(ValueError):
            builder.build('example.test/ops-watch:synthetic')
        run.assert_not_called()

        contexts = []

        def failed_build(command, **_kwargs):
            contexts.append(Path(command[-1]))
            raise subprocess.CalledProcessError(1, command, stderr='SYNTHETIC_PRIVATE_VALUE')

        with patch('sys.argv', ['build_ops_watch.py', '--tag', 'cellsure-ops-watch:synthetic']), \
                patch.object(builder.subprocess, 'run', side_effect=failed_build), \
                redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            builder.main()
        self.assertEqual(2, error.exception.code)
        self.assertFalse(contexts[0].exists())
        self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
