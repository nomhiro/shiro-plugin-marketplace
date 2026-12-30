"""行ごとに区切った録画を、語りの長さに合わせて1本にする。

python compose_lines.py <unit> <out.mp4> <take>:<行> ... [--silent]
  - 操作は等速のまま。操作が先に終わったら最後の画面で待ち、語りが先に終わったら操作の終わりまで待つ
  - 待ち時間（wait0〜wait1）だけを WAIT 秒に詰める。wait0 に数があれば、その秒数。cut0〜cut1 は飛ばす。beat では語りがその割合に来るまで待つ
  - フォルダーは rec.config.json から読む。音声は <units>/<unit>/assets/voice/NN.wav（24kHz・モノラル）
"""
import json,sys,subprocess,bisect,wave,io
from pathlib import Path
from PIL import Image,ImageDraw,ImageFilter
CFG=json.load(open(Path(__file__).with_name("rec.config.json"),encoding="utf-8")); FPS=30; WAIT=1.6; GAP=0.25; SR=24000
unit,out=sys.argv[1:3]; U=Path(CFG["units"])/unit; args=[a for a in sys.argv[3:] if not a.startswith("--")]
def cursor():
    k=4;P=[(0,0),(0,24),(5.6,18.8),(9.4,27.4),(13.6,25.6),(9.9,17.2),(17.4,17.2)]
    im=Image.new("RGBA",(150,220),(0,0,0,0));g=ImageDraw.Draw(im);p=[(12+x*4.65,12+y*4.65) for x,y in P]
    g.polygon(p,fill=(20,20,20,255));g.line(p+[p[0],p[1]],fill=(255,255,255,255),width=9,joint="curve");im=im.resize((50,73),Image.LANCZOS)
    sh=Image.new("RGBA",im.size,(0,0,0,0));sh.putalpha(im.getchannel("A").point(lambda a:a*.35));return im,sh.filter(ImageFilter.GaussianBlur(2))
CUR,SH=cursor()
class Take:
    def __init__(s,name):
        s.d=Path(CFG["takes"])/name; L=s.L=json.load(open(s.d/"log.json",encoding="utf-8")); s.S=L["scale"]; s.slide=name.startswith("s")  # s で始まる録画はスライド（ポインターを重ねない）
        s.ts=[f[0] for f in L["frames"]]; s.ct=[c[0] for c in L["cur"]]
        s.clicks=[(e[0],*e[2]) for e in L["ev"] if e[1]=="click"]; s.seg={}
        for e in L["ev"]:
            if e[1]=="line": s.seg[e[2]]=[e[0],None]
            if e[1]=="end": s.seg[e[2]][1]=e[0]
        w=[(e[0],e[2] or WAIT) for e in L["ev"] if e[1]=="wait0"],[e[0] for e in L["ev"] if e[1]=="wait1"]; s.waits=[(a,b,k) for (a,k),b in zip(*w)]  # wait0 に数を書くと、その秒数に詰める
    def times(s,n,nv):
        """行 n の出力コマごとの、録画の中の時刻。beat のところで、語りがその割合に来るまで待つ"""
        a,b=s.seg[n]; r=[]; t=a
        ws=[(x,y,k) for x,y,k in s.waits if a<=x and y<=b and y-x>k]; bs=[(e[0],e[2]) for e in s.L["ev"] if e[1]=="beat" and a<=e[0]<=b]
        cs=[(x[0],y[0]) for x,y in zip([e for e in s.L['ev'] if e[1]=='cut0'],[e for e in s.L['ev'] if e[1]=='cut1'])]  # cut0〜cut1 は飛ばす
        while t<b:
            c=next((q for q in cs if q[0]<=t<q[1]),None)
            if c: t=c[1]
            while bs and t>=bs[0][0]: r+=[t]*max(0,int(bs[0][1]*nv*FPS)-len(r)); bs.pop(0)
            w=next((q for q in ws if q[0]<=t<q[1]),None); r.append(t); t+=(w[1]-w[0])/w[2]/FPS if w else 1/FPS
        return r
    def key(s,t):
        i=max(0,bisect.bisect_right(s.ts,t)-1); j=bisect.bisect_right(s.ct,t); c=s.L["cur"]
        if j==0: x,y=c[0][1:]
        elif j==len(c): x,y=c[-1][1:]
        else: a,b=c[j-1],c[j];u=(t-a[0])/max(1e-6,b[0]-a[0]);x,y=a[1]+(b[1]-a[1])*u,a[2]+(b[2]-a[2])*u
        k=[(round((t-q[0])/.45,3),q[1],q[2]) for q in s.clicks if 0<=t-q[0]<=.45]
        return i,int(x*s.S),int(y*s.S),tuple(k)
    _c=(None,None)
    def draw(s,k):
        i,x,y,cl=k
        if s._c[0]!=i:
            im=Image.open(s.d/s.L["frames"][i][1]).convert("RGB"); s._c=(i,im if im.size==(1920,1080) else im.resize((1920,1080),Image.LANCZOS))
        f=s._c[1].copy()
        if s.slide: return f.tobytes()
        for u,cx,cy in cl:
            R=int(10+34*u);o=Image.new("RGBA",(100,100),(0,0,0,0));ImageDraw.Draw(o).ellipse((50-R,50-R,50+R,50+R),fill=(255,170,0,int(90*(1-u))),outline=(255,140,0,int(230*(1-u))),width=4);f.paste(o,(int(cx*s.S)-50,int(cy*s.S)-50),o)
        f.paste(SH,(x-1,y),SH);f.paste(CUR,(x-4,y-4),CUR);return f.tobytes()
