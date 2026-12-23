import importlib
import stat

import pytest

@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    import soundcloud_cli.config as module
    return importlib.reload(module)

def test_roundtrip_and_permissions(config):
    config.set_config_value("client_id", "abc")
    assert config.get_config_value("client_id") == "abc"
    # client_id is personal-ish, keep it readable only by the user
    assert stat.S_IMODE(config.CONFIG_PATH.stat().st_mode) == 0o600

def test_missing_file_is_empty(config):
    assert config.load_config() == {}
    assert config.load_state() == {}

def test_corrupted_file_does_not_crash(config):
    config.STATE_PATH.parent.mkdir(parents=True)
    config.STATE_PATH.write_text('{"volume": 7')
    assert config.load_state() == {}

def test_state_is_separate_from_config(config):
    config.save_state({"volume": 40})
    assert config.load_state() == {"volume": 40}
    assert config.load_config() == {}
