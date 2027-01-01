# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""#1163: the setup sheet names the optional engine chain and fixes it with consent."""

import subprocess

import pytest

from type_as_you_speak import torch_backend, toolchain


@pytest.fixture
def missing_chain(monkeypatch):
    monkeypatch.setattr(
        torch_backend, "missing_deps", lambda: ["torch", "transformers", "torchaudio"]
    )


def test_gap_is_named_and_accept_runs_the_command(missing_chain, monkeypatch, capsys):
    ran = {}
    monkeypatch.setattr(
        toolchain,
        "install_tools_command",
        lambda device="auto", *, force_torch=False: (["uv", "pip", "install"], {}),
    )

    def fake_run(command, env=None, check=False):
        ran["command"] = command
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(toolchain.subprocess, "run", fake_run)
    assert toolchain.ensure_tools(assume_yes=True) == 0
    out = capsys.readouterr().out
    assert "Optional engine tools" in out
    assert "torch, transformers, torchaudio" in out
    assert ran["command"] == ["uv", "pip", "install"]


def test_decline_leaves_the_system_unchanged(missing_chain, monkeypatch, capsys):
    monkeypatch.setattr(
        toolchain,
        "install_tools_command",
        lambda device="auto", *, force_torch=False: (["uv", "pip", "install"], {}),
    )
    monkeypatch.setattr(toolchain.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    ran = []
    monkeypatch.setattr(toolchain.subprocess, "run", lambda *a, **k: ran.append(a) or 0)
    assert toolchain.ensure_tools() == 1
    out = capsys.readouterr().out
    assert "Left unchanged" in out
    assert ran == []


def test_present_chain_is_silent(monkeypatch, capsys):
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    assert toolchain.ensure_tools() == 0
    assert capsys.readouterr().out == ""
