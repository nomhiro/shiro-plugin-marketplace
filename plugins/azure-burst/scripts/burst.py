"""重い処理のあいだだけ Azure の高性能マシン（Linux）を借りる道具。標準ライブラリと az / ssh / scp だけで動く。

  check [--one 60 --count 221 --cores 10 --mem 4 …]    いまの空きと処理に要るものを照らす（費用なし。引数なしなら空きだけ）
  status                                今月の費用、上限までの余裕、いま借りているマシン
  plan  --cpu 64 [--mem 128] [--gpu 1] --hours 2      借りられるマシンを、枠と料金つきで並べる
  up    --size <SKU> --region <地域> --hours 2 [--name burst-xxx] [--disk 64]
  push  <名前> <ファイルやフォルダ…> [--root <基準のフォルダ>] [--dry-run]
  sh    <名前> "<コマンド>"             短い作業（ソフトの準備など）
  start <名前> "<コマンド>"             長い作業。手元の接続が切れても続く
  wait  <名前> [--timeout 秒]           長い作業の終わりを待つ（終了コード 124 はまだ途中）
  pull  <名前> <マシン側の場所> <手元のフォルダ>
  down  <名前>                          この回に作った資源だけを消し、残りがないかを確かめる

守ること（コードで止める）:
  - 今月の費用の見込み（実際の費用＋定常の費用の残り日数ぶん＋借りる分）が上限を超えるなら作らない。費用を読めないときも作らない
  - 作ったらすぐ自動停止を付ける。付けられなければその場で消す
  - 消すのは、この道具が印（purpose=azure-burst と run=<名前>）を付けた資源だけ。リソースグループは消さない
  - 鍵や認証情報らしいファイルは送らない
"""
import argparse, calendar, datetime as dt, fnmatch, json, os, re, shutil, statistics, subprocess, sys, tarfile, tempfile, time, urllib.parse, urllib.request
from pathlib import Path

