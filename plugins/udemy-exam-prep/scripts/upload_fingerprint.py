"""Udemy に投入した演習テストを quiz.csv と全問照合するための照合値を作る。

件数・ドメイン内訳・タイプ内訳だけでは、正解の取り違えや選択肢の欠落・文の欠けは
見つからない。そこで1問ごとに次の7要素をつないだキーを作り、並べ替えて連結した
SHA256 の先頭16桁を「照合値」とする（問題の並びに依存しない）。

    問題文 # 正解（a,b…）# 選択肢数 # 選択肢の本文 # 選択肢別解説の本文 # 全体解説の本文 # 分野

（0.9 までは解説を数と有無だけで見ていたので、解説の食い違いは見つからなかった。）
キーの式は `row_key`（Python）と `KEY_JS`（JavaScript）の2つだけで、`udemy_publish_server.py`
もこれを使う。片方を変えたらもう片方も変える（テストが同じ値になることを確かめている）。

文字列は HTML のタグを外し、実体参照を戻し、空白をすべて除いてから使う
（Udemy は `<p>` や `<br>` を足して保存するため）。`linkify_csv.py` でリンクにした
CSV でも元の quiz.csv でも同じ照合値になる。

Python 側は正規表現で、JS 側は DOM でタグを外す。選択肢に素の `<` `>`（`a < b` など）があると
両側の結果がずれて MISMATCH になり得る（見逃す方向ではなく、誤って止まる方向）。そのときは
該当の問題を編集画面で目で確かめる。

あわせて「出典がリンクになるはずの問題の数」（全体解説の出典行に URL がある行）を数える。
Udemy 側で `<a` を含む解説の数と比べれば、リンクにし忘れた投入が分かる。

Udemy 側の値は、ログイン済みのページで `--print-js` の出力を実行して得る。
同じ規則で計算する JavaScript を出すので、規則が両側でずれない。

- `--print-js` に quiz.csv も渡すと、ファイルの値を JS に埋め込み、ページ内で比べて
  「OK 6/6」か食い違いだけを返す。Claude in Chrome の javascript_tool は戻り値が
  1,000 字で切れるので、こちらを使う（実績: 6本分の内訳を返したら途中で切れた）
- quiz.csv を渡さなければ、6要素の値（JSON）を返す。それを保存して `--api` に渡すと、
  ファイルと quizId の順に突き合わせて不一致を FAIL にする（戻り値が切れない手段向け）

- `--draft` を付けると、公開中のテストの**下書き**（一括アップロードした直後の、まだ公開していない版）を
  読む。付けないと、公開中のテストでは受講者に見えている版が返る

使い方:
    python "${CLAUDE_PLUGIN_ROOT}/scripts/upload_fingerprint.py" section0*/quiz.csv
    python "${CLAUDE_PLUGIN_ROOT}/scripts/upload_fingerprint.py" section0*/quiz.csv --print-js --quiz-ids 111,222
    python "${CLAUDE_PLUGIN_ROOT}/scripts/upload_fingerprint.py" section0*/quiz.csv --api api.json
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._console import safe_stdout  # noqa: E402
from scripts.linkify_csv import linkify_text  # noqa: E402
from scripts.validate_quiz_csv import HEADER, read_rows  # noqa: E402

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
LETTERS = "abcdef"


def flat(text: str) -> str:
    """タグを外し、実体参照を戻し、空白をすべて除く（JS 側の textContent と同じ扱い）。"""
    return WS_RE.sub("", html.unescape(TAG_RE.sub("", text or "")))


def row_key(row: list[str]) -> str:
    col = {name: i for i, name in enumerate(HEADER)}
    answers = [row[col[f"Answer Option {k}"]] for k in range(1, 7)
               if flat(row[col[f"Answer Option {k}"]])]
    feedbacks = [row[col[f"Explanation {k}"]] for k in range(1, 7)
                 if flat(row[col[f"Explanation {k}"]])]
    correct = ",".join(sorted(LETTERS[int(x) - 1]
                              for x in row[col["Correct Answers"]].split(",") if x.strip()))
    overall = row[col["Overall Explanation"]]
    return "#".join([
        flat(row[col["Question"]]), correct, str(len(answers)),
        "|".join(flat(a) for a in answers), "|".join(flat(f) for f in feedbacks),
        flat(overall), flat(row[col["Domain"]]),
    ])


def question_hashes(rows: list[list[str]]) -> list[str]:
    """1問ごとのキーの照合値（どの問題が食い違うかを番号で返すため）。"""
    return [hashlib.sha256(row_key(r).encode("utf-8")).hexdigest()[:12] for r in rows]


def fingerprint_rows(rows: list[list[str]]) -> dict:
    """ヘッダーを除いた行から、件数・照合値・リンク予定数・タイプ内訳・ドメイン内訳を返す。"""
    col = {name: i for i, name in enumerate(HEADER)}
    keys = sorted(row_key(r) for r in rows)
    types: dict[str, int] = {}
    domains: dict[str, int] = {}
    linked = 0
    for r in rows:
        types[r[col["Question Type"]]] = types.get(r[col["Question Type"]], 0) + 1
        domains[r[col["Domain"]]] = domains.get(r[col["Domain"]], 0) + 1
        if "<a " in linkify_text(r[col["Overall Explanation"]]):
            linked += 1
    return {
        "count": len(rows),
        "fp": hashlib.sha256("\n".join(keys).encode("utf-8")).hexdigest()[:16],
        "linked": linked,
        "types": types,
        "domains": domains,
    }


def fingerprint_file(path: Path) -> dict:
    rows = read_rows(path)
    return fingerprint_rows(rows[1:])


# API の1問（assessment）から row_key と同じキーを作る式。row_key を変えたらここも変える
KEY_JS = r"""const txt=h=>{const d=document.createElement('div');d.innerHTML=h||'';return d.textContent.replace(/\s+/g,'');};
const keyOf=a=>{const an=a.prompt.answers.map(txt).filter(Boolean);return [txt(a.prompt.question),a.correct_response.slice().sort().join(','),an.length,an.join('|'),(a.prompt.feedbacks||[]).map(txt).filter(Boolean).join('|'),txt(a.prompt.explanation),txt(a.section)].join('#');};
"""

JS_TEMPLATE = r"""const ids=__IDS__;
""" + KEY_JS + r"""const sha=async s=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s)))].map(x=>x.toString(16).padStart(2,'0')).join('').slice(0,16);
const out=[];
for(const id of ids){
 const j=await (await fetch('/api-2.0/quizzes/'+id+'/assessments/?__DRAFT__page_size=250&fields[assessment]=prompt,correct_response,section,assessment_type',{credentials:'include'})).json();
 const rs=j.results||[];
 const keys=rs.map(keyOf).sort();
 const types={},domains={};rs.forEach(a=>{types[a.assessment_type]=(types[a.assessment_type]||0)+1;domains[a.section]=(domains[a.section]||0)+1;});
 out.push({quizId:id,count:j.count,fp:await sha(keys.join('\n')),linked:rs.filter(a=>(a.prompt.explanation||'').includes('<a ')).length,types,domains});
}
__RESULT__"""

RESULT_RAW = "JSON.stringify(out)"
# ファイルの値と比べて、食い違いだけを返す（戻り値を短く保つ）
# 照合値（16進）は戻り値に出さない。Claude in Chrome は16進の並びを含む戻り値を
# 「Cookie/クエリ文字列のデータ」として遮断した（実績）。食い違った項目名と件数だけを返す
RESULT_COMPARE = r"""const exp=__EXPECTED__;
const bad=[];
if(exp.length!==out.length)bad.push('n:'+out.length+'/'+exp.length);
const norm=x=>JSON.stringify(Object.keys(x||{}).sort().map(y=>[y,x[y]]));
out.forEach((o,i)=>{const e=exp[i]||{};
 if(o.count!==e.count)bad.push(o.quizId+':count '+o.count+'/'+e.count);
 if(o.linked!==e.linked)bad.push(o.quizId+':linked '+o.linked+'/'+e.linked);
 if(o.fp!==e.fp)bad.push(o.quizId+':fp');
 ['types','domains'].forEach(k=>{if(norm(o[k])!==norm(e[k]))bad.push(o.quizId+':'+k);});});
