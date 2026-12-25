"""点検（解き直し・前提の点検など）の指摘を台帳に集め、処理が決まっていない重い指摘を残さない。

点検の結果は回・本・担当ごとに別の JSON に散らばる。直す側が一覧を目で追うと、
重い指摘を1件だけ飛ばしたまま次へ進んでしまう。

> 実績: 6本300問の改訂で、「正解が2つに読める」という指摘が1件、直しも見送りもされないまま
> 公開の直前まで残っていた。解き直しの回答は正解と一致していたので、採点では見つからなかった。

    # 1. 指摘を集める（同じ指摘は重ねない。何度実行してもよい）
    python "${CLAUDE_PLUGIN_ROOT}/scripts/review_ledger.py" add section0*/quiz.csv --from .work/review/r1/*.json
    # 2. 1件ずつ処理を書く（fixed = 直した / kept = 残した。理由は必須）
    python "${CLAUDE_PLUGIN_ROOT}/scripts/review_ledger.py" set 12 fixed "誤答2を別の手段に替えた"
    python "${CLAUDE_PLUGIN_ROOT}/scripts/review_ledger.py" set 13 fixed "漏らしていた側の選択肢を直した" --in 3-5
    python "${CLAUDE_PLUGIN_ROOT}/scripts/review_ledger.py" set 14 kept "公式の用語なので変えない"
    # 3. 公開・報告の前に確かめる（重い指摘が未処理なら FAIL）
    python "${CLAUDE_PLUGIN_ROOT}/scripts/review_ledger.py" check section0*/quiz.csv

台帳は .work/review/ledger.json（--ledger で変える）。

`check` が FAIL にするもの:
- 重い指摘に処理が書かれていない
- 「直した」とあるのに、集めた時点から問題が変わっていない（選択肢の並べ替えは変更とみなさない）
- 指摘の番号が quiz.csv に無い

重い指摘 = 回答の不一致、blind-solver の giveaway 以外、premise-reviewer の high / mid。
軽い指摘は件数だけを出す（処理は書かなくてよい）。

問題を差し替えて番号がずれるときは、その前に `check` を通しておく（番号で問題を特定しているため）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._console import safe_stdout  # noqa: E402
from scripts.export_for_review import load, options  # noqa: E402
from scripts.validate_quiz_csv import correct_indices  # noqa: E402

DEFAULT_LEDGER = ".work/review/ledger.json"
LIGHT_KINDS = ("giveaway",)
ACTIONS = ("fixed", "kept")


def content_hash(row: list[str]) -> str:
    """問題の中身の印。選択肢の並べ替えだけでは変わらない。"""
    ok = set(correct_indices(row[14]))
    opts = sorted((o, e, str(k) in ok) for k, o, e in options(row))
    return hashlib.sha256(json.dumps([row[0].strip(), opts, row[15].strip()], ensure_ascii=False)
                          .encode("utf-8")).hexdigest()[:16]


def shape_error(e: dict) -> str | None:
    """3つの担当のどの出力の形でもなければ、足りないところを返す。

    読めない形を受け付けると、指摘が書いてあっても「0件」に見える。
    """
    if "strength" in e and "answer" in e:                    # commonsense-solver
        return None
    if "severity" in e:                                      # premise-reviewer
        lack = [k for k in ("kind", "why") if not e.get(k)]
        if e["severity"] not in ("high", "mid", "low"):
            lack.append("severity（high / mid / low）")
    elif "answer" in e and isinstance(e.get("flags"), list):  # blind-solver
        lack = sorted({k for f in e["flags"] for k in ("kind", "why") if not (isinstance(f, dict) and f.get(k))})
    else:
        return f"担当の出力の形ではない（項目: {', '.join(map(str, e))}）"
    return f"{'・'.join(lack)} が無い" if lack else None


def findings(entries: list[dict], items: dict) -> list[dict]:
    """1つの結果ファイルから指摘を取り出す。blind-solver / premise-reviewer のどちらの形でもよい。"""
    out = []
    for e in entries:
        qid = str(e.get("id"))
        if "answer" in e and qid in items and "strength" not in e:     # strength があるのは常識だけで解く担当
            raw = e["answer"]
            got = sorted(str(x) for x in (raw if isinstance(raw, list) else [raw]))
            want = sorted(correct_indices(items[qid][1][14]))
            if got != want:
                out.append({"id": qid, "kind": "mismatch", "heavy": True,
                            "why": f"回答 {','.join(got)} / 正解 {','.join(want)}（集めた時点の番号）"})
        for f in e.get("flags") or []:
            out.append({"id": qid, "kind": f.get("kind", "?"), "heavy": f.get("kind") not in LIGHT_KINDS,
                        "why": f.get("why", "")})
        if "severity" in e:
            out.append({"id": qid, "kind": e.get("kind", "?"), "heavy": e["severity"] in ("high", "mid"),
                        "why": e.get("why", "")})
    return out


def add(ledger: list[dict], found: list[dict], source: str, run: int) -> int:
    seen = {(x["id"], x["kind"], x["why"], x["source"]) for x in ledger}
    n = 0
    for f in found:
        if (f["id"], f["kind"], f["why"], source) in seen:
            continue
        ledger.append({"no": len(ledger) + 1, **f, "source": source, "run": run, "action": "", "note": ""})
        n += 1
    return n


def check(ledger: list[dict], items: dict, runs: list[dict[str, str]]) -> list[str]:
    """runs は add を実行した回ごとの { 問題番号: そのときの中身の印 }。"""
    out = []
    for x in ledger:
        head = f"{x['no']}: {x['id']} {x['kind']}"
        if x["heavy"] and x["id"] not in items:
            out.append(f"{head}: quiz.csv に無い番号")
        elif x["heavy"] and x["action"] not in ACTIONS:
            out.append(f"{head}: 処理が書かれていない - {x['why'][:80]}")
        elif x["action"] == "fixed":
            target = x.get("in") or x["id"]
            before = runs[x["run"]].get(target)
            if target not in items:
                out.append(f"{head}: 直した先 {target} が quiz.csv に無い")
            elif before and content_hash(items[target][1]) == before:
                out.append(f"{head}: 「直した」とあるが {target} は変わっていない")
    return out


def read_ledger(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"runs": [], "findings": []}


def write_ledger(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description="点検の指摘の台帳")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add", help="結果の JSON から指摘を集める")
    p.add_argument("targets", nargs="+", help="quiz.csv（点検に渡した版）")
    p.add_argument("--from", dest="sources", nargs="+", required=True, metavar="JSON")
    p = sub.add_parser("set", help="1件の処理を書く")
    p.add_argument("no", type=int)
    p.add_argument("action", choices=ACTIONS)
    p.add_argument("note")
    p.add_argument("--in", dest="where", help="直したのが別の問題のとき、その番号（例: 3-5）")
    p = sub.add_parser("check", help="未処理の重い指摘があれば FAIL")
    p.add_argument("targets", nargs="+", help="quiz.csv（直したあとの版）")
    for p in sub.choices.values():
        p.add_argument("--ledger", default=DEFAULT_LEDGER)
    a = ap.parse_args(argv[1:])
    path = Path(a.ledger)
    data = read_ledger(path)

    if a.cmd == "set":
        hit = [x for x in data["findings"] if x["no"] == a.no]
        if not hit or not a.note.strip():
            print(f"FAIL {'理由が空' if hit else f'番号 {a.no} が台帳に無い'}")
            return 2
        hit[0].update(action=a.action, note=a.note.strip())
        hit[0].pop("in", None)
        if a.where:
            hit[0]["in"] = a.where
        write_ledger(path, data)
        print(f"OK {a.no}: {hit[0]['id']} {hit[0]['kind']} → {a.action}")
        return 0

    try:
        items = load(a.targets)
    except ValueError as e:
        print(f"FAIL {e}")
        return 2
    if a.cmd == "add":
        loaded = []
        for f in map(Path, a.sources):
            if f.resolve() == path.resolve():
                continue
            entries = json.loads(f.read_text(encoding="utf-8-sig"))
            # 番号が読めないファイルを受け付けると、指摘があっても「0件」に見える
            bad = [e for e in entries if str(e.get("id")) not in items]
            if bad:
                print(f"FAIL {f}: quiz.csv に無い番号が {len(bad)} 件（例: {bad[0].get('id')!r}。"
                      "id は 3-12 の形で書く）。台帳は変えていない")
                return 2
            for e in entries:
                if error := shape_error(e):
                    print(f"FAIL {f}: {e['id']}: {error}。台帳は変えていない")
                    return 2
            loaded.append((f, findings(entries, items)))
        data["runs"].append({qid: content_hash(row) for qid, (_, row) in items.items()})
        for src, found in loaded:
            print(f"{src}: 指摘 {len(found)} 件 / 台帳に追加 "
                  f"{add(data['findings'], found, src.as_posix(), len(data['runs']) - 1)} 件")
        write_ledger(path, data)
        return 0

    if not data["findings"] and not path.exists():
        print(f"FAIL 台帳が無い: {path}")
        return 2
    problems = check(data["findings"], items, data["runs"])
    for x in problems:
        print(f"  - {x}")
    heavy = [x for x in data["findings"] if x["heavy"]]
    count = {k: sum(x["action"] == k for x in heavy) for k in ACTIONS}
    print(f"{'FAIL' if problems else 'OK'} 重い指摘 {len(heavy)} 件（直した {count['fixed']} / 残した {count['kept']}）"
          f" / 軽い指摘 {len(data['findings']) - len(heavy)} 件")
    for x in heavy:
        if x["action"] == "kept":
            print(f"  残した {x['no']}: {x['id']} {x['kind']} - {x['note']}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