HOME = Path(os.environ.get("AZURE_BURST_HOME", Path.home() / ".claude" / "azure-burst"))
UTC = dt.timezone.utc
NAME = re.compile(r"^burst-[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
PURPOSE = "azure-burst"
USER = "burst"
OVERHEAD = 1.10            # ディスク・公開IP・通信のぶん
UNBILLED_HOURS = 72        # 費用の記録は遅れて付くので、この時間内に終えた分は手元の記録でも数える
STEADY_DAYS = 14           # ふだんの1日の費用をみる日数。1回きりの費用に引きずられないよう、中央値を使う
NOW_DAYS = 3               # いまかかっている費用をみる日数。最近増えた分を見落とさないため
MAX_HOURS = 20             # 自動停止は「毎日この時刻」でしか決められないので、24時間より短くする
SECRET = ("*.pem", "*.key", "*.pfx", "*.p12", "*.kdbx", "id_rsa*", "id_ed25519*", "id_ecdsa*", ".env", ".env.*", "*.env", "credentials*", "*secret*", "*token*", ".netrc", ".npmrc", ".pypirc", "settings.local.json", "accesstokens.json", "msal_token_cache*")
SECRET_OK = (".env.example", ".env.sample")
SKIP_DIRS = {".git", ".ssh", ".azure", ".aws", ".gnupg", "node_modules", "__pycache__", ".venv", "venv"}


class Stop(Exception):
    """続けてはいけないときに投げる。文はそのまま表示する"""


# ---------- 設定と記録 ----------
def load_config():
    p = HOME / "config.json"
    if not p.exists():
        raise Stop(f"設定がありません。利用者に上限の金額を聞いてから {p} を作ってください。例:\n"
                   '{"monthly_limit": <サブスクリプション全体の月の上限>, "currency": "JPY", "resource_group": "<入れ物の名前>", "regions": ["eastus2", "japaneast"], "margin": 0.1}')
    c = {"currency": "JPY", "regions": ["eastus2"], "margin": 0.1, **json.loads(p.read_text(encoding="utf-8"))}
    if not (isinstance(c.get("monthly_limit"), (int, float)) and c["monthly_limit"] > 0) or not c.get("resource_group"):
        raise Stop(f"{p} に monthly_limit と resource_group が要ります")
    if not 0 <= c["margin"] < 1:
        raise Stop("margin は 0 以上 1 未満にしてください")
    return c


def ledger(row=None):
    p = HOME / "ledger.jsonl"
    if row is not None:
        HOME.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


now = lambda: dt.datetime.now(UTC)
iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
parse = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
local = lambda t: t.astimezone().strftime("%m/%d %H:%M")


def az(*a, timeout=600, ok=False):
    """az を呼び、JSON で返す。Windows の az.cmd は & や | を解釈するので、引数に入れない"""
    exe = shutil.which("az")
    if not exe:
        raise Stop("Azure CLI（az）が見つかりません")
    if any(set(str(x)) & set("&|<>^%\"") for x in a):
        raise Stop(f"az の引数に使えない文字があります: {a}")
    r = subprocess.run([exe, *map(str, a), "-o", "json", "--only-show-errors"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode:
        if ok:
            return None
        raise Stop(f"az {' '.join(map(str, a[:3]))} に失敗しました: {r.stderr.strip()[-600:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


# ---------- 費用 ----------
def ask_cost(start, t, dataset):
    """費用の記録を問い合わせる。読めなければ Stop（わからないまま作らない）"""
    sub = az("account", "show")["id"]
    body = {"type": "ActualCost", "timeframe": "Custom", "timePeriod": {"from": start.strftime("%Y-%m-%dT00:00:00Z"), "to": t.strftime("%Y-%m-%dT23:59:59Z")},
            "dataset": {"aggregation": {"c": {"name": "Cost", "function": "Sum"}}, **dataset}}
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "q.json"
        f.write_text(json.dumps(body), encoding="utf-8")
        for i in range(4):
            r = az("rest", "--method", "post", "--url", f"https://management.azure.com/subscriptions/{sub}/providers/Microsoft.CostManagement/query", "--uri-parameters", "api-version=2023-11-01", "--body", f"@{f.as_posix()}", ok=True)
            if r:
                break
            time.sleep(8 * (i + 1))      # 呼びすぎると 429 が返る
    if not r:
        raise Stop("費用の記録を読めませんでした。わからないままでは作りません。少し待ってからやり直してください")
    if r["properties"].get("nextLink"):
        raise Stop("費用の記録が多く、全部は読めませんでした。わからないままでは作りません")
    return r["properties"]


def month_costs(cur):
    """(今月, 先月) のサブスクリプション全体の費用"""
    t = now()
    prev = (t.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    return split_months(ask_cost(prev, t, {"granularity": "Monthly"}), cur, t)


def daily_costs(cur, group):
    """{資源: {日付: 費用}}。借りたマシンは毎日続くものではなく、別に数えるので外す"""
    t = now()
    p = ask_cost(t - dt.timedelta(days=STEADY_DAYS), t, {"granularity": "Daily", "grouping": [{"type": "Dimension", "name": "ResourceId"}]})
    return split_days(p, cur, group)


def split_days(p, cur, group):
    col = [c["name"] for c in p["columns"]]
    ic, id_, ir, iu = (col.index(x) for x in ("Cost", "UsageDate", "ResourceId", "Currency"))
    out = {}
    for x in p["rows"]:
        if x[iu] != cur:
            raise Stop(f"費用の通貨が {x[iu]} です。設定の currency（{cur}）と合わせてください")
        r = str(x[ir]).lower()
        if f"/resourcegroups/{group.lower()}/" in r + "/":
            continue
        d = out.setdefault(r, {})
        d[str(x[id_])] = d.get(str(x[id_]), 0.0) + x[ic]
    return out


def steady(days, t):
    """{資源: 定常的にかかる1日の費用}。この2週間のふだんの額と、直近3日の額の大きいほう。どちらも中央値なので、1日だけの費用は入らない。今日は途中なので使わない"""
    back = [(t - dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(1, STEADY_DAYS + 1)]
    mid = lambda v, n: statistics.median(v.get(d, 0.0) for d in back[:n])
    return {r: m for r, v in days.items() if (m := max(mid(v, STEADY_DAYS), mid(v, NOW_DAYS))) > 0}


def split_months(p, cur, t):
    col = [c["name"] for c in p["columns"]]
    ic, im, iu = col.index("Cost"), col.index("BillingMonth"), col.index("Currency")
    this = last = 0.0
    for x in p["rows"]:
        if x[iu] != cur:
            raise Stop(f"費用の通貨が {x[iu]} です。設定の currency（{cur}）と合わせてください")
        if str(x[im]).startswith(t.strftime("%Y-%m")):
            this += x[ic]
        else:
            last += x[ic]
    return this, last


def forecast(this, daily, t, committed=0.0, unbilled=0.0, new=0.0):
    """月末の見込み。今月の実際の費用に、定常の費用の残り日数ぶんと、借りているマシン、新しいマシンのぶんを足す"""
    days = calendar.monthrange(t.year, t.month)[1]
    return this + daily * (days - (t.day - 1 + t.hour / 24)) + committed + unbilled + new


def recent_unbilled(rows, t):
    """終えたばかりで、まだ請求の記録に出ていないかもしれない分（二重に数えても、多めに出るだけ）"""
    return sum(r.get("cost", 0) for r in rows if r.get("event") == "down" and t - parse(r["at"]) < dt.timedelta(hours=UNBILLED_HOURS))


def committed_cost(vms, t):
    """いま借りているマシンが、自動停止の時刻まで動いたときの残りの費用。始まってからの分も足す"""
    s = 0.0
    for v in vms:
        g = v.get("tags") or {}
        s += float(g.get("rate", 0)) * max(0.0, (parse(g["until"]) - parse(g["since"])).total_seconds() / 3600) * OVERHEAD
    return s


def machines(c):
    vms = az("vm", "list", "-g", c["resource_group"]) or []        # 読めなければ Stop。0台とみなさない
    return [v for v in vms if (v.get("tags") or {}).get("purpose") == PURPOSE]


def budget(c, new=0.0):
    t = now()
    this, last = month_costs(c["currency"])
    com, unb = committed_cost(machines(c), t), recent_unbilled(ledger(), t)
    daily = sum(steady(daily_costs(c["currency"], c["resource_group"]), t).values())
    f = forecast(this, daily, t, com, unb, new)
    return {"今月": this, "先月": last, "定常の1日": daily, "動いている分": com, "記録待ち": unb, "今回": new, "月末の見込み": f, "上限": c["monthly_limit"], "使ってよい線": c["monthly_limit"] * (1 - c["margin"])}


def guard(b):
    if b["月末の見込み"] > b["使ってよい線"]:
        raise Stop(f"作りません。月末の見込みが {b['月末の見込み']:,.0f} で、使ってよい線 {b['使ってよい線']:,.0f}（上限 {b['上限']:,.0f}）を超えます。小さいマシンか短い時間にするか、利用者に相談してください")


def show_budget(b, cur):
    print("  ".join(f"{k} {v:,.0f}" for k, v in b.items()) + f"  （{cur}）")


# ---------- マシン選び ----------
def prices(region, skus, cur):
    """従量の1時間の料金（Linux）。公開の価格表なので、契約の情報は送らない"""
    out = {}
    for i in range(0, len(skus), 12):
        q = f"armRegionName eq '{region}' and serviceName eq 'Virtual Machines' and priceType eq 'Consumption' and (" + " or ".join(f"armSkuName eq '{s}'" for s in skus[i:i + 12]) + ")"
        u = f"https://prices.azure.com/api/retail/prices?currencyCode='{cur}'&$filter=" + urllib.parse.quote(q)
        while u:
            with urllib.request.urlopen(u, timeout=40) as r:
                d = json.load(r)
            for x in d["Items"]:
                if linux_price(x):
                    out[x["armSkuName"]] = max(out.get(x["armSkuName"], 0), x["retailPrice"])
            u = d.get("NextPageLink")
    return out


def linux_price(x):
    s = x["productName"] + " " + x["skuName"] + " " + x["meterName"]
    return x["retailPrice"] > 0 and not re.search(r"Windows|Spot|Low Priority|Cloud Services", s)


def skus(region):
    p = HOME / "cache" / f"skus-{region}.json"
    if p.exists() and time.time() - p.stat().st_mtime < 86400:
        return json.loads(p.read_text(encoding="utf-8"))
    sub = az("account", "show")["id"]
    r = az("rest", "--method", "get", "--url", f"https://management.azure.com/subscriptions/{sub}/providers/Microsoft.Compute/skus", "--uri-parameters", "api-version=2021-07-01", f"$filter=location eq '{region}'")
    out = []
    for s in r["value"]:
        if s["resourceType"] != "virtualMachines":
            continue
        k = {x["name"]: x["value"] for x in s.get("capabilities", [])}
        out.append({"name": s["name"], "family": s["family"], "cpu": int(k.get("vCPUs", 0)), "mem": float(k.get("MemoryGB", 0)), "gpu": int(k.get("GPUs", 0)), "smt": int(k.get("vCPUsPerCore", 1)),
                    "arch": k.get("CpuArchitectureType", "x64"), "gen": k.get("HyperVGenerations", ""), "blocked": any(x["type"] == "Location" for x in s.get("restrictions", []))})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out), encoding="utf-8")
    return out


def room(region):
    """枠の残り {家族名: 残り}。cores は地域全体"""
    return {u["name"]["value"].lower(): int(u["limit"]) - int(u["currentValue"]) for u in az("vm", "list-usage", "-l", region)}


def pick(all_, left, cpu, mem, gpu):
    """条件を満たし、枠に収まるもの。返り値は (候補, 枠が足りないだけのもの)"""
    ok, short = [], []
    for s in all_:
        if s["blocked"] or s["arch"] != "x64" or "V2" not in s["gen"] or s["cpu"] < cpu or s["mem"] < mem or s["gpu"] < gpu or (gpu == 0 and (s["gpu"] or s["cpu"] > cpu * 1.5)):
            continue
        (ok if min(left.get(s["family"].lower(), 0), left.get("cores", 0)) >= s["cpu"] else short).append(s)
    return ok, short


def plan(c, a):
    rows, lack = [], set()
    for r in a.region or c["regions"]:
        ok, short = pick(skus(r), room(r), a.cpu, a.mem, a.gpu)
        lack |= {(r, s["family"]) for s in short}
        ok = sorted(ok, key=lambda s: (s["cpu"], s["mem"]))[:60]
        P = prices(r, [s["name"] for s in ok], c["currency"]) if ok else {}
        rows += [{**s, "region": r, "rate": P[s["name"]]} for s in ok if s["name"] in P]
    # 2スレッドで1コアの系列は、同じ vCPU でも実際のコアは半分。1コアあたりの値段で並べる
    rows.sort(key=lambda s: (s["rate"] if a.gpu else s["rate"] / (s["cpu"] / s["smt"]), s["rate"]))
    print(f"{'SKU':28}{'地域':14}{'vCPU':>5}{'実コア':>6}{'メモリGB':>8}{'GPU':>4}{'1時間':>9}{f'{a.hours}時間':>10}")
    for s in rows[:a.top]:
        print(f"{s['name']:28}{s['region']:14}{s['cpu']:5}{s['cpu'] // s['smt']:6}{s['mem']:8.0f}{s['gpu']:4}{s['rate']:9,.0f}{s['rate'] * a.hours * OVERHEAD:10,.0f}")
    if not rows:
        print("枠に収まるマシンがありません。")
    if lack and (a.gpu or not rows):
        print("枠が足りない系列（増やすには利用者が申請）:", ", ".join(sorted({f for _, f in lack}))[:600])
    return rows


# ---------- 手元で足りるか ----------
PREP = 10 * 60             # 借りる・準備・消すにかかる時間（秒）
PER_GB = 90                # 1GB を送る、または戻す時間（秒）。実績は 1.2GB で 105 秒
BIG = (64, 256)            # 比べる相手。実コアとメモリGB
KEEP = 3                   # 手元に残しておくメモリGB。使い切るとPC全体が遅くなる


def free_memory():
    """いま空いているメモリ（GB）。わからなければ None"""
    if os.name == "nt":
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in ("total", "avail", "pt", "pa", "vt", "va", "ve")]

        m = M(n=ctypes.sizeof(M))
        return m.avail / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    try:
        return int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text()).group(1)) / 2**20
    except (OSError, AttributeError):
        return None


def cpu_times():
    """(休み, 全体) の積算。わからなければ None"""
    if os.name == "nt":
        import ctypes
        t = [ctypes.c_ulonglong() for _ in range(3)]      # 休み、カーネル（休みを含む）、利用者
        return (t[0].value, t[1].value + t[2].value) if ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, t)) else None
    try:
        v = [int(x) for x in Path("/proc/stat").read_text().split("\n")[0].split()[1:9]]
        return v[3] + v[4], sum(v)
    except (OSError, ValueError, IndexError):
        return None


