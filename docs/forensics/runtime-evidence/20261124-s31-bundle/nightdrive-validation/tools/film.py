import numpy as np, json, io
from PIL import Image, ImageDraw
B='/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/docs/forensics/runtime-evidence/20261124-s31-bundle/palette-pairs/'
runs=[('NOW (your look)','now-35-40','35 Chameleon Flare','40 Naberius Gold'),('A','A-32-9','32 Blue Cyan Yellow','9 Pink Splash 07'),
      ('B','B-22-43','22 Emerald Dragon 08','43 Ultraviolet Bright'),('C','C-21-22','21 Fuschia 7','22 Emerald Dragon 08')]
SW,SH=540,308; TW=260; H=SH
img=Image.new('RGB',(SW+2*TW+60,len(runs)*(H+44)+10),(16,16,16)); d=ImageDraw.Draw(img); y=8
for lab,folder,up,lo in runs:
    sess=json.load(open(B+folder+'/session.json')); data=open(B+folder+'/movie.mjpg','rb').read()
    ims=np.stack([np.asarray(Image.open(io.BytesIO(data[f['off']:f['off']+f['len']])).convert('RGB')) for f in sess['frames']])
    d.text((10,y),f'{lab}:  upper strip = palette {up}   |   lower strip = palette {lo}',fill=(240,240,240)); y+=18
    still=ims[len(ims)//2]; img.paste(Image.fromarray(still).resize((SW,SH)),(10,y))
    for k,(y0,y1) in enumerate(((245,262),(366,382))):
        band=ims[:,y0:y1,112:915,:].astype(np.float32).mean(axis=1)
        band=(band/np.percentile(band,99.5)*255).clip(0,255).astype(np.uint8)
        img.paste(Image.fromarray(band).resize((TW,H)),(SW+20+k*(TW+15),y))
        d.text((SW+22+k*(TW+15),y+2),['upper over time','lower over time'][k],fill=(255,255,255))
    y+=H+26
img.save(B+'palette-pairs-real-K1.png'); print(B+'palette-pairs-real-K1.png', img.size)
