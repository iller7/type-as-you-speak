---
lang: en
title: "Replacements"
parent: Text processing
nav_order: 2
---

# Replacements

Where hotwords steer recognition — transcribe a term correctly — `replacements` fixes the text after the fact: every occurrence of a phrase is written the way you prefer (spellings, preferred wordings, jargon, names). The table is purely local and engine-agnostic (like cleanup, it acts on committed text), and an empty table is off — there is no separate toggle. Each entry is one `from => to` substitution: in the inline list `replacements` or in `replacements_file`, the first `=>` splits, `#` comments and blank lines are ignored, and malformed lines are skipped with a count, never their content. For example, `teh => the` turns "I saw teh cat" into "I saw the cat". An empty right-hand side removes the phrase.

Matching is conservative: case-insensitive (dictated casing is unreliable), word-boundary based — the same pattern as the fillers, so "doc" never matches "doctor" — and the longest source applies first. A substitution's output is never re-substituted: a target containing another rule's source ("Node.js" holding "js") stays as written. The settings window exposes the same options in **Corrections**.

The full text pipeline, in order: guards (hyphen re-joining, capitalisation, hallucination tails) → cleanup rules → replacements → voice commands → text hook → commit. Per-run overrides: `DICTATE_REPLACEMENTS`, `DICTATE_REPLACEMENTS_FILE`. The substitutions override carries the file's lines-only format — one substitution per line, entries separated by newlines — so a phrase containing a comma survives whole. Replacements change nothing about logging: the session log stays char-counts-only, and a segment replacements empties completely is logged as a fact only.
