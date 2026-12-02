"""Plain text from a résumé PDF. Local only: pypdf reads the bytes in memory.

pypdf is the one non-stdlib dependency in the profile path, so it's imported
here, not at package load: the LinkedIn ZIP import keeps working without it.
Scanned PDFs (no text layer) are rejected; OCR is out of scope.
"""
from __future__ import annotations

import io
import re

from .errors import ProfileError


def extract_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise ProfileError(
            "PDF import needs pypdf: pip install -r server/requirements.txt") from e
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as e:  # pypdf raises many types on malformed or encrypted files
        raise ProfileError(f"could not read the PDF: {e}") from e
    text = "\n\n".join(p for p in pages if p)
    if not text:
        raise ProfileError("the PDF has no text layer (scanned image?)")
    return re.sub(r"\n{3,}", "\n\n", text)
