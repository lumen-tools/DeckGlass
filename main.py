import asyncio
import copy
import hashlib
import json
import os
import re
import shutil
import signal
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
# Decky LS, Decky Glass) tell each other what they do in which game, so that nothing runs twice.
# Every plugin writes ~/.local/share/lumen-tools/deck/<plugin>.json and reads the files of the others:
#   {"plugin": "ls-deck", "name": "Decky LS", "time": <seconds since 1970>,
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
STEAM_UI_APPID = 769  # gamescope's app id for Steam's own interface
CRASH_MESSAGE = ("gamescope crashed with this shader, so it was turned off. "
                 "Please pick another preset or report the logs.")

# Shader libraries: bundled ones plus a user folder for own presets.
# Layout mirrors RetroArch, so Retro Crisis' "../../../shaders_slang/..." paths resolve.
BUNDLED_SLANG = os.path.join(PLUGIN_DIR, "shaders", "shaders_slang")
# Own presets: copy them (with their folders) here. References to RetroArch's shader
# folder ("shaders_slang/...") are found in the bundled libretro shaders.
CUSTOM_NAME = "Custom_Shaders"
# The folder in the home directory keeps its name "DeckGlass" after the rename to Decky Glass (1.6.0):
# custom shaders and save states stay where they are.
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


def _xprop_set(value):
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


# ---------------------------------------------------------------------- Steam interface freeze
# Steam's interface sometimes hangs for a minute or longer when the Quick Access menu opens (focus code
# in a loop, steamwebhelper on several CPU cores); Steam ends it itself only after a long wait by
# killing its browser ("killing unresponsive browser"), the game keeps running. DeckGlass' backend is a
# process of its own and keeps running meanwhile: when the frontend (it runs inside Steam's interface)
# has been silent for FREEZE_PROBE_AFTER_S, it asks Steam's interface directly over Steam's debugger
# connection (the one Decky depends on); no answer within FREEZE_PROBE_TIMEOUT_S: first it reloads only
# the hung SharedJSContext (Page.reload; the rest of Steam's browser stays, so the game may stay in
# front); if Steam still does not answer, it ends the browser, so Steam rebuilds its interface right
# away. No CPU rule: it works the same on every device. (Stopping the stuck script with
# Runtime.terminateExecution was tried in an earlier 1.4.9 and did not end the freeze.)
FREEZE_PROBE_AFTER_S = 3.0  # frontend heartbeat missing this long: ask Steam's interface directly
FREEZE_PROBE_TIMEOUT_S = 3.0  # Steam's interface does not answer this long: it is hung
FREEZE_AFTER_RELOAD_S = 3.0   # after reloading Steam's SharedJSContext: wait this long, then ask again;
                              # still no answer within FREEZE_PROBE_TIMEOUT_S: restart Steam's interface
WEBHELPER = "steamwebhelper"


def _webhelper_ticks():
    """CPU time (clock ticks) of every steamwebhelper process: {pid: ticks}."""
    out = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return out
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/comm") as f:
                if f.read().strip() != WEBHELPER:
                    continue
            with open(f"/proc/{name}/stat") as f:
                fields = f.read().rsplit(")", 1)[1].split()
            if fields[0] in ("Z", "X"):
                continue  # already ended, only not yet collected
            out[int(name)] = int(fields[11]) + int(fields[12])  # utime + stime
        except (OSError, IndexError, ValueError):
            continue
    return out


CEF_PORT = 8080  # Steam's local debugger connection (Decky uses it too)


def _cef_shared_context():
    """WebSocket address of Steam's SharedJSContext (where Steam's interface and Decky run), or None."""
    import http.client
    try:
        conn = http.client.HTTPConnection("127.0.0.1", CEF_PORT, timeout=2.0)
        conn.request("GET", "/json")
        data = _json.loads(conn.getresponse().read())
        conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None
    for t in data if isinstance(data, list) else []:
        if t.get("title") == "SharedJSContext" and t.get("webSocketDebuggerUrl"):
            return t["webSocketDebuggerUrl"]
    return None


def _ws_recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf


