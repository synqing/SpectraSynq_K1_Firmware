#!/opt/homebrew/bin/python3.14
"""Build the blind pick page: original Bloom against Bloom Hybrid, one pair per track.

    bl2_pick.py RUNDIR OUTDIR        # RUNDIR holds c1-summary.json and the c1-* cell folders

Per track the two camera clips are cut to the same 60 s of music (video time 0 = the moment playback started,
corrected for the camera's 0.116 s delay), cropped to the S31 (upper) plate, and brightened by ONE gain per pair,
so inside a pair only the mode differs. The track's own audio is put on both clips. Which clip is A and which is B
is drawn at random per track and kept in OUTDIR/blind_key.json; the page reveals it only on request.
"""
import json
import os
import random
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bl_parse as P

FF = "/opt/homebrew/bin/ffmpeg"
CAM_DELAY = 0.116
CROP = (220, 20, 700, 230)        # x, y, w, h in the recorder's cropped frame: the upper (S31) plate with a margin
NAMES = {"dense": "Dense dance track", "mid": "Melodic techno", "sparse": "Drum loop"}
QUESTION = "Same music, same settings. Which one hits when the music hits, breathes, and is easier to follow?"


def clip_times(cell):
    t = np.loadtxt(os.path.join(cell, "movie.mjpg.times.csv"), delimiter=",", skiprows=1)[:, 1]
    t0 = json.load(open(os.path.join(cell, "session.json")))["start_epoch"]
    play = P.marks(cell)["PLAY"][0][0]
    fps = (len(t) - 1) / (t[-1] - t[0])
    lj = os.path.join(cell, "lead.json")          # a lead-in played before the scored minute (same file)
    lead = json.load(open(lj))["lead_s"] if os.path.exists(lj) else 0.0
    return fps, (t0 + play + lead + CAM_DELAY) - t[0], lead          # frames a second; seconds into the clip where the music starts


