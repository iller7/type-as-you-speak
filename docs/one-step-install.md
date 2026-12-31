---
lang: en
title: "One-step install"
parent: Install from source
nav_order: 2
---

# One-step install

```bash
curl -fsSL https://github.com/iller7/type-as-you-speak/releases/latest/download/install.sh | bash
```

With the updated installer, piping the script to Bash always selects the latest published release, even inside a checkout. To install your local changes, run `./install.sh` from the checkout instead. The one-line command downloads and executes code from GitHub. It does not independently verify the release attestation.
