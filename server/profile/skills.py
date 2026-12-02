"""Optional LLM pass over a PDF résumé: headline and skills.

The résumé text goes to whatever `[llm]` points at. Ollama is local; any
other provider is a cloud endpoint, so the web UI and CLI warn before this
runs and make the user opt in. The rest of the pipeline already sends the
stored profile text to that provider (re-rank, notes), so this pass adds no
new kind of exposure, only one more call.
"""
from __future__ import annotations

import llm
from pipeline.fit import parse_json_object

from .errors import ProfileError

MAX_CHARS = 24000
MAX_SKILLS = 60
MAX_HEADLINE = 120

PROMPT = """Read this résumé and reply with ONLY a JSON object, no prose:
{{"headline": "<current role, at most 8 words, e.g. Senior frontend engineer>",
 "skills": ["<skill>", ...]}}
Skills: concrete technologies, tools, languages, frameworks and methods the
text names. No soft skills, no duplicates, at most {max_skills}. Keep the
résumé's own spelling.

Résumé:
<<<
{text}
>>>"""


def llm_warning(cfg: dict) -> str | None:
    """A sentence for the UI when the configured backend is a cloud endpoint,
    None when it's local (Ollama)."""
    s = llm.settings(cfg)
    if s["backend"] == "ollama":
        return None
    return (f"Cloud LLM: {s['endpoint']} ({s['model']}). Ticking this sends "
            "the PDF text there to read the headline and skills. Re-rank and "
            "connection notes already send your profile to this endpoint.")


def extract_profile(cfg: dict, text: str) -> tuple[str, list[str]]:
    prompt = PROMPT.format(max_skills=MAX_SKILLS, text=text[:MAX_CHARS])
    try:
        raw = llm.complete(cfg, prompt, fmt="json", options={"temperature": 0})
    except (llm.LLMError, OSError) as e:
        raise ProfileError(f"LLM unreachable, PDF not imported: {e}") from e
    data = parse_json_object(llm.strip_think(raw))
    if data is None:
        raise ProfileError("LLM reply had no JSON object, PDF not imported")

    headline = str(data.get("headline") or "").strip()[:MAX_HEADLINE]
    seen: set[str] = set()
    skills: list[str] = []
    for item in data.get("skills") or []:
        name = str(item).strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            skills.append(name)
    return headline, skills[:MAX_SKILLS]