def p997(cell, fps, off, lead=0.0):
    x, y, w, h = CROP
    raw = subprocess.run([FF, "-v", "error", "-framerate", f"{fps:.4f}", "-f", "mjpeg", "-i", os.path.join(cell, "movie.mjpg"),
                          "-ss", f"{off + 2:.3f}", "-t", "56", "-vf", f"crop={w}:{h}:{x}:{y},scale=70:23,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return float(np.percentile(np.frombuffer(raw, np.uint8), 99.7))


def make(cell, fps, off, lead, gain, wav, out):
    x, y, w, h = CROP
    vf = f"crop={w}:{h}:{x}:{y},lutrgb=r='clip(val*{gain:.3f},0,255)':g='clip(val*{gain:.3f},0,255)':b='clip(val*{gain:.3f},0,255)',scale=1050:-2"
    r = subprocess.run([FF, "-v", "error", "-y", "-framerate", f"{fps:.4f}", "-f", "mjpeg", "-ss", f"{off:.3f}", "-t", "60",
                        "-i", os.path.join(cell, "movie.mjpg"), "-ss", f"{lead:.3f}", "-t", "60", "-i", wav, "-vf", vf, "-r", "30",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", "-c:a", "aac", "-b:a", "128k",
                        "-shortest", "-movflags", "+faststart", out], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffmpeg failed for {cell}: {r.stderr[-400:]}")


def main():
    run, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    summ = json.load(open(os.path.join(run, "c1-summary.json")))
    rng = random.SystemRandom()
    key, rows = {}, []
    for tag in ("dense", "mid", "sparse"):
        cells = {nm: os.path.join(run, summ[f"{tag}-{nm}"]) for nm in ("bloom", "hybrid")}
        info = {nm: clip_times(c) for nm, c in cells.items()}
        wavs = {nm: json.load(open(os.path.join(cells[nm], "cell.json")))["play"] for nm in cells}
        peak = max(p997(cells[nm], *info[nm]) for nm in cells)
        gain = max(1.0, min(10.0, 215.0 / max(peak, 1.0)))      # one gain for both clips of the pair
        order = ["bloom", "hybrid"]
        rng.shuffle(order)
        key[tag] = {"A": order[0], "B": order[1], "gain": round(gain, 3),
                    "cells": {nm: os.path.basename(c) for nm, c in cells.items()},
                    "fps": {nm: round(info[nm][0], 3) for nm in info}, "music_start_s": {nm: round(info[nm][1], 3) for nm in info},
                    "lead_s": {nm: info[nm][2] for nm in info}}
        for lab, nm in zip("AB", order):
            make(cells[nm], *info[nm], gain, wavs[nm], os.path.join(out, f"{tag}-{lab}.mp4"))
        rows.append(tag)
    json.dump(key, open(os.path.join(out, "blind_key.json"), "w"), indent=1)

    sec = []
    for tag in rows:
        tiles = "".join(
            f'<div class="t"><div class="lab">{lab}</div><video id="{tag}-{lab}" src="{tag}-{lab}.mp4" preload="auto" playsinline'
            f'{" muted" if lab == "B" else ""}></video></div>' for lab in "AB")
        note = summ.get("_notes", {}).get(tag)
        warn = f'<p class="warn">CAUTION: {note}</p>' if note else ""
        sec.append(
            f'<section data-job="{tag}"><h2>{NAMES[tag]}</h2><p class="q">{QUESTION}</p>{warn}'
            f'<div class="ctl"><button data-play="{tag}">Play both from the start</button><button data-stop="{tag}">Stop</button>'
            f'<span class="sub">One minute. Sound comes from clip A only (it is the same track on both).</span></div>'
            f'<div class="pair">{tiles}</div>'
            f'<div class="pick"><button data-v="A">A is better</button><button data-v="B">B is better</button>'
            f'<button data-v="same">No real difference</button>'
            f'<label><input type="checkbox"> Neither is good enough</label></div></section>')
    html = """<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>Bloom or Bloom Hybrid: pick the better one</title><style>
body{margin:0;background:#0e1013;color:#e8eaed;font:15px/1.45 -apple-system,BlinkMacSystemFont,"Helvetica Neue",Arial,sans-serif}header,section,footer{padding:18px 34px;max-width:2200px;margin:0 auto}
.warn{color:#17120a;background:#e8b34b;border-radius:8px;padding:8px 12px;margin:0 0 10px;font-weight:600}h1{margin:0 0 6px;font-size:27px}h2{font-size:20px;margin:0 0 4px;padding-left:12px;border-left:5px solid #e8b34b}.q,.sub{color:#9aa3ad;margin:0 0 10px}
.pair{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}.t{background:#171a1f;border:1px solid #262b33;border-radius:12px;padding:10px}.t video{width:100%;border-radius:8px;display:block;background:#000}
.lab{font-size:22px;font-weight:700;margin:0 0 8px 4px}.pick,.ctl{display:flex;gap:10px;align-items:center;margin:10px 0;flex-wrap:wrap}
button{background:#22262d;color:#e8eaed;border:1px solid #3a404a;border-radius:8px;padding:9px 16px;font-size:15px;cursor:pointer}button.on{background:#e8b34b;color:#17120a;border-color:#e8b34b;font-weight:700}
label{color:#c9ced6;margin-left:14px}#out,#key{font:15px ui-monospace,Menlo,monospace;background:#171a1f;border:1px solid #262b33;border-radius:8px;padding:12px;user-select:all}
</style></head><body><header><h1>Bloom or Bloom Hybrid: pick the better one</h1>
<p class="sub">Three tracks. In each row the K1 plate was filmed twice on the same minute of music: once in original Bloom, once in Bloom Hybrid.
Everything else is the same: volume 25, brightness setting 22.5, palettes, camera position (one row carries a caution). Which clip is A and which is B was drawn at random for each row and is hidden.
Both clips of a row were brightened by the same amount so the plate is easy to see. The camera sets its own exposure; it could not be locked.
Bright spots at the ends of the plate are light spill from the old body, not a fault.</p></header>
""" + "".join(sec) + """
<section data-job="final"><h2>The one decision</h2><p class="q">Answer after the three rows. Press "Show which was which" first if you want to know.</p>
<div class="ctl"><button id="reveal">Show which was which</button><span id="key">hidden</span></div>
<div class="pick"><button data-v="replace">Hybrid replaces Bloom</button><button data-v="beside">Hybrid sits beside Bloom as its own mode</button>
<button data-v="bloom-only">Keep Bloom only</button><label style="display:none"><input type="checkbox"></label></div></section>
<footer><p class="sub">Your picks (saved on this Mac as you click; tell the agent "picks are in", or copy this line):</p><div id="out">nothing picked yet</div></footer>
<script>const KEY=""" + json.dumps({t: {"A": key[t]["A"], "B": key[t]["B"]} for t in key}) + """;
const S=JSON.parse(localStorage.getItem('k1_bloom_pick')||'{}');
function draw(){document.querySelectorAll('section[data-job]').forEach(s=>{const j=s.dataset.job;s.querySelectorAll('button[data-v]').forEach(b=>b.classList.toggle('on',!!(S[j]&&S[j].v===b.dataset.v)));const c=s.querySelector('input');if(c)c.checked=!!(S[j]&&S[j].weak);});
document.getElementById('out').textContent=Object.keys(S).sort().map(j=>j+':'+(S[j].v||'?')+(S[j].weak?'+neither-good-enough':'')).join('   ')||'nothing picked yet';}
function keep(){localStorage.setItem('k1_bloom_pick',JSON.stringify(S));draw()}
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
if(b.dataset.v){const j=b.closest('section').dataset.job;S[j]=Object.assign(S[j]||{},{v:b.dataset.v});keep();return}
if(b.dataset.play||b.dataset.stop){document.querySelectorAll('video').forEach(v=>v.pause());if(b.dataset.play){const j=b.dataset.play;['A','B'].forEach(l=>{const v=document.getElementById(j+'-'+l);v.currentTime=0;v.play()})}return}
if(b.id==='reveal'){document.getElementById('key').textContent=Object.keys(KEY).map(t=>t+': A='+KEY[t].A+', B='+KEY[t].B).join('   ');S.revealed={v:'yes'};keep()}});
document.addEventListener('change',e=>{if(e.target.matches('input[type=checkbox]')){const j=e.target.closest('section').dataset.job;S[j]=Object.assign(S[j]||{},{weak:e.target.checked});keep()}});draw();</script></body></html>"""
    open(os.path.join(out, "pick.html"), "w").write(html)
    print(os.path.join(out, "pick.html"))


if __name__ == "__main__":
    main()
