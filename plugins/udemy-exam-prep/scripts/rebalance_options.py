"""正解の位置を均等にならす（選択肢を並べ替えるだけ。問題・解説・正解の中身は変えない）。

`shuffle_options.py` は原本（quiz.raw.csv）からシードを選んで混ぜる。こちらは原本を使わず、今の quiz.csv の
正解の位置を直接割り当てる。`patch_quiz.py` で差し替えたあとのように、原本が無い・古い本で使う。

- 単一選択: 選択肢の数が同じ問題どうしで、正解の位置を同数に近づける。同じ位置は3問まで続く
- 複数選択: 選択肢の数と正解の数が同じ問題どうしで、位置の組み合わせを散らす
- 割り当てはフォルダ名で決まるので、何度実行しても結果は同じ
- 並べ替えだけなので、`shuffle_options.py --check-drift` ではずれにならない

使い方:
    python "${CLAUDE_PLUGIN_ROOT}/scripts/rebalance_options.py" section0*/quiz.csv
    python "${CLAUDE_PLUGIN_ROOT}/scripts/rebalance_options.py" section0*/quiz.csv --check   # 今の分布を見るだけ
"""
from __future__ import annotations

import argparse
import itertools
import random
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._console import safe_stdout  # noqa: E402
from scripts.shuffle_options import row_fingerprint  # noqa: E402
from scripts.validate_quiz_csv import OPTION_PAIRS, correct_indices, read_rows, write_rows  # noqa: E402

MAX_RUN = 3
TRIES = 2000


def _shape(row: list[str]) -> tuple[int, int]:
    """(選択肢の数, 正解の数)"""
    return sum(1 for o, _ in OPTION_PAIRS if row[o].strip()), len(correct_indices(row[14]))


def _long_run(seq: list[int]) -> bool:
    return any(len(set(seq[i:i + MAX_RUN + 1])) == 1 for i in range(len(seq) - MAX_RUN))


def place(row: list[str], where: tuple[int, ...]) -> list[str]:
    """正解を where（0 始まり）の位置に置く。正解どうし・誤答どうしの順は保つ。"""
    ok = set(correct_indices(row[14]))
    pairs = [(row[o], row[e], str(k) in ok) for k, (o, e) in enumerate(OPTION_PAIRS, 1) if row[o].strip()]
    good = iter([p for p in pairs if p[2]])
    bad = iter([p for p in pairs if not p[2]])
    new = list(row)
    for k in range(len(pairs)):
        o, e = OPTION_PAIRS[k]
        new[o], new[e], _ = next(good) if k in where else next(bad)
    new[14] = ",".join(str(k + 1) for k in sorted(where))
    return new


def assign(rows: list[list[str]], seed: str) -> list[tuple[int, ...]]:
    """1行ごとの、正解を置く位置。"""
    rng = random.Random(seed)
    groups: dict[tuple[int, int], list[int]] = {}
    for i, r in enumerate(rows):
        groups.setdefault(_shape(r), []).append(i)
    where: dict[int, tuple[int, ...]] = {}
    for (n, k), idx in sorted(groups.items()):
        if k == 1:
            order = [i % n for i in range(len(idx))]
            for _ in range(TRIES):
                rng.shuffle(order)
                if not _long_run(order):
                    break
            picks = [(p,) for p in order]
        else:
            combos = list(itertools.combinations(range(n), k))
            best = None
            for _ in range(TRIES):
                pool = [c for _ in range(len(idx) // len(combos) + 1) for c in rng.sample(combos, len(combos))]
                cand = pool[:len(idx)]
                count = Counter(p for c in cand for p in c)
                score = max(count[p] for p in range(n)) - min(count[p] for p in range(n))
                if best is None or score < best[0]:
                    best = (score, cand)
                if score == 0:
                    break
            picks = best[1]
        where.update(zip(idx, picks))
    return [where[i] for i in range(len(rows))]


def distribution(rows: list[list[str]]) -> str:
    out = []
    for qtype, label in (("multiple-choice", "単一"), ("multi-select", "複数")):
        part = [r for r in rows if r[1] == qtype]
        if part:
            n = max(_shape(r)[0] for r in part)
            c = Counter(int(x) for r in part for x in correct_indices(r[14]))
            out.append(f"{label} " + "/".join(str(c[p]) for p in range(1, n + 1)))
    return " ".join(out)


def rebalance(path: Path, check: bool = False) -> tuple[str, str]:
    rows = read_rows(path)
    body = rows[1:]
    before = distribution(body)
    if check:
        return before, before
    new = [place(r, w) for r, w in zip(body, assign(body, path.parent.name))]
    if [row_fingerprint(r) for r in new] != [row_fingerprint(r) for r in body]:
        raise RuntimeError(f"{path}: 並べ替えで中身が変わる（書いていない）")
    write_rows(path, [rows[0]] + new)
    return before, distribution(new)


def main(argv: list[str]) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description="正解の位置を均等にならす")
    ap.add_argument("csv_paths", nargs="+")
    ap.add_argument("--check", action="store_true", help="今の分布を出すだけで書き込まない")
    a = ap.parse_args(argv[1:])
    for p in map(Path, a.csv_paths):
        before, after = rebalance(p, a.check)
        print(f"CHECK {p}: {before}" if a.check else f"OK {p}: {before} → {after}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
