import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import campus_db_registration as registration
import campus_db_snapshot as snapshot

RUN = '123-1'
KEY = 'db-backups/campus-snapshot-demo-start-123-1.dump'


def pod_of(job):
    return job['spec']['template']['spec']


def by_name(items):
    return {item['name']: item for item in items}


def script(item):
    return item['command'][-1]


class KeyTest(unittest.TestCase):
    def test_snapshot_keys_carry_label_and_run_and_pair_the_ax_archive(self):
        self.assertEqual(snapshot.snapshot_key('demo-start', RUN), KEY)
        self.assertEqual(snapshot.ax_key(KEY), 'db-backups/campus-snapshot-demo-start-123-1.ax.tar')

    def test_rejects_labels_that_are_not_short_lowercase_words(self):
        for label in ('', 'Demo', 'demo start', 'a' * 33, '../x', '-x'):
            with self.subTest(label), self.assertRaises(ValueError):
                snapshot.snapshot_key(label, RUN)

    def test_restore_accepts_only_snapshot_dumps_that_have_an_ax_archive(self):
        snapshot.require_restore_key(KEY)
        for key in ('', 'db-backups/campus-registration-1-1.dump', 'db-backups/campus-snapshot-x-1-1.ax.tar',
                    's3://bucket/' + KEY, KEY + ' ', 'db-backups/../campus-snapshot-x-1-1.dump'):
            with self.subTest(key), self.assertRaises(ValueError):
                snapshot.require_restore_key(key)


class BackupJobTest(unittest.TestCase):
    def setUp(self):
        self.job = snapshot.backup_manifest('g1-3', 'cellsure-db-snap-backup-123-1', RUN, 'demo-start')
        self.pod = pod_of(self.job)

    def test_packs_the_database_and_ax_store_then_uploads_both(self):
        self.assertEqual([item['name'] for item in self.pod['initContainers']], ['pack'])
        self.assertEqual([item['name'] for item in self.pod['containers']], ['upload'])
        pack = script(self.pod['initContainers'][0])
        self.assertIn('default_transaction_read_only=on', pack)
        self.assertIn('pg_dump -Fc', pack)
        self.assertIn('pg_restore --list', pack)
        self.assertIn('ax.db', pack)
        upload = script(self.pod['containers'][0])
        self.assertIn('campus-snapshot-$SNAPSHOT_LABEL-$RUN_ID.dump', upload)
        self.assertIn('.ax.tar', upload)
        self.assertIn('--sse AES256', upload)
        env = {item['name']: item.get('value') for item in self.pod['containers'][0]['env']}
        self.assertEqual((env['SNAPSHOT_LABEL'], env['RUN_ID']), ('demo-start', RUN))

    def test_reads_the_ax_volume_read_only_as_the_ax_user(self):
        volumes = by_name(self.pod['volumes'])
        self.assertEqual(volumes['axvar']['persistentVolumeClaim']['claimName'], 'cellsure-ax-var')
        mount = by_name(self.pod['initContainers'][0]['volumeMounts'])['axvar']
        self.assertTrue(mount['readOnly'])
        security = self.pod['securityContext']
        self.assertEqual((security['runAsUser'], security['runAsGroup'], security['fsGroup']), (10001, 10001, 10001))
        self.assertEqual(self.pod['serviceAccountName'], 's3-access')
        self.assertEqual(self.job['spec']['backoffLimit'], 0)


