import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import cuda, engine, gpus, models


def test_fallback_ladder_owns_the_whisper_gpu_order():
    # The single owner of the whisper GPU fallback order (#782): the
    # configured model leads, then the fallback order minus the configured
    # one. doctor and the start preflight read this instead of copying it.
    assert models.fallback_ladder("small.en") == ["small.en", "medium.en", "base.en"]
    assert models.fallback_ladder("medium.en") == ["medium.en", "small.en", "base.en"]
    assert models.fallback_ladder("large-v3") == [
        "large-v3",
        "medium.en",
        "small.en",
        "base.en",
    ]


@pytest.fixture
def model_factory(monkeypatch):
    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {"device": "auto", "model_name": "large-v3", "cpu_threads": 2},
    )
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    calls = []
    consumed = []

    def install(fail=lambda name, device: False, decode_fail=lambda name: False):
        def factory(name, **kwargs):
            calls.append((name, kwargs))
            outcome = fail(name, kwargs["device"])
            if outcome is not False and outcome is not None:
                # #765's tests drive specific exception kinds (a cache miss);
                # a truthy non-exception keeps the old RuntimeError contract.
                raise (
                    outcome
                    if isinstance(outcome, BaseException)
                    else RuntimeError("unavailable")
                )

            def transcribe(audio, **kw):
                # faster-whisper's contract (#553): transcribe() returns a
                # (generator, info) pair and inference — with CTranslate2's
                # runtime-library load — runs only when the generator is
                # consumed. A validation decode that drops the tuple proves
                # nothing, exactly like the real warmup bug.
                def segments():
                    if decode_fail(name):
                        raise RuntimeError(
                            "Library libcublas.so.12 is not found or cannot be loaded"
                        )
                    consumed.append(name)
                    yield SimpleNamespace(text="ok", start=0.0, end=0.5, words=[])

                return segments(), None

            return SimpleNamespace(
                name=name, device=kwargs["device"], transcribe=transcribe
            )

        monkeypatch.setitem(
            sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=factory)
        )

    return SimpleNamespace(install=install, calls=calls, consumed=consumed)


def test_forced_cpu_never_probes_or_loads_a_gpu(model_factory, monkeypatch):
    engine.runtime.CFG["device"] = "cpu"
    model_factory.install()
    # #784: the GPU probes have one owner — a CPU session must not reach it.
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: pytest.fail("CPU mode must not probe GPU")
    )
    monkeypatch.setattr(
        gpus, "probe_amd", lambda: pytest.fail("CPU mode must not probe GPU")
    )
    model = engine.build_model()
    assert model.device == "cpu"
    assert model_factory.calls == [
        (
            "large-v3",
            {"device": "cpu", "compute_type": "int8", "local_files_only": True},
        )
    ]
    assert engine.runtime.RUNTIME == {"model": "large-v3", "device": "cpu"}


def test_load_is_cache_only_even_when_strict_offline_off(model_factory):
    # Inference loads never fetch from the Hub: unchecking strict_offline
    # disables the process guard, not the cache-only policy.
    engine.runtime.CFG["device"] = "cpu"
    engine.runtime.CFG["strict_offline"] = False
    model_factory.install()
    engine.build_model()
    assert model_factory.calls[0][1]["local_files_only"] is True


def test_primary_gpu_model_is_used_when_available(model_factory, monkeypatch, capsys):
    # #784: the owner's probes are the guard — if a code path ever probes
    # and logs the name, the sentinel leaks and this fails.
    monkeypatch.setattr(
        gpus,
        "probe_nvidia",
        lambda: gpus.GpuProbe(gpus.ProbeState.FOUND, name="private-sentinel"),
    )
    model_factory.install()
    assert engine.build_model().name == "large-v3"
    assert "private-sentinel" not in capsys.readouterr().err
    assert len(model_factory.calls) == 1
    assert engine.runtime.RUNTIME == {"model": "large-v3", "device": "cuda"}


def test_gpu_memory_failure_uses_the_next_model_and_reports_it(model_factory):
    model_factory.install(fail=lambda name, device: name == "large-v3")
    assert engine.build_model().name == "medium.en"
    assert engine.runtime.RUNTIME == {"model": "medium.en", "device": "cuda"}


def test_auto_device_falls_back_to_requested_model_on_cpu(model_factory):
    model_factory.install(fail=lambda name, device: device == "cuda")
    result = engine.build_model()
    assert (result.name, result.device) == ("large-v3", "cpu")
    assert engine.runtime.RUNTIME == {"model": "large-v3", "device": "cpu"}


