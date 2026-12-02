"""AX image build entry point: pinned requirements, tests before image, minimal build context."""
import importlib.util
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'build_a2a.py'
CONTAINER = Path(__file__).resolve().parents[2] / 'containers/a2a'


class BuildA2aTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('build_a2a', SCRIPT)
        self.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.builder)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        a2a = self.root / 'ai-data/a2a'
        (a2a / 'cellsure_ax').mkdir(parents=True)
        (a2a / 'cellsure_ax/__init__.py').write_text('')
        (a2a / 'cellsure_ax/gateway.py').write_text('# synthetic')
        (a2a / 'cellsure_ax/__pycache__').mkdir()
        (a2a / 'cellsure_ax/__pycache__/gateway.cpython-311.pyc').write_bytes(b'x')
        (a2a / 'requirements.txt').write_text('# comment\nopenai==3.58.0\nmcp==2.3.0\n')
        for private in ['var', 'tests', 'evals', 'scripts']:
            (a2a / private).mkdir()
            (a2a / private / 'secret.json').write_text('{"term": "not for the image"}')
        (a2a / '.env').write_text('OPENAI_API_KEY=synthetic')
        analysis = self.root / 'ai-data/analysis'
        (analysis / 'qna/__pycache__').mkdir(parents=True)
        (analysis / 'contracts.py').write_text('# synthetic')
        (analysis / 'qna/service.py').write_text('# synthetic')
        (analysis / 'qna/__pycache__/service.cpython-311.pyc').write_bytes(b'x')
        (analysis / 'eval_qna_harness.py').write_text('# evaluation only')
        (analysis / '.env').write_text('OPENAI_API_KEY=synthetic')
        for private in ['tests', 'mock_data', 'docs', '.venv', '.chroma']:
            (analysis / private).mkdir()
            (analysis / private / 'not_for_image.py').write_text('# not for the image')
        self.patches = [patch.object(self.builder, 'ROOT', self.root), patch.object(self.builder, 'A2A', a2a),
                        patch.object(self.builder, 'ANALYSIS', analysis),
                        patch.object(self.builder, 'CONTAINER', CONTAINER)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, argv, side_effect):
        with patch.object(sys, 'argv', ['build_a2a.py', *argv]), \
                patch.object(self.builder.subprocess, 'run', side_effect=side_effect) as run:
            self.builder.main()
        return [call.args[0] for call in run.call_args_list]

    def test_unit_tests_run_first_then_image_is_built_for_amd64(self):
        seen = {}

        def tool(command, **kwargs):
            if command[0] == 'docker':
                context = Path(command[-1])
                seen['files'] = sorted(p.relative_to(context).as_posix() for p in context.rglob('*') if p.is_file())
            return subprocess.CompletedProcess(command, 0)

        commands = self.run_main([], tool)
        self.assertEqual([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], commands[0])
        self.assertEqual(['docker', 'build'], commands[1][:2])
        self.assertEqual('linux/amd64', commands[1][commands[1].index('--platform') + 1])
        self.assertEqual('cellsure-ax:local', commands[1][commands[1].index('--tag') + 1])
        self.assertEqual(['analysis/contracts.py', 'analysis/qna/service.py', 'cellsure_ax/__init__.py',
                          'cellsure_ax/gateway.py', 'container/entrypoint.py', 'container/healthcheck.py',
                          'requirements-analysis.txt', 'requirements.txt'], seen['files'])

    def test_failed_unit_tests_never_build_an_image(self):
        def tool(command, **kwargs):
            if command[1:3] == ['-m', 'unittest']:
                raise subprocess.CalledProcessError(1, command)
            raise AssertionError('docker must not run')

        with patch.object(sys, 'argv', ['build_a2a.py']), \
                patch.object(self.builder.subprocess, 'run', side_effect=tool), \
                self.assertRaises(subprocess.CalledProcessError):
            self.builder.main()

    def test_unpinned_requirement_is_rejected_before_any_tool_runs(self):
        (self.root / 'ai-data/a2a/requirements.txt').write_text('openai>=3\n')
        with patch.object(sys, 'argv', ['build_a2a.py']), patch.object(self.builder.subprocess, 'run') as run, \
                redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            self.builder.main()
        self.assertEqual(2, error.exception.code)
        run.assert_not_called()

    def test_unpinned_analysis_requirement_is_rejected_before_any_tool_runs(self):
        with patch.object(self.builder, 'CONTAINER', self.root), \
                patch.object(sys, 'argv', ['build_a2a.py']), patch.object(self.builder.subprocess, 'run') as run, \
                redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            (self.root / 'requirements-analysis.txt').write_text('numpy>=2\n')
            self.builder.main()
        self.assertEqual(2, error.exception.code)
        run.assert_not_called()

    def test_invalid_tag_is_rejected(self):
        with patch.object(sys, 'argv', ['build_a2a.py', '--tag', 'Bad Tag']), \
                patch.object(self.builder.subprocess, 'run') as run, \
                redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.builder.main()
        run.assert_not_called()

    def test_missing_package_fails_before_any_tool_runs(self):
        (self.root / 'ai-data/a2a/cellsure_ax/__init__.py').unlink()
        with patch.object(sys, 'argv', ['build_a2a.py']), patch.object(self.builder.subprocess, 'run') as run, \
                redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.builder.main()
        run.assert_not_called()


class DockerfileTests(unittest.TestCase):
    def setUp(self):
        self.text = (CONTAINER / 'Dockerfile').read_text()

    def test_base_image_is_pinned_by_digest(self):
        self.assertRegex(self.text, r'(?m)^ARG PYTHON_IMAGE=python:3\.11-slim-bookworm@sha256:[0-9a-f]{64}$')

    def test_runs_as_non_root_with_a_health_check_and_one_entrypoint(self):
        self.assertRegex(self.text, r'(?m)^USER 10001:10001$')
        self.assertIn('HEALTHCHECK', self.text)
        self.assertIn('ENTRYPOINT ["python", "/opt/ax/entrypoint.py"]', self.text)

    def test_dependencies_come_only_from_the_pinned_requirements_file(self):
        self.assertIn('pip install --no-cache-dir -r requirements.txt -r requirements-analysis.txt', self.text)
        self.assertNotIn('latest', self.text)

    def test_analysis_code_is_copied_and_its_path_is_set_for_the_qna_bridge(self):
        self.assertIn('COPY --chown=10001:10001 analysis/ /app/analysis/', self.text)
        self.assertRegex(self.text, r'(?m)^ENV AX_ANALYSIS_PATH=/app/analysis$')

    def test_no_secret_or_state_is_copied_into_the_image(self):
        for forbidden in ['.env', 'var/', 'OPENAI_API_KEY', 'COPY . ']:
            self.assertNotIn(forbidden, self.text.replace('/app/var', ''))


if __name__ == '__main__':
    unittest.main()
