"""Config validation warnings (issue #436): `config.config_warnings()`
turns silently-ignored mistakes - unparseable files, unknown keys, wrong
types, failed env overrides, unknown engines - into visible signals.

The contract has two halves: the warnings are additive (load_config()'s
behaviour for valid configs is untouched; invalid input keeps its existing
fallback) and redaction-safe (a warning names keys and positions, never
values - values can be hotwords, private paths or credentials)."""

from type_as_you_speak import config


def _write_config(text: str) -> None:
    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_a_valid_config_has_no_warnings():
    _write_config(
        "\n".join(
            [
                'model_name = "small.en"',
                "device = 'auto'",
                "strict_offline = true",
                "type_ms = 12",
                'hotwords = "alpha, beta"',
                "cleanup_rules = ['drop-after: um']",
            ]
        )
        + "\n"
    )
    assert config.config_warnings() == []


def test_no_config_file_and_no_overrides_has_no_warnings():
    assert config.config_warnings() == []


def test_an_unknown_key_warns_but_is_still_dropped():
    # The warning is the new signal; the drop behaviour is unchanged.
    _write_config('moodle_name = "small.en"\nmodel_name = "base.en"\n')
    warnings = config.config_warnings()
    assert any("moodle_name" in w for w in warnings), warnings
    # Behaviour contract: unknown keys never crash and never take effect.
    cfg = config.load_config()
    assert "moodle_name" not in cfg
    assert cfg["model_name"] == "base.en"


def test_a_wrong_typed_value_warns_and_names_the_key_only():
    _write_config('type_ms = "fast"\n')
    warnings = config.config_warnings()
    assert any("type_ms" in w for w in warnings), warnings


def test_each_default_family_has_its_own_expectation():
    _write_config(
        "\n".join(
            [
                'strict_offline = "maybe"',  # bool slot, text value
                "device = 7",  # text slot, number value
                "hotwords = 42",  # text slot, number value
                "cleanup_rules = 'drop-after: um'",  # list slot, text value
            ]
        )
        + "\n"
    )
    warnings = config.config_warnings()
    joined = "\n".join(warnings)
    assert "strict_offline" in joined
    assert "device" in joined
    assert "hotwords" in joined
    assert "cleanup_rules" in joined


def test_a_numeric_value_in_a_numeric_slot_is_fine():
    # int where float is expected (commit_lag_s = 2) works everywhere the
    # code reads it - a warning there would be noise on a valid config.
    _write_config("commit_lag_s = 2\n")
    assert config.config_warnings() == []


def test_a_float_in_an_int_slot_warns_as_the_text_says():
    # #807: the other direction is the type error the text promises —
    # "a whole number" — and the env path rejects it the same way (its
    # int conversion fails). Additive signal only: the value still loads.
    _write_config("type_ms = 10.5\n")
    warnings = config.config_warnings()
    assert any("type_ms" in w and "whole number" in w for w in warnings), warnings
    assert config.load_config()["type_ms"] == 10.5


def test_an_unparseable_file_warns_and_never_crashes():
    _write_config('model_name = "base.en\n')  # unterminated string
    warnings = config.config_warnings()
    assert warnings, "a broken config file must not pass silently"
    # Behaviour contract: the existing fallback stands - defaults (with env
    # recovery), no exception.
    cfg = config.load_config()
    assert cfg["model_name"] == config.DEFAULTS["model_name"]


def test_invalid_utf8_warns_without_leaking_the_file_content():
    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'model_name = "\xff\xfe private text"\n')
    warnings = config.config_warnings()
    assert warnings, "a file that cannot be decoded must not pass silently"
    joined = "\n".join(warnings)
    assert "private text" not in joined
    # Behaviour contract: the existing fallback stands.
    assert config.load_config()["model_name"] == config.DEFAULTS["model_name"]


def test_a_failed_env_override_warns_by_name_never_by_value(monkeypatch):
    monkeypatch.setenv("DICTATE_TYPE_MS", "s3cr3t")
    warnings = config.config_warnings()
    assert any("DICTATE_TYPE_MS" in w for w in warnings), warnings
    assert not any("s3cr3t" in w for w in warnings), "env values stay out"
    # Behaviour contract: the failed override keeps the configured value.
    assert config.load_config()["type_ms"] == config.DEFAULTS["type_ms"]


