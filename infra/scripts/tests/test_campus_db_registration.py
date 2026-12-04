import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import campus_db_registration as registration

KEYS = {slot: f'SYN{index}' for index, slot in enumerate(registration.SLOTS, 1)}


def kubernetes_expand(value, defined=()):
    """What the container sees for an env `value`: `$$` becomes `$`, `$(NAME)` of a defined variable is replaced."""
    out, index = [], 0
    while index < len(value):
        if value.startswith('$$', index):
            out.append('$')
            index += 2
        elif value.startswith('$(', index) and ')' in value[index:]:
            end = value.index(')', index)
            name = value[index + 2:end]
            out.append(f'<{name}>' if name in defined else value[index:end + 1])
            index = end + 1
        else:
            out.append(value[index])
            index += 1
    return ''.join(out)


def write(directory, name, text):
    path = Path(directory) / name
    path.write_text(text, encoding='utf-8')
    return path


def keys_text(keys=KEYS):
    return ''.join(f'\\set org_{slot} {value}\n' for slot, value in keys.items())


class LoadInputsTest(unittest.TestCase):
    def test_reads_five_keys_and_optional_names(self):
        with tempfile.TemporaryDirectory() as directory:
            write(directory, registration.KEYS_FILE, keys_text())
            keys, names = registration.load_inputs(Path(directory))
            self.assertEqual(keys, KEYS)
            self.assertEqual(names, {})
            write(directory, registration.NAMES_FILE, "\\set org_a_name '합성 영업'\n\\set org_c_name '합성 생산'\n")
            self.assertEqual(registration.load_inputs(Path(directory))[1], {'a': '합성 영업', 'c': '합성 생산'})

    def test_rejects_missing_duplicate_placeholder_or_malformed_keys_without_echoing_values(self):
        cases = {
            'missing': keys_text({slot: KEYS[slot] for slot in 'abcd'}),
            'duplicate value': keys_text({**KEYS, 'e': KEYS['a']}),
            'placeholder': keys_text({**KEYS, 'b': 'ORG-B'}),
            'quoted': keys_text({**KEYS, 'c': "'SYN3'"}),
            'extra line': keys_text() + 'SELECT 1;\n',
        }
        for label, text in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as directory:
                write(directory, registration.KEYS_FILE, text)
                with self.assertRaises(ValueError) as raised:
                    registration.load_inputs(Path(directory))
                self.assertNotIn('SYN', str(raised.exception))

    def test_rejects_empty_or_unquoted_names(self):
        for text in ("\\set org_a_name '  '\n", '\\set org_a_name 합성\n'):
            with self.subTest(text), tempfile.TemporaryDirectory() as directory:
                write(directory, registration.KEYS_FILE, keys_text())
                write(directory, registration.NAMES_FILE, text)
                with self.assertRaises(ValueError):
                    registration.load_inputs(Path(directory))


