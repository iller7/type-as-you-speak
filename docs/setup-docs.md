---
lang: en
title: "Build and preview the documentation"
parent: Contributor setup
nav_order: 6
---

# Build and preview the documentation

From the repository root, with the docs toolchain available on `PATH` (`tays setup` checks for it and offers to install it):

```sh
make docs
make docs-serve
```

`make docs` generates CLI help, configuration defaults and public assets from source, installs the locked Ruby bundle, builds Jekyll with strict front matter, and checks rendered local links/fragments/resources. The first Ruby bundle installation needs network access. Documentation generation requires Python 3.11+ but no ML dependencies, model downloads or GitHub credentials. `make docs-serve` starts an incremental preview at `http://127.0.0.1:4000/type-as-you-speak/`; stop it with Ctrl+C and run `make docs` again for the link check.

Edit Markdown under `docs/`. Set `parent: Developing` and a unique `nav_order` for a developer guide. Generated `_site/`, `_includes/generated/`, `_data/build.json` and `assets/generated/` files are ignored: edit their source inputs rather than committing generated copies. The reference generator uses the latest-release URL locally; CI supplies public release metadata. The site uses Jekyll 4.4.1 and Just the Docs 0.12.0, with no remote fonts or site analytics ([#19](https://github.com/iller7/type-as-you-speak/issues/19), [#31](https://github.com/iller7/type-as-you-speak/issues/31)).