def test_auto_cpu_fallback_names_the_runtime_cause(model_factory, monkeypatch):
    # #648: the session-start decision line carries the classified cause —
    # a missing runtime is a `tays setup` fix, a busy GPU is a wait-out.
    # Fixed category only; the backend message never rides the log.
    term = []
    monkeypatch.setattr(engine.session_log, "log", term.append)
    model_factory.install(decode_fail=lambda name: True)
    result = engine.build_model()
    assert (result.name, result.device) == ("large-v3", "cpu")
    line = next(t for t in term if "on cpu (int8)" in t)
    assert "GPU runtime library missing or unloadable" in line


def test_auto_cpu_fallback_names_the_classified_cause(model_factory, monkeypatch):
    term = []
    monkeypatch.setattr(engine.session_log, "log", term.append)
    model_factory.install(fail=lambda name, device: device == "cuda")
    engine.build_model()
    line = next(t for t in term if "on cpu (int8)" in t)
    assert "backend failure" in line


def test_gpu_ladder_logs_only_a_fixed_category(model_factory, monkeypatch):
    from type_as_you_speak import system

    model_factory.install(fail=lambda name, device: device == "cuda")
    term = []
    monkeypatch.setattr(engine.session_log, "log", term.append)
    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)
    engine.build_model()
    assert any("unavailable (RuntimeError)" in line for line in term)
    assert lines and all("model failure: backend failure" in line for line in lines)


# ---- the decode validation (#553): a constructed GPU model is not a working one


def test_the_validation_decode_consumes_the_segment_generator(model_factory):
    # CTranslate2 loads its GPU runtime libraries at the first inference, not
    # at model load: the ladder's throwaway decode must consume the segment
    # generator or the validation proves nothing.
    model_factory.install()
    assert engine.build_model().name == "large-v3"
    assert model_factory.consumed == ["large-v3"]


def test_a_decode_failure_makes_the_candidate_unavailable_and_moves_down(
    model_factory, monkeypatch
):
    from type_as_you_speak import system

    model_factory.install(decode_fail=lambda name: name == "large-v3")
    term = []
    monkeypatch.setattr(engine.session_log, "log", term.append)
    lines = []
    monkeypatch.setattr(system, "_log_line", lines.append)
    assert engine.build_model().name == "medium.en"
    assert engine.runtime.RUNTIME == {"model": "medium.en", "device": "cuda"}
    assert any("large-v3 unavailable (RuntimeError)" in line for line in term)
    # The classified cause rides the system log — never the raw message.
    assert any("GPU runtime library missing or unloadable" in line for line in lines)


def test_forced_cuda_failure_names_a_missing_runtime_library(model_factory):
    # device=cuda must fail on the real cause (missing runtime libraries),
    # not point at the driver when the driver is fine.
    engine.runtime.CFG["device"] = "cuda"
    model_factory.install(decode_fail=lambda name: True)
    with pytest.raises(RuntimeError, match="runtime library"):
        engine.build_model()
    assert engine.runtime.RUNTIME == {}


def test_the_runtime_failure_message_explains_cuda_13(model_factory):
    # #854: the log and the pre-start refusal tell one story — the engine
    # dlopens the CUDA 12 runtime, so a system CUDA 13 does not provide it.
    engine.runtime.CFG["device"] = "cuda"
    model_factory.install(decode_fail=lambda name: True)
    with pytest.raises(RuntimeError) as excinfo:
        engine.build_model()
    message = str(excinfo.value)
    assert cuda.CUBLAS_SONAME in message
    assert "CUDA 13" in message


def test_a_gpu_candidate_that_validates_stays_selected(model_factory):
    # The validation decode must not demote a healthy GPU: the first
    # candidate that constructs AND decodes wins.
    model_factory.install(decode_fail=lambda name: name == "medium.en")
    assert engine.build_model().name == "large-v3"
    assert model_factory.consumed == ["large-v3"]


@pytest.mark.parametrize("device", ["cuda", "rocm"])
def test_forced_gpu_failure_does_not_silently_choose_cpu(model_factory, device):
    engine.runtime.CFG["device"] = device
    model_factory.install(fail=lambda *_: True)
    with pytest.raises(RuntimeError, match=f"device={device}"):
        engine.build_model()
    assert all(options["device"] == "cuda" for _, options in model_factory.calls)
    assert engine.runtime.RUNTIME == {}


