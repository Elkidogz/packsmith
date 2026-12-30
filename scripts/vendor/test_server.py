"""Throwaway dedicated server: a fresh superflat world (or, with structures=True, a normal world with a fixed seed
and structure generation on), the given datapack enabled at creation, RCON, latest.log.

The run folder is under the system temp folder and the ports are this plugin's own. The jar is the server_jar setting.

A static check says the files are well-formed; only the game says it LOADED them, and only a read-back says it KEPT them.
"""
import contextlib
import json
import os
import re
import pathlib
import shutil
import socket
import struct
import subprocess
import tempfile
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import _config  # noqa: E402

JAR = _config.path("server_jar")       # None until configured; boot() then says what to set
RUN = pathlib.Path(tempfile.gettempdir()) / "packsmith_datapack_server"
PORT, RPORT, PW = 25621, 25620, "packsmith-local-test"
# the defaults above stay as they were - callers derive paths from RUN before boot(), read the world after
# it, and rely on the shared folder being wiped by the next boot. A caller that may run alongside another session calls
# isolate() first instead of overriding RUN / PORT / RPORT by hand (nine scripts did; showed that changing
# the defaults strands every early reader and lets a second session delete a live world).
_ISOLATED = set()


def _free_port(taken=()):
    """A TCP port nothing listens on now (bind to 0 and let the OS choose)."""
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in taken:
            return port


def isolate(prefix="packsmith_datapack_server_"):
    """Point RUN at a new, empty-named temp folder and PORT / RPORT at free ports, for a caller that may run while
    another session tests. Call it once, BEFORE deriving any path from RUN and before boot(). Folders from earlier
    isolate() calls older than a day are pruned; boot() drops the server's 70 MB of jars from an isolated folder at
    teardown and keeps the world and logs. Returns (RUN, PORT, RPORT)."""
    global RUN, PORT, RPORT
    base = pathlib.Path(tempfile.gettempdir())
    # only a folder named prefix + mkdtemp's 8 random characters is one isolate() made, so a
    # broad prefix no longer reaches other folders
    shape = re.compile(re.escape(prefix) + r"[a-z0-9_]{8}")
    for d in base.glob(prefix + "*"):
        with contextlib.suppress(OSError):
            if shape.fullmatch(d.name) and d.is_dir() and time.time() - d.stat().st_mtime > 86400:
                shutil.rmtree(d, ignore_errors=True)
    RUN = pathlib.Path(tempfile.mkdtemp(prefix=prefix))
    PORT = _free_port()
    RPORT = _free_port(taken=(PORT,))
    _ISOLATED.add(RUN)
    return RUN, PORT, RPORT
# Every ERROR and WARN line counts, except these known-benign ones, matched by exact text.
BENIGN = (
    "No key layers in MapLike[{}]",                     # superflat world created with empty generator settings
    "**** SERVER IS RUNNING IN OFFLINE/INSECURE MODE!",  # offline-mode banner (localhost-only test server)
    "The server will make no attempt to authenticate usernames. Beware.",
    "While this makes the game possible to play without internet access, it also opens up the ability for "
    "hackers to connect with any username they choose.",
    'To change this, set "online-mode" to "true" in the server.properties file.',
    # Windows performance-counter registry noise from the server's system probe (OSHI); not about the pack
    "Unable to locate English counter names in registry Perflib 009. Counters may need to be rebuilt:",
    "Unable to locate English counter names in registry Perflib 009. Assuming English counters. Error 0x80070057. "
    "See https://support.microsoft.com/en-us/help/300956/how-to-manually-rebuild-performance-counter-library-values",
    # the same system probe failing to read this process's counters (measured, ServerMain)
    "Failed to get system info for Process Loads",
    "Failed to get system info for Process Virtual Size (MiB)",
    "Failed to get system info for Process Resident Size (MiB)",
    # the 26.4 server's newer OSHI words the same Perflib read this way (measured, 26.4-rc-1 jar)
    "Failed to read registry string array SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Perflib\\009\\Counter",
)


def load_errors(log):
    out = []
    for ln in log.splitlines():
        if "/ERROR]" not in ln and "/WARN]" not in ln:
            continue
        if ln.split("]: ", 1)[-1].strip() in BENIGN:
            continue
        out.append(ln)
    return out


class Server:
    # the RCON port is the Server's own, taken at boot, so a later change to the module's RPORT (another
    # boot, isolate()) cannot re-point a live handle at a different server.
    def __init__(self, proc, logf, rport=None):
        self.proc, self.logf = proc, logf
        self.rport = RPORT if rport is None else rport

    def log(self):
        return self.logf.read_text(encoding="utf-8", errors="replace") if self.logf.exists() else ""

    def rcon(self, cmd):
        with socket.create_connection(("127.0.0.1", self.rport), timeout=60) as s:
            def send(i, t, body):
                p = struct.pack("<ii", i, t) + body.encode("utf-8") + b"\x00\x00"
                s.sendall(struct.pack("<i", len(p)) + p)

            def recv():
                head = b""
                while len(head) < 4:
                    head += s.recv(4 - len(head))
                n = struct.unpack("<i", head)[0]
                d = b""
                while len(d) < n:
                    d += s.recv(n - len(d))
                rid, _typ = struct.unpack("<ii", d[:8])
                return rid, d[8:-2].decode("utf-8", "replace")

            send(1, 3, PW)
            rid, _ = recv()
            if rid == -1:
                raise RuntimeError("RCON auth failed")
            send(2, 2, cmd)
            return recv()[1]


