# Project guidance

GitHub Issues is the source of truth for tasks, priorities and status. Use `CONTRIBUTING.md` for verification and workflow rules, `.agents/guides/python-desktop.md` when working on Python, Qt, audio or Linux integration, and the [Developing docs](docs/developing.md) for setup, architecture and testing. Gates an agent runs: a focused `pytest` for behaviour, `make check` for code changes, `make docs` plus `scripts/check-site.py docs/_site` for documentation. This file carries the repo-scoped invariants and stays scannable — a wall of text here is as dead as one in the docs.

## Working principles

- Prefer established, maintainable practices that fit a local desktop dictation app. Record evidence and trade-offs in the backlog before introducing a new framework, language, packaging channel or service.

## Coding principles

- **KISS** — the simplest change that fits the existing pattern beats a clever one.
- **DRY** — every piece of knowledge has one home: before adding a constant, vocabulary, validator or branch, grep for its existing home and extend it.
- **SOLID** — small, substitutable parts, composed rather than inherited.
- **Separation of concerns** — keep the seams the codebase already draws: chrome vs behaviour, data vs presentation, UI vs engine.
- **Law of Demeter** — talk only to immediate friends: cross-surface contracts are declared interfaces (the shared bar's `status_line`/`tays` host interface, #803), never a reach into another part's internals.

## Docs and media

- Land documentation changes in en and fr in the same PR; the translation-parity check fails the build otherwise.
- Split pages that read as walls (roughly 2000 words and up) at H2 boundaries into child pages, wired into the navigation, with redirect stubs so moved fragment links keep resolving.
- Screenshots, GIFs and diagrams come from the shipped build through capture recipes that live outside the repo; neutral capture bases keep personal paths out of every asset, and only states a real user can reach appear in them.
- Verify rendered output on the served site — not file presence — before claiming a media change landed; mermaid blocks and palettes have shipped broken and been caught only at the served build.

## Backlog upkeep

- GitHub Issues owns tasks, priority, acceptance criteria, progress and verification evidence. Add discoveries and follow-ups there, checking for duplicates first. Use GitHub issue numbers as the only task identifiers; do not add a second numbering scheme.
- Use priority:P0 through priority:P3 labels. Use status:in-progress or status:needs-decision where applicable; unlabelled open issues are queued. Remove obsolete status labels when a decision is made, work stops or the task closes.
- Use GitHub issue queries rather than a manually synchronised status table in the repository. Completion history is in closed issues, PRs and Git history.
- Preserve unresolved verification gaps in the issue. Distinguish implementation, CI verification, desktop QA, merging and release publication. A build does not prove microphone, focus, input or GPU compatibility.

## Strict offline policy

- Keep telemetry disabled in all modes. Treat `strict_offline = true` as a mandatory denial of cloud/network-dependent dictation features, including any future post-processing or provider SDK. Unchecking it does not independently opt users into a cloud service.
- Keep explicit model downloads outside the restricted dictation process. Apply the Linux process guard before helpers, inference imports and microphone capture; fail closed if unavailable. Report active enforcement separately from saved preferences. Preserve Unix desktop IPC and test thread/child-process inheritance.
- Keep known-audio/native-network regression checks anonymous and public-fixture-only. No test should send private speech, credentials or hotwords. Preserve verification limits across hardware and platform ports.

## Privacy and verification

- Keep speech, hotwords, credentials and real user data out of logs, fixtures, issues and CI artifacts. Respect input-device permissions; do not grant world-write access or silently add input-group membership.
- Keep CI and hosting suitable for GitHub Free. Prefer fast checks for small changes and scoped slower checks where justified. Record storage, runner and hardware limitations without claiming GPU QA from CPU-only hosted runners.

## Licensing

The public core is AGPL-3.0-only; COMMERCIAL.md describes separate written terms, not a blanket licence or an existing contract. Preserve required third-party notices; do not add a proprietary exception, claim contributor relicensing rights or include external code in a commercial edition without documented permission. Issue #10 retains the component/model/contributor-rights audit.