# ---- the terminal ladder error's per-candidate causes (#765) -------------------


def test_forced_cuda_failure_enumerates_every_candidates_cause(model_factory):
    # The terminal ladder error used to keep only the last candidate's
    # category — a mid-ladder validation-decode failure (the #553 runtime
    # library case) was dropped and the driver hint pointed at the wrong
    # thing. Every candidate's cause must surface: the type name and the
    # classified category, never the backend's raw text.
    engine.runtime.CFG["device"] = "cuda"
    model_factory.install(decode_fail=lambda name: True)
    with pytest.raises(RuntimeError) as raised:
        engine.build_model()
    message = str(raised.value)
    for cand in ("large-v3", "medium.en", "small.en", "base.en"):
        assert (
            f"{cand}: RuntimeError: GPU runtime library missing or unloadable"
            in message
        )
    assert "runtime library" in message
    # The backend's raw sentence never rides the error (#765). The soname
    # itself is the product's own fact now (#854: refusal hint and this
    # message tell one story, naming the CUDA 12 runtime from cuda.py).
    assert "Library libcublas.so.12 is not found" not in message
    assert cuda.CUBLAS_SONAME in message


def test_a_forced_cuda_mixed_cause_ladder_enumerates_both_kinds(model_factory):
    # Cache misses and load/validation failures mix in one ladder; the
    # terminal error names each candidate's kind.
    from huggingface_hub.errors import LocalEntryNotFoundError

    engine.runtime.CFG["device"] = "cuda"
    model_factory.install(
        fail=lambda name, device: (
            LocalEntryNotFoundError("no local copy")
            if name in ("large-v3", "base.en")
            else False
        ),
        decode_fail=lambda name: name in ("medium.en", "small.en"),
    )
    with pytest.raises(RuntimeError) as raised:
        engine.build_model()
    message = str(raised.value)
    assert "large-v3: not cached" in message
    assert (
        "medium.en: RuntimeError: GPU runtime library missing or unloadable" in message
    )
    assert (
        "small.en: RuntimeError: GPU runtime library missing or unloadable" in message
    )
    assert "base.en: not cached" in message


def test_an_all_cache_miss_cuda_failure_points_at_the_download(model_factory):
    # The "check the NVIDIA driver" hint stays only where it applies — with
    # every candidate merely uncached, the actionable hint is the download.
    from huggingface_hub.errors import LocalEntryNotFoundError

    engine.runtime.CFG["device"] = "cuda"
    model_factory.install(
        fail=lambda name, device: LocalEntryNotFoundError("no local copy")
    )
    with pytest.raises(RuntimeError) as raised:
        engine.build_model()
    message = str(raised.value)
    assert all(
        f"{cand}: not cached" in message
        for cand in ("large-v3", "medium.en", "small.en", "base.en")
    )
    assert "tays download" in message
    assert "NVIDIA driver" not in message


def test_a_backend_failure_cuda_ladder_keeps_the_driver_hint(model_factory):
    # Device/backend causes keep the driver hint — the enumeration precedes
    # it, so the hint is no longer the whole story.
    engine.runtime.CFG["device"] = "cuda"
    model_factory.install(fail=lambda name, device: True)
    with pytest.raises(RuntimeError) as raised:
        engine.build_model()
    message = str(raised.value)
    assert "large-v3: RuntimeError: backend failure" in message
    assert "NVIDIA driver" in message


def test_cpu_load_failure_propagates_without_a_misleading_runtime(model_factory):
    engine.runtime.CFG["device"] = "cpu"
    model_factory.install(fail=lambda *_: True)
    with pytest.raises(RuntimeError, match="unavailable"):
        engine.build_model()
    assert engine.runtime.RUNTIME == {}


# ---- the auto CPU rung walks the ladder (#870) ----------------------------------


def test_auto_cpu_rung_walks_the_ladder_when_the_configured_model_is_uncached(
    model_factory,
):
    # #870: the auto CPU rung reaches the same single-owner ladder the GPU
    # walk and preflight consult (#782): preflight allows a start when any
    # rung is cached, so a machine with a dead GPU gets working degraded
    # dictation on whichever rung is cached. The configured model is rung
    # 1, so the all-cached case is unchanged.
    from huggingface_hub.errors import LocalEntryNotFoundError

    model_factory.install(
        fail=lambda name, device: (
            LocalEntryNotFoundError("no local copy")
            if device == "cuda" or name == "large-v3"
            else False
        )
    )
    result = engine.build_model()
    assert (result.name, result.device) == ("medium.en", "cpu")
    assert engine.runtime.RUNTIME == {"model": "medium.en", "device": "cpu"}


