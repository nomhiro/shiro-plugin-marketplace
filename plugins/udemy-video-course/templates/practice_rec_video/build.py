"""1つのレクチャーを4つに分けて並行で組み立て、1本につなぐ。python build.py <unit> <out.mp4>

並びは <units>/<unit>/cut.txt に「録画:行,行-行」を空白か改行で区切って書く。例 s30:1-3 p31:4-8,45,9-42
1行に2つの録画を使うときは p4:13+c3:13@.62（語りの 62% から c3）
"""
import json,os,subprocess,sys,wave
from pathlib import Path
CFG=json.load(open(Path(__file__).with_name("rec.config.json"),encoding="utf-8"))
H=Path(__file__).parent; unit,out=sys.argv[1:3]; D=Path(CFG["build"])/unit; D.mkdir(parents=True,exist_ok=True)
I=[]
for w in (Path(CFG["units"])/unit/"cut.txt").read_text(encoding="utf-8").split():
    if "+" in w: I.append(w); continue
    t,q=w.split(":")
    for x in q.split(","): a,_,b=x.partition("-"); I+=[f"{t}:{n}" for n in range(int(a),int(b or a)+1)]
J=min(4,len(I)); G=[I[len(I)*k//J:len(I)*(k+1)//J] for k in range(J)]
P=[subprocess.Popen([sys.executable,str(H/"compose_lines.py"),unit,str(D/f"g{i}.mp4"),*g,"--raw",*(["--tail"] if g is G[-1] else [])],stdout=subprocess.PIPE,text=True,encoding="utf-8",env={**os.environ,"PYTHONUTF8":"1"}) for i,g in enumerate(G)]
off=0; L=[]; pcm=b""
for i,p in enumerate(P):
    o=p.communicate()[0]; assert p.returncode==0,(i,o)
    for x in o.split("\n"):
        if x.strip(): n,s,v,m=x.split(); L.append((int(n),round(off+float(s),2),float(v),float(m)))
    with wave.open(str(D/f"g{i}.wav")) as w: b=w.readframes(w.getnframes()); off+=w.getnframes()/24000; pcm+=b
(D/"list.txt").write_text("".join(f"file 'g{i}.v.mp4'\n" for i in range(len(G))),encoding="utf-8")
with wave.open(str(D/"all.wav"),"wb") as w: w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(pcm)
subprocess.run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(D/"list.txt"),"-i",str(D/"all.wav"),"-c:v","copy","-af","aresample=192000,volume=-0.5dB,alimiter=limit=0.78:attack=2:release=60:level=false,aresample=48000","-c:a","aac","-b:a","160k","-movflags","+faststart",out],check=True)
(D/"times.tsv").write_text("行\t始まり\t語り\t操作\n"+"".join("\t".join(map(str,x))+"\n" for x in L),encoding="utf-8")
print("行数",len(L),"長さ",round(off,1)); print("操作が語りより3秒以上長い行",[(n,v,m) for n,s,v,m in L if m-v>3])
