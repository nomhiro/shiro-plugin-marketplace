"""黒塗りが遅れたコマを探す（次のコマで真っ黒になる箱が、前のコマでは字のある絵だった所）: python late_mask.py <録画>...

3秒ごとの OCR は、数コマだけの映り込みを見逃す。全コマを見る。候補は必ず目で確かめる
"""
import json,sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage as N
CFG=json.load(open(Path(__file__).with_name("rec.config.json"),encoding="utf-8"))
def load(p):
    im=Image.open(p); im.draft("RGB",(960,540)); return np.asarray(im.convert("L").resize((960,540)),dtype=np.int16)
for t in sys.argv[1:]:
    d=f"{CFG['takes']}/{t}"; F=json.load(open(d+"/log.json",encoding="utf-8"))["frames"]; pv=None; hit=[]
    for ts,f in F:
        a=load(f"{d}/{f}");
        if pv is not None:
            nb=(a<5)&(pv>=12)
            if nb.sum()>150:
                k=N.binary_closing(nb,np.ones((3,9))); l,n=N.label(k)
                for i,s in enumerate(N.find_objects(l)):
                    h=s[0].stop-s[0].start; w=s[1].stop-s[1].start
                    if h<6 or w<20 or h>60 or (l[s]==i+1).mean()<.7: continue
                    y0,y1,x0,x1=max(0,s[0].start-6),s[0].stop+6,max(0,s[1].start-6),s[1].stop+6
                    A,B=a[y0:y1,x0:x1],pv[y0:y1,x0:x1]; m=np.ones(A.shape,bool); m[6:-6,6:-6]=0
                    if np.abs(A-B)[m].mean()>10: continue     # まわりごと変わった＝画面の切り替え
                    if pv[s].std()<8: continue                  # 前のコマに文字が無い
                    hit.append((f,pf,s[1].start*2,s[0].start*2,w*2,h*2))
        pv=a; pf=f
    print(t,len(F),"候補",len(hit),hit[:14],flush=True)
