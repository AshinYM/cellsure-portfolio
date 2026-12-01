"""S02 조직 표시 이름 옵션 시험. 가짜 이름만 읽고 엑셀은 생성하지 않는다."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import generate_monthly_set as gms  # noqa: E402
import monthly_set as ms  # noqa: E402


NAMES = ("가상 사업부 가", "가상 사업부 나", "가상 사업부 다", "가상 사업부 라", "가상 사업부 마")
PSQL = "\n".join(f"\\set org_{letter}_name '{name}'" for letter, name in reversed(list(zip("abcde", NAMES))))


class OrgNamesTest(unittest.TestCase):
    def test_파일_줄_순서와_상관없이_조직_A부터_E까지_정렬한다(self):
        text = "-- 가상 이름\n\\set org_a TEST-A\n" + PSQL
        self.assertEqual(gms.parse_org_names(text), NAMES)

    def test_누락_중복_빈_이름은_거부하고_이름이나_입력_줄을_노출하지_않는다(self):
        cases = (
            (PSQL.split("\n", 1)[1], "org_e_name"),
            (PSQL + "\n\\set org_a_name '가상 비공개 이름'", "org_a_name"),
            (PSQL.replace("'가상 사업부 가'", "' '"), "org_a_name"),
            (PSQL.replace("'가상 사업부 가'", "'가상 비공개 이름"), "org_a_name"),
        )
        for text, var in cases:
            with self.subTest(var=var):
                with self.assertRaisesRegex(ValueError, var) as error:
                    gms.parse_org_names(text)
                self.assertNotIn("가상", str(error.exception))

    @patch.object(gms, "main")
    def test_옵션은_가짜_이름_파일을_읽어_생성기에_전달하고_기본값은_조직_A부터_E이다(self, generate):
        gms.cli([])
        generate.assert_called_once_with(ms.ORGS)
        generate.reset_mock()

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fake-names.psql"
            path.write_text(PSQL, encoding="utf-8-sig")
            gms.cli(["--org-names", str(path)])

        generate.assert_called_once_with(NAMES)

    @patch.object(gms, "build_org")
    @patch.object(gms, "load_ctx", return_value={})
    @patch.object(gms, "write_changes")
    @patch.object(gms, "write_csv")
    @patch("builtins.print")
    def test_표시_이름과_기존_조직_키를_함께_전달한다(self, log, write_csv, write_changes, load_ctx, build_org):
        build_org.return_value = [], [], []
        with tempfile.TemporaryDirectory() as tmp, patch.object(gms, "SET_DIR", Path(tmp)):
            gms.main(NAMES)

        self.assertEqual([(c.args[2], c.kwargs["org_label"]) for c in build_org.call_args_list],
                         list(zip(ms.ORGS, NAMES)))
        for name in NAMES:
            self.assertNotIn(name, str(log.call_args_list))


if __name__ == "__main__":
    unittest.main()
