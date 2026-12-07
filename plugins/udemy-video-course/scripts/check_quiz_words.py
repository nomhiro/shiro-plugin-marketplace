"""考えてみよう（Line 8）の問いの語が、選択肢のうち1つにだけ出ていないかを数える（読み取り専用）。

    python check_quiz_words.py videos/<unit> [videos/<unit> ...]
    python check_quiz_words.py lectures/<章>/<L>_quiz.md [...]    # 小テストの md（0.7.7）

2026-10-19 新設（L3-1 の教訓: 問いの「添え」「入力」が正解にだけ出て、字面で正解が選べた。台本の再レビューは見落とし、slide-reviewer が拾った）。
SCRIPT.md の `## Line 8` の字下げ行を「ひとつ目、」「ふたつ目、」「みっつ目、」（4択なら「よっつ目、」も）で切り、その前を問いとみなす。
語は、漢字・カタカナ・英字の2字以上のかたまりと、「漢字1字＋ひらがな1字」（添え・付け など）。
1つの選択肢にだけ出る問いの語を ★ で出す。正解かどうかは見ない（設計メモの選択肢の表と突き合わせる）。

2026-10-19 追加（L8-2 初学者役レビュー 高2: どちらも問いの語の検査では拾えなかった）:
- 本編（Line 2〜7）の語が1つの選択肢にだけ出る（機能の名前・画面の語）→ ◆ で出す
- 選択肢どうしの重なり: 1つの選択肢だけが他の全部と語を共有し、他どうしは何も共有しない（「ハブ」）→ ▲ で出す
- 選択肢の字数（空白を除く）。最短・最長が正解に偏っていないかを設計メモの表で見る

0.7.7 追加（2026-12-07 AI-200 L7-1: 4択の考えてみよう・小テストを手で切って確かめていた）:
- SCRIPT.md の考えてみようは「よっつ目、」があれば4択として切る（3択の出力は前と同じ）
- `*_quiz.md`（`### Q1` の下に問い、`- A. 〜` 〜 `- D. 〜` の選択肢、`← **正解**` の印）を渡すと、問いごとに同じ検査をする。
  選択肢の印（`- A. `・`← **正解**`）は語と字数から外す。本編が無いので ◆ は出さない。見出しに正解の位置を出す
"""
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

TOKEN = re.compile(r"[一-龥ァ-ヴーA-Za-z]{2,}|[一-龥][ぁ-ん]")
MARKS = ["ひとつ目、", "ふたつ目、", "みっつ目、", "よっつ目、"]
OPT = re.compile(r"^- ([A-H])\. (.*)$")
CORRECT = re.compile(r"\s*←\s*\*\*正解\*\*\s*$")


def qline(script: Path) -> int:
    """問いの Line 番号。見出しが「考えてみよう：問い」の行（無ければ 8）。2026-10-19 L99-1: 問いが Line 7・10 のユニットが飛ばされていた"""
    m = re.search(r"## Line (\d+) — 考えてみよう：問い", script.read_text(encoding="utf-8"))
    return int(m.group(1)) if m else 8


def line8(script: Path) -> str:
    t = script.read_text(encoding="utf-8")
    m = re.search(rf"## Line {qline(script)} —[^\n]*\n(.*?)(?=\n## )", t, re.S)
    if not m:
        return ""
    return " ".join(l.strip() for l in m.group(1).splitlines() if l.startswith("    "))


def body(script: Path) -> str:
    t = script.read_text(encoding="utf-8")
    out = []
    for n in range(2, qline(script)):
        m = re.search(rf"## Line {n} —[^\n]*\n(.*?)(?=\n## )", t, re.S)
        if m:
            out += [l.strip() for l in m.group(1).splitlines() if l.startswith("    ")]
    return " ".join(out)