class ManifestTest(unittest.TestCase):
    def test_check_job_is_read_only_and_reads_credentials_from_secrets(self):
        job = registration.job_manifest('g1-3', 'cellsure-db-reg-check-1-1', 'check', KEYS)
        pod = job['spec']['template']['spec']
        self.assertNotIn('initContainers', pod)
        self.assertNotIn('serviceAccountName', pod)
        [check] = pod['containers']
        script = check['command'][-1]
        self.assertIn('default_transaction_read_only=on', script)
        self.assertIn('BEGIN READ ONLY;', script)
        refs = {item['name']: item['valueFrom']['secretKeyRef']['name'] for item in check['env'] if 'valueFrom' in item}
        self.assertEqual(set(refs.values()), {'rds-credentials', 'cellsure-google-oauth'})
        self.assertFalse(pod['automountServiceAccountToken'])
        self.assertGreater(job['spec']['ttlSecondsAfterFinished'], 0)
        subprocess.run(['sh', '-n', '-c', script], check=True)

    def test_apply_job_backs_up_and_verifies_before_running_the_seed(self):
        job = registration.job_manifest('g1-3', 'cellsure-db-reg-apply-1-1', 'apply', KEYS,
                                        registration.ApplyInputs({'a': '합성'}, '1-1', 'SELECT 1;', ('{}', '{}', '{}')))
        pod = job['spec']['template']['spec']
        self.assertEqual([item['name'] for item in pod['initContainers']], ['dump', 'upload'])
        self.assertEqual([item['name'] for item in pod['containers']], ['apply'])
        self.assertEqual(pod['serviceAccountName'], 's3-access')
        dump, upload = (item['command'][-1] for item in pod['initContainers'])
        self.assertIn('pg_restore --list', dump)
        self.assertIn('--sse AES256', upload)
        self.assertIn('head-object', upload)
        apply = pod['containers'][0]
        env = {item['name']: item.get('value') for item in apply['env']}
        self.assertEqual(env['SEED_SQL'], 'SELECT 1;')
        self.assertEqual(env['ORG_A_NAME'], '합성')
        self.assertEqual(env['ORG_B_NAME'], '')
        for item in (*pod['initContainers'], apply):
            self.assertTrue(item['securityContext']['readOnlyRootFilesystem'])
            subprocess.run(['sh', '-n', '-c', item['command'][-1]], check=True)

    def test_apply_job_passes_seed_layouts_and_names_to_the_container_unchanged(self):
        seed = "DO $$ BEGIN RAISE NOTICE '$(PGUSER) $1'; END $$;"
        layouts = ('{"a": "$$"}', '{"b": "$(HOME)"}', '{}')
        job = registration.job_manifest('g1-3', 'cellsure-db-reg-apply-1-1', 'apply', KEYS,
                                        registration.ApplyInputs({'a': '합성$(PGPASSWORD)$$'}, '1-1', seed, layouts))
        apply = job['spec']['template']['spec']['containers'][0]
        defined = {item['name'] for item in apply['env']}
        seen = {item['name']: kubernetes_expand(item['value'], defined) for item in apply['env'] if 'value' in item}
        self.assertEqual(seen['SEED_SQL'], seed)
        self.assertEqual((seen['LAYOUT_1'], seen['LAYOUT_2'], seen['LAYOUT_3']), layouts)
        self.assertEqual(seen['ORG_A_NAME'], '합성$(PGPASSWORD)$$')

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            registration.job_manifest('g1-3', 'x', 'drop', KEYS)


class DecisionTest(unittest.TestCase):
    def result(self, **values):
        return {**dict.fromkeys(registration.COUNTS, 0), 'planner': 1, **values}

    def test_allows_empty_placeholder_and_rerun_states(self):
        for state in ({}, {'orgs': 5, 'placeholders': 5}, {'orgs': 5, 'file_keys': 5}):
            with self.subTest(state):
                self.assertIsNone(registration.apply_blocker(self.result(**state)))

    def test_blocks_other_keys_and_missing_planner(self):
        self.assertIn('neither the file keys', registration.apply_blocker(self.result(orgs=5)))
        self.assertIn('first planner', registration.apply_blocker(self.result(planner=0)))

    def test_counts_parse_only_expected_rows(self):
        output = '\n'.join(f'{key}|{index}' for index, key in enumerate(registration.COUNTS))
        self.assertEqual(registration.counts(output)['targets'], 6)
        with self.assertRaisesRegex(RuntimeError, 'Raw Job logs omitted'):
            registration.counts('orgs|5\nERROR: secret detail')

    def test_backup_evidence_requires_matching_sizes(self):
        digest = 'a' * 64
        lines = registration.backup_evidence(f'dump|10|{digest}', 'backup|db-backups/campus-registration-1-1.dump|10')
        self.assertIn('10 bytes', lines[0])
        with self.assertRaises(RuntimeError):
            registration.backup_evidence(f'dump|10|{digest}', 'backup|db-backups/campus-registration-1-1.dump|9')


class RunJobTest(unittest.TestCase):
    def test_validates_before_create_and_maps_failure_marker_without_raw_logs(self):
        def fake(*args, stage, **options):
            if stage == 'Job':
                raise RuntimeError('timed out')
            if stage == 'Job status':
                return '1'
            if stage == 'Inspect failed Job':
                return 'noise\nupload_failed' if 'upload' in args else 'dump|1|' + 'a' * 64
            return ''

        job = registration.job_manifest('g1-3', 'cellsure-db-reg-apply-1-1', 'apply', KEYS,
                                        registration.ApplyInputs({}, '1-1', '', ('', '', '')))
        with patch.object(registration, 'checked', side_effect=fake) as command:
            with self.assertRaisesRegex(RuntimeError, 'nothing was applied'):
                registration.run_job('g1-3', job, ['dump', 'upload', 'apply'])
        calls = command.call_args_list
        self.assertIn('--dry-run=server', calls[0].args)
        self.assertEqual(json.loads(calls[1].kwargs['input'])['metadata']['name'], 'cellsure-db-reg-apply-1-1')
        self.assertFalse(any('delete' in call.args for call in calls))

    def test_main_refuses_apply_without_confirmation(self):
        env = {'GITHUB_REPOSITORY': registration.REPOSITORY, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
               'GITHUB_REF': 'refs/heads/main', 'REGISTRATION_MODE': 'apply', 'REGISTRATION_CONFIRM': 'yes'}
        with patch.dict(registration.os.environ, env, clear=True), patch.object(registration, 'checked') as command:
            self.assertEqual(registration.main(), 1)
        command.assert_not_called()


