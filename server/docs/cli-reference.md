# CLI reference

[← Docs home](README.md)

Everything the web UI does is also available from the terminal. All three
tools share the same `state.db`, so you can mix and match freely.

- [`queue_agent.py`](#queue_agentpy) — build the daily queue
- [`tracker.py`](#trackerpy) — log and track outreach
- [`profile`](#profile) — import your résumé
- [`webapp`](#webapp) — the web UI

---

## queue_agent.py

Build today's queue: fetch, score, filter, dedupe, and emit.

```bash
uv run queue_agent.py [--notes] [--dry-run] [--stats] [-n N]
```

| Flag | Effect |
| --- | --- |
| `--notes` | Also draft a sub-200-char connection note per target via Ollama. |
| `--dry-run` | Print the queue but persist nothing (no `state.db` writes, no file). |
| `--stats` | Print pipeline stats (jobs seen, companies queued, most-queued) and exit. |
| `-n N` | Override `[targets] per_day` for this run. |

On a normal run it prints the queue, writes `queues/<date>.md`, and records
state. Examples:

```bash
uv run queue_agent.py                # today's queue, persisted
uv run queue_agent.py --notes        # ...with drafted connection notes
uv run queue_agent.py -n 5 --dry-run # preview 5 targets, change nothing
uv run queue_agent.py --stats        # just the numbers
```

A dead job board logs a warning and is skipped — it never kills the run.

---

## tracker.py

Log every touchpoint; never lose a follow-up.

```bash
uv run tracker.py add <company> [--person NAME] [--action A] [--note TEXT] [--followup DAYS]
uv run tracker.py due
uv run tracker.py done <id>
uv run tracker.py board
uv run tracker.py history <company>
```

**Actions** (the funnel, in order):
`visited`, `connected`, `messaged`, `replied`, `meeting`, `applied`,
`rejected`, `offer`. Default is `visited`.

| Command | What it does |
| --- | --- |
| `add` | Log an interaction. `--followup DAYS` schedules a follow-up. |
| `due` | List follow-ups due or overdue. |
| `done <id>` | Close a follow-up by its id (shown in `due`). |
| `board` | Pipeline overview — each company by its furthest stage. |
| `history <company>` | Full timeline for one company. |

**Company name resolution:** names resolve by prefix when unambiguous —
`Acme` becomes `Acme Corp` if that's the only match. Examples:

```bash
uv run tracker.py add "Acme Corp" --person "Jane Doe" --action connected --followup 5
uv run tracker.py add Acme --action replied --note "asked for my CV" --followup 2
uv run tracker.py due
uv run tracker.py done 3
uv run tracker.py board
uv run tracker.py history Acme
```

---

## profile

Import your LinkedIn résumé so the queue ranks by real fit and notes reference
your actual experience.

```bash
uv run -m profile import <export.zip>
uv run -m profile import <cv.pdf> [--llm]   # --llm: LLM extracts headline + skills
uv run -m profile show
```

| Command | What it does |
| --- | --- |
| `import <export.zip>` | Read a LinkedIn data-export ZIP from local disk, build a full profile (every position, untruncated), and store it in `state.db`. |
| `show` | Print the stored profile — headline, skills, positions, import date. |

```bash
uv run -m profile import ~/Downloads/Complete_LinkedInDataExport.zip
uv run -m profile show
```

The ZIP is read locally only — nothing is sent to LinkedIn. Where to get it
and what it changes: [Résumé matching](resume-matching.md).

---

## webapp

Serve the local web UI.

```bash
uv run -m webapp
```

Binds to `[web] host`:`[web] port` (default `127.0.0.1:3000`). Full tour:
[Web UI guide](web-ui.md).

---

See also: [Configuration](configuration.md) for every setting these tools read.
