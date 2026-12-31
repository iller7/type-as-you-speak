---
lang: en
title: "Text cleanup"
parent: Text processing
nav_order: 1
---

# Text cleanup

`cleanup_text` turns on an optional local pass that tidies recognized text before it is typed. Spoken fillers (`cleanup_fillers`, default "um", "uh", "erm") are dropped, and unambiguous self-corrections are resolved: "the red one — I mean the blue one" keeps the blue one, and "never mind ..." drops the retraction. A restart marked by a comma ("never mind, let's do Y instead") is kept — when in doubt, both halves survive. The pass is rules only: no model, no network, and it works with every engine. It is on by default: spoken fillers (`cleanup_fillers`, default "um", "uh", "erm") and unambiguous self-corrections are tidied before typing unless you turn the pass off.

Extra rules live in `cleanup_rules` (inline) and `cleanup_rules_file`, one per line: `drop-after: <phrase>` drops the phrase and everything after it, `keep-after: <phrase>` keeps only what follows it. For example, `drop-after: the bold` turns "let's go the bold part" into "let's go", and `keep-after: I mean` turns "the red one, I mean the blue" into "the blue". Lines starting with `#` and blank lines are ignored; malformed lines are skipped with a count, never their content. Filler matching is word-boundary based, so "uh-oh" and "dumb" are safe. The built-in corrections are English; the filler list is yours to edit for any language. Both act per committed segment. The defaults ship worked sample lines (`drop-after: oops`, `keep-after: I mean`, `keep-after: no wait`) — active values that apply while cleanup is on; edit or clear them to suit.

The settings window exposes the same options in **Corrections**. Per-run overrides: `DICTATE_CLEANUP`, `DICTATE_CLEANUP_FILLERS`, `DICTATE_CLEANUP_RULES` (and the `_FILE` variants). The rules override carries the file's lines-only format — one rule per line, entries separated by newlines — so a phrase containing a comma survives whole; the fillers override stays a comma-separated list. Cleanup changes nothing about logging: the session log stays char-counts-only, and a segment cleanup empties completely is logged as a fact only.

### Cleanup model (session end)

**Descoped.** The cleanup-model pass is out of the project's scope — the decision is recorded in the project's issue tracker. Validation confirmed the blocker: the rewrite depends on the target app exposing its text through the accessibility bus, and on a default desktop the pass cannot deliver into the field you typed in. The `cleanup_model` setting and the `DICTATE_CLEANUP_MODEL` override are ignored, and the Settings window hides the row entirely. The implementation stays in the codebase.

The pass is an optional second stage: at the end of a session, a small local model rewrites the committed transcript one last time — grammar, punctuation, capitalisation, never content — and the replace-at-end swap delivers the rewritten text. Live typing is untouched: the pass runs after the last commit. The model is not bundled; it would be fetched once — with `tays download --cleanup`. When the project hosts a pre-converted copy of the model on the Hub, the download takes it directly and skips the conversion; otherwise — and whenever the hosted copy is not available — it fetches the source weights (about 1 GB) and converts them one time to the local inference format, which needs the torch toolchain. Either way a short calibration run validates the model on this machine before it is used. The conversion recipe and the hosted artifact's contents are documented in [Distribution](distribution.md#cleanup-model-artifact). Inference is entirely local and runs inside the restricted dictation process; the session log carries char counts and rejection categories, never transcript content. English only for now.

The pass is conservative by design and its output is gated: a rewrite is adopted only when it passes validation (length sanity, no model meta-commentary, no repeated phrases) — anything else keeps the finalised transcript untouched. The underlying model can still drop or change a fact in rare cases; where exactness matters, treat the dictation as a draft.
