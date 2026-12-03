import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import verify_local  # noqa: E402


class AreaDetectionTest(unittest.TestCase):
    def test_바뀐_경로로_검사할_영역을_정해진_순서로_고른다(self):
        paths = ['infra/docs/a.md', 'design-fe/src/App.tsx', 'be/cellsure/build.gradle']

        self.assertEqual(verify_local.areas_for(paths), ['backend', 'frontend', 'infra'])

    def test_빌드_스크립트를_바꾸면_해당_앱_영역도_검사한다(self):
        self.assertEqual(verify_local.areas_for(['infra/scripts/build_backend.py']), ['backend', 'infra'])
        self.assertEqual(verify_local.areas_for(['infra/containers/frontend/nginx.conf']), ['frontend', 'infra'])

    def test_워크플로와_훅과_모바일을_구분한다(self):
        paths = ['.github/workflows/x.yml', '.githooks/pre-push', 'mobile/src/a.ts']

        self.assertEqual(verify_local.areas_for(paths), ['mobile', 'infra', 'hooks'])

    def test_문서만_바뀌면_앱_영역은_없다(self):
        self.assertEqual(verify_local.areas_for(['docs/개발문서/README.md', 'README.md']), [])


class PlanTest(unittest.TestCase):
    def test_비밀값_검사는_영역과_상관없이_항상_마지막에_넣는다(self):
        plan = verify_local.plan([], base='origin/main')

        self.assertEqual([check.area for check in plan], ['secrets'])

    def test_BE는_일회용_Postgres로_Gradle_테스트를_돌리고_이미지는_만들지_않는다(self):
        plan = verify_local.plan(['backend'], base='origin/main')
        gradle = next(check for check in plan if 'gradlew' in ' '.join(check.command))

        self.assertTrue(gradle.needs_postgres)
        self.assertIn('test', gradle.command)
        self.assertNotIn('bootJar', gradle.command)
        self.assertFalse(any('docker' == check.command[0] and 'build' in check.command for check in plan))

    def test_FE는_CI와_같은_테스트와_빌드를_돌린다(self):
        commands = [' '.join(check.command) for check in verify_local.plan(['frontend'], base='origin/main')]

        self.assertIn('npm ci --no-audit --no-fund', commands)
        self.assertIn('npm run test:ci', commands)
        self.assertIn('npm run build', commands)
        self.assertIn('python3 infra/scripts/build_frontend.py --check-only', commands)

    def test_인프라는_기준_대비_공백_검사를_한다(self):
        commands = [' '.join(check.command) for check in verify_local.plan(['infra'], base='abc123')]

        self.assertIn('git diff --check abc123...HEAD', commands)


class RunTest(unittest.TestCase):
    def test_하나가_실패해도_나머지를_돌리고_실패로_끝낸다(self):
        plan = verify_local.plan(['hooks'], base='origin/main')
        calls = []

        def fake_run(check):
            calls.append(check.label)
            return 1 if check.area == 'hooks' else 0

        results = verify_local.run_all(plan, fake_run)

        self.assertEqual(len(calls), len(plan))
        self.assertFalse(verify_local.passed(results))

    def test_요약은_PR에_붙일_수_있게_커밋과_검사별_결과를_적는다(self):
        check = verify_local.plan(['hooks'], base='origin/main')[0]
        results = [verify_local.Result(check, 0, 3.2)]

        summary = verify_local.summary(results, sha='abc1234', base='origin/main', areas=['hooks'])

        self.assertIn('실행 커밋: abc1234', summary)
        self.assertIn('바뀐 영역: hooks', summary)
        self.assertIn('| 훅 · ', summary)
        self.assertIn('| 통과 |', summary)


if __name__ == '__main__':
    unittest.main()