def cpu_busy(sec=2):
    a = cpu_times()
    time.sleep(sec if a else 0)
    b = cpu_times()
    return 1 - (b[0] - a[0]) / (b[1] - a[1]) if a and b and b[1] > a[1] else None


def gpus():
    """NVIDIA のGPU [(名前, 空きGB, 使用率)]。ほかのGPUは見ていない"""
    exe = shutil.which("nvidia-smi")
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.free,utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15) if exe else None
        return [(n.strip(), float(f) / 1024, float(u) / 100) for n, f, u in (x.rsplit(",", 2) for x in r.stdout.strip().splitlines())] if r and r.returncode == 0 else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def look_pc():
    return {"threads": os.cpu_count() or 1, "busy": cpu_busy(), "mem": free_memory(), "disk": shutil.disk_usage(".").free / 2**30, "gpus": gpus()}


def judge(pc, w):
    """手元のいまの空き pc と、処理に要るもの w を照らす。
    返り値: {"見立て": 借りる / 手元 / どちらもあり, "足りない": [...], "負担": [...], "注意": [...], "near": 手元の秒, "far": 借りたときの秒}"""
    lack, load, note = [], [], []
    mem, disk, busy = pc["mem"], pc["disk"], pc["busy"] or 0
    if mem is not None and w["mem"] > mem - KEEP:
        lack.append(f"メモリ: 1つに {w['mem']:g}GB 要るが、空きは {mem:.0f}GB（{KEEP}GB は残す）")
    if w["disk"] > disk * 0.9:
        lack.append(f"ディスク: {w['disk']:g}GB 要るが、空きは {disk:.0f}GB")
    room = [g for g in pc["gpus"] if g[1] >= w["vram"] and g[2] < 0.5]
    if w["gpu"] == "must" and not room:
        lack.append("GPU: 使えるものが手元にない" if not pc["gpus"] else "GPU: 空きメモリが足りないか、ほかの処理が使っている")
    if w["gpu"] != "no":
        note.append("GPU で動く処理。借りるなら plan --gpu 1 で枠を確かめる。枠がなければ、CPU のマシンで1つ試して速さを比べる")
    if busy >= 0.5:
        load.append(f"CPU: ほかの処理が {busy:.0%} を使っている")
    free = max(1, int(pc["threads"] * (1 - busy)))
    if min(w["cores"], pc["threads"]) > free:
        load.append(f"CPU: 1つに {w['cores']} スレッド要るが、空きは {free} ほど。ほかの作業と取り合いになる")
    near = far = None
    if w["one"]:
        n, total = w["count"], w["one"] * w["count"]
        fit = lambda cap: int(cap // w["mem"]) if w["mem"] else n
        near = None if lack else total / max(1, min(free // w["cores"], fit(max(0, (mem if mem is not None else 1e9) - KEEP)), n))
        if w["scales"]:              # 1つの処理が、コアの数だけ速くなる（7割と控えめに見る）
            work = total * min(1, w["cores"] / (BIG[0] * 0.7))
        else:
            work = w["one"] * -(-n // max(1, min(BIG[0] // w["cores"], fit(BIG[1]), n)))
        far = work + PREP + w["send"] * PER_GB
        if w["send"] * PER_GB > work:
            note.append("送り戻しのほうが、計算より長くかかる")
    if w["mem"] > BIG[1] * 0.9:
        note.append(f"{BIG[1]}GB のマシンでも足りない。plan --mem で大きいものを探す")
    if w["gpu"] != "no" and room:
        note.append("手元のGPUが空いている。借りるCPUのマシンとは、時間をそのまま比べられない")
        v = "手元" if not lack else "借りる"
    elif lack:
        v = "借りる"
    elif near is None:
        v = "どちらもあり"
    elif near - far < 10 * 60:        # 借りても、ほとんど早くならない
        v = "どちらもあり" if load and far < near * 1.5 else "手元"
    else:
        v = "借りる" if load or near - far >= 30 * 60 else "どちらもあり"
    return {"見立て": v, "足りない": lack, "負担": load, "注意": note, "near": near, "far": far}


HINT = """手元のPCで力が足りない処理は、Azure の高性能マシンを借りて動かせる（利用者が設定済み。月の上限と消し忘れは道具が守る）。
3Dの描画、動画の書き出し、大量のファイルの変換、シミュレーション、機械学習など、CPU・メモリ・GPU・ディスクを大きく使う処理を始める前と、手元の処理がメモリ不足で止まった・遅い・ほかの作業とPCを取り合っていると分かったときは、手元で続ける方法を考える前に azure-burst:azure-burst スキルを開く。いまの空きと処理に要るものを照らし、手元で動かすか借りるかを自分で総合的に判断する。利用者に Azure と言われるのを待たない。軽い処理では開かない。"""


def hint():
    """セッションの始めに出す案内。スキルが多いと説明文が省かれ、気づかれないため。設定のないPCでは何も出さない"""
    if (HOME / "config.json").exists():
        print(HINT)


def check(a):
    if a.one < 0 or a.count < 1 or min(a.mem, a.vram, a.disk, a.send) < 0 or (a.cores is not None and a.cores < 1):
        raise Stop("数は 0 以上、--count と --cores は 1 以上にしてください")
    pc = look_pc()
    q = lambda x, f: "不明" if x is None else f(x)
    print(f"いまの手元: {pc['threads']} スレッド（使用中 {q(pc['busy'], '{:.0%}'.format)}）、空きメモリ {q(pc['mem'], '{:.0f}GB'.format)}、空きディスク {pc['disk']:.0f}GB、"
          + ("GPU " + "、".join(f"{n}（空き {f:.0f}GB、使用中 {u:.0%}）" for n, f, u in pc["gpus"]) if pc["gpus"] else "NVIDIA のGPUなし"))
    if not (a.one or a.mem or a.disk or a.vram or a.gpu != "no"):
        return
    r = judge(pc, {**vars(a), "cores": a.cores or pc["threads"]})
    for k in ("足りない", "負担", "注意"):
        for x in r[k]:
            print(f"  {k}  {x}")
    if a.one and a.gpu == "no":
        m = lambda s: f"約 {s / 60:,.0f} 分"
        print(f"時間: 手元 {'できない' if r['near'] is None else m(r['near'])} / {BIG[0]}コアを借りる {m(r['far'])}（準備と転送こみ）")
    print("見立て:", r["見立て"])


# ---------- 接続 ----------
def keyfile(n):
    return HOME / "keys" / n


def machine(c, n):
    check_name(n)
    v = next((v for v in machines(c) if v["name"] == n), None)
    if not v:
        raise Stop(f"{n} は見つかりません（消したか、この道具で作ったものではありません）")
    return v


def check_name(n):
    if not NAME.match(n):
        raise Stop("名前は burst- で始まる小文字・数字・ハイフンにしてください（例 burst-render-1227）")


def address(c, n):
    p = az("network", "public-ip", "show", "-g", c["resource_group"], "-n", n + "PublicIP")
    if not p or (p.get("tags") or {}).get("run") != n or not p.get("ipAddress"):
        raise Stop(f"{n} の接続先がわかりません")
    return p["ipAddress"]


def ssh_opts(n):
    # 鍵の場所は相対で渡す。Git の ssh/scp は C:/ を相手の名前と読み違えるため、cwd を鍵のフォルダにする
    return ["-i", n, "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={n}.hosts", "-o", "ServerAliveInterval=20", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes"]


def ssh(ip, n, cmd, stdin=None, capture=False, timeout=None):
    """stdin はバイトで渡す（文字のままだと Windows の改行が混ざり、相手の bash が読み違える）"""
    r = subprocess.run(["ssh", *ssh_opts(n), f"{USER}@{ip}", cmd], cwd=keyfile(n).parent, capture_output=capture, timeout=timeout, **({"stdin": subprocess.DEVNULL} if stdin is None else {"input": script(stdin)}))
    if capture:
        r.stdout, r.stderr = (x.decode("utf-8", "replace") for x in (r.stdout, r.stderr))
    return r


def script(s):
    return (s.replace("\r\n", "\n").rstrip("\n") + "\n").encode("utf-8")


def scp(ip, n, src, dst, up):
    """手元の側は keys フォルダの中の仮の名前で受け渡す（パスの読み違いを避ける）"""
    a = [src, f"{USER}@{ip}:{dst}"] if up else [f"{USER}@{ip}:{src}", dst]
    r = subprocess.run(["scp", "-q", "-C", *ssh_opts(n), *a], cwd=keyfile(n).parent)
    if r.returncode:
        raise Stop("転送に失敗しました")


def my_ip():
    with urllib.request.urlopen("https://api.ipify.org", timeout=15) as r:
        ip = r.read().decode().strip()
    if not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
        raise Stop("自分の IP アドレスを確かめられませんでした")
    return ip


# ---------- 作る・消す ----------
def lock():
    """2つのセッションが同時に作って、合わせて上限を超えるのを防ぐ"""
    HOME.mkdir(parents=True, exist_ok=True)
    p = HOME / "up.lock"
    for _ in range(60):
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL))
            return p
        except FileExistsError:
            try:
                if time.time() - p.stat().st_mtime > 900:
                    p.unlink()
                    continue
            except FileNotFoundError:
                continue
            time.sleep(5)
    raise Stop("ほかのセッションがマシンを作っている途中です。少し待ってからやり直してください")


def up(c, a):
    n = a.name or "burst-" + now().astimezone().strftime("%m%d-%H%M%S")
    check_name(n)
    if not 0.25 <= a.hours <= MAX_HOURS:
        raise Stop(f"時間は 0.25〜{MAX_HOURS} にしてください")
    rate = prices(a.region, [a.size], c["currency"]).get(a.size)
    if not rate:
        raise Stop(f"{a.region} の {a.size} の料金がわかりません。わからないままでは作りません")
    g = c["resource_group"]
    lk = lock()
    try:
        b = budget(c, rate * a.hours * OVERHEAD)
        show_budget(b, c["currency"])
        guard(b)
        if a.dry_run:
            print("試し：ここまで。作っていません")
            return
        if not az("group", "exists", "-n", g):
            raise Stop(f"リソースグループ {g} がありません。利用者に確かめてから作ってください: az group create -n {g} -l {a.region}")
        if any((r.get("tags") or {}).get("run") == n for r in az("resource", "list", "-g", g) or []):
            raise Stop(f"{n} という名前はもう使われています")
        if az("provider", "show", "-n", "Microsoft.DevTestLab")["registrationState"] != "Registered":
            raise Stop("自動停止に要る Microsoft.DevTestLab が未登録です。利用者に確かめてから: az provider register -n Microsoft.DevTestLab")
        ip0 = my_ip()
        k = keyfile(n)
        k.parent.mkdir(parents=True, exist_ok=True)
        if k.exists():
            raise Stop(f"{k} がもうあります。別の名前にしてください")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "burst", "-f", n], cwd=k.parent, check=True)
        t0 = now()
        end = t0 + dt.timedelta(hours=a.hours)
        tags = [f"run={n}", f"purpose={PURPOSE}", f"rate={rate}", f"since={iso(t0)}", f"until={iso(end)}"]
        ledger({"event": "up", "at": iso(t0), "name": n, "size": a.size, "region": a.region, "rate": rate, "until": iso(end)})
        try:
            az("vm", "create", "-g", g, "-n", n, "-l", a.region, "--size", a.size, "--image", a.image, "--admin-username", USER, "--ssh-key-values", (k.parent / (n + ".pub")).as_posix(), "--public-ip-sku", "Standard",
               "--nsg-rule", "NONE", "--storage-sku", "Premium_LRS", "--os-disk-size-gb", a.disk, "--os-disk-delete-option", "Delete", "--nic-delete-option", "Delete", "--tags", *tags)
            s = az("vm", "auto-shutdown", "-g", g, "-n", n, "-l", a.region, "--time", end.strftime("%H%M"))
            if not s or s.get("status") != "Enabled" or s["dailyRecurrence"]["time"] != end.strftime("%H%M"):
                raise Stop("自動停止を付けられませんでした")
            az("network", "nsg", "rule", "create", "-g", g, "--nsg-name", n + "NSG", "-n", "ssh-me", "--priority", "1000", "--access", "Allow", "--protocol", "Tcp", "--direction", "Inbound", "--source-address-prefixes", ip0 + "/32", "--destination-port-ranges", "22")
        except BaseException as e:
            print(f"途中で失敗したので、作りかけを消します: {e}")
            down(c, n)
            raise
    finally:
        lk.unlink(missing_ok=True)
    ip = address(c, n)
    for _ in range(20):
        if ssh(ip, n, "true", capture=True).returncode == 0:
            break
        time.sleep(4)
    else:
        raise Stop(f"{n} はできましたが、つながりません。使わないなら down {n} で消してください")
    print(f"できました: {n}（{a.size}、{a.region}、1時間 {rate:,.0f}）。{local(end)} に自動で止まります。終わったら必ず: down {n}")


# 消す順番と、種類ごとの命令。汎用の az resource delete は、その地域で使えない新しい API を選んで失敗することがある
DELETE = {
    "microsoft.compute/virtualmachines": ("vm", "delete", "--yes"),
    "microsoft.network/networkinterfaces": ("network", "nic", "delete"),
    "microsoft.compute/disks": ("disk", "delete", "--yes"),
    "microsoft.network/publicipaddresses": ("network", "public-ip", "delete"),
    "microsoft.network/virtualnetworks": ("network", "vnet", "delete"),
    "microsoft.network/networksecuritygroups": ("network", "nsg", "delete"),
}
ORDER = list(DELETE)


def mine(res, n):
    """消してよいもの：両方の印がそろい、知っている種類のものだけ"""
    q = [r for r in res if (r.get("tags") or {}).get("run") == n and (r.get("tags") or {}).get("purpose") == PURPOSE and r["type"].lower() in ORDER]
    return sorted(q, key=lambda r: ORDER.index(r["type"].lower()))


def down(c, n):
    check_name(n)
    g = c["resource_group"]
    first = next((r for r in ledger() if r["event"] == "up" and r["name"] == n), None)

    def look():
        # 作った直後のマシンは resource list に出るのが遅れるので、vm list も見る
        both = (az("vm", "list", "-g", g) or []) + (az("resource", "list", "-g", g) or [])
        return mine({r["id"].lower(): r for r in both}.values(), n)

    left, why, last = look(), {}, {}
    for _ in range(3):
        for r in left:
            t = r["type"].lower()
            if r["name"] not in {x["name"] for x in look()}:
                continue                   # マシンと一緒に消えるもの（ディスクなど）
            print("消す:", r["type"].split("/")[-1], r["name"], flush=True)
            try:
                az(*DELETE[t], "--ids", r["id"], timeout=900)
            except (Stop, subprocess.TimeoutExpired) as e:
                why[r["name"]] = str(e)
                if t == ORDER[0]:          # 本体が消せないなら、残りも消せない。課金だけでも止める
                    print("マシンを消せないので、止めて課金を抑えます")
                    az("vm", "deallocate", "--ids", r["id"], ok=True)
                    break
        for _ in range(8):                 # 消えたことが一覧に出るまで、少し遅れることがある
            left = look()
            if not left or why:
                break
            time.sleep(8)
        if not left:
            break
        last, why = why, {}
        time.sleep(10)
    if left:
        raise Stop("消し残りがあります。課金が続くおそれがあるので、利用者に伝えてください: " + ", ".join(r["name"] for r in left) + "\n" + "\n".join(f"{k}: {v}" for k, v in last.items()))
    if first and not any(r["event"] == "down" and r["name"] == n for r in ledger()):
        h = min((now() - parse(first["at"])).total_seconds(), (parse(first["until"]) - parse(first["at"])).total_seconds()) / 3600
        cost = first["rate"] * h * OVERHEAD
        ledger({"event": "down", "at": iso(now()), "name": n, "cost": round(cost, 1)})
        print(f"{n} を消しました。{h * 60:.0f}分、およそ {cost:,.0f} {c['currency']}（使った時間からの計算）")
    for f in (keyfile(n), keyfile(n + ".pub"), keyfile(n + ".hosts")):
        f.unlink(missing_ok=True)
    print("この回の資源は残っていません")


# ---------- 送る・動かす・戻す ----------
def is_secret(name):
    x = name.lower()
    return x not in SECRET_OK and any(fnmatch.fnmatch(x, p) for p in SECRET)


def walk(top):
    for d, dirs, files in os.walk(top):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)      # 中に入らせない
        yield from (Path(d) / f for f in sorted(files))


