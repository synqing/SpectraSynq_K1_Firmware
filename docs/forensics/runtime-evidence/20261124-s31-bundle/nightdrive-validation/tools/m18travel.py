import sys, numpy as np
sys.path.insert(0,'/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/tools')
sys_argv=sys.argv; sys.argv=['x']; import score_vp_unit as s
d=sys_argv[1]; edge=int(sys_argv[2]) if len(sys_argv)>2 else 0
fr,host,marks,cmds,ok,b=s.load(d)
a=np.stack([np.frombuffer(f[edge],np.uint8).reshape(160,3).astype(float) for f in fr]).sum(axis=2)
half=a[:,80:]   # one mirrored half, centre at 80 moving outward
t=host-host[0]
shifts=[]; i=0
for i in range(len(t)):
    j=np.searchsorted(t,t[i]+0.2)
    if j>=len(t): break
    x,y=half[i],half[j]
    if (x>8).sum()<3: continue
    best=min(range(0,25),key=lambda k: np.abs(y[k:]-x[:80-k]).mean() if k<80 else 1e9)
    shifts.append(best)
sh=np.array(shifts)
print(f'{d.split("/")[-1]} edge{edge}: frames={len(fr)} lit_frames_used={len(sh)} median_shift_per_0.2s={np.median(sh) if len(sh) else None} mean_LED_per_s={sh.mean()/0.2 if len(sh) else None:.1f}')
