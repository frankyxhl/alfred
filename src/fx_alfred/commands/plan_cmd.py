"""Generate workflow checklist from SOPs (FXA-2134)."""

from __future__ import annotations

from dataclasses import dataclass

import click

from fx_alfred.commands._helpers import (
    ExitCodeError,
    emit_json,
    find_or_fail,
    scan_or_fail,
)
from fx_alfred.context import root_option
from fx_alfred.core.activity_log import append_usage_event
from fx_alfred.core.document import Document
from fx_alfred.core.parser import (
    MalformedDocumentError,
    ParsedDocument,
    extract_section,
    parse_metadata,
)
from fx_alfred.core.ascii_graph import render_ascii
from fx_alfred.core.dag_graph import render_dag
from fx_alfred.core.compose import (
    CompositionError,
    bigrams,
    resolve_sops_from_task,
    tokenize,
    tokenize_ordered,
)
from fx_alfred.core.mermaid import render_mermaid
from fx_alfred.core.phases import PhaseDict
from fx_alfred.core.preferences import CEREMONY_PREFERENCE, PreferencesError
from fx_alfred.core.preferences import load_bool_preference
from fx_alfred.core.schema import TASK_TAGS
from fx_alfred.core.skills import list_skills
from fx_alfred.core.workflow import (
    BranchSignature,
    LoopSignature,
    WorkflowEdge,
    WorkflowSignature,
    _BRANCHES_RENDERER_READY,
    check_composition,
    has_workflow_branches_field,
    parse_workflow_branches,
    parse_workflow_loops,
    parse_workflow_signature,
    validate_workflow_signature,
)

# Heading search order for step extraction — authoritative list lives in
# ``core.steps._STEP_HEADINGS`` (shared with validate_cmd D3, PR #59 P2).
# Re-exported here for existing call sites inside this module.
from fx_alfred.core.steps import _STEP_HEADINGS  # noqa: E402, F401

# One composed plan phase: (sop_id, doc, parsed, workflow signature, loops).
# Shared by collection, validation, and all three emitters (CHG-2302).
_PhaseInfo = tuple[
    str, Document, ParsedDocument, "WorkflowSignature | None", list[LoopSignature]
]
_SkippedInfo = dict[str, str]
_SopMetadata = tuple[Document, frozenset[str], bool]


def _gather_all_sops(
    docs: list[Document],
) -> list[_SopMetadata]:
    """Gather all SOPs with their task tags and always-included status.

    Returns list of (Document, task_tags_frozenset, always_included_bool).
    """
    result: list[tuple[Document, frozenset[str], bool]] = []

    for doc in docs:
        if doc.type_code != "SOP":
            continue

        try:
            content = doc.resolve_resource().read_text(encoding="utf-8")
            parsed = parse_metadata(content)
        except (OSError, MalformedDocumentError):
            continue

        # Extract Task tags
        task_tags: frozenset[str] = frozenset()
        field_map = {mf.key: mf.value for mf in parsed.metadata_fields}
        raw_tags = field_map.get(TASK_TAGS)
        if raw_tags:
            # Parse tag list: "[tag1, tag2]" or "tag1, tag2"
            raw = raw_tags.strip()
            if raw.startswith("[") and raw.endswith("]"):
                raw = raw[1:-1]
            tags = [t.strip().lower() for t in raw.split(",") if t.strip()]
            task_tags = frozenset(tags)

        # Extract Always included
        always_included = False
        raw_always = field_map.get("Always included")
        if raw_always:
            always_included = raw_always.strip().lower() == "true"

        result.append((doc, task_tags, always_included))

    return result


def _task_requested_sop_ids(
    task_description: str,
    all_sops: list[_SopMetadata],
    positional_ids: tuple[str, ...],
) -> set[str]:
    """Return SOP IDs requested by user intent, excluding always-only injections."""
    probes = tokenize(task_description) | bigrams(tokenize_ordered(task_description))
    requested: set[str] = set()

    for doc, task_tags, _always_included in all_sops:
        doc_id = f"{doc.prefix}-{doc.acid}"
        if task_tags and task_tags & probes:
            requested.add(doc_id)

    if positional_ids:
        all_docs = [doc for doc, _, _ in all_sops]
        for positional_id in positional_ids:
            matches = [
                f"{doc.prefix}-{doc.acid}"
                for doc in all_docs
                if positional_id in {doc.acid, f"{doc.prefix}-{doc.acid}"}
            ]
            if len(matches) == 1:
                requested.add(matches[0])

    return requested


def _format_composed_from_header(provenance: dict[str, list[str]]) -> str:
    """Format the 'Composed from:' header with provenance markers.

    Markers: (always), (auto), (explicit).
    """
    parts: list[str] = []

    for doc_id in provenance.get("always", []):
        parts.append(f"{doc_id}(always)")
    for doc_id in provenance.get("explicit", []):
        parts.append(f"{doc_id}(explicit)")
    for doc_id in provenance.get("auto", []):
        parts.append(f"{doc_id}(auto)")

    return "Composed from: " + " → ".join(parts)


def _build_active_process_declarations(phase_info: list[_PhaseInfo]) -> list[dict]:
    """Build COR-1402 active-process declarations for each composed phase."""
    declarations: list[dict] = []
    for phase_num, (_sop_id, doc, _parsed, _sig, _loops) in enumerate(
        phase_info, start=1
    ):
        doc_id = f"{doc.prefix}-{doc.acid}"
        declaration = f"📋 {doc_id} {doc.title} ▶ Phase {phase_num}"
        declarations.append(
            {
                "phase": phase_num,
                "sop": doc_id,
                "title": doc.title,
                "declaration": declaration,
            }
        )
    return declarations