class RestoreJobTest(unittest.TestCase):
    def setUp(self):
        self.pod = pod_of(snapshot.restore_manifest('g1-3', 'cellsure-db-snap-restore-123-1', RUN, KEY))
        self.init = by_name(self.pod['initContainers'])

    def test_backs_up_the_current_state_before_restoring_database_then_ax(self):
        self.assertEqual([item['name'] for item in self.pod['initContainers']],
                         ['pack', 'upload', 'download', 'restore-db'])
        self.assertEqual([item['name'] for item in self.pod['containers']], ['restore-ax'])
        env = {item['name']: item.get('value') for item in self.init['upload']['env']}
        self.assertEqual(env['SNAPSHOT_LABEL'], 'pre-restore')
        download = {item['name']: item.get('value') for item in self.init['download']['env']}
        self.assertEqual(download['SOURCE_KEY'], KEY)

    def test_database_restore_is_one_transaction_and_stops_on_the_first_error(self):
        restore = script(self.init['restore-db'])
        self.assertIn('pg_restore --list /work/target.dump', restore)
        for flag in ('--clean', '--if-exists', '--single-transaction', '--exit-on-error', '--no-owner', '--no-acl'):
            self.assertIn(flag, restore)
        self.assertIn('lock_timeout', restore)

    def test_restores_from_a_list_without_extensions_owned_by_rds(self):
        # 12/4 run 47180851487: `DROP EXTENSION vector` was refused because rdsadmin owns it, so the whole restore
        # rolled back. Extensions are managed by RDS, so they are left out of the restore list (and so not dropped).
        restore = script(self.init['restore-db'])
        self.assertIn('--use-list=/work/restore.list', restore)
        self.assertLess(restore.index('/work/restore.list'), restore.index('pg_restore --clean'))
        env = {item['name']: item.get('value') for item in self.init['restore-db']['env']}
        self.assertEqual(env['RESTORE_SKIP'], snapshot.RESTORE_SKIP)

    def test_the_restore_list_drops_only_extension_entries(self):
        listing = (';\n; Archive created at 2026-12-03\n'
                   '6; 2615 2200 SCHEMA - public g1_3\n'
                   '2; 3079 27625 EXTENSION - vector \n'
                   '5244; 0 0 COMMENT - EXTENSION vector \n'
                   '231; 1259 27950 TABLE public adjustment_items g1_3\n'
                   '5245; 0 0 COMMENT public TABLE adjustment_items g1_3\n'
                   '5100; 0 27950 TABLE DATA public adjustment_items g1_3\n')
        result = subprocess.run(['grep', '-vE', snapshot.RESTORE_SKIP], input=listing, text=True,
                                capture_output=True, check=True)
        self.assertNotIn('EXTENSION', result.stdout)
        for kept in ('SCHEMA - public', 'TABLE public adjustment_items', 'COMMENT public TABLE', 'TABLE DATA'):
            self.assertIn(kept, result.stdout)

    def test_stops_before_restoring_when_the_schema_changed_after_the_backup(self):
        restore = script(self.init['restore-db'])
        self.assertIn('flyway_schema_history', restore)
        self.assertLess(restore.index('schema_changed'), restore.index('pg_restore --clean'))
        self.assertIn('schema_changed', snapshot.FAILURES)
        self.assertIn('reset', snapshot.FAILURES['schema_changed'])

    def test_reads_the_latest_successful_flyway_version_from_the_dump(self):
        copy = ('SET x = 1;\n'
                'COPY public.flyway_schema_history (installed_rank, version, description, type, script, checksum, '
                'installed_by, installed_on, execution_time, success) FROM stdin;\n'
                '1\t1\tinit\tSQL\tV1__init.sql\t1\tu\t2026-11-01\t5\tt\n'
                '2\t\\N\t<< Flyway Baseline >>\tBASELINE\tx\t\\N\tu\t2026-11-01\t0\tt\n'
                '8\t7\tcycle\tSQL\tV7__cycle.sql\t3\tu\t2026-12-03\t9\tt\n'
                '9\t8\tbroken\tSQL\tV8__broken.sql\t4\tu\t2026-12-03\t9\tf\n'
                '\\.\n'
                'COPY public.other (a) FROM stdin;\n99\n\\.\n')
        result = subprocess.run(['awk', '-F', '\t', snapshot.FLYWAY_AWK], input=copy, text=True,
                                capture_output=True, check=True)
        self.assertEqual(result.stdout.strip(), '7')

    def test_ax_restore_replaces_only_the_ax_store_files(self):
        # The archive members are checked in restore-db, before the database is touched.
        self.assertIn('ax\\.db(-wal|-shm)?', script(self.init['restore-db']))
        restore = script(self.pod['containers'][0])
        self.assertIn('rm -f /axvar/ax.db /axvar/ax.db-wal /axvar/ax.db-shm', restore)
        for kept in ('audit', 'gateway', 'departments', 'pseudonym'):
            self.assertNotIn(kept, restore)
        mount = by_name(self.pod['containers'][0]['volumeMounts'])['axvar']
        self.assertFalse(mount.get('readOnly', False))


