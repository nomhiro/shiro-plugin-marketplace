# -*- coding: utf-8 -*-
"""slides.py が引いている語（`E(frame, "語", nth)`）を、_beats.md に全部あるか先に確かめる（読み取り専用）。

    python check_phrases.py videos/<unit>

なぜ要るか（2026-12-04 AI-200 L2-1）: 1行を録り直して make_beats をやり直すと、同じユニットのほかの行も
STT の綴りが変わることがある（バウン→マウン、1つ目→一つ目）。slides.py は最初の KeyError で止まるので、
直す → 組む → 次の KeyError を何度もくり返した。ここでは、書いてある E() を全部引いて、見つからない語を一度に並べる。

見るのは、slides.py に文字どおり書いた `E(<数>, "<語>")` と `E(<数>, "<語>", <数>)` だけ。
変数やループで組み立てた語は拾えない（そこは unit_build の KeyError で気づく）。
終了コード: 0＝全部ある／1＝見つからない語がある／2＝引数・ファイルの不足。
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from slide_kit import Beats  # noqa: E402

CALL = re.compile(r'\bE\(\s*(\d+)\s*,\s*"([^"]+)"\s*(?:,\s*(\d+)\s*)?\)')


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("使い方: python check_phrases.py videos/<unit>", file=sys.stderr)
        return 2
    unit = Path(argv[1])
    src, beats = unit / "slides.py", unit / ".hyperframes" / "frame-packets" / "_beats.md"
    if not src.is_file() or not beats.is_file():
        print(f"{src} か {beats} が無い", file=sys.stderr)
        return 2
    b = Beats(unit)
    text = src.read_text(encoding="utf-8")
    missing, total = [], 0
    for m in CALL.finditer(text):
        frame, phrase, nth = int(m.group(1)), m.group(2), int(m.group(3) or 0)
        total += 1
        line = text.count("\n", 0, m.start()) + 1
        if frame not in b.tok:
            missing.append((line, frame, phrase, nth, "そのフレームが _beats.md に無い"))
            continue
        try:
            b(frame, phrase, nth)
        except KeyError:
            toks = b.tok[frame]
            near = [t for t, _ in toks if t and (t[0] == phrase[0] or t[-1] == phrase[-1])][:12]
            missing.append((line, frame, phrase, nth, "近い語: " + " ".join(near)))
    if not missing:
        print(f"OK {unit.name}: E() の語 {total} 件とも _beats.md にある")
        return 0
    print(f"{unit.name}: 見つからない語 {len(missing)} 件（E() は全部で {total} 件）")
    for line, frame, phrase, nth, hint in missing:
        print(f"  L{line} F{frame} 「{phrase}」（{nth} 番目）  {hint}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
