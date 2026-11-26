import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import campus_db_preflight as preflight


class CampusDatabasePreflightTest(unittest.TestCase):
    def test_manifest_uses_secret_references_and_read_only_sql(self):
        job = preflight.job_manifest('g1-3', 'cellsure-db-preflight-test')
        pod = job['spec']['template']['spec']
        container = pod['containers'][0]
        secret_refs = [item['valueFrom']['secretKeyRef'] for item in container['env'] if 'valueFrom' in item]
        self.assertEqual([ref['name'] for ref in secret_refs], ['rds-credentials'] * 3)
        self.assertIn('BEGIN READ ONLY;', container['command'][-1])
        self.assertFalse(pod['automountServiceAccountToken'])
        self.assertGreater(job['spec']['ttlSecondsAfterFinished'], 0)
        subprocess.run(['sh', '-n', '-c', container['command'][-1]], check=True)

    def test_report_allows_only_expected_database_metadata(self):
        report = preflight.evidence('postgresql|180003\nflyway|1|ok\nflyway|2|failed')
        self.assertIn('180003', report)
        self.assertIn('Flyway `2`: failed', report)
        with self.assertRaisesRegex(RuntimeError, 'Raw Job logs omitted'):
            preflight.evidence('postgresql|180003\ninvalid diagnostic')

    def test_exec_rbac_reports_denial_and_unavailable_without_printing_diagnostics(self):
        denied = subprocess.CompletedProcess([], 1, stdout='no\n', stderr='omitted')
        failure = subprocess.CompletedProcess([], 1, stdout='', stderr='omitted')
        with patch.object(preflight.subprocess, 'run', side_effect=[denied, failure]) as command:
            self.assertEqual(preflight.pod_exec_access('g1-3'),
                             '- Pod exec RBAC `get`: denied\n- Pod exec RBAC `create`: unavailable')
        self.assertEqual([call.args[0][-3] for call in command.call_args_list], ['get', 'create'])

    def test_job_is_validated_before_create_and_relies_on_ttl_when_wait_fails(self):
        def fake_command(*args, stage, **options):
            if stage == 'Read-only Job':
                raise RuntimeError('timed out')
            if stage == 'Inspect failed Job':
                return 'read_only_query_failed'
            return ''

        with patch.object(preflight, 'checked', side_effect=fake_command) as command:
            with self.assertRaisesRegex(RuntimeError, 'read-only SQL failed'):
                preflight.kubernetes_probe('g1-3', 'cellsure-db-preflight-test')
        calls = command.call_args_list[len(preflight.JOB_ACCESS):]
        self.assertIn('--dry-run=server', calls[0].args)
        job = json.loads(calls[1].kwargs['input'])
        self.assertEqual(job['metadata']['namespace'], 'g1-3')
        self.assertEqual(job['spec']['ttlSecondsAfterFinished'], 120)
        self.assertEqual(calls[-1].args[3:5], ('logs', 'job/cellsure-db-preflight-test'))
        self.assertFalse(any('delete' in call.args for call in command.call_args_list))

    def test_create_denied_leaves_existing_resources_untouched(self):
        def fake_command(*args, stage, **options):
            if stage == 'Create read-only Job':
                raise RuntimeError('create denied')
            return ''

        with patch.object(preflight, 'checked', side_effect=fake_command) as command:
            with self.assertRaisesRegex(RuntimeError, 'create denied'):
                preflight.kubernetes_probe('g1-3', 'cellsure-db-preflight-test')
        self.assertFalse(any('delete' in call.args[3:4] for call in command.call_args_list))