SEED = "packsmith"   # fixed, so a structures=True run is repeatable


def flat_settings(layers):
    """the superflat generator-settings JSON for [(block, height), ...] from the bottom up (the ice castle's
    DEEP_FLAT shape: no features, no lakes, no structures)."""
    return json.dumps({"biome": "minecraft:plains", "features": False, "lakes": False, "structure_overrides": [],
                       "layers": [{"block": b, "height": int(h)} for b, h in layers]}, separators=(",", ":"))


def properties(zip_name, structures=False, flat_layers=None, extra=()):
    """server.properties text. structures=True boots a NORMAL world with a fixed seed and structure generation on:
    an exploration map or a `locate structure` needs it. A superflat world is not enough: its preset
    generates only strongholds and villages in the overworld, so a custom overworld structure never appears there
    (reproduced). The default stays the superflat world, unchanged.
    flat_layers: a superflat world with these layers instead of the vanilla preset, e.g. a deep fill of a
    block the structure does not use, so an omitted cell can never score as a written one. None: unchanged."""
    if structures and flat_layers:
        raise ValueError("flat_layers is a superflat option; structures=True boots a normal world")
    world = (["level-type=minecraft\\:normal", "level-seed=%s" % SEED] if structures
             else ["level-type=minecraft\\:flat"])
    if flat_layers:
        world.append("generator-settings=" + flat_settings(flat_layers))
    return "\n".join([
        # localhost only: offline mode and a fixed RCON password must never face a network
        "level-name=world", *world, "online-mode=false", "server-ip=127.0.0.1",
        "server-port=%d" % PORT,
        "enable-rcon=true", "rcon.port=%d" % RPORT, "rcon.password=%s" % PW,
        # dependency packs enabled at world creation too, so their worldgen generates
        "initial-enabled-packs=vanilla,file/%s" % ",file/".join([zip_name, *extra]), "spawn-protection=0",
        "generate-structures=%s" % ("true" if structures else "false"), "spawn-monsters=false", "spawn-animals=false",
        # an empty server stops ticking after 60 s while 'tick query' still reports it running (Ice )
        "pause-when-empty-seconds=0",
        # the watchdog kills the server after 5 minutes, not 60 s. A margin only: the fix is dp_test releasing each copy's forceloads
        "max-tick-time=300000",
        "view-distance=4", "simulation-distance=4", "sync-chunk-writes=false"]) + "\n"


@contextlib.contextmanager
def boot(zip_path, timeout=400, structures=False, flat_layers=None, extra_zips=()):
    zip_path = pathlib.Path(zip_path)
    if JAR is None:
        raise FileNotFoundError("no server jar: " + _config.how("server_jar"))
    if str(_config.get("accept_eula", "")).lower() != "true":
        raise FileNotFoundError("the Minecraft EULA is not accepted: " + _config.how("accept_eula"))
    if not JAR.exists():
        raise FileNotFoundError(f"no server jar at {JAR} (set PACKSMITH_SERVER_JAR)")
    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", RPORT), timeout=1):
        # another run owns the server: its folder, log and stop would be shared
        raise RuntimeError(f"RCON port {RPORT} is already in use: another test server is running; run one at a time")
    shutil.rmtree(RUN, ignore_errors=True)
    if (RUN / "world").exists():
        # leftovers this process cannot delete (another session's files, a lock) used to surface as a
        # bare FileExistsError from mkdir; name the folder and the way out instead.
        raise RuntimeError(f"cannot clear {RUN}: it holds files this process cannot delete (another session's "
                           f"leftovers or a lock). Call test_server.isolate() before boot() to use a folder of your own.")
    world = RUN / "world"
    (world / "datapacks").mkdir(parents=True)
    shutil.copy2(zip_path, world / "datapacks" / zip_path.name)
    for e in extra_zips:
        shutil.copy2(e, world / "datapacks" / pathlib.Path(e).name)
    (RUN / "eula.txt").write_text("eula=true\n")
    (RUN / "server.properties").write_text(properties(zip_path.name, structures, flat_layers,
                                                                 [pathlib.Path(e).name for e in extra_zips]))
    proc = subprocess.Popen(["java", "-Xmx3G", "-jar", str(JAR), "nogui"], cwd=RUN,
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    s = Server(proc, RUN / "logs" / "latest.log", RPORT)
    try:
        t0 = time.time()
        while "Done (" not in s.log():
            if proc.poll() is not None:
                raise RuntimeError("server exited early:\n" + s.log()[-4000:])
            if time.time() - t0 > timeout:
                raise TimeoutError("server did not start in %ds:\n%s" % (timeout, s.log()[-4000:]))
            time.sleep(1)
        yield s
    finally:
        with contextlib.suppress(Exception):
            s.rcon("stop")
        with contextlib.suppress(Exception):
            proc.wait(90)
        if proc.poll() is None:
            proc.kill()
            with contextlib.suppress(Exception):
                proc.wait(30)
        run = s.logf.parent.parent                                  # this server's folder, whatever RUN is now
        if run in _ISOLATED and proc.poll() is not None:
            for jars in ("libraries", "versions"):            # 70 MB of server jars per isolated run
                shutil.rmtree(run / jars, ignore_errors=True)
