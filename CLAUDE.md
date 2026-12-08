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
af guide [--root DIR] [--json]              # workflow routing (PKG → USR → PRJ)
af plan SOP_ID [...] [--root DIR] [--json]  # LLM-optimized workflow checklist from SOPs
af plan --human SOP_ID [...]                # human-readable checklist
af plan --task "DESC" [SOP_ID ...]          # auto-compose SOPs via Task tags
af setup                                    # suggested prompts for agent config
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
│   ├── guide_cmd.py    # workflow routing (layered PKG→USR→PRJ)
│   ├── index_cmd.py    # regenerate document index (COR-0002 compliant)
│   ├── issue_cmd.py    # af issue lint (TBD-phrase + COR-1501 blueprint-structure checks)
│   ├── list_cmd.py     # list + filtering + --json
│   ├── log_cmd.py          # af log activity-ledger writer
│   ├── log_archive_cmd.py  # af log-archive closed-day archival
│   ├── log_validate_cmd.py # af log-validate schema checker
│   ├── plan_cmd.py     # workflow checklist from SOPs (text/JSON/todo/graph modes)
│   ├── projects_cmd.py # af projects — list/prune the Project SOP Registry (FXA-2330)
│   ├── read_cmd.py     # read + --json
│   ├── register_cmd.py # af register — explicit registry upsert (FXA-2330)
│   ├── search_cmd.py   # content search
│   ├── setup_cmd.py    # agent configuration prompts
│   ├── skill_cmd.py    # skill document discovery/read
│   ├── star_cmd.py     # star/starred/unstar bookmarks
│   ├── status_cmd.py   # summary counts + --json
│   ├── tag_cmd.py      # af tag ls/show/add/rm/vocab — tag management (list, filter, write, custom vocab)
│   ├── update_cmd.py   # metadata/history/rename updates; --spec FILE
│   ├── validate_cmd.py # metadata + status + SOP section validation; unknown-TYPE warnings
│   └── where_cmd.py    # find absolute file path of a document (--json)
├── core/
│   ├── activity_log.py    # activity-ledger schema, writer, reader, archive, Evolve signals
│   ├── agent_helpers.py   # af agent engine: env gate, helper loading, script exec
│   ├── ascii_graph.py     # flat ASCII workflow graph renderer
│   ├── branch_geometry.py # pure branch-layout geometry (wcwidth)
│   ├── branch_layout.py   # branch-group discovery (consumed by renderers for lane layout)
│   ├── compose.py         # af plan --task auto-composition; raises CompositionError
│   ├── dag_graph.py       # nested phase-box DAG renderer
│   ├── document.py        # Document dataclass, FILENAME_PATTERN
│   ├── fsmode.py          # resolve_write_mode() — shared atomic-write mode resolution (FXA-274)
│   ├── mermaid.py         # Mermaid diagram renderer
│   ├── normalize.py       # slugify(), sort_metadata(), normalize_date(), strip_trailing_whitespace()
│   ├── parser.py          # parse_metadata(), render_document(), extract_section(), fence-state iterator
│   ├── phases.py          # PhaseDict/StepDict typed shapes
│   ├── preferences.py     # ~/.alfred preferences store (star bookmarks + custom_tags)
│   ├── projects.py        # projects.json loader + resolve_subproject() (FXA-2314)
│   ├── references.py      # PREFIX-ACID reference extraction + dangling-reference detection (af validate warnings)
│   ├── registry.py        # Project SOP Registry (USR-9000) parse/upsert/prune (FXA-2330)
│   ├── routing.py         # routing-document detection (shared by guide + export)
│   ├── scanner.py         # scan_documents(), find_document(), layer validation
│   ├── schema.py          # DocType/DocRole enums, ALLOWED_STATUSES, REQUIRED_METADATA/SECTIONS
│   ├── skills.py          # skill document discovery
│   ├── source.py          # Source type, SOURCE_LABELS, SOURCE_ORDER
│   ├── steps.py           # shared step parsing (flush-left + fence-aware + heading-form preference)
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

# Alfred ops (project documents — in top-level rules/)
af guide --root /Users/frank/Projects/alfred
af validate --root /Users/frank/Projects/alfred
af list --root /Users/frank/Projects/alfred
```

## Key Design Patterns

- **scan_or_fail(ctx)** / **find_or_fail(docs, id)** — all commands use these helpers from `_helpers.py`
- **LazyGroup** — cli.py imports zero command modules at startup; all loaded on demand via `importlib`
- **core/ is framework-agnostic** — no Click imports in `core/` (enforced by `tests/test_architecture.py`); domain exceptions (`CompositionError`, scanner errors) convert to `ClickException` at the commands boundary
- **Atomic writes** — `update_cmd` uses tempfile + os.replace for safe file updates
- **extract_section(body, heading)** — fence-aware section extraction in `parser.py` (CHG-2294)
- **Docs drift guards** — `tests/test_docs_drift.py` pins this file's command list and module inventory to the code

## Key COR SOPs (PKG layer)

| SOP | Purpose |
|-----|---------|
| COR-1103 | Workflow Routing — intent-based router + golden rules |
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
af list --type PRP --root /Users/frank/Projects/alfred
```

## Workflow

- **Session start:** Run COR-1208 (Session Startup Sanity Check — `pwd`, `git status`/`log`, smoke test, load tracker, surface anomalies) before anything else. Then `af guide --root /Users/frank/Projects/alfred`. Smoke for this project: `.venv/bin/pytest -v --tb=short` and `af validate --root /Users/frank/Projects/alfred`.
- **Before every task:** Declare the active SOP per COR-1402 as the **first line of every reply** (including quick chat answers — use the no-formal-SOP form `📋 COR-1402 Declare Active Process → no formal task SOP` when nothing else applies). Never skip it because a task is short.
- **Workflow checklist:** `af plan <SOP_IDs>` (LLM-optimized, follow each phase)
- **First time:** `af setup` (suggested prompts for agent config)
- **Workflow branches:** SOPs can declare `Workflow branches:` metadata to express branching task flows (e.g., "do EITHER A or B"). `af plan --graph` renders these as ASCII/Mermaid branch diagrams. Branch targets use step indices; sub-steps use `{phase}.{step}{letter}` notation (e.g., `3.1a`).
- **Routing:** COR-1103 (PKG) → ALF-2207 (USR) → FXA-2125 (PRJ)
- All code changes: implement via a single subagent (the `coder` agent), then review via the trinity panel — GLM + DeepSeek + MiniMax (3 independent reviewers). See FXA-2100.
- TDD mandatory: COR-1500 (Red-Green-Refactor)
- Code review: COR-1602 + COR-1608/1609/1610 rubrics + COR-1611 calibration (all three reviewers >= 9.0 to pass; Leader may arbitrate severity per COR-1621)
- PR review loop: use COR-1615 to match GitHub App reviews to the current head, COR-1612 to process actionable comments, and COR-1623 for operator-specified PR/thread verification. For repo-level scan/watch requests, use FXA-1623 to discover candidate PRs and delegate thread decisions back to COR-1623.
- Release: FXA-2102 SOP + FXA-2136 README check (GitHub Actions → PyPI)
- Documents: always `af create`, never manual files
- Documents live in top-level `rules/` (PRJ layer)
- To render Markdown documents to HTML, use external tool marky (`marky doc.md --diagrams`); Alfred no longer includes built-in rendering.
