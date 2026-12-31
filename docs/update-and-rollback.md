---
lang: en
title: "Update and rollback"
parent: Install from source
nav_order: 6
---

# Update and rollback

For a normal source installation, stop dictation and update the checkout and installed snapshot together:

```bash
cd type-as-you-speak
git pull
./install.sh --cpu  # or retain your original auto/CUDA profile
```

A dependency download, lock mismatch, build or CLI validation failure leaves the active environment in place. Once a successful update has retained a predecessor, `./install.sh --rollback` restores it without uv or network access. Stop dictation first.

Configuration and model caches are not versioned or rolled back; review migration guidance before running an older app. A retained legacy editable environment still depends on its original checkout, so it cannot restore historical source code.

If the installer stops abruptly during activation, run the same command again from the checkout. The installer checks the pending switch under its installation lock before starting another update or rollback. If you were rolling back, retry `./install.sh --rollback` to finish the interrupted switch. Once rollback completes, running it again deliberately swaps the two versions. A standalone copy of `install.sh` needs the network to fetch the checkout first.

Keep `.previous-venv.pending` and the environment directories intact during recovery. The installer accepts a symlinked `TAYS_HOME` but expects the `environments` directory and its managed targets inside that root. If recovery reports missing or ambiguous state, preserve the directory for inspection. Recovery covers process interruption. It cannot guarantee recovery from power loss or filesystem damage.

For contributors, `make setup` creates the editable development environment. After pulling changes, run it again to synchronise the lock.
