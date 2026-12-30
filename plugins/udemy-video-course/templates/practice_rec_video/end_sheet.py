"""各行の終わりの画面を一覧にする: python end_sheet.py <out.png> <録画>..."""
import json,sys
from pathlib import Path
from PIL import Image,ImageDraw
CFG=json.load(open(Path(__file__).with_name("rec.config.json"),encoding="utf-8"))
ims=[]
for t in sys.argv[2:]:
    d=f"{CFG['takes']}/{t}";L=json.load(open(d+"/log.json",encoding="utf-8"))
    for T,_,n in [e for e in L["ev"] if e[1]=="end"]: ims.append((n,d+"/"+[x for x in L["frames"] if x[0]<=T][-1][1],T-L["t0"]))
    print(t,[(n,round(s,1)) for n,_,s in ims])
W,H=800,450;c=3;s=Image.new("RGB",(W*c,H*((len(ims)+c-1)//c)))
for i,(n,f,_) in enumerate(ims):
    im=Image.open(f).resize((W,H),Image.LANCZOS);ImageDraw.Draw(im).text((300,4),str(n),fill="red",font_size=22);s.paste(im,((i%c)*W,(i//c)*H))
s.save(sys.argv[1])
