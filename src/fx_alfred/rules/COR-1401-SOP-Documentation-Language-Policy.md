# SOP-1401: Documentation Language Policy

**Applies to:** All projects using the COR document system
**Last updated:** 2026-12-07
**Last reviewed:** 2026-03-12
**Status:** Active
**Tags:** document, sop-authoring
**Disposition:** inherit-only

---

## What Is It?

A policy that standardizes the language used in all project documentation. This ensures consistency, searchability, and readability across all documents regardless of the team's spoken language.

---

## Why

A single documentation language eliminates ambiguity, enables full-text search across all documents, and ensures every contributor can read every document.

---

## When to Use

- When writing any formal document (SOP, INC, PLN, CHG, ADR, REF)
- When recording decisions or outcomes from discussions into documents
- When creating code comments or commit messages (recommended)

---

## When NOT to Use

- Verbal or chat discussions between team members — any spoken language is fine
- Inline examples or quotes that only make sense in the original language (keep as-is with English translation)

---

## Steps

1. Write the document in English, whatever language the discussion happened in.
2. Keep a quotation that only works in its original language, and add an English translation in parentheses when the meaning is not obvious.
3. Record decisions and outcomes from a non-English discussion in English in the document itself.

---

## Policy

1. **All documents must be written in English.** This includes SOPs, INC records, PLN documents, CHG requests, ADR records, REF documents, and any future document types.
2. **Verbal and chat discussions may happen in any language.** The working language between team members is not restricted.
3. **When recording a decision or outcome from a non-English discussion**, translate the key points into English for the written document.

---

## Scope

This policy applies to:

- All documents across all layers (PKG, USR, PRJ) in every project (ALF, BLA, CLR, and any future projects)
- All document types in the numbering system (SOP, INC, PLN, CHG, REF, ADR)
- Code comments and commit messages (recommended but not enforced)

---

## Exceptions

- Inline examples or quotes that only make sense in the original language may be kept as-is, with an English translation in parentheses if needed
- File names are always in English (already enforced by kebab-case naming convention)

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-12 | Initial version | Claude Code |
| 2026-03-14 | PDCA + Johnny Decimal migration: renamed from ALF-1006 to ALF-2400 | Claude Code |
| 2026-03-20 | Added Why/When to Use/When NOT to Use sections per FXA-2223 | Claude Code |
| 2026-12-07 | Added `## Steps` so `af plan COR-1401` yields a checklist instead of an empty plan | GLM |