def _emit_active_process_text(phase_info: list[_PhaseInfo]) -> None:
    """Emit copyable COR-1402 declarations for text plan modes."""
    declarations = _build_active_process_declarations(phase_info)
    if not declarations:
        return
    click.echo("# Active Process — COR-1402")
    click.echo()
    for item in declarations:
        click.echo(f"- {item['declaration']}")
    click.echo()


_LLM_RULES_HEAD = """\
## RULES
- Complete each checkbox before moving to the next phase
"""
# Opt-in ceremony bullet: printed only with --ceremony / `ceremony: true`.
_CEREMONY_RULE = """\
- Declare the COR-1402 active-process line as the first line of EVERY reply — re-state it each turn (continuation, clarification, quick answers); use `📋 COR-1402 Declare Active Process → no formal task SOP` when no task SOP applies, and flag the gap (suggest creating an SOP); confirm SOPs used at completion
"""
_LLM_RULES_TAIL = """\
- ⚠️ marks hard stops — do not proceed until condition is met
- If stuck, ask one clarifying question before proceeding
"""
_LLM_RULES = _LLM_RULES_HEAD + _LLM_RULES_TAIL
_LLM_RULES_WITH_CEREMONY = _LLM_RULES_HEAD + _CEREMONY_RULE + _LLM_RULES_TAIL


@dataclass(frozen=True)
class _PlanOutput:
    """How a composed plan is rendered."""

    output_json: bool
    human: bool
    output_todo: bool
    output_graph: bool
    graph_format: str
    graph_layout: str
    with_skills: bool
    # Text modes only: print the COR-1402 "Active Process" header and rule.
    ceremony: bool = False


def _ceremony_enabled(flag: bool, output_json: bool) -> bool:
    """Text modes opt in through ``--ceremony`` or ``ceremony: true``.

    JSON output never carries the ceremony text, so the preference is not
    read there and a malformed preferences file cannot break a JSON plan.
    """
    if output_json:
        return False
    if flag:
        return True
    try:
        return load_bool_preference(CEREMONY_PREFERENCE)
    except PreferencesError as exc:
        raise click.ClickException(
            f"Cannot read the ceremony preference: {exc}"
        ) from exc


def _extract_steps_section(body: str) -> str | None:
    """Try each heading in order, return first match.

    Delegates to ``core.steps.extract_steps_section`` so validate D3 and
    plan rendering agree on the heading set (PR #59 Codex review P2).
    """
    from fx_alfred.core.steps import extract_steps_section

    return extract_steps_section(body)


def _parse_numbered_items(section_text: str) -> list[str]:
    """Extract numbered items from section text.

    Matches both ``1. text`` and ``### 1. text`` formats, plus ``3a. text``
    (FXA-2226 Path B sub-steps). Only flush-left, unfenced lines count
    (CHG-2294 R2): indented nested numbered items and numbered lines inside
    fenced code blocks are step-body content, not steps.
    """
    from fx_alfred.core.steps import iter_step_lines

    return [
        f"{index}{sub_branch or ''}. {text}"
        for index, sub_branch, text in iter_step_lines(section_text)
    ]


# _parse_steps_for_json relocated to fx_alfred.core.steps (FXA-2218 Commit 1);
# re-exported below for backward-compatible call sites in this module.
from fx_alfred.core.steps import _parse_steps_for_json  # noqa: E402, F401

# Shared empty-checklist classifier: af plan's gate and af validate's warning
# must name the same gap for the same SOP.
from fx_alfred.core.steps import empty_steps_reason  # noqa: E402


def _format_phase(
    heading: str,
    summary: str | None,
    body: str,
    summary_prefix: str,
    checkbox: str,
    state_line: str | None = None,
) -> str:
    """Format a single SOP phase.

    Parameters
    ----------
    heading:
        Pre-built heading line (e.g. ``## Phase 1: COR-1500 (TDD)``).
    summary:
        Raw "What Is It?" section text, or *None*.
    body:
        Full document body (used to extract Steps).
    summary_prefix:
        Prefix before first paragraph of summary (e.g. ``"What: "`` or ``""``).
    checkbox:
        Per-item checkbox prefix (e.g. ``"- [ ] "`` or ``"□ "``).
    state_line:
        Optional workflow state line (e.g. ``"State: x -> y"``).
    """
    lines: list[str] = [heading]

    if summary:
        first_para = summary.split("\n\n")[0].strip()
        lines.append(f"{summary_prefix}{first_para}")

    if state_line:
        lines.append(state_line)

    lines.append("")

    steps_section = _extract_steps_section(body)
    if steps_section is None:
        lines.append("(no Steps section found)")
    else:
        items = _parse_numbered_items(steps_section)
        if items:
            for item in items:
                lines.append(f"{checkbox}{item}")
        else:
            # Raw section text fallback
            lines.append(steps_section)

    return "\n".join(lines)


def _classify_step(
    step_idx: int,
    gate: bool,
    loop_to_steps: dict[int, LoopSignature],
    loop_from_steps: dict[int, LoopSignature],
) -> tuple[bool, LoopSignature | None, LoopSignature | None]:
    """Classify a step for gate and loop markers.

    Returns (is_gate, loop_to_signature_or_None, loop_from_signature_or_None).

    Gate and loop markers are INDEPENDENTLY COMPOSABLE — a step can be both
    a gate and a loop endpoint without losing either marker.

    When a step is both loop_to and loop_from (multi-loop edge case where
    the same step is the target of one loop and the source of another),
    loop_from takes precedence as it carries more information (the condition
    and back-reference).
    """
    loop_to_sig = loop_to_steps.get(step_idx)
    loop_from_sig = loop_from_steps.get(step_idx)
    return (gate, loop_to_sig, loop_from_sig)


