#!/usr/bin/env python3
"""FW lead, 16 Nov 2026: independent reader of the Gx2 board's pad nets.

Written from scratch (does not reuse lane/k1-s31-port's epru_pad_nets.py) so the
two readers can be compared. Reads an extracted EasyEDA Pro .epru (line records
`header||body|`), keeps the highest-ticket PAD_NET record per pad, maps component
ids to designators, then prints (1) every J_S31 socket pad and its net and
(2) every pad on the nets the FE firmware needs from the S31.

Usage: unzip -p K1-FE-S31-Gx2_black-gold-v6.epro2 K1-FE-S31-Gx2.epru > x.epru
       python3 -I gx2_socket_nets.py x.epru
"""
import collections
import json
import re
import sys

SOCKET = "J_S31"
WANT = re.compile(r"PCM_|I2C|SDA|SCL|CC1|CC2|HEARTBEAT|SW_USER|ADC_DOUT|PD_|STUSB|ALERT", re.I)


def split(line):
    s = line.decode(errors="replace").rstrip("\n").rstrip("|")
    if "||" not in s:
        return None
    h, b = s.split("||", 1)
    try:
        return json.loads(h), json.loads(b)
    except ValueError:
        return None


def main(path):
    best, desig = {}, {}
    with open(path, "rb") as f:
        for line in f:
            if line.startswith(b'{"type":"PAD_NET"'):
                r = split(line)
                if not r:
                    continue
                h, b = r
                k = tuple(json.loads(h["id"]))
                if k not in best or h["ticket"] > best[k][0]:
                    best[k] = (h["ticket"], b.get("padNet") or "")
            elif line.startswith(b'{"type":"ATTR"') and b'"Designator"' in line:
                r = split(line)
                if r and r[1].get("key") == "Designator":
                    desig[r[1].get("parentId")] = r[1]["value"]

    sock_ids = [cid for cid, d in desig.items() if d == SOCKET]
    print(f"# {SOCKET} component ids: {sock_ids}")
    rows = [(k[2], n) for k, (_, n) in best.items() if k[1] in sock_ids]
    rows.sort(key=lambda r: (len(r[0]), r[0]))
    free = []
    for pad, net in rows:
        print(f"{SOCKET}.{pad or '?'}\t{net or '(no net)'}")
        if pad and pad != "0" and not net:
            free.append(pad)
    print(f"# {SOCKET} numbered pads with no net: {len(free)} -> {', '.join(free)}")

    nets = collections.defaultdict(list)
    for k, (_, n) in best.items():
        if WANT.search(n):
            nets[n].append(f"{desig.get(k[1], k[1])}.{k[2]}")
    print("# nets the FE firmware needs, and every pad on them")
    for n in sorted(nets):
        on_socket = any(p.startswith(SOCKET + ".") for p in nets[n])
        print(f"{n}\t{'ON SOCKET' if on_socket else 'NOT ON SOCKET'}\t{sorted(nets[n])}")
    for n in ("HEARTBEAT", "PD_INT", "STUSB"):
        if not any(n in x for x in nets):
            print(f"# no net containing {n!r} on the board")


if __name__ == "__main__":
    main(sys.argv[1])
