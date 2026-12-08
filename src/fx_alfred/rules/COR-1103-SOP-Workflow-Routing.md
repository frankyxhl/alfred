# SOP-1103: Workflow Routing

**Applies to:** All projects using the COR document system
**Last updated:** 2026-12-07
**Last reviewed:** 2026-05-05
**Status:** Active
**Tags:** routing, plan
**Related:** COR-1004, COR-1607 (deprecated)
**Workflow input:** proposal:draft
**Workflow output:** task:routed
**Always included:** true
**Disposition:** inherit-only

---

## What Is It?

The intent-to-SOP router for the bundled COR library: one row per kind of task.

---

## Why

One lookup point maps each task to its SOP, so nobody reads the whole library first.

---

## When to Use

- The SOP for the task is not already named
- Before creating any document

---

## When NOT to Use

- The caller already named the SOP
- The project's routing document covers the task

---

## Intent-Based Router

Stop at the first row that fits. A project routing document may add or replace rows.

| Intent | SOP |
|--------|-----|
| Create a new SOP | COR-1000 (+ COR-1005 for loops) |
| Create any other document | COR-1001 |
| Read or look up a document | COR-1002 |
| Tag documents for filtering | COR-1003 |
| Create a routing document | COR-1004 |
| Record a decision | COR-1100 |
| Change an existing system | COR-1101 (size: COR-1104) |
| Propose a new capability | COR-1102 |
| Update, deprecate or index documents | COR-1300/1301/1302 |
| Glossary, format contract, index | COR-0001/0002/0000 |
| Write or change code | COR-1500 (+ COR-1508) |
| Diagnose a bug or regression | COR-1503 (COR-1504) |
| Branch naming, identity hygiene | COR-1502/1505 |
| Create or review a GitHub issue | COR-1501/1506 |
| Authoring principles | COR-1400/1401 |
| Score a PRP, CHG or code review | COR-1608/1609/1610/1611 |
| Review or implementation workflow | COR-1606, COR-1600/1601/1602/1603/1604/1605 |
| Multi-model parallel review | COR-1602 |
| Multi-reviewer decision | COR-1613 |
| Respond to PR review comments | COR-1612 |
| Review-bot loop, thread checks | COR-1615/1623 |
| Multi-phase or contract-first delivery | COR-1614/1616 |
| Multi-agent loops | COR-1617/1618/1619/1620/1621 |
| Autonomy levels, run audit | COR-1624/1625/1626/1627 |
| Sandboxed worker dispatch | COR-1628 |
| Code-review checklists | COR-1705, COR-1706/1707/1708/1709 |
| Session startup, retrospective, handoff | COR-1208/1200/1209 |
| Discussion tracking | COR-1201 |
| Session plan, task alignment, zoom out | COR-1202/1203/1207 |
| Declare the active process (opt-in) | COR-1402 |
| Interactive questions | COR-1403/1404/1405 |
| Agent activity log | COR-1206 (COR-1205) |
| Initialize, archive, sync, fork a project | COR-1700/1701/1702/1703 |
| Pattern promotion | COR-1801 |
| Weighted decision matrix | COR-1802 |

---

## Steps