def _apply_text_markers(
    text: str,
    gate: bool,
    loop_to_sig: LoopSignature | None,
    loop_from_sig: LoopSignature | None,
    phase_num: int,
) -> str:
    """Apply gate and loop markers to TODO item text.

    Markers are applied in this EXACT order (documented contract):
    1. If loop_to_sig: prepend "🔁 loop-start: " to text.
    2. If gate: prepend "⚠️ gate: " to text (after loop-start, so leftmost
       token is ⚠️ when both apply).
    3. If loop_from_sig: append " — 🔁 if {cond} → back to {phase}.{to} (max {N})"
       to text.

    A step that is gate AND loop-to AND loop-from renders:
    "⚠️ gate: 🔁 loop-start: <original> — 🔁 if cond → back to N.K (max 3)"
    """
    # 1. Loop-start prefix (loop target)
    if loop_to_sig:
        text = f"🔁 loop-start: {text}"

    # 2. Gate prefix
    if gate:
        text = f"⚠️ gate: {text}"

    # 3. Loop-back suffix (loop source)
    if loop_from_sig:
        # For cross-SOP loops, `to_step` is already "PREFIX-ACID.step"; intra-SOP
        # stays `{phase}.{step}` (FXA-2218 Commit 4 output contract).
        if isinstance(loop_from_sig.to_step, int):
            target_ref = f"{phase_num}.{loop_from_sig.to_step}"
        else:
            target_ref = loop_from_sig.to_step
        text = f"{text} — 🔁 if {loop_from_sig.condition} → back to {target_ref} (max {loop_from_sig.max_iterations})"

    return text


@dataclass(frozen=True)
class _TodoEntry:
    """One classified TODO step — the single source both todo renderers
    (text lines and JSON dicts) derive from (CHG-2302)."""

    dotted: str  # "2.3" / "2.3a" (FXA-2226 Path B sub-step suffix) / "2.1" fallback
    text: str  # step text without markers; fallback message for fallback entries
    gate: bool
    loop_to_sig: LoopSignature | None
    loop_from_sig: LoopSignature | None


def _classify_todo_entries(
    phase_num: int,
    body: str,
    loops: list[LoopSignature],
) -> list[_TodoEntry]:
    """Extract and classify a phase's TODO entries.

    Shared by `_build_todo_items` (text) and `_build_todo_json` (JSON) —
    section extraction, fallback handling, loop-map building, and per-step
    classification previously lived verbatim in both (CHG-2302).

    Fallback entries (no Steps section / no parsed steps) take the uniform
    path: gate=False and no loop signatures, so marker application is a
    no-op on them.
    """
    steps_section = _extract_steps_section(body)
    if steps_section is None:
        return [
            _TodoEntry(f"{phase_num}.1", "(no Steps section found)", False, None, None)
        ]

    steps = _parse_steps_for_json(steps_section)
    if not steps:
        # Raw section text fallback
        return [_TodoEntry(f"{phase_num}.1", steps_section.strip(), False, None, None)]

    loop_to_steps = {
        loop.to_step: loop for loop in loops if isinstance(loop.to_step, int)
    }
    loop_from_steps = {loop.from_step: loop for loop in loops}

    entries: list[_TodoEntry] = []
    for step in steps:
        step_idx = step["index"]
        # FXA-2226 Path B: append optional sub_branch suffix for sibling
        # sub-steps so dotted index goes from "1.3" → "1.3a".
        dotted = f"{phase_num}.{step_idx}{step.get('sub_branch', '')}"
        # Classify step (gate and loop markers are independent)
        is_gate, loop_to_sig, loop_from_sig = _classify_step(
            step_idx, step["gate"], loop_to_steps, loop_from_steps
        )
        entries.append(
            _TodoEntry(dotted, step["text"], is_gate, loop_to_sig, loop_from_sig)
        )
    return entries


@dataclass(frozen=True)
class _StepGap:
    """One composed phase whose SOP yields zero checklist steps."""

    sop_id: str
    reason: str

    @property
    def warning(self) -> str:
        return f"{self.sop_id}: {self.reason} — its checklist is empty"


def _step_gaps(phase_info: list[_PhaseInfo]) -> list[_StepGap]:
    """Report every phase whose SOP yields no numbered step.

    A missing Steps section and a Steps section holding only prose both
    produce an empty checklist; ``af plan`` must say so instead of printing
    an empty plan that looks valid.
    """
    gaps: list[_StepGap] = []
    for _sop_id, doc, parsed, _sig, _loops in phase_info:
        reason = empty_steps_reason(parsed.body)
        if reason is not None:
            gaps.append(_StepGap(f"{doc.prefix}-{doc.acid}", reason))
    return gaps


def _format_empty_plan_error(gaps: list[_StepGap]) -> str:
    listed = ", ".join(f"{gap.sop_id} ({gap.reason})" for gap in gaps)
    return (
        f"No checklist steps found: {listed}. `af plan` builds a checklist "
        "from numbered `## Steps` lines — read the SOP with `af read <SOP_ID>` "
        "or add a `## Steps` section."
    )


def _emit_step_gap_warnings(gaps: list[_StepGap] | None) -> None:
    """Text modes: call out each stepless SOP (JSON carries them in `warnings`)."""
    for gap in gaps or ():
        click.echo(f"Warning: {gap.warning}.")


