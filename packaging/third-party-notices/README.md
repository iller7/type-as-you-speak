# Supplemental dependency notices

The locked CTranslate2, PySide6-Essentials and Shiboken6 wheels omit standalone upstream licence files. These unmodified files come from the exact upstream release commits recorded in `manifest.json`, with SHA256 hashes and original source paths. Upstream formatting is preserved verbatim.

DEBs install this directory under `/usr/share/doc/type-as-you-speak/third-party`; RPMs use `/usr/share/licenses/type-as-you-speak/third-party`. Existing notices inside Python distributions remain in the dependency bundle. The PySide source's licence directory includes its published alternatives; copying those texts does not provide a commercial Qt licence or change the app's AGPL-3.0-only policy.

`scripts/check-third-party-notices.py` checks these bytes against the manifest and requires the reviewed dependency versions in `uv.lock` or the installed native bundle. Dependency upgrades must review the corresponding upstream release, update notice files where necessary and record the new immutable commit and hashes. The checker never downloads files or imports dependency code.

This is supplemental notice preservation, not a complete native-component inventory or redistribution clearance. Qt/FFmpeg and other embedded libraries, required copyright attributions, corresponding source and contributor/commercial permissions remain in [#10](https://github.com/iller7/type-as-you-speak/issues/10). The dependency SBOM, vulnerability audit and real package qualification remain separate checks.