1. Match the task against the Intent-Based Router; stop at the first row that fits.
2. `af read <SOP_ID>` for the SOP the row names; `af plan <SOP_IDs>` for a checklist.
3. No row fits? Ask one clarifying question, or create the SOP (COR-1000).

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-20 | Initial version, replaces COR-1607. Intent-based router + golden rules per ALF-2205 PRP | Frank + Claude Code |
| 2026-03-20 | Added USR/PRJ routing doc creation guide | Frank + Claude Code |
| 2026-03-20 | Added Why/When NOT to Use sections per FXA-2223 | Claude Code |
| 2026-03-21 | Added workflow sequence diagram, af plan to ALWAYS, new SOP review overlay | Claude Code |
| 2026-03-22 | Clarified af plan ALWAYS rule: per-response decision, not just session-start | Frank + Claude Code |
| 2026-03-22 | Reduced "Creating Routing Documents" section to pointer → COR-1004 | GLM |
| 2026-03-22 | Golden Rules: add COR-1606 line; clarify COR-1500 as TDD overlay; rename section to "Workflow Selection" | Frank + Claude Code |
| 2026-03-22 | Fix R1 review issues: update OVERLAYS "Choose review workflow" → "Select workflow"; expand Workflow Selection table to include COR-1603–1605 | Claude Code |
| 2026-03-22 | Fix R2 review issue: sequence diagram Review (1602) → COR-1606 for code changes | Claude Code |
| 2026-03-22 | Fix R2 Codex issues: router branch 4 "Review (COR-1606)" → "COR-1606 (select workflow)"; COR-1602 table removes overstated >=9; COR-1606 Golden Rule "Before any multi-agent work" | Claude Code |
| 2026-03-22 | Fix R3 Gemini issues: sequence diagram — COR-1606 before TDD (correct order); clean up session-end loop → linear Commit → af validate → Session End | Claude Code |
| 2026-03-22 | Fix R3 Codex issue: Workflow Selection table headers — "Review workflows" → "Review & revision loops"; "Implementation workflows" → "Implementation coordination" | Claude Code |
| 2026-03-22 | Fix R4 Gemini issue: Branch 4 Normal — TDD shown as sequential step, now marked as overlay: "COR-1606 [+ COR-1500 overlay if code changes]" | Claude Code |
| 2026-03-22 | Fix R4 Codex issue: diagram Doc/SOP branch — add af update path for existing docs; review only mandatory for new docs | Claude Code |
| 2026-03-22 | Fix R5 Codex issues: diagram TDD shown as overlay notation; ALWAYS COR-1103 note "skip if caller provides SOP"; OVERLAYS COR-1606 → "Normal/significant changes" | Claude Code |
| 2026-03-22 | Fix R6 Codex issue: add standalone PLN route (branch 4); renumber branches 4-7 → 5-8; update note "branches 2-6" | Claude Code |
| 2026-03-22 | Fix R7 Gemini issues: PLN branch remove wrong COR-1001 ref → af create pln; add PLN Golden Rule | Claude Code |
| 2026-03-22 | Fix R6 main Codex issues: unify OVERLAYS COR-1606/COR-1500 labels; split COR-1602 into Parallel evaluation section (no Worker role) | Claude Code |
| 2026-03-22 | Fix R7 Codex issues: diagram "(1-7)" → "(1-8)"; "Code change?" → "Normal code change? (branches 3-5)"; Doc/SOP adds "New SOP: COR-1000" | Claude Code |
| 2026-03-22 | Fix R8 Codex issues: diagram completely simplified — COR-1606 before Execute; removed branching detail that belongs in router section | Claude Code |
| 2026-03-22 | R9 review: Gemini 10.0/10 PASS, Codex 9.4/10 PASS. Merged. | Claude Code |
| 2026-04-02 | ALWAYS section: add COR-1201 Discussion Tracker as mandatory session-start step; Golden Rules: expand COR-1201 to include load + auto-increment | Frank + Claude Code |
| 2026-04-02 | R1 fix: Workflow Sequence diagram — add COR-1201 as first step before af guide | Frank + Claude Code |
| 2026-04-18 | Add intent-router cross-reference to COR-1202 (per CHG-2207 Step 8). | Frank + Claude Code |
| 2026-05-03 | FXA-2263: add COR-1613 (Council Review) routing entries — OVERLAYS line, Golden Rule line, Workflow-Selection footnote noting orthogonal layering with COR-1602. | Frank Xu |
| 2026-05-03 | FXA-2266: add COR-1503 (Diagnose Feedback Loop) routing entries — OVERLAYS line, PRIMARY ROUTE branch 2 sub-branch, Golden Rule line. | Frank Xu |
| 2026-05-05 | Add COR-1615 routing entries for GitHub App PR review bot loops. | Codex |
| 2026-05-03 | FXA-2270: add COR-1203 (Pre-Task Alignment) to Workflow Sequence diagram (after COR-1201, before af guide), OVERLAYS line, and Golden Rule line. | Frank Xu |
| 2026-05-05 | Add COR-1801 routing entries for PRJ-to-PKG pattern promotion. | Codex |
| 2026-05-06 | Add COR-1614 routing entries for approved multi-phase continuous execution contracts. | Codex |
| 2026-05-07 | Add COR-1616 routing entries (OVERLAY + Golden Rule) for Contract-First Delivery Workflow promoted from BAB-1503 per issue #106. | Claude Code |
| 2026-06-19 | Add COR-1508 routing entries (OVERLAYS line + Golden Rule) for the Minimal Code Ladder write-time gate, adapted from the Ponytail ruleset. | Claude Code |
| 2026-06-26 | Align COR-1402 declaration cadence in cheat-sheet / Golden Rules to first-line-of-every-reply. | Claude Code |
| 2026-08-11 | Router row: SOP with loops/branches → COR-1000 + COR-1005 (FXA-2322) | Claude Code |
| 2026-12-07 | Condensed to an intent-to-SOP router covering every bundled SOP | GLM |
