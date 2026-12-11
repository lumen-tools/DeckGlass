import asyncio
import copy
import hashlib
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import decky

PLUGIN_DIR = decky.DECKY_PLUGIN_DIR
sys.path.insert(0, PLUGIN_DIR)

from slangfx import convert, Options, ConvertError  # noqa: E402
from slangfx import build as slangfx_build  # noqa: E402
from slangfx import preset as slangfx_preset  # noqa: E402

# --- lumen-tools shared status (begin) ---
# The Decky plugins by lumen-tools (Steadyframe Limiter, Decky Mango Limiter, Decky Smooth Frames,
# LS Deck, DeckGlass) tell each other what they do in which game, so that nothing runs twice.
# Every plugin writes ~/.local/share/lumen-tools/deck/<plugin>.json and reads the files of the others:
#   {"plugin": "ls-deck", "name": "LS Deck", "time": <seconds since 1970>,
#    "games": {"<appid>": {"frame_generation": true, "limit": 30, "output": 60, "scaling": false}}, ...}
# "limit": the plugin holds this game's real frames at that rate (0: it does not limit them);
# "output": frames per second on screen. A file older than SHARED_MAX_AGE seconds belongs to a
# plugin that is not running and is ignored. This block is the same in every plugin.
import json as _json

SHARED_DIR = os.path.join(decky.DECKY_USER_HOME, ".local", "share", "lumen-tools", "deck")
SHARED_MAX_AGE = 30  # seconds; every plugin rewrites its file at least every 10 seconds