def collect(paths, root):
    """送るファイルの一覧。(送る, 鍵らしいので外す)"""
    send, held = [], []
    for p in map(Path, paths):
        p = p.resolve()
        if not p.exists():
            raise Stop(f"{p} がありません")
        if root not in p.parents and p != root:
            raise Stop(f"{p} は基準のフォルダ {root} の外です。--root を指定してください")
        for f in [p] if p.is_file() else walk(p):
            (held if is_secret(f.name) else send).append(f)
    return list(dict.fromkeys(send)), held


def push(c, a):
    root = Path(a.root or os.getcwd()).resolve()
    send, held = collect(a.paths, root)
    size = sum(f.stat().st_size for f in send)
    print(f"送るもの: {len(send)} 個、{size / 1e6:,.1f} MB（基準 {root}）")
    top = {}
    for f in send:
        k = "/".join(f.relative_to(root).parts[:2])
        top[k] = top.get(k, 0) + 1
    for k, v in sorted(top.items())[:40]:
        print(f"  {k}  {v} 個")
    if held:
        print("鍵や認証情報に見えるので送らないもの:", ", ".join(str(f.relative_to(root)) for f in held[:20]))
    if a.dry_run:
        return
    if not send:
        raise Stop("送るものがありません")
    machine(c, a.name)
    ip, k = address(c, a.name), keyfile(a.name)
    t = k.parent / f"{a.name}-in.tar"
    try:
        with tarfile.open(t, "w") as z:
            for f in send:
                z.add(f, f.relative_to(root).as_posix(), recursive=False)
        t0 = time.time()
        scp(ip, a.name, t.name, "in.tar", True)
        if ssh(ip, a.name, "mkdir -p ~/work && tar xf in.tar -C ~/work && rm in.tar").returncode:
            raise Stop("マシン側で開けませんでした")
        print(f"送りました（{time.time() - t0:.0f} 秒）。場所は ~/work")
    finally:
        t.unlink(missing_ok=True)


