import json
import os
import tempfile
from pathlib import Path

def _xdg(var, fallback):
    return Path(os.environ.get(var) or Path.home() / fallback) / "soundcloud_cli"

# settings you'd edit by hand (client_id) vs things the app remembers for you
CONFIG_PATH = _xdg("XDG_CONFIG_HOME", ".config") / "config.json"
STATE_PATH = _xdg("XDG_STATE_HOME", ".local/state") / "state.json"
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache")

def _read(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (ValueError, OSError):
        # broken file shouldn't stop the app from starting
        return {}

def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    # write to a temp file next to it and rename over: a crash mid-write
    # can't leave half a json file behind. mkstemp creates it as 0600
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=4)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise

def load_config():
    return _read(CONFIG_PATH)

def get_config_value(key, default=None):
    return load_config().get(key, default)

def set_config_value(key, value):
    config = load_config()
    config[key] = value
    _write(CONFIG_PATH, config)

def load_state():
    return _read(STATE_PATH)

def save_state(state):
    _write(STATE_PATH, state)
