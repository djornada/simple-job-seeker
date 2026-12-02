"""PDF résumé import: extraction, LLM skills pass, storage, CLI, ZIP regression.

Run from server/:  python3 -m unittest discover -s tests -v

PDFs are generated in-test (no binary fixtures). Extraction tests need pypdf
(`pip install -r requirements.txt`) and are skipped without it; the rest use
stdlib only plus a temporary state.db, never the real one.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import pathlib
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))

import llm  # noqa: E402
from db import db_connect  # noqa: E402
_db_module = sys.modules["db.db_connect"]  # the package attr is the function, not the module
from profile import cli, ingest, ingest_pdf, is_pdf  # noqa: E402
from profile.errors import ProfileError  # noqa: E402
from profile.pdf import extract_text  # noqa: E402
from profile.skills import MAX_SKILLS, llm_warning  # noqa: E402

HAS_PYPDF = importlib.util.find_spec("pypdf") is not None
NEEDS_PYPDF = unittest.skipUnless(
    HAS_PYPDF, "pypdf not installed: pip install -r server/requirements.txt")

LOCAL_CFG = {"llm": {"provider": "ollama"}}
CLOUD_CFG = {"llm": {"provider": "openai"},
             "openai": {"model": "test-model", "base_url": "https://llm.example/v1"}}
GOOD_REPLY = ('<think>scratch</think>```json\n'
              '{"headline": "Senior Frontend Engineer", '
              '"skills": ["React", "react", "TypeScript", "", "Next.js"]}\n```')


def make_pdf(pages: list[list[str]]) -> bytes:
    """A minimal valid PDF: one Helvetica text line per list item, one page
    per inner list (an empty list is a blank page)."""

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objs: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objs[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode()
    for i, lines in enumerate(pages):
        content = "".join(
            f"BT /F1 12 Tf 72 {720 - 24 * j} Td ({esc(line)}) Tj ET\n"
            for j, line in enumerate(lines)).encode()
        objs[4 + 2 * i] = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * i} 0 R >>").encode()
        objs[5 + 2 * i] = (f"<< /Length {len(content)} >>\nstream\n".encode()
                           + content + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n"
    size = max(objs) + 1
    xref = len(out)
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    for num in range(1, size):
        out += f"{offsets[num]:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {size} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


RESUME_LINES = [
    "Jane Example",
    "Senior Frontend Engineer, 8 years",
    "Skills: React, TypeScript, Next.js, Node.js",
    "Tech Lead at Acme (2021-2025), built the design system",
]


class TempDbMixin:
    """Point db_connect at a throwaway state.db for the duration of a test."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.mkdtemp(prefix="profile-pdf-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        patcher = mock.patch.object(_db_module, "DB_PATH", str(pathlib.Path(tmp) / "state.db"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def profile_row(self):
        conn = db_connect()
        try:
            return conn.execute(
                "SELECT text, headline, skills_json FROM profile WHERE id = 1").fetchone()
        finally:
            conn.close()

    def profile_count(self) -> int:
        conn = db_connect()
        try:
            return conn.execute("SELECT COUNT(*) FROM profile").fetchone()[0]
        finally:
            conn.close()

    def write_pdf(self, pages=None) -> pathlib.Path:
        path = pathlib.Path(tempfile.mkdtemp(prefix="cv-")) / "cv.pdf"
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_bytes(make_pdf(pages or [RESUME_LINES]))
        return path


class PdfHelpersTests(unittest.TestCase):
    def test_is_pdf_detects_magic(self):
        self.assertTrue(is_pdf(b"%PDF-1.7 rest"))
        self.assertFalse(is_pdf(b"PK\x03\x04"))
        self.assertFalse(is_pdf(b""))

    def test_llm_warning_silent_for_ollama(self):
        self.assertIsNone(llm_warning(LOCAL_CFG))

    def test_llm_warning_names_cloud_endpoint_and_model(self):
        warning = llm_warning(CLOUD_CFG)
        self.assertIn("https://llm.example/v1", warning)
        self.assertIn("test-model", warning)
        self.assertNotIn("sk-", warning)


@NEEDS_PYPDF
class ExtractTextTests(unittest.TestCase):
    def test_extracts_each_line(self):
        text = extract_text(make_pdf([RESUME_LINES]))
        for line in RESUME_LINES:
            self.assertIn(line, text)

    def test_joins_pages_in_order(self):
        text = extract_text(make_pdf([["First page line"], ["Second page line"]]))
        self.assertLess(text.index("First page line"), text.index("Second page line"))

    def test_escapes_parentheses_and_backslashes(self):
        text = extract_text(make_pdf([["Built (React) \\ Node"]]))
        self.assertIn("Built (React)", text)

    def test_blank_pdf_rejected_as_no_text_layer(self):
        with self.assertRaisesRegex(ProfileError, "no text layer"):
            extract_text(make_pdf([[]]))

    def test_garbage_bytes_rejected(self):
        with self.assertRaisesRegex(ProfileError, "could not read the PDF"):
            extract_text(b"%PDF-1.4 this is not a real document")

    def test_missing_pypdf_gives_install_hint(self):
        with mock.patch.dict(sys.modules, {"pypdf": None}):
            with self.assertRaisesRegex(ProfileError, "pip install -r server/requirements.txt"):
                extract_text(make_pdf([RESUME_LINES]))


@NEEDS_PYPDF
class IngestPdfTests(TempDbMixin, unittest.TestCase):
    def test_stores_text_without_llm_and_never_calls_it(self):
        with mock.patch.object(llm, "complete") as complete:
            text, headline, skills = ingest_pdf(self.write_pdf(), CLOUD_CFG, use_llm=False)
        complete.assert_not_called()
        self.assertIn("Senior Frontend Engineer", text)
        self.assertEqual((headline, skills), ("", []))
        stored = self.profile_row()
        self.assertEqual(stored[1], "")
        self.assertEqual(json.loads(stored[2]), [])

    def test_llm_pass_sets_headline_and_cleans_skills(self):
        with mock.patch.object(llm, "complete", return_value=GOOD_REPLY) as complete:
            _, headline, skills = ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=True)
        self.assertEqual(headline, "Senior Frontend Engineer")
        # "react" duplicates "React" (case-insensitive), "" is dropped
        self.assertEqual(skills, ["React", "TypeScript", "Next.js"])
        self.assertEqual(json.loads(self.profile_row()[2]), skills)
        kwargs = complete.call_args.kwargs
        self.assertEqual(kwargs["fmt"], "json")
        self.assertEqual(kwargs["options"], {"temperature": 0})

    def test_llm_prompt_carries_resume_text(self):
        with mock.patch.object(llm, "complete", return_value=GOOD_REPLY) as complete:
            ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=True)
        prompt = complete.call_args.args[1]
        self.assertIn("Tech Lead at Acme", prompt)

    def test_skills_capped(self):
        many = {"headline": "Engineer",
                "skills": [f"skill{i}" for i in range(MAX_SKILLS + 20)]}
        with mock.patch.object(llm, "complete", return_value=json.dumps(many)):
            _, _, skills = ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=True)
        self.assertEqual(len(skills), MAX_SKILLS)

    def test_llm_unreachable_leaves_previous_profile_untouched(self):
        ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=False)
        before = self.profile_row()
        other = self.write_pdf([["A different résumé"]])
        with mock.patch.object(llm, "complete", side_effect=OSError("connection refused")):
            with self.assertRaisesRegex(ProfileError, "LLM unreachable"):
                ingest_pdf(other, LOCAL_CFG, use_llm=True)
        self.assertEqual(self.profile_row(), before)

    def test_llm_reply_without_json_rejected(self):
        with mock.patch.object(llm, "complete", return_value="sorry, no JSON here"):
            with self.assertRaisesRegex(ProfileError, "no JSON object"):
                ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=True)
        self.assertEqual(self.profile_count(), 0)

    def test_llm_http_error_rejected(self):
        err = llm.LLMError("HTTP 500")
        with mock.patch.object(llm, "complete", side_effect=err):
            with self.assertRaisesRegex(ProfileError, "LLM unreachable"):
                ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=True)

    def test_non_pdf_bytes_rejected_and_nothing_stored(self):
        with self.assertRaisesRegex(ProfileError, "not a PDF"):
            ingest_pdf(io.BytesIO(b"hello, not a pdf"), LOCAL_CFG, use_llm=False)
        self.assertEqual(self.profile_count(), 0)

    def test_accepts_path_and_file_object(self):
        path = self.write_pdf()
        ingest_pdf(path, LOCAL_CFG, use_llm=False)
        ingest_pdf(io.BytesIO(path.read_bytes()), LOCAL_CFG, use_llm=False)
        self.assertEqual(self.profile_count(), 1)

    def test_replaces_zip_imported_profile(self):
        conn = db_connect()
        conn.execute(
            "INSERT INTO profile (id, text, headline, skills_json, imported_at) "
            "VALUES (1, 'from zip', 'Old', '[\"Old\"]', '2020-01-01')")
        conn.commit()
        conn.close()
        ingest_pdf(self.write_pdf(), LOCAL_CFG, use_llm=False)
        self.assertEqual(self.profile_count(), 1)
        self.assertIn("Senior Frontend Engineer", self.profile_row()[0])


