#!/usr/bin/env python3
"""One live-view session (gphoto2 --capture-movie=10s): 4 s quiet, 4 s 1 kHz tone, 2 s after.
Splits the MJPEG stream and reports mean brightness of each unit per phase. No shutter, no card write."""
import subprocess, time, statistics, io, warnings
warnings.simplefilter("ignore")
from PIL import Image, ImageStat
ROI = {"s31": (110,112,730,235), "rpl": (85,285,765,390)}
g = subprocess.Popen(["gphoto2","--capture-movie=10s","--stdout"], stdout=open("movie.mjpg","wb"), stderr=subprocess.PIPE)
t0=time.time(); time.sleep(4); a=subprocess.Popen(["afplay","../tone1k.wav"])
try: g.wait(timeout=15)
except subprocess.TimeoutExpired: g.kill(); print("gphoto2 killed after timeout")
a.wait(); dur=time.time()-t0
d=open("movie.mjpg","rb").read(); frames=[]; i=0
while (s:=d.find(b"\xff\xd8",i))>=0 and (e:=d.find(b"\xff\xd9",s))>=0: frames.append(d[s:e+2]); i=e+2
print("frames",len(frames),"bytes",len(d))
n=len(frames); rows=[]
for k,f in enumerate(frames):
    im=Image.open(io.BytesIO(f)).convert("L"); t=10.0*k/max(n,1)
    rows.append((t,{r:ImageStat.Stat(im.crop(b)).mean[0] for r,b in ROI.items()}))
for name,(lo,hi) in {"quiet":(0.3,3.8),"tone":(4.5,7.8),"after":(8.5,10)}.items():
    for r in ROI:
        v=[x[r] for t,x in rows if lo<=t<hi]
        if v: print(f"{name:5} {r}: n={len(v)} mean={statistics.mean(v):.1f} min={min(v):.1f} max={max(v):.1f} sd={statistics.pstdev(v):.1f}")
for idx,tag in ((int(n*0.2),"quiet"),(int(n*0.6),"tone")):
    if n: open(f"frame_{tag}.jpg","wb").write(frames[idx])
