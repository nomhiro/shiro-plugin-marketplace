"""quiz.csv を、別のエージェントに読ませる確認用のテキストに書き出す。回答の採点もする。

答えを伏せた解き直し（blind-solver）と前提の点検（premise-reviewer）に渡すファイルを作る。
quiz.csv をそのまま渡すと正解と解説が見えてしまうので、問題文と選択肢だけのファイルと、
正解・解説のファイルを分ける。

使い方:
    # section03-*/quiz.csv → <out>/section03-*-questions.txt と -answers.txt
    python "${CLAUDE_PLUGIN_ROOT}/scripts/export_for_review.py" section0*/quiz.csv --out .work/review
    # 直した問題だけを解き直させるとき
    python "${CLAUDE_PLUGIN_ROOT}/scripts/export_for_review.py" section0*/quiz.csv --out .work/review2 --only 3-12,5-7
    # 解き直しの回答（JSON）を Correct Answers と突き合わせる
    python "${CLAUDE_PLUGIN_ROOT}/scripts/export_for_review.py" section0*/quiz.csv --grade .work/review/solve-*.json

問題の番号は「セクション番号-問題番号」（例: 3-12）。セクション番号はフォルダ名 sectionNN から取る。
選択肢の番号は quiz.csv の並び（シャッフル後）の番号。
--grade は、不一致・未回答・CSV に無い番号・二重の回答があれば終了コード 1 を返す。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._console import safe_stdout  # noqa: E402
from scripts.validate_quiz_csv import OPTION_PAIRS, correct_indices, read_rows  # noqa: E402

SECTION_RE = re.compile(r"section0*(\d+)", re.I)


def load(paths) -> dict[str, tuple[Path, list[str]]]:
    """{ "3-12": (csv のパス, 行) } を返す。番号が重なる指定は誤りなので止める。"""
    out: dict[str, tuple[Path, list[str]]] = {}
    for i, p in enumerate(map(Path, paths), 1):
        m = SECTION_RE.search(p.parent.name)
        sec = int(m.group(1)) if m else i
        for n, row in enumerate(read_rows(p)[1:], 1):
            qid = f"{sec}-{n}"
            if qid in out:
                raise ValueError(f"問題番号 {qid} が重なっています（{out[qid][0]} と {p}）")
            out[qid] = (p, row)
    return out


def options(row: list[str]) -> list[tuple[int, str, str]]:
    return [(k, row[o].strip(), row[e].strip())
            for k, (o, e) in enumerate(OPTION_PAIRS, 1) if row[o].strip()]


def question_text(qid: str, row: list[str]) -> str:
    """正解・解説・分野を含まない（正解数は問題文の指定で分かる）。"""
    return "\n".join([f"=== {qid} ===", row[0].strip(), "",
                      *(f"{k}. {o}" for k, o, _ in options(row)), ""])


def answer_text(qid: str, row: list[str]) -> str:
    return "\n".join([f"=== {qid} ===", f"正解: {', '.join(correct_indices(row[14]))}",
                      *(f"{k}. {e}" for k, _, e in options(row)),
                      f"全体の解説: {row[15].strip()}", ""])


def export(items: dict, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    groups: dict[Path, list[tuple[str, list[str]]]] = {}
    for qid, (p, row) in items.items():
        groups.setdefault(p, []).append((qid, row))
    written = []
    for p, qs in groups.items():
        for kind, fn in (("questions", question_text), ("answers", answer_text)):
            dst = out_dir / f"{p.parent.name or p.stem}-{kind}.txt"
            dst.write_text("\n".join(fn(q, r) for q, r in qs), encoding="utf-8")
            written.append(dst)
    return written


def grade(items: dict, answers: list[dict]) -> list[str]:
    """不一致・未回答・余分・二重の回答を列挙する。"""
    problems, seen = [], set()
    for a in answers:
        qid = str(a.get("id"))
        if qid not in items:
            problems.append(f"{qid}: CSV に無い番号です")
            continue
        if qid in seen:
            problems.append(f"{qid}: 回答が2つあります")
            continue
        seen.add(qid)
        raw = a.get("answer")
        got = sorted(str(x) for x in (raw if isinstance(raw, list) else [raw]))
        want = sorted(correct_indices(items[qid][1][14]))
        if got != want:
            problems.append(f"{qid}: 回答 {','.join(got)} / 正解 {','.join(want)}")
    problems += [f"{q}: 回答がありません" for q in items if q not in seen]
    return problems


def main(argv: list[str]) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description="確認用のテキストへの書き出しと、解き直しの採点")
    ap.add_argument("targets", nargs="+", help="quiz.csv")
    ap.add_argument("--out", help="書き出し先のフォルダ")
    ap.add_argument("--only", help="対象の問題番号（例: 3-12,5-7）")
    ap.add_argument("--grade", nargs="+", metavar="JSON", help="解き直しの結果ファイル")
    a = ap.parse_args(argv[1:])
    if not a.out and not a.grade:
        ap.error("--out か --grade を指定してください")
    try:
        items = load(a.targets)
    except ValueError as e:
        print(f"FAIL {e}", file=sys.stderr)
        return 2
    if a.only:
        want = [x.strip() for x in a.only.split(",") if x.strip()]
        missing = [x for x in want if x not in items]
        if missing:
            print(f"FAIL CSV に無い番号です: {', '.join(missing)}", file=sys.stderr)
            return 2
        items = {q: items[q] for q in want}
    if a.out:
        for p in export(items, Path(a.out)):
            print(f"書き出し: {p}")
    if a.grade:
        answers = [x for f in a.grade for x in json.loads(Path(f).read_text(encoding="utf-8-sig"))]
        problems = grade(items, answers)
        for p in problems:
            print(f"  - {p}")
        print(f"{'FAIL' if problems else 'OK'} {len(items)} 問中、問題のある回答 {len(problems)} 件")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