class ResetTest(unittest.TestCase):
    """reset: 2026 회차·업로드 데이터를 지우고 같은 트랜잭션에서 등록 SQL로 1~12월 미개시 회차를 다시 넣는다."""

    def test_reset_runs_inside_the_seed_transaction_right_after_begin(self):
        seed = '-- 머리말\nBEGIN;\nINSERT INTO x VALUES (1);\nDO $$\nBEGIN\n  NULL;\nEND $$;\nCOMMIT;\n'
        combined = registration.reset_seed(seed, 'TRUNCATE y;\n')
        self.assertEqual(combined.count('BEGIN;'), 1)
        self.assertLess(combined.index('BEGIN;'), combined.index('TRUNCATE y;'))
        self.assertLess(combined.index('TRUNCATE y;'), combined.index('INSERT INTO x'))

    def test_reset_refuses_a_seed_without_exactly_one_top_level_begin(self):
        for seed in ('INSERT INTO x VALUES (1);\n', 'BEGIN;\nCOMMIT;\nBEGIN;\nCOMMIT;\n'):
            with self.subTest(seed), self.assertRaises(ValueError):
                registration.reset_seed(seed, 'TRUNCATE y;\n')

    def test_reset_sql_has_no_own_transaction_or_cascade(self):
        reset = registration.RESET.read_text(encoding='utf-8')
        code = '\n'.join(line.split('--', 1)[0] for line in reset.splitlines()).upper()
        for word in ('BEGIN', 'COMMIT', 'ROLLBACK', 'CASCADE', 'DROP'):
            self.assertNotIn(word, code)
        registration.reset_seed(registration.SEED.read_text(encoding='utf-8'), reset)

    def test_reset_clears_every_table_except_the_kept_reference_tables(self):
        migrations = registration.ROOT / 'be/cellsure/src/main/resources/db/migration'
        tables = set()
        for path in migrations.glob('V*.sql'):
            tables |= set(re.findall(r'CREATE TABLE\s+(?:IF NOT EXISTS\s+)?(\w+)', path.read_text(encoding='utf-8'), re.I))
        reset = registration.RESET.read_text(encoding='utf-8')
        truncate = re.search(r'TRUNCATE\s+(.*?);', reset, re.S)[1]
        cleared = {name.strip() for name in truncate.split(',') if name.strip()}
        self.assertEqual(cleared | registration.RESET_KEEPS, tables)
        self.assertFalse(cleared & registration.RESET_KEEPS)

    def test_reset_job_backs_up_first_like_apply(self):
        job = registration.job_manifest('g1-3', 'cellsure-db-reg-reset-1-1', 'reset', KEYS,
                                        registration.ApplyInputs({}, '1-1', 'SELECT 1;', ('{}', '{}', '{}')))
        pod = job['spec']['template']['spec']
        self.assertEqual([item['name'] for item in pod['initContainers']], ['dump', 'upload'])
        self.assertEqual([item['name'] for item in pod['containers']], ['apply'])

    def test_main_refuses_reset_without_its_own_confirmation(self):
        for confirm in ('', registration.CONFIRMATION):
            env = {'GITHUB_REPOSITORY': registration.REPOSITORY, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                   'GITHUB_REF': 'refs/heads/main', 'REGISTRATION_MODE': 'reset', 'REGISTRATION_CONFIRM': confirm}
            with self.subTest(confirm), patch.dict(registration.os.environ, env, clear=True), \
                    patch.object(registration, 'checked') as command:
                self.assertEqual(registration.main(), 1)
            command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
