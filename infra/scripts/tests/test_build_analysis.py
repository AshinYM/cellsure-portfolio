"""연간 인사이트 분석 이미지 빌드: 고정 의존성, 이미지 전 시험, 최소 빌드 컨텍스트(FR-E4-01)."""
import importlib.util
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'build_analysis.py'
CONTAINER = Path(__file__).resolve().parents[2] / 'containers/analysis'


class BuildAnalysisTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('build_analysis', SCRIPT)
        self.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.builder)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        analysis, a2a = root / 'ai-data/analysis', root / 'ai-data/a2a'
        for package in ['annual_plan', 'plan_review', 'qna', 'qna/sub']:
            (analysis / package).mkdir(parents=True, exist_ok=True)
            (analysis / package / '__init__.py').write_text('')
        (analysis / 'annual_plan/insights_service.py').write_text('# synthetic')
        (analysis / 'annual_plan/__pycache__').mkdir()
        (analysis / 'annual_plan/__pycache__/x.cpython-311.pyc').write_bytes(b'x')
        (analysis / 'contracts.py').write_text('# synthetic')
        (analysis / 'eval_qna_harness.py').write_text('# evaluation only')
        (analysis / 'annual_plan/requirements.txt').write_text('# pinned\npydantic==2.12.5\nchromadb==1.5.0\n')
        (analysis / 'requirements.txt').write_text('pydantic>=2.10\n')
        for private in ['tests', 'docs', 'mock_data']:
            (analysis / private).mkdir()
            (analysis / private / 'case.py').write_text('# not for the image')
        (analysis / '.env').write_text('OPENAI_API_KEY=synthetic')
        (a2a / 'cellsure_ax').mkdir(parents=True)
        (a2a / 'cellsure_ax/__init__.py').write_text('')
        (a2a / 'cellsure_ax/cellsure_api.py').write_text('# synthetic')
        (a2a / 'tests').mkdir()
        (a2a / 'tests/test_x.py').write_text('# not for the image')
        (a2a / 'requirements.txt').write_text('openai==3.58.0\n')
        self.root, self.analysis = root, analysis
        for name, value in [('ROOT', root), ('ANALYSIS', analysis), ('A2A', a2a), ('CONTAINER', CONTAINER)]:
            p = patch.object(self.builder, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, side_effect, argv=()):
        with patch.object(sys, 'argv', ['build_analysis.py', *argv]), \
                patch.object(self.builder.subprocess, 'run', side_effect=side_effect) as run:
            self.builder.main()
        return [call.args[0] for call in run.call_args_list]

    def test_annual_insights_tests_run_first_then_image_is_built_for_amd64(self):
        seen = {}

        def tool(command, **kwargs):
            if command[0] == 'docker':
                context = Path(command[-1])
                seen['files'] = sorted(p.relative_to(context).as_posix() for p in context.rglob('*') if p.is_file())
                seen['requirements'] = (context / 'requirements.txt').read_text()
            return subprocess.CompletedProcess(command, 0)

        commands = self.run_main(tool)
        self.assertEqual([sys.executable, '-m', 'pytest', '-q', 'tests/test_annual_insights.py'], commands[0])
        self.assertEqual(['docker', 'build'], commands[1][:2])
        self.assertEqual('linux/amd64', commands[1][commands[1].index('--platform') + 1])
        self.assertEqual('cellsure-analysis:local', commands[1][commands[1].index('--tag') + 1])
        self.assertEqual([
            'a2a/cellsure_ax/__init__.py', 'a2a/cellsure_ax/cellsure_api.py',
            'analysis/annual_plan/__init__.py', 'analysis/annual_plan/insights_service.py', 'analysis/contracts.py',
            'analysis/plan_review/__init__.py', 'analysis/qna/__init__.py', 'analysis/qna/sub/__init__.py',
            'requirements.txt',
        ], seen['files'])
        self.assertEqual(['pydantic==2.12.5', 'chromadb==1.5.0', 'openai==3.58.0'],
                         [line for line in seen['requirements'].splitlines() if line])

    def test_failed_tests_never_build_an_image(self):
        def tool(command, **kwargs):
            if command[1:3] == ['-m', 'pytest']:
                raise subprocess.CalledProcessError(1, command)
            raise AssertionError('docker must not run')

        with self.assertRaises(subprocess.CalledProcessError):
            self.run_main(tool)

    def test_missing_or_unpinned_annual_plan_requirements_are_rejected_before_any_tool_runs(self):
        for text in [None, 'chromadb>=1.5\n']:
            path = self.analysis / 'annual_plan/requirements.txt'
            if text is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(text)
            with self.subTest(text=text), patch.object(sys, 'argv', ['build_analysis.py']), \
                    patch.object(self.builder.subprocess, 'run') as run, redirect_stderr(StringIO()), \
                    self.assertRaises(SystemExit) as error:
                self.builder.main()
            self.assertEqual(2, error.exception.code)
            run.assert_not_called()

    def test_missing_service_entry_point_fails_before_any_tool_runs(self):
        (self.analysis / 'annual_plan/insights_service.py').unlink()
        with patch.object(sys, 'argv', ['build_analysis.py']), patch.object(self.builder.subprocess, 'run') as run, \
                redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.builder.main()
        run.assert_not_called()


class DockerfileTests(unittest.TestCase):
    def setUp(self):
        self.text = (CONTAINER / 'Dockerfile').read_text()

    def test_base_image_is_pinned_by_digest_and_runs_as_non_root(self):
        self.assertRegex(self.text, r'(?m)^ARG PYTHON_IMAGE=python:3\.11-slim-bookworm@sha256:[0-9a-f]{64}$')
        self.assertRegex(self.text, r'(?m)^USER 10001:10001$')

    def test_starts_only_the_annual_insights_service_from_pinned_requirements(self):
        self.assertIn('pip install --no-cache-dir -r requirements.txt', self.text)
        self.assertIn('ENTRYPOINT ["python", "-m", "annual_plan.insights_service"]', self.text)
        self.assertIn('PYTHONPATH=/app/analysis:/app/a2a', self.text)

    def test_no_secret_or_state_is_copied_into_the_image(self):
        for forbidden in ['.env', 'OPENAI_API_KEY', 'COPY . ', 'latest']:
            self.assertNotIn(forbidden, self.text)


if __name__ == '__main__':
    unittest.main()