def start(c, a):
    machine(c, a.name)
    ip = address(c, a.name)
    if ssh(ip, a.name, "test -f ~/job.pid && kill -0 $(cat ~/job.pid) 2>/dev/null").returncode == 0:
        raise Stop("前の作業がまだ動いています")
    r = ssh(ip, a.name, "rm -f ~/job.code; mkdir -p ~/work; cat > ~/job.sh; cd ~/work; nohup bash -c 'bash ~/job.sh > ~/job.log 2>&1; echo $? > ~/job.code' > /dev/null 2>&1 < /dev/null & echo $! > ~/job.pid", stdin=a.command)
    if r.returncode:
        raise Stop("始められませんでした")
    print("始めました。様子は wait、記録はマシン側の ~/job.log")


def power(c, n):
    v = az("vm", "get-instance-view", "-g", c["resource_group"], "-n", n)
    return next((s["displayStatus"] for s in v["instanceView"]["statuses"] if s["code"].startswith("PowerState/")), "不明")


def wait(c, a):
    machine(c, a.name)
    ip, t0 = address(c, a.name), time.time()
    while True:
        r = ssh(ip, a.name, "cat ~/job.code 2>/dev/null; echo ---; tail -n 5 ~/job.log", capture=True)
        code, _, tail = r.stdout.partition("---")
        if r.returncode == 0 and code.strip():
            print(tail.strip())
            print("終わりました。終了コード", code.strip())
            return int(code)
        if time.time() - t0 > a.timeout:
            if r.returncode:           # つながらない。自動停止で止まったのかもしれない
                p = power(c, a.name)
                raise Stop(f"つながりません。マシンの状態: {p}" + ("" if p == "VM running" else "。止まっています。結果はディスクに残っているので、要るなら利用者に相談し、要らなければ down してください"))
            print(tail.strip())
            print("まだ途中です")
            return 124
        time.sleep(min(20, max(1, a.timeout / 5)))


