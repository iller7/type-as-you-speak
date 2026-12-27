import tomllib
from pathlib import Path

from type_as_you_speak import config


def test_sample_config_and_defaults_agree_on_keys():
    """#588: config/default.toml is the shipped sample (and the generated
    reference's source) while DEFAULTS is the runtime truth — a key in
    only one of them lies in one of the two places users look."""
    sample = tomllib.loads(
        (Path(__file__).resolve().parents[2] / "config" / "default.toml").read_text(
            encoding="utf-8"
        )
    )
    assert set(sample) == set(config.DEFAULTS), (
        f"only in sample: {sorted(set(sample) - set(config.DEFAULTS))}; "
        f"only in DEFAULTS: {sorted(set(config.DEFAULTS) - set(sample))}"
    )
    assert sample["debug_head"] == config.DEFAULTS["debug_head"]


def test_config_precedence_and_unknown_keys(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text(
        'model_name = "base.en"\nunknown = "ignored"\nreview_mode = false\n'
    )
    assert config.load_config()["model_name"] == "base.en"
    monkeypatch.setenv("DICTATE_MODEL", "tiny.en")
    loaded = config.load_config()
    assert loaded["model_name"] == "tiny.en"
    assert "unknown" not in loaded
    # review_mode was removed (#471): a config written by an older version
    # still loads — the stale key is ignored, never fatal.
    assert "review_mode" not in loaded


def test_replace_at_end_default_and_env(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # Default ON (#468): the final transcript replaces the dictated span.
    assert config.load_config()["replace_at_end"] is True
    monkeypatch.setenv("DICTATE_REPLACE_AT_END", "0")
    assert config.load_config()["replace_at_end"] is False


def test_voice_commands_default_and_env(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # Default ON (#430): the design decision is always-on whole-utterance
    # matching; the toggle is the escape hatch, not the default state.
    assert config.load_config()["voice_commands"] is True
    assert config.load_config()["voice_commands_file"] == ""
    monkeypatch.setenv("DICTATE_VOICE_COMMANDS", "0")
    assert config.load_config()["voice_commands"] is False
    monkeypatch.setenv("DICTATE_VOICE_COMMANDS_FILE", "/tmp/commands.txt")
    assert config.load_config()["voice_commands_file"] == "/tmp/commands.txt"
    # The shared _env_bool contract: anything outside the truthy set is off.
    monkeypatch.setenv("DICTATE_VOICE_COMMANDS", "invalid")
    assert config.load_config()["voice_commands"] is False


def test_invalid_environment_value_keeps_default(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_CPU_THREADS", "invalid")
    assert config.load_config()["cpu_threads"] == config.DEFAULTS["cpu_threads"]


def test_default_lists_are_not_shared(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config.load_config()["hallucination_tails"].append("test phrase")
    assert "test phrase" not in config.load_config()["hallucination_tails"]


def test_grouped_file_values_are_overridden_by_environment(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('[model]\nmodel_name = "base.en"\ncpu_threads = 4\n')
    monkeypatch.setenv("DICTATE_CPU_THREADS", "6")
    loaded = config.load_config()
    assert loaded["model_name"] == "base.en"
    assert loaded["cpu_threads"] == 6


def test_invalid_environment_override_preserves_a_valid_file_value(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text("cpu_threads = 4\n")
    monkeypatch.setenv("DICTATE_CPU_THREADS", "not an integer")
    assert config.load_config()["cpu_threads"] == 4


def test_silence_timeout_default_environment_and_zero(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.load_config()["silence_timeout_s"] == 20.0
    monkeypatch.setenv("DICTATE_SILENCE_TIMEOUT_S", "45")
    assert config.load_config()["silence_timeout_s"] == 45.0
    # 0 is a meaningful value (off), not an invalid one.
    monkeypatch.setenv("DICTATE_SILENCE_TIMEOUT_S", "0")
    assert config.load_config()["silence_timeout_s"] == 0.0


def test_invalid_silence_timeout_keeps_default(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_SILENCE_TIMEOUT_S", "never")
    assert (
        config.load_config()["silence_timeout_s"]
        == config.DEFAULTS["silence_timeout_s"]
    )


def test_malformed_toml_does_not_prevent_environment_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('model_name = "unterminated\n')
    monkeypatch.setenv("DICTATE_MODEL", "tiny.en")
    assert config.load_config()["model_name"] == "tiny.en"


def test_engine_defaults_to_whisper_and_validates(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    # A legacy config without the key resolves to whisper (migration).
    path.write_text('model_name = "base.en"\n')
    assert config.load_config()["engine"] == "whisper"
    # The value is normalised (case/whitespace).
    path.write_text('engine = " WHISPER "\n')
    assert config.load_config()["engine"] == "whisper"
    # An unknown engine falls back to whisper — a session must never brick.
    path.write_text('engine = "not-an-engine"\n')
    assert config.load_config()["engine"] == "whisper"
    # The environment override is validated the same way.
    monkeypatch.setenv("DICTATE_ENGINE", "not-an-engine")
    assert config.load_config()["engine"] == "whisper"


def test_commit_lag_floors_per_engine():
    from type_as_you_speak import runtime

    # #288 install-tools walk (2026-12-15): a lag below the floor committed
    # words before readings settled — duplicates and dropped words. The
    # floors keep whisper/parakeet word timing stable; granite's blob gate
    # survives a re-decode and tolerates the shorter lag. Cohere shares the
    # whisper word gate (#690), so it starts at the word-gate precedent.
    assert runtime.COMMIT_LAG_FLOORS_S == {
        "whisper": 2.5,
        "granite": 0.5,
        "parakeet": 2.5,
        "cohere": 2.5,
    }
    assert runtime.commit_lag_for(0.5, "whisper") == 2.5
    assert runtime.commit_lag_for(0.1, "parakeet") == 2.5
    assert runtime.commit_lag_for(0.5, "granite") == 0.5
    assert runtime.commit_lag_for(0.1, "granite") == 0.5
    assert runtime.commit_lag_for(3.0, "granite") == 3.0  # above the floor: kept
    assert runtime.commit_lag_for(0.5, "cohere") == 2.5
    assert runtime.commit_lag_for(0.5, "unregistered") == 2.5  # unknown: whisper stance
    # the import-time value goes through the same policy
    assert runtime.COMMIT_LAG_S == runtime.commit_lag_for(
        float(runtime.CFG["commit_lag_s"]), runtime.ENGINE
    )


# ---- text cleanup (tier 1, #454) ------------------------------------------------


def test_cleanup_defaults_are_off_and_conservative(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = config.load_config()
    assert cfg["cleanup_text"] is False, "cleanup must be opt-in"
    assert cfg["cleanup_fillers"] == ["um", "uh", "erm"]
    assert cfg["cleanup_rules"] == []
    assert cfg["cleanup_fillers_file"] == ""
    assert cfg["cleanup_rules_file"] == ""


def test_cleanup_defaults_are_not_shared(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config.load_config()["cleanup_fillers"].append("test filler")
    config.load_config()["cleanup_rules"].append("drop-after: test")
    fresh = config.load_config()
    assert "test filler" not in fresh["cleanup_fillers"]
    assert fresh["cleanup_rules"] == []


def test_cleanup_model_defaults_off_and_env_overrides(tmp_path, monkeypatch):
    # #455: the session-end model pass is opt-in like the rest of cleanup.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.load_config()["cleanup_model"] is False
    monkeypatch.setenv("DICTATE_CLEANUP_MODEL", "yes")
    assert config.load_config()["cleanup_model"] is True


def test_cleanup_env_overrides(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_CLEANUP", "yes")
    monkeypatch.setenv("DICTATE_CLEANUP_FILLERS", "euh, bah;hmm")
    monkeypatch.setenv("DICTATE_CLEANUP_RULES_FILE", "/tmp/sentinel-rules.txt")
    cfg = config.load_config()
    assert cfg["cleanup_text"] is True
    assert cfg["cleanup_fillers"] == ["euh", "bah", "hmm"]
    assert cfg["cleanup_rules_file"] == "/tmp/sentinel-rules.txt"


def test_cleanup_env_list_empty_entries_are_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_CLEANUP_FILLERS", " um ,, uh ; ")
    assert config.load_config()["cleanup_fillers"] == ["um", "uh"]


# ---- replacements (#457) ---------------------------------------------------------


def test_replacement_defaults_are_empty(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = config.load_config()
    # An empty table is off — there is no separate toggle.
    assert cfg["replacements"] == []
    assert cfg["replacements_file"] == ""


def test_replacement_defaults_are_not_shared(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config.load_config()["replacements"].append("test => sentinel")
    fresh = config.load_config()
    assert fresh["replacements"] == []


def test_replacement_env_overrides(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_REPLACEMENTS", "js => JavaScript; node js => Node.js")
    monkeypatch.setenv("DICTATE_REPLACEMENTS_FILE", "/tmp/sentinel-replacements.txt")
    cfg = config.load_config()
    assert cfg["replacements"] == ["js => JavaScript", "node js => Node.js"]
    assert cfg["replacements_file"] == "/tmp/sentinel-replacements.txt"


# ---- user text hook (#456) ---------------------------------------------------------


def test_text_hook_defaults_empty(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # Opt-in, default off: an empty path means no hook ever runs.
    assert config.load_config()["text_hook"] == ""


def test_text_hook_file_and_env_overrides(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('text_hook = "~/bin/rewrite.sh"\n')
    assert config.load_config()["text_hook"] == "~/bin/rewrite.sh"
    monkeypatch.setenv("DICTATE_TEXT_HOOK", "/tmp/sentinel-hook.sh")
    assert config.load_config()["text_hook"] == "/tmp/sentinel-hook.sh"


def test_text_hook_timeout_default_file_and_env_overrides(tmp_path, monkeypatch):
    # Decision Q2 (#456, 2026-12-23): the timeout bound is configurable;
    # the default stays the implemented 30 s.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.load_config()["text_hook_timeout_s"] == 30.0
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text("text_hook_timeout_s = 12.5\n")
    assert config.load_config()["text_hook_timeout_s"] == 12.5
    monkeypatch.setenv("DICTATE_TEXT_HOOK_TIMEOUT_S", "7")
    assert config.load_config()["text_hook_timeout_s"] == 7.0
    # The shared _ENV_MAP contract: an unconvertible override keeps the
    # configured value.
    monkeypatch.setenv("DICTATE_TEXT_HOOK_TIMEOUT_S", "never")
    assert config.load_config()["text_hook_timeout_s"] == 12.5


def test_transcript_history_defaults_and_env(tmp_path, monkeypatch):
    # #626: history is on by default (local-only); env can still turn it off.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    loaded = config.load_config()
    assert loaded["transcript_history"] is True
    monkeypatch.setenv("DICTATE_TRANSCRIPT_HISTORY", "0")
    loaded = config.load_config()
    assert loaded["transcript_history"] is False
    monkeypatch.delenv("DICTATE_TRANSCRIPT_HISTORY")
    assert loaded["history_retention"] == "off"
    monkeypatch.setenv("DICTATE_TRANSCRIPT_HISTORY", "1")
    monkeypatch.setenv("DICTATE_HISTORY_RETENTION", "7d")
    loaded = config.load_config()
    assert loaded["transcript_history"] is True
    assert loaded["history_retention"] == "7d"


def test_transcript_history_file_values(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('transcript_history = true\nhistory_retention = "30d"\n')
    loaded = config.load_config()
    assert loaded["transcript_history"] is True
    assert loaded["history_retention"] == "30d"


def test_input_device_default_and_env_override(tmp_path, monkeypatch):
    # #431: the capture device is selectable without environment variables.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.load_config()["input_device"] == "default"
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('input_device = "alsa_input.webcam"\n')
    assert config.load_config()["input_device"] == "alsa_input.webcam"
    # DICTATE_INPUT keeps working as the per-run override on top.
    monkeypatch.setenv("DICTATE_INPUT", "alsa_input.headset")
    assert config.load_config()["input_device"] == "alsa_input.headset"


def test_reset_to_defaults_backs_up_and_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir(parents=True)
    path.write_text('model_name = "tiny.en"\n')
    backup = config.reset_to_defaults('model_name = "base.en"\n')
    assert backup is not None and backup.is_file()
    assert backup.read_text() == 'model_name = "tiny.en"\n'
    assert path.read_text() == 'model_name = "base.en"\n'


def test_reset_to_defaults_without_an_existing_config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.reset_to_defaults("fresh\n") is None
    assert config.user_config_path().read_text() == "fresh\n"
