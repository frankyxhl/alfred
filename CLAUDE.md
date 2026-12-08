# CLAUDE.md — Alfred: Agent Runbook (af CLI)

## Project

- **Package:** fx-alfred (version: `af --version` / `pyproject.toml`)
- **Description:** Alfred — Agent Runbook: workflow routing, SOP checklists, and document management
- **Language:** Python 3.10+, Click 8.0+
- **Entry point:** `af = fx_alfred.cli:cli`
- **Source:** `src/fx_alfred/`
- **Tests:** `tests/` (pytest)

## Commands

```
af guide [--root DIR] [--json] [--brief] [--content]   # workflow routing (PKG → USR → PRJ); --brief = routing lines only, --content = full text with --json
af plan SOP_ID [...] [--root DIR] [--json] [--ceremony]  # LLM-optimized workflow checklist from SOPs; exits 1 when every SOP yields an empty checklist
af plan --human SOP_ID [...]                # human-readable checklist
af plan --task "DESC" [SOP_ID ...]          # auto-compose SOPs via Task tags
af setup                                    # suggested agent bootstrap prompt (af guide / af list / af read / af validate)
af list [--type TYPE] [--prefix PREFIX] [--source SOURCE] [--tag TAG] [--json]
af read IDENTIFIER [--json]                 # read by PREFIX-ACID or ACID only
af create [TYPE] --prefix PREFIX [--acid ACID|--area AREA] --title TITLE [--layer project|user] [--subdir] [--spec FILE] [--dry-run]
af update IDENTIFIER [--status] [--field KEY VALUE] [--history TEXT] [--by TEXT] [--title TEXT] [--dry-run] [-y] [--spec FILE]
af where IDENTIFIER [--json]               # print absolute file path of a document
af fmt [DOC_IDS...] [--write] [--check]     # format documents to canonical style
af search PATTERN [--json]                  # case-insensitive content search
af validate [--root DIR] [--json]           # structural checks; warns on unknown TYPE codes
af tag ls [--json]                           # list all distinct tags with counts
af tag show NAME [--json]                    # list docs carrying a given tag
af tag add ID TAG...                         # add one or more tags to a document
af tag rm ID TAG...                          # remove one or more tags from a document
af status [--json]                          # document counts by source/type/prefix
af register [--root] [--json]              # upsert this project into the USR-9000 Project SOP Registry
af projects [--json] [--prune]             # list/prune the machine-wide Project SOP Registry
af index                                    # regenerate PRJ layer index
af changelog                                # show version changelog
af export [IDS...] [--type/--prefix/--source/--tag/--status] [--all] [--list] [-o FILE]  # single-file runbook (zero-install hand-off)
af star ID / af starred / af unstar ID      # bookmark documents
af skill list [--json]                      # list explicit skill documents
af skill read ID [--json]                   # read a skill document
af issue lint BODY_FILE|-                   # pre-creation GitHub issue body lint
af agent call HELPER [--arg k=v ...] [--json]  # PRJ/USR helper exec (needs ALFRED_AGENT_TOOLS=1)
af agent run SCRIPT [--json]                # run script via current interpreter (same gate)
af log SUMMARY [--ref ID ...]               # append an activity-ledger row
af log-validate [PATH]                      # validate activity-ledger JSONL / archive.zip
af log-archive [--force]                    # archive closed-day activity logs
```

## Architecture

