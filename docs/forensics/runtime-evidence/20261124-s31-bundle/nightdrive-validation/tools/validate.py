import numpy as np, json, sys, re
sys.path.insert(0,'/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/tools')
from PIL import Image, ImageDraw
V='/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/docs/forensics/runtime-evidence/20261124-s31-bundle/nightdrive-validation'
U=V+'/unit-noshift'; SIMD='/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/sim/'
sys.argv=['x']; import score_vp_unit as s
fr,uh,marks,cmds,ok,b=s.load(U)
UA=np.stack([np.frombuffer(f[0],np.uint8).reshape(160,3) for f in fr]); UB=np.stack([np.frombuffer(f[1],np.uint8).reshape(160,3) for f in fr])
sess=json.load(open(U+'/session.json')); play=[e['t'] for e in sess['events'] if 'play' in e][0]
# sim stitch
A=[];B=[];T=[];last=-1
for k in (4,5,6,7):
    z=np.load(SIMD+f'night-drive-noshift-ssl65-c{k}/chunks/c{k:02d}/frames.npz')
    m=z['hop']>last; A.append(z['A'][m]); B.append(z['B'][m]); T.append((z['hop'][m]+1)*0.0075); last=z['hop'].max()
SA=np.concatenate(A); SB=np.concatenate(B); ST=np.concatenate(T)
res={'unit_trace':dict(frames=len(fr),crc_ok=bool(ok),fps=round(len(fr)*4/(uh[-1]-uh[0]),1)),'sim':dict(frames=len(ST),t0=round(float(ST[0]),2),t1=round(float(ST[-1]),2),fps=133.3)}
# level gate
lv=[]
for line in open(U+'/serial.log',errors='replace'):
    ts,_,txt=line.partition('\t')
    if '[AP]' in txt and 'raw_i16_rms=' in txt:
        t=float(ts); 
        if play+1<=t<=play+40: lv.append(float(re.search(r'raw_i16_rms=([0-9.]+)',txt).group(1)))
lv=np.array(lv); unit_rms=float(np.sqrt((lv**2).mean()))
br=np.load(SIMD+'night-drive-000-208s/level.npz')['block_rms']; st=(np.arange(len(br))+1)*0.0075
sl=br[(st>=71)&(st<=110)]; sim_rms=float(np.sqrt((sl**2).mean()))
res['level']=dict(unit_counts_rms=round(unit_rms,2),unit_readings=len(lv),sim_counts_rms=round(sim_rms,2),diff_dB=round(20*np.log10(unit_rms/sim_rms),1))
def hue(X):
    a=X.reshape(-1,3).astype(float); mx=a.max(1); mn=a.min(1); c=mx-mn; r,g,b_=a[:,0],a[:,1],a[:,2]; h=np.zeros(len(a)); o=c>0
    i=o&(mx==r); h[i]=((g[i]-b_[i])/c[i])%6
    i=o&(mx==g)&~(mx==r); h[i]=(b_[i]-r[i])/c[i]+2
    i=o&(mx==b_)&~(mx==r)&~(mx==g); h[i]=(r[i]-g[i])/c[i]+4
    return h*60,mx
def hist(X):
    h,v=hue(X); m=v>8; H=np.histogram(h[m],36,(0,360),weights=v[m])[0]; return H/max(H.sum(),1e-9)
# lag fit on lit share, 0.5 s bins
grid=np.arange(uh[0]+0.5,uh[-1]-0.5,0.5)
def series(E,t): return (E.max(axis=2)>=3).mean(axis=1), E.astype(float).mean(axis=(1,2))
uw={'A':series(UA,uh),'B':series(UB,uh)}; sw={'A':series(SA,ST),'B':series(SB,ST)}
def binned(t,x,centres):
    return np.array([x[(t>=c-0.25)&(t<c+0.25)].mean() if ((t>=c-0.25)&(t<c+0.25)).any() else np.nan for c in centres])
best=None
for lag in np.arange(0,1.51,0.05):
    trk=70+(grid-play)-lag; sc=0
    for e in 'AB':
        a=binned(uh,uw[e][1],grid); bb=binned(ST,sw[e][1],trk); m=~np.isnan(a)&~np.isnan(bb); sc+=np.corrcoef(a[m],bb[m])[0,1]
    if best is None or sc>best[0]: best=(sc,lag)