def _build_todo_items(
    phase_num: int,
    sop_id: str,
    body: str,
    loops: list[LoopSignature],
    checkbox_prefix: str,
) -> list[str]:
    """Build flat TODO items for a single SOP phase.

    Returns list of formatted TODO lines with dotted numbering,
    SOP provenance tags, gate markers, and loop markers.
    """
    items: list[str] = []
    for entry in _classify_todo_entries(phase_num, body, loops):
        text = _apply_text_markers(
            entry.text, entry.gate, entry.loop_to_sig, entry.loop_from_sig, phase_num
        )
        items.append(f"{checkbox_prefix}{entry.dotted} [{sop_id}] {text}")
    return items


def _build_todo_json(
    phase_num: int,
    sop_id: str,
    body: str,
    loops: list[LoopSignature],
) -> list[dict]:
    """Build JSON todo items for a single SOP phase.

    JSON contract:
    - gate: bool — gate semantic (independent of loop_marker).
    - loop_marker: "loop-start" | "loop-back" | null — NEVER carries "gate".
    - gate AND loop-from → gate=True, loop_marker="loop-back".
    - gate AND loop-to → gate=True, loop_marker="loop-start".
    - loop-to AND loop-from same step → loop_marker="loop-back" (tiebreak).
    """
    items: list[dict] = []
    for entry in _classify_todo_entries(phase_num, body, loops):
        # Determine loop_marker for JSON (never "gate")
        # Tiebreak: loop_from takes precedence over loop_to
        loop_marker = None
        if entry.loop_from_sig:
            loop_marker = "loop-back"
        elif entry.loop_to_sig:
            loop_marker = "loop-start"
        items.append(
            {
                "index": entry.dotted,
                "sop": sop_id,
                "text": entry.text,
                "gate": entry.gate,
                "loop_marker": loop_marker,
            }
        )
    return items


def _build_mermaid_phases(
    phase_info: list[_PhaseInfo],
    provenance_map: dict[str, str] | None = None,
) -> list[PhaseDict]:
    """Build the phases list consumed by ``render_mermaid()`` / ``render_ascii()``.

    Each entry is ``{"sop_id": str, "steps": list[dict], "loops": list}``.
    When ``provenance_map`` is provided, each entry also gets
    ``"provenance"`` set to the matching marker ("always" / "auto" / "explicit").
    When the SOP declares ``Workflow branches:``, each entry also gets
    ``"branches"`` set to the parsed list of :class:`BranchSignature` objects.
    Legacy SOPs without the field do not get the key (optional-field discipline).
    """
    mermaid_phases: list[PhaseDict] = []
    for sop_id, doc, parsed, sig, loops in phase_info:
        body = parsed.body
        doc_id = f"{doc.prefix}-{doc.acid}"
        steps_section = _extract_steps_section(body)
        steps = _parse_steps_for_json(steps_section) if steps_section else []
        entry: PhaseDict = {
            "sop_id": doc_id,
            "steps": steps,
            "loops": loops,
        }
        if provenance_map is not None:
            prov = provenance_map.get(doc_id)
            if prov:
                entry["provenance"] = prov
        try:
            branches: list[BranchSignature] = parse_workflow_branches(parsed)
        except MalformedDocumentError as e:
            raise click.ClickException(f"{doc_id}: malformed Workflow branches: {e}")
        if branches:
            entry["branches"] = branches
        mermaid_phases.append(entry)
    return mermaid_phases


def _build_provenance_map(
    composed_from_provenance: dict[str, list[str]] | None,
) -> dict[str, str]:
    """Invert a {marker: [doc_ids]} dict into {doc_id: marker}."""
    result: dict[str, str] = {}
    if not composed_from_provenance:
        return result
    for marker, doc_ids in composed_from_provenance.items():
        for doc_id in doc_ids:
            result[doc_id] = marker
    return result


def _render_layout(
    mermaid_phases: list[PhaseDict],
    provenance_map: dict[str, str],
    graph_layout: str,
) -> str:
    """Dispatch between ``render_ascii`` (flat, legacy) and ``render_dag``
    (nested, default) based on ``graph_layout`` (FXA-2218 Commit 7).
    """
    if graph_layout == "nested":
        return render_dag(mermaid_phases, provenance_map)
    return render_ascii(mermaid_phases)


def _emit_graph(
    phase_info: list[_PhaseInfo],
    provenance_map: dict[str, str],
    graph_format: str,
    graph_layout: str = "nested",
) -> None:
    """Emit graph output for text modes (default, --todo).

    ``graph_format`` must be one of ``ascii``, ``mermaid``, ``both``.
    ``graph_layout`` must be one of ``nested`` (FXA-2218 default) or ``flat``
    (legacy ascii_graph layout).
    """
    mermaid_phases = _build_mermaid_phases(phase_info, provenance_map)
    if graph_format in ("ascii", "both"):
        ascii_str = _render_layout(mermaid_phases, provenance_map, graph_layout)
        click.echo(ascii_str, nl=False)
    if graph_format == "both":
        click.echo()
    if graph_format in ("mermaid", "both"):
        mermaid_str = render_mermaid(mermaid_phases)
        click.echo("```mermaid")
        click.echo(mermaid_str)
        click.echo("```")


def _emit_recommended_skills(recommended_skills: list[dict] | None) -> None:
    """Append a compact recommended skills block to text output."""
    if not recommended_skills:
        return
    click.echo()
    click.echo("# Recommended Skills")
    click.echo()
    for item in recommended_skills:
        source = item["source"]["layer"]
        score = item.get("score")
        suffix = "" if score is None else f" (score {score})"
        click.echo(
            f"- [{source}] {item['id']} {item['type_code']} {item['title']}{suffix}"
        )


