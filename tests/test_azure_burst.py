import datetime as dt
import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "azure-burst"
_s = importlib.util.spec_from_file_location("burst", PLUGIN / "scripts" / "burst.py")
burst = importlib.util.module_from_spec(_s)
_s.loader.exec_module(burst)
T = dt.datetime(2026, 12, 27, 12, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(burst, "HOME", tmp_path / "home")
    monkeypatch.setattr(burst, "now", lambda: T)
    monkeypatch.setattr(burst.subprocess, "run", lambda *a, **k: pytest.fail("検査で外のコマンドを呼んだ"))
    return tmp_path / "home"


def config(home, **k):
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.json").write_text(json.dumps({"monthly_limit": 1000, "resource_group": "rg", **k}), encoding="utf-8")


def test_no_config_means_no_machine():
    with pytest.raises(burst.Stop, match="設定がありません"):
        burst.load_config()


@pytest.mark.parametrize("bad", [{"monthly_limit": 0}, {"monthly_limit": None}, {"resource_group": ""}, {"margin": 1}])
def test_broken_config_is_refused(home, bad):
    config(home, **bad)
    with pytest.raises(burst.Stop):
        burst.load_config()


def test_forecast_adds_daily_use_and_machines():
    # 12/27 12:00 は残り 4.5 日。定常の費用は1日 100
    assert burst.forecast(2650, 100, T) == pytest.approx(3100)
    assert burst.forecast(2650, 100, T, committed=10, unbilled=20, new=30) == pytest.approx(3160)


def use(**k):
    """n日前の費用から、日付ごとの費用を作る"""
    return {name: {(T - dt.timedelta(days=n)).strftime("%Y%m%d"): c for n, c in v.items()} for name, v in k.items()}


def test_money_already_spent_does_not_repeat_every_day():
    # 月の最初の日に大きく使っても、残りの日数は掛けない
    t = dt.datetime(2027, 1, 2, 0, tzinfo=dt.timezone.utc)
    assert burst.forecast(8000, 750, t) == pytest.approx(8000 + 750 * 30)


def test_steady_cost_ignores_a_single_day_but_keeps_what_runs_every_day():
    d = use(vm={n: 400 for n in range(1, 15)}, once={1: 12000}, old={9: 5000, 10: 5000})
    assert burst.steady(d, T) == {"vm": 400}


def test_steady_cost_follows_a_recent_rise_and_ignores_today():
    d = use(new={0: 9, 1: 300, 2: 300}, up={n: 900 if n <= 3 else 100 for n in range(1, 15)}, today={0: 700})
    assert burst.steady(d, T) == {"new": 300, "up": 900}


def test_days_are_split_by_resource_without_the_rented_machines():
    p = {"columns": [{"name": "Cost"}, {"name": "UsageDate"}, {"name": "ResourceId"}, {"name": "Currency"}],
         "rows": [[5, 20261226, "/subscriptions/x/resourceGroups/A/vm", "JPY"], [2, 20261226, "/subscriptions/x/resourcegroups/a/vm", "JPY"],
                  [99, 20261226, "/subscriptions/x/resourceGroups/RG/burst-t", "JPY"], [3, 20261226, "/subscriptions/x/resourceGroups/rg2/vm", "JPY"]]}
    assert burst.split_days(p, "JPY", "rg") == {"/subscriptions/x/resourcegroups/a/vm": {"20261226": 7}, "/subscriptions/x/resourcegroups/rg2/vm": {"20261226": 3}}
    with pytest.raises(burst.Stop, match="通貨"):
        burst.split_days(p, "USD", "rg")


def test_steady_cost_can_stop_a_new_machine(home, monkeypatch):
    config(home, monthly_limit=1000)
    monkeypatch.setattr(burst, "month_costs", lambda c: (100, 0))
    monkeypatch.setattr(burst, "machines", lambda c: [])
    monkeypatch.setattr(burst, "daily_costs", lambda c, g: use(vm={n: 200 for n in range(1, 15)}))
    b = burst.budget(burst.load_config())
    assert b["定常の1日"] == 200 and b["月末の見込み"] == pytest.approx(1000)
    with pytest.raises(burst.Stop, match="作りません"):
        burst.guard(b)


def test_guard_stops_at_the_line_below_the_limit():
    b = {"月末の見込み": 900, "使ってよい線": 900, "上限": 1000}
    burst.guard(b)
    with pytest.raises(burst.Stop, match="作りません"):
        burst.guard({**b, "月末の見込み": 901})


def test_running_machines_are_counted_to_their_stop_time():
    v = [{"tags": {"rate": "700", "since": "2026-12-27T10:00:00Z", "until": "2026-12-27T14:00:00Z"}}]
    assert burst.committed_cost(v, T) == pytest.approx(700 * 4 * burst.OVERHEAD)


def test_only_recent_ended_machines_wait_for_billing():
    rows = [{"event": "down", "at": "2026-12-27T00:00:00Z", "cost": 300}, {"event": "down", "at": "2026-12-20T00:00:00Z", "cost": 999}, {"event": "up", "at": "2026-12-27T00:00:00Z", "rate": 5}]
    assert burst.recent_unbilled(rows, T) == 300


def test_unreadable_cost_stops(monkeypatch):
    monkeypatch.setattr(burst, "az", lambda *a, **k: {"id": "x"} if a[0] == "account" else None)
    monkeypatch.setattr(burst.time, "sleep", lambda s: None)
    with pytest.raises(burst.Stop, match="読めませんでした"):
        burst.month_costs("JPY")
    with pytest.raises(burst.Stop, match="読めませんでした"):
        burst.daily_costs("JPY", "rg")


def test_partly_read_cost_stops(monkeypatch):
    monkeypatch.setattr(burst, "az", lambda *a, **k: {"id": "x"} if a[0] == "account" else {"properties": {"nextLink": "x", "columns": [], "rows": []}})
    with pytest.raises(burst.Stop, match="全部は読めません"):
        burst.daily_costs("JPY", "rg")


def test_months_are_split_and_currency_is_checked():
    p = {"columns": [{"name": "Cost"}, {"name": "BillingMonth"}, {"name": "Currency"}], "rows": [[10, "2026-11-01T00:00:00", "JPY"], [7, "2026-12-01T00:00:00", "JPY"]]}
    assert burst.split_months(p, "JPY", T) == (7, 10)
    with pytest.raises(burst.Stop, match="通貨"):
        burst.split_months(p, "USD", T)


def res(type_, **tags):
    return {"type": type_, "name": type_, "id": type_, "tags": tags}


def test_down_only_touches_its_own_tagged_resources():
    n, P = "burst-a", burst.PURPOSE
    own = [res("Microsoft.Network/virtualNetworks", run=n, purpose=P), res("Microsoft.Compute/virtualMachines", run=n, purpose=P)]
    others = [res("Microsoft.Compute/virtualMachines", run="burst-ab", purpose=P), res("Microsoft.Compute/disks", run=n), res("Microsoft.Compute/disks", purpose=P), {**res("Microsoft.Compute/disks"), "tags": None}, res("Microsoft.Sql/servers", run=n, purpose=P)]
    assert [r["type"].split("/")[1] for r in burst.mine(own + others, n)] == ["virtualMachines", "virtualNetworks"]


class Cloud:
    """消えるまで一覧に残る、にせの Azure。lag は消したあとも一覧に出続ける回数"""

    def __init__(self, items, lag=0, broken=()):
        self.items, self.lag, self.broken, self.calls = {r["id"]: (r, None) for r in items}, lag, broken, []

    def __call__(self, *a, **k):
        if a[:2] == ("resource", "list"):
            self.items = {i: (r, n if n is None else n - 1) for i, (r, n) in self.items.items() if n is None or n > 0}
            return [r for r, _ in self.items.values()]
        if a[:2] == ("vm", "list"):
            return [r for r, _ in self.items.values() if r["type"].endswith("virtualMachines")]
        self.calls.append(a[:2])
        i = a[a.index("--ids") + 1]
        if "delete" in a:
            if i in self.broken:
                raise burst.Stop("消せない理由")
            self.items[i] = (self.items[i][0], self.lag)


def test_down_waits_for_the_list(home, monkeypatch):
    config(home)
    cloud = Cloud([res("Microsoft.Compute/virtualMachines", run="burst-t", purpose=burst.PURPOSE)], lag=3)
    monkeypatch.setattr(burst.time, "sleep", lambda s: None)
    monkeypatch.setattr(burst, "az", cloud)
    burst.down(burst.load_config(), "burst-t")
    assert cloud.calls == [("vm", "delete")]


def test_down_sees_a_new_machine_that_the_resource_list_lacks(home, monkeypatch):
    config(home)
    cloud = Cloud([res("Microsoft.Compute/virtualMachines", run="burst-t", purpose=burst.PURPOSE)])
    monkeypatch.setattr(burst.time, "sleep", lambda s: None)
    monkeypatch.setattr(burst, "az", lambda *a, **k: cloud(*a, **k) if a[0] == "vm" else (cloud(*a, **k), [])[1])
    burst.down(burst.load_config(), "burst-t")
    assert cloud.calls == [("vm", "delete")]


def test_unreadable_machine_list_is_not_zero_machines(home, monkeypatch):
    config(home)

    def az(*a, ok=False, **k):
        if ok:
            return None
        raise burst.Stop("読めない")

    monkeypatch.setattr(burst, "az", az)
    monkeypatch.setattr(burst, "month_costs", lambda c: (0, 0))
    monkeypatch.setattr(burst, "daily_costs", lambda c, g: {})
    with pytest.raises(burst.Stop):
        burst.budget(burst.load_config())


def test_down_reports_why_and_stops_the_machine(home, monkeypatch, capsys):
    config(home)
    P = {"run": "burst-t", "purpose": burst.PURPOSE}
    vm, ip = res("Microsoft.Compute/virtualMachines", **P), res("Microsoft.Network/publicIPAddresses", **P)
    cloud = Cloud([vm, ip], broken=(vm["id"],))
    monkeypatch.setattr(burst.time, "sleep", lambda s: None)
    monkeypatch.setattr(burst, "az", cloud)
    assert burst.main(["down", "burst-t"]) == 2
    e = capsys.readouterr().err
    assert "消し残り" in e and "消せない理由" in e and ("vm", "deallocate") in cloud.calls
    assert burst.ledger() == []                       # 消せていないのに、消したことにしない


def test_script_never_deletes_a_resource_group():
    s = (PLUGIN / "scripts" / "burst.py").read_text(encoding="utf-8")
    assert not re.search(r'"group",\s*"delete"', s) and "az group delete" not in s


@pytest.mark.parametrize("n", ["x", "burst-", "burst-A", "burst-a;b", "burst-a b", "prod-vm", "burst-a-"])
def test_bad_names(n):
    with pytest.raises(burst.Stop):
        burst.check_name(n)


@pytest.mark.parametrize("n,x", [(".env", 1), (".env.example", 0), ("prod.env", 1), ("id_ed25519", 1), ("a.PEM", 1), ("credentials.json", 1), ("scene.blend", 0), ("keyframes.json", 0), ("my_secret.txt", 1)])
def test_secret_names(n, x):
    assert burst.is_secret(n) == bool(x)


def test_collect_holds_back_secrets_and_skips_private_folders(tmp_path):
    r = tmp_path / "p"
    for f in ("a.py", ".env", ".git/config", "node_modules/x.js", "sub/b.bin"):
        (r / f).parent.mkdir(parents=True, exist_ok=True)
        (r / f).write_text("x")
    send, held = burst.collect([r], r.resolve())
    assert [f.name for f in send] == ["a.py", "b.bin"] and [f.name for f in held] == [".env"]
    with pytest.raises(burst.Stop, match="外です"):
        burst.collect([tmp_path], r.resolve())


@pytest.mark.parametrize("p,ok", [("out", 1), ("a/b-1.d", 1), (".", 1), ("/home/burst/out", 0), ("~/work/out", 0), ("C:/Program Files/Git/out", 0), ("../x", 0), ("-rf", 0), ("a;b", 0)])
def test_remote_path_is_relative(p, ok):
    if ok:
        return burst.remote_path(p)
    with pytest.raises(burst.Stop, match="相対"):
        burst.remote_path(p)


def test_wait_tells_when_the_machine_has_stopped(home, monkeypatch, capsys):
    config(home)
    lost = type("R", (), {"returncode": 255, "stdout": "", "stderr": "timed out"})
    monkeypatch.setattr(burst, "machine", lambda c, n: {})
    monkeypatch.setattr(burst, "address", lambda c, n: "203.0.113.1")
    monkeypatch.setattr(burst, "ssh", lambda *a, **k: lost)
    monkeypatch.setattr(burst, "az", lambda *a, **k: {"instanceView": {"statuses": [{"code": "PowerState/deallocated", "displayStatus": "VM deallocated"}]}})
    assert burst.main(["wait", "burst-t", "--timeout", "-1"]) == 2
    assert "VM deallocated" in capsys.readouterr().err


PC = {"threads": 20, "busy": 0.1, "mem": 20, "disk": 200, "gpus": []}
GPU = [("RTX", 12, 0.0)]


@pytest.mark.parametrize("why,pc,work,view", [
    ("空いているPCで短い処理", {}, dict(one=5, count=20, cores=1), "手元"),
    ("短くても、メモリが足りない", {"mem": 5}, dict(one=60, count=1, cores=4, mem=8), "借りる"),
    ("ディスクが足りない", {"disk": 10}, dict(one=60, disk=50), "借りる"),
    ("長く、並べて速くなる", {}, dict(one=60, count=221, cores=10, mem=4), "借りる"),
    ("1つのコアの長い処理は速くならない", {}, dict(one=7200, cores=1), "手元"),
    ("1つの処理がコアの数だけ速くなる", {}, dict(one=7200, cores=20, scales=True), "借りる"),
    ("差が小さく、PCも空いている", {}, dict(one=60, count=18, cores=10), "手元"),
    ("同じ処理でも、PCがふさがっていれば別", {"busy": 0.8}, dict(one=60, count=18, cores=10), "どちらもあり"),
    ("GPUがないと動かない", {}, dict(one=60, gpu="must"), "借りる"),
    ("手元のGPUが空いている", {"gpus": GPU}, dict(one=60, count=500, gpu="must", vram=8), "手元"),
    ("GPUのメモリが足りない", {"gpus": GPU}, dict(one=60, gpu="must", vram=24), "借りる"),
    ("送る量が多く、割に合わない", {}, dict(one=60, count=60, cores=10, send=40), "手元"),
])
def test_judge_looks_at_everything(why, pc, work, view):
    w = {"one": 0, "count": 1, "cores": 20, "scales": False, "mem": 0, "gpu": "no", "vram": 0, "disk": 0, "send": 0, **work}
    r = burst.judge({**PC, **pc}, w)
    assert r["見立て"] == view, (why, r)


def test_check_needs_no_config_and_no_cloud(monkeypatch, capsys):
    monkeypatch.setattr(burst, "look_pc", lambda: PC)
    assert burst.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "いまの手元" in out and "見立て" not in out          # 空きだけ
    assert burst.main(["check", "--one", "1"]) == 0
    assert "見立て: 手元" in capsys.readouterr().out
    assert burst.main(["check", "--count", "0"]) == 2


def test_hint_only_speaks_when_set_up(home, capsys):
    assert burst.main(["hint"]) == 0 and capsys.readouterr().out == ""
    config(home)
    assert burst.main(["hint"]) == 0 and "azure-burst:azure-burst" in capsys.readouterr().out
    h = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert "${CLAUDE_PLUGIN_ROOT}/scripts/burst.py" in h and h.endswith(" hint")


def sku(name, cpu, **k):
    return {"name": name, "family": "f", "cpu": cpu, "mem": cpu * 4, "gpu": 0, "smt": 1, "arch": "x64", "gen": "V1,V2", "blocked": False, **k}


def test_pick_respects_quota_and_restrictions():
    a = [sku("ok", 64), sku("big", 128), sku("arm", 64, arch="Arm64"), sku("no", 64, blocked=True), sku("gpu", 64, gpu=1), sku("nq", 64, family="g")]
    ok, short = burst.pick(a, {"f": 100, "cores": 64}, 64, 0, 0)
    assert [s["name"] for s in ok] == ["ok"] and [s["name"] for s in short] == ["nq"]
    ok, _ = burst.pick(a, {"f": 100, "cores": 63}, 64, 0, 0)       # 地域全体の枠が足りない
    assert ok == []


@pytest.mark.parametrize("name,ok", [("F64as v6", 1), ("F64as v6 Spot", 0), ("D2 Low Priority", 0)])
def test_only_plain_linux_prices(name, ok):
    x = {"productName": "Virtual Machines Fasv6 Series", "skuName": name, "meterName": name, "retailPrice": 1.0}
    assert burst.linux_price(x) == bool(ok) and not burst.linux_price({**x, "productName": x["productName"] + " Windows"})


def test_az_refuses_characters_cmd_would_interpret(monkeypatch):
    monkeypatch.setattr(burst.shutil, "which", lambda x: "az")
    with pytest.raises(burst.Stop, match="使えない文字"):
        burst.az("rest", "--url", "https://x?a=1&b=2")


def test_script_is_sent_with_unix_newlines():
    assert burst.script("a\r\nexit 3\r\n") == b"a\nexit 3\n"


def test_failed_auto_shutdown_removes_the_machine(home, monkeypatch):
    config(home)
    gone = []

    def az(*a, **k):
        if a[:2] == ("vm", "auto-shutdown"):
            return {"status": "Disabled"}
        return {"registrationState": "Registered"} if a[0] == "provider" else True if a[0] == "group" else [] if a[0] == "resource" else {}

    monkeypatch.setattr(burst, "az", az)
    monkeypatch.setattr(burst, "prices", lambda *a: {"S": 10})
    monkeypatch.setattr(burst, "month_costs", lambda c: (0, 0))
    monkeypatch.setattr(burst, "daily_costs", lambda c, g: {})
    monkeypatch.setattr(burst, "machines", lambda c: [])
    monkeypatch.setattr(burst, "my_ip", lambda: "203.0.113.1")
    monkeypatch.setattr(burst, "down", lambda c, n: gone.append(n))
    monkeypatch.setattr(burst.subprocess, "run", lambda *a, **k: None)
    assert burst.main(["up", "--size", "S", "--region", "r", "--hours", "1", "--name", "burst-t"]) == 2
    assert gone == ["burst-t"] and not (home / "up.lock").exists()


def test_auto_shutdown_uses_the_region_of_the_machine(home, monkeypatch):
    """渡さないと、リソースグループの地域で作ろうとして、ほかの地域では失敗する"""
    config(home)
    calls = []

    def az(*a, **k):
        if a[:2] == ("vm", "auto-shutdown"):
            calls.append(a)
            return {"status": "Disabled"}      # 地域だけを見るので、ここで終わらせる
        return {"registrationState": "Registered"} if a[0] == "provider" else True if a[0] == "group" else [] if a[0] == "resource" else {}

    monkeypatch.setattr(burst, "az", az)
    monkeypatch.setattr(burst, "prices", lambda *a: {"S": 10})
    monkeypatch.setattr(burst, "month_costs", lambda c: (0, 0))
    monkeypatch.setattr(burst, "daily_costs", lambda c, g: {})
    monkeypatch.setattr(burst, "machines", lambda c: [])
    monkeypatch.setattr(burst, "my_ip", lambda: "203.0.113.1")
    monkeypatch.setattr(burst, "down", lambda c, n: None)
    monkeypatch.setattr(burst.subprocess, "run", lambda *a, **k: None)
    burst.main(["up", "--size", "S", "--region", "japaneast", "--hours", "1", "--name", "burst-t"])
    assert len(calls) == 1 and "-l" in calls[0] and calls[0][calls[0].index("-l") + 1] == "japaneast"


def test_over_budget_creates_nothing(home, monkeypatch):
    config(home, monthly_limit=100)
    monkeypatch.setattr(burst, "az", lambda *a, **k: pytest.fail(f"作ろうとした {a}"))
    monkeypatch.setattr(burst, "prices", lambda *a: {"S": 1000})
    monkeypatch.setattr(burst, "month_costs", lambda c: (0, 0))
    monkeypatch.setattr(burst, "daily_costs", lambda c, g: {})
    monkeypatch.setattr(burst, "machines", lambda c: [])
    assert burst.main(["up", "--size", "S", "--region", "r", "--hours", "1", "--name", "burst-t"]) == 2


def test_manifests_and_skill():
    e = next(x for x in json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["plugins"] if x["name"] == "azure-burst")
    p = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert e["version"] == p["version"] and e["source"] == "./plugins/azure-burst"
    t = (PLUGIN / "skills" / "azure-burst" / "SKILL.md").read_text(encoding="utf-8")
    assert re.search(r"^name: azure-burst$", t, re.M) and re.search(r"^description: \S+", t, re.M)
    for r in re.findall(r"references/[\w.-]+\.md", t):
        assert (PLUGIN / "skills" / "azure-burst" / r).exists(), r


def test_public_repo_has_no_private_details():
    """公開のリポジトリなので、契約の番号・利用者の上限・接続先を書かない"""
    mine = Path.home() / ".claude" / "azure-burst" / "config.json"      # このPCに設定があれば、その値も探す
    c = json.loads(mine.read_text(encoding="utf-8")) if mine.exists() else {}
    private = [str(c[k]) for k in ("monthly_limit", "resource_group") if c.get(k)]
    for f in [*PLUGIN.rglob("*"), Path(__file__)]:
        if f.is_file() and "__pycache__" not in f.parts:
            s = f.read_text(encoding="utf-8")
            assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-", s), f
            assert not [v for v in private if v in s], f
