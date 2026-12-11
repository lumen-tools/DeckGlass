"""Tests the diagnostics of the test build without a Deck: heartbeat stop and Steam's kill message
lead to a report. usage: python3 tests/diag/test_diag.py"""
import asyncio, importlib.util, os, sys, tempfile, time, types

home = tempfile.mkdtemp()
fake = types.ModuleType("decky")
fake.DECKY_USER_HOME = home
fake.DECKY_PLUGIN_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
fake.DECKY_PLUGIN_SETTINGS_DIR = os.path.join(home, "settings")
fake.DECKY_PLUGIN_RUNTIME_DIR = os.path.join(home, "runtime")
fake.logger = types.SimpleNamespace(info=print, error=print, warning=print, exception=print)
sys.modules["decky"] = fake
sys.path.insert(0, fake.DECKY_PLUGIN_DIR)
spec = importlib.util.spec_from_file_location("main", os.path.join(fake.DECKY_PLUGIN_DIR, "main.py"))
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)

ok = True
def check(c, t):
    global ok
    print(("PASS " if c else "FAIL ") + t); ok = ok and bool(c)

logs = os.path.join(home, ".local/share/Steam/logs"); os.makedirs(logs)
wh = os.path.join(logs, "webhelper.txt")
open(wh, "w").write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] start\n")
p = main.Plugin()
main._sampler.start()
asyncio.run(p.diag_event("panel opened"))
for i in range(3):
    asyncio.run(p.diag_beat(i, 0)); time.sleep(0.5)
time.sleep(6.5)                      # heartbeat stops
with open(wh, "a") as f:
    f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] ../webhelper/clienthandler.cpp (6383) : Assertion Failed: killing unresponsive browser for URL x\n")
time.sleep(1.5)
asyncio.run(p.diag_beat(9, 0))       # interface back
time.sleep(2.5)
log = open(main.DIAG_LOG).read()
check("sample: gpu=" in log and "top:" in log, "a sample every second")
check("FREEZE? the panel's heartbeat stopped" in log, "heartbeat stop noticed")
check("FREEZE: Steam killed its interface" in log, "Steam's kill noticed")
check("frontend: panel opened" in log, "panel actions logged")
reps = [f for f in os.listdir(main.DIAG_DIR) if f.startswith("report-")]
check(len(reps) == 1, f"one automatic report: {reps}")
if reps:
    r = open(os.path.join(main.DIAG_DIR, reps[0])).read()
    check("===== DeckGlass diagnose.log" in r and "killing unresponsive" in r and "===== user journal" in r, "report has all parts")
path = asyncio.run(p.diag_report())
check(os.path.isfile(path), "report by hand")
print("ALL OK" if ok else "SOME FAILED"); sys.exit(0 if ok else 1)
