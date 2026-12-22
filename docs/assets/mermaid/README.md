# Vendored Mermaid library

This directory holds the Mermaid diagram library used to render the
`mermaid` code blocks on the documentation site. It is vendored so the
site stays fully self-contained: no CDN, no network access at render
time, consistent with the project's offline policy and with the site
check that rejects external resources (`scripts/check-site.py`).

## What is here

- `mermaid.esm.min.mjs` — the ES module entry point imported by the
  just-the-docs theme (see the `mermaid:` keys in `docs/_config.yml`).
- `chunks/` — the two relative-import chunks the entry needs. Verified
  closure: these three files import nothing outside this directory.
- `LICENSE` — Mermaid's MIT license (required notices preserved).

The full npm distribution ships hundreds of files (lazy diagram
loaders, CLI tooling, source maps). Only the files reachable from the
ESM entry are vendored here, so the site payload stays small.

## Provenance

- Version: 13.0.0 (npm `mermaid`, MIT license), fetched
  2026-12-22 from `https://registry.npmjs.org/mermaid/-/mermaid-13.0.0.tgz`.
- Files taken verbatim from the tarball: `package/dist/mermaid.esm.min.mjs`,
  `package/dist/chunks/chunk-GP5AQV77.mjs`,
  `package/dist/chunks/chunk-VTEGC7ES.mjs`, `package/LICENSE`.

## Updating

1. Download the new tarball from the npm registry and re-extract the
   four files above into this directory (keep `LICENSE`).
2. Re-run the closure check: every relative import reachable from
   `mermaid.esm.min.mjs` must resolve inside this directory, and no
   import may be external or bare. If the chunk set changed, update
   `chunks/` and this README.
3. Update `mermaid.version` in `docs/_config.yml` to match.
4. Verify diagram syntax before pushing (the site build does not run
   the diagram renderer): parse every `mermaid` block with the vendored
   module, e.g. under Node:
   `mermaid.parse(text)` for each fenced block.