class PauseTest(unittest.TestCase):
    def fake(self, replicas, fail_stage=None):
        calls = []

        def run(*args, stage, **options):
            calls.append((stage, args))
            if stage == fail_stage:
                raise RuntimeError(stage)
            deployment = next((arg.split('/', 1)[1] for arg in args if arg.startswith('deploy/')), '')
            if stage == 'Read replicas':
                return str(replicas[deployment])
            if stage == 'Read selector':
                return json.dumps({'app.kubernetes.io/name': deployment})
            return ''
        return calls, run

    @staticmethod
    def replica_changes(calls):
        changes = []
        for stage, args in calls:
            if stage.startswith('Scale'):
                payload = json.loads(args[args.index('-p') + 1])
                changes.append((args[args.index('patch') + 1], payload['spec']['replicas']))
        return changes

    def test_scales_down_in_order_and_restores_the_recorded_replicas_even_when_the_work_fails(self):
        calls, run = self.fake({'cellsure-backend': 2, 'cellsure-ax': 1})
        with patch.object(snapshot, 'checked', side_effect=run):
            with self.assertRaisesRegex(RuntimeError, 'boom'):
                with snapshot.paused('g1-3', ['cellsure-backend', 'cellsure-ax']):
                    raise RuntimeError('boom')
        self.assertEqual(self.replica_changes(calls), [
            ('deploy/cellsure-backend', 0), ('deploy/cellsure-ax', 0),
            ('deploy/cellsure-backend', 2), ('deploy/cellsure-ax', 1),
        ])

    def test_changes_replicas_with_a_deployment_patch_not_the_scale_subresource(self):
        # The campus runner role may patch deployments (deploy_campus.py does) but scale was refused on 12/4.
        calls, run = self.fake({'cellsure-ax': 1})
        with patch.object(snapshot, 'checked', side_effect=run):
            with snapshot.paused('g1-3', ['cellsure-ax']):
                pass
        changes = [args for stage, args in calls if stage.startswith('Scale')]
        self.assertEqual(len(changes), 2)
        for args in changes:
            self.assertNotIn('scale', args)
            self.assertEqual(args[args.index('patch') + 2], '--type=merge')

    def test_a_failed_scale_down_reports_its_own_stage_and_leaves_replicas_as_they_were(self):
        calls, run = self.fake({'cellsure-ax': 1}, fail_stage='Scale down')
        entered = []
        with patch.object(snapshot, 'checked', side_effect=run):
            with self.assertRaisesRegex(RuntimeError, '^Scale down$'):
                with snapshot.paused('g1-3', ['cellsure-ax']):
                    entered.append(True)
        self.assertEqual(entered, [])
        self.assertEqual(self.replica_changes(calls)[-1], ('deploy/cellsure-ax', 1))

    def test_when_bringing_back_also_fails_the_message_keeps_the_first_failure(self):
        def run(*args, stage, **options):
            if stage in ('Wait pods', 'Scale up'):
                raise RuntimeError(f'{stage}: command failed.')
            if stage == 'Read replicas':
                return '1'
            if stage == 'Read selector':
                return json.dumps({'app': 'ax'})
            return 'pod/ax-1' if stage == 'List pods' else ''
        with patch.object(snapshot, 'checked', side_effect=run), patch.object(snapshot, 'POD_WAIT_ROUNDS', 1):
            with self.assertRaises(RuntimeError) as caught:
                with snapshot.paused('g1-3', ['cellsure-ax']):
                    pass
        self.assertIn('Could not bring back cellsure-ax', str(caught.exception))
        self.assertIn('still running', str(caught.exception))

    def test_refuses_to_continue_while_pods_are_still_running(self):
        calls, run = self.fake({'cellsure-ax': 1})

        def pods_stay(*args, stage, **options):
            return 'pod/cellsure-ax-1' if stage == 'List pods' else run(*args, stage=stage, **options)
        entered = []
        with patch.object(snapshot, 'checked', side_effect=pods_stay), patch.object(snapshot, 'POD_WAIT_ROUNDS', 2):
            with self.assertRaisesRegex(RuntimeError, 'still running'):
                with snapshot.paused('g1-3', ['cellsure-ax']):
                    entered.append(True)
        self.assertEqual(entered, [])
        self.assertIn(('deploy/cellsure-ax', 1), self.replica_changes(calls))


