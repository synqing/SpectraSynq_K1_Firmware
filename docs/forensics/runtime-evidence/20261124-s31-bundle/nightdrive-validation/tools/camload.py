import numpy as np, json, io, sys
from PIL import Image
D=sys.argv[1]
sess=json.load(open(D+'/session.json')); data=open(D+'/movie.mjpg','rb').read()
fr=sess['frames']; ims=[]; ts=[]
for f in fr:
    im=np.asarray(Image.open(io.BytesIO(data[f['off']:f['off']+f['len']])).convert('RGB'),dtype=np.uint8)
    ims.append(im); ts.append(f['t'])
ims=np.stack(ims); ts=np.array(ts)
np.savez_compressed(D+'/cam.npz',ims=ims,t=ts)
play=[e['t'] for e in sess['events'] if 'play' in e][0]
print(ims.shape, 'play at',play, 'cam t',ts[0],ts[-1])
g=ims.astype(np.float32).max(axis=3)
rowvar=g.std(axis=0).mean(axis=1); rowmean=g.mean(axis=(0,2))
top=np.argsort(rowvar)[::-1][:40]
print('rows by temporal std (top):',sorted(top.tolist()))
for y in range(0,ims.shape[1],10): print(y, round(rowmean[y],1), round(rowvar[y],1)) if rowvar[y]>3 else None
Image.fromarray(np.percentile(ims,95,axis=0).astype(np.uint8)).save(D+'/p95.png')