def test_a_valid_env_override_has_no_warning(monkeypatch):
    monkeypatch.setenv("DICTATE_TYPE_MS", "15")
    assert config.config_warnings() == []
    assert config.load_config()["type_ms"] == 15


def test_an_unknown_engine_warns_and_falls_back_to_whisper():
    _write_config('engine = "whispers"\n')
    warnings = config.config_warnings()
    assert any("whispers" in w for w in warnings), warnings
    # Behaviour contract: the fallback stands - a session never bricks.
    assert config.load_config()["engine"] == "whisper"


def test_warnings_never_carry_config_values():
    # The hotwords value is the canonical private value; it must not reach
    # any warning, whatever else is wrong in the same file.
    _write_config(
        "\n".join(
            [
                'hotwords = "project nightingale, doctor watson"',
                "moodle_name = 'project nightingale'",
                "type_ms = 'project nightingale'",
            ]
        )
        + "\n"
    )
    joined = "\n".join(config.config_warnings())
    assert "nightingale" not in joined
    assert "watson" not in joined


def test_warnings_are_ordered_file_first_then_env(monkeypatch):
    _write_config("moodle_name = 1\n")
    monkeypatch.setenv("DICTATE_CPU_THREADS", "many")
    warnings = config.config_warnings()
    assert len(warnings) >= 2
    assert "moodle_name" in warnings[0]
    assert any("DICTATE_CPU_THREADS" in w for w in warnings[1:])


# ---- user text hook validation (#456) ------------------------------------------------


def test_a_configured_hook_must_exist_and_be_executable(tmp_path):
    # The issue's config-time validation: exists + executable bit. The
    # warning names the key, never the path (a path can be private).
    hook = tmp_path / "sentinel-private-hook.sh"
    hook.write_text("#!/bin/sh\ncat\n")
    hook.chmod(0o644)  # readable but NOT executable
    _write_config(f'text_hook = "{hook}"\n')
    warnings = config.config_warnings()
    assert any("text_hook" in w for w in warnings), warnings
    assert not any(str(hook) in w for w in warnings), "the path stays out"
    # Behaviour contract: the value still loads — the session falls back to
    # the original text at commit time, the config is not rewritten.
    assert config.load_config()["text_hook"] == str(hook)


def test_an_executable_hook_has_no_warning(tmp_path):
    hook = tmp_path / "rewrite.sh"
    hook.write_text("#!/bin/sh\ncat\n")
    hook.chmod(0o755)
    _write_config(f'text_hook = "{hook}"\n')
    assert config.config_warnings() == []


def test_an_empty_hook_path_has_no_warning():
    # "" = off: nothing to validate, no warning.
    _write_config('text_hook = ""\n')
    assert config.config_warnings() == []


def test_a_missing_hook_file_warns_by_key_never_by_path(tmp_path):
    missing = tmp_path / "sentinel-private" / "gone.sh"
    _write_config(f'text_hook = "{missing}"\n')
    warnings = config.config_warnings()
    assert any("text_hook" in w for w in warnings), warnings
    assert not any("sentinel-private" in w for w in warnings), "the path stays out"


def test_the_env_hook_override_is_validated_too(tmp_path, monkeypatch):
    monkeypatch.setenv("DICTATE_TEXT_HOOK", str(tmp_path / "sentinel-gone.sh"))
    warnings = config.config_warnings()
    assert any("text_hook" in w for w in warnings), warnings
    assert not any("sentinel" in w for w in warnings), "the path stays out"


def test_a_wrong_typed_hook_timeout_warns_and_keeps_loading():
    # The timeout bound is a number slot (decision Q2, #456): the generic
    # type check applies — a text value warns by key, and load_config()'s
    # additive behaviour is untouched.
    _write_config('text_hook_timeout_s = "soon"\n')
    warnings = config.config_warnings()
    assert any("text_hook_timeout_s" in w for w in warnings), warnings
    assert any("expected a number" in w for w in warnings), warnings
    assert config.load_config()["text_hook_timeout_s"] == "soon"


def test_a_whole_number_hook_timeout_has_no_warning():
    # An int where a float is expected is valid everywhere the code reads
    # it — no warning noise on a valid config.
    _write_config("text_hook_timeout_s = 45\n")
    assert config.config_warnings() == []
