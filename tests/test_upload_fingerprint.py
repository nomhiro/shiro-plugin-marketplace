"""upload_fingerprint.py: 投入した演習テストを quiz.csv と全問照合する照合値。

件数・内訳だけでは正解の取り違えや選択肢の欠けが見つからないので、1問ごとのキーから
照合値を作る。CCDV-P の6本360問で、Udemy の API 側と6本とも一致した規則を固定する。
"""
import json
import subprocess
import sys
from pathlib import Path

from scripts.linkify_csv import linkify_rows
from scripts.upload_fingerprint import compare, fingerprint_rows, flat, print_js, row_key
from scripts.validate_quiz_csv import HEADER, write_rows

SCRIPT = Path(__file__).resolve().parent.parent / "plugins" / "udemy-exam-prep" / "scripts" / "upload_fingerprint.py"
U = "https://docs.example.com/page"


def _row(q="Q text?", correct="2", qtype="multiple-choice", opt2="B", overall=f"要約。\n\n出典: {U}"):
    return [q, qtype, "A", "不正解です。", opt2, "正解です。", "C", "不正解です。",
            "", "", "", "", "", "", correct, overall, "D1"]


def test_flat_matches_the_way_udemy_stores_text():
    assert flat("<p>A &amp; B<br>\n C</p>") == "A&BC"


def test_key_uses_letters_and_option_text():
    key = row_key(_row(correct="1,3", qtype="multi-select"))
    assert key.split("#")[1] == "a,c"
    assert key.split("#")[3] == "A|B|C"


def test_fingerprint_is_order_independent_and_survives_linkify():
    rows = [_row(q="Q1"), _row(q="Q2", overall="要約だけ。")]
    a = fingerprint_rows(rows)
    b = fingerprint_rows(list(reversed(rows)))
    linked, _ = linkify_rows([list(HEADER)] + rows)
    c = fingerprint_rows(linked[1:])
    assert a["fp"] == b["fp"] == c["fp"]
    assert a["linked"] == c["linked"] == 1          # 出典行に URL があるのは1問だけ


def test_fingerprint_changes_when_an_option_or_answer_changes():
    base = fingerprint_rows([_row()])["fp"]
    assert fingerprint_rows([_row(opt2="B'")])["fp"] != base
    assert fingerprint_rows([_row(correct="3")])["fp"] != base


def test_compare_reports_each_mismatch():
    mine = fingerprint_rows([_row()])
    ok = [dict(mine, quizId=1)]
    assert compare([("s1", mine)], ok) == []
    bad = [dict(mine, quizId=1, fp="0" * 16, linked=0)]
    problems = compare([("s1", mine)], bad)
    assert any("fp" in p for p in problems) and any("linked" in p for p in problems)
    assert compare([("s1", mine)], []) != []


def test_print_js_embeds_ids_and_the_same_rule():
    js = print_js([11, 22])
    assert "const ids=[11, 22];" in js
    assert "replace(/\\s+/g,'')" in js            # 空白をすべて除く規則
    assert "includes('<a ')" in js                # リンク数の数え方


def test_cli_compares_with_api_output(tmp_path):
    p = tmp_path / "s1" / "quiz.csv"
    p.parent.mkdir()
    write_rows(p, [list(HEADER), _row()])
    mine = fingerprint_rows([_row()])
    api = tmp_path / "api.json"
    api.write_text(json.dumps(json.dumps([dict(mine, quizId=5)])), encoding="utf-8")   # 文字列のまま保存した形
    r = subprocess.run([sys.executable, str(SCRIPT), str(p), "--api", str(api)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    api.write_text(json.dumps([dict(mine, quizId=5, count=2)]), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPT), str(p), "--api", str(api)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "FAIL" in r.stdout


def test_print_js_with_files_compares_in_the_page_and_stays_ascii():
    """javascript_tool の戻り値は 1,000 字で切れるので、比較はページ内で済ませる。"""
    js = print_js([1], [fingerprint_rows([_row()])])
    assert "const exp=" in js and "MISMATCH" in js and "JSON.stringify(out)" not in js
    assert "api=" not in js                      # 照合値（16進）を戻り値に出さない（遮断される）
    assert js.isascii()
