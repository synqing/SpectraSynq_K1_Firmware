import sys, statistics; sys.path.insert(0,'.')
from score_m18 import parse
for leg in sys.argv[1:]:
    head, frames, crc = parse(f"{leg}/serial.log"); t0=frames[0][1]
    def inner(lo,hi):
        v=[]
        for _,ms,_,ed in frames:
            t=(ms-t0)/1000
            if lo<=t<hi:
                e=ed[1][80:]; m=max(e)
                if m>8: v.append(next(i for i in range(80) if e[i]>0.15*m)/80)
        return statistics.median(v) if v else float('nan')
    print(f"{leg:7s} crc={crc==head['crc32']} inner: build {inner(3,26):.2f} drop {inner(29,44):.2f} | before-drop {inner(25.5,27.4):.2f} landing {inner(27.5,28.5):.2f} after {inner(28.5,30):.2f}")