def remote_path(p):
    """Git Bash は / や ~ で始まる引数を手元の場所に書き換えるので、~/work からの相対だけを受け付ける"""
    if not re.fullmatch(r"[\w.][\w./-]*", p) or ".." in p.split("/"):
        raise Stop(f"マシン側の場所は ~/work から見た相対で書いてください（例 out）。受け取った値: {p}")


def pull(c, a):
    machine(c, a.name)
    ip, k, dst = address(c, a.name), keyfile(a.name), Path(a.local).resolve()
    remote_path(a.remote)
    r = ssh(ip, a.name, f"cd ~/work && tar cf ~/out.tar -C {a.remote} . && sha256sum ~/out.tar", capture=True)
    if r.returncode:
        raise Stop(f"まとめられませんでした: {r.stderr.strip()[-300:]}")
    t = k.parent / f"{a.name}-out.tar"
    try:
        scp(ip, a.name, "out.tar", t.name, False)
        import hashlib
        h = hashlib.sha256()
        with open(t, "rb") as f:
            while x := f.read(1 << 20):
                h.update(x)
        if h.hexdigest() != r.stdout.split()[0]:
            raise Stop("戻したファイルが壊れています。もう一度 pull してください")
        dst.mkdir(parents=True, exist_ok=True)
        with tarfile.open(t) as z:
            m = [x for x in z.getmembers() if x.isfile()]
            clash = [x.name for x in m if (dst / x.name).exists()]
            if clash and not a.overwrite:
                raise Stop(f"手元に同じ名前のファイルが {len(clash)} 個あります（例 {clash[0]}）。別のフォルダにするか --overwrite を付けてください")
            z.extractall(dst, members=m, filter="data")
        print(f"戻しました: {len(m)} 個 → {dst}")
    finally:
        t.unlink(missing_ok=True)


