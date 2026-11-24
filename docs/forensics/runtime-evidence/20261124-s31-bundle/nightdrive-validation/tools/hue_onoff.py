import sys, numpy as np, json
sys.path.insert(0,'/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/tools')
d=sys.argv[1]; sys.argv=['x']; import score_vp_unit as s
from PIL import Image, ImageDraw
fr,host,marks,cmds,ok,b=s.load(d)
t=host; m={n:ts for ts,n in marks}
segs=[('ON1',m['ON1']+0.5,m['OFF']),('OFF',m['OFF']+0.5,m['ON2']),('ON2',m['ON2']+0.5,m['ON2']+13)]
def hue(a):
    a=a.astype(float); mx=a.max(1); mn=a.min(1); c=mx-mn; r,g,bb=a[:,0],a[:,1],a[:,2]
    h=np.zeros(len(a)); ok=c>0
    i=ok&(mx==r); h[i]=((g[i]-bb[i])/c[i])%6
    i=ok&(mx==g)&~(mx==r); h[i]=(bb[i]-r[i])/c[i]+2
    i=ok&(mx==bb)&~(mx==r)&~(mx==g); h[i]=(r[i]-g[i])/c[i]+4
    return h*60, mx
res={}
for e,name in ((0,'upper'),(1,'lower')):
  A=[np.frombuffer(f[e],np.uint8).reshape(160,3) for f in fr]
  for sg,t0,t1 in segs:
    idx=[i for i in range(len(fr)) if t0<=t[i]<t1]
    # per 0.5 s window: brightness-weighted circular mean hue of lit LEDs
    wins=[]; bins=np.zeros(36)
    for w0 in np.arange(t0,t1-0.5,0.5):
      ii=[i for i in idx if w0<=t[i]<w0+0.5]
      if not ii: continue
      X=np.concatenate([A[i] for i in ii]); h,v=hue(X); lit=v>8
      if lit.sum()<20: continue
      ang=np.deg2rad(h[lit]); wgt=v[lit]
      wins.append(np.rad2deg(np.arctan2((wgt*np.sin(ang)).sum(),(wgt*np.cos(ang)).sum()))%360)
      bins+=np.histogram(h[lit],bins=36,range=(0,360),weights=wgt)[0]
    wins=np.array(wins); steps=np.abs((np.diff(wins)+180)%360-180) if len(wins)>1 else np.array([0])
    occ=int((bins>0.02*bins.sum()).sum()) if bins.sum() else 0
    res[f'{name}_{sg}']=dict(windows=len(wins),hue_walk_deg_per_s=round(steps.sum()/max((len(wins)-1)*0.5,1e-9),1),hue_buckets_used_of_36=occ)
print(json.dumps(res,indent=0)); json.dump(res,open(d+'/hue-onoff.json','w'),indent=1)
# strip image, brightened, both edges, segment lines
mx=max(1,max(np.frombuffer(f[e],np.uint8).max() for f in fr for e in (0,1)))
H=len(fr); img=Image.new('RGB',(2*480+20,H+30),(20,20,20)); dr=ImageDraw.Draw(img)
for k in (0,1):
  a=np.stack([np.frombuffer(f[k],np.uint8).reshape(160,3) for f in fr]).astype(float)
  im=Image.fromarray(((a/mx)**0.5*255).clip(0,255).astype(np.uint8)).resize((480,H),Image.NEAREST); img.paste(im,(k*500,30))
for sg,t0,t1 in segs:
  y=30+int(np.searchsorted(t,t0-0.5)); dr.line([(0,y),(980,y)],fill=(255,255,255)); dr.text((5,y+2),sg+(' shift on' if 'ON' in sg else ' shift off'),fill=(255,255,255))
dr.text((5,8),'upper edge | lower edge, time downward; white lines = colour shift switched',fill=(230,230,230))
img.save(d+'/strip-onoff.png'); print(d+'/strip-onoff.png')
