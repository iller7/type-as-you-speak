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


def test_copy_on_end_default_and_env(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # Default ON (#1030): the final transcript reaches the clipboard at
    # session end unless the user opts out — the maintainer's QA pass
    # ("it is not automatically added to the copy buffer") turned the
    # opt-in's discoverability into the default.
    assert config.load_config()["copy_on_end"] is True
    monkeypatch.setenv("DICTATE_COPY_ON_END", "0")
    assert config.load_config()["copy_on_end"] is False


def test_copy_on_end_shipped_samples_agree_with_the_default():
    """#1030 x #580: the value lives in the runtime default AND both
    shipped samples (config/ and the package data) — a sample still
    saying false seeds a user's first config with the old behaviour."""
    assert config.DEFAULTS["copy_on_end"] is True
    root = Path(__file__).resolve().parents[2]
    for path in (
        root / "config" / "default.toml",
        Path(config.__file__).parent / "data" / "default.toml",
    ):
        sample = tomllib.loads(path.read_text(encoding="utf-8"))
        assert sample["copy_on_end"] is True, f"{path} still seeds the opt-in"


def test_diagnostics_default_and_env(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # Default ON (#965): the diagnostic log family writes unless the user
    # turns the master switch off — an existing install never changes.
    assert config.load_config()["diagnostics"] is True
    monkeypatch.setenv("DICTATE_DIAGNOSTICS", "0")
    assert config.load_config()["diagnostics"] is False


def test_voice_commands_default_and_env(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # Default OFF (#968): the #430 slice shipped always-on in v0.12.0 and
    # v0.13.0, but desktop QA found the exact-phrase matching fiddly — the
    # feature is opt-in now, and the toggle is how you turn it on.
    assert config.load_config()["voice_commands"] is False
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
    # survives a re-decode and tolerates the shorter lag. Cohere's floor is
    # #753's measured sweet spot: its chat-template readings prefix-match
    # best at 1.5 s, and holding longer drifts (duplicates/drops), so the
    # whisper word-gate precedent does not transfer.
    assert runtime.COMMIT_LAG_FLOORS_S == {
        "whisper": 2.5,
        "granite": 0.5,
        "parakeet": 2.5,
        "cohere": 1.5,
    }
    assert runtime.commit_lag_for(0.5, "whisper") == 2.5
    assert runtime.commit_lag_for(0.1, "parakeet") == 2.5
    assert runtime.commit_lag_for(0.5, "granite") == 0.5
    assert runtime.commit_lag_for(0.1, "granite") == 0.5
    assert runtime.commit_lag_for(3.0, "granite") == 3.0  # above the floor: kept
    assert runtime.commit_lag_for(0.5, "cohere") == 1.5
    assert runtime.commit_lag_for(0.5, "unregistered") == 2.5  # unknown: whisper stance
    # the import-time value goes through the same policy
    assert runtime.COMMIT_LAG_S == runtime.commit_lag_for(
        float(runtime.CFG["commit_lag_s"]), runtime.ENGINE
    )


def test_commit_lag_floor_and_model_keys_are_config_owned():
    from type_as_you_speak import config, runtime

    # The commit-lag floor has one owner the session (commit_lag_for) and
    # the settings spin share (#783): an unknown engine takes whisper's
    # floor from the table, never a stray literal the two could diverge on.
    assert runtime.commit_lag_floor_for("whisper") == 2.5
    assert runtime.commit_lag_floor_for("granite") == 0.5
    assert (
        runtime.commit_lag_floor_for("unregistered")
        == runtime.COMMIT_LAG_FLOORS_S["whisper"]
    )
    # The engine -> model-key mapping and the default model come from
    # config — doctor's report reads them instead of a private copy (#783).
    assert config.model_key_for("whisper") == "model_name"
    assert config.model_key_for("granite") == "granite_model"
    assert config.model_key_for("parakeet") == "parakeet_model"
    assert config.model_key_for("cohere") == "cohere_model"
    assert config.model_key_for("unregistered") == "model_name"
    for engine in ("whisper", "granite", "parakeet", "cohere"):
        assert (
            config.default_model_for(engine)
            == config.DEFAULTS[config.model_key_for(engine)]
        )


# ---- text cleanup (tier 1, #454) ------------------------------------------------


def test_cleanup_defaults_are_on_and_conservative(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = config.load_config()
    assert cfg["cleanup_text"] is True, "cleanup is on by default (#1078)"
    assert cfg["cleanup_fillers"] == ["um", "uh", "erm"]
    # #865: the defaults carry worked sample lines — active values, active
    # now that cleanup is on by default. Validity is pinned below.
    assert cfg["cleanup_rules"] == [
        "drop-after: oops",
        "keep-after: I mean",
        "keep-after: no wait",
    ]
    assert cfg["cleanup_fillers_file"] == ""
    assert cfg["cleanup_rules_file"] == ""


def test_cleanup_defaults_are_not_shared(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config.load_config()["cleanup_fillers"].append("test filler")
    config.load_config()["cleanup_rules"].append("drop-after: test")
    fresh = config.load_config()
    assert "test filler" not in fresh["cleanup_fillers"]
    # The sample lines come back fresh; the mutation never leaks into them.
    assert fresh["cleanup_rules"] == [
        "drop-after: oops",
        "keep-after: I mean",
        "keep-after: no wait",
    ]


def test_default_sample_rules_are_validated_before_after():
    """#865: every shipped sample line is pinned through the real pass —
    the #827 discipline applied to the defaults: the lines users see in the
    settings window can never drift from the behaviour."""
    from type_as_you_speak import text

    samples = config.DEFAULTS["cleanup_rules"]
    assert samples == [
        "drop-after: oops",
        "keep-after: I mean",
        "keep-after: no wait",
    ]
    rules, bad = config.cleanup_rule_entries(samples, "")
    assert bad == 0
    assert rules == [
        ("drop-after", "oops"),
        ("keep-after", "I mean"),
        ("keep-after", "no wait"),
    ]
    fillers = config.DEFAULTS["cleanup_fillers"]
    # One trailing-retraction drop and two correction-marker keeps.
    assert (
        text.cleanup_dictation(
            "send the report oops that was the draft", fillers, rules
        )
        == "send the report"
    )
    assert (
        text.cleanup_dictation("the small box, I mean the bigger box", fillers, rules)
        == "the bigger box"
    )
    assert (
        text.cleanup_dictation(
            "let's meet at five no wait six is better", fillers, rules
        )
        == "six is better"
    )


def test_explicit_empty_cleanup_rules_stays_empty(tmp_path, monkeypatch):
    """#865: the samples reach configs that never set the key; a user
    config with an explicit empty list stays empty (the merge semantics
    are unchanged — the user file overrides DEFAULTS)."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_path = tmp_path / "type-as-you-speak" / "config.toml"
    cfg_path.parent.mkdir(parents=True)
    cfg_path.write_text("cleanup_rules = []\n", encoding="utf-8")
    cfg = config.load_config()
    assert cfg["cleanup_rules"] == []


def test_cleanup_text_false_in_a_user_config_stays_off(tmp_path, monkeypatch):
    """#1078 compat: the on-by-default reaches fresh installs and users who
    remove the key; a file that already says false stays off (the user file
    overrides DEFAULTS, so the breaking-change boundary holds)."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_path = tmp_path / "type-as-you-speak" / "config.toml"
    cfg_path.parent.mkdir(parents=True)
    cfg_path.write_text("cleanup_text = false\n", encoding="utf-8")
    assert config.load_config()["cleanup_text"] is False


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
    # #873: the env channel carries the file's lines-only format — entries
    # are newline-separated. This test used to pin semicolon-separated
    # entries: an env-only format the file channel contradicted, the
    # split the audit flagged.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_REPLACEMENTS", "js => JavaScript\nnode js => Node.js")
    monkeypatch.setenv("DICTATE_REPLACEMENTS_FILE", "/tmp/sentinel-replacements.txt")
    cfg = config.load_config()
    assert cfg["replacements"] == ["js => JavaScript", "node js => Node.js"]
    assert cfg["replacements_file"] == "/tmp/sentinel-replacements.txt"


def test_replacement_env_keeps_commas_in_a_phrase(tmp_path, monkeypatch):
    # #873: the lines-only contract survives the env channel — a comma
    # inside a phrase is content, exactly as in the file channel (the
    # audit's reproduction: the file kept the entry whole while env
    # truncated it mid-phrase).
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_REPLACEMENTS", "hello => world, again")
    assert config.load_config()["replacements"] == ["hello => world, again"]


def test_cleanup_rules_env_keeps_commas_in_a_phrase(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DICTATE_CLEANUP_RULES", "drop-after: note, the real")
    assert config.load_config()["cleanup_rules"] == ["drop-after: note, the real"]


def test_env_list_blank_lines_are_dropped(tmp_path, monkeypatch):
    # The file contract ignores blank lines; the env channel matches.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv(
        "DICTATE_CLEANUP_RULES", " drop-after: one \n\n  drop-after: two \n"
    )
    assert config.load_config()["cleanup_rules"] == [
        "drop-after: one",
        "drop-after: two",
    ]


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


# ---- per-engine session defaults and the applicability registry (#752) -----


def test_engine_default_applies_when_the_key_is_not_explicit(tmp_path, monkeypatch):
    """#752: each engine's provisional default bundle applies to a session
    when the user has not set the key — strictly below an explicit user key
    and the env override. Explicit-set detection reads the raw user dict, so
    the settings window's Save (which writes every spin value) can never
    flatten an engine default into a user choice."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('engine = "whisper"\n')
    assert (
        config.load_config()["transcribe_every_s"]
        == config.DEFAULTS["transcribe_every_s"]
    )
    # cohere's cadence default — #753 measured it: the 1.2 s spacing
    # reduces re-decode churn (0.9 s measurably degrades cohere's readings)
    path.write_text('engine = "cohere"\n')
    assert config.load_config()["transcribe_every_s"] == 1.2
    # an explicit user key wins over the engine default
    path.write_text('engine = "cohere"\ntranscribe_every_s = 0.5\n')
    assert config.load_config()["transcribe_every_s"] == 0.5
    # the env wins over both
    monkeypatch.setenv("DICTATE_TRANSCRIBE_EVERY_S", "3")
    assert config.load_config()["transcribe_every_s"] == 3.0


def test_load_config_engine_parameter_reads_a_session_view(tmp_path, monkeypatch):
    """#752: the GUI asks for a candidate engine's view before the switch is
    saved. The parameter is that session's engine for one read; an unknown
    engine falls back to whisper's bundle — a read never bricks."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('engine = "whisper"\n')
    view = config.load_config("cohere")
    assert view["engine"] == "cohere"
    assert view["transcribe_every_s"] == 1.2
    assert (
        config.load_config("granite")["transcribe_every_s"]
        == config.DEFAULTS["transcribe_every_s"]
    )
    unknown = config.load_config("nope")
    assert unknown["engine"] == "whisper"
    assert unknown["transcribe_every_s"] == config.DEFAULTS["transcribe_every_s"]


def test_engine_scope_registry_is_consistent():
    """#752: one applicability registry drives the grey-out rule — every key
    a real config key, every engine a shipped one, no empty scopes. The
    whisper-only set is #274 step 5 / #288's greyed controls, codified; the
    language row is whisper's every code plus Cohere's API set."""
    assert config.ENGINE_SCOPE, "the registry must not be empty"
    engines = set(config._engines.names())
    for key, scopes in config.ENGINE_SCOPE.items():
        assert key in config.DEFAULTS, key
        assert scopes, f"{key}: an empty scope greys the control for every engine"
        assert scopes <= engines, key
    for key in (
        "no_repeat_ngram_size",
        "condition_on_previous_text",
        "cpu_threads",
        "hotwords",
        "hotwords_file",
    ):
        assert config.ENGINE_SCOPE[key] == {"whisper"}, key
    assert config.ENGINE_SCOPE["language"] == {"whisper", "cohere"}


def test_engine_default_bundles_name_shipped_engines_and_real_keys():
    """#752: a bundle for an engine that does not ship, or a key that is not
    a config key, would silently never apply."""
    engines = set(config._engines.names())
    for engine, bundle in config.ENGINE_DEFAULTS.items():
        assert engine in engines, engine
        for key, value in bundle.items():
            assert key in config.DEFAULTS, key
            assert isinstance(value, type(config.DEFAULTS[key])), key


def test_runtime_cadence_follows_the_engine_bundle():
    """#752: the session's cadence is the configured engine's view of the
    knob — runtime reads load_config()'s self-resolved engine, never a
    separate whisper-tuned value."""
    from type_as_you_speak import runtime

    assert runtime.TRANSCRIBE_EVERY_S == float(
        config.load_config()["transcribe_every_s"]
    )


def test_cfg_get_literals_do_not_duplicate_defaults():
    # #791: cfg.get("<key>", <literal>) fallbacks scattered across the
    # codebase duplicated values config.DEFAULTS already owns — every
    # production path hands these functions a full load_config() (or
    # runtime.CFG) cfg, so the literals were unreachable copies that a
    # DEFAULTS change would leave stale. The audit (2026-12-28) verified
    # all of them agreed; they are dropped, relying on the merge.
    # A retained fallback must be an intentional, documented sentinel
    # for a legitimately partial dict — add it here with its reason,
    # pinned to DEFAULTS.
    import re

    from pathlib import Path

    import type_as_you_speak

    pkg = Path(type_as_you_speak.__file__).parent
    pattern = re.compile(r"""\b(cfg|CFG)\.get\(['"][a-z_]+['"],\s*(?!None)""")
    # Retained sentinels: (file, key) -> reason. Empty today: the audit
    # found every site's cfg guaranteed full.
    retained: dict[tuple[str, str], str] = {}
    offenders = []
    for path in sorted(pkg.glob("*.py")):
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            m = pattern.search(line)
            if m and (path.name, m.group(0)) not in retained:
                offenders.append(f"{path.name}:{lineno}: {line.strip()}")
    assert not offenders, "cfg.get literal fallbacks duplicate DEFAULTS:\n" + "\n".join(
        offenders
    )


def test_monitor_conf_path_has_one_owner():
    # #807: five modules read and wrote monitor.conf, each constructing
    # the path independently — one file, five owners. config.monitor_conf_path()
    # is the one construction site; the pattern must not return.
    from pathlib import Path

    import type_as_you_speak

    pkg = Path(type_as_you_speak.__file__).parent
    pattern = 'user_config_path().parent / "monitor.conf"'
    offenders = [
        p.name
        for p in sorted(pkg.glob("*.py"))
        if p.name != "config.py" and pattern in p.read_text(encoding="utf-8")
    ]
    assert not offenders, f"monitor.conf path built outside config.py: {offenders}"


def test_sample_config_and_defaults_agree_on_values():
    """#807: the key-set agreement (#588) pinned one value; the other 55
    could drift between DEFAULTS and the shipped sample with green CI.
    The sample is the reference users copy, so every value is part of the
    contract (the data/ twin is byte-identical — test_setup.py)."""
    sample = tomllib.loads(
        (Path(__file__).resolve().parents[2] / "config" / "default.toml").read_text(
            encoding="utf-8"
        )
    )
    for key in sorted(config.DEFAULTS):
        assert sample[key] == config.DEFAULTS[key], (
            f"{key}: sample has {sample[key]!r}, DEFAULTS has {config.DEFAULTS[key]!r}"
        )


def test_a_grouped_unknown_key_is_reported_like_a_flat_one(tmp_path, monkeypatch):
    # #807: the warning path flattens [group] nesting exactly like the
    # load path — a grouped unknown key gets the same "ignored" warning.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('[model]\nname = "base.en"\nnonexistent = 1\n')
    warnings = config.config_warnings()
    assert any("nonexistent" in w for w in warnings), warnings


def test_config_warnings_loads_the_config_once(monkeypatch):
    # #807: config_warnings called load_config() twice more (resident +
    # readback) — one call serves both checks. tays status --json parses
    # the config per load + the warning path's raw read + this one call.
    calls: list = []
    real = config.load_config

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(config, "load_config", counting)
    config.config_warnings()
    assert len(calls) == 1


def test_the_flatten_has_one_owner():
    # #807: the [group] flattening was duplicated — the load path and the
    # warning path each carried the loop (the comment admitted it). One
    # owner; a second inline copy must not reappear.
    src = Path(config.__file__).read_text(encoding="utf-8")
    assert src.count("flat.update(v)") == 1


def test_corrections_warnings_missing_file_says_missing_and_still_checks_inline(
    tmp_path, monkeypatch
):
    # #958: a configured-but-missing file is a valid state — setup seeds
    # every corrections file and Settings creates a missing list on Save —
    # so the warning says "missing" ("unreadable" stays reserved for a file
    # that exists but cannot be read), and the inline entries are still
    # checked exactly as the no-file-configured path checks them: the
    # runtime loads a missing file's list from inline alone, so the doctor
    # surface must see what the session sees.
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "type-as-you-speak"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.toml").write_text(
        f'cleanup_rules_file = "{tmp_path}/not-created.txt"\n'
        'cleanup_rules = ["bogus sentinel-line"]\n',
        encoding="utf-8",
    )

    warnings = config.corrections_warnings()

    path = f"{tmp_path}/not-created.txt"
    assert f"cleanup rules file {path} missing" in warnings, warnings
    assert not any("unreadable" in w for w in warnings), warnings
    # The inline grammar is checked for a missing file too: the malformed
    # sentinel line is counted (content never rides the line).
    assert f"cleanup rules file {path}: 1 malformed line(s) skipped" in warnings, (
        warnings
    )


# ---- #1072: the broken file still supplies what it can -----------------------


def test_salvage_recovers_valid_lines_and_records_the_broken(tmp_path, monkeypatch):
    """#1072: a file that cannot be parsed whole still supplies what it can —
    valid key = value lines apply, the broken settings keep their defaults and
    are recorded with their line and fragment for the on-screen callout."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text(
        'engine = "whisper"\n'
        "model_name = \n"
        'device = "auto"\n'
        'cpu_threads = "many"\n'
        "this is not toml at all\n",
        encoding="utf-8",
    )
    loaded = config.load_config()
    assert loaded["engine"] == "whisper"
    assert loaded["device"] == "auto"
    assert loaded["model_name"] == config.DEFAULTS["model_name"]
    assert loaded["cpu_threads"] == config.DEFAULTS["cpu_threads"]
    problems = config.config_problems()
    by_key = {p["key"]: p for p in problems}
    assert by_key["model_name"]["line"] == 2  # names the line
    assert by_key["cpu_threads"]["expected"] == "a whole number"  # the type wording
    assert '"many"' in by_key["cpu_threads"]["fragment"]  # says what was specified
    assert any(p["key"] is None and p["line"] == 5 for p in problems)


def test_salvage_carries_a_multiline_array(tmp_path, monkeypatch):
    """#1072: an array spanning lines is one value, not two broken lines —
    the salvage follows the brackets."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text(
        'engine = "cohere"\n'
        'cleanup_fillers = ["um",\n'
        '                 "uh"]\n'
        "broken = = x\n",
        encoding="utf-8",
    )
    loaded = config.load_config()
    assert loaded["cleanup_fillers"] == ["um", "uh"]
    problems = config.config_problems()
    assert [p["key"] for p in problems] == ["broken"]


def test_config_problems_is_empty_for_a_clean_file(tmp_path, monkeypatch):
    """#1072: the callout's feed speaks only when the file failed to parse —
    a clean file with an odd-but-valid value stays config_warnings' territory."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('engine = "whisper"\ncpu_threads = 4\n', encoding="utf-8")
    assert config.config_problems() == []


def test_salvage_ignores_unknown_keys(tmp_path, monkeypatch):
    """#1072: an unknown key is parsed fine and ignored as always — the
    warning channel's territory, not the callout's."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text("bogus_key = 1\nbroken = = x\n", encoding="utf-8")
    problems = config.config_problems()
    assert [p["key"] for p in problems] == ["broken"]
    assert "bogus_key" not in config.load_config()


def test_backup_user_config_copies_the_file_before_it_is_touched(tmp_path, monkeypatch):
    """#1072: a save over an unparseable file backs it up first — a byte
    copy under the same .bak- naming the Reset uses."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    broken = b"not = = toml\n"
    path.write_bytes(broken)
    backup = config.backup_user_config()
    assert backup is not None and backup.is_file()
    assert backup.read_bytes() == broken
    assert path.read_bytes() == broken  # the backup leaves the original alone
    path.unlink()
    assert config.backup_user_config() is None


# ---- #1072: values that parse but the app cannot honour ---------------------


def test_an_unknown_engine_value_is_a_problem_on_a_clean_file(tmp_path, monkeypatch):
    """#1072: the file parses, but "coherae" is not an engine the app can
    honour — the callout must say the valid values and what the config
    specifies, not let the value fall back to whisper in silence. The
    value is NOT recovered: the setting keeps its default like a broken
    line does."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('engine = "coherae"\n', encoding="utf-8")
    loaded = config.load_config()
    assert loaded["engine"] == config.DEFAULTS["engine"]
    problems = config.config_problems()
    assert [p["key"] for p in problems] == ["engine"]
    assert problems[0]["reason"] == "unknown-value"
    assert problems[0]["line"] == 1
    assert problems[0]["fragment"] == "coherae"


def test_an_unknown_device_value_is_a_problem(tmp_path, monkeypatch):
    """#1072: the device vocabulary is the core's own (the DEFAULTS
    comment states it); a value outside it cannot be honoured and the
    callout names the valid set."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('device = "gpu"\n', encoding="utf-8")
    problems = config.config_problems()
    assert [p["key"] for p in problems] == ["device"]
    assert problems[0]["reason"] == "unknown-value"
    assert problems[0]["fragment"] == "gpu"


def test_the_engine_check_normalises_like_the_resolution(tmp_path, monkeypatch):
    """#1072: the resolution lowercases and strips before comparing —
    the callout's check rides the same normalisation, so a value the
    app WOULD honour is never called out."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('engine = " Whisper "\n', encoding="utf-8")
    assert config.config_problems() == []


def test_an_unknown_value_inside_a_broken_file_is_recorded_too(tmp_path, monkeypatch):
    """#1072: the salvage path carries the same rule — a line that
    parses but names no engine the app can honour is a problem, and the
    setting keeps its default."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text(
        'engine = "coherae"\ndevice = "auto"\nbroken = = x\nbad [ =\n',
        encoding="utf-8",
    )
    loaded = config.load_config()
    assert loaded["engine"] == config.DEFAULTS["engine"]
    assert loaded["device"] == "auto"  # the valid line still recovers
    problems = config.config_problems()
    by_key = {p["key"]: p for p in problems}
    assert by_key["engine"]["reason"] == "unknown-value"
    assert by_key["engine"]["line"] == 1
    # The salvage path's other faces still ride along: a line whose value
    # cannot parse is attributed to its key, a line with no key at all
    # stays unattributable.
    assert by_key["broken"]["reason"] == "unreadable"
    assert any(p["key"] is None for p in problems)


def test_odd_but_valid_values_stay_the_warnings_channel(tmp_path, monkeypatch):
    """#1072's boundary, pinned: a value that parses, fits its type and
    names a word the app can honour is config_warnings' territory — the
    callout stays silent for it even on an otherwise clean file."""
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text(
        'engine = "whisper"\ncpu_threads = 9999\ndevice = "cpu"\n', encoding="utf-8"
    )
    assert config.config_problems() == []
