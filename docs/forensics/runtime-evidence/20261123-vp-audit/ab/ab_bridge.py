#!/usr/bin/env python3
"""A/B bench for the Captain's open visual decisions on the S31-Zero (k1_s31_zero_bench_ab image).

RETIRED 2026-11-24: decisions 1 and 2 were adopted (commit e91e44f0) and the A/B image and its switches
were removed; kept as history only. Note: its palette, chroma and contrast commands DO save CONFIG after
5 s (save_config_delayed), despite what the page said.

    /opt/homebrew/bin/python3.14 ab_bridge.py            # then open http://127.0.0.1:8791/

Holds the unit's USB serial port (found by its MAC; refuses any other count than one match) and serves
index.html to this Mac only (127.0.0.1). The page sends typed ':' commands from a fixed allow-list;
nothing that saves, calibrates, erases or resets is accepted. Every A/B switch and test setting lives in
RAM: "Back to my saved look" re-sends the Captain's saved settings (s31-truth/settings.json plus the
saved edge mode) and turns both switches off, and the bridge does the same when it stops.
The K1 control path is USB serial; no Wi-Fi is involved anywhere.
Picks are appended to s31-truth/vp-audit/ab-picks.jsonl.
"""
import collections
import json
import re
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import serial
import serial.tools.list_ports

MAC = "1C:29:04:D0:AF:FA"
HOST, PORT = "127.0.0.1", 8791
HERE = Path(__file__).resolve().parent
LANE = Path("/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth")
PICKS = LANE / "vp-audit" / "ab-picks.jsonl"
SAVED_EDGE_MODE = "tetradic"   # the saved show's edge mode (sha256 c738fbb4 match, RESULT.md)

ALLOWED = {
    "vp_ab_edge", "vp_ab_lower", "secondary_square_iter",
    "edge_mode", "edge_enabled", "edge_strength", "edge_uniform",
    "palette_mode", "palette_index", "secondary_palette_mode", "secondary_palette_index",
    "chroma", "secondary_chroma", "saturation", "secondary_saturation", "mood", "secondary_mood",
    "square_iter", "photons", "secondary_photons", "prism_count", "secondary_prism_count",
    "set_mode", "secondary_mode", "secondary_control", "secondary_enabled",
    "mirror_enabled", "secondary_mirror_enabled", "reverse_order", "secondary_reverse_order",
    "base_coat", "secondary_base_coat", "sensitivity", "auto_color_shift", "bulb_opacity",
    "incandescent_mode", "incandescent_filter", "temporal_dithering", "look",
    "secondary_status", "get_mode", "build", "prsm_exit",
}
CMD_RE = re.compile(r"[a-z0-9_]+(=[a-z0-9_.,\-]+)?")

lines = collections.deque(maxlen=3000)   # (seq, host_time, text)
seq = 0
lock = threading.Lock()
ser = None
stop = threading.Event()


def port_for_mac():
    hits = [p.device for p in serial.tools.list_ports.comports()
            if (p.serial_number or "").upper() == MAC and "/cu." in p.device]
    if len(hits) != 1:
        sys.exit(f"ABORT: expected exactly one serial port with USB serial {MAC}, found {hits}")
    return hits[0]


def reader():
    global seq
    buf = b""
    while not stop.is_set():
        try:
            chunk = ser.read(512)
        except Exception as e:   # port gone
            with lock:
                seq += 1
                lines.append((seq, time.time(), f"#PORT-ERROR {e}"))
            time.sleep(0.5)
            continue
        if not chunk:
            continue
        buf += chunk
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            text = raw.decode("utf-8", "replace").rstrip("\r")
            if not text or text.startswith(("[AP]", "VPS", "[VP")):
                continue          # 1 Hz telemetry: not shown
            with lock:
                seq += 1
                lines.append((seq, time.time(), text))


def send(cmds):
    out = []
    for c in cmds:
        c = c.strip().lstrip(":")
        if not CMD_RE.fullmatch(c) or c.split("=")[0] not in ALLOWED:
            out.append({"cmd": c, "sent": False, "why": "not on the allow-list"})
            continue
        ser.write((":" + c + "\n").encode())
        ser.flush()
        out.append({"cmd": c, "sent": True})
        time.sleep(0.06)
    return out


def saved_look_commands():
    st = json.loads((LANE / "settings.json").read_text())
    cmds = [f"{k}={v}" for k, v in st["commands"]]
    return cmds + [f"edge_mode={SAVED_EDGE_MODE}", "secondary_square_iter=1",
                   "vp_ab_edge=false", "vp_ab_lower=false", "secondary_status"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.reply(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.startswith("/api/log"):
            since = int((re.search(r"since=(\d+)", self.path) or [0, 0])[1])
            with lock:
                rows = [{"n": n, "t": t, "text": x} for n, t, x in lines if n > since]
            return self.reply(200, {"lines": rows[-400:]})
        if self.path == "/api/picks":
            rows = [json.loads(x) for x in PICKS.read_text().splitlines()] if PICKS.exists() else []
            return self.reply(200, {"picks": rows})
        return self.reply(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/send":
            return self.reply(200, {"results": send(body.get("cmds", []))})
        if self.path == "/api/restore":
            return self.reply(200, {"results": send(saved_look_commands())})
        if self.path == "/api/pick":
            row = {"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **{k: body.get(k) for k in
                   ("decision", "setup", "mode", "blind", "mapping", "picked", "picked_means", "note")}}
            with PICKS.open("a") as f:
                f.write(json.dumps(row) + "\n")
            return self.reply(200, {"ok": True, "saved": row})
        return self.reply(404, {"error": "not found"})


def main():
    global ser
    port = port_for_mac()
    ser = serial.Serial(port, 115200, timeout=0.2)
    threading.Thread(target=reader, daemon=True).start()
    time.sleep(0.3)                       # 200 ms of quiet before the exit line
    send(["prsm_exit", "build", "get_mode", "secondary_status", "vp_ab_edge=false", "vp_ab_lower=false"])
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)

    def shutdown(*_):
        send(saved_look_commands())
        time.sleep(0.5)
        stop.set()
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    print(f"A/B bench on {port} (MAC {MAC}); open http://{HOST}:{PORT}/", flush=True)
    httpd.serve_forever()
    ser.close()
    print("stopped; saved look re-sent, port closed", flush=True)


if __name__ == "__main__":
    main()
