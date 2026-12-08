import click

from fx_alfred.commands._helpers import (
    SCHEMA_VERSION,
    emit_json,
    scan_or_fail,
)
from fx_alfred.context import root_option
from fx_alfred.core.activity_log import append_usage_event
from fx_alfred.core.parser import MalformedDocumentError, parse_metadata
from fx_alfred.core.routing import ROUTING_FILENAME_PATTERN as ROUTING_PATTERN
from fx_alfred.core.routing import document_status, is_routing_document, routing_brief
from fx_alfred.core.schema import ROUTING_ROLE_METADATA_KEY, ROUTING_ROLE_VALUE
from fx_alfred.core.source import SOURCE_ORDER

_NO_BRIEF_TEXT = "(no routing lines found; run `af guide` for the full document)"
_BRIEF_FOOTER = (
    "Brief mode lists only the lines that route to a document;"
    " run `af guide` for the full routing text."
)


def _routing_entry(
    doc, content: str, role: str | None, *, brief: str | None, with_content: bool
) -> dict:
    """One `routing_docs` JSON entry; `brief` and `content` are additive."""
    entry = {
        "doc_id": f"{doc.prefix}-{doc.acid}",
        "title": doc.title,
        "source": doc.source,
        "status": "Active",
        "role": ROUTING_ROLE_VALUE if role == ROUTING_ROLE_VALUE else "routing",
    }
    if brief is not None:
        entry["brief"] = brief.split("\n") if brief else []
    if with_content:
        entry["content"] = content
    return entry


@click.command("guide")
@root_option
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
@click.option(
    "--brief",
    is_flag=True,
    help=(
        "Print only the routing lines of each document (the parts that name a "
        "document), not its full text."
    ),
)
@click.option(
    "--content",
    "with_content",
    is_flag=True,
    help="With --json: include each routing document's full text (`content`).",
)
@click.pass_context
def guide_cmd(ctx: click.Context, output_json: bool, brief: bool, with_content: bool):
    """Show workflow routing guide for current session.

    Usage telemetry is off unless `telemetry: true` is set in
    ~/.alfred/preferences.yaml.
    """
    if with_content and not output_json:
        raise click.UsageError("--content requires --json")

    docs = scan_or_fail(ctx)

    # Collect routing docs for JSON output
    routing_docs = []

    for source in SOURCE_ORDER:
        layer_docs = [d for d in docs if d.source == source]
        label = source.upper()

        active_docs: list[tuple] = []
        for doc in layer_docs:
            try:
                content = doc.resolve_resource().read_text(encoding="utf-8")
                parsed = parse_metadata(content)

                # Routing detection: role metadata first, filename pattern
                # fallback — shared with af export (core.routing, FXA-2303).
                if not is_routing_document(doc, parsed):
                    continue

                # Role kept locally for the JSON payload's "role" field.
                role = next(
                    (
                        mf.value
                        for mf in parsed.metadata_fields
                        if mf.key == ROUTING_ROLE_METADATA_KEY
                    ),
                    None,
                )

                status = document_status(parsed)
                if status == "Deprecated":
                    continue
                if status == "Active":
                    active_docs.append((doc, content, role))
            except (OSError, MalformedDocumentError) as e:
                # Only report malformed errors for filename-pattern-matched docs
                # (backward-compatible: non-routing docs were never parsed
                # before this refactor). Metadata-role routing docs that are
                # malformed are silently skipped here — their role field is
                # unreadable, so they are indistinguishable from non-routing.
                if ROUTING_PATTERN in doc.filename:
                    if not output_json:
                        issue = "unreadable" if isinstance(e, OSError) else "malformed"
                        click.echo(
                            f"═══ {label}: {doc.prefix}-{doc.acid} ({issue}: {e}) ═══"
                        )
                        click.echo()
                continue

        if not active_docs:
            if not output_json:
                click.echo(f"═══ {label}: (no active routing document found) ═══")
                click.echo()
            continue

        if len(active_docs) > 1:
            if not output_json:
                click.echo(
                    f"Warning: {len(active_docs)} active routing docs in"
                    f" {label} layer, using lowest ACID"
                )

        active_docs.sort(key=lambda x: x[0].acid)
        doc, content, role = active_docs[0]
        brief_text = routing_brief(content) if brief else None

        # Collect for JSON output
        routing_docs.append(
            _routing_entry(
                doc, content, role, brief=brief_text, with_content=with_content
            )
        )

        if not output_json:
            click.echo(f"═══ {label}: {doc.prefix}-{doc.acid} {doc.title} ═══")
            click.echo()
            click.echo((brief_text or _NO_BRIEF_TEXT) if brief else content)
            click.echo()

    try:
        append_usage_event(
            command="guide",
            usage_kind="routing_docs",
            refs=[item["doc_id"] for item in routing_docs],
            result_count=len(routing_docs),
        )
    except Exception:
        pass

    if output_json:
        emit_json({"schema_version": SCHEMA_VERSION, "routing_docs": routing_docs})
    elif brief:
        click.echo(_BRIEF_FOOTER)
    else:
        click.echo(
            "Run this at session start for routing context."
            " Then run `af plan <SOP_IDs>` before each task."
            " First time? Run `af setup` to configure your agent."
        )
