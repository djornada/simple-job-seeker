# Requirements

Python 3.11+ and [uv](https://docs.astral.sh/uv/). Stdlib only, except
`pypdf` for PDF résumé import; `uv run` installs it into `server/.venv` on
first use (or run `uv sync` up front).
Optional: an LLM for `--notes`, résumé fit and keyword checks — a local
[Ollama](https://ollama.com) by default, or any OpenAI-compatible endpoint
(see `[llm]` in [Configuration](docs/configuration.md#llm)).

To use Ollama, install it from [ollama.com](https://ollama.com), pull a model
that fits your GPU (`ollama pull qwen3:8b`), and set `model` under `[ollama]`
in `config.toml` to match.

## Quick start

```sh
cd server
$EDITOR config.toml          # your roles, stack and languages (see Configuration)
uv run queue_agent.py       # build today's queue
uv run -m webapp            # local web UI at http://127.0.0.1:3000
```

Both share the same `state.db`. Import your LinkedIn export on the web UI's
`/profile` page to turn on résumé-fit scoring. To run the server under Docker
or tmuxinator instead, see the [root README](../README.md#quick-start). A
guided first run is in [Getting started](docs/getting-started.md).

## Configuration

Everything lives in one file, **`config.toml`**, read fresh on every
run: edit it and the next build or page reload picks it up. It ships tuned
for a senior full-stack profile hiring from Brazil, so make it yours first:

1. **`[filters]`**: the roles (`role_keywords`, matched against the title)
   and stack (`stack_keywords`) you want, what to drop
   (`exclude_keywords`), and `brazil_friendly_only = false` if you're not
   hiring from Brazil.
2. **`[gates]`**: the languages you work in, with your level, plus the
   citizenship and region phrases that rule a posting out for you.
3. **`[sources]`**: the search terms sent to each job board.

| Section                           | What it controls                                                                                                                          |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `[targets]`                       | Queue size, company cooldown, and which LinkedIn people searches each card gets (recruiters, EMs…)                                        |
| `[sources]`                       | Job boards to pull from (RemoteOK, Remotive, HN "Who is hiring?", freehire.me) and their search terms                   |
| `[filters]`                       | Keyword scoring: a role keyword must match the title, stack keywords add points, exclude keywords reject; Brazil-friendly location filter |
| `[gates]`                         | Rejects postings you can't be hired for — required languages, citizenship or clearance, region-only — before any LLM call                 |
| `[resume]` / `[resume.weights]`   | Résumé-fit re-rank: how many jobs the LLM judges, the score cut, your career goals, the weight of each fit dimension                      |
| `[keywords.aliases]`              | Skill spellings to merge (`k8s` → `kubernetes`) for skill gaps and keyword checks                                                         |
| `[expiry]`                        | Limits for `queue_agent.py --recheck`, which marks taken-down postings expired                                                            |
| `[applications]`                  | When a tracked application is due a follow-up, or gets offered as `no_response`                                                           |
| `[web]`                           | Web UI bind address and port — keep `127.0.0.1`                                                                                           |
| `[llm]` / `[ollama]` / `[openai]` | LLM backend for notes, résumé fit and keyword checks: a local Ollama (default) or any OpenAI-compatible endpoint                          |
| `[extension]`                     | The token that turns on the Chrome extension's `/api/rate` endpoint                                                                       |

Every key, with defaults: [Configuration](docs/configuration.md).

API keys never go in `config.toml` (it's committed). Put them in
**`.env`** (gitignored), e.g. `NVIDIA_API_KEY="nvapi-..."` when
`[llm].provider = "openai"`.

## Usage

```sh
uv run queue_agent.py             # build today's queue
uv run queue_agent.py --notes     # + draft <200 char connection notes (Ollama)
uv run queue_agent.py -n 5        # smaller queue
uv run queue_agent.py --dry-run   # preview without saving state
uv run queue_agent.py --stats     # pipeline stats
uv run queue_agent.py --recheck   # mark archived postings that were taken down
```

Each run:

1. Fetches RemoteOK (JSON API), Remotive (API),
   HN "Who is hiring?" and freehire.me (one API over ~50 ATS boards)
2. Scores jobs: role keyword in title required; stack keywords add points
3. Drops non-Brazil-friendly locations (`brazil_friendly_only`) and,
   with `[gates]` set, postings you can't be hired for (language,
   citizenship, region-only)
4. Skips jobs already seen and companies queued in the last 30 days (SQLite)
   and, with a résumé imported, has the LLM judge the shortlist's fit (see
   "Résumé fit" under Tuning)
5. Prints the queue and saves it to `queues/YYYY-MM-DD.md`
6. Archives each queued job's full posting text in `state.db`, so it
   survives the post being taken down. The web UI's queue cards link to
   it as "saved posting" (`/posting?uid=…`).

Per target you get: the job post, a LinkedIn people-search link for each role
in `people_roles`, and a Google x-ray search as fallback.

## Daily routine (~5 min)

1. Run the script (or read the file cron generated, see below)
2. For each company: open the recruiter/EM search, visit 2–3 profiles
3. Send 1–2 connection requests with a short note
4. Done. Consistency > volume.

## Tracker

`tracker.py` shares `state.db` with the queue agent. Log every touchpoint,
never lose a follow-up:

```sh
uv run tracker.py add "Acme Corp" --person "Jane Doe" --action connected --followup 5
uv run tracker.py add acme --action replied --note "asked for CV" --followup 2
uv run tracker.py due          # follow-ups due or overdue
uv run tracker.py done 3       # close follow-up #3
uv run tracker.py board        # pipeline by latest stage
uv run tracker.py history acme # full timeline for one company
```

Actions: `visited`, `connected`, `messaged`, `replied`, `meeting`,
`applied`, `rejected`, `offer`, `interview`, `no_response`, `withdrawn`,
`declined`, `hired`. Company names resolve by prefix when unambiguous, so
`acme` finds "acme corp".

### Applications

Track each role you applied to, with a status, and get nudged when one
goes quiet. Nothing is ever sent for you: a follow-up is something you
write yourself, then record.

```sh
uv run tracker.py apply acme "Senior Frontend Engineer" --url https://...
uv run tracker.py move 3 interview --note "call with the EM on Tuesday"
uv run tracker.py followup 3   # you followed up: resets the quiet clock
uv run tracker.py apps         # open applications (--all: finals too)
uv run tracker.py stale        # quiet long enough to follow up
uv run tracker.py sweep        # quiet too long → no_response (asks y/N)
```

- Statuses: open `applied → interview → offer`, forward only; final
  `hired`, `rejected`, `no_response`, `withdrawn`, `declined`. `move
--force` allows anything else (going backwards, reopening a final one).
- One application per company + role. Every status change and follow-up
  is also logged as an outreach action, so `board`, `history` and the web
  UI's `/board` and `/stats` include it.
- Stale rules live in `config.toml`'s `[applications]`. "Quiet" counts
  days since the last status change or follow-up:
  - `followup_after_days` (10): `stale` and the web UI's Board suggest a
    follow-up…
  - `max_followups` (2): …until you've recorded this many.
  - `no_response_after_days` (60): `sweep` offers to close it as
    `no_response`, and only moves anything after you confirm.

In the web UI: an **I applied** button on each queue card creates the
application from that job (company, title, URL). `/applications` lists
them by status, with forms to move one along or record a follow-up, plus
a form for roles you applied to outside the queue. Board's due section
lists quiet applications and the two-step no-response sweep, and they
count toward the Board tab's badge.

Suggested habit: after the daily queue routine, one `tracker.py add` per
connection sent (with `--followup 5`), and `tracker.py due` every morning.

## Cron

```cron
# weekdays at 8:30
30 8 * * 1-5 cd /path/to/simple-job-seeker/server && uv run queue_agent.py > /dev/null 2>> cron.log
# daily at 7:00: re-check archived postings, mark the ones taken down
0 7 * * * cd /path/to/simple-job-seeker/server && uv run queue_agent.py --recheck >> cron.log 2>&1
```

Cron's `PATH` is minimal; if `uv` isn't found, use its full path
(`which uv`, often `~/.local/bin/uv`).

The queue lands in `queues/` either way, so you can read it whenever.

`--recheck` re-visits archived postings on their own boards (never
LinkedIn: those are skipped without a request, and a board redirect to
LinkedIn isn't followed), one second apart. A 404/410 marks the posting
expired; HN asks Algolia whether the comment still exists. Anything else (403, 5xx, timeouts)
just records the check. Expired jobs get an "expired" chip on queue cards,
the saved posting and `/applications`, and sort last on the queue page.

## Tuning

Everything lives in `config.toml`; API keys go in `.env`. The
[Configuration](#configuration) section above says what each section
controls, and [docs/configuration.md](docs/configuration.md) lists every key
and default.

### Résumé fit

Once you've imported your LinkedIn export (`/profile` page or
`uv run -m profile import <export.zip>`), the LLM scores each shortlisted
job 0–100 on four dimensions: **skills**, **experience**, **culture** and
**career**, and lists up to 3 strengths, 3 gaps and 5 missing skills. The
overall score is their weighted average, computed by the pipeline rather
than the model, with weights from `[resume.weights]`. How many jobs get
judged and where the cut is: `[resume]` in
[Configuration](docs/configuration.md#resume).

Queue cards show the verdict chip, and **fit breakdown** expands the
per-dimension scores, strengths, gaps and missing skills; the markdown
queue lists the same. Missing skills add up across postings in the Stats
tab's [skill gaps](docs/web-ui.md#skill-gaps), and **Check keywords** on a
card compares one posting against your profile
([Résumé matching](docs/resume-matching.md#4-keyword-coverage-per-posting)).

## Extending

- **New job board:** add a module to `sources/` with a
  `fetch(cfg) -> list[Job]`, register it in `REGISTRY` in
  `sources/__init__.py`, and add its name to `[sources] enabled`. Add it to
  `LIVENESS` too (`http_is_live`, or its own `is_live(url)`), or
  `--recheck` never checks its postings. See
  [Architecture → Sources](docs/architecture.md#sources).
- **Different model:** any OpenAI-compatible endpoint is config only:
  `[llm].provider = "openai"` plus `[openai]`, with the key in `.env` (see
  [Configuration](docs/configuration.md#openai)). For a provider that isn't
  OpenAI-compatible, add a module to `llm/` with the same `settings()`,
  `complete()` and `generate()` as `llm/ollama.py` and select it in
  `llm/__init__.py`'s `_backend()`. The web UI's **LLM** tab tests whichever
  one is configured.
- **Your own tables:** `state.db` is plain SQLite, and `db/` owns the
  schema, one module per concern. Add a module there for anything you want
  to track alongside the pipeline's tables.

## Documentation

| Doc                                        | What's in it                                                  |
| ------------------------------------------ | ------------------------------------------------------------- |
| [Getting started](docs/getting-started.md) | Requirements, setup, a guided first run                       |
| [Concepts](docs/concepts.md)               | The mental model: queue, targets, the checkbox, the pipeline  |
| [Web UI guide](docs/web-ui.md)             | The web UI, page by page                                      |
| [CLI reference](docs/cli-reference.md)     | Commands and flags: `queue_agent.py`, `tracker.py`, `profile` |
| [Résumé matching](docs/resume-matching.md) | How résumé fit and keyword coverage work                      |
| [Configuration](docs/configuration.md)     | Every setting in `config.toml`                                |
| [Architecture](docs/architecture.md)       | Components, data model, sources, privacy design               |