bad.length?'MISMATCH '+bad.join('; '):'OK '+out.length+'/'+exp.length"""


def print_js(quiz_ids: list[int], expected: list[dict] | None = None, draft: bool = False) -> str:
    js = JS_TEMPLATE.replace("__IDS__", json.dumps(quiz_ids)).replace("__DRAFT__", "draft=true&" if draft else "")
    if expected is None:
        return js.replace("__RESULT__", RESULT_RAW)
    exp = json.dumps(expected, ensure_ascii=True)       # 日本語のドメイン名は \uXXXX で渡す
    return js.replace("__RESULT__", RESULT_COMPARE.replace("__EXPECTED__", exp))


def compare(local: list[tuple[str, dict]], api: list[dict]) -> list[str]:
    """ファイルの順と API の結果の順で突き合わせ、食い違いを文で返す（空なら一致）。"""
    problems = []
    if len(local) != len(api):
        problems.append(f"本数が違う: ファイル {len(local)} / API {len(api)}")
    for (name, mine), theirs in zip(local, api):
        for key in ("count", "fp", "linked", "types", "domains"):
            if key in theirs and mine[key] != theirs[key]:
                problems.append(f"{name} (quizId {theirs.get('quizId')}): {key} "
                                f"ファイル {mine[key]} / API {theirs[key]}")
    return problems


def _load_api(arg: str) -> list[dict]:
    p = Path(arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else arg
    data = json.loads(text)
    if isinstance(data, str):          # javascript_tool の戻り値を文字列のまま保存した場合
        data = json.loads(data)
    return data


def main(argv: list[str] | None = None) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("csv", nargs="*", type=Path, help="quiz.csv（投入した順に並べる）")
    ap.add_argument("--print-js", action="store_true", help="Udemy のページで実行する JavaScript を出す")
    ap.add_argument("--quiz-ids", help="--print-js で使う quizId（カンマ区切り、CSV と同じ順）")
    ap.add_argument("--draft", action="store_true",
                    help="--print-js で、公開中のテストの下書き（公開前の版）を読む")
    ap.add_argument("--api", help="--print-js の出力（JSON 文字列またはファイル）。CSV と同じ順で照合する")
    args = ap.parse_args(argv)

    if args.print_js:
        if not args.quiz_ids:
            ap.error("--print-js には --quiz-ids が要る")
        ids = [int(x) for x in args.quiz_ids.split(",") if x.strip()]
        expected = None
        if args.csv:
            if len(args.csv) != len(ids):
                ap.error("quiz.csv と --quiz-ids の数が違う")
            expected = [fingerprint_file(p) for p in args.csv]
        print(print_js(ids, expected, args.draft))
        return 0
    if not args.csv:
        ap.error("quiz.csv を1つ以上渡す")

    local = []
    for p in args.csv:
        fp = fingerprint_file(p)
        local.append((str(p), fp))
        print(f"{p}: count={fp['count']} fp={fp['fp']} linked={fp['linked']} "
              f"types={json.dumps(fp['types'], ensure_ascii=False)}")
    if args.api:
        problems = compare(local, _load_api(args.api))
        for line in problems:
            print("FAIL:", line)
        if problems:
            return 1
        print(f"OK: {len(local)} 本とも API と一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