def _validate_option_coupling(
    ctx: click.Context,
    output_graph: bool,
    with_skills: bool,
    task_description: str | None,
) -> None:
    """Reject option combinations that are only meaningful together.

    --graph-format / --graph-layout require --graph (explicit non-default
    values are detected via the Click parameter source); --with-skills
    requires --task.
    """
    if not output_graph:
        # click.Choice default is "both"; distinguish explicit vs default by
        # consulting the parameter source. Explicit without --graph is an error.
        param_source = ctx.get_parameter_source("graph_format")  # type: ignore[attr-defined]
        if param_source is not None and param_source.name != "DEFAULT":
            raise click.UsageError("--graph-format requires --graph")
        # Same coupling rule for --graph-layout.
        layout_source = ctx.get_parameter_source("graph_layout")  # type: ignore[attr-defined]
        if layout_source is not None and layout_source.name != "DEFAULT":
            raise click.UsageError("--graph-layout requires --graph")

    if with_skills and task_description is None:
        raise click.UsageError("--with-skills requires --task")


def _resolve_sop_ids(
    docs: list[Document],
    sop_ids: tuple[str, ...],
    task_description: str,
) -> tuple[tuple[str, ...], dict[str, list[str]], set[str]]:
    """Resolve --task auto-composition into an ordered SOP-ID tuple.

    Returns (resolved_sop_ids, provenance, requested_sop_ids). CLI boundary for
    CompositionError (CHG-2295): core raises the domain exception;
    converted here preserving message and exit code (2 = zero-match).
    """
    all_sops = _gather_all_sops(docs)
    try:
        resolved_ids, provenance = resolve_sops_from_task(
            task_description, all_sops, list(sop_ids)
        )
    except CompositionError as e:
        if e.exit_code == 2:
            try:
                append_usage_event(
                    command="plan",
                    usage_kind="plan_task_gap",
                    task_text=task_description,
                    result_count=0,
                )
            except Exception:
                pass
        raise ExitCodeError(str(e), e.exit_code) from e
    requested_ids = _task_requested_sop_ids(task_description, all_sops, sop_ids)
    return tuple(resolved_ids), provenance, requested_ids


def _enforce_branches_gate(doc: Document, parsed: ParsedDocument) -> None:
    """FXA-2226 Path B renderer-readiness gate, applied at plan time.

    (Per Gemini PR #68 review F2.) Until CHG-2227 Phase 8a flips
    `_BRANCHES_RENDERER_READY` to True, any SOP authoring
    `Workflow branches:` is rejected here so `af plan` never emits
    sub-stepped surface (`"1.3a"` indices, ASCII collisions, etc.)
    before the renderer ships.

    Per Codex PR #68 R2 review: gate on FIELD PRESENCE (including
    `Workflow branches: []` / `null`), not on parsed-list non-emptiness.
    Per Codex PR #68 R3 review: also gate on undeclared sub-step lines
    (`3a./3b.` written directly in `## Steps` without the metadata
    field). The Phase 1 parser surfaces those into StepDict.sub_branch
    and Phase 3's `dotted` format emits `"1.3a"` — so even without
    the metadata field, an author can produce Path B surface.
    Detection: any parsed step has a `sub_branch` key set.
    """
    if _BRANCHES_RENDERER_READY:
        return
    gate_trip = has_workflow_branches_field(parsed)
    if not gate_trip:
        # Per Codex PR #68 R4 inline review: use a flush-left,
        # fence-aware scan (mirrors validate_branches discipline).
        # `_parse_steps_for_json` strips indentation and skips
        # fence tracking, so it would falsely trip the gate on
        # indented or fenced `3a.` lines.
        from fx_alfred.core.steps import has_top_level_substep_lines

        steps_section = _extract_steps_section(parsed.body)
        if steps_section is not None:
            gate_trip = has_top_level_substep_lines(steps_section)
    if gate_trip:
        raise click.ClickException(
            f"{doc.prefix}-{doc.acid}: Workflow branches: schema "
            "(or sub-step lines like `3a./3b.`) parsed but renderer "
            "support is not yet shipped (CHG-2227 pending). "
            "Production SOPs MUST NOT author this field or use "
            "sub-step syntax until CHG-2227 lands."
        )


def _collect_phase_info(
    docs: list[Document],
    sop_ids: tuple[str, ...],
    output_json: bool,
) -> tuple[list[_PhaseInfo], list[_SkippedInfo]]:
    """First pass: parse each SOP and collect workflow metadata.

    Non-SOP and malformed documents are skipped with a warning (text
    modes only — JSON output stays parseable).
    """
    phase_info: list[_PhaseInfo] = []
    skipped: list[_SkippedInfo] = []
    for sop_id in sop_ids:
        doc = find_or_fail(docs, sop_id)
        doc_id = f"{doc.prefix}-{doc.acid}"

        if doc.type_code != "SOP":
            reason = f"{doc.type_code}, not SOP"
            skipped.append({"id": doc_id, "reason": reason})
            if not output_json:
                click.echo(f"Warning: {doc_id} is {doc.type_code}, not SOP. Skipping.")
            continue

        try:
            content = doc.resolve_resource().read_text(encoding="utf-8")
            parsed = parse_metadata(content)
            sig = parse_workflow_signature(parsed)
            loops = parse_workflow_loops(parsed)
            _enforce_branches_gate(doc, parsed)
        except (OSError, MalformedDocumentError) as e:
            issue = "unreadable" if isinstance(e, OSError) else "malformed"
            reason = f"{doc.type_code} {issue}: {e}"
            skipped.append({"id": doc_id, "reason": reason})
            if not output_json:
                click.echo(f"Warning: {doc_id} ({issue}: {e}). Skipping.")
            continue

        phase_info.append((sop_id, doc, parsed, sig, loops))
    return phase_info, skipped