lag=best[1]; res['lag_s']=round(float(lag),2); trk=70+(grid-play)-lag
for e,UE,SE,name in (('A',UA,SA,'upper'),('B',UB,SB,'lower')):
    a=binned(uh,uw[e][1],grid); bb=binned(ST,sw[e][1],trk); m=~np.isnan(a)&~np.isnan(bb)
    um=(uh>=grid[0])&(uh<=grid[-1]); smk=(ST>=trk[0])&(ST<=trk[-1])
    res[name]=dict(S1_brightness_corr=round(float(np.corrcoef(a[m],bb[m])[0,1]),3),
        S2_lit_share_unit=round(float((UE[um].max(axis=(1,2))>=3).mean()),3), S2_lit_share_sim=round(float((SE[smk].max(axis=(1,2))>=3).mean()),3),
        S3_mean_drive_unit=round(float(UE[um].mean()),2), S3_mean_drive_sim=round(float(SE[smk].mean()),2),
        S4_hue_overlap=round(float(np.minimum(hist(UE[um]),hist(SE[smk])).sum()),3))
# camera vs trace (lit width), bands top/bottom
c=np.load(V+'/unit-camera-only/cam.npz') if False else None
import io
cs=sess['frames']; data=open(U+'/movie.mjpg','rb').read()
ims=np.stack([np.asarray(Image.open(io.BytesIO(data[f['off']:f['off']+f['len']])).convert('RGB')) for f in cs]); ct=np.array([f['t'] for f in cs])
BANDS={'top':(245,262),'bottom':(366,382)}; X0,X1=112,915; g10=np.arange(uh[0]+0.3,uh[-1]-0.3,0.1); cam_bands={}
for kb,(y0,y1) in BANDS.items():
    band=ims[:,y0:y1,X0:X1,:].astype(np.float32).mean(axis=1); v=band.max(axis=2); base=np.percentile(v,5,axis=0)
    cam_bands[kb]=band
    cw=np.interp(g10,ct,((v-base)>25).mean(axis=1)); cb=np.interp(g10,ct,v.mean(axis=1))
    for e in 'AB':
        tw=np.interp(g10,uh,uw[e][0]); tb=np.interp(g10,uh,uw[e][1])
        res[f'C1 camera {kb} vs trace {e}']=dict(width_corr=round(float(np.corrcoef(cw,tw)[0,1]),3),brightness_corr=round(float(np.corrcoef(cb,tb)[0,1]),3))
print(json.dumps(res,indent=1)); json.dump(res,open(V+'/validation-result.json','w'),indent=1)
# picture
H=600; W=300; img=Image.new('RGB',(6*W+100,H+40),(18,18,18)); d=ImageDraw.Draw(img); col=0
gp=np.linspace(uh[0]+0.5,uh[-1]-0.5,H); trkp=70+(gp-play)-lag
for kb,e,name in (('top','A','upper'),('bottom','B','lower')):
    UE=UA if e=='A' else UB; SE=SA if e=='A' else SB
    cam=cam_bands[kb][np.clip(np.searchsorted(ct,gp),0,len(ct)-1)]; cam=(cam/np.percentile(cam,99.5)*255).clip(0,255).astype(np.uint8)
    ut=UE[np.clip(np.searchsorted(uh,gp),0,len(uh)-1)].astype(float); sm=SE[np.clip(np.searchsorted(ST,trkp),0,len(ST)-1)].astype(float)
    mx=max(ut.max(),sm.max(),1)
    for lab,arr in ((f'{name}: CAMERA (real K1)',cam),(f'{name}: UNIT TRACE (sent)',((ut/mx)**0.5*255).astype(np.uint8)),(f'{name}: SIMULATOR',((sm/mx)**0.5*255).astype(np.uint8))):
        x=10+col*(W+15); d.text((x,8),lab,fill=(235,235,235)); img.paste(Image.fromarray(arr).resize((W,H),Image.BILINEAR),(x,30)); col+=1
img.save(V+'/camera-trace-sim.png'); print(V+'/camera-trace-sim.png')
