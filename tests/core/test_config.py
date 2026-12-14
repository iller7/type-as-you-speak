from type_as_you_speak import config


def test_config_precedence_and_unknown_keys(tmp_path, monkeypatch):
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('model_name = "base.en"\nunknown = "ignored"\n')
    assert config.load_config()["model_name"] == "base.en"
    monkeypatch.setenv("DICTATE_MODEL", "tiny.en")
    loaded = config.load_config()
    assert loaded["model_name"] == "tiny.en"
    assert "unknown" not in loaded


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