def status(c):
    show_budget(budget(c), c["currency"])
    v = machines(c)
    for x in v:
        g = x["tags"]
        late = "　※止まる時刻を過ぎています。down で消してください" if parse(g["until"]) < now() else ""
        print(f"借りている: {x['name']}  {x['hardwareProfile']['vmSize']}  {x['location']}  1時間 {float(g['rate']):,.0f}  {local(parse(g['until']))} に自動停止{late}")
    rest = [r for r in az("resource", "list", "-g", c["resource_group"]) or [] if (r.get("tags") or {}).get("purpose") == PURPOSE and (r["tags"].get("run") not in {x["name"] for x in v})]
    if rest:
        print("マシンのない置き忘れ:", ", ".join(sorted({r["tags"]["run"] for r in rest})), "→ down で消してください")
    if not v and not rest:
        print("借りているマシンはありません")


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    P = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    S = P.add_subparsers(dest="cmd", required=True)
    q = S.add_parser("check")
    q.add_argument("--one", type=float, default=0, help="1つにかかる秒")
    q.add_argument("--count", type=int, default=1, help="全部の数")
    q.add_argument("--cores", type=int, help="1つが使うスレッド。省くと手元の全部")
    q.add_argument("--scales", action="store_true", help="1つの処理が、コアを増やすほど速くなる")
    q.add_argument("--mem", type=float, default=0, help="1つが使うメモリGB")
    q.add_argument("--gpu", choices=("no", "helps", "must"), default="no", help="GPU は 要らない / あると速い / ないと動かない")
    q.add_argument("--vram", type=float, default=0, help="要るGPUのメモリGB")
    q.add_argument("--disk", type=float, default=0, help="途中のファイルと結果に要るディスクGB")
    q.add_argument("--send", type=float, default=0, help="送る量と戻す量の合計GB")
    S.add_parser("hint")
    S.add_parser("status")
    q = S.add_parser("plan"); q.add_argument("--cpu", type=int, default=8); q.add_argument("--mem", type=float, default=0); q.add_argument("--gpu", type=int, default=0); q.add_argument("--hours", type=float, default=1); q.add_argument("--region", action="append"); q.add_argument("--top", type=int, default=12)
    q = S.add_parser("up"); q.add_argument("--size", required=True); q.add_argument("--region", required=True); q.add_argument("--hours", type=float, required=True); q.add_argument("--name"); q.add_argument("--disk", type=int, default=64); q.add_argument("--image", default="Ubuntu2404"); q.add_argument("--dry-run", action="store_true")
    q = S.add_parser("push"); q.add_argument("name"); q.add_argument("paths", nargs="+"); q.add_argument("--root"); q.add_argument("--dry-run", action="store_true")
    for x in ("sh", "start"):
        q = S.add_parser(x); q.add_argument("name"); q.add_argument("command")
    q = S.add_parser("wait"); q.add_argument("name"); q.add_argument("--timeout", type=float, default=50)
    q = S.add_parser("pull"); q.add_argument("name"); q.add_argument("remote"); q.add_argument("local"); q.add_argument("--overwrite", action="store_true")
    q = S.add_parser("down"); q.add_argument("name")
    a = P.parse_args(argv)
    try:
        if a.cmd == "check":            # 設定も az も要らない
            check(a)
            return 0
        if a.cmd == "hint":
            hint()
            return 0
        c = load_config()
        if a.cmd == "sh":
            machine(c, a.name)
            return ssh(address(c, a.name), a.name, "mkdir -p ~/work; cd ~/work; bash -s", stdin=a.command).returncode
        r = {"status": lambda: status(c), "plan": lambda: plan(c, a), "up": lambda: up(c, a), "push": lambda: push(c, a), "start": lambda: start(c, a), "wait": lambda: wait(c, a), "pull": lambda: pull(c, a), "down": lambda: down(c, a.name)}[a.cmd]()
        return r if a.cmd == "wait" else 0
    except Stop as e:
        print(f"止めました: {e}", file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError) as e:      # 通信の失敗や時間切れ
        print(f"途中で失敗しました: {type(e).__name__}: {e}\nマシンが残っていないか status で確かめてください", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