def check(head: str, q: str, opts: list[str], ids: list[str], names: list[str], bodytext: str | None,
          star_opts: list[str] | None = None) -> None:
    """1問を検査して出す。opts は選択肢の本文（印を外したもの）。ids は「→ X だけ」に出す番号、names は ▲ に出す名前。
    star_opts を渡すと、★（問いの語）だけはそちらで数える（SCRIPT.md は印の付いたままで数えてきたので、3択の出力を前と同じにする）。"""
    n = len(opts)
    qwords = sorted(set(TOKEN.findall(q)))
    hits = []
    for w in qwords:
        inside = [ids[k] for k, o in enumerate(star_opts or opts) if w in o]
        if len(inside) == 1:
            hits.append(f"「{w}」→ {inside[0]} だけ")
    print(f"{head}: 問いの語が1つの選択肢にだけ出る {len(hits)} 件" + ("" if not hits else " ★ " + "／".join(hits)))
    sets = [set(TOKEN.findall(o)) for o in opts]
    common = set.intersection(*sets)
    sets = [s - common for s in sets]
    if bodytext is not None:
        bwords = set(TOKEN.findall(bodytext)) - set(qwords)
        bhits = [f"「{w}」→ {ids[k]} だけ" for w in sorted(bwords) for k in range(n)
                 if w in sets[k] and all(w not in sets[j] for j in range(n) if j != k)]
        print(f"   ◆ 本編の語が1つの選択肢にだけ出る {len(bhits)} 件" + ("" if not bhits else "：" + "／".join(bhits)))
    share = {(a, b): sets[a] & sets[b] for a in range(n) for b in range(a + 1, n)}
    sh = lambda a, b: share[tuple(sorted((a, b)))]
    for k in range(n):
        others = [j for j in range(n) if j != k]
        if all(sh(k, j) for j in others) and not any(sh(a, b) for a in others for b in others if a < b):
            both = "両方" if n == 3 else "全部"
            pairs = "・".join(f"{names[j]}と{sorted(sh(k, j))}" for j in others)
            print(f"   ▲ {ids[k]} だけが他の{n - 1}つの{both}と語を共有する（{pairs}。他の{n - 1}つは共有なし）")
    lens = [len(re.sub(r"[\s、。]", "", o)) for o in opts]
    print(f"   字数（空白・句読点を除く）: {lens}")


def unit_main(u: str) -> None:
    script = Path(u) / "SCRIPT.md"
    text = line8(script)
    if not all(k in text for k in MARKS[:3]):
        print(f"{u}: Line 8 に「ひとつ目、」〜「みっつ目、」が無い（スキップ）")
        return
    marks = MARKS[:4] if MARKS[3] in text else MARKS[:3]
    idx = [text.index(k) for k in marks]
    end = text.find("少し、考えて", idx[-1])
    q = text[:idx[0]]
    bounds = idx[1:] + [end if end > 0 else None]
    opts = [text[a:b] for a, b in zip(idx, bounds)]
    stripped = [o.replace(k, "", 1) for o, k in zip(opts, marks)]
    check(u, q, stripped, [str(k + 1) for k in range(len(opts))], [k.rstrip("、") for k in marks], body(script), star_opts=opts)


def quiz_main(path: Path) -> None:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    blocks = list(re.finditer(r"^### (Q\d+)[^\n]*\n(.*?)(?=^### |^## |\Z)", text, re.S | re.M))
    if not blocks:
        print(f"{path}: 「### Q1」の見出しが無い（スキップ）")
        return
    for b in blocks:
        qlines, opts, ids, correct = [], [], [], []
        for line in b.group(2).splitlines():
            if line.startswith("**解説**"):
                break
            m = OPT.match(line)
            if m:
                body_ = m.group(2)
                if CORRECT.search(body_):
                    correct.append(m.group(1))
                    body_ = CORRECT.sub("", body_)
                ids.append(m.group(1))
                opts.append(body_.strip())
            elif not opts and line.strip():
                qlines.append(line.strip())
        if len(opts) < 2:
            print(f"{path.name} {b.group(1)}: 選択肢（「- A. 」の行）が2つ未満（スキップ）")
            continue
        mark = f"（{len(opts)}択・正解 {'・'.join(correct) or '印なし'}）"
        check(f"{path.name} {b.group(1)}{mark}", " ".join(qlines), opts, ids, ids, None)


def main(args):
    for u in args:
        p = Path(u)
        if p.is_file() and p.suffix == ".md":
            quiz_main(p)
        else:
            unit_main(u)


if __name__ == "__main__":
    main(sys.argv[1:])
