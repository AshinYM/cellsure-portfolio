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

    def tool(self, command, **kwargs):
        if command[0] == 'java':
            return subprocess.CompletedProcess(command, 0, '', 'openjdk version "21.0.1"')
        if command[0] == 'bash':
            self.assertEqual(kwargs['cwd'], self.project)
            libs = self.project / 'build/libs'
            libs.mkdir(parents=True)
            (libs / 'cellsure.jar').write_bytes(b'synthetic jar')
            (libs / 'cellsure-plain.jar').touch()
        if command[0] == 'docker':
            context = Path(command[-1])
            self.assertEqual([p.name for p in context.iterdir()], ['app.jar'])
            self.assertEqual((context / 'app.jar').read_bytes(), b'synthetic jar')
        return subprocess.CompletedProcess(command, 0)

    def test_nested_project_runs_tests_and_packages_only_bootjar(self):
        with patch.object(sys, 'argv', ['build_backend.py']), patch.object(
                self.builder.subprocess, 'run', side_effect=self.tool) as run:
            self.builder.main()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[1], ['bash', './gradlew', '--no-daemon', 'clean', 'test', 'bootJar'])
        self.assertEqual(commands[2][:2], ['docker', 'build'])
        self.assertIn('--platform', commands[2])
        self.assertEqual(commands[2][commands[2].index('--platform') + 1], 'linux/amd64')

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


if __name__ == '__main__':
    unittest.main()
