"""講座ごとの作問の決まりを検査する（極端な語・時期の表現・字数・選択数の明示・語の一致）。

形式・文体・出典・長さの偏りは、ほかの検査（validate_quiz_csv / check_style / check_sources /
check_option_balance）が見る。ここでは、それらに無いものだけを見る。

| 検査 | 内容 |
|---|---|
| 極端な語 | 誤答に「すべて」「必ず」「一切」などがあり、読むだけで外せる |
| 時期の表現 | 「2025年4月」「アップデート後」「新しく追加された」など、版や時期に触れている |
| 選択数の明示 | multi-select の問題文に「N つ選択」が無い、または正解の数と違う |
| 字数 | 問題文・選択肢が上限を超える（上限を決めた講座だけ） |
| 語の一致（常に WARN） | 問題文のカタカナ語・英単語・漢字3字以上の語が、正解にだけ出てくる |

**front matter に `item_rules` を書いた講座では FAIL、書いていない講座では WARN**（終了コード 0）。

```yaml
item_rules:
  stem_max: 160            # 問題文の字数の上限
  option_max: 45           # 選択肢の字数の上限
  extreme_words: [だけで十分, 必要はない]   # 既定の語に足す
  common_words: [Copilot]  # 「語の一致」で無視する、どの問題にも出る語
  allow:                   # 読んで確かめ、残すと決めた箇所
    - {section: section03, word: すべて, reason: 製品の画面の項目名}
```

使い方（quiz.csv のほか、`patch_quiz.py` に渡す前の JSON も検査できる）:
    python "${CLAUDE_PLUGIN_ROOT}/scripts/check_item_rules.py" section0*/quiz.csv --sections sections.md
    python "${CLAUDE_PLUGIN_ROOT}/scripts/check_item_rules.py" .work/items.json --sections sections.md

JSON を渡したときは、一時的な CSV にして形式・文体・出典・長さの検査もまとめて通す。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import check_option_balance, check_sources, check_style, validate_quiz_csv  # noqa: E402
from scripts._console import safe_stdout  # noqa: E402
from scripts.patch_quiz import PatchError, item_to_row  # noqa: E402
from scripts.profile import ProfileError, item_rules, load_profile, validate_item_rules  # noqa: E402
from scripts.validate_quiz_csv import HEADER, OPTION_PAIRS, correct_indices, read_rows, write_rows  # noqa: E402

EXTREME_WORDS = (
    "すべて", "全て", "必ず", "一切", "常に", "完全に", "絶対", "いかなる", "どんな場合も", "例外なく", "無制限", "無条件",
)
DATED_RE = re.compile(
    r"20\d\d\s*年\s*\d{1,2}\s*月|20\d\d\s*年(?:に|の|以降|以前|時点)|"
    r"(?:アップデート|更新|リリース|ロールアウト)(?:後|以降|で追加|により追加)|"
    r"新しく追加された|新たに追加された|最近追加された|新機能として"
)
CHOOSE_RE = re.compile(r"([0-9０-９一二三四五])\s*つ\s*(?:を)?\s*(?:選択|選ん|選び|選べ)")
NUMBERS = {c: i % 10 for i, c in enumerate("0123456789０１２３４５６７８９")} | {c: i for i, c in enumerate("一二三四五", 1)}
WORD_RE = re.compile(r"[ァ-ヴー]{4,}|[A-Za-z][A-Za-z0-9]{3,}|[一-龠]{3,}")
JAPANESE_RE = re.compile(r"[ぁ-ん]")


def check_rows(rows: list[list[str]], rules: dict, section: str = "") -> tuple[list[tuple[int, str]], list[str]]:
    """((問題番号, 指摘) の列, 常に WARN の指摘) を返す。rows は見出し行を除いたもの。"""
    extreme = re.compile("|".join(map(re.escape, (*EXTREME_WORDS, *rules.get("extreme_words", [])))))
    common = set(rules.get("common_words", []))
    allow = {a["word"] for a in rules.get("allow", []) if section.startswith(a["section"])}
    found: list[tuple[int, str]] = []
    hints: list[str] = []
    for q, r in enumerate(rows, 1):
        ok = set(correct_indices(r[14]))
        opts = [(k, r[o]) for k, (o, _) in enumerate(OPTION_PAIRS, 1) if r[o].strip()]
        right = [t for k, t in opts if str(k) in ok]
        wrong = [t for k, t in opts if str(k) not in ok]
        for t in wrong:
            hit = next((m for m in extreme.finditer(t) if m.group() not in allow), None)
            if hit:
                found.append((q, f"誤答に極端な語「{hit.group()}」: {t}"))
        for col, text in enumerate(r[:16]):
            hit = next((m for m in DATED_RE.finditer(text) if m.group() not in allow), None)
            if hit:
                found.append((q, f"{HEADER[col]} に時期の表現「{hit.group()}」"))
        if r[1] == "multi-select" and JAPANESE_RE.search(r[0]):
            said = [NUMBERS[m] for m in CHOOSE_RE.findall(r[0])]
            if len(ok) not in said:
                found.append((q, f"「{len(ok)}つ選択」が問題文に無い" + (f"（{said[-1]}つと書いてある）" if said else "")))
        if rules.get("stem_max") and len(r[0]) > rules["stem_max"]:
            found.append((q, f"問題文 {len(r[0])}字（上限 {rules['stem_max']}）"))
        for k, t in opts:
            if rules.get("option_max") and len(t) > rules["option_max"]:
                found.append((q, f"選択肢{k} {len(t)}字（上限 {rules['option_max']}）"))
        only = sorted(w for w in set(WORD_RE.findall(r[0])) - common
                      if right and all(w in t for t in right) and not any(w in t for t in wrong))
        if only:
            hints.append(f"Q{q}: 問題文の語が正解にだけある: {', '.join(only)}")
    return found, hints


def _items_to_csv(path: Path, profile: dict, folder: str) -> tuple[Path, list[int]]:
    items = json.loads(path.read_text(encoding="utf-8-sig"))
    out = Path(folder) / f"{path.stem}.csv"
    write_rows(out, [list(HEADER)] + [item_to_row(i, profile) for i in items])
    return out, [i["q"] for i in items]


def main(argv: list[str]) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description="講座ごとの作問の決まりを検査する")
    ap.add_argument("targets", nargs="+", help="quiz.csv、または patch_quiz.py の形の JSON")
    ap.add_argument("--sections", default="sections.md")
    a = ap.parse_args(argv[1:])
    try:
        profile = load_profile(a.sections)
    except (ProfileError, OSError) as e:
        print(f"FAIL sections.md を読めない: {e}")
        return 2
    if errors := validate_item_rules(profile):
        print("FAIL " + " / ".join(errors))
        return 2
    rules, strict = item_rules(profile), "item_rules" in profile
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        for target in map(Path, a.targets):
            numbers: list[int] | None = None
            path, section = target, target.parent.name
            if target.suffix == ".json":
                try:
                    path, numbers = _items_to_csv(target, profile, tmp)
                except (PatchError, ValueError, KeyError) as e:
                    print(f"FAIL {target}: {e}")
                    failed = True
                    continue
                section = target.stem
            rows = read_rows(path)[1:]
            found, hints = check_rows(rows, rules, section)
            label = "FAIL" if found and strict else "WARN" if found else "OK"
            failed |= label == "FAIL"
            print(f"{label} {target}: {len(rows)}問 / 指摘 {len(found)} 件 / 語の一致 {len(hints)} 件")
            for q, text in found:
                print(f"  - Q{numbers[q - 1] if numbers else q}: {text}")
            for text in hints:
                if numbers:
                    text = re.sub(r"^Q(\d+)", lambda m: f"Q{numbers[int(m[1]) - 1]}", text)
                print(f"  WARN {text}")
            if numbers:
                print(f"--- 形式・文体・出典・長さ（番号は JSON の順。1番目 = q{numbers[0] if numbers else '-'}） ---")
                for mod, extra in ((validate_quiz_csv, []), (check_style, ["--sections", a.sections]),
                                   (check_sources, ["--sections", a.sections]), (check_option_balance, [])):
                    failed |= mod.main(["x", str(path), *extra]) != 0
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
