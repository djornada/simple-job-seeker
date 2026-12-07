"""Persist a parsed profile into state.db (single row, id = 1).

Two sources feed the same row: the LinkedIn data-export ZIP (structured,
no model needed) and a résumé PDF (text as-is, optional LLM pass for the
headline and skills).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import zipfile

from db import db_connect

from .errors import ProfileError
from .parse import build_profile

__all__ = ["ProfileError", "ingest", "ingest_pdf", "is_pdf"]


def is_pdf(data: bytes) -> bool:
    return data[:5] == b"%PDF-"


def ingest(source) -> tuple[str, str, list[str]]:
    """Build the profile from a LinkedIn ZIP and store it in state.db.

    `source` is anything zipfile.ZipFile accepts — a path or a seekable
    file-like object (the web UI passes an in-memory upload). Returns
    (text, headline, skills). Raises zipfile.BadZipFile if `source` isn't a
    ZIP, or ProfileError if it holds no usable data.
    """
    with zipfile.ZipFile(source) as zf:
        text, headline, skills = build_profile(zf)
    if not text:
        raise ProfileError(
            "no Profile/Positions/Skills data found in the export "
            "(is this the LinkedIn 'Get a copy of your data' ZIP?)")
    _store(text, headline, skills)
    return text, headline, skills


def ingest_pdf(source, cfg: dict, *, use_llm: bool) -> tuple[str, str, list[str]]:
    """Store a résumé PDF. `source` is a path or a readable binary file.

    The PDF text is stored unchanged. With `use_llm`, one LLM call adds the
    headline and skills; without it both stay empty and the note drafter
    falls back to its generic headline. Raises ProfileError on any failure
    (no pypdf, unreadable or scanned PDF, LLM unreachable or unparseable),
    and nothing is stored.
    """
    from .pdf import extract_text

    if isinstance(source, (str, os.PathLike)):
        with open(source, "rb") as f:
            data = f.read()
    else:
        data = source.read()
    if not is_pdf(data):
        raise ProfileError("not a PDF file")
    text = extract_text(data)
    headline, skills = "", []
    if use_llm:
        from .skills import extract_profile

        headline, skills = extract_profile(cfg, text)
    _store(text, headline, skills)
    return text, headline, skills


def _store(text: str, headline: str, skills: list[str]) -> None:
    conn = db_connect()
    conn.execute("DELETE FROM profile")
    conn.execute(
        "INSERT INTO profile (id, text, headline, skills_json, imported_at) "
        "VALUES (1, ?, ?, ?, ?)",
        (text, headline, json.dumps(skills),
         dt.datetime.now().isoformat(timespec="seconds")))
    conn.commit()
    conn.close()
