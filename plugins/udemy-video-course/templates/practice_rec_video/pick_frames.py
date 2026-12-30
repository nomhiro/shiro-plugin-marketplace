"""クリックと待ち明けの直後1.5秒から、絵が変わったコマだけを抜き出す: python pick_frames.py <新しいフォルダー> <録画>...

<新しいフォルダー>/masked に置くので、続けて leak_check_ocr.py --work <新しいフォルダー> で短い映り込みを調べる
"""
import json,os,shutil,sys
from pathlib import Path
import numpy as np
from PIL import Image
CFG=json.load(open(Path(__file__).with_name("rec.config.json"),encoding="utf-8"))
out=os.path.join(sys.argv[1],"masked"); os.makedirs(out)  # 既にあれば止まる（前の回の絵と混ぜない）
def load(p):
    im=Image.open(p); im.draft("RGB",(480,270)); return np.asarray(im.convert("L").resize((480,270)),dtype=np.int16)
tot=0
for t in sys.argv[2:]:
    d=f"{CFG['takes']}/{t}"; L=json.load(open(d+"/log.json",encoding="utf-8")); F=L["frames"]; seen=[]; n=0
    ts=sorted(e[0] for e in L["ev"] if e[1] in("click","wait1","cut1"))
    for x in ts:
        S=[f for f in F if x-0.3<=f[0]<=x+1.5]; k=0
        for q,f in S:
            a=load(f"{d}/{f}")
            if any((np.abs(a-b)>40).sum()<150 for b in seen[-12:]): continue
            seen.append(a); shutil.copy(f"{d}/{f}",f"{out}/{t}_{f}"); n+=1; k+=1
            if k>=4: break
    tot+=n; print(t,len(ts),n,flush=True)
print("計",tot)