def _format_all_skipped_error(skipped: list[_SkippedInfo]) -> str:
    skipped_text = ", ".join(f"{item['id']} ({item['reason']})" for item in skipped)
    return f"No valid SOP documents requested; skipped: {skipped_text}"


def _requested_phase_ids(
    composed_from_provenance: dict[str, list[str]] | None,
    phase_info: list[_PhaseInfo],
    task_requested_ids: set[str] | None = None,
) -> set[str]:
    if task_requested_ids is not None:
        return set(task_requested_ids)

    if composed_from_provenance is None:
        return {f"{doc.prefix}-{doc.acid}" for _, doc, *_ in phase_info}

    return set(composed_from_provenance.get("auto", [])) | set(
        composed_from_provenance.get("explicit", [])
    )


def _all_requested_phases_skipped(
    phase_info: list[_PhaseInfo],
    skipped: list[_SkippedInfo],
    composed_from_provenance: dict[str, list[str]] | None,
    task_requested_ids: set[str] | None = None,
) -> bool:
    if not skipped:
        return False

    requested_ids = _requested_phase_ids(
        composed_from_provenance, phase_info, task_requested_ids
    )
    valid_ids = {f"{doc.prefix}-{doc.acid}" for _, doc, *_ in phase_info}
    skipped_ids = {item["id"] for item in skipped}

    if composed_from_provenance is None:
        return not phase_info

    return (
        bool(requested_ids)
        and not (requested_ids & valid_ids)
        and bool(requested_ids & skipped_ids)
    )


def _validate_composition(phase_info: list[_PhaseInfo]) -> list[WorkflowEdge]:
    """Validate workflow signatures, then type-check the composed chain."""
    for _sop_id, doc, _parsed, sig, _loops in phase_info:
        if sig is not None:
            wf_errors = validate_workflow_signature(sig)
            if wf_errors:
                doc_id = f"{doc.prefix}-{doc.acid}"
                raise click.ClickException(
                    f"Invalid workflow metadata in {doc_id}: " + "; ".join(wf_errors)
                )

    chain: list[tuple[str, WorkflowSignature]] = [
        (
            f"{doc.prefix}-{doc.acid}",
            sig if sig is not None else WorkflowSignature(input="", output=""),
        )
        for _, doc, _, sig, _ in phase_info
    ]
    edges = check_composition(chain)

    for edge in edges:
        if edge.typed and not edge.compatible:
            raise click.ClickException(
                f"Workflow type mismatch: {edge.from_doc} outputs "
                f"'{edge.from_output}' but {edge.to_doc} expects '{edge.to_input}'"
            )
    return edges


def _validate_cross_sop_loops(phase_info: list[_PhaseInfo]) -> None:
    """Cross-SOP loop runtime checks (FXA-2218 D4).

    After composition order is fixed, every cross-SOP loop must:
      (a) reference a target SOP that is part of this composed plan
      (b) reference a target that comes BEFORE the source in plan order
          (back-edge semantic — "on failure, retry from earlier step")

    Repeated SOP IDs are supported (e.g. plan "A B A"): all positions
    preserved; D4 accepts if ANY target occurrence precedes the source
    occurrence being evaluated (PR #59 Codex review P2 #5).
    """
    composed_positions: dict[str, list[int]] = {}
    for idx, (_sid, doc, _p, _sig, _lps) in enumerate(phase_info):
        composed_positions.setdefault(f"{doc.prefix}-{doc.acid}", []).append(idx)
    for source_idx, (_sid, doc, _parsed, _sig, loops) in enumerate(phase_info):
        source_id = f"{doc.prefix}-{doc.acid}"
        for i, loop in enumerate(loops):
            target = loop.cross_sop_target()
            if target is None:
                continue
            t_prefix, t_acid, _t_step = target
            target_id = f"{t_prefix}-{t_acid}"
            target_positions = composed_positions.get(target_id)
            if not target_positions:
                raise click.ClickException(
                    f"{source_id} Workflow loops[{i}].to = {loop.to_step!r} "
                    f"— {target_id} not in composed plan "
                    f"(add positionally: af plan {source_id} {target_id} ...)"
                )
            # Back-edge if ANY target occurrence precedes this source
            # occurrence. Rejected only when ALL target positions are >=
            # source_idx.
            if not any(tp < source_idx for tp in target_positions):
                raise click.ClickException(
                    f"{source_id} Workflow loops[{i}].to = {loop.to_step!r} "
                    f"— target SOP precedes source; back-edges only"
                )


def _emit_todo_text(
    phase_info: list[_PhaseInfo],
    composed_from_provenance: dict[str, list[str]] | None,
    output: _PlanOutput,
    recommended_skills: list[dict] | None,
    step_gaps: list[_StepGap] | None = None,
) -> None:
    """Flat TODO output mode (--todo without --json)."""
    todo_items: list[str] = []
    phase_num = 0
    checkbox = "□ " if output.human else "- [ ] "

    for _sop_id, doc, parsed, _sig, loops in phase_info:
        phase_num += 1
        doc_id = f"{doc.prefix}-{doc.acid}"
        todo_items.extend(
            _build_todo_items(phase_num, doc_id, parsed.body, loops, checkbox)
        )

    _emit_step_gap_warnings(step_gaps)
    if not todo_items:
        return

    # Header (with Composed from if task was used)
    if composed_from_provenance:
        header = _format_composed_from_header(composed_from_provenance)
        click.echo(f"# {header}")
        click.echo()
    if output.ceremony:
        _emit_active_process_text(phase_info)
    click.echo("# Flat TODO — Follow each item in order")
    click.echo()
    click.echo("\n".join(todo_items))

    if output.output_graph:
        provenance_map = _build_provenance_map(composed_from_provenance)
        click.echo()
        _emit_graph(
            phase_info, provenance_map, output.graph_format, output.graph_layout
        )
    _emit_recommended_skills(recommended_skills)


