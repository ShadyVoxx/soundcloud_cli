import threading
import time

import pytest

from soundcloud_cli.player import Player, PlayerError

pytestmark = pytest.mark.skipif(not Player.available(), reason="mpv not installed")

# a generated tone, so these tests don't need the network or a sound card
TONE = "av://lavfi:sine=frequency=440:duration=3"

@pytest.fixture
def player():
    events = []
    lock = threading.Condition()
    def on_event(name, value):
        with lock:
            events.append((name, value))
            lock.notify_all()
    p = Player(on_event, extra_args=["--ao=null"])
    def wait_for(name, pred=lambda v: True, timeout=6):
        end = time.monotonic() + timeout
        with lock:
            while not any(n == name and pred(v) for n, v in events):
                left = end - time.monotonic()
                if left <= 0:
                    return False
                lock.wait(left)
        return True
    p.wait_for = wait_for
    p.start(volume=50)
    yield p
    p.quit()

def test_plays_and_reports_progress(player):
    player.load(TONE, title="tone")
    assert player.wait_for("file-loaded")
    assert player.wait_for("time-pos", lambda v: v and v > 0.3)
    assert player.command("get_property", "media-title") == "tone"

def test_pause_is_reported_by_mpv(player):
    player.load(TONE)
    player.wait_for("file-loaded")
    player.toggle_pause()
    assert player.wait_for("pause", lambda v: v is True)

def test_end_of_track_sends_eof_and_mpv_stays_up(player):
    # needs --keep-open=no to win over a user's keep-open=yes
    player.load(TONE)
    assert player.wait_for("end-file", lambda v: v == "eof", timeout=8)
    assert player.alive()

def test_errors_raise(player):
    with pytest.raises(PlayerError):
        player.command("set_property", "not-a-real-property", 1)

def test_concurrent_commands_get_their_own_replies(player):
    player.set_volume(70)
    errors = []
    def spam():
        for _ in range(25):
            try:
                assert player.command("get_property", "volume") == 70
            except Exception as e:
                errors.append(e)
    threads = [threading.Thread(target=spam) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
