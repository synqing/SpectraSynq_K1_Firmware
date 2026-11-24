import re, numpy as np, json
from PIL import Image, ImageDraw
V='/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/SPECTRASYNQ_K1_FIRMWARE/visual/'
src=open(V+'Palettes.cpp').read(); hdr=open(V+'Palettes.h').read()
defs={m.group(1):[int(x) for x in re.findall(r'\d+',re.sub(r'//.*','',m.group(2)))] for m in re.finditer(r'DEFINE_GRADIENT_PALETTE\((\w+)\)\s*\{(.*?)\};',src,re.S)}
order=re.findall(r'^\s*(\w+_gp),?\s*$',hdr.split('gGradientPalettes[] = {')[1].split('};')[0],re.M)
def pal256(st):
    st=np.array(st).reshape(-1,4); x=np.arange(256)
    return np.stack([np.interp(x,st[:,0],st[:,c]) for c in (1,2,3)],1)/255.0
def oklab(rgb):  # rgb drive values treated as linear light (LED drive is ~linear)
    l=0.4122214708*rgb[:,0]+0.5363325363*rgb[:,1]+0.0514459929*rgb[:,2]
    m=0.2119034982*rgb[:,0]+0.6806995451*rgb[:,1]+0.1073969566*rgb[:,2]
    s=0.0883024619*rgb[:,0]+0.2817188376*rgb[:,1]+0.6299787005*rgb[:,2]
    l,m,s=np.cbrt(l),np.cbrt(m),np.cbrt(s)
    return np.stack([0.2104542553*l+0.7936177850*m-0.0040720468*s,1.9779984951*l-2.4285922050*m+0.4505937099*s,0.0259040371*l+0.7827674682*m-0.8086757660*s],1)
P=[]; info=[]
for i,n in enumerate(order):
    rgb=pal256(defs[n]); lab=oklab(rgb); L=lab[:,0]; C=np.hypot(lab[:,1],lab[:,2]); h=np.degrees(np.arctan2(lab[:,2],lab[:,1]))%360
    vis=(L>0.25)&(C>0.04)
    hh=np.sort(h[vis]) if vis.any() else np.array([0.0]); gaps=np.diff(np.concatenate([hh,[hh[0]+360]])); span=360-gaps.max() if len(hh)>1 else 0
    w=C[vis]; mh=np.degrees(np.arctan2((w*np.sin(np.radians(h[vis]))).sum(),(w*np.cos(np.radians(h[vis]))).sum()))%360 if vis.any() else 0
    info.append(dict(index=i,name=n.replace('_gp',''),dark_share=round(float((L<0.25).mean()),2),hue_span_deg=round(float(span)),mean_hue=round(float(mh)),mean_chroma=round(float(C.mean()),3),rainbow=bool(span>270)))
    P.append(dict(rgb=rgb,lab=lab,vis=vis))
def nn(a,b): 
    d=np.linalg.norm(a[:,None,:]-b[None,:,:],axis=2); return d.min(1).mean()
rows=[]
for i in range(len(P)):
    for j in range(len(P)):
        if i==j: continue
        a,b=info[i],info[j]
        if a['rainbow'] or b['rainbow'] or a['dark_share']>0.4 or b['dark_share']>0.4: continue
        A=P[i]['lab'][P[i]['vis']]; B=P[j]['lab'][P[j]['vis']]
        if len(A)<20 or len(B)<20: continue
        dist=(nn(A,B)+nn(B,A))/2                     # how different the two edges look
        dh=abs((a['mean_hue']-b['mean_hue']+180)%360-180)
        harm=np.exp(-((dh-150)/45)**2)               # complementary..split-complementary rewarded
        rich=min(a['hue_span_deg'],b['hue_span_deg'])/180   # each edge has some range to move through
        rows.append(dict(primary=i,secondary=j,distinct=round(float(dist),3),hue_gap=round(float(dh)),harmony=round(float(harm),2),richness=round(float(min(rich,1)),2),
                         score=round(float(dist*(0.5+0.5*harm)*(0.5+0.5*min(rich,1))*(1-a['dark_share'])*(1-b['dark_share'])),4)))
rows.sort(key=lambda r:-r['score'])
# unordered: keep best order per pair; order rule: lighter palette on the waveform (upper) edge, deeper on the full-fill (lower) edge
seen=set(); top=[]
for r in rows:
    k=tuple(sorted((r['primary'],r['secondary'])))
    if k in seen: continue
    seen.add(k); i,j=k
    Li=P[i]['lab'][:,0].mean(); Lj=P[j]['lab'][:,0].mean()
    r=dict(r); r['primary'],r['secondary']=(i,j) if Li>=Lj else (j,i); top.append(r)
cur=[r for r in rows if r['primary']==35 and r['secondary']==40]
rank_cur=[k for k,r in enumerate(top) if {r['primary'],r['secondary']}=={35,40}]
out=dict(palettes=info,top10=top[:10],current_35_40=(cur[0] if cur else 'excluded'),current_rank=(rank_cur[0]+1 if rank_cur else None),pairs_scored=len(top),
         excluded=[x['name'] for x in info if x['rainbow'] or x['dark_share']>0.4])
D='/private/tmp/claude-501/-Volumes-SCPP-Blender-bench--homes-bare-home-Library-Caches-com-apple-python-Volumes-SCPP-Blender/6aa1b0f4-55d0-4183-bf68-0370afcd7d5f/scratchpad/pairs/'
json.dump(out,open(D+'pairs.json','w'),indent=1)
print('excluded',out['excluded']); print('current 35/40:',out['current_35_40'],'rank',out['current_rank'],'of',len(top))
for r in top[:8]: print(r['primary'],info[r['primary']]['name'],'|',r['secondary'],info[r['secondary']]['name'],r)
# swatch sheet: current pair first, then top 12
show=[dict(primary=35,secondary=40,score=cur[0]['score'] if cur else 0,distinct=cur[0]['distinct'] if cur else 0,label='NOW')]+[dict(r,label=f'#{k+1}') for k,r in enumerate(top[:12])]
W=900; bh=34; img=Image.new('RGB',(W,len(show)*(2*bh+34)+10),(16,16,16)); d=ImageDraw.Draw(img); y=8
for r in show:
    d.text((10,y),f"{r['label']}  upper {r['primary']} {info[r['primary']]['name']}   /   lower {r['secondary']} {info[r['secondary']]['name']}   distinct {r['distinct']}",fill=(235,235,235)); y+=16
    for k in (r['primary'],r['secondary']):
        bar=(P[k]['rgb']**(1/2.2)*255).astype(np.uint8)[None,:,:]; img.paste(Image.fromarray(bar).resize((W-20,bh)),(10,y)); y+=bh
    y+=18
img.save(D+'pairs-sheet.png'); print(D+'pairs-sheet.png')