def wav(n):
    p=next(iter(sorted((U/"assets/voice").glob(f"*{n:02d}*.wav"))),None) if "--silent" not in sys.argv else None
    if not p: return None
    with wave.open(str(p)) as w: assert w.getframerate()==SR; return w.readframes(w.getnframes())
takes={}; tmp=Path(out).with_suffix(".v.mp4")
ff=subprocess.Popen(["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s","1920x1080","-r",str(FPS),"-i","-","-c:v","libx264","-crf","17","-preset","veryfast","-pix_fmt","yuv420p",str(tmp)],stdin=subprocess.PIPE)
pcm=io.BytesIO(); total=0; last=None; rep=[]
for a in args:
    seq=[]; n=int(a.split("+")[0].split(":")[1]); v=wav(n); nv=len(v)/2/SR if v else 0
    for part in a.split("+"):
        part,_,at=part.partition("@"); name,ln=part.split(":"); T=takes.setdefault(name,Take(name))
        if at and seq: seq+=[seq[-1]]*max(0,int(float(at)*nv*FPS)-len(seq))
        seq+=[(name,t) for t in T.times(int(ln),nv)]
    N=max(len(seq),int((nv+GAP)*FPS)); rep.append((n,round(total/FPS,2),round(nv,2),round(len(seq)/FPS,2)))
    for i in range(N):
        name,t=seq[min(i,len(seq)-1)]; T=takes[name]; k=(name,)+T.key(t)
        if i>=len(seq) or (i and seq[i-1]==(name,t)): k=k[:-1]+((),)  # 止めて待つ間は、クリックの印を出さない
        if last is None or last[0]!=k: last=(k,T.draw(k[1:]))
        ff.stdin.write(last[1])
    total+=N; b=v or b""; need=int(total/FPS*SR)*2-pcm.tell(); pcm.write(b[:need]+b"\0"*(need-len(b)))
if '--tail' in sys.argv:  # 動画の最後は、画面を1秒残す
    for _ in range(FPS): ff.stdin.write(last[1])
    pcm.write(b'\0'*(SR*2))
ff.stdin.close(); ff.wait()
wp=Path(out).with_suffix(".wav")
with wave.open(str(wp),"wb") as w: w.setnchannels(1);w.setsampwidth(2);w.setframerate(SR);w.writeframes(pcm.getvalue())
if "--raw" in sys.argv: [print(*r) for r in rep]; sys.exit()  # つなぐ前の映像と音声を残す
subprocess.run(["ffmpeg","-y","-loglevel","error","-i",str(tmp),"-i",str(wp),"-c:v","copy","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",out],check=True); tmp.unlink(); wp.unlink()
print("行, 始まり, 語り, 操作"); [print(r) for r in rep]; print("長さ",round(total/FPS,1))
