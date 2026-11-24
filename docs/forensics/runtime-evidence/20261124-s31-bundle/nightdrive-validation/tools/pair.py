import numpy as np, json
from PIL import Image, ImageDraw
S='/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/sim/'
def hue(a):
    a=a.reshape(-1,3).astype(float); mx=a.max(1); mn=a.min(1); c=mx-mn; r,g,b=a[:,0],a[:,1],a[:,2]
    h=np.zeros(len(a)); ok=c>0
    i=ok&(mx==r); h[i]=((g[i]-b[i])/c[i])%6
    i=ok&(mx==g)&~(mx==r); h[i]=(b[i]-r[i])/c[i]+2
    i=ok&(mx==b)&~(mx==r)&~(mx==g); h[i]=(r[i]-g[i])/c[i]+4
    return h*60, mx
def stats(X):  # X frames,160,3 at 133.33 fps
    w=67; wins=[]; bins=np.zeros(36)
    for s in range(0,len(X)-w,w):
        h,v=hue(X[s:s+w]); lit=v>8
        if lit.sum()<20: continue
        ang=np.deg2rad(h[lit]); wt=v[lit]
        wins.append(np.rad2deg(np.arctan2((wt*np.sin(ang)).sum(),(wt*np.cos(ang)).sum()))%360)
        bins+=np.histogram(h[lit],36,(0,360),weights=wt)[0]
    wins=np.array(wins); st=np.abs((np.diff(wins)+180)%360-180)
    return dict(hue_walk_deg_per_s=round(st.sum()/((len(wins)-1)*w/133.33),1), hue_buckets_used=int((bins>0.02*bins.sum()).sum()))
res={}; strips=[]
for k,name in ((5,'c05 (~74-89 s)'),(10,'c10 (~148-163 s)')):
    on=np.load(S+f'night-drive-000-208s/chunks/c{k:02d}/frames.npz'); off=np.load(S+f'night-drive-shift-off-c{k}/chunks/c{k:02d}/frames.npz')
    for e in ('A','B'):
        a,b=on[e],off[e]; n=min(len(a),len(b))
        res[f'{name} {e}']=dict(frames=n, frames_different=int((a[:n]!=b[:n]).any(axis=(1,2)).sum()), ON=stats(a[:n]), OFF=stats(b[:n]))
        strips.append((f'{name} edge {"upper" if e=="A" else "lower"}',a[:n],b[:n]))
print(json.dumps(res,indent=1))
json.dump(res,open(S+'night-drive-shift-off-c5/pair-result.json','w'),indent=1)
mx=max(max(x[1].max(),x[2].max()) for x in strips); H=1000; W=320
img=Image.new('RGB',(4*(2*W+30)+20,H+60),(18,18,18)); d=ImageDraw.Draw(img)
for i,(t,a,b) in enumerate(strips):
    x0=10+i*(2*W+30)
    d.text((x0,6),t,fill=(235,235,235)); d.text((x0,24),'shift ON',fill=(235,235,235)); d.text((x0+W+10,24),'shift OFF',fill=(235,235,235))
    for j,arr in enumerate((a,b)):
        im=Image.fromarray(((arr.astype(float)/mx)**0.5*255).clip(0,255).astype(np.uint8)).resize((W,H),Image.BILINEAR)
        img.paste(im,(x0+j*(W+10),44))
img.save(S+'night-drive-shift-off-c5/shift-on-vs-off.png'); print(S+'night-drive-shift-off-c5/shift-on-vs-off.png')
