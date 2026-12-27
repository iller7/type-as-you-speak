# SPDX-License-Identifier: AGPL-3.0-only
"""Explicitly download and verify the pinned public recognition-test model."""

import argparse
import os
from pathlib import Path

from recognition import WHISPER_MODELS, file_checksum, manifest, verify_files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=os.environ.get("TAYS_TEST_MODEL_DIR"),
        required=not os.environ.get("TAYS_TEST_MODEL_DIR"),
    )
    parser.add_argument(
        "--engine",
        choices=("whisper", "granite", "parakeet", "cohere"),
        default="whisper",
    )
    parser.add_argument(
        "--model-name",
        choices=tuple(WHISPER_MODELS),
        default="tiny.en",
        help="which Whisper model to prepare",
    )
    args = parser.parse_args()
    from type_as_you_speak.privacy import configure_environment

    configure_environment()
    from huggingface_hub import hf_hub_download

    assets = manifest()
    if args.engine != "whisper" and args.model_name != "tiny.en":
        parser.error("--model-name applies only to the whisper engine")
    model = (
        assets[WHISPER_MODELS[args.model_name]]
        if args.engine == "whisper"
        else assets[args.engine]
    )
    if args.output.is_dir():
        # Manifest paths may nest (cohere's alignment_tokenizer/); the
        # directories they live in are part of the allowed set too, but
        # only as directories — a stray file still fails the check.
        roots = {name.split("/", 1)[0] for name in model["files"]}
        allowed = set(model["files"]) | {".cache"} | roots
        if any(
            entry.name not in allowed
            or entry.is_symlink()
            or (
                entry.name != ".cache"
                and entry.name not in roots
                and not entry.is_file()
            )
            for entry in args.output.iterdir()
        ):
            parser.error(
                "Use a separate directory for each test model. Unrelated files or symlinks found."
            )
    # Every file the manifest lists is checked before anything is written.
    missing = []
    for name, checksum in model["files"].items():
        path = args.output / name
        if path.is_file():
            digest = file_checksum(path)
            if digest == checksum:
                continue
            if any(
                digest == assets[key]["files"].get(name)
                for key in ("model", "model_small", "granite", "parakeet", "cohere")
            ):
                parser.error("Use a separate directory for each test model.")
        missing.append(name)
    for name in missing:
        hf_hub_download(
            model["repo_id"],
            filename=name,
            revision=model["revision"],
            local_dir=args.output,
            token=False,
            force_download=(args.output / name).exists(),
        )
    verify_files(args.output, model["files"])
    print(f"Verified test model {model['repo_id']} at {model['revision']}")


if __name__ == "__main__":
    main()
