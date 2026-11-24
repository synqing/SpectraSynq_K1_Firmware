import numpy as np, json, sys
from PIL import Image, ImageDraw
D=sys.argv[1]; SIM=sys.argv[2]; OUT=sys.argv[3]
c=np.load(D+'/cam.npz'); ims=c['ims']; ct=c['t']
sess=json.load(open(D+'/session.json')); play=[e['t'] for e in sess['events'] if 'play' in e][0]
BANDS={'top':(245,262),'bottom':(366,382)}; X0,X1=112,915
z=np.load(SIM); st=z['t_s']; A=z['A']; B=z['B']
def hue_of(rgb):
    r,g,b=[rgb[...,i].astype(float) for i in range(3)]; mx=np.maximum(np.maximum(r,g),b); mn=np.minimum(np.minimum(r,g),b); cdel=mx-mn+1e-9
    h=np.where(mx==r,((g-b)/cdel)%6,np.where(mx==g,(b-r)/cdel+2,(r-g)/cdel+4))*60
    return h,mx,cdel
cam={}
for k,(y0,y1) in BANDS.items():
    band=ims[:,y0:y1,X0:X1,:].astype(np.float32).mean(axis=1)    # frames x cols x 3
    v=band.max(axis=2); base=np.percentile(v,5,axis=0)
    cam[k]=dict(width=((v-base)>25).mean(axis=1), bright=v.mean(axis=1), clip=(band>=250).any(axis=2).mean(axis=1), band=band)
def simseries(E,t0,t1):
    m=(st>=t0)&(st<=t1); e=E[m].astype(float); return st[m], (e.max(axis=2)>=3).mean(axis=1), e.mean(axis=(1,2)), e
grid_cam=np.arange(ct[0]+0.5,ct[-1]-0.5,0.1)
best=None
for lag in np.arange(0,1.51,0.05):
    trk=70+(grid_cam-play)-lag
    sc={}
    for ename,E in (('A',A),('B',B)):
        tt,w,br,_=simseries(E,69,112)
        sc[ename]=(np.interp(trk,tt,w),np.interp(trk,tt,br))
    tot=0; assign={}
    for perm in (('top','A','bottom','B'),('top','B','bottom','A')):
        s=0
        for cb,se in ((perm[0],perm[1]),(perm[2],perm[3])):
            cw=np.interp(grid_cam,ct,cam[cb]['width']); s+=np.corrcoef(cw,sc[se][0])[0,1]
        if best is None or s>best[0]: best=(s,lag,perm)
s,lag,perm=best
res={'lag_s':round(float(lag),2),'assignment':{perm[0]:perm[1],perm[2]:perm[3]}}
trk=70+(grid_cam-play)-lag
for cb,se in ((perm[0],perm[1]),(perm[2],perm[3])):
    E=A if se=='A' else B; tt,w,br,e=simseries(E,69,112)
    cw=np.interp(grid_cam,ct,cam[cb]['width']); cbr=np.interp(grid_cam,ct,cam[cb]['bright'])
    sw=np.interp(trk,tt,w); sb=np.interp(trk,tt,br)
    # 0.5 s bins
    nb=len(grid_cam)//5; f=lambda x: x[:nb*5].reshape(nb,5).mean(1)
    res[f'{cb}->sim {se}']=dict(width_corr_10Hz=round(float(np.corrcoef(cw,sw)[0,1]),3), width_corr_0p5s=round(float(np.corrcoef(f(cw),f(sw))[0,1]),3),
        brightness_corr_0p5s=round(float(np.corrcoef(f(cbr),f(sb))[0,1]),3), camera_clipped_share=round(float(cam[cb]['clip'].mean()),3),
        sim_lit_share=round(float((w>0).mean()),3))
print(json.dumps(res,indent=1)); json.dump(res,open(OUT+'/camera-vs-sim.json','w'),indent=1)
# picture: time downward, camera band | sim edge, both edges
H=len(grid_cam); W=400
img=Image.new('RGB',(4*W+70,H+40),(18,18,18)); d=ImageDraw.Draw(img)
col=0
for cb,se in ((perm[0],perm[1]),(perm[2],perm[3])):
    E=A if se=='A' else B; tt=st
    idx=np.clip(np.searchsorted(ct,grid_cam),0,len(ct)-1); cam_img=cam[cb]['band'][idx]
    cam_img=(cam_img/np.percentile(cam_img,99.5)*255).clip(0,255).astype(np.uint8)
    sidx=np.clip(np.searchsorted(tt,trk),0,len(tt)-1); s_img=E[sidx].astype(float); s_img=((s_img/max(1,s_img.max()))**0.5*255).astype(np.uint8)
    for j,(lab,arr) in enumerate(((f'REAL K1 camera: {cb} strip',cam_img),(f'SIMULATOR: edge {"upper" if se=="A" else "lower"}',s_img))):
        x=10+col*(W+15); d.text((x,8),lab,fill=(235,235,235)); img.paste(Image.fromarray(arr).resize((W,H),Image.BILINEAR),(x,30)); col+=1
img.save(OUT+'/real-vs-sim.png'); print(OUT+'/real-vs-sim.png', img.size)
