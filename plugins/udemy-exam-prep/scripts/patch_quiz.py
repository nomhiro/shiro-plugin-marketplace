"""quiz.csv を正本として、問題を番号で書き出し・差し替え・追加する（JSON）。

全問を作り直さずに一部を直すときや、作問・修正の担当に CSV を直接触らせたくないときに使う。
question-bank.md の行も同時に直すので、一覧と問題がずれない。

    # 担当に渡す JSON を書く（番号を省くと全問）
    python "${CLAUDE_PLUGIN_ROOT}/scripts/patch_quiz.py" export section03-mock-exam-1 .work/fix.json 12 27
    # 直した JSON を戻す（検査に落ちたら何も書かない）
    python "${CLAUDE_PLUGIN_ROOT}/scripts/patch_quiz.py" apply section03-mock-exam-1 .work/fix.json

JSON の形:
    [{"q": 3, "type": "multiple-choice", "question": "…",
      "options": [{"text": "…", "explanation": "正解です。…", "correct": true}, …],
      "overall": "…", "domain": "D1", "task": "1.1", "concept": "…", "scenario": "S1"}]

- `q` が今の問題数 + 1 なら末尾に足す。番号が飛んでいたら止まる
- quiz.csv が無いセクションでは、見出し行だけの状態から始める
- 文字は書いたまま入れる（空白などの整形はしない。`normalize_spacing.py` を使う）

**`_parts/` や `quiz.raw.csv` がある本では、差し替えは quiz.csv にだけ入る。** 混ぜ直すときは
`shuffle_options.py --adopt`（quiz.csv を正とする）か、位置だけをならす `rebalance_options.py` を使う。
`finalize_section.py` はパートから結合し直すので、差し替えを `_parts` に反映するまで止まる。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._console import safe_stdout  # noqa: E402
from scripts.check_style import check_markers  # noqa: E402
from scripts.profile import ProfileError, domain_names, load_profile  # noqa: E402
from scripts.validate_exam import BANK_FIELDS, bank_rows  # noqa: E402
from scripts.validate_quiz_csv import (  # noqa: E402
    HEADER, OPTION_PAIRS, QUESTION_TYPES, correct_indices, read_rows, write_rows,
)

HEAD_LEN = 60


class PatchError(Exception):
    pass


def row_to_item(q: int, row: list[str], bank: dict, ids: dict[str, str]) -> dict:
    """ids は { ドメインの正式名: id }。"""
    ok = set(correct_indices(row[14]))
    options = [{"text": row[o], "explanation": row[e], "correct": str(k) in ok}
               for k, (o, e) in enumerate(OPTION_PAIRS, 1) if row[o].strip()]
    return {"q": q, "type": row[1], "question": row[0], "options": options, "overall": row[15],
            "domain": ids.get(row[16], row[16]), "task": bank.get("task_statement", ""),
            "concept": bank.get("tested_concept", ""), "scenario": bank.get("scenario", "")}


def item_to_row(it: dict, profile: dict) -> list[str]:
    """1問を17カラムの行にする。形の誤りは PatchError。"""
    where = f"q{it.get('q', '?')}"
    missing = [k for k in ("q", "type", "question", "options", "overall", "domain") if not it.get(k)]
    if missing:
        raise PatchError(f"{where}: 項目が無い、または空: {', '.join(missing)}")
    names = domain_names(profile)
    if it["domain"] not in names:
        raise PatchError(f"{where}: domain {it['domain']!r} は sections.md に無い（{', '.join(names)}）")
    if it["type"] not in QUESTION_TYPES:
        raise PatchError(f"{where}: type は {' / '.join(QUESTION_TYPES)}")
    opts = it["options"]
    ok = [str(i) for i, o in enumerate(opts, 1) if o.get("correct")]
    if not 2 <= len(opts) <= len(OPTION_PAIRS) or any(not o.get("text", "").strip() for o in opts):
        raise PatchError(f"{where}: 選択肢は 2〜{len(OPTION_PAIRS)} 個で、空にしない")
    if (it["type"] == "multiple-choice") != (len(ok) == 1) or not ok or len(ok) == len(opts):
        raise PatchError(f"{where}: {it['type']} の正解が {len(ok)} 個（選択肢 {len(opts)} 個）")
    cells: list[str] = []
    for o in opts:
        cells += [o["text"], o.get("explanation", "")]
    cells += [""] * (len(OPTION_PAIRS) * 2 - len(cells))
    row = [it["question"], it["type"], *cells, ",".join(ok), it["overall"], names[it["domain"]]]
    errors, _ = check_markers([list(HEADER), row], profile.get("style") or {})
    if errors:
        raise PatchError(f"{where}: {errors[0]}")
    return row


def read_bank(path: Path, section: str) -> tuple[list[str], dict[int, tuple[str, dict]]]:
    """(全部の行, { 問題番号: (元の行, 項目) }) を返す。"""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    entries = {}
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == len(BANK_FIELDS) and cells[0] == section and cells[1].lstrip("Q").isdigit():
            entries[int(cells[1].lstrip("Q"))] = (line, dict(zip(BANK_FIELDS, cells)))
    return lines, entries


def bank_line(section: str, row: list[str], it: dict) -> str:
    clean = lambda t: " ".join(str(t).split())  # noqa: E731
    return bank_rows([{
        "section": section, "q": f"Q{it['q']}", "domain": it["domain"], "task_statement": clean(it.get("task", "")),
        "tested_concept": clean(it.get("concept", "")), "scenario": clean(it.get("scenario", "")),
        "head": clean(row[0])[:HEAD_LEN],
    }])[0]


def replace_bank(lines: list[str], old: dict[int, tuple[str, dict]], new: dict[int, str]) -> list[str]:
    """そのセクションの行を番号順に並べ直して、同じ位置に戻す。ほかの行は変えない。"""
    merged = {q: line for q, (line, _) in old.items()} | new
    rows = [merged[q] for q in sorted(merged)]
    drop = {line for line, _ in old.values()}
    out, placed = [], False
    for line in lines:
        if line in drop:
            if not placed:
                out += rows
                placed = True
            continue
        out.append(line)
    return out if placed else out + rows


def apply(section: Path, patches: list[dict], profile: dict, bank_path: Path) -> list[int]:
    quiz = section / "quiz.csv"
    rows = read_rows(quiz) if quiz.exists() else [list(HEADER)]
    name = section.name.split("-")[0]
    lines, old = read_bank(bank_path, name)
    seen: set[int] = set()
    new: dict[int, str] = {}
    for it in sorted(patches, key=lambda x: x.get("q", 0)):
        row, q = item_to_row(it, profile), it["q"]
        if q in seen:
            raise PatchError(f"q{q}: 差し替えが2つある")
        if not 1 <= q <= len(rows):
            raise PatchError(f"q{q}: 番号が飛んでいる（今 {len(rows) - 1} 問）")
        seen.add(q)
        if q == len(rows):
            rows.append(row)
        else:
            rows[q] = row
        new[q] = bank_line(name, row, it)
    # 全部を検査し終えてから書く（途中で止まって CSV と一覧がずれるのを防ぐ）
    section.mkdir(parents=True, exist_ok=True)
    write_rows(quiz, rows)
    bank_path.write_text("\n".join(replace_bank(lines, old, new)) + "\n", encoding="utf-8", newline="\n")
    return sorted(seen)


def main(argv: list[str]) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description="quiz.csv の問題を JSON で書き出し・差し替え・追加する")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export", help="JSON に書き出す")
    p.add_argument("section")
    p.add_argument("out")
    p.add_argument("numbers", nargs="*", type=int)
    p = sub.add_parser("apply", help="JSON で差し替え・追加する")
    p.add_argument("section")
    p.add_argument("patches", nargs="+")
    for p in sub.choices.values():
        p.add_argument("--sections", default="sections.md")
        p.add_argument("--bank", default="question-bank.md")
    a = ap.parse_args(argv[1:])
    section, bank = Path(a.section), Path(a.bank)
    try:
        profile = load_profile(a.sections)
        if a.cmd == "export":
            rows = read_rows(section / "quiz.csv")
            _, entries = read_bank(bank, section.name.split("-")[0])
            numbers = sorted(set(a.numbers)) or list(range(1, len(rows)))
            if bad := [q for q in numbers if not 1 <= q < len(rows)]:
                raise PatchError(f"quiz.csv に無い番号: {bad}")
            ids = {name: i for i, name in domain_names(profile).items()}
            items = [row_to_item(q, rows[q], entries.get(q, ("", {}))[1], ids) for q in numbers]
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
            print(f"OK {len(items)} 問を書き出した: {out}")
            return 0
        patches = [x for f in a.patches for x in json.loads(Path(f).read_text(encoding="utf-8-sig"))]
        done = apply(section, patches, profile, bank)
    except (PatchError, ProfileError, OSError, ValueError) as e:
        print(f"FAIL {e}（何も書いていない）")
        return 1
    print(f"OK 差し替え・追加 {len(done)} 問: {', '.join(map(str, done))}")
    if (section / "quiz.raw.csv").exists() or list((section / "_parts").glob("D*.csv")):
        print("NOTE 原本（quiz.raw.csv / _parts）には反映していない。混ぜ直すときは shuffle_options.py --adopt か rebalance_options.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
