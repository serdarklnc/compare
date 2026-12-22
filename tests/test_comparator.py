from __future__ import annotations

import io
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from compare import main
from compare.comparator import (
    CompareError,
    compare_lines,
    compare_local_files,
    compare_local_with_github,
    generate_html_diff,
    normalize_github_url,
    read_local_file,
)
from compare.gui import CompareApp


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class TestComparator(unittest.TestCase):
    def test_normalize_github_blob_url(self) -> None:
        blob = "https://github.com/user/repo/blob/main/src/app.py"
        expected = "https://raw.githubusercontent.com/user/repo/main/src/app.py"
        self.assertEqual(normalize_github_url(blob), expected)

    def test_normalize_github_raw_url_unchanged(self) -> None:
        raw = "https://raw.githubusercontent.com/user/repo/main/src/app.py"
        self.assertEqual(normalize_github_url(raw), raw)

    def test_normalize_invalid_url_raises(self) -> None:
        with self.assertRaises(CompareError):
            normalize_github_url("not-a-url")

    def test_read_local_file_missing_raises(self) -> None:
        with self.assertRaises(CompareError):
            read_local_file("olmayan_dosya_12345.py")

    def test_compare_lines_identical(self) -> None:
        result = compare_lines(["a = 1", "b = 2"], ["a = 1", "b = 2"], "A", "B")
        self.assertTrue(result.is_identical)
        self.assertEqual(result.unified_diff, [])
        self.assertEqual(result.added_count, 0)
        self.assertEqual(result.removed_count, 0)
        self.assertEqual(len(result.side_by_side), 2)
        self.assertTrue(all(row.tag == "equal" for row in result.side_by_side))

    def test_compare_lines_different(self) -> None:
        result = compare_lines(
            ["x = 1", "y = 2", "print(x)"],
            ["x = 1", "y = 3", "print(x)", "print(y)"],
            "GitHub (Remote)",
            "Lokal (test.py)",
        )
        self.assertFalse(result.is_identical)
        self.assertEqual(result.added_count, 2)
        self.assertEqual(result.removed_count, 1)
        self.assertEqual(result.hunk_count, 1)
        self.assertTrue(any(line.startswith("--- GitHub (Remote)") for line in result.unified_diff))
        self.assertTrue(any(line.startswith("+++ Lokal (test.py)") for line in result.unified_diff))

    def test_compare_lines_ignore_whitespace(self) -> None:
        result = compare_lines(
            ["  x = 1  ", "y = 2"],
            ["x = 1", "  y = 2"],
            "A",
            "B",
            ignore_whitespace=True,
        )
        self.assertTrue(result.is_identical)

    def test_compare_local_with_github_mocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local_file = Path(tmpdir) / "ornek.py"
            local_file.write_text("print('merhaba')\nprint('lokal')\n", encoding="utf-8")

            remote_bytes = b"print('merhaba')\r\nprint('github')\r\n"
            with patch("urllib.request.urlopen", return_value=FakeResponse(remote_bytes)) as mock_open:
                result = compare_local_with_github(
                    local_file,
                    "https://github.com/user/repo/blob/main/ornek.py",
                )

            called_req = mock_open.call_args.args[0]
            self.assertEqual(
                called_req.full_url,
                "https://raw.githubusercontent.com/user/repo/main/ornek.py",
            )
            self.assertFalse(result.is_identical)
            self.assertEqual(result.added_count, 1)
            self.assertEqual(result.removed_count, 1)

            html_report = generate_html_diff(result)
            self.assertIn("GitHub (Remote)", html_report)
            self.assertIn("Lokal (ornek.py)", html_report)

    def test_compare_local_files_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            file_a = Path(tmpdir) / "a.py"
            file_b = Path(tmpdir) / "b.py"
            file_a.write_text("x = 1\n", encoding="utf-8")
            file_b.write_text("x = 2\n", encoding="utf-8")

            result = compare_local_files(file_a, file_b)
            self.assertFalse(result.is_identical)

            exit_code = main(["--cli", "--local", str(file_a), str(file_b)])
            self.assertEqual(exit_code, 0)

    def test_gui_renders_result_without_error(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            app = CompareApp(root)
            result = compare_lines(
                ["a = 1", "b = 2"],
                ["a = 1", "b = 3", "c = 4"],
                "GitHub (Remote)",
                "Lokal (ornek.py)",
            )
            app._handle_result(result)
            unified_content = app.unified_text.get("1.0", tk.END)
            self.assertIn("-b = 2", unified_content)
            self.assertIn("+b = 3", unified_content)
            self.assertIn("+c = 4", unified_content)
            self.assertEqual(str(app.copy_btn["state"]), tk.NORMAL)
            self.assertEqual(str(app.html_btn["state"]), tk.NORMAL)

            app.clear_output()
            self.assertEqual(str(app.copy_btn["state"]), tk.DISABLED)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
