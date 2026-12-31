---
lang: en
title: "Remove old source environments"
parent: Install from source
nav_order: 7
---

# Remove old source environments

Source environments live under `${TAYS_HOME:-~/.local/share/type-as-you-speak}/environments`. Stop dictation, close the monitor and quit the tray. From the checkout, use the same `TAYS_HOME` as the original installation. Cleanup works offline without uv.

```bash
./install.sh --prune          # preview only
./install.sh --prune --apply  # check again and permanently remove eligible environments
```

The installer keeps the active and rollback environments and requires both links to be valid. Finish any interrupted update or rollback first. Cleanup skips running app sessions, mounted directories, legacy installs and snapshots made before the installer started marking them. It leaves configuration and the standard model cache alone.

Keep personal files outside the environment directories. Cleanup removes the entire eligible directory, including any files you added. Close any shells or other tools using these environments first, as only app commands hold the cleanup lock.
