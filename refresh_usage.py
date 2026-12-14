"""Refresh the public meter snapshot from local counters before publishing factory.html."""
import json
import re
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / "Toons ammar"))
from toon import quota

page = root / "factory.html"
html = page.read_text(encoding="utf8")
pattern = r"const usageSnapshot = (\[.*\]);"
rows = json.loads(re.search(pattern, html)[1])
codex = quota.codex()
claude = quota.claude()
if claude and claude["resets"] and claude["used"] > 0:
    label = {"five_hour": "5 hours", "seven_day": "Weekly"}.get(claude["type"], "Reported limit")
    rows[0] = ["claude", label, round(100 * claude["used"], 1), int(claude["resets"]), int(time.time())]
if codex:
    for index, key in enumerate(("5h", "week"), 1):
        pct, reset = codex[key]
        if reset > time.time():
            rows[index][2:] = [pct, int(reset), int(codex["seen"])]
page.write_bytes(re.sub(pattern, "const usageSnapshot = " + json.dumps(rows) + ";", html).encode())