def test_auto_cpu_terminal_error_enumerates_every_rungs_cause(model_factory):
    # #870: when no rung loads on CPU either, the terminal error names
    # every rung's cause (the #765 pattern) — the classified category,
    # never the backend's raw text — and nothing is selected.
    model_factory.install(fail=lambda name, device: RuntimeError("private-sentinel"))
    with pytest.raises(RuntimeError) as raised:
        engine.build_model()
    message = str(raised.value)
    for cand in ("large-v3", "medium.en", "small.en", "base.en"):
        assert f"{cand}: RuntimeError: backend failure" in message
    assert "private-sentinel" not in message
    assert engine.runtime.RUNTIME == {}


def test_auto_cpu_all_rungs_uncached_names_the_download_hint(model_factory):
    # #870: with every rung merely uncached on CPU, the actionable hint is
    # the download — the same rule the GPU ladder's terminal error follows.
    from huggingface_hub.errors import LocalEntryNotFoundError

    model_factory.install(
        fail=lambda name, device: LocalEntryNotFoundError("no local copy")
    )
    with pytest.raises(RuntimeError) as raised:
        engine.build_model()
    message = str(raised.value)
    assert all(
        f"{cand}: not cached" in message
        for cand in ("large-v3", "medium.en", "small.en", "base.en")
    )
    assert "tays download" in message


@pytest.mark.parametrize("strict", [True, False])
def test_every_gpu_ladder_and_cpu_load_is_cache_only(model_factory, strict):
    # Inference loads are cache-only under either strict_offline value:
    # unchecking it disables the process guard, not the Hub.
    engine.runtime.CFG["strict_offline"] = strict
    model_factory.install(fail=lambda name, device: device == "cuda")
    engine.build_model()
    assert all(
        options["local_files_only"] is True for _, options in model_factory.calls
    )


# ---- the cache-miss hint ------------------------------------------------------


def test_an_uncached_model_raises_the_setup_hint(monkeypatch):
    # A strict-offline load of a model that was never downloaded surfaces
    # the one fixed cache-miss hint — not the raw hub error.
    from huggingface_hub.errors import LocalEntryNotFoundError

    monkeypatch.setattr(
        engine.runtime,
        "CFG",
        {"device": "cpu", "model_name": "large-v3", "cpu_threads": 2},
    )
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})

    def not_cached(name, **kwargs):
        raise LocalEntryNotFoundError("no local copy of the model")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=not_cached)
    )
    with pytest.raises(models.ModelSetupError) as excinfo:
        engine.build_model()
    assert str(excinfo.value) == models.NOT_CACHED_HINT
    assert isinstance(excinfo.value.__cause__, LocalEntryNotFoundError)
    assert engine.runtime.RUNTIME == {}  # no misleading runtime state


# ---- the NVIDIA preload (best effort, never fatal) ------------------------------


def test_preload_gives_up_when_site_packages_cannot_be_listed(monkeypatch):
    def boom():
        raise RuntimeError("no site packages here")

    monkeypatch.setattr(models.site, "getsitepackages", boom)
    # A listing failure must not escape: preloading is best effort.
    assert models._preload_nvidia() is None


