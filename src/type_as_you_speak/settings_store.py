# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Save settings and corrections together, with recovery for ordinary I/O failures."""

import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from . import state_files
from .config import user_config_path
from .system import ensure_state_dir


class SaveError(Exception):
    """The save failed. Only files that could not be restored need manual attention."""

    def __init__(self, reason: str, recovery: list[str], warnings: list[str]):
        super().__init__(reason)
        self.recovery = recovery
        self.warnings = warnings


@dataclass
class _Target:
    name: str
    path: Path
    stream: BinaryIO
    content: bytes
    original: bytes | None
    backup: Path | None = None
    attempted: bool = False

    def snapshot(self, directory: Path) -> None:
        if self.original is None or self.original == self.content:
            return
        with tempfile.NamedTemporaryFile(
            dir=directory, prefix=f".{self.name}-", suffix=".bak", delete=False
        ) as backup:
            self.backup = Path(backup.name)
            backup.write(self.original)
            backup.flush()
            os.fsync(backup.fileno())

    def write(self, content: bytes) -> None:
        # Keep existing inodes, permissions and all links. Do not truncate before writing.
        self.stream.seek(0)
        if self.stream.write(content) != len(content):
            raise OSError("Incomplete settings write")
        self.stream.truncate()
        os.fsync(self.stream.fileno())

    def restore(self) -> None:
        if self.original is None:
            if not os.path.samestat(self.path.stat(), os.fstat(self.stream.fileno())):
                raise OSError("New destination changed during save")
            self.stream.close()
            self.path.unlink()
        elif self.attempted:
            self.write(self.original)

    def finish(self, warnings: list[str]) -> None:
        try:
            self.stream.close()
        except OSError:
            warning = f"Verify {self.path} after a close error."
            if self.backup:
                warning += f" Original saved in {self.backup}"
            warnings.append(warning)
            return
        if self.backup:
            try:
                self.backup.unlink(missing_ok=True)
            except OSError:
                warnings.append(f"Remove temporary copy {self.backup}")


def _prepare(name: str, path: Path, content: str) -> _Target:
    data = content.encode("utf-8")
    flags = os.O_RDWR | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        # A path that could not be read must never open an existing file for writing.
        path.parent.mkdir(parents=True, exist_ok=True)
        resolved = path.resolve()
        fd = os.open(resolved, flags | os.O_CREAT | os.O_EXCL, 0o600)
        new = True
    else:
        fd = os.open(resolved, flags)
        new = False
    stream = os.fdopen(fd, "r+b", buffering=0)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Expected a regular file")
        return _Target(name, resolved, stream, data, None if new else stream.read())
    except Exception:
        stream.close()
        raise


def save_settings(files: list[tuple[str, Path, str]], directory: Path) -> list[str]:
    """Prepare all destinations before editing. Surface cleanup warnings even if the save fails."""
    targets: list[_Target] = []
    warnings: list[str] = []
    try:
        seen = set()
        for name, path, content in files:
            target = _prepare(name, path, content)
            targets.append(target)
            info = os.fstat(target.stream.fileno())
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                raise ValueError(
                    "Choose separate files for hotwords, tails and settings."
                )
            seen.add(identity)

        for target in targets:
            target.snapshot(directory)

        for target in targets:
            if target.content != target.original:
                target.attempted = True
                target.write(target.content)
    except (OSError, ValueError, RuntimeError) as exc:
        recovery = []
        for target in reversed(targets):
            try:
                target.restore()
            except OSError:
                if target.backup:
                    recovery.append(
                        f"{target.name} — original saved in {target.backup}"
                    )
                    target.backup = None
                else:
                    recovery.append(f"{target.name} — check new file {target.path}")
        raise SaveError(str(exc), recovery, warnings) from exc
    finally:
        for target in targets:
            target.finish(warnings)
    _remember_config(targets)
    return warnings


def config_digest(data: str | bytes) -> str:
    """#1091: the one digest scheme for the own-write record — the
    SHA-256 hexdigest of the config content, whether the writer side
    holds the bytes it wrote or a settings window holds the text it
    read back. One declaration, so the two sides of the comparison
    cannot drift apart."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _remember_config(targets: list[_Target]) -> None:
    """#1069: publish a digest of what the app last wrote to the user
    config, so any window knows its own family's write: a settle landing
    on another instance — a restart overlap, the CLI, the pill — is the
    app's own and must never read as an external conflict. The record
    carries the SHA-256 digest, never the content: the config can hold
    inline hotwords, and no second copy of user data is made outside
    config.toml. Best effort: a failed record degrades the guard to the
    in-window one, it never fails the save."""
    for target in targets:
        if target.path != user_config_path().resolve():
            continue
        try:
            ensure_state_dir()
            state_files.config_last_written_file().write_text(
                config_digest(target.content), encoding="utf-8"
            )
        except OSError:
            pass


def remembered_config_digest() -> str | None:
    """#1069: the digest of what the app last wrote to the user config,
    any instance (:func:`_remember_config`'s record) — None when the
    record is absent or unreadable: the settings window's guard degrades
    to its in-window one."""
    try:
        return state_files.config_last_written_file().read_text(encoding="utf-8")
    except OSError:
        return None