def _emit_json_output(
    sop_ids: tuple[str, ...],
    phase_info: list[_PhaseInfo],
    edges: list[WorkflowEdge],
    composition_valid: bool,
    composed_from_provenance: dict[str, list[str]] | None,
    output: _PlanOutput,
    recommended_skills: list[dict] | None,
    skipped: list[_SkippedInfo] | None = None,
    step_gaps: list[_StepGap] | None = None,
) -> None:
    """JSON output mode (--json, optionally with --todo / --graph)."""
    output_todo = output.output_todo
    phases_json: list[dict] = []
    todo_json: list[dict] = []
    loops_json: list[dict] = []
    phase_num = 0

    for sop_id, doc, parsed, sig, loops in phase_info:
        phase_num += 1
        body = parsed.body
        doc_id = f"{doc.prefix}-{doc.acid}"

        steps_section = _extract_steps_section(body)
        steps = _parse_steps_for_json(steps_section) if steps_section else []
        phases_json.append(
            {
                "phase": sop_id,
                "source_sop": sop_id,
                "steps": steps,
                "workflow_input": sig.input if sig else "",
                "workflow_output": sig.output if sig else "",
                "workflow_requires": sig.requires if sig else [],
                "workflow_provides": sig.provides if sig else [],
                "workflow_typed": sig is not None and bool(sig.input and sig.output),
            }
        )

        # Build todo items if --todo is set
        if output_todo:
            todo_json.extend(_build_todo_json(phase_num, doc_id, body, loops))

            # Build loops array with dotted step references. Cross-SOP
            # loops emit `to` as the raw "PREFIX-ACID.step" string — same
            # lexical form as the authored metadata (FXA-2218 Commit 4).
            for loop in loops:
                if isinstance(loop.to_step, int):
                    loop_to_ref = f"{phase_num}.{loop.to_step}"
                else:
                    loop_to_ref = loop.to_step
                loops_json.append(
                    {
                        "id": loop.id,
                        "from": f"{phase_num}.{loop.from_step}",
                        "to": loop_to_ref,
                        "max_iterations": loop.max_iterations,
                        "sop": doc_id,
                    }
                )

    has_new_keys = (
        output_todo
        or output.output_graph
        or (composed_from_provenance is not None)
        or output.with_skills
        or bool(skipped)
        or bool(step_gaps)
    )
    schema_ver = "3" if output.with_skills else ("2" if has_new_keys else "1")

    result = {
        "schema_version": schema_ver,
        "sop_ids": list(sop_ids),
        "phases": phases_json,
        "composition_valid": composition_valid,
        "edges": [
            {
                "from": e.from_doc,
                "to": e.to_doc,
                "typed": e.typed,
                "compatible": e.compatible,
                "from_output": e.from_output,
                "to_input": e.to_input,
            }
            for e in edges
        ],
    }

    if composed_from_provenance:
        result["composed_from"] = composed_from_provenance

    if output_todo:
        result["todo"] = todo_json
        result["loops"] = loops_json
        result["active_process"] = _build_active_process_declarations(phase_info)

    if output.output_graph:
        provenance_map = _build_provenance_map(composed_from_provenance)
        mermaid_phases = _build_mermaid_phases(phase_info, provenance_map)
        if output.graph_format in ("ascii", "both"):
            result["ascii_graph"] = _render_layout(
                mermaid_phases, provenance_map, output.graph_layout
            )
        if output.graph_format in ("mermaid", "both"):
            result["graph_mermaid"] = render_mermaid(mermaid_phases)

    if output.with_skills:
        result["recommended_skills"] = recommended_skills or []

    if skipped:
        result["skipped"] = skipped

    if step_gaps:
        result["warnings"] = [gap.warning for gap in step_gaps]

    emit_json(result)


def _emit_phased_text(
    phase_info: list[_PhaseInfo],
    composed_from_provenance: dict[str, list[str]] | None,
    output: _PlanOutput,
    recommended_skills: list[dict] | None,
    step_gaps: list[_StepGap] | None = None,
) -> None:
    """Default phased output (LLM checklist, or --human boxes)."""
    human = output.human
    phases_text: list[str] = []
    phase_num = 0

    for sop_id, doc, parsed, sig, _loops in phase_info:
        body = parsed.body
        summary = extract_section(body, "What Is It?")
        title = doc.title
        phase_num += 1

        # Build state line for typed phases
        state_line: str | None = None
        if sig is not None and sig.input and sig.output:
            state_line = f"State: {sig.input} -> {sig.output}"

        if human:
            heading = f"═══ Phase {phase_num}: {sop_id} ({title}) ═══"
            phases_text.append(
                _format_phase(heading, summary, body, "", "□ ", state_line)
            )
        else:
            heading = f"## Phase {phase_num}: {sop_id} ({title})"
            phases_text.append(
                _format_phase(heading, summary, body, "What: ", "- [ ] ", state_line)
            )

    _emit_step_gap_warnings(step_gaps)
    if not phases_text:
        return

    # Header (with Composed from if task was used)
    if composed_from_provenance:
        header = _format_composed_from_header(composed_from_provenance)
        click.echo(f"# {header}")
        click.echo()
    if output.ceremony:
        _emit_active_process_text(phase_info)
    if human:
        click.echo("\n".join(phases_text))
    else:
        click.echo(
            "# Session Workflow — Follow each phase in order. Do not skip any step."
        )
        click.echo()
        click.echo("\n\n".join(phases_text))
        click.echo()
        rules = _LLM_RULES_WITH_CEREMONY if output.ceremony else _LLM_RULES
        click.echo(rules)

    if output.output_graph:
        provenance_map = _build_provenance_map(composed_from_provenance)
        _emit_graph(
            phase_info, provenance_map, output.graph_format, output.graph_layout
        )
    _emit_recommended_skills(recommended_skills)


