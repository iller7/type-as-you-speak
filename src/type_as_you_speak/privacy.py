# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Apply telemetry opt-outs before inference dependencies initialize."""

import os
from pathlib import Path


def configure_environment() -> None:
    """Enforce app policy even when the parent environment enables telemetry.

    ONNX 1DS can initialize during import, before its Python opt-out is usable.
    Keep this function free of inference imports so CLI help stays lightweight.
    """
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_XET_TELEMETRY_ENABLED"] = "0"
    os.environ["DO_NOT_TRACK"] = "1"


class TelemetryOptOutError(RuntimeError):
    """The runtime telemetry opt-out could not be enforced.

    Inference must not proceed without the opt-out, so this error must
    escape every load path. Loaders that retry down a device ladder (the GPU
    ladder in ``models.build_model``) must re-raise it instead of treating it
    as "this model doesn't fit" — otherwise the guard's failure is masked by
    a model-load error and the user gets the wrong cause."""


def disable_inference_telemetry() -> None:
    """Also disable ONNX events via its API before model/session construction.

    The API covers legacy Windows events as well as supported native providers.
    Errors propagate as ``TelemetryOptOutError`` (the original exception is
    chained): inference must not silently proceed without the opt-out, and
    load paths need to tell an opt-out failure apart from a model-load
    failure."""
    configure_environment()
    import onnxruntime

    try:
        onnxruntime.disable_telemetry_events()
    except Exception as e:
        raise TelemetryOptOutError(str(e)) from e


def python_environment() -> dict:
    """Preserve the private native-package import path in Python children."""
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(
            None,
            (
                str(Path(__file__).resolve().parent.parent),
                environment.get("PYTHONPATH", ""),
            ),
        )
    )
    return environment