```
src/fx_alfred/
├── cli.py              # LazyGroup entry point (zero eager imports)
├── lazy.py             # LazyGroup class (importlib on demand)
├── context.py          # --root option, get_root()
├── commands/
│   ├── _helpers.py     # scan_or_fail(), find_or_fail(), atomic_write()
│   ├── agent_cmd.py    # af agent call/run (env-gated helper + script execution)
│   ├── changelog_cmd.py
│   ├── create_cmd.py   # create from template or spec
│   ├── export_cmd.py   # af export — single-file runbook for zero-install consumption
│   ├── fmt_cmd.py      # format to canonical style (metadata order, whitespace, table align)
│   ├── guide_cmd.py    # workflow routing (layered PKG→USR→PRJ); --brief, --json --content
│   ├── index_cmd.py    # regenerate document index (COR-0002 compliant)
│   ├── issue_cmd.py    # af issue lint (TBD-phrase + blueprint-structure checks)
│   ├── list_cmd.py     # list + filtering + --json
│   ├── log_cmd.py          # af log activity-ledger writer
│   ├── log_archive_cmd.py  # af log-archive closed-day archival
│   ├── log_validate_cmd.py # af log-validate schema checker
│   ├── plan_cmd.py     # workflow checklist from SOPs (text/JSON/todo/graph modes); --ceremony is opt-in
│   ├── projects_cmd.py # af projects — list/prune the Project SOP Registry (FXA-2330)
│   ├── read_cmd.py     # read + --json
│   ├── register_cmd.py # af register — explicit registry upsert (FXA-2330)
│   ├── search_cmd.py   # content search
│   ├── setup_cmd.py    # agent bootstrap prompt (af guide / af list / af read / af validate)
│   ├── skill_cmd.py    # skill document discovery/read
│   ├── star_cmd.py     # star/starred/unstar bookmarks
│   ├── status_cmd.py   # summary counts + --json
│   ├── tag_cmd.py      # af tag ls/show/add/rm/vocab — tag management (list, filter, write, custom vocab)
│   ├── update_cmd.py   # metadata/history/rename updates; --spec FILE
│   ├── validate_cmd.py # metadata + status + SOP section validation; plan-ability, dangling-reference and unknown-TYPE warnings
│   └── where_cmd.py    # find absolute file path of a document (--json)
├── core/
│   ├── activity_log.py    # activity-ledger schema, writer, reader, archive, Evolve signals
│   ├── agent_helpers.py   # af agent engine: env gate, helper loading, script exec
│   ├── ascii_graph.py     # flat ASCII workflow graph renderer
│   ├── branch_geometry.py # pure branch-layout geometry (wcwidth)
│   ├── branch_layout.py   # branch-group discovery (consumed by renderers for lane layout)
│   ├── compose.py         # af plan --task auto-composition; raises CompositionError
│   ├── corpus.py          # single-read corpus loader (CorpusEntry, parse_related_ids, load_corpus)
│   ├── dag_graph.py       # nested phase-box DAG renderer
│   ├── document.py        # Document dataclass, FILENAME_PATTERN
│   ├── fsmode.py          # resolve_write_mode() — shared atomic-write mode resolution (FXA-274)
│   ├── mermaid.py         # Mermaid diagram renderer
│   ├── normalize.py       # slugify(), sort_metadata(), normalize_date(), strip_trailing_whitespace()
│   ├── parser.py          # parse_metadata(), render_document(), extract_section(), fence-state iterator
│   ├── phases.py          # PhaseDict/StepDict typed shapes
│   ├── preferences.py     # ~/.alfred preferences store (star bookmarks, custom_tags, ceremony / telemetry opt-ins)
│   ├── projects.py        # projects.json loader + resolve_subproject() (FXA-2314)
│   ├── references.py      # PREFIX-ACID reference extraction + dangling-reference detection (af validate warnings)
│   ├── registry.py        # Project SOP Registry (USR-9000) parse/upsert/prune (FXA-2330)
│   ├── routing.py         # routing-document detection + brief form (shared by guide + export)
│   ├── scanner.py         # scan_documents(), find_document(), layer validation
│   ├── schema.py          # DocType/DocRole enums, ALLOWED_STATUSES, REQUIRED_METADATA/SECTIONS
│   ├── skills.py          # skill document discovery
│   ├── source.py          # Source type, SOURCE_LABELS, SOURCE_ORDER
│   ├── steps.py           # shared step parsing (flush-left + fence-aware + heading-form preference) + empty-plan classifier
│   ├── vocab.py           # allowed_tags() — union of CONTROLLED_TAGS + user custom_tags (FXA-256)
│   └── workflow.py        # Workflow signature/loops/branches parsing + validation
├── rules/              # PKG layer (bundled COR-* documents, read-only)
└── templates/          # Document templates for af create (5W1H SOP template)
```

Top-level (outside the package): `skills/alfred/` — cross-platform agent-skill bundle that teaches Claude Code / Codex / Copilot / droid / opencode to drive the `af` CLI; one canonical `alfred-contract.md` + three native carriers kept in sync by `tests/test_agent_skill_drift.py`. See `skills/alfred/README.md` (FXA-2305).

## Three-Layer Document Model

| Layer | Location | Source | Writable |
|-------|----------|--------|----------|
| PKG | Bundled in package (`rules/`) | `pkg` | No |
| USR | `~/.alfred/` (recursive) | `usr` | Yes |
| PRJ | `./rules/` in project root | `prj` | Yes |

## Document Filename Format

```
<PREFIX>-<ACID>-<TYP>-<Title-With-Hyphens>.md
  FXA   -2134 -PRP -AF-Plan-Command-Workflow-Checklist.md
```

## Essential Commands

```bash
# Bootstrap (fresh checkout — creates .venv; required before any .venv/bin/* command below)
uv sync --extra dev

# Dev
.venv/bin/pytest -v --tb=short        # run tests (repo timeout = 60s/test — never run pytest without it)
.venv/bin/ruff check .                 # lint
.venv/bin/ruff format --check .        # format check
.venv/bin/pyright src/                 # type check

# Test discipline (hang guard — the 2026-09-01 3.5h freeze class):
# run any NEW test file in isolation with -x BEFORE the full suite
# (`.venv/bin/pytest -x -q tests/test_new_file.py`); never run pytest
# without the repo timeout (pyproject `timeout = 60`, thread method).

# Install (editable)
pip install -e .

# Alfred ops (project documents — in top-level rules/; run from the repo root)
af guide --root .
af validate --root .
af list --root .
```

