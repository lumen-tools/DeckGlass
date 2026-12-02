# Checks the repaint helper of main.py against a minimal fake gamescope (Wayland socket):
# about 3 requests per second while on, none while off, reconnect after a gamescope restart,
# and runtime uniforms still get through. usage: python3 tests/repaint/test_repaint.py <plugin dir>
import os, sys, socket, struct, threading, time, types, tempfile
# fake decky module
d = types.ModuleType("decky")
d.DECKY_USER_HOME = tempfile.gettempdir(); d.DECKY_PLUGIN_DIR = sys.argv[1]
d.DECKY_PLUGIN_SETTINGS_DIR = tempfile.mkdtemp(); d.DECKY_PLUGIN_RUNTIME_DIR = tempfile.mkdtemp(); d.DECKY_PLUGIN_LOG_DIR = tempfile.mkdtemp()
import logging; logging.basicConfig(level=logging.INFO); d.logger = logging.getLogger("t")
sys.modules["decky"] = d
sys.path.insert(0, sys.argv[1])
import main

def msg(obj, op, payload=b""):
    return struct.pack("<II", obj, ((8 + len(payload)) << 16) | op) + payload

class FakeGamescope:
    """Minimal Wayland server: answers get_registry with one global gamescope_reshade, sync with done,
    and counts set_uniform_variable requests."""
    def __init__(self, path):
        self.path = path; self.uniforms = []; self.conns = 0
        self.srv = socket.socket(socket.AF_UNIX); self.srv.bind(path); self.srv.listen(5)
        self.bound = {}; self.clients = []
        threading.Thread(target=self.accept, daemon=True).start()
    def accept(self):
        while True:
            try: c, _ = self.srv.accept()
            except OSError: return
            self.conns += 1
            self.clients.append(c)
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()
    def serve(self, c):
        buf = b""; registry = None; reshade = None
        while True:
            try: chunk = c.recv(65536)
            except OSError: return
            if not chunk: return
            buf += chunk
            while len(buf) >= 8:
                obj, w = struct.unpack_from("<II", buf); size = w >> 16; op = w & 0xffff
                if len(buf) < size: break
                p = buf[8:size]; buf = buf[size:]
                if obj == 1 and op == 1:
                    registry = struct.unpack_from("<I", p)[0]
                    s = b"gamescope_reshade\0"; s += b"\0" * (-len(s) % 4)
                    c.sendall(msg(registry, 0, struct.pack("<I", 7) + struct.pack("<I", 18) + s + struct.pack("<I", 1)))
                elif obj == 1 and op == 0: cb = struct.unpack_from("<I", p)[0]; c.sendall(msg(cb, 0, struct.pack("<I", 0)))
                elif obj == registry and op == 0: reshade = struct.unpack_from("<I", p, len(p) - 4)[0]
                elif obj == reshade and op == 3:
                    n = struct.unpack_from("<I", p)[0]; name = p[4:4 + n - 1].decode()
                    self.uniforms.append((time.monotonic(), name))
    def close(self):
        for c in self.clients:
            try: c.shutdown(socket.SHUT_RDWR); c.close()
            except OSError: pass
        self.srv.close(); os.unlink(self.path)

sockpath = os.path.join(tempfile.mkdtemp(), "gamescope-0")
gs = FakeGamescope(sockpath)
r = main._Repainter(sockets=lambda: [sockpath] if os.path.exists(sockpath) else [])
ok = True
def check(cond, text):
    global ok; print(("PASS " if cond else "FAIL ") + text); ok &= cond

main._gamescope_sockets = lambda: [sockpath]
check(main._reshade_set_uniforms({"a": 1.0}) and gs.uniforms[-1][1] == "deckglass_a", "runtime uniforms reach gamescope")
gs.uniforms.clear(); conns0 = gs.conns
r.set(True); time.sleep(2.1)
n1 = len(gs.uniforms)
check(6 <= n1 <= 8, f"about 3 repaint requests per second ({n1} in 2.1 s)")
check(all(u[1] == "deckglass__repaint" for u in gs.uniforms), "uses the unused uniform deckglass__repaint")
check(gs.conns - conns0 == 1, f"keeps one connection ({gs.conns - conns0})")
r.set(False); time.sleep(0.5); n2 = len(gs.uniforms); time.sleep(1.5)
check(len(gs.uniforms) == n2, "stops when switched off")
# gamescope restart
r.set(True); time.sleep(0.5)
gs.close(); time.sleep(0.5)
gs = FakeGamescope(sockpath)
time.sleep(5.0)
check(len(gs.uniforms) >= 4, f"reconnects after gamescope restarts ({len(gs.uniforms)})")
r.set(False)
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