class ZipRegressionTests(TempDbMixin, unittest.TestCase):
    def test_linkedin_zip_still_imports(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Profile.csv",
                       "First Name,Last Name,Headline,Summary\n"
                       "Jane,Example,Staff Engineer,Builds things\n")
            z.writestr("Positions.csv",
                       "Company Name,Title,Description,Started On,Finished On,Location\n"
                       "Acme,Tech Lead,Led React work,Jan 2021,,Remote\n")
            z.writestr("Skills.csv", "Name\nReact\nTypeScript\n")
        buf.seek(0)
        _, headline, skills = ingest(buf)
        self.assertEqual(headline, "Staff Engineer")
        self.assertEqual(skills, ["React", "TypeScript"])
        self.assertEqual(self.profile_count(), 1)


@NEEDS_PYPDF
class CliImportTests(TempDbMixin, unittest.TestCase):
    def run_import(self, path: pathlib.Path, llm_flag: bool) -> tuple[int, str, str]:
        args = argparse.Namespace(file=str(path), llm=llm_flag)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "load_config", return_value=CLOUD_CFG), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.cmd_import(args)
        return code, out.getvalue(), err.getvalue()

    def test_pdf_without_llm_imports(self):
        code, out, _ = self.run_import(self.write_pdf(), llm_flag=False)
        self.assertEqual(code, 0)
        self.assertIn("0 skills", out)

    def test_llm_flag_warns_on_cloud_and_runs_pass(self):
        with mock.patch.object(llm, "complete", return_value=GOOD_REPLY):
            code, out, err = self.run_import(self.write_pdf(), llm_flag=True)
        self.assertEqual(code, 0)
        self.assertIn("Cloud LLM", err)
        self.assertIn("3 skills", out)
        self.assertIn("Senior Frontend Engineer", out)

    def test_bad_file_reports_error_and_returns_nonzero(self):
        path = pathlib.Path(tempfile.mkdtemp(prefix="cli-")) / "bad.pdf"
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_bytes(make_pdf([[]]))
        code, _, err = self.run_import(path, llm_flag=False)
        self.assertEqual(code, 1)
        self.assertIn("no text layer", err)


if __name__ == "__main__":
    unittest.main()
