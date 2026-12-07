# -*- coding: utf-8 -*-
"""slides.py が引いている語（`E(frame, "語", nth)`）を、_beats.md に全部あるか先に確かめる（読み取り専用）。

    python check_phrases.py videos/<unit>

なぜ要るか（2026-12-04 AI-200 L2-1）: 1行を録り直して make_beats をやり直すと、同じユニットのほかの行も
STT の綴りが変わることがある（バウン→マウン、1つ目→一つ目）。slides.py は最初の KeyError で止まるので、
直す → 組む → 次の KeyError を何度もくり返した。ここでは、書いてある E() を全部引いて、見つからない語を一度に並べる。

見るのは、slides.py に文字どおり書いた `E(<数>, "<語>")` と `E(<数>, "<語>", <数>)` だけ。
変数やループで組み立てた語は拾えない（そこは unit_build の KeyError で気づく）。
終了コード: 0＝全部ある／1＝見つからない語がある／2＝引数・ファイルの不足。

0.7.7: 録り直した行で消した言い方が slides.py に残っていないかを見る関数 `reworded_warnings()` も置く（tts.py が呼ぶ）。
なぜ要るか（2026-12-07 AI-200 の末尾のユニット）: 台本の「届けられなかったもの」を「失敗したもの」に直して
`tts.py <unit> --only N` で録り直したが、slides.py の画面には前の言い方が残っていた。
前の台詞は audio_meta.json の voices[].text（0.7.7 から tts.py が書く）、無ければ STORYBOARD.md の voiceover
（slides.py を組むたびに SCRIPT.md に合わせるので、台本を直して録り直す時点では前の台詞が残っている）から取る。
"""
import difflib
import json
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
    from slide_kit import Beats  # tts.py から reworded_warnings だけを使うときは読まない（fontTools を引かない）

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


# 消した言い方として拾う字（かな・漢字・英数字）。読点・句点・括弧・空白で切る
WORD_RUN = re.compile(r"[ぁ-んァ-ヴー一-龥々〆A-Za-z0-9]+")


def removed_fragments(old: str, new: str, min_len: int = 3, bridge: int = 2) -> list[str]:
    """old から new へ直したときに消えた言い方（min_len 字以上）を返す。

    1字ずつの差分は、前後で同じかなが1〜2字たまたま重なると細切れになる（「届けられなかった」→「受け取れなかった」）。
    そこで、bridge 字以下の一致をはさむ消えた区間はつないでから、読点・括弧などで切る。
    新しい台詞にまだある語・ひらがなだけの3字（「ている」など）は外す。
    """
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    spans: list[list[int]] = []
    for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
        if tag not in ("replace", "delete"):
            continue
        if spans and i1 - spans[-1][1] <= bridge:
            spans[-1][1] = i2
        else:
            spans.append([i1, i2])
    out: list[str] = []
    for a, b in spans:
        for m in WORD_RUN.finditer(old[a:b]):
            f = m.group(0)
            if len(f) < min_len or (len(f) < 4 and re.fullmatch(r"[ぁ-ん]+", f)):
                continue
            if f in new or f in out:
                continue
            out.append(f)
    return out


def previous_texts(unit: Path) -> dict[int, str]:
    """フレーム番号 → 前に音声を作ったときの台詞。audio_meta.json の voices[].text、無ければ STORYBOARD.md の voiceover。"""
    out: dict[int, str] = {}
    sb = unit / "STORYBOARD.md"
    if sb.is_file():
        for m in re.finditer(r"^## Frame (\d+)\b.*?\n(.*?)(?=^## Frame |\Z)", sb.read_text(encoding="utf-8"), re.S | re.M):
            vo = re.search(r'^- voiceover: "?(.*?)"?\s*$', m.group(2), re.M)
            if vo and vo.group(1).strip():
                out[int(m.group(1))] = vo.group(1).strip()
    meta = unit / "audio_meta.json"
    if meta.is_file():
        for v in json.loads(meta.read_text(encoding="utf-8")).get("voices", []):
            if v.get("frame") is not None and v.get("text"):
                out[int(v["frame"])] = v["text"]
    return out


def reworded_warnings(unit: Path, new_by_frame: dict[int, str]) -> list[str]:
    """作り直す行ごとに、前の台詞から消えた言い方が slides.py に残っていれば WARN の行を返す（止めない）。

    前の台詞が無い行・slides.py が無いユニットは何も返さない。
    """
    src = unit / "slides.py"
    if not src.is_file():
        return []
    lines = src.read_text(encoding="utf-8").splitlines()
    prev = previous_texts(unit)
    out: list[str] = []
    for frame in sorted(new_by_frame):
        old, new = prev.get(frame), new_by_frame[frame]
        if not old or old == new:
            continue
        for f in removed_fragments(old, new):
            where = [str(i) for i, l in enumerate(lines, 1) if f in l]
            if where:
                out.append(f"WARN frame {frame}: 台本から消した「{f}」が slides.py の {','.join('L' + w for w in where)} に残っている"
                           "（画面の語を新しい言い方に合わせる。わざと残すなら無視してよい）")
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv))