class RunTest(unittest.TestCase):
    def test_restore_pauses_backend_and_ax_around_the_job(self):
        order = []

        def job(namespace, manifest, containers, rounds):
            order.append(('job', manifest['metadata']['name'], tuple(containers)))
            return {'pack': 'dump|10|' + 'a' * 64 + '\nax|5|' + 'b' * 64,
                    'upload': 'backup|db-backups/campus-snapshot-pre-restore-123-1.dump|10\n'
                              'ax-backup|db-backups/campus-snapshot-pre-restore-123-1.ax.tar|5',
                    'download': 'source|10|5', 'restore-db': 'restored-db', 'restore-ax': 'restored-ax'}

        class Pause:
            def __init__(self, namespace, deployments):
                order.append(('pause', tuple(deployments)))

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                order.append(('resume',))
                return False

        with patch.object(snapshot, 'paused', Pause):
            summary = snapshot.run('restore', 'g1-3', RUN, '', KEY, job)
        self.assertEqual(order[0], ('pause', ('cellsure-backend', 'cellsure-ax')))
        self.assertEqual(order[1][0], 'job')
        self.assertEqual(order[2], ('resume',))
        self.assertIn(KEY, summary)
        self.assertIn('campus-snapshot-pre-restore-123-1.dump', summary)

    def test_backup_pauses_only_ax(self):
        seen = []

        class Pause:
            def __init__(self, namespace, deployments):
                seen.append(tuple(deployments))

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def job(namespace, manifest, containers, rounds):
            return {'pack': 'dump|10|' + 'a' * 64 + '\nax|5|' + 'b' * 64,
                    'upload': 'backup|db-backups/campus-snapshot-demo-start-123-1.dump|10\n'
                              'ax-backup|db-backups/campus-snapshot-demo-start-123-1.ax.tar|5'}

        with patch.object(snapshot, 'paused', Pause):
            summary = snapshot.run('backup', 'g1-3', RUN, 'demo-start', '', job)
        self.assertEqual(seen, [('cellsure-ax',)])
        self.assertIn(KEY, summary)

    def test_rejects_evidence_whose_sizes_do_not_match(self):
        with self.assertRaises(RuntimeError):
            snapshot.evidence('dump|10|' + 'a' * 64 + '\nax|5|' + 'b' * 64,
                              'backup|db-backups/campus-snapshot-x-1-1.dump|11\n'
                              'ax-backup|db-backups/campus-snapshot-x-1-1.ax.tar|5')


class MainTest(unittest.TestCase):
    def env(self, **extra):
        return {'GITHUB_REPOSITORY': registration.REPOSITORY, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                'GITHUB_REF': 'refs/heads/main', **extra}

    def test_main_refuses_snapshot_modes_without_their_own_confirmation(self):
        for mode, confirm in (('backup', ''), ('restore', snapshot.CONFIRMATIONS['backup']),
                              ('backup', registration.CONFIRMATION)):
            env = self.env(REGISTRATION_MODE=mode, REGISTRATION_CONFIRM=confirm,
                           SNAPSHOT_LABEL='demo-start', SNAPSHOT_KEY=KEY)
            with self.subTest(mode=mode, confirm=confirm), patch.dict(registration.os.environ, env, clear=True), \
                    patch.object(registration, 'checked') as command:
                self.assertEqual(registration.main(), 1)
            command.assert_not_called()

    def test_main_refuses_a_bad_label_or_key_before_any_command(self):
        for mode, label, key in (('backup', 'Demo Start', ''), ('restore', '', 'db-backups/campus-registration-1-1.dump')):
            env = self.env(REGISTRATION_MODE=mode, REGISTRATION_CONFIRM=snapshot.CONFIRMATIONS[mode],
                           SNAPSHOT_LABEL=label, SNAPSHOT_KEY=key)
            with self.subTest(mode), patch.dict(registration.os.environ, env, clear=True), \
                    patch.object(registration, 'checked') as command:
                self.assertEqual(registration.main(), 1)
            command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
