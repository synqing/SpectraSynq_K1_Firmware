import numpy as np, json, sys
sys.path.insert(0,'/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/tools')
from PIL import Image, ImageDraw
V='/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/docs/forensics/runtime-evidence/20261124-s31-bundle/nightdrive-validation'
U=V+'/unit-noshift'; SIMD='/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/sim/'
sys.argv=['x']; import score_vp_unit as s
fr,uh,_,_,ok,_=s.load(U); UE={'A':np.stack([np.frombuffer(f[0],np.uint8).reshape(160,3) for f in fr]),'B':np.stack([np.frombuffer(f[1],np.uint8).reshape(160,3) for f in fr])}
play=[e['t'] for e in json.load(open(U+'/session.json'))['events'] if 'play' in e][0]
def stitch(pfx):
    A=[];B=[];T=[];last=-1
    for k in (4,5,6,7):
        z=np.load(SIMD+f'{pfx}-c{k}/chunks/c{k:02d}/frames.npz'); m=z['hop']>last
        A.append(z['A'][m]);B.append(z['B'][m]);T.append((z['hop'][m]+1)*0.0075);last=z['hop'].max()
    return {'A':np.concatenate(A),'B':np.concatenate(B)},np.concatenate(T)
def hue(X):
    a=X.reshape(-1,3).astype(float); mx=a.max(1); mn=a.min(1); c=mx-mn; r,g,b_=a[:,0],a[:,1],a[:,2]; h=np.zeros(len(a)); o=c>0
    i=o&(mx==r); h[i]=((g[i]-b_[i])/c[i])%6
    i=o&(mx==g)&~(mx==r); h[i]=(b_[i]-r[i])/c[i]+2
    i=o&(mx==b_)&~(mx==r)&~(mx==g); h[i]=(r[i]-g[i])/c[i]+4
    return h*60,mx
def hist(X):
    h,v=hue(X); m=v>8; H=np.histogram(h[m],36,(0,360),weights=v[m])[0]; return H/max(H.sum(),1e-9)
grid=np.arange(uh[0]+0.5,uh[-1]-0.5,0.5)
def binned(t,x,c): return np.array([x[(t>=q-0.25)&(t<q+0.25)].mean() if ((t>=q-0.25)&(t<q+0.25)).any() else np.nan for q in c])
res={}; sims={}
for name,pfx in (('full level','night-drive-noshift-ssl65'),('-7.4 dB','nd-lvl-7db'),('-7.4 dB, edge mixer off','nd-lvl-7db-noedge')):
    SE,ST=stitch(pfx); sims[name]=(SE,ST); best=None
    for lag in np.arange(0,1.51,0.05):
        trk=70+(grid-play)-lag; sc=0
        for e in 'AB':
            a=binned(uh,UE[e].astype(float).mean(axis=(1,2)),grid); b=binned(ST,SE[e].astype(float).mean(axis=(1,2)),trk); m=~np.isnan(a)&~np.isnan(b); sc+=np.corrcoef(a[m],b[m])[0,1]
        if best is None or sc>best[0]: best=(sc,lag)
    lag=best[1]; trk=70+(grid-play)-lag; r={'lag':round(float(lag),2)}
    for e,en in (('A','upper'),('B','lower')):
        a=binned(uh,UE[e].astype(float).mean(axis=(1,2)),grid); b=binned(ST,SE[e].astype(float).mean(axis=(1,2)),trk); m=~np.isnan(a)&~np.isnan(b)
        um=(uh>=grid[0])&(uh<=grid[-1]); sm=(ST>=trk[0])&(ST<=trk[-1])
        r[en]=dict(brightness_corr=round(float(np.corrcoef(a[m],b[m])[0,1]),2),mean_drive_unit=round(float(UE[e][um].mean()),2),mean_drive_sim=round(float(SE[e][sm].mean()),2),hue_overlap=round(float(np.minimum(hist(UE[e][um]),hist(SE[e][sm])).sum()),2))
    res[name]=r
print(json.dumps(res,indent=1)); json.dump(res,open(V+'/level-test.json','w'),indent=1)
# picture: unit trace vs three sims, both edges
H=500;W=220; cols=[('UNIT (real)',UE,uh,True)]+[(n,sims[n][0],sims[n][1],False) for n in sims]
img=Image.new('RGB',(2*len(cols)*(W+10)+40,H+40),(18,18,18)); d=ImageDraw.Draw(img); gp=np.linspace(uh[0]+0.5,uh[-1]-0.5,H); x=10
for e,en in (('A','upper'),('B','lower')):
    for lab,E,T,isu in cols:
        lag=0 if isu else res[lab]['lag']; tq=gp if isu else 70+(gp-play)-lag
        arr=E[e][np.clip(np.searchsorted(T,tq),0,len(T)-1)].astype(float); arr=((arr/max(arr.max(),1))**0.5*255).astype(np.uint8)
        d.text((x,6),f'{en}: {lab}',fill=(235,235,235)); img.paste(Image.fromarray(arr).resize((W,H),Image.BILINEAR),(x,30)); x+=W+10
    x+=20
img.save(V+'/level-test.png'); print(V+'/level-test.png')
import itertools
SE,ST=sims['full level']; trk=70+(grid-play)-res['full level']['lag']; um=(uh>=grid[0])&(uh<=grid[-1]); sm=(ST>=trk[0])&(ST<=trk[-1])
for perm in itertools.permutations(range(3)):
    print(perm, {en: round(float(np.minimum(hist(UE[e][um]),hist(SE[e][sm][...,list(perm)])).sum()),2) for e,en in (('A','upper'),('B','lower'))},
          'unit-trace perm:', {en: round(float(np.minimum(hist(UE[e][um][...,list(perm)]),hist(SE[e][sm])).sum()),2) for e,en in (('A','upper'),('B','lower'))})
import re
Vp='/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/SPECTRASYNQ_K1_FIRMWARE/visual/'
src=open(Vp+'Palettes.cpp').read(); hdr=open(Vp+'Palettes.h').read()
defs={m.group(1):[int(x) for x in re.findall(r'\d+',re.sub(r'//.*','',m.group(2)))] for m in re.finditer(r'DEFINE_GRADIENT_PALETTE\((\w+)\)\s*\{(.*?)\};',src,re.S)}
order=re.findall(r'^\s*(\w+_gp),?\s*$',hdr.split('gGradientPalettes[] = {')[1].split('};')[0],re.M)
def pal(i):
    st=np.array(defs[order[i]]).reshape(-1,4); x=np.arange(256); return np.stack([np.interp(x,st[:,0],st[:,c]) for c in (1,2,3)],1)[None]
print('palette check (hue overlap with the palette itself):')
for e,en,pi in (('A','upper',35),('B','lower',40)):
    print(en, order[pi], 'unit', round(float(np.minimum(hist(UE[e][um]),hist(pal(pi))).sum()),2), 'sim', round(float(np.minimum(hist(SE[e][sm]),hist(pal(pi))).sum()),2),
          '| best palette for sim:', max(range(44),key=lambda k: np.minimum(hist(SE[e][sm]),hist(pal(k))).sum()), '| best for unit:', max(range(44),key=lambda k: np.minimum(hist(UE[e][um]),hist(pal(k))).sum()))