def shared_write(plugin, name, games, **extra):
    data = {"plugin": plugin, "name": name, "time": int(time.time()), "games": games, **extra}
    path = os.path.join(SHARED_DIR, plugin + ".json")
    os.makedirs(SHARED_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        _json.dump(data, fh)
    _shared_own(os.path.dirname(SHARED_DIR), SHARED_DIR, tmp)
    os.replace(tmp, path)


def _shared_own(*paths):
    """Decky may run the backend as root: the shared files belong to the user."""
    if os.geteuid() != 0:
        return
    st = os.stat(decky.DECKY_USER_HOME)
    for p in paths:
        try:
            os.chown(p, st.st_uid, st.st_gid)
        except OSError:
            pass


def shared_read(own):
    """The files of the other plugins that are running now."""
    out = []
    try:
        names = os.listdir(SHARED_DIR)
    except OSError:
        return out
    for f in names:
        if not f.endswith(".json") or f == own + ".json":
            continue
        try:
            with open(os.path.join(SHARED_DIR, f), encoding="utf-8") as fh:
                data = _json.load(fh)
            if time.time() - float(data.get("time", 0)) < SHARED_MAX_AGE and isinstance(data.get("games"), dict):
                out.append(data)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return out


def shared_game(own, appid):
    """What the other running plugins do in this game: [{"plugin", "name", "frame_generation", "limit", ...}]."""
    out = []
    for data in shared_read(own):
        g = data["games"].get(str(appid))
        if isinstance(g, dict):
            out.append({"plugin": data.get("plugin", ""), "name": data.get("name", ""), **g})
    return out


def shared_remove(plugin):
    try:
        os.remove(os.path.join(SHARED_DIR, plugin + ".json"))
    except OSError:
        pass

# Anti-cheat: a game whose folder holds EasyAntiCheat, BattlEye or similar files is left untouched
# by the plugins until the user allows it for that game, at their own risk (Vulkan layers like these
# are common on Linux, but no anti-cheat promises to allow them). The allowance is shared by all
# plugins: ~/.local/share/lumen-tools/deck/anti-cheat-ok/<appid>.
ANTI_CHEAT_MARKERS = ("easyanticheat", "battleye", "beservice.exe", "beservice_x64.exe", "start_protected_game.exe",
                      "eaanticheat.gameservicelauncher.exe", "anticheat", "nprotect", "xigncode", "gameguard", "vgk.sys",
                      "mhypbase.dll")
_STEAM_ROOTS = (os.path.join(decky.DECKY_USER_HOME, ".local", "share", "Steam"),
                os.path.join(decky.DECKY_USER_HOME, ".steam", "steam"))
_anti_cheat_cache = {}


def steam_install_dir(appid):
    """The folder a Steam game is installed in (from the Steam libraries' appmanifest files), or None."""
    libraries = []
    for root in _STEAM_ROOTS:
        try:
            with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    parts = line.strip().split('"')
                    if len(parts) >= 4 and parts[1].lower() == "path":
                        libraries.append(parts[3].replace("\\\\", "\\"))
        except OSError:
            pass
        libraries.append(root)
    seen = set()
    for lib in libraries:
        real = os.path.realpath(lib)
        if real in seen:
            continue
        seen.add(real)
        try:
            with open(os.path.join(lib, "steamapps", f"appmanifest_{int(appid)}.acf"), encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    parts = line.strip().split('"')
                    if len(parts) >= 4 and parts[1].lower() == "installdir":
                        path = os.path.join(lib, "steamapps", "common", parts[3])
                        return path if os.path.isdir(path) else None
        except (OSError, ValueError):
            pass
    return None


# A game's own frame generation, shipped as DLLs next to the game: under Proton it shows real and
# generated frames itself, so a limiter outside the game (e.g. Steam's) holds the frames on
# screen, not the real ones. The plugins then point to the game's own frame limit.
FRAME_GENERATION_FILES = {
    "amd_fidelityfx_dx12.dll": "fsr", "amd_fidelityfx_loader_dx12.dll": "fsr",
    "amd_fidelityfx_framegeneration_dx12.dll": "fsr", "ffx_frameinterpolation_x64.dll": "fsr",
    "ffx_fsr3_x64.dll": "fsr", "amd_fidelityfx_vk.dll": "fsr", "libxess_fg.dll": "xess",
}


def _scan_game(appid):
    """Anti-cheat and frame generation files in the game's folder (up to 3 levels deep), once a minute."""
    appid = str(appid)
    hit = _anti_cheat_cache.get(appid)
    if hit and time.time() - hit[1] < 60:
        return hit[0]
    found = {"anti_cheat": False, "frame_generation": ""}
    top = steam_install_dir(appid)
    if top:
        base = top.rstrip(os.sep).count(os.sep)
        for root, dirs, files in os.walk(top):
            if root.count(os.sep) - base >= 3:
                dirs[:] = []
            for n in dirs + files:
                low = n.lower()
                if low in ANTI_CHEAT_MARKERS:
                    found["anti_cheat"] = True
                if low in FRAME_GENERATION_FILES and not found["frame_generation"]:
                    found["frame_generation"] = FRAME_GENERATION_FILES[low]
    _anti_cheat_cache[appid] = (found, time.time())
    return found


def has_anti_cheat(appid):
    """True if the game's folder (up to 3 levels deep) holds files of a known anti-cheat."""
    return _scan_game(appid)["anti_cheat"]


ANTI_CHEAT_OK_DIR = os.path.join(SHARED_DIR, "anti-cheat-ok")


def anti_cheat_allowed(appid):
    """The user allowed the plugins in this anti-cheat game (in any of them)."""
    return os.path.exists(os.path.join(ANTI_CHEAT_OK_DIR, str(int(appid))))


def anti_cheat_blocked(appid):
    """The game uses anti-cheat and the user has not allowed the plugins in it: they leave it untouched."""
    return has_anti_cheat(appid) and not anti_cheat_allowed(appid)


def set_anti_cheat_allowed(appid, allowed):
    path = os.path.join(ANTI_CHEAT_OK_DIR, str(int(appid)))
    if allowed:
        os.makedirs(ANTI_CHEAT_OK_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("Allowed although the game uses anti-cheat, at the user's own risk.\n")
        _shared_own(os.path.dirname(SHARED_DIR), SHARED_DIR, ANTI_CHEAT_OK_DIR, path)
    else:
        try:
            os.remove(path)
        except OSError:
            pass


def anti_cheat_allowed_games():
    """The app ids of all anti-cheat games the user allowed."""
    try:
        return sorted(n for n in os.listdir(ANTI_CHEAT_OK_DIR) if n.isdigit())
    except OSError:
        return []


def reset_anti_cheat():
    """All anti-cheat games are left untouched again. Returns how many were allowed."""
    games = anti_cheat_allowed_games()
    for appid in games:
        set_anti_cheat_allowed(appid, False)
    return len(games)


def game_frame_generation(appid):
    """"fsr" or "xess" if the game ships its own frame generation as DLLs, else ""."""
    return _scan_game(appid)["frame_generation"]

# Steam's launch options of every game, from localconfig.vdf of every Steam account on the Deck:
# lets a plugin find the games that still carry its launch option, whatever its own settings say
# (Steam writes the file with some delay; shortcuts are not in it).
def _lt_vdf_tokens(text):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "{}":
            yield c == "{"  # True: open, False: close
            i += 1
        elif c == '"':
            j, out = i + 1, []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    j += 1
                out.append(text[j])
                j += 1
            yield "".join(out)
            i = j + 1
        elif c == "/" and text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
        else:
            i += 1


def steam_launch_options():
    """{appid: launch options} of every Steam game that has some."""
    found, seen = {}, set()
    for root in _STEAM_ROOTS:
        userdata = os.path.join(root, "userdata")
        try:
            users = os.listdir(userdata)
        except OSError:
            continue
        for user in users:
            path = os.path.join(userdata, user, "config", "localconfig.vdf")
            real = os.path.realpath(path)
            if real in seen or not os.path.isfile(path):
                continue
            seen.add(real)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    tokens = list(_lt_vdf_tokens(fh.read()))
            except OSError:
                continue
            stack, i = [], 0
            while i < len(tokens):
                t = tokens[i]
                nxt = tokens[i + 1] if i + 1 < len(tokens) else None
                if t is False:
                    if stack:
                        stack.pop()
                    i += 1
                elif isinstance(t, str) and nxt is True:
                    stack.append(t)
                    i += 2
                elif isinstance(t, str) and isinstance(nxt, str):
                    if t.lower() == "launchoptions" and nxt and stack and stack[-1].isdigit():
                        found[stack[-1]] = nxt
                    i += 2
                else:
                    i += 1
    return found


def games_with_launch_option_part(marker):
    """App ids whose launch options contain marker (e.g. a plugin's wrapper name)."""
    return sorted((a for a, o in steam_launch_options().items() if marker in o), key=int)


def plugin_running(plugin):
    """Whether another lumen-tools plugin wrote its shared status in the last 30 s."""
    return any(d.get("plugin") == plugin for d in shared_read(""))

# --- lumen-tools shared status (end) ---

logger = decky.logger

RESHADE_DIR = os.path.join(decky.DECKY_USER_HOME, ".local/share/gamescope/reshade")
SHADERS_DIR = os.path.join(RESHADE_DIR, "Shaders")
TEXTURES_DIR = os.path.join(RESHADE_DIR, "Textures")
FX_PREFIX = "deckglass_"
LUT_ROOT = "deckglass"

SETTINGS_DIR = decky.DECKY_PLUGIN_SETTINGS_DIR
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
CACHE_DIR = os.path.join(decky.DECKY_PLUGIN_RUNTIME_DIR, "cache")
# Crash guard: exists while a freshly set shader has not yet proven stable.
GUARD_FILE = os.path.join(SETTINGS_DIR, "pending_shader.json")
GUARD_SECONDS = 8
# Every new effect makes gamescope rebuild it inside its compositor (the picture and the Steam
# menus stop meanwhile). Changes that come quicker than this are merged: the latest one wins.
SWITCH_GAP = 2.5
CRASH_MESSAGE = ("gamescope crashed with this shader, so it was turned off. "
                 "Please pick another preset or report the logs.")

# Shader libraries: bundled ones plus a user folder for own presets.
# Layout mirrors RetroArch, so Retro Crisis' "../../../shaders_slang/..." paths resolve.
BUNDLED_SLANG = os.path.join(PLUGIN_DIR, "shaders", "shaders_slang")
# Own presets: copy them (with their folders) here. References to RetroArch's shader
# folder ("shaders_slang/...") are found in the bundled libretro shaders.
CUSTOM_NAME = "Custom_Shaders"
CUSTOM_DIR = os.path.join(decky.DECKY_USER_HOME, "DeckGlass", CUSTOM_NAME)
# earlier locations, moved into CUSTOM_DIR on start
OLD_CUSTOM_DIRS = [os.path.join(decky.DECKY_USER_HOME, "deckglass-shaders"),           # before 0.8.1
                   os.path.join(decky.DECKY_USER_HOME, "DeckGlass", "Custom Shaders")]  # 0.8.1
# Save states: one file per state (<name>.json), so they can be copied, backed up and
# shared, and survive a reinstall of the plugin.
STATES_NAME = "Save_States"
STATES_DIR = os.path.join(decky.DECKY_USER_HOME, "DeckGlass", STATES_NAME)
STATE_EXT = ".json"
LIBRARIES = [
    ("RetroArch", BUNDLED_SLANG),
    ("Retro_Crisis", os.path.join(PLUGIN_DIR, "shaders", "rc", "retro crisis")),
    # Lola Retro by Zoki (MIT), https://github.com/zoran123456/lola-retro (without the HDR presets)
    ("Lola_Retro", os.path.join(PLUGIN_DIR, "shaders", "lola-retro")),
    # CRT Vibe by Vilithos, ported from ReShade (repo folder crt-vibe/), for modern games at pixel size 1
    ("CRT_Vibe", os.path.join(PLUGIN_DIR, "shaders", "crt-vibe")),
    # Extra presets shipped with DeckGlass (e.g. FakeHDR), from the repo's extras/ folder.
    ("Extras", os.path.join(PLUGIN_DIR, "shaders", "extras")),
    (CUSTOM_NAME, CUSTOM_DIR),
]

# Source resolutions. TV systems are treated as their CRT raster – 240 lines (240p) or
# 480 lines (480i/p) – which is what CRT shaders look best with; handhelds use their
# real screen. The pixel size is not fixed: it follows from the real height of the
# game picture (720 lines -> 240p = 3x, 480i/p = 1.5x; 800 lines -> 3.33x / 1.67x).
# w = 0 means "height only".
SYSTEMS = [
    {"id": "240p", "label": "240p – NES, SNES, Mega Drive, PS1, N64, Saturn, Arcade", "w": 0, "h": 240},
    {"id": "480p", "label": "480i/p – PS2, GameCube, Wii, Dreamcast", "w": 0, "h": 480},
    {"id": "gb", "label": "Game Boy / Color", "w": 160, "h": 144},
    {"id": "gba", "label": "Game Boy Advance", "w": 240, "h": 160},
    {"id": "nds", "label": "Nintendo DS (one screen)", "w": 256, "h": 192},
    {"id": "psp", "label": "PSP", "w": 480, "h": 272},
    {"id": "gg", "label": "Game Gear", "w": 160, "h": 144},
    {"id": "ngp", "label": "Neo Geo Pocket", "w": 160, "h": 152},
    {"id": "ws", "label": "WonderSwan", "w": 224, "h": 144},
]
# System ids of older versions -> new ones
OLD_SYSTEM_IDS = {"nes": "240p", "snes": "240p", "md": "240p", "sms": "240p", "pce": "240p", "n64": "240p",
                  "psx": "240p", "saturn": "240p", "arcade": "240p",
                  "psx480": "480p", "dc": "480p", "ps2": "480p", "gc": "480p"}
SYSTEM_BY_ID = {s["id"]: s for s in SYSTEMS}

DEFAULT_SETTINGS = {
    "enabled": False,
    "preset": None,          # "<library>/<relative path>"
    "scale_mode": "system",  # "system" | "manual"
    "system": "240p",
    "pixel_size": 3.0,
    "game_height": 720,      # which pixel sizes the system presets use: 720p or 800p values
    "values_720_800": True,  # settings already use the 720p / 800p choice (0.7.1)
    "bilinear": True,        # bilinear filtering when the game image is scaled down
    "params": {},            # parameter values of the current preset: {name: value}
    "state": None,           # name of the loaded save state, if any
    "only_in_game": True,    # keep the Steam UI untouched
    "oled_defringe": False,  # Deck OLED only: reduce colour fringing (device setting, not per game)
    "profiles": {},          # Steam app id -> per-game copy of PROFILE_KEYS (+ "name")
}
# Settings that a per-game profile overrides. "only_in_game" stays global.
PROFILE_KEYS = ("enabled", "preset", "scale_mode", "system", "pixel_size", "game_height", "bilinear", "params",
                "state")
# What a save state stores.
STATE_KEYS = ("preset", "scale_mode", "system", "pixel_size", "game_height", "bilinear", "params")


# ---------------------------------------------------------------------- gamescope Wayland
# Parameters are passed to gamescope as "runtime uniforms" through its gamescope_reshade
# Wayland protocol. Then changing a parameter only updates a value: gamescope does not have
# to build the whole effect again. Every rebuild stops gamescope's compositor for a moment,
# and while a Steam menu is open on top of the game that pause sometimes made the Steam
# interface hang for minutes (until Steam's web helper crashed and restarted).
RUNTIME_PREFIX = "deckglass_"


class WaylandError(Exception):
    pass


def _wl_str(s):
    b = s.encode() + b"\0"
    return struct.pack("<I", len(b)) + b + b"\0" * (-len(b) % 4)


def _wl_array(data):
    return struct.pack("<I", len(data)) + data + b"\0" * (-len(data) % 4)


def _wl_msg(obj, opcode, payload=b""):
    return struct.pack("<II", obj, ((8 + len(payload)) << 16) | opcode) + payload


def _gamescope_sockets():
    """Wayland sockets of gamescope (gamescope-0, ...) in the user's runtime folder."""
    dirs = []
    if os.environ.get("XDG_RUNTIME_DIR"):
        dirs.append(os.environ["XDG_RUNTIME_DIR"])
    try:
        dirs.append(f"/run/user/{os.stat(decky.DECKY_USER_HOME).st_uid}")
    except OSError:
        pass
    found = []
    for d in dict.fromkeys(dirs):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            p = os.path.join(d, n)
            if n.startswith("gamescope-") and not n.endswith(".lock"):
                try:
                    if stat.S_ISSOCK(os.stat(p).st_mode):
                        found.append(p)
                except OSError:
                    pass
    return found


class _WaylandConn:
    """Just enough of the Wayland wire protocol to bind gamescope_reshade and set uniforms."""

    def __init__(self, path, timeout=2.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.buf = b""
        self.next_id = 2

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def new_id(self):
        i = self.next_id
        self.next_id += 1
        return i

    def send(self, data):
        self.sock.sendall(data)

    def events(self):
        """Yields (object, opcode, payload) until the caller stops."""
        while True:
            while len(self.buf) >= 8:
                obj, word = struct.unpack_from("<II", self.buf)
                size = word >> 16
                if size < 8:
                    raise WaylandError("bad message")
                if len(self.buf) < size:
                    break
                payload = self.buf[8:size]
                self.buf = self.buf[size:]
                yield obj, word & 0xFFFF, payload
            chunk = self.sock.recv(65536)
            if not chunk:
                raise WaylandError("gamescope closed the connection")
            self.buf += chunk

    @staticmethod
    def _str(payload, off):
        n = struct.unpack_from("<I", payload, off)[0]
        s = payload[off + 4:off + 4 + n].rstrip(b"\0").decode(errors="replace")
        return s, off + 4 + n + (-n % 4)

    def roundtrip(self, on_event=None):
        """wl_display.sync: returns once gamescope has handled everything sent so far."""
        cb = self.new_id()
        self.send(_wl_msg(1, 0, struct.pack("<I", cb)))
        for obj, op, payload in self.events():
            if obj == 1 and op == 0:  # wl_display.error
                _, code = struct.unpack_from("<II", payload)
                msg, _ = self._str(payload, 8)
                raise WaylandError(f"protocol error {code}: {msg}")
            if obj == cb and op == 0:  # wl_callback.done
                return
            if on_event:
                on_event(obj, op, payload)


def _reshade_bind(path, timeout=2.0):
    """Connects to gamescope's Wayland socket and binds gamescope_reshade.
    Returns (connection, object id), or None if this gamescope does not offer the protocol."""
    conn = _WaylandConn(path, timeout)
    try:
        registry = conn.new_id()
        conn.send(_wl_msg(1, 1, struct.pack("<I", registry)))  # wl_display.get_registry
        found = {}

        def on_event(obj, op, payload):
            if obj == registry and op == 0:  # wl_registry.global
                name = struct.unpack_from("<I", payload)[0]
                iface, off = _WaylandConn._str(payload, 4)
                if iface == "gamescope_reshade":
                    found["name"] = name
        conn.roundtrip(on_event)
        if "name" not in found:
            conn.close()
            return None
        reshade = conn.new_id()
        conn.send(_wl_msg(registry, 0, struct.pack("<I", found["name"]) + _wl_str("gamescope_reshade")
                          + struct.pack("<II", 1, reshade)))  # wl_registry.bind, version 1
        return conn, reshade
    except BaseException:
        conn.close()
        raise


def _uniform_msg(reshade, name, value):
    """gamescope_reshade.set_uniform_variable <RUNTIME_PREFIX><name> = value (float)."""
    return _wl_msg(reshade, 3, _wl_str(RUNTIME_PREFIX + name) + _wl_array(struct.pack("<f", float(value))))


def _reshade_set_uniforms(values):
    t0 = time.monotonic()
    ok = False
    try:
        ok = _reshade_set_uniforms_inner(values)
        return ok
    finally:
        diag(f"backend: gamescope_reshade {'check' if values is None else f'{len(values)} values'} "
             f"-> {'ok' if ok else 'failed'} in {(time.monotonic() - t0) * 1000:.0f} ms")


def _reshade_set_uniforms_inner(values):
    """Sets runtime uniforms <RUNTIME_PREFIX><name> = value (float) in gamescope.
    values=None only checks that gamescope offers the protocol. Returns True on success."""
    for path in _gamescope_sockets():
        conn = None
        try:
            bound = _reshade_bind(path)
            if not bound:
                continue
            conn, reshade = bound
            if values is None:
                return True
            conn.send(b"".join(_uniform_msg(reshade, k, v) for k, v in values.items()))
            conn.roundtrip()
            conn.send(_wl_msg(reshade, 0))  # gamescope_reshade.destroy
            return True
        except (OSError, WaylandError, struct.error) as e:
            logger.warning(f"gamescope_reshade via {path}: {e}")
        finally:
            if conn:
                conn.close()
    return False


# gamescope runs the effect only when it draws a new frame. When the picture stops changing
# (an idle Steam menu), no new frame comes, and an effect that compares frames (Motion Blur)
# would keep showing the blur of the last movement. While such an effect is on, DeckGlass
# asks gamescope to draw again 3 times per second: each request sets an unused runtime
# uniform, which makes gamescope repaint. Two repaints of a still picture clear the blur.
REPAINT_HZ = 3  # few, so the extra frames rarely collide with a game's own frames
REPAINT_UNIFORM = "_repaint"


def _needs_repaint(path):
    """Whether the preset compares frames and has to see a still picture to clear (Motion Blur)."""
    try:
        with open(path, errors="replace") as f:
            return "motionblur/mb-" in f.read()
    except OSError:
        return False


class _Repainter:
    def __init__(self, hz=REPAINT_HZ, sockets=None):
        self.interval = 1.0 / hz
        self.sockets = sockets or _gamescope_sockets
        self.active = False
        self.wake = threading.Event()
        self.thread = None
        self.sent = 0

    def set(self, on):
        if on == self.active:
            return
        self.active = on
        logger.info("repainting while the picture is still: " + ("on" if on else "off"))
        diag("backend: repainting " + ("on" if on else "off"))
        if on and not (self.thread and self.thread.is_alive()):
            self.thread = threading.Thread(target=self._run, name="deckglass-repaint", daemon=True)
            self.thread.start()
        self.wake.set()

    def _connect(self):
        for path in self.sockets():
            try:
                bound = _reshade_bind(path)
            except (OSError, WaylandError, struct.error):
                continue
            if bound:
                return bound
        return None

    def _run(self):
        conn = reshade = None
        while True:
            if not self.active:
                if conn:
                    conn.close()
                    conn = None
                self.wake.wait()
                self.wake.clear()
                continue
            try:
                if conn is None:
                    bound = self._connect()
                    if not bound:
                        self.wake.wait(5.0)
                        self.wake.clear()
                        continue
                    conn, reshade = bound
                    conn.sock.settimeout(1.0)
                self.sent += 1
                conn.send(_uniform_msg(reshade, REPAINT_UNIFORM, self.sent % 1000))
            except (OSError, WaylandError, struct.error) as e:
                logger.warning(f"repaint: {e}")
                if conn:
                    conn.close()
                conn = None
                self.wake.wait(2.0)
                self.wake.clear()
                continue
            time.sleep(self.interval)


_repainter = _Repainter()


# ====================================================================== diagnostics (test build)
# Records what happens around a freeze of Steam's interface, so its cause can be found from one
# occurrence. Nothing here changes how DeckGlass works.
#  - every second: GPU load, GPU clock, free memory, system load and the processes using the most
#    CPU in that second (for Steam's web helper also which part: renderer, GPU process, ...)
#  - the panel's heartbeat (every 0.5 s): if it stops, Steam's interface is blocked
#  - every action in the panel and every dialog, every call to gamescope, with its duration
#  - a report is written by itself when the heartbeat stops for 5 s or Steam kills its interface
#    as unresponsive (webhelper.txt), and on "Save report now": ~/DeckGlass/Diagnose/
DIAG_DIR = os.path.join(decky.DECKY_USER_HOME, "DeckGlass", "Diagnose")
DIAG_LOG = os.path.join(DIAG_DIR, "diagnose.log")
STEAM_LOGS = os.path.join(decky.DECKY_USER_HOME, ".local", "share", "Steam", "logs")
_diag_lock = threading.Lock()
_diag = {"beat": 0.0, "beat_seq": 0, "silent_since": 0.0, "freeze_at": 0.0, "reported": 0.0,
         "wh_size": -1, "last_report": "", "started": time.time()}


def _diag_now():
    t = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) + f".{int(t * 1000) % 1000:03d}"


def diag(msg):
    line = f"[{_diag_now()}] {msg}\n"
    try:
        with _diag_lock:
            os.makedirs(DIAG_DIR, exist_ok=True)
            with open(DIAG_LOG, "a", encoding="utf-8") as f:
                f.write(line)
    except OSError:
        pass


def _diag_timed(what, fn, *args):
    t0 = time.monotonic()
    try:
        return fn(*args)
    finally:
        diag(f"backend: {what} took {(time.monotonic() - t0) * 1000:.0f} ms")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _gpu_paths():
    import glob
    busy = sorted(glob.glob("/sys/class/drm/card*/device/gpu_busy_percent"))
    return busy[0] if busy else "", (os.path.join(os.path.dirname(busy[0]), "pp_dpm_sclk") if busy else "")


class _Sampler:
    """Once a second: system state, heartbeat check, freeze reports."""

    def __init__(self):
        self.prev = {}      # pid -> cpu ticks
        self.names = {}     # pid -> name
        self.prev_t = None
        self.busy, self.sclk = _gpu_paths()
        self.hz = os.sysconf("SC_CLK_TCK")
        self.thread = threading.Thread(target=self._run, name="deckglass-diag", daemon=True)

    def start(self):
        self.thread.start()

    def _name(self, pid):
        n = self.names.get(pid)
        if n is None:
            n = _read(f"/proc/{pid}/comm").strip() or "?"
            if n.startswith("steamwebhelper"):
                cmd = _read(f"/proc/{pid}/cmdline").split("\0")
                kind = next((c[7:] for c in cmd if c.startswith("--type=")), "browser")
                sub = next((c[19:] for c in cmd if c.startswith("--utility-sub-type=")), "")
                n = f"steamwebhelper[{kind}{':' + sub.rsplit('.', 1)[-1] if sub else ''}]"
            self.names[pid] = n
        return n

    def _top(self):
        now = time.monotonic()
        cur = {}
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            s = _read(f"/proc/{d}/stat")
            if not s:
                continue
            try:
                parts = s[s.rindex(")") + 2:].split()
                cur[int(d)] = (int(parts[11]) + int(parts[12]), int(parts[21]) * os.sysconf("SC_PAGE_SIZE"))
            except (ValueError, IndexError):
                continue
        out = []
        if self.prev_t is not None:
            dt = max(now - self.prev_t, 0.001)
            for pid, (ticks, rss) in cur.items():
                d = ticks - self.prev.get(pid, ticks)
                if d > 0:
                    out.append((d / self.hz / dt * 100, pid, rss))
        self.prev = {p: v[0] for p, v in cur.items()}
        self.names = {p: n for p, n in self.names.items() if p in cur}
        self.prev_t = now
        out.sort(reverse=True)
        return " ".join(f"{self._name(pid)}({pid})={pct:.0f}%/{rss // 1048576}MB" for pct, pid, rss in out[:6])

    def _system(self):
        gpu = _read(self.busy).strip() if self.busy else "?"
        sclk = next((ln.split(":")[1].strip() for ln in _read(self.sclk).splitlines() if ln.endswith("*")), "?") \
            if self.sclk else "?"
        mem = next((int(ln.split()[1]) // 1024 for ln in _read("/proc/meminfo").splitlines()
                    if ln.startswith("MemAvailable")), -1)
        load = _read("/proc/loadavg").split(" ")[0]
        return f"gpu={gpu}% sclk={sclk} mem_free={mem}MB load={load}"

    def _steam_killed(self):
        """New lines in Steam's webhelper.txt about killing an unresponsive browser."""
        path = os.path.join(STEAM_LOGS, "webhelper.txt")
        try:
            size = os.path.getsize(path)
        except OSError:
            return False
        last = _diag["wh_size"]
        _diag["wh_size"] = size
        if last < 0 or size <= last:
            return False
        try:
            with open(path, "rb") as f:
                f.seek(last)
                new = f.read(size - last).decode(errors="replace")
        except OSError:
            return False
        for ln in new.splitlines():
            if "unresponsive" in ln or "WasHidden" in ln:
                diag(f"steam: {ln.strip()}")
        return "killing unresponsive browser" in new

    def _run(self):
        while True:
            try:
                now = time.time()
                beat = _diag["beat"]
                age = now - beat if beat else -1
                diag(f"sample: {self._system()} panel_heartbeat_age={age:.1f}s | top: {self._top()}")
                if beat and age < 2 and _diag["silent_since"]:
                    diag(f"panel heartbeat back after {now - _diag['silent_since']:.1f}s")
                    _diag["silent_since"] = 0.0
                if beat and age > 2 and not _diag["silent_since"]:
                    _diag["silent_since"] = beat
                    diag(f"FREEZE? the panel's heartbeat stopped at {time.strftime('%H:%M:%S', time.localtime(beat))}")
                if beat and age > 5 and not _diag["freeze_at"]:
                    _diag["freeze_at"] = beat
                if self._steam_killed():
                    diag("FREEZE: Steam killed its interface as unresponsive")
                    _diag["freeze_at"] = _diag["freeze_at"] or now - 140
                    _diag["kill_at"] = now
                fa = _diag["freeze_at"]
                # report once the interface is back (heartbeat again) or 30 s after Steam's kill
                if fa and fa > _diag["reported"] and (
                        (beat and now - beat < 2) or (_diag.get("kill_at") and now - _diag["kill_at"] > 30)):
                    _diag["reported"] = fa
                    write_report(fa - 180, "automatic: freeze detected")
                    _diag["freeze_at"] = 0.0
                    _diag.pop("kill_at", None)
            except Exception as e:  # noqa: BLE001
                diag(f"sampler error: {type(e).__name__}: {e}")
            time.sleep(1.0)


def _lines_since(path, since, parse):
    """Lines of a log whose timestamp (parse(line) -> epoch or None) is at or after since."""
    out, keep = [], False
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                t = parse(ln)
                if t is not None:
                    keep = t >= since
                if keep:
                    out.append(ln.rstrip("\n"))
    except OSError:
        return [f"({path}: not readable)"]
    return out[-4000:]


def _parse_bracket(ln):  # "[2026-12-11 10:09:31] ..." (Steam) and "[2026-12-11 10:09:31.123] ..." (this log)
    if len(ln) > 20 and ln[0] == "[" and ln[5] == "-" and ln[11] in " T":
        try:
            return time.mktime(time.strptime(ln[1:20], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            return None
    return None


def _parse_cef(ln):  # "[pid:tid:1211/100931.955053:..."
    try:
        stamp = ln.split(":")[2]
        md, hms = stamp.split("/")
        y = time.localtime().tm_year
        return time.mktime(time.strptime(f"{y}{md}{hms[:6]}", "%Y%m%d%H%M%S"))
    except (IndexError, ValueError):
        return None


def write_report(since, why):
    """One file with everything around the freeze: this log, Steam's logs and the journals."""
    name = time.strftime("report-%Y-%m-%d_%H-%M-%S.txt")
    path = os.path.join(DIAG_DIR, name)
    since_s = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(since))
    parts = [f"DeckGlass diagnostic report ({why}), from {since_s}\n"]
    parts.append("===== DeckGlass diagnose.log\n" + "\n".join(_lines_since(DIAG_LOG, since, _parse_bracket)))
    parts.append("===== Steam webhelper.txt\n" + "\n".join(
        _lines_since(os.path.join(STEAM_LOGS, "webhelper.txt"), since, _parse_bracket)))
    parts.append("===== Steam cef_log.txt\n" + "\n".join(
        _lines_since(os.path.join(STEAM_LOGS, "cef_log.txt"), since, _parse_cef)))
    parts.append("===== Steam console_log.txt\n" + "\n".join(
        _lines_since(os.path.join(STEAM_LOGS, "console_log.txt"), since, _parse_bracket)))
    env = dict(os.environ, LD_LIBRARY_PATH="", LC_ALL="C")
    for title, cmd in (("system journal", ["journalctl", "-b", "0", "--since", since_s, "--no-pager"]),
                       ("user journal", ["journalctl", "--user", "-b", "0", "--since", since_s, "--no-pager"])):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env)
            parts.append(f"===== {title}\n" + (r.stdout or r.stderr)[-2_000_000:])
        except (OSError, subprocess.TimeoutExpired) as e:
            parts.append(f"===== {title}\n({e})")
    try:
        os.makedirs(DIAG_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n\n".join(parts) + "\n")
        _diag["last_report"] = path
        diag(f"report written: {path}")
        logger.info(f"diagnostic report written: {path}")
    except OSError as e:
        diag(f"report failed: {e}")
    return path


_sampler = _Sampler()
# ====================================================================== end of diagnostics


def _xprop_set(value):
    t0 = time.monotonic()
    try:
        return _xprop_set_inner(value)
    finally:
        diag(f"backend: xprop GAMESCOPE_RESHADE_EFFECT={value or '(removed)'} took {(time.monotonic() - t0) * 1000:.0f} ms")


def _xprop_set_inner(value):
    env = dict(os.environ)
    env["DISPLAY"] = ":0"
    env["LD_LIBRARY_PATH"] = ""
    if value:
        cmd = ["xprop", "-root", "-f", "GAMESCOPE_RESHADE_EFFECT", "8u", "-set", "GAMESCOPE_RESHADE_EFFECT", value]
    else:
        cmd = ["xprop", "-root", "-remove", "GAMESCOPE_RESHADE_EFFECT"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.error(f"xprop failed: {e}")
        return False
    if r.returncode != 0:
        logger.error(f"xprop failed: {r.stderr.strip()}")
        return False
    return True


# Folders that only hold shader sources, old variants or need HDR output.
HIDDEN_DIRS = {"shaders", "shader", "old", "hooks", "resources", "include", "includes", "hdr", "bezel", "test",
               "__macosx"}


def _tidy_labels(names):
    """Strip a prefix shared by every preset in a folder, e.g. "RC GDV-NTSC - "."""
    if len(names) < 2:
        return {n: n for n in names}
    prefix = os.path.commonprefix(names)
    cut = prefix.rfind(" - ")
    if cut <= 0:
        return {n: n for n in names}
    cut += 3
    return {n: (n[cut:].strip() or n) for n in names}


def _scan(lib, root, rel=""):
    path = os.path.join(root, rel)
    try:
        entries = sorted(os.scandir(path), key=lambda e: e.name.lower())
    except OSError:
        return None
    folders, stems = [], []
    for e in entries:
        if e.name.startswith(".") or e.name.startswith("._"):
            continue
        if e.is_dir():
            if e.name.lower() in HIDDEN_DIRS:
                continue
            sub = _scan(lib, root, os.path.join(rel, e.name) if rel else e.name)
            if sub:
                folders.append(sub)
        elif e.name.lower().endswith(".slangp"):
            stems.append(e.name[:-7])
    if not folders and not stems:
        return None
    labels = _tidy_labels(stems)
    presets = [{"key": f"{lib}/{rel + '/' if rel else ''}{st}.slangp", "label": labels[st]} for st in stems]
    presets.sort(key=lambda p: p["label"].lower())
    return {"name": os.path.basename(rel) if rel else lib, "folders": folders, "presets": presets}


def _build_library():
    libs = []
    for name, root in LIBRARIES:
        node = _scan(name, root) if os.path.isdir(root) else None
        if node is None:
            node = {"name": name, "folders": [], "presets": []}
        libs.append(node)
    return {"name": "", "folders": libs, "presets": []}


# Library names that changed between versions: old preset-key prefix -> new one.
RENAMED_LIBRARIES = {"RetroCrisis/": "Retro_Crisis/", "Retro Crisis/": "Retro_Crisis/",
                     "Custom/": "Custom_Shaders/", "Custom Shaders/": "Custom_Shaders/"}


def _migrate_key(key):
    if isinstance(key, str):
        for old, new in RENAMED_LIBRARIES.items():
            if key.startswith(old):
                return new + key[len(old):]
    return key


def _migrate_block(block):
    if block.get("system") in OLD_SYSTEM_IDS:
        block["system"] = OLD_SYSTEM_IDS[block["system"]]
    if "preset" in block:
        block["preset"] = _migrate_key(block["preset"])
    if isinstance(block.get("params"), dict):
        block["params"] = {_migrate_key(k): v for k, v in block["params"].items()}


def _migrate(data):
    """Rewrite preset keys saved by older versions (settings, per-preset parameters,
    per-game profiles)."""
    fix = _migrate_block
    fix(data)
    for st in (data.get("states") or {}).values():
        if isinstance(st, dict):
            fix(st)
    for prof in (data.get("profiles") or {}).values():
        if isinstance(prof, dict):
            fix(prof)
    # 0.8: parameters belong to the current preset only (older versions kept them per
    # preset): keep the values of the current preset, drop the rest.
    def flatten(block):
        params = block.get("params")
        if isinstance(params, dict) and any(isinstance(v, dict) for v in params.values()):
            current = params.get(block.get("preset"))
            block["params"] = dict(current) if isinstance(current, dict) else {}
    flatten(data)
    for prof in (data.get("profiles") or {}).values():
        if isinstance(prof, dict):
            flatten(prof)

    if not data.get("values_720_800"):
        # 0.7.1: "Black bars" became a 720p / 800p choice; 720p is the new default
        data["game_height"] = 720
        for prof in (data.get("profiles") or {}).values():
            if isinstance(prof, dict):
                prof["game_height"] = 720
        data["values_720_800"] = True
    return data


def _state_filename(name):
    """File name for a save state name: characters that cannot be part of a file name
    are replaced, a leading dot (hidden file) is removed."""
    clean = "".join("-" if c in '/\\\0' or ord(c) < 32 else c for c in name).strip().lstrip(".").strip()
    return clean[:64]


def _state_path(name):
    fname = _state_filename(name or "")
    return os.path.join(STATES_DIR, fname + STATE_EXT) if fname else None


def _read_state(name):
    path = _state_path(name)
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception:
        logger.exception(f"could not read save state {path}")
        return None
    if not isinstance(data, dict) or not data.get("preset"):
        return None
    _migrate_block(data)
    return {k: data[k] for k in STATE_KEYS if k in data}


def _write_state(name, state):
    os.makedirs(STATES_DIR, exist_ok=True)
    path = _state_path(name)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"deckglass_save_state": 1, **state}, f, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def _list_states():
    out = []
    try:
        entries = os.listdir(STATES_DIR)
    except OSError:
        return out
    for entry in entries:
        if entry.startswith(".") or not entry.lower().endswith(STATE_EXT):
            continue
        name = entry[:-len(STATE_EXT)]
        st = _read_state(name)
        if st:
            out.append({"name": name, "preset": st.get("preset")})
    out.sort(key=lambda x: x["name"].lower())
    return out


def _move_states_to_files(settings):
    """Before 0.9 all save states were stored inside settings.json: write each one to
    its own file. Returns True when settings changed."""
    states = settings.get("states")
    if not isinstance(states, dict) or not states:
        return settings.pop("states", None) is not None
    # keep a copy of the old settings file, just in case
    backup = os.path.join(os.path.dirname(STATES_DIR), "settings-before-0.9.json")
    if os.path.isfile(SETTINGS_FILE) and not os.path.exists(backup):
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        shutil.copy2(SETTINGS_FILE, backup)
    renamed = {}
    for name, st in states.items():
        if not isinstance(st, dict) or not st.get("preset"):
            continue
        base = _state_filename(name) or "save-state"
        target, n = base, 2
        while os.path.exists(_state_path(target)):
            existing = _read_state(target)
            if existing == {k: st[k] for k in STATE_KEYS if k in st}:
                break  # already moved (e.g. an earlier attempt)
            target, n = f"{base} ({n})", n + 1
        else:
            _write_state(target, {k: st[k] for k in STATE_KEYS if k in st})
        if target != name:
            renamed[name] = target
    for block in [settings] + [p for p in (settings.get("profiles") or {}).values() if isinstance(p, dict)]:
        if block.get("state") in renamed:
            block["state"] = renamed[block["state"]]
    settings.pop("states", None)
    logger.info(f"moved {len(states)} save states to {STATES_DIR}")
    return True


def _move_old_custom_dir():
    """Move presets from earlier custom folders into CUSTOM_DIR."""
    for old in OLD_CUSTOM_DIRS:
        if not os.path.isdir(old):
            continue
        for entry in os.listdir(old):
            src = os.path.join(old, entry)
            dst = os.path.join(CUSTOM_DIR, entry)
            if os.path.exists(dst):
                logger.warning(f"not moving {src}: {dst} already exists")
                continue
            try:
                shutil.move(src, dst)
            except OSError:
                logger.exception(f"could not move {src}")
        try:
            os.rmdir(old)  # only succeeds when it is empty now
        except OSError:
            pass


def _preset_pixel_size(sysd, game_height):
    """Pixel size of a system preset from the 720p or the 800p table (one decimal)."""
    lines = 800 if int(game_height or 720) == 800 else 720
    exact = min(1280 / sysd["w"], lines / sysd["h"]) if sysd["w"] else lines / sysd["h"]
    return slangfx_build.nice_pixel_size(exact)


def _write_fx(fx):
    digest = hashlib.sha1(fx.encode()).hexdigest()[:12]
    os.makedirs(SHADERS_DIR, exist_ok=True)
    name = f"{FX_PREFIX}{digest}.fx"
    with open(os.path.join(SHADERS_DIR, name), "w") as f:
        f.write(fx)
    return name


def _is_oled():
    """Steam Deck OLED reports "Galileo", the LCD model "Jupiter"."""
    try:
        with open("/sys/class/dmi/id/product_name") as f:
            return f.read().strip() == "Galileo"
    except OSError:
        return False


IS_OLED = _is_oled()


GAMESCOPE_NAMES = ("gamescope", "gamescope-wl")


def _proc_info(pid):
    """(comm, parent pid) of a process, or None."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            stat = f.read()
        comm = stat[stat.index("(") + 1:stat.rindex(")")]
        ppid = int(stat[stat.rindex(")") + 2:].split()[1])
        return comm, ppid
    except (OSError, ValueError, IndexError):
        return None


def _gamescope_pids():
    """PIDs of the main gamescope process(es): helpers started by gamescope itself
    come and go and must not count as a crash."""
    found = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            info = _proc_info(int(d))
            if info and info[0] in GAMESCOPE_NAMES:
                found[int(d)] = info[1]
    return {pid for pid, ppid in found.items() if ppid not in found}


def _boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return ""


def _write_guard(fx, pids, app_id=None):
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with open(GUARD_FILE, "w") as f:
        json.dump({"fx": fx, "pids": sorted(pids), "app_id": app_id, "boot_id": _boot_id()}, f)


def _clear_guard():
    try:
        os.remove(GUARD_FILE)
    except FileNotFoundError:
        pass


class Plugin:
    settings = dict(DEFAULT_SETTINGS)
    current_fx = None    # effect gamescope was told to show
    effect_pids = set()  # gamescope main process(es) at that time
    pending_fx = None    # effect waiting for SWITCH_GAP to pass
    switch_task = None
    last_switch = 0.0
    built = None         # (signature, fx name) of the last conversion
    runtime_ok = None    # (gamescope pids, bool): gamescope takes parameters as runtime uniforms
    lock = None
    last_error = None
    in_game = False
    app_id = None      # Steam app id of the running game (string)
    app_name = None
    guard_task = None

    @staticmethod
    def _active():
        """The settings in effect: the running game's profile, or the global settings."""
        prof = Plugin.settings.get("profiles", {}).get(Plugin.app_id) if Plugin.app_id else None
        return prof if prof is not None else Plugin.settings

    # ------------------------------------------------------------------ settings
    @staticmethod
    async def _load():
        try:
            with open(SETTINGS_FILE) as f:
                data = json.load(f)
            s = dict(DEFAULT_SETTINGS)
            s.update(_migrate(data))
            Plugin.settings = s
        except FileNotFoundError:
            Plugin.settings = dict(DEFAULT_SETTINGS)
        except Exception:
            logger.exception("could not read settings")
            Plugin.settings = dict(DEFAULT_SETTINGS)

    @staticmethod
    def _save():
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(Plugin.settings, f, indent=1)
        os.replace(tmp, SETTINGS_FILE)

    # ------------------------------------------------------------------ library
    @staticmethod
    def _resolve_preset(key):
        if not key or "/" not in key:
            return None
        lib, rel = key.split("/", 1)
        for name, root in LIBRARIES:
            if name == lib:
                path = os.path.normpath(os.path.join(root, rel))
                if path.startswith(os.path.normpath(root) + os.sep) and os.path.isfile(path):
                    return path
        return None

    async def get_custom_dir(self):
        return CUSTOM_DIR

    async def get_library(self):
        """Preset tree for the file browser: libraries are the top-level folders."""
        return await asyncio.to_thread(_build_library)

    async def get_params(self):
        """Parameters of the active preset with their current values."""
        a = Plugin._active()
        path = Plugin._resolve_preset(a.get("preset"))
        if not path:
            return []
        try:
            return await asyncio.to_thread(slangfx_build.list_parameters, path, a.get("params") or {})
        except Exception:
            logger.exception("list parameters")
            return []

    async def get_systems(self):
        return SYSTEMS

    async def get_settings(self):
        a = Plugin._active()
        res = {k: a.get(k, DEFAULT_SETTINGS[k]) for k in PROFILE_KEYS if k != "params"}
        res.update({
            "only_in_game": Plugin.settings.get("only_in_game", True),
            "state": a.get("state"),
            "is_oled": IS_OLED,
            "oled_defringe": bool(Plugin.settings.get("oled_defringe")),
            "last_error": Plugin.last_error,
            "app_id": Plugin.app_id,
            "app_name": Plugin.app_name,
            "profile_active": a is not Plugin.settings,
            "profile_count": len(Plugin.settings.get("profiles") or {}),
            # Decky Smooth Frames or LS Deck generating frames in this game (from the shared status)
            "frame_generation_by": [g.get("name") or g.get("plugin") for g in shared_game("deckglass", Plugin.app_id)
                                    if g.get("frame_generation")] if Plugin.app_id else [],
        })
        return res

    # ------------------------------------------------------------------ apply
    @staticmethod
    def _options(key):
        s = Plugin._active()
        params = s.get("params") or {}
        if s.get("scale_mode") == "manual":
            return Options(pixel_size=float(s.get("pixel_size") or 1.0), params=params)
        sysd = SYSTEM_BY_ID.get(s.get("system"), SYSTEM_BY_ID["240p"])
        return Options(pixel_size=_preset_pixel_size(sysd, s.get("game_height")), params=params)

    @staticmethod
    def _defringe():
        return IS_OLED and bool(Plugin.settings.get("oled_defringe"))

    @staticmethod
    def _build(key, runtime=False):
        """Converts the preset. runtime: parameters become gamescope runtime uniforms, so the
        effect does not depend on their values. Returns (fx name, parameter list)."""
        path = Plugin._resolve_preset(key)
        if not path:
            raise ConvertError("Preset not found")
        opts = Plugin._options(key)
        opts.defringe = Plugin._defringe()
        opts.bilinear = bool(Plugin._active().get("bilinear", True))
        opts.runtime_params = RUNTIME_PREFIX if runtime else None
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = None
        sig = (key, mtime, opts.pixel_size, opts.defringe, opts.bilinear, runtime,
               None if runtime else tuple(sorted(opts.params.items())))
        if Plugin.built and Plugin.built[0] == sig and os.path.isfile(os.path.join(SHADERS_DIR, Plugin.built[1])):
            # same effect as last time (only parameter values changed): nothing to convert
            return Plugin.built[1], slangfx_build.list_parameters(path, opts.params)
        tag = hashlib.sha1(key.encode()).hexdigest()[:10]
        opts.lut_dir = f"{LUT_ROOT}/{tag}"
        slangfx_build.CACHE_DIR = CACHE_DIR
        fx, luts, plist = convert(path, opts)
        name = _write_fx(fx)
        for src, rel in luts:
            dst = os.path.join(TEXTURES_DIR, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
                shutil.copyfile(src, dst)
        Plugin.built = (sig, name)
        return name, plist

    @staticmethod
    def _cleanup(keep):
        """Deletes old effect files, except those in keep (on screen, waiting, last built):
        gamescope reads the file again when the size of the game picture changes."""
        keep = {k for k in keep if k}
        for p in Path(SHADERS_DIR).glob(f"{FX_PREFIX}*.fx"):
            if p.name not in keep:
                try:
                    p.unlink()
                except OSError:
                    pass

    @staticmethod
    def _keep():
        return {Plugin.current_fx, Plugin.pending_fx, Plugin.built[1] if Plugin.built else None}

    @staticmethod
    def _runtime_supported(pids):
        """Whether the running gamescope takes parameters as runtime uniforms (checked once
        per gamescope process)."""
        if not pids:
            return False
        if Plugin.runtime_ok and Plugin.runtime_ok[0] == pids:
            return Plugin.runtime_ok[1]
        ok = _reshade_set_uniforms(None)
        logger.info("gamescope takes parameters without recompiling" if ok else
                    "gamescope has no gamescope_reshade protocol; parameters are compiled in")
        Plugin.runtime_ok = (pids, ok)
        return ok

    # ------------------------------------------------------------------ effect switching
    @staticmethod
    async def _set_effect(name, pids=None):
        """Hands an effect to gamescope (None = no effect). New effects are spaced at least
        SWITCH_GAP apart; a change that arrives meanwhile replaces the waiting one."""
        if pids is None:
            pids = _gamescope_pids()
        restarted = bool(pids) and pids != Plugin.effect_pids
        if name is None:
            Plugin._cancel_switch()
            _xprop_set(None)
            Plugin.current_fx = None
            Plugin.effect_pids = pids
            _clear_guard()
            return
        if name == Plugin.current_fx and not restarted:
            Plugin._cancel_switch()  # back to what is on screen: drop a waiting change
            return
        Plugin.pending_fx = name
        wait = Plugin.last_switch + SWITCH_GAP - time.monotonic()
        if wait <= 0 or restarted:
            Plugin._cancel_switch(keep_pending=True)
            Plugin._do_switch(pids)
        elif not (Plugin.switch_task and not Plugin.switch_task.done()):
            Plugin.switch_task = asyncio.create_task(Plugin._delayed_switch(wait))

    @staticmethod
    def _cancel_switch(keep_pending=False):
        if Plugin.switch_task and not Plugin.switch_task.done():
            Plugin.switch_task.cancel()
        Plugin.switch_task = None
        if not keep_pending:
            Plugin.pending_fx = None

    @staticmethod
    async def _delayed_switch(wait):
        try:
            await asyncio.sleep(wait)
            async with Plugin.lock:
                Plugin.switch_task = None
                if Plugin.pending_fx:
                    Plugin._do_switch(_gamescope_pids())
                    await asyncio.to_thread(Plugin._cleanup, Plugin._keep())
        except asyncio.CancelledError:
            pass

    @staticmethod
    def _do_switch(pids):
        name = Plugin.pending_fx
        Plugin.pending_fx = None
        _write_guard(name, pids, Plugin.app_id if Plugin._active() is not Plugin.settings else None)
        diag(f"backend: switching gamescope to effect {name}")
        _xprop_set(name)
        Plugin.last_switch = time.monotonic()
        if Plugin.guard_task:
            Plugin.guard_task.cancel()
        Plugin.guard_task = asyncio.create_task(Plugin._watch_guard(name, pids))
        Plugin.current_fx = name
        Plugin.effect_pids = pids

    @staticmethod
    async def _apply():
        """Convert the selected preset (if enabled) and hand it to gamescope."""
        try:
            return await Plugin._apply_effect()
        finally:
            Plugin._tell_others()

    @staticmethod
    def _tell_others():
        """DeckGlass' part of the shared status: the shader on screen now (it costs GPU time, so the
        frame generation plugins can name it)."""
        s = Plugin._active()
        on = bool(s.get("enabled") and s.get("preset") and (Plugin.in_game or not Plugin.settings.get("only_in_game", True)))
        shader = s["preset"].rsplit("/", 1)[-1].rsplit(".", 1)[0] if on else ""
        games = {Plugin.app_id: {"shader": shader}} if Plugin.app_id and shader else {}
        try:
            shared_write("deckglass", "DeckGlass", games, shader=shader)
        except OSError:
            logger.exception("shared status")

    @staticmethod
    async def _tell_loop():
        while True:
            await asyncio.sleep(10)
            Plugin._tell_others()

    @staticmethod
    async def _apply_effect():
        s = Plugin._active()
        only_in_game = Plugin.settings.get("only_in_game", True)
        if not s.get("enabled") or not s.get("preset") or (only_in_game and not Plugin.in_game):
            if Plugin._defringe():
                # no retro shader right now, but the OLED defringe still applies everywhere
                name = _write_fx(slangfx_build.defringe_only_fx())
                await Plugin._set_effect(name)
                await asyncio.to_thread(Plugin._cleanup, Plugin._keep())
            else:
                await Plugin._set_effect(None)
            _repainter.set(False)
            _clear_guard()
            plist = []
            path = Plugin._resolve_preset(s.get("preset"))
            if path:
                try:
                    plist = await asyncio.to_thread(slangfx_build.list_parameters, path, s.get("params") or {})
                except Exception:
                    logger.exception("list parameters")
            return {"ok": True, "params": plist, "warning": Plugin.last_error}
        key = s["preset"]
        pids = await asyncio.to_thread(_gamescope_pids)
        runtime = await asyncio.to_thread(Plugin._runtime_supported, pids)
        try:
            name, plist = await asyncio.to_thread(_diag_timed, f"build {key}", Plugin._build, key, runtime)
            if runtime:
                # values first, so the effect shows them from its first frame on
                values = {p["name"]: p["value"] for p in plist}
                if not await asyncio.to_thread(_reshade_set_uniforms, values):
                    logger.warning("could not pass parameters to gamescope; compiling them in")
                    Plugin.runtime_ok = (pids, False)
                    name, plist = await asyncio.to_thread(Plugin._build, key, False)
        except ConvertError as e:
            Plugin.last_error = f"Conversion failed: {e}"
            logger.error(f"convert {key}: {e}")
            return {"ok": False, "error": Plugin.last_error, "params": []}
        except Exception as e:
            Plugin.last_error = f"Internal error ({type(e).__name__}): {e}"
            logger.exception(f"convert {key}")
            return {"ok": False, "error": Plugin.last_error, "params": []}
        await Plugin._set_effect(name, pids)
        _repainter.set(bool(Plugin.runtime_ok and Plugin.runtime_ok[1])
                       and await asyncio.to_thread(_needs_repaint, Plugin._resolve_preset(key)))
        Plugin.last_error = None
        await asyncio.to_thread(Plugin._cleanup, Plugin._keep())
        return {"ok": True, "params": plist}

    @staticmethod
    async def _watch_guard(fx, pids_before):
        """If gamescope dies right after a shader was set, disable the shader."""
        try:
            await asyncio.sleep(GUARD_SECONDS)
        except asyncio.CancelledError:
            return
        if pids_before and not pids_before <= _gamescope_pids():
            logger.error(f"gamescope restarted after setting {fx}; disabling shader")
            async with Plugin.lock:
                Plugin._active()["enabled"] = False
                Plugin._save()
                Plugin.last_error = CRASH_MESSAGE
                await Plugin._set_effect(None)
                _repainter.set(False)
        _clear_guard()

    async def update_settings(self, changes):
        """Merge changes from the UI, save and re-apply."""
        async with Plugin.lock:
            if changes.get("enabled") or "preset" in changes:
                Plugin.last_error = None
            target = Plugin._active()
            if "preset" in changes and changes["preset"] != target.get("preset"):
                # another shader: parameters start from its defaults, no save state loaded
                target["params"] = {}
                target["state"] = None
            for k in ("enabled", "preset", "scale_mode", "system", "pixel_size", "game_height", "bilinear"):
                if k in changes:
                    target[k] = changes[k]
            if "oled_defringe" in changes:
                Plugin.settings["oled_defringe"] = bool(changes["oled_defringe"])
            if "only_in_game" in changes:
                Plugin.settings["only_in_game"] = bool(changes["only_in_game"])
            Plugin._save()
            return await Plugin._apply()

    async def set_param(self, preset, name, value):
        async with Plugin.lock:
            a = Plugin._active()
            if preset != a.get("preset"):
                return {"ok": False, "error": "The shader was changed in the meantime", "params": []}
            a.setdefault("params", {})[name] = float(value)
            Plugin._save()
            return await Plugin._apply()

    async def set_params(self, preset, values):
        """Apply several parameter changes at once (one recompile in gamescope)."""
        async with Plugin.lock:
            a = Plugin._active()
            if preset != a.get("preset"):
                return {"ok": False, "error": "The shader was changed in the meantime", "params": []}
            p = a.setdefault("params", {})
            for name, value in (values or {}).items():
                p[str(name)] = float(value)
            Plugin._save()
            return await Plugin._apply()

    async def reset_params(self, preset):
        async with Plugin.lock:
            a = Plugin._active()
            if preset == a.get("preset"):
                a["params"] = {}
            Plugin._save()
            return await Plugin._apply()

    # ------------------------------------------------------------------ save states
    async def get_states(self):
        return await asyncio.to_thread(_list_states)

    async def get_states_dir(self):
        return STATES_DIR

    async def save_state(self, name):
        name = _state_filename(" ".join(str(name or "").split()))
        if not name:
            return {"ok": False, "error": "Please enter a name", "params": []}
        async with Plugin.lock:
            a = Plugin._active()
            if not a.get("preset"):
                return {"ok": False, "error": "Choose a preset first", "params": []}
            try:
                _write_state(name, {k: copy.deepcopy(a.get(k, DEFAULT_SETTINGS[k])) for k in STATE_KEYS})
            except OSError as e:
                logger.exception("save state")
                return {"ok": False, "error": f"Could not save: {e.strerror or e}", "params": []}
            a["state"] = name
            Plugin._save()
            return await Plugin._apply()

    async def load_state(self, name):
        async with Plugin.lock:
            st = _read_state(name)
            if not st:
                return {"ok": False, "error": "Save state not found", "params": []}
            a = Plugin._active()
            for k in STATE_KEYS:
                if k in st:
                    a[k] = copy.deepcopy(st[k])
            a["state"] = name
            a["enabled"] = True
            Plugin.last_error = None
            Plugin._save()
            return await Plugin._apply()

    async def delete_state(self, name):
        async with Plugin.lock:
            path = _state_path(name)
            if path:
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    return {"ok": False, "error": f"Could not delete: {e.strerror or e}", "params": []}
            for block in [Plugin.settings] + list((Plugin.settings.get("profiles") or {}).values()):
                if block.get("state") == name:
                    block["state"] = None
            Plugin._save()
            return await Plugin._apply()

    async def set_in_game(self, running, app_id=None, app_name=None):
        """Called by the frontend whenever the running game changes."""
        app_id = str(app_id) if running and app_id not in (None, "", 0, "0") else None
        async with Plugin.lock:
            if bool(running) == Plugin.in_game and app_id == Plugin.app_id:
                return {"ok": True, "params": []}
            Plugin.in_game = bool(running)
            Plugin.app_id = app_id
            Plugin.app_name = app_name if app_id else None
            return await Plugin._apply()

    async def set_profile(self, enabled):
        """Per-game switch: on = store the current settings for the running game."""
        async with Plugin.lock:
            if not Plugin.app_id:
                return {"ok": False, "error": "No game is running", "params": []}
            profiles = Plugin.settings.setdefault("profiles", {})
            if enabled:
                if Plugin.app_id not in profiles:
                    prof = {k: copy.deepcopy(Plugin.settings.get(k, DEFAULT_SETTINGS[k])) for k in PROFILE_KEYS}
                    prof["name"] = Plugin.app_name
                    profiles[Plugin.app_id] = prof
            else:
                profiles.pop(Plugin.app_id, None)
            Plugin._save()
            return await Plugin._apply()

    async def remove_all_profiles(self):
        """Removes every per-game profile; all games use the global settings again."""
        async with Plugin.lock:
            Plugin.settings["profiles"] = {}
            Plugin._save()
            return await Plugin._apply()

    async def reapply(self):
        async with Plugin.lock:
            return await Plugin._apply()

    # ------------------------------------------------------------------ diagnostics
    async def diag_beat(self, seq, drift_ms=0):
        """The panel's heartbeat (every 0.5 s from Steam's interface)."""
        _diag["beat"] = time.time()
        _diag["beat_seq"] = seq
        if drift_ms and drift_ms > 400:
            diag(f"frontend: heartbeat {seq} came {drift_ms:.0f} ms late (Steam's interface was busy)")
        return True

    async def diag_event(self, text):
        diag(f"frontend: {text}")
        return True

    async def diag_report(self):
        path = await asyncio.to_thread(write_report, time.time() - 900, "saved by hand")
        return path

    async def diag_info(self):
        return {"dir": DIAG_DIR, "last_report": _diag["last_report"]}

    # ------------------------------------------------------------------ lifecycle
    async def _main(self):
        Plugin.lock = asyncio.Lock()
        diag("DeckGlass started (diagnostic build)")
        _sampler.start()
        slangfx_preset.FALLBACK_ROOTS[:] = [BUNDLED_SLANG]
        try:
            os.makedirs(CUSTOM_DIR, exist_ok=True)
            _move_old_custom_dir()
            os.makedirs(STATES_DIR, exist_ok=True)
        except OSError:
            logger.exception("could not create custom shader folder")
        for tool in ("glslang", "spirv-cross"):
            p = os.path.join(PLUGIN_DIR, "slangfx", "bin", tool)
            try:
                os.chmod(p, 0o755)
            except OSError:
                pass
        await Plugin._load()
        try:
            if _move_states_to_files(Plugin.settings):
                Plugin._save()
        except OSError:
            logger.exception("could not move save states to files")
        if os.path.exists(GUARD_FILE):
            try:
                with open(GUARD_FILE) as f:
                    guard = json.load(f)
            except Exception:
                guard = {}
            if guard.get("boot_id") and guard.get("boot_id") == _boot_id():
                # gamescope went down right after a shader was set, without a reboot
                logger.error("previous shader did not survive; starting with shader disabled")
                crashed_app = guard.get("app_id")
                prof = Plugin.settings.get("profiles", {}).get(crashed_app) if crashed_app else None
                (prof if prof is not None else Plugin.settings)["enabled"] = False
                Plugin._save()
                Plugin.last_error = CRASH_MESSAGE
            else:
                # left over from before a restart of the Deck: that is not a crash
                logger.info("ignoring crash guard from a previous boot")
            _clear_guard()
        # A globally applied shader (also on the Steam UI) starts switched off after a
        # restart, so a too coarse setting can never lock the user out.
        if not Plugin.settings.get("only_in_game", True) and Plugin.settings.get("enabled"):
            Plugin.settings["enabled"] = False
            Plugin._save()
        async with Plugin.lock:
            await Plugin._apply()
        Plugin.tell_task = asyncio.get_running_loop().create_task(Plugin._tell_loop())
        logger.info("DeckGlass ready")

    async def _unload(self):
        shared_remove("deckglass")
        for t in (Plugin.switch_task, Plugin.guard_task, getattr(Plugin, "tell_task", None)):
            if t and not t.done():
                t.cancel()
        _repainter.set(False)
        _xprop_set(None)

    async def _uninstall(self):
        shared_remove("deckglass")
        _xprop_set(None)
        for p in Path(SHADERS_DIR).glob(f"{FX_PREFIX}*.fx"):
            p.unlink(missing_ok=True)
        shutil.rmtree(os.path.join(TEXTURES_DIR, LUT_ROOT), ignore_errors=True)


# diagnostics: every action of the panel, with its arguments (shortened) and duration
def _diag_wrap(name):
    orig = getattr(Plugin, name)

    async def wrapper(self, *args, **kwargs):
        shown = ", ".join([repr(a)[:80] for a in args] + [f"{k}={repr(v)[:80]}" for k, v in kwargs.items()])
        t0 = time.monotonic()
        diag(f"backend: {name}({shown}) start")
        try:
            return await orig(self, *args, **kwargs)
        finally:
            diag(f"backend: {name} done in {(time.monotonic() - t0) * 1000:.0f} ms")
    wrapper.__name__ = name
    setattr(Plugin, name, wrapper)


for _n in ("update_settings", "set_param", "set_params", "reset_params", "load_state", "save_state", "delete_state",
           "set_in_game", "set_profile", "remove_all_profiles", "reapply", "get_library", "get_params"):
    if hasattr(Plugin, _n):
        _diag_wrap(_n)