def test_preload_loads_a_present_nvidia_library(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages"
    lib = site_packages / "nvidia" / "cublas" / "lib"
    lib.mkdir(parents=True)
    (lib / "libcublas.so.12").write_bytes(b"stub")
    monkeypatch.setattr(models.site, "getsitepackages", lambda: [str(site_packages)])
    loaded = []
    monkeypatch.setattr(models.ctypes, "CDLL", lambda path, mode: loaded.append(path))
    models._preload_nvidia()
    # The one present library is preloaded; the absent ones are skipped.
    assert loaded == [str(lib / "libcublas.so.12")]


def test_preload_tolerates_a_library_that_will_not_load(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages"
    lib = site_packages / "nvidia" / "cuda_nvrtc" / "lib"
    lib.mkdir(parents=True)
    (lib / "libnvrtc.so.12").write_bytes(b"stub")
    monkeypatch.setattr(models.site, "getsitepackages", lambda: [str(site_packages)])

    def unloadable(path, mode):
        raise OSError("dlopen failed")

    monkeypatch.setattr(models.ctypes, "CDLL", unloadable)
    # A library that is present but unloadable must never be fatal.
    models._preload_nvidia()


# ---- the CUDA runtime-library probe (#553): what `tays doctor` reports --------


def test_cuda_runtime_present_when_the_pip_wheel_ships_cublas(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages"
    lib = site_packages / "nvidia" / "cublas" / "lib"
    lib.mkdir(parents=True)
    (lib / "libcublas.so.12").write_bytes(b"stub")
    monkeypatch.setattr(models.site, "getsitepackages", lambda: [str(site_packages)])
    assert models.cuda_runtime_present() is True


def test_cuda_runtime_missing_without_wheel_or_system_library(monkeypatch):
    monkeypatch.setattr(models.site, "getsitepackages", lambda: ["/nonexistent"])

    def _fail(name, *args, **kwargs):
        raise OSError(f"{name}: cannot open shared object file")

    monkeypatch.setattr(models.ctypes, "CDLL", _fail)
    assert models.cuda_runtime_present() is False


def test_cuda_runtime_present_via_the_system_loader(monkeypatch):
    # No pip wheels, but the system loader resolves the exact soname the
    # backend dlopens (a distro CUDA 12 package): the first-inference
    # dlopen would succeed.
    monkeypatch.setattr(models.site, "getsitepackages", lambda: ["/nonexistent"])
    monkeypatch.setattr(models.ctypes, "CDLL", lambda name, *args, **kwargs: None)
    assert models.cuda_runtime_present() is True


def test_cuda_runtime_probe_asks_the_loader_for_the_exact_soname(monkeypatch):
    # The probe must resolve libcublas.so.12 — the soname CTranslate2
    # dlopens at first inference (#553) — not merely any libcublas (#781).
    monkeypatch.setattr(models.site, "getsitepackages", lambda: ["/nonexistent"])
    asked = []

    def _record(name, *args, **kwargs):
        asked.append(name)
        raise OSError(name)

    monkeypatch.setattr(models.ctypes, "CDLL", _record)
    assert models.cuda_runtime_present() is False
    assert asked == ["libcublas.so.12"]


def test_cuda_runtime_absent_when_only_a_newer_cublas_major_resolves(monkeypatch):
    # A CUDA 13 host (#781): the loader resolves libcublas.so.13 (and the
    # unversioned .so), but the backend dlopens libcublas.so.12. The old
    # find_library("cublas") probe answered True here — so the #559 fixer
    # never offered the runtime, and doctor called it healthy while every
    # whisper session landed on CPU.
    monkeypatch.setattr(models.site, "getsitepackages", lambda: ["/nonexistent"])

    def _loader(name, *args, **kwargs):
        if name == "libcublas.so.12":
            raise OSError(f"{name}: cannot open shared object file")
        return None

    monkeypatch.setattr(models.ctypes, "CDLL", _loader)
    monkeypatch.setattr(
        models.ctypes.util, "find_library", lambda name: "/usr/lib/libcublas.so.13"
    )
    assert models.cuda_runtime_present() is False


def test_the_ladder_never_re_matches_formatted_category_text():
    """#799: the diagnosis branches on ``FailureKind`` members, never on
    substring-matching the formatted cause text. Re-matching is how a
    reworded category silently reroutes the diagnosis — the CUDA runtime
    case degrading to the generic driver hint with nothing failing. The
    scan keeps the chain structured: no fragment of a category in a
    comparison position. Match positions only, so docstrings and comments
    may still quote the text."""
    import ast
    from pathlib import Path

    from type_as_you_speak.engines import FailureKind

    tree = ast.parse(Path(models.__file__).read_text(encoding="utf-8"))
    kinds = [member.value.casefold() for member in FailureKind]

    def literals(node):
        """The string constants a match operation would compare against."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, (ast.Tuple, ast.List)):
            return [text for element in node.elts for text in literals(element)]
        return []

    offenders = []
    for node in ast.walk(tree):
        matched = []
        if isinstance(node, ast.Compare):
            for op, comparator in zip(node.ops, node.comparators, strict=True):
                if isinstance(op, (ast.In, ast.NotIn)):
                    matched += literals(node.left) + literals(comparator)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("endswith", "startswith")
            and node.args
        ):
            matched += literals(node.args[0])
        for text in matched:
            folded = text.casefold()
            if any(fragment in folded or folded in fragment for fragment in kinds):
                offenders.append(f"models.py:{node.lineno}: {text!r}")
    assert not offenders, (
        "the failure diagnosis branches on FailureKind, not on formatted "
        f"text — remove the substring match: {offenders}"
    )
