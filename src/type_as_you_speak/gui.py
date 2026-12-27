# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Optional settings GUI — the settings pages hosted by the Monitor window.

``tays gui`` is an alias that opens the Monitor window on the settings pages
(one window, one settings surface — issue #232). The standalone window is no
longer a command surface: ``gui_settings.main()`` remains only as the
programmatic construction path the composition tests pin.

A single window to pick the model and every other option instead of editing config.toml by hand:

  * session panel — live status (read from local session state, showing the EXACT runtime device, e.g. "medium.en on NVIDIA GeForce RTX 5090 (CUDA)") and a start/stop button (drives ``tays toggle`` as a subprocess, so the engine always runs in its own process, exactly like the CLI);
  * Model & device tab — the engine radios, the model picker (downloaded marks + Download button), Auto / GPU-CUDA / GPU-ROCm / CPU radios gated on what the installed CTranslate2 build can actually use;
  * System tab — Background audio ducking, and Desktop (the system tray icon + the dictation key recorder);
  * Corrections tab — hotwords (inline + file, with the file's contents shown in an editable area below), hallucination tails (inline + file, same treatment), and the opt-in text-cleanup pass (fillers list + extra self-correction rules, same treatment);
  * Typing/Stability tab — Typing & pacing, Decode stability.

Every field carries a hover tooltip, and hovering (or tabbing to it) shows the same explanation in the window's Help panel. Language is a dropdown of flags + native names; picking a non-English language warns about English-only (.en) models and switches to their multilingual twin when that is already downloaded.

User-facing strings go through QObject.tr() so the window is translatable once .ts/.qm files are added.

Saving writes ``~/.config/type-as-you-speak/config.toml`` with ``tomlkit`` in a way that preserves the file's existing comments and layout, and writes the hotwords / tails / cleanup files when their contents have been edited. Requires the optional ``gui`` extra (PySide6 + tomlkit); the core stays lean.

This module is now a thin facade over the focused submodules:

  gui_data     — spin-box ranges, model ranks, language entries, field tips
  gui_status   — asynchronous session state, hardware labels and the shared
                 session bar (StatusPanel)
  gui_system   — icon, Hugging Face cache, model availability, GPU detection
  gui_settings — the SettingsWindow itself: composition, persistence and
                 tray integration (embedded in the Monitor window)
                 + main() — programmatic standalone construction, no CLI
                 surface since ``tays gui`` became the alias
  gui_lifecycle — the window's lifecycle controller (download/install/
                 cleanup jobs, device picker, value mapping), held by
                 SettingsWindow since #701
  gui_settings_pages — the Model & device and Corrections page widgets

All of those names are re-exported here so ``import type_as_you_speak.gui``
and ``gui.<name>`` keep working (tests, tooling, back-compat).
"""

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, Qt
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QRadioButton,
    QSpinBox,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import tomlkit

from . import __version__
from . import privacy
from .config import load_config, user_config_path

from . import gui_data, gui_system, gui_settings
from .gui_data import (
    _SPIN_INT,
    _SPIN_FLOAT,
    MODEL_RANKS,
    _rank_of,
    _model_name_at,
    _model_size,
    LANGUAGES,
    _lang_display,
    _lang_code,
    TIPS,
)
from .gui_system import (
    _icon,
    _hf_hub_dir,
    _model_repo,
    _model_available,
    _nvidia_gpu,
    _amd_gpu,
    _gpu_count,
)
from .gui_settings import SettingsWindow, main

# Public surface re-exported for back-compat (tests, tooling, `gui.<name>`).
# Declared so `from type_as_you_speak.gui import *` and the F401 check both
# treat these as intentional re-exports, not unused imports.
__all__ = [
    # owner modules
    "gui_data",
    "gui_system",
    "gui_settings",
    # shared aliases
    "__version__",
    "privacy",
    "load_config",
    "user_config_path",
    # gui_data
    "_SPIN_INT",
    "_SPIN_FLOAT",
    "MODEL_RANKS",
    "_rank_of",
    "_model_name_at",
    "_model_size",
    "LANGUAGES",
    "_lang_display",
    "_lang_code",
    "TIPS",
    # gui_system
    "_icon",
    "_hf_hub_dir",
    "_model_repo",
    "_model_available",
    "_nvidia_gpu",
    "_amd_gpu",
    "_gpu_count",
    # gui_settings
    "SettingsWindow",
    "main",
    # re-exported third-party / stdlib (back-compat surface)
    "QEvent",
    "QTimer",
    "QUrl",
    "QDesktopServices",
    "QIcon",
    "Qt",
    "QApplication",
    "QButtonGroup",
    "QCheckBox",
    "QComboBox",
    "QDoubleSpinBox",
    "QFileDialog",
    "QFormLayout",
    "QGroupBox",
    "QHBoxLayout",
    "QLabel",
    "QLineEdit",
    "QMainWindow",
    "QMessageBox",
    "QPushButton",
    "QPlainTextEdit",
    "QRadioButton",
    "QSpinBox",
    "QSlider",
    "QTabWidget",
    "QVBoxLayout",
    "QWidget",
    "tomlkit",
    "json",
    "os",
    "re",
    "subprocess",
    "sys",
    "threading",
    "Path",
]