def _cef_call(method, params, timeout):
    """Sends one debugger command to Steam's SharedJSContext. True: it answered. False: no answer within
    timeout. None: the debugger connection is not available."""
    from urllib.parse import urlparse
    import base64
    url = _cef_shared_context()
    if not url:
        return None
    u = urlparse(url)
    port = u.port or CEF_PORT
    try:
        sock = socket.create_connection((u.hostname or "127.0.0.1", port), timeout=2.0)
    except OSError:
        return None
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET {u.path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(1024)
            if not chunk:
                return None
            head += chunk
            if len(head) > 16384:
                return None
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            return None
        rest = head.split(b"\r\n\r\n", 1)[1]
        msg = _json.dumps({"id": 1, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        frame = bytearray([0x81])
        n = len(msg)
        if n < 126:
            frame.append(0x80 | n)
        else:
            frame.append(0x80 | 126)
            frame += struct.pack(">H", n)
        frame += mask + bytes(b ^ mask[i % 4] for i, b in enumerate(msg))
        sock.sendall(bytes(frame))
    except OSError:
        return None  # the connection itself failed: not a sign of a hung interface
    deadline = time.monotonic() + timeout
    pending = rest
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            sock.settimeout(left)

            def take(k):
                nonlocal pending
                if len(pending) >= k:
                    out, pending = pending[:k], pending[k:]
                    return out
                out = pending + _ws_recv_exact(sock, k - len(pending))
                pending = b""
                return out

            b0, b1 = take(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", take(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", take(8))[0]
            if b1 & 0x80:
                take(4)  # servers do not mask, but be safe
            payload = take(n)
            if b0 & 0x0F == 0x8:
                return None  # closed by Steam
            if b0 & 0x0F != 0x1:
                continue
            try:
                if _json.loads(payload).get("id") == 1:
                    return True
            except ValueError:
                continue
    except socket.timeout:
        return False
    except (OSError, ConnectionError, ValueError):
        return None
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _cef_probe(timeout):
    """Asks Steam's interface to evaluate 1+1 (needs its JavaScript to run). True: it answered.
    False: no answer within timeout (hung). None: the debugger connection is not available."""
    return _cef_call("Runtime.evaluate", {"expression": "1+1", "returnByValue": True}, timeout)


def _cef_reload_context():
    """Reloads only Steam's SharedJSContext (where Steam's logic and Decky run). The browser itself
    carries out the reload, not the hung page, and the rest of Steam's browser keeps running."""
    return _cef_call("Page.reload", {"ignoreCache": False}, 2.0)


class _FreezeWatch:
    def __init__(self):
        self.last_beat = None    # monotonic time of the last frontend heartbeat
        self.armed = False       # a heartbeat came since start / since the last restart
        self.last_action = -1e9
        self.prev = None         # (monotonic, boottime)
        self.reported = False
        self.alive_checked = 0.0  # monotonic time Steam last answered a probe during this silence
        self.restarted = False    # set on a restart, reported to the next frontend (it returns to the game)
        self.no_debugger_logged = False
        self.reloaded_at = None   # monotonic time the SharedJSContext was reloaded during this silence

    def beat(self):
        now = time.monotonic()
        if now - self.last_action < 3.0:
            return  # a late heartbeat of the frontend that was just ended: not the rebuilt interface
        if not self.armed:
            logger.info("freeze watch: frontend heartbeat " + ("back" if self.last_beat else "received")
                        + f", watching (asks Steam's interface directly after {FREEZE_PROBE_AFTER_S:.0f} s of silence)")
        if self.reported and self.last_beat is not None:
            logger.info(f"freeze watch: frontend answered again after {now - self.last_beat:.1f} s")
        self.reported = False
        self.alive_checked = 0.0
        if self.reloaded_at is not None:
            logger.info("freeze watch: Steam's interface runs again after reloading it, no full restart")
            self.reloaded_at = None
        self.last_beat = now
        self.armed = True

    def tick(self):
        """Called once a second (in a thread). Returns the pids to kill, or None."""
        mono, boot = time.monotonic(), time.clock_gettime(time.CLOCK_BOOTTIME)
        prev, self.prev = self.prev, (mono, boot)
        if prev is None:
            return None
        if (boot - prev[1]) - (mono - prev[0]) > 2.0:
            # the device was asleep: the silence is not a freeze
            logger.info("freeze watch: resumed from sleep")
            if self.last_beat is not None:
                self.last_beat = mono
            return None
        if not self.armed or self.last_beat is None:
            return None
        silent = mono - self.last_beat
        if silent < FREEZE_PROBE_AFTER_S:
            return None
        if not self.reported:
            self.reported = True
            logger.info(f"freeze watch: frontend silent for {silent:.1f} s, asking Steam's interface")
        if mono - self.alive_checked < 5.0:
            return None  # Steam answered a moment ago: ask again in a few seconds, not every second
        if self.reloaded_at is not None and mono - self.reloaded_at < FREEZE_AFTER_RELOAD_S:
            return None  # give Steam's interface a moment to load again
        answer = _cef_probe(FREEZE_PROBE_TIMEOUT_S)
        if answer is True:
            if self.reloaded_at is not None:
                logger.info("freeze watch: Steam's interface answers again after reloading it, no full restart")
            elif not self.alive_checked:
                logger.info("freeze watch: Steam's interface answers, only Decky Glass' frontend is silent: no restart")
            self.alive_checked = time.monotonic()
            return None
        if answer is None:
            # Steam's debugger connection (Decky depends on it) is not reachable: no restart without proof
            if not self.no_debugger_logged:
                self.no_debugger_logged = True
                logger.warning("freeze watch: Steam's debugger connection is not reachable, cannot check: no restart")
            return None
        self.no_debugger_logged = False
        if self.reloaded_at is None:
            # first step: reload only the hung SharedJSContext, keep the rest of Steam's browser
            answer = _cef_reload_context()
            self.reloaded_at = time.monotonic()
            self.restarted = True  # the new frontend returns to the game if Steam's interface came to the front
            logger.warning(f"freeze watch: Steam's interface does not answer (frontend silent {silent:.1f} s): "
                           f"reloading it ({'started' if answer else 'no confirmation'})")
            return None
        why = (f"no answer for {FREEZE_PROBE_TIMEOUT_S:.0f} s even after reloading it "
               f"(frontend silent {silent:.1f} s)")
        # no fixed cooldown (freezes can come right after each other): a restart is only possible again
        # after the rebuilt interface has sent a heartbeat (armed), which proves it is alive; that alone
        # rules out a restart loop
        ticks = _webhelper_ticks()
        if not ticks:
            return None
        self.last_action = time.monotonic()
        self.armed = False  # again only after the rebuilt interface sends a heartbeat
        self.restarted = True
        self.reloaded_at = None
        logger.warning(f"freeze watch: Steam's interface is hung, {why}: restarting it ({len(ticks)} processes)")
        return list(ticks)


_freeze = _FreezeWatch()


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
    paused = False       # Steam's interface on screen: no shader in gamescope meanwhile
    pause_reasons = set()  # "menu" (Quick Access / Steam menu / own dialogs), "steam" (Steam UI in front of the game)
    loop = None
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
        if name is not None and Plugin.paused:
            # paused: the effect stays converted (Plugin.built), gamescope gets it back on resume
            if Plugin.current_fx is None and not restarted:
                Plugin._cancel_switch()
                return
            name = None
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
                if Plugin.pending_fx and not Plugin.paused:
                    Plugin._do_switch(_gamescope_pids())
                    await asyncio.to_thread(Plugin._cleanup, Plugin._keep())
        except asyncio.CancelledError:
            pass

    @staticmethod
    def _do_switch(pids):
        name = Plugin.pending_fx
        Plugin.pending_fx = None
        _write_guard(name, pids, Plugin.app_id if Plugin._active() is not Plugin.settings else None)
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
        """Decky Glass' part of the shared status: the shader on screen now (it costs GPU time, so the
        frame generation plugins can name it)."""
        s = Plugin._active()
        on = bool(s.get("enabled") and s.get("preset") and (Plugin.in_game or not Plugin.settings.get("only_in_game", True)))
        shader = s["preset"].rsplit("/", 1)[-1].rsplit(".", 1)[0] if on else ""
        games = {Plugin.app_id: {"shader": shader}} if Plugin.app_id and shader else {}
        try:
            shared_write("deckglass", "Decky Glass", games, shader=shader)
        except OSError:
            logger.exception("shared status")

    @staticmethod
    async def _freeze_loop():
        while True:
            await asyncio.sleep(1)
            try:
                pids = await asyncio.to_thread(_freeze.tick)
            except Exception:
                logger.exception("freeze watch")
                continue
            if pids:
                for pid in pids:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
                await asyncio.sleep(3)
                left = await asyncio.to_thread(_webhelper_ticks)
                logger.info(f"freeze watch: steamwebhelper processes now: {len(left)} "
                            f"({'restarted by Steam' if left and not set(left) & set(pids) else 'none yet' if not left else 'old ones still there'})")

    async def heartbeat(self):
        """The frontend reports once a second that Steam's interface is responsive. restarted: the
        freeze watch has just restarted Steam's interface (the frontend then returns to the game)."""
        _freeze.beat()
        if not _freeze.armed:
            return {"restarted": False}
        restarted, _freeze.restarted = _freeze.restarted, False
        if restarted and Plugin.focused_app not in (None, 0, STEAM_UI_APPID):
            logger.info("freeze watch: the game is still in front, no need to return to it")
            restarted = False
        return {"restarted": restarted}

    async def freeze_note(self, text):
        logger.info(f"freeze watch: {text}")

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
            name, plist = await asyncio.to_thread(Plugin._build, key, runtime)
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
        _repainter.set(not Plugin.paused and bool(Plugin.runtime_ok and Plugin.runtime_ok[1])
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
                Plugin.paused = Plugin._want_pause()
                if Plugin.paused:
                    Plugin._pause_now()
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
            Plugin.game_seen_in_front = bool(running) and Plugin.focused_app not in (None, 0, STEAM_UI_APPID)
            if not running:
                Plugin.pause_reasons.discard("steam")
                Plugin.paused = Plugin._want_pause()
            return await Plugin._apply()

    # ------------------------------------------------------------------ pause while Steam's UI is on screen
    @staticmethod
    def _pause_now():
        """Takes the shader off gamescope at once. Runs without the lock (nothing here awaits), so a
        conversion that is still running cannot delay it; that conversion sees Plugin.paused later."""
        Plugin._cancel_switch()
        _repainter.set(False)
        if Plugin.guard_task and not Plugin.guard_task.done():
            Plugin.guard_task.cancel()
        _clear_guard()
        if Plugin.current_fx is not None:
            _xprop_set(None)
            Plugin.current_fx = None
            return True
        return False

    @staticmethod
    def _want_pause():
        """Pause only with the global switch off: with it on, the shader is meant to stay on Steam's
        interface too."""
        return bool(Plugin.pause_reasons) and Plugin.settings.get("only_in_game", True)

    @staticmethod
    async def _set_pause_reason(reason, on):
        was = Plugin.paused
        if on:
            Plugin.pause_reasons.add(reason)
        else:
            Plugin.pause_reasons.discard(reason)
        Plugin.paused = Plugin._want_pause()
        if Plugin.paused == was:
            return {"ok": True, "params": []}
        logger.info(f"shader {'paused' if Plugin.paused else 'resumed'} ({reason} {'on' if on else 'off'})")
        if Plugin.paused:
            # removed: a shader was on screen until now (the frontend then waits for gamescope's next
            # frames before it lets Steam open the menu)
            return {"ok": True, "params": [], "removed": Plugin._pause_now()}
        async with Plugin.lock:
            if Plugin.paused:  # paused again while waiting for the lock
                return {"ok": True, "params": []}
            return await Plugin._apply()

    async def set_paused(self, paused, held=False):
        """The frontend pauses the shader while the Quick Access menu, the Steam menu or one of
        Decky Glass' dialogs is open. held: Steam's menu waits to open until this returns."""
        if held:
            logger.info("menu held back until the shader is off")
        return await Plugin._set_pause_reason("menu", bool(paused))

    @staticmethod
    def _focus_watch():
        """Follows gamescope's GAMESCOPE_FOCUSED_APP (xprop -spy: no polling). 769 is Steam's own
        interface; when it is in front of a running game (library, store, game overview …) the shader
        pauses. Counted only after the game itself was seen in front once, so a gamescope that does
        not report this cannot keep the shader paused for good."""
        env = dict(os.environ)
        env["DISPLAY"] = ":0"
        env["LD_LIBRARY_PATH"] = ""
        pat = re.compile(r"GAMESCOPE_FOCUSED_APP\(CARDINAL\)\s*=\s*(\d+)")
        while not Plugin.focus_stop:
            try:
                proc = subprocess.Popen(["xprop", "-root", "-spy", "GAMESCOPE_FOCUSED_APP"], env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except OSError as e:
                logger.warning(f"focus watch: {e}")
                time.sleep(30)
                continue
            Plugin.focus_proc = proc
            for line in proc.stdout:
                m = pat.search(line)
                if m and Plugin.loop:
                    asyncio.run_coroutine_threadsafe(Plugin._focus_changed(int(m.group(1))), Plugin.loop)
            proc.wait()
            if not Plugin.focus_stop:
                time.sleep(5)  # gamescope restarted or xprop could not connect: try again

    focus_stop = False
    focus_proc = None
    focused_app = None
    game_seen_in_front = False

    @staticmethod
    async def _focus_changed(appid):
        Plugin.focused_app = appid
        if not Plugin.in_game:
            return
        if appid not in (0, STEAM_UI_APPID):
            Plugin.game_seen_in_front = True
        await Plugin._set_pause_reason("steam", appid == STEAM_UI_APPID and Plugin.game_seen_in_front)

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

    # ------------------------------------------------------------------ lifecycle
    async def _main(self):
        Plugin.lock = asyncio.Lock()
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
        Plugin.freeze_task = asyncio.get_running_loop().create_task(Plugin._freeze_loop())
        Plugin.loop = asyncio.get_running_loop()
        Plugin.focus_stop = False
        threading.Thread(target=Plugin._focus_watch, name="deckglass-focus", daemon=True).start()
        logger.info("Decky Glass ready")

    async def _unload(self):
        shared_remove("deckglass")
        Plugin.focus_stop = True
        if Plugin.focus_proc and Plugin.focus_proc.poll() is None:
            Plugin.focus_proc.kill()
        for t in (Plugin.switch_task, Plugin.guard_task, getattr(Plugin, "tell_task", None),
                  getattr(Plugin, "freeze_task", None)):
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
