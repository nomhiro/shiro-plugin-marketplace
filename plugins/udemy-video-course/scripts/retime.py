# -*- coding: utf-8 -*-
"""声を替えたあと、slides.py の E(frame, "語") を書き直さずに、時刻だけを新しい声に移す。

    python make_beats.py videos/<unit>                                  # 先に新しい声で実測する
    python retime.py videos/<unit> --old <前の声の _beats.md> [--raw 4,7]
    python dump_beats.py <unit>

声を替えると、語末の時刻も STT の綴りも全部変わる。前の声の語の並びと新しい声の実測を文字単位で突き合わせ、
**「前の声の綴り＋新しい声の時刻」の `_beats.md`** を書く。実測そのままの表は `_beats.raw.md` に残す。
（AI-200 で 69 ユニット・1,534 か所の E() を、手直し1か所で移せた。2026-12-27）

- 音声を録り直したら make_beats.py → retime.py の順に回し直す
- 前の表が STT の切れで途中までしか無い行は移せない。`--raw <frame>` で新しい実測のまま残し、その行の E() を新しい綴りで書く
- 注意（終了コードは変えない）: `STT が途中で切れた`・`字数`＝新しい実測に語が落ちている。make_beats をやり直すか、短い区間で測り直す。
  `対応が弱い`・`位置ずれ`＝その E() の着地を、SCRIPT.md と `_beats.raw.md` で目で確かめる
- 前提: 台本が前の声と（ほぼ）同じ。大きく書き直した行は `--raw` にする

終了コード: 0＝書いた／1＝slides.py の E() が引く語が前の表に無い／2＝引数・ファイルの不足。
"""
import argparse
import array
import difflib
import re
import sys
import wave
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_config  # noqa: E402

FENCE = "`" * 3
MARK = "> retime.py:"
NOTE = (f"\n\n{MARK} 語の綴りは前の声の実測、時刻は新しい声の実測（`_beats.raw.md`）。"
        "音声を作り直したら make_beats.py → retime.py の順に回す。\n")
FRAME_RE = r"(## Frame {f} — [\d.]+s.*?" + FENCE + r"\n)(.*?)(\n?" + FENCE + ")"
Token = tuple[str, float, float]


def parse(text: str) -> dict[int, list[Token]]:
    out: dict[int, list[Token]] = {}
    for m in re.finditer(r"## Frame (\d+) — [\d.]+s.*?" + FENCE + r"\n(.*?)" + FENCE, text, re.S):
        rows = (re.match(r"\s*([\d.]+)s 〜\s*([\d.]+)s\s+(.*)", line) for line in m[2].splitlines())
        out[int(m[1])] = [(r[3], float(r[1]), float(r[2])) for r in rows if r]
    return out


def transfer(old: list[Token], new: list[Token]) -> tuple[list[Token], list[bool]]:
    """前の声の語に、新しい声の時刻を付ける。2つ目は、対応が弱い（まとまって食い違う区間に入る）語の印。"""
    a, b = "".join(t.lower() for t, _, _ in old), "".join(t.lower() for t, _, _ in new)
    if not a or not b:
        return [], []
    # lower() で字数が変わる字があっても owner とずれないよう、同じ文字列から数える
    owner = [i for i, (t, _, _) in enumerate(new) for _ in t.lower()]
    pos_map, soft = [0] * len(a), [False] * len(a)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        for k in range(i1, i2):
            if tag == "equal":
                pos_map[k] = j1 + k - i1
            else:   # 食い違う区間は、区間の中の割合で割り当てる
                j = j1 + round((k - i1 + 1) / (i2 - i1) * (j2 - j1)) - 1 if j2 > j1 else j1 - 1
                pos_map[k] = min(len(b) - 1, max(0, j))
                soft[k] = i2 - i1 >= 6 or j2 - j1 >= 6
    rows, weak, pos, prev = [], [], 0, 0.0
    for t, _, _ in old:
        n = len(t.lower())
        i = owner[pos_map[pos + n - 1]]
        prev = max(prev, new[i][2])
        rows.append((t, new[i][1], prev))
        weak.append(any(soft[pos:pos + n]))
        pos += n
    return rows, weak


