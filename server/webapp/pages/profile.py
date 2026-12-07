"""`/profile` — view the imported résumé, upload/replace the export ZIP or a PDF."""
from __future__ import annotations

import json

from profile.skills import llm_warning
from utils import load_config

from ..layout import page
from ..state import db, esc


def upload_form(cfg: dict) -> str:
    warn = llm_warning(cfg)
    # Local Ollama: LLM pass on by default. Cloud endpoint: off until ticked.
    checked = "" if warn else " checked"
    warning = f'<p class="banner err full">{esc(warn)}</p>' if warn else ""
    return f"""
<form class="logform" method="post" action="/import" enctype="multipart/form-data">
  <label class="full">Résumé or LinkedIn data export (.pdf or .zip)
    <input type="file" name="resume" accept=".pdf,application/pdf,.zip,application/zip" required>
  </label>
  <label class="full"><input type="checkbox" name="use_llm" value="1"{checked}>
    PDF only: have the LLM read the headline and skills (without it, the text
    is stored as-is and the skills gaps page stays empty)</label>
  {warning}
  <div class="full"><button class="primary">Import résumé</button></div>
</form>
<p class="hint">PDF: the text is read locally with pypdf and stored in state.db.
Scanned PDFs without a text layer are rejected. ZIP: get it from LinkedIn —
<em>Settings &amp; Privacy → Data Privacy → Get a copy of your data</em>, tick
the larger archive (it holds Profile, Positions, Skills). Nothing is sent to
LinkedIn; the file is read locally and stored in state.db.</p>"""


def page_profile(params: dict[str, list[str]]) -> str:
    conn = db()
    row = conn.execute(
        "SELECT text, headline, skills_json, imported_at "
        "FROM profile WHERE id = 1").fetchone()
    conn.close()

    banner = ""
    if params.get("ok"):
        banner = '<p class="banner">Résumé imported — the queue re-ranks on the next build.</p>'
    elif params.get("err"):
        banner = f'<p class="banner err">Import failed: {esc(params["err"][0])}</p>'

    if not row:
        head = """
<div class="manifest">
  <div>
    <div class="eyebrow">Résumé</div>
    <h1>No résumé imported</h1>
  </div>
</div>
<p class="hint">Import your LinkedIn export to re-rank the daily queue by real
fit against your experience and personalize connection notes.</p>"""
        return page("Résumé", "/profile", head + banner + upload_form(load_config()))

    text, headline, skills_json, imported_at = row
    skills = json.loads(skills_json) if skills_json else []
    chips = "".join(f'<span class="score">{esc(s)}</span>' for s in skills)
    head = f"""
<div class="manifest">
  <div>
    <div class="eyebrow">Résumé · imported {esc(imported_at)}</div>
    <h1>{esc(headline or "Profile")}</h1>
  </div>
</div>"""
    body = (head + banner
            + f'<section class="stage"><h2>skills ({len(skills)})</h2></section>'
            + (f'<div class="chips">{chips}</div>' if chips else '')
            + '<section class="stage"><h2>profile text · fed to the re-rank</h2></section>'
            + f'<pre class="profiletext">{esc(text)}</pre>'
            + '<section class="stage"><h2>re-import</h2></section>'
            + upload_form(load_config()))
    return page("Résumé", "/profile", body)
