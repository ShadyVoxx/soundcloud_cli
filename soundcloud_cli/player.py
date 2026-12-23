import ctypes
import itertools
import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time

# mpv pushes changes for these on its own, no polling needed
OBSERVED = ["pause", "volume", "mute", "duration", "time-pos", "paused-for-cache", "idle-active"]

# the user's mpv.conf still loads (so scripts like mpv-mpris work),
# these just override the options that would break us
FORCED_ARGS = [
    "--idle=yes",            # stay alive between tracks
    "--keep-open=no",        # otherwise mpv pauses at the end and never sends eof
    "--no-video",
    "--force-window=no",
    "--no-terminal",
    "--ytdl=no",             # urls are already direct streams, skip the yt-dlp hook
    "--loop-file=no",
    "--resume-playback=no",
    "--save-position-on-quit=no",
    "--audio-client-name=soundcloud-cli",  # shows up under this name in pavucontrol etc
]

class PlayerError(Exception):
    pass

try:
    _libc = ctypes.CDLL("libc.so.6", use_errno=True)
except OSError:
    _libc = None

def _die_with_parent():
    # runs in the child right before exec. PR_SET_PDEATHSIG (1) asks the kernel
    # to SIGTERM mpv if we die, so a crash doesn't leave music playing forever.
    # libc is loaded up front because loading it here, in a forked child of a
    # threaded program, can deadlock
    if _libc is not None:
        _libc.prctl(1, signal.SIGTERM)

class Player:
    def __init__(self, on_event=None, extra_args=()):
        # on_event(name, value) gets called from the reader thread
        self.on_event = on_event or (lambda name, value: None)
        self.extra_args = list(extra_args)
        self.proc = None
        self.sock = None
        self.ids = itertools.count(1)
        self.pending = {}
        self.send_lock = threading.Lock()
        self._last_pos = None

        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime or not os.access(runtime, os.W_OK):
            # private 0700 dir instead of a guessable name in shared /tmp
            runtime = tempfile.mkdtemp(prefix="soundcloud-cli-")
        self.socket_path = os.path.join(runtime, f"soundcloud-cli-{os.getpid()}.sock")

    @staticmethod
    def available():
        return shutil.which("mpv") is not None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    #LIFECYCLE
    # call from the main thread: pdeathsig fires when the *thread* that
    # spawned mpv exits, so starting it from a worker would kill it right away
    def start(self, volume=100):
        if self.alive():
            return
        if os.path.exists(self.socket_path):
            os.remove(self.socket_path)

        args = ["mpv", *FORCED_ARGS, f"--input-ipc-server={self.socket_path}",
                f"--volume={volume}", *self.extra_args]
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            preexec_fn=_die_with_parent,
        )
        self._connect()
        threading.Thread(target=self._read_loop, daemon=True).start()
        for i, name in enumerate(OBSERVED, start=1):
            self.command("observe_property", i, name)

    def _connect(self, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.alive():
                raise PlayerError("mpv exited right after starting")
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.connect(self.socket_path)
                self.sock = sock
                return
            except OSError:
                sock.close()
                time.sleep(0.05)
        self.quit()
        raise PlayerError("mpv didn't open its control socket")

    def quit(self):
        if self.sock:
            try:
                self.command("quit", timeout=1)
            except PlayerError:
                pass
        if self.proc:
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.sock:
            self.sock.close()
            self.sock = None
        if os.path.exists(self.socket_path):
            os.remove(self.socket_path)

    #SOCKET COMMUNICATION
    def command(self, *args, timeout=3.0):
        if self.sock is None:
            raise PlayerError("mpv isn't running")

        # every request gets an id so the reply can't get mixed up with
        # events or with replies to other requests
        request_id = next(self.ids)
        slot = {"done": threading.Event(), "reply": None}
        self.pending[request_id] = slot
        line = json.dumps({"command": list(args), "request_id": request_id}) + "\n"
        try:
            with self.send_lock:
                self.sock.sendall(line.encode())
        except OSError as e:
            self.pending.pop(request_id, None)
            raise PlayerError("lost connection to mpv") from e

        if not slot["done"].wait(timeout):
            self.pending.pop(request_id, None)
            raise PlayerError(f"mpv didn't answer '{args[0]}'")
        reply = slot["reply"]
        if reply is None:
            raise PlayerError("mpv went away")
        if reply.get("error") != "success":
            raise PlayerError(f"mpv: {args[0]} failed ({reply.get('error')})")
        return reply.get("data")

    def _read_loop(self):
        # one json object per line: replies (have request_id) or events
        for raw in self.sock.makefile("rb"):
            try:
                msg = json.loads(raw)
            except ValueError:
                continue

            if "request_id" in msg and msg["request_id"] in self.pending:
                slot = self.pending.pop(msg["request_id"])
                slot["reply"] = msg
                slot["done"].set()
                continue

            event = msg.get("event")
            if event == "property-change":
                self._property_changed(msg.get("name"), msg.get("data"))
            elif event == "end-file":
                self.on_event("end-file", msg.get("reason"))
            elif event == "file-loaded":
                self.on_event("file-loaded", None)

        # socket closed: wake anyone still waiting, then report it
        for slot in list(self.pending.values()):
            slot["done"].set()
        self.pending.clear()
        self.on_event("exit", None)

    def _property_changed(self, name, value):
        if name == "time-pos":
            # mpv sends this many times a second, the ui only needs ~4
            if value is not None and self._last_pos is not None and abs(value - self._last_pos) < 0.25:
                return
            self._last_pos = value
        self.on_event(name, value)

    #CONTROLS
    def load(self, url, title=None):
        # force-media-title is what mpris widgets and the volume mixer show,
        # otherwise it's a 400 character signed url
        self.command("set_property", "force-media-title", title or "")
        self.command("loadfile", url, "replace")
        self.command("set_property", "pause", False)

    def stop(self):
        self.command("stop")

    def toggle_pause(self):
        self.command("cycle", "pause")

    def seek(self, seconds, mode="absolute"):
        self.command("seek", seconds, mode)

    def set_volume(self, level):
        self.command("set_property", "volume", level)

    def toggle_mute(self):
        self.command("cycle", "mute")