def find(tokens: list[Token], phrase: str, nth: int) -> tuple[int, int] | None:
    """slide_kit.Beats と同じ引き方で、語の範囲 [i, j) を返す。"""
    hit = 0
    for i in range(len(tokens)):
        acc, j = "", i
        while j < len(tokens) and len(acc) < len(phrase):
            acc += tokens[j][0]
            j += 1
        if acc == phrase:
            if hit == nth:
                return i, j
            hit += 1
    return None


def speech_end(wav: Path, floor: int = 250) -> float:
    with wave.open(str(wav)) as w:
        rate, pcm = w.getframerate(), array.array("h", w.readframes(w.getnframes()))
    step, last = int(rate * 0.02), 0
    for i in range(0, len(pcm) - step, step):
        if max(pcm[i:i + step]) > floor * 2:
            last = i + step
    return last / rate


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("unit")
    ap.add_argument("--old", type=Path, required=True, help="前の声の _beats.md（退避したもの）")
    ap.add_argument("--raw", default="", help="移さずに新しい実測のまま残すフレーム（例: 4,7）")
    a = ap.parse_args(argv[1:])
    unit = course_config.load().unit(a.unit)
    cur = unit / ".hyperframes" / "frame-packets" / "_beats.md"
    raw = cur.with_name("_beats.raw.md")
    for p in (a.old, cur, unit / "slides.py"):
        if not p.is_file():
            print(f"FAIL: {p} がありません", file=sys.stderr)
            return 2
    text = cur.read_text(encoding="utf-8")
    if MARK in text:   # 前に移した表。実測は _beats.raw.md にある
        if not raw.is_file():
            print(f"FAIL: {raw} がありません（make_beats.py からやり直す）", file=sys.stderr)
            return 2
        text = raw.read_text(encoding="utf-8")
    old, new = parse(a.old.read_text(encoding="utf-8")), parse(text)
    if old == new:
        print("FAIL: 実測が前の声の表と同じ。make_beats.py を新しい声で回してから使う", file=sys.stderr)
        return 2
    keep = {int(x) for x in re.findall(r"\d+", a.raw)}
    src = (unit / "slides.py").read_text(encoding="utf-8")
    out, missing = text, 0
    for f, ot in sorted(old.items()):
        nt = new.get(f) or []
        if f in keep:
            continue
        if not nt or not ot:
            print(f"  F{f} 実測の語が無い（移していない）")
            continue
        rows, weak = transfer(ot, nt)
        wav = unit / "assets" / "voice" / f"{f:02d}.wav"
        if wav.is_file() and (end := speech_end(wav)) - nt[-1][2] > 1.0:
            print(f"  F{f} STT が途中で切れた（語 {nt[-1][2]:.1f}s・声 {end:.1f}s）")
        n_old, n_new = (sum(len(t) for t, _, _ in x) for x in (ot, nt))
        if n_new < n_old * 0.85:
            print(f"  F{f} 字数 {n_old}→{n_new}")
        for m in re.finditer(r'(?<![\w.])E\(%d, ?"([^"]*)"(?:, ?(\d+))?\)' % f, src):
            hit = find(ot, m[1], int(m[2] or 0))
            if hit is None:
                print(f"  F{f} E「{m[1]}」{m[2] or 0} が前の表に無い")
                missing += 1
                continue
            was, now = ot[hit[1] - 1][2], rows[hit[1] - 1][2]
            if any(weak[hit[0]:hit[1]]):
                print(f"  F{f} 対応が弱い「{m[1]}」 {was:.1f}s→{now:.1f}s")
            if abs(was / ot[-1][2] - now / rows[-1][2]) > 0.08:
                print(f"  F{f} 位置ずれ「{m[1]}」 {was:.1f}/{ot[-1][2]:.1f}s→{now:.1f}/{rows[-1][2]:.1f}s")
        body = "\n".join(f"    {s:.2f}s 〜 {e:5.2f}s  {t}" for t, s, e in rows)
        out = re.sub(FRAME_RE.format(f=f), lambda m: m[1] + body + "\n" + FENCE, out, count=1, flags=re.S)
    raw.write_text(text, encoding="utf-8", newline="\n")
    cur.write_text(out.replace("\n", NOTE, 1), encoding="utf-8", newline="\n")
    print(f"OK: {cur}（実測は {raw.name}）")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