## Key Design Patterns

- **scan_or_fail(ctx)** / **find_or_fail(docs, id)** — all commands use these helpers from `_helpers.py`
- **LazyGroup** — cli.py imports zero command modules at startup; all loaded on demand via `importlib`
- **core/ is framework-agnostic** — no Click imports in `core/` (enforced by `tests/test_architecture.py`); domain exceptions (`CompositionError`, scanner errors) convert to `ClickException` at the commands boundary
- **Atomic writes** — `update_cmd` uses tempfile + os.replace for safe file updates
- **extract_section(body, heading)** — fence-aware section extraction in `parser.py` (CHG-2294)
- **Empty plans are errors** — `af plan` exits 1 in text mode when every requested SOP yields zero checklist steps (JSON adds `warnings`); `af validate` warns for each SOP that cannot be planned
- **Dangling references** — `af validate` warns when a cited `PREFIX-ACID` does not exist in the corpus (`core/references.py`); bundled (PKG) SOPs report missing sections as warnings, USR/PRJ ones as errors
- **Session ceremony and telemetry are opt-in** — `af plan --ceremony` (or `ceremony: true` in `~/.alfred/preferences.yaml`) adds the active-process declaration rule; `guide` and `plan` write usage rows to `~/.alfred/logs/` only with `telemetry: true`. `af log` always writes.
- **Docs drift guards** — `tests/test_docs_drift.py` pins this file's command list and module inventory to the code

## Key COR SOPs (PKG layer)

Pointers, not a per-session checklist: the router (COR-1103) names the task each SOP fits.

| SOP | Purpose |
|-----|---------|
| COR-1103 | Workflow Routing — compact intent-to-SOP router (under 8 KB) |
| COR-0002 | Document Format Contract — metadata rules, status values |
| COR-1102 | Create Proposal (PRP lifecycle) |
| COR-1101 | Submit Change Request (CHG) |
| COR-1500 | TDD Development Workflow |
| COR-1602 | Multi-Model Parallel Review |
| COR-1612 | Respond To PR Review Comments |
| COR-1615 | GitHub App PR Review Bot Loop |
| COR-1608/1609/1610 | Review Scoring (PRP/CHG/Code rubrics) |
| COR-1611 | Reviewer Calibration Guide |
| COR-1613 | Council Review — decision-mechanism contract for multi-reviewer negotiation |
| COR-1623 | PR Review Thread Verification — verify unresolved PR threads against exact PR head source content |
| COR-1503 | Diagnose Feedback Loop — 6-phase bug/perf diagnosis with enforcement gates |

## Active PRPs

Static tables drift (a previous revision listed a PRP that no longer exists). Query live instead:

```bash
af list --type PRP --root .
```

## Workflow

Hybrid model: `af` and its documents are the runbook. Follow a SOP when the task calls for it — none is a per-session or per-reply ritual.

- **Session start:** run `af guide` (or `af guide --brief` for the routing lines only) and follow what it routes to. A plain `git status` and `git log` is enough orientation.
- **Before a task:** when the routing names a SOP for it, run `af plan <SOP_IDs>` and work through the checklist. `af plan` exits 1 when every requested SOP yields an empty checklist — then `af read <SOP_ID>` instead of improvising.
- **First time:** `af setup` (suggested prompts for agent config)
- **Workflow branches:** SOPs can declare `Workflow branches:` metadata to express branching task flows (e.g., "do EITHER A or B"). `af plan --graph` renders these as ASCII/Mermaid branch diagrams. Branch targets use step indices; sub-steps use `{phase}.{step}{letter}` notation (e.g., `3.1a`).
- **Routing:** COR-1103 (PKG) → USR routing document (if any) → PRJ routing document (if any); `af guide` prints the active one per layer
- **TDD for code changes:** COR-1500 (Red-Green-Refactor)
- **Code review (when asked for):** score with the COR-1608/1609/1610 rubrics and COR-1611 calibration; a multi-model panel (FXA-2100) is one option, not a requirement
- **Review loops are project policy:** COR-1602, COR-1615 and COR-1612 apply when the repository runs that loop — follow the one its routing names. For a repo-level PR scan/watch request, FXA-1623 → COR-1623.
- **Smoke test (when you need confidence before a commit):** `.venv/bin/pytest -q` and `af validate --root .` (warnings do not fail the run)
- **Release:** FXA-2102 SOP + FXA-2136 README check (GitHub Actions → PyPI)
- **Documents:** always `af create`, never manual files
- **Documents live in top-level `rules/` (PRJ layer)
- **Opt-in ceremony:** `af plan --ceremony` (or `ceremony: true` in `~/.alfred/preferences.yaml`) adds the active-process declaration rule; off by default
- To render Markdown documents to HTML, use external tool marky (`marky doc.md --diagrams`); Alfred no longer includes built-in rendering.
