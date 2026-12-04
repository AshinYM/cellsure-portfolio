#!/usr/bin/env python3
"""Test the Java runtime Dockerfile with a disposable synthetic jar, not an application."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

from build_backend import stage_validation_results

ROOT = Path(__file__).resolve().parents[2]


RUNTIME_PROBE_SOURCE = '''import java.nio.file.Files;
import java.nio.file.Path;

public final class RuntimeProbe {
  public static void main(String[] args) throws Exception {
    if (Runtime.version().feature() != 21) throw new IllegalStateException("Java 21 required");
    Path results = Path.of(System.getenv("CELLSURE_VALIDATION_RESULTS_DIR"));
    try (var files = Files.walk(results)) {
      if (files.noneMatch(file -> file.toString().endsWith(".json") && Files.isRegularFile(file) && Files.isReadable(file))) {
        throw new IllegalStateException("Readable validation report required");
      }
    }
    System.out.println("JAVA21_NONROOT_OK");
  }
}
'''


def main():
    tag = 'cellsure-java21-check:' + uuid.uuid4().hex[:12]
    try:
        with tempfile.TemporaryDirectory(prefix='cellsure-java21-') as temp:
            context = Path(temp)
            source = context / 'RuntimeProbe.java'
            source.write_text(RUNTIME_PROBE_SOURCE)
            subprocess.run(['javac', '--release', '21', str(source)], check=True)
            subprocess.run(['jar', '--create', '--file', str(context / 'app.jar'),
                            '--main-class', 'RuntimeProbe', '-C', str(context), 'RuntimeProbe.class'], check=True)
            # Use the same validation-report input as the application runtime build.
            jar_context = context / 'image'
            jar_context.mkdir()
            shutil.copyfile(context / 'app.jar', jar_context / 'app.jar')
            stage_validation_results(jar_context)
            subprocess.run(['docker', 'build', '--file', str(ROOT / 'infra/containers/backend.Dockerfile'),
                            '--tag', tag, str(jar_context)], check=True)
            uid = subprocess.run(['docker', 'run', '--rm', '--network', 'none', '--entrypoint', 'id', tag, '-u'], capture_output=True, text=True, check=True)
            assert uid.stdout.strip() == '10001', uid.stdout
            result = subprocess.run(['docker', 'run', '--rm', '--network', 'none', '--read-only',
                '--tmpfs', '/tmp:rw,nosuid,nodev,size=64m', '--memory', '256m', '--pids-limit', '64',
                '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', tag],
                capture_output=True, text=True, check=True)
            assert result.stdout.strip() == 'JAVA21_NONROOT_OK', result.stdout
            report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'java_major': 21,
                      'non_root_uid': 10001, 'read_only_rootfs': True, 'network_disabled': True,
                      'validation_reports_readable': True, 'scope': 'synthetic Java runtime probe'}
            out = ROOT / '.cache/infra/java-runtime-validation.json'
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
    finally:
        # This randomly named disposable image belongs only to this test.
        subprocess.run(['docker', 'image', 'rm', tag], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
