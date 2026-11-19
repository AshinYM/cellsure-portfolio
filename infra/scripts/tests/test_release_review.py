"""Only successful main publications may become review-only deployment candidates."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    'release_review', Path(__file__).resolve().parents[1] / 'release_review.py')
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)
SHA = 'a' * 40
DIGEST = 'sha256:' + 'b' * 64


class ReleaseReviewTests(unittest.TestCase):
    def run_data(self):
        return {'id': 123, 'run_attempt': 1, 'head_sha': SHA, 'head_branch': 'main',
                'event': 'push', 'status': 'completed', 'conclusion': 'success',
                'repository': {'full_name': 'SKALA4-YS/CELLSURE'}}

    def jobs(self):
        return {'jobs': [{'conclusion': 'success', 'steps': [{
            'name': 'Publish reviewed main image to Harbor', 'conclusion': 'success'}]}]}

    def image_records(self):
        return {s: {'service': s, 'source_sha': SHA,
                    'run_url': 'https://github.com/SKALA4-YS/CELLSURE/actions/runs/123',
                    'reference': 'harbor.skala-gj.com/g1-3/' + s + '@' + DIGEST,
                    'registry_verified': True} for s in ['frontend', 'backend']}

    def test_pr_skipped_publication_and_other_repositories_are_rejected(self):
        for changes in [{'event': 'pull_request'}, {'head_branch': 'feature'},
                        {'conclusion': 'failure'}, {'status': 'in_progress'},
                        {'repository': {'full_name': 'outside/fork'}}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                release.publication('backend', {**self.run_data(), **changes}, self.jobs(),
                                    'Published: harbor.skala-gj.com/g1-3/backend@' + DIGEST)
        jobs = self.jobs()
        jobs['jobs'][0]['steps'][0]['conclusion'] = 'skipped'
        with self.assertRaises(ValueError):
            release.publication('backend', self.run_data(), jobs, '')

    def test_only_the_requested_service_digest_is_used_and_no_raw_logs_saved(self):
        logs = ('SYNTHETIC_PRIVATE_VALUE\nPublished: harbor.skala-gj.com/g1-3/backend@' +
                DIGEST + '\nPublished: harbor.skala-gj.com/g1-3/frontend@sha256:' + 'c' * 64)
        record = release.publication('backend', self.run_data(), self.jobs(), logs)
        self.assertEqual(SHA, record['source_sha'])
        self.assertTrue(record['reference'].endswith(DIGEST))
        self.assertNotIn('SYNTHETIC_PRIVATE_VALUE', str(record))

    def test_ambiguous_publications_are_not_selected_arbitrarily(self):
        logs = '\n'.join('Published: harbor.skala-gj.com/g1-3/backend@sha256:' + c * 64
                         for c in ['b', 'c'])
        with self.assertRaises(ValueError):
            release.publication('backend', self.run_data(), self.jobs(), logs)

    def test_review_is_disabled_digest_pinned_and_does_not_overwrite(self):
        images = self.image_records()
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'review'
            result = release.create_review(out, images, SHA)
            self.assertEqual('REVIEW_ONLY', result['status'])
            self.assertTrue(all(x['count'] == 0 for x in result['kustomization']['replicas']))
            for name in ['frontend', 'backend']:
                self.assertIn(images[name]['reference'], (out / (name + '.yaml')).read_text())
            self.assertNotIn('REPLACE_WITH', (out / 'backend.yaml').read_text())
            self.assertTrue((out / 'PR_BODY.md').is_file())
            with self.assertRaises(FileExistsError):
                release.create_review(out, images, SHA)

    def test_source_mismatch_stops_before_inspecting_registry(self):
        logs = 'Published: harbor.skala-gj.com/g1-3/backend@' + DIGEST
        with patch.object(release, 'read_tool', side_effect=[
            json.dumps(self.run_data()), json.dumps(self.jobs()), logs,
        ]) as read, patch.object(release.subprocess, 'run',
                                 return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(ValueError, 'build inputs differ'):
                release.published_image('backend', 123, 'c' * 40)
        self.assertEqual(3, read.call_count)

    def test_manifest_must_have_expected_schema_before_release_is_verified(self):
        logs = 'Published: harbor.skala-gj.com/g1-3/backend@' + DIGEST
        for version in [1, 2]:
            with self.subTest(version=version), patch.object(release, 'read_tool', side_effect=[
                json.dumps(self.run_data()), json.dumps(self.jobs()), logs,
                json.dumps({'schemaVersion': version}),
            ]), patch.object(release.subprocess, 'run',
                             return_value=subprocess.CompletedProcess([], 0)):
                if version == 1:
                    with self.assertRaisesRegex(ValueError, 'manifest'):
                        release.published_image('backend', 123, SHA)
                else:
                    image = release.published_image('backend', 123, SHA)
                    self.assertTrue(image['registry_verified'])
                    self.assertEqual(SHA, image['matches_main_inputs'])

    def test_failed_render_does_not_leave_an_apparently_ready_review_directory(self):
        revision = json.dumps({'sha': SHA})
        for failure in [ValueError('renderer failed'), 'image: REPLACE_WITH_DIGEST']:
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'review'
                self.run_cli(out, [revision, revision, failure], expected_failure=True)
                self.assertFalse(out.exists())
                self.assertEqual([], list(Path(tmp).iterdir()))

    def test_cli_leaves_existing_review_intact_and_skips_render_if_main_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'review'
            first = json.dumps({'sha': SHA})
            second = json.dumps({'sha': 'c' * 40})
            read = self.run_cli(out, [first, second], expected_failure=True)
            self.assertEqual(2, read.call_count)
            self.assertFalse(out.exists())
            self.run_cli(out, [first, first, 'kind: Deployment\n'])
            rendered = out / 'rendered.yaml'
            self.assertEqual('kind: Deployment\n', rendered.read_text())
            self.run_cli(out, [first, first, 'kind: Secret\n'], expected_failure=True)
            self.assertEqual('kind: Deployment\n', rendered.read_text())

    def run_cli(self, output, tool_results, *, expected_failure=False):
        images = self.image_records()
        args = ['release_review.py', '--frontend-run', '123', '--backend-run', '456',
                '--output', str(output)]
        with patch('sys.argv', args), patch.object(release, 'read_tool', side_effect=tool_results) as read, \
                patch.object(release, 'published_image', side_effect=lambda s, *_: images[s]), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            if expected_failure:
                with self.assertRaises(SystemExit) as error:
                    release.main()
                self.assertEqual(2, error.exception.code)
            else:
                release.main()
        return read


if __name__ == '__main__':
    unittest.main()
