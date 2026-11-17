#!/usr/bin/env python3
"""Build a Java 21 / Gradle Spring Boot project, then its minimal runtime image."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'be/cellsure'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', default='cellsure-backend:local')
    parser.add_argument('--platform', default='linux/amd64')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9._/:-]*', args.tag):
        parser.error('Invalid local image tag')
    required = ['gradlew', 'gradle/wrapper/gradle-wrapper.properties', 'gradle/wrapper/gradle-wrapper.jar']
    missing = [p for p in required if not (BACKEND / p).is_file()]
    if not any((BACKEND / f).is_file() for f in ['build.gradle', 'build.gradle.kts']):
        missing.append('build.gradle or build.gradle.kts')
    if missing:
        parser.error('Backend project not ready; required in be/cellsure/: ' + ', '.join(missing))
    version = subprocess.run(['java', '-version'], capture_output=True, text=True, check=True)
    if not re.search(r'version "21(?:\.|"|\+)', version.stderr + version.stdout):
        parser.error('Select JDK 21 via JAVA_HOME/PATH before building.')
    subprocess.run(['bash', './gradlew', '--no-daemon', 'clean', 'test', 'bootJar'],
                   cwd=BACKEND, check=True)
    jars = [p for p in (BACKEND / 'build/libs').glob('*.jar') if not p.name.endswith('-plain.jar')]
    if len(jars) != 1:
        parser.error('Expected one executable bootJar under be/cellsure/build/libs; found ' + str(len(jars)))
    with tempfile.TemporaryDirectory(prefix='cellsure-backend-image-') as temp:
        context = Path(temp)
        shutil.copyfile(jars[0], context / 'app.jar')
        subprocess.run(['docker', 'build', '--file', str(ROOT / 'infra/containers/backend.Dockerfile'),
                        '--platform', args.platform, '--tag', args.tag, str(context)], check=True)
    print('Gradle test/bootJar and local image build completed. No image pushed.')


if __name__ == '__main__':
    main()
