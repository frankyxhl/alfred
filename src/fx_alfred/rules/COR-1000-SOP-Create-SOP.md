# SOP-1000: Create SOP

**Applies to:** All projects using the COR document system
**Last updated:** 2026-12-07
**Last reviewed:** 2026-03-14
**Status:** Active
**Tags:** sop-authoring, document
**Disposition:** inherit-only

---

## What Is It?

The process for creating a new Standard Operating Procedure. This is the most fundamental document type in the system — all other document types follow from it.

---

## Why

SOPs ensure repeatable, consistent execution of processes. Without a standard way to create SOPs, each document would have a different structure, making the system harder to navigate and maintain.

---

## When to Use

- Creating a brand-new Standard Operating Procedure for any project
- Defining a repeatable process that team members need to follow consistently
- Documenting a workflow that has been agreed upon and should be standardized

---

## When NOT to Use

- Recording a one-time decision (use ADR per COR-1100 instead)
- Proposing a change to an existing system (use CHG per COR-1101 instead)
- Creating non-SOP document types (use COR-1001 for general document creation)

---

## Steps

1. `af create sop` with the next free ACID (COR-1001) to get the template below.
2. Fill in What Is It?, Why, When to Use and When NOT to Use, then write one numbered line per action under `## Steps`.
3. Add the optional sections only when they apply (Prerequisites, Configuration, Troubleshooting, Safety Notes).
4. Declare steps that iterate or branch in `Workflow loops:` / `Workflow branches:` metadata (COR-1005).
5. Run `af validate`, fix every finding, then add the document to the index (COR-1302).

---

## Prerequisites

- Follow COR-1001 (Create Document) for naming convention and ACID numbering
- Follow COR-1302 (Maintain Document Index) after creation
- Steps that iterate or branch: design the control flow per COR-1005 (Engineer Workflow Loops) and declare it in `Workflow loops:` / `Workflow branches:` metadata

---

## SOP Template

```markdown
# SOP-NNNN: <Title>

**Applies to:** <scope>
**Last updated:** YYYY-MM-DD
**Last reviewed:** YYYY-MM-DD

---

## What Is It?

<1-2 sentences describing the purpose.>

---

## Steps

1. **Step 1** — description
2. **Step 2** — description

---

## Change History

| Date | Change | By |
|------|--------|----|
| YYYY-MM-DD | Initial version | Author |
```

Add additional sections (Prerequisites, Configuration, Troubleshooting, Safety Notes) only when applicable.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Claude Code |
| 2026-03-20 | Added Why/When to Use/When NOT to Use sections per FXA-2223 | Claude Code |
| 2026-08-11 | Prerequisites pointer to COR-1005 for loop/branch design (FXA-2322) | Claude Code |
| 2026-12-07 | Added `## Steps` outside the template so `af plan COR-1000` yields a checklist instead of an empty plan | GLM |
