"""Verify the CI entry point with an isolated synthetic project and fake tools."""
import importlib.util
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'build_backend.py'


class BackendBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        copy = self.root / 'infra/scripts/build_backend.py'
        copy.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, copy)
        spec = importlib.util.spec_from_file_location('isolated_backend_builder', copy)
        self.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.builder)
        self.project = self.root / 'be/cellsure'
        for name in ['gradlew', 'build.gradle', 'gradle/wrapper/gradle-wrapper.jar',
                     'gradle/wrapper/gradle-wrapper.properties']:
            target = self.project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
        self.report = Path('ai-data/measure_results/read_conversion/20261124_synthetic.json')
        (self.root / self.report).parent.mkdir(parents=True)
        (self.root / self.report).write_text('{"metrics":[]}', encoding='utf-8')
        (self.root / self.report.parent / 'local-only.json').write_text('{}', encoding='utf-8')
        (self.root / 'ai-data/measure_results/README.md').touch()

    def tool(self, command, **kwargs):
        if command[0] == 'java':
            return subprocess.CompletedProcess(command, 0, '', 'openjdk version "21.0.1"')
        if command[0] == 'bash':
            self.assertEqual(kwargs['cwd'], self.project)
            libs = self.project / 'build/libs'
            libs.mkdir(parents=True)
            (libs / 'cellsure.jar').write_bytes(b'synthetic jar')
            (libs / 'cellsure-plain.jar').touch()
        if command[0] == 'git':
            self.assertEqual(kwargs['cwd'], self.root)
            return subprocess.CompletedProcess(command, 0, f'{self.report}\0ai-data/measure_results/README.md\0', '')
        if command[0] == 'docker':
            context = Path(command[-1])
            self.assertEqual({p.name for p in context.iterdir()}, {'app.jar', 'validation-results'})
            self.assertEqual((context / 'app.jar').read_bytes(), b'synthetic jar')
            reports = context / 'validation-results'
            self.assertEqual([p.relative_to(reports).as_posix() for p in reports.rglob('*') if p.is_file()],
                             ['read_conversion/20261124_synthetic.json'])
            self.assertEqual((reports / 'read_conversion/20261124_synthetic.json').read_text(), '{"metrics":[]}')
        return subprocess.CompletedProcess(command, 0)

    def test_nested_project_packages_bootjar_and_only_tracked_json_reports(self):
        with patch.object(sys, 'argv', ['build_backend.py']), patch.object(
                self.builder.subprocess, 'run', side_effect=self.tool) as run:
            self.builder.main()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[1], ['bash', './gradlew', '--no-daemon', 'clean', 'test', 'bootJar'])
        self.assertEqual(commands[2][:3], ['git', 'ls-files', '-z'])
        self.assertEqual(commands[3][:2], ['docker', 'build'])
        self.assertIn('--platform', commands[3])
        self.assertEqual(commands[3][commands[3].index('--platform') + 1], 'linux/amd64')

    def test_missing_nested_wrapper_fails_before_tool_invocation(self):
        (self.project / 'gradlew').unlink()
        with patch.object(sys, 'argv', ['build_backend.py']), patch.object(
                self.builder.subprocess, 'run') as run, redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            self.builder.main()
        self.assertEqual(error.exception.code, 2)
        run.assert_not_called()

    def test_failed_gradle_never_builds_image(self):
        failure = subprocess.CalledProcessError(1, 'gradlew')
        responses = [subprocess.CompletedProcess([], 0, '', 'openjdk version "21.0.1"'), failure]
        with patch.object(sys, 'argv', ['build_backend.py']), patch.object(
                self.builder.subprocess, 'run', side_effect=responses) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                self.builder.main()
        self.assertEqual(run.call_count, 2)

    def test_campus_build_uses_loopback_test_database_only_during_gradle(self):
        def tools(command, **kwargs):
            if command[:2] == ['docker', 'run']:
                self.assertIn('127.0.0.1::5432', command)
                self.assertIn('--rm', command)
                self.assertIn('POSTGRES_PASSWORD=cellsure_ci_only', command)
                return subprocess.CompletedProcess(command, 0)
            if command[:2] == ['docker', 'inspect']:
                return subprocess.CompletedProcess(command, 0, 'healthy\n')
            if command[:2] == ['docker', 'port']:
                return subprocess.CompletedProcess(command, 0, '127.0.0.1:52345\n')
            if command[:2] == ['docker', 'rm']:
                return subprocess.CompletedProcess(command, 0)
            if command[0] == 'bash':
                self.assertEqual(kwargs['env']['DB_HOST'], '127.0.0.1')
                self.assertEqual(kwargs['env']['DB_PORT'], '52345')
                self.assertEqual(kwargs['env']['DB_NAME'], 'cellsure_ci')
                self.assertEqual(kwargs['env']['DB_USERNAME'], 'cellsure_ci')
                self.assertEqual(kwargs['env']['DB_PASSWORD'], 'cellsure_ci_only')
            return self.tool(command, **kwargs)

        with patch.object(sys, 'argv', ['build_backend.py', '--with-test-postgres']), patch.object(
                self.builder.subprocess, 'run', side_effect=tools) as run:
            self.builder.main()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[-3], ['docker', 'rm', '-f', commands[1][commands[1].index('--name') + 1]])
        self.assertEqual(commands[-1][:2], ['docker', 'build'])

    def test_campus_removes_test_database_when_gradle_fails(self):
        def tools(command, **kwargs):
            if command[:2] == ['docker', 'inspect']:
                return subprocess.CompletedProcess(command, 0, 'healthy\n')
            if command[:2] == ['docker', 'port']:
                return subprocess.CompletedProcess(command, 0, '127.0.0.1:52345\n')
            if command[0] == 'bash':
                raise subprocess.CalledProcessError(1, 'gradlew')
            if command[0] == 'java':
                return self.tool(command, **kwargs)
            return subprocess.CompletedProcess(command, 0)

        with patch.object(sys, 'argv', ['build_backend.py', '--with-test-postgres']), patch.object(
                self.builder.subprocess, 'run', side_effect=tools) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                self.builder.main()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[-1][:3], ['docker', 'rm', '-f'])
        self.assertNotIn(['docker', 'build'], [command[:2] for command in commands])


if __name__ == '__main__':
    unittest.main()
