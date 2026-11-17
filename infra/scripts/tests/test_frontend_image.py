"""Production bundle settings and runtime-only image context checks."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / 'build_frontend.py'
SPEC = importlib.util.spec_from_file_location('frontend_build', SCRIPT)
frontend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(frontend)


class FrontendImageTest(unittest.TestCase):
    def test_production_build_disables_mock_even_when_shell_enables_it(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / 'dist').mkdir()
            (project / 'dist/index.html').write_text('<html>synthetic</html>')
            with patch.object(frontend, 'validate', return_value={'build': 'vite build'}), \
                    patch.object(frontend.subprocess, 'check_output', side_effect=[
                        'v24.22.2\n', '11.19.1\n']), \
                    patch.object(frontend.subprocess, 'run') as run, \
                    patch.dict(os.environ, {'VITE_API_MOCK': '1'}):
                frontend.build(project)
            build_call = [c for c in run.call_args_list if c.args[0] == ['npm', 'run', 'build']][0]
            self.assertEqual('0', build_call.kwargs['env']['VITE_API_MOCK'])

    def test_image_build_sends_only_dist_and_runtime_config(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / 'dist').mkdir()
            (project / 'dist/index.html').write_text('<html>synthetic</html>')
            (project / '.env').write_text('SYNTHETIC_ONLY=not-a-credential')
            (project / 'src').mkdir()
            (project / 'src/private.ts').write_text('// synthetic source')

            def inspect_context(command, **kwargs):
                context = Path(command[-1])
                self.assertEqual({'Dockerfile', '.dockerignore', 'nginx.conf', 'dist'},
                                 {p.name for p in context.iterdir()})
                self.assertFalse((context / '.env').exists())
                self.assertFalse((context / 'src').exists())
                self.assertIn('linux/amd64', command)
                self.assertEqual('<html>synthetic</html>', (context / 'dist/index.html').read_text())

            with patch.object(frontend.subprocess, 'run', side_effect=inspect_context) as run:
                frontend.build_image(project, 'cellsure-frontend:test', 'linux/amd64')
            run.assert_called_once()

    def test_image_build_requires_built_index(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(frontend.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                frontend.build_image(Path(directory), 'cellsure-frontend:test', 'linux/amd64')
            run.assert_not_called()

    def test_image_build_rejects_links_to_files_outside_dist(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(frontend.subprocess, 'run') as run:
            project = Path(directory)
            (project / 'dist').mkdir()
            (project / 'dist/index.html').write_text('<html>synthetic</html>')
            (project / 'outside.txt').write_text('synthetic outside file')
            (project / 'dist/link.txt').symlink_to(project / 'outside.txt')
            with self.assertRaises(ValueError):
                frontend.build_image(project, 'cellsure-frontend:test', 'linux/amd64')
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