@click.command("plan")
@root_option
@click.argument("sop_ids", nargs=-1)
@click.option("--human", is_flag=True, help="Human-readable output")
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
@click.option(
    "--todo",
    "output_todo",
    is_flag=True,
    help="Flat unified TODO list across selected SOPs",
)
@click.option(
    "--graph",
    "output_graph",
    is_flag=True,
    help="Append graph of composed plan (ASCII + fenced Mermaid by default)",
)
@click.option(
    "--graph-format",
    "graph_format",
    type=click.Choice(["ascii", "mermaid", "both"]),
    default="both",
    help="Graph rendering format (requires --graph). Default: both.",
)
@click.option(
    "--graph-layout",
    "graph_layout",
    type=click.Choice(["nested", "flat"]),
    default="nested",
    help=(
        "ASCII graph layout (requires --graph, ASCII-only): 'nested' "
        "(default, FXA-2218 — step-boxes inside phase-boxes with cross-SOP "
        "tracks) or 'flat' (legacy, one phase-box per SOP)."
    ),
)
@click.option(
    "--task",
    "task_description",
    default=None,
    help="Auto-compose SOPs by matching Task tags against task description",
)
@click.option(
    "--with-skills",
    is_flag=True,
    help="Recommend matching skill documents for the task.",
)
@click.option(
    "--ceremony",
    is_flag=True,
    help=(
        "Print the 'Active Process — COR-1402' declarations and rule in text "
        "modes. Off by default; also enabled by 'ceremony: true' in "
        "~/.alfred/preferences.yaml."
    ),
)
@click.pass_context
def plan_cmd(
    ctx: click.Context,
    sop_ids: tuple[str, ...],
    human: bool,
    output_json: bool,
    output_todo: bool,
    output_graph: bool,
    graph_format: str,
    graph_layout: str,
    task_description: str | None,
    with_skills: bool,
    ceremony: bool,
) -> None:
    """Generate workflow checklist from SOPs.

    Usage telemetry is off unless `telemetry: true` is set in
    ~/.alfred/preferences.yaml.
    """
    _validate_option_coupling(ctx, output_graph, with_skills, task_description)

    # Scan documents first (needed for --task resolution)
    docs = scan_or_fail(ctx)
    recommended_skills = (
        list_skills(docs, task=task_description) if with_skills else None
    )

    # Handle --task flag for auto-composition
    composed_from_provenance: dict[str, list[str]] | None = None
    task_requested_ids: set[str] | None = None
    if task_description is not None:
        sop_ids, composed_from_provenance, task_requested_ids = _resolve_sop_ids(
            docs, sop_ids, task_description
        )

    if not sop_ids:
        raise click.UsageError("Usage: af plan SOP_ID [SOP_ID ...]")

    if output_json and human:
        raise click.UsageError("--json and --human are mutually exclusive")

    output = _PlanOutput(
        output_json=output_json,
        human=human,
        output_todo=output_todo,
        output_graph=output_graph,
        graph_format=graph_format,
        graph_layout=graph_layout,
        with_skills=with_skills,
        ceremony=_ceremony_enabled(ceremony, output_json),
    )

    phase_info, skipped = _collect_phase_info(docs, sop_ids, output_json)
    if _all_requested_phases_skipped(
        phase_info, skipped, composed_from_provenance, task_requested_ids
    ):
        if output_json:
            _emit_json_output(
                sop_ids,
                phase_info,
                [],
                False,
                composed_from_provenance,
                output,
                recommended_skills,
                skipped,
            )
            ctx.exit(1)
        raise click.ClickException(_format_all_skipped_error(skipped))

    edges = _validate_composition(phase_info)
    _validate_cross_sop_loops(phase_info)
    composition_valid = all(e.compatible for e in edges) if edges else True
    # Honest empty plan: when every requested SOP yields zero steps there is
    # no checklist. Text modes fail instead of printing an empty plan; JSON
    # stays parseable and self-describing through `warnings`.
    step_gaps = _step_gaps(phase_info)
    if step_gaps and len(step_gaps) == len(phase_info):
        if output_json:
            _emit_json_output(
                sop_ids,
                phase_info,
                edges,
                composition_valid,
                composed_from_provenance,
                output,
                recommended_skills,
                skipped,
                step_gaps,
            )
            return
        raise click.ClickException(_format_empty_plan_error(step_gaps))

    usage_refs = [f"{doc.prefix}-{doc.acid}" for _, doc, *_ in phase_info]
    try:
        append_usage_event(
            command="plan",
            usage_kind="plan_task" if task_description is not None else "plan_explicit",
            refs=usage_refs,
            task_text=task_description,
            result_count=len(usage_refs),
        )
    except Exception:
        pass

    if output_todo and not output_json:
        _emit_todo_text(
            phase_info,
            composed_from_provenance,
            output,
            recommended_skills,
            step_gaps,
        )
        return

    if output_json:
        _emit_json_output(
            sop_ids,
            phase_info,
            edges,
            composition_valid,
            composed_from_provenance,
            output,
            recommended_skills,
            skipped,
            step_gaps,
        )
        return

    _emit_phased_text(
        phase_info, composed_from_provenance, output, recommended_skills, step_gaps
    )
