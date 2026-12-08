# SOP-1101: Submit Change Request

**Applies to:** All projects using the COR document system
**Last updated:** 2026-12-07
**Last reviewed:** 2026-03-12
**Status:** Active
**Tags:** change-request
**Disposition:** inherit-only

---

## What Is It?

A Change Request (CHG) documents a proposed change to a system, configuration, or architecture. It captures the reason, impact, plan, and approval before the change is made, and records the outcome after execution.

---

## Why

Unplanned or undocumented changes are the leading cause of outages and confusion. A formal change request process ensures changes are reviewed, approved, and traceable, reducing risk and enabling rollback when things go wrong.

---

## When to Use

- Configuration changes to shared systems (relay, launchd, Discord bot)
- Architecture or design changes
- Dependency upgrades or migrations
- Any change that could affect other channels or sessions

## When NOT to Use

- Routine operations covered by an existing SOP
- Bug fixes (use INC instead; if the fix requires a system or configuration change, also file a CHG)
- New feature planning (use PRP per COR-1102; PLN is for execution coordination of approved work)

---

## Steps

1. Classify the change as Standard, Normal or Emergency using the Change Types table below.
2. Create the CHG with `af create chg` (numbering per COR-1001) and fill in What, Why, Impact Analysis — including the rollback plan — and the Implementation Plan.
3. Record approval for the change type: none further for Standard, reviewer sign-off before implementation for Normal, post-approval within 24 hours for Emergency.
4. Execute the plan, logging each action and its result in the Execution Log.
5. Complete the Post-Change review; roll back and file an INC record if the change misbehaves.

---

## Change Types

| Type | Approval | Use When |
|------|----------|----------|
| **Standard** | Pre-approved, no review needed | Low-risk, routine changes covered by an existing SOP (e.g., adding a new channel per ALF-2000) |
| **Normal** | Requires review and approval | Changes with potential impact on shared systems |
| **Emergency** | Post-approval acceptable | Critical fixes that cannot wait for normal review |

**Approval flow for Normal changes:** The requestor submits the CHG for review. The project lead (or designated reviewer listed in the Approval section) reviews the impact analysis and implementation plan, then marks it Approved. Do not begin implementation until approval is recorded.

**Approval flow for Standard changes:** Standard changes are pre-approved by the referenced SOP. In the Approval section, check the box and note the SOP number (e.g., "Pre-approved per COR-1100 or ALF-2000"). No additional reviewer is required.

**Approval flow for Emergency changes:** Post-approval must be completed by the project lead within 24 hours of execution. If the post-review determines the change was inappropriate or harmful, the change must be rolled back as soon as safely feasible and an INC record created to document the incident.

**Standard vs. "When NOT to Use":** A Standard change still requires a CHG document — it is simply pre-approved and does not need a review cycle. "Routine operations covered by an existing SOP" in "When NOT to Use" refers to operations that are already fully described by an SOP and require no change record (e.g., restarting a service per COR-1100 or ALF-2000). If the operation modifies configuration or architecture, even if low-risk, use a Standard CHG.

---

## Naming Convention

```
ALF-<NNNN>-CHG-<Short-Description>.md
```

Examples:
- `ALF-4001-CHG-Add-File-Upload-To-Relay.md`
- `ALF-4002-CHG-Upgrade-Python-To-3.14.md`

**Note:** Area is user-chosen and is not bound to any specific type. See COR-1001 for authoritative numbering rules.

---

## CHG Template

```markdown
# ALF-NNNN-CHG: <Short Description>

- **Date:** YYYY-MM-DD
- **Requested by:** <who>
- **Status:** Proposed | Approved | In Progress | Completed | Rolled Back
- **Priority:** Low | Medium | High | Critical
- **Change Type:** Standard | Normal | Emergency
- **Scheduled:** YYYY-MM-DD HH:MM (or ASAP)
- **Related:** <ALF-NNNN, ALF-NNNN, ...>

---

## What

<1-2 sentences: what exactly is being changed.>

---

## Why

<Why is this change needed? What problem does it solve or what value does it add?>

---

## Impact Analysis

- **Systems affected:** <list>
- **Channels affected:** <list or "none">
- **Downtime required:** Yes / No
- **Rollback plan:** <how to undo if it goes wrong>

---

## Implementation Plan

1. Step 1
2. Step 2
3. Step 3

---

## Testing / Verification

- How will you verify the change works?
- What does success look like?
- How will you verify the rollback works?

---

## Approval

- [ ] Reviewed by: <name/channel>
- [ ] Approved on: YYYY-MM-DD

---

## Execution Log

| Date | Action | Result |
|------|--------|--------|
| YYYY-MM-DD | <what was done> | <outcome> |

---

## Post-Change Review

- Did the change achieve its goal?
- Any unexpected side effects?
- Any follow-up actions needed?

---

## Change History

| Date | Change | By |
|------|--------|----|
| YYYY-MM-DD | Initial version | Author |
```

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-12 | Initial version | Claude Code |
| 2026-03-12 | Added Change Type (Standard/Normal/Emergency), Scheduled field, Related field, rollback verification, fixed header (per GPT-5.2 review) | Claude Code |
| 2026-03-12 | Added approval flow clarification, Standard vs SOP boundary, emergency denial handling (per GPT-5.2 second review) | Claude Code |
| 2026-03-12 | Added per-type approval flows, INC+CHG dual-filing guidance, softened emergency rollback language (per GPT-5.2 third review) | Claude Code |
| 2026-03-14 | PDCA + Johnny Decimal migration: renamed from ALF-4000 to COR-1001 | Claude Code |
| 2026-03-20 | Added Why section per FXA-2223 | Claude Code |
| 2026-12-07 | Added `## Steps` so `af plan COR-1101` yields a checklist instead of an empty plan | GLM |
