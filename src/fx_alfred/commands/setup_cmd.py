"""Show a neutral bootstrap prompt for agent configuration."""

import click

_SETUP_TEXT = """\
# Alfred Setup

Add the following to your agent's instruction file
(CLAUDE.md, AGENTS.md, system prompt, etc.):

## Suggested prompt

This project uses the Alfred document system (the `af` CLI). Work from its
documents instead of improvising:

- At the start of a session, run `af guide` and follow the routing it prints
  (bundled SOPs, your own documents, then the project's).
- Run `af list` to see what exists and `af read <PREFIX-ACID>` to read a
  document when a task needs it. Read on demand, not everything upfront.
- When a routed SOP has steps, `af plan <SOP_IDs>` prints a checklist to
  work through.
- Run `af validate` after creating or editing documents.

## Commands

  af guide               Routing for the current session
  af list                Every document across the PKG, USR and PRJ layers
  af read <ID>           Read a document by PREFIX-ACID
  af plan <SOP_IDs>      Checklist from one or more SOPs
  af search <pattern>    Find documents by content
  af validate            Check document structure

## Customising

Process rules live in documents, not in this prompt. Put project-specific
routing in a routing document (`af read COR-1004`) and personal rules in
`~/.alfred/`.
"""


@click.command("setup")
def setup_cmd() -> None:
    """Show suggested prompts for agent configuration."""
    click.echo(_SETUP_TEXT)
