"""udemy_publish_server.py / udemy_publish_helper.js: 下書きの全問照合と、一致したときだけの設定変更。

照合の式が Python 側と JS 側でずれると、正しく投入できていても「食い違い」になる（またはその逆）。
Node があれば、ヘルパーを偽の Udemy API の上で動かして確かめる。
"""
import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from scripts.udemy_publish_server import ORIGIN, build, helper_js, make_handler, save_course
from scripts.upload_fingerprint import KEY_JS, print_js, question_hashes
from scripts.validate_quiz_csv import HEADER, write_rows

NODE = shutil.which("node")
URL = "https://docs.example.com/page"


def row(q="問 1 はどれですか?", correct="2", qtype="multiple-choice", exp="正解です。理由 & 根拠。"):
    return [q, qtype, "A 案", "不正解です。", "B 案", exp, "C 案", "不正解です。", "D 案", "不正解です。",
            "", "", "", "", correct, f"まとめ。\n\n出典: {URL}", "分野 1"]


def assessment(r):
    """Udemy が返す形（段落のタグ・リンク・実体参照つき）。"""
    p = lambda t: "<p>" + t.replace("&", "&amp;").replace("\n", "<br>") + "</p>"  # noqa: E731
    return {
        "prompt": {
            "question": p(r[0]), "answers": [p(r[i]) for i in (2, 4, 6, 8)],
            "feedbacks": [p(r[i]) for i in (3, 5, 7, 9)] + [""],
            "explanation": p(r[15]).replace(URL, f'<a href="{URL}">{URL}</a>'),
        },
        "correct_response": ["abcdef"[int(x) - 1] for x in r[14].split(",")], "section": r[16],
    }


@pytest.fixture
def project(tmp_path):
    rows = [row(), row(q="問 2 を2つ選択してください。", correct="1,3", qtype="multi-select")]
    sec = tmp_path / "section01-drill-1"
    sec.mkdir()
    write_rows(sec / "quiz.csv", [list(HEADER)] + rows)
    (tmp_path / "course.json").write_text(json.dumps({"headline": "新しい文"}, ensure_ascii=False), encoding="utf-8")
    return tmp_path, rows


CONFIG = {"course_id": 9, "quizzes": {"11": {"section": "section01-drill-1", "title": "演習①", "minutes": 45}},
          "pass_percent": 70, "course": "course.json"}


def test_build_collects_keys_links_and_settings(project):
    root, rows = project
    q = build(root, CONFIG)["quizzes"]["11"]
    assert q["keys"] == question_hashes(rows) and q["linked"] == 2
    assert q["settings"] == {"title": "演習①", "duration": 2700, "pass_percent": 70}      # 書かない項目は変えない


def test_a_missing_title_is_left_alone_and_minutes_come_from_sections(project, monkeypatch):
    """テスト名は書いたときだけ変える。sections.md の名前と Udemy の名前は同じとは限らない。"""
    from scripts import udemy_publish_server as m
    monkeypatch.setattr(m, "_specs", lambda root: {"section01-drill-1": {"title": "別の名前", "minutes": 60}})
    cfg = {"course_id": 9, "quizzes": {"11": {"section": "section01-drill-1"}}}
    assert build(project[0], cfg)["quizzes"]["11"]["settings"] == {"duration": 3600}


def test_build_rejects_mistakes_in_the_config(project):
    root, _ = project
    two = {"11": {"section": "section01-drill-1", "minutes": 1}, "12": {"section": "section01-drill-1", "minutes": 1}}
    with pytest.raises(ValueError, match="両方"):
        build(root, dict(CONFIG, quizzes=two))
    (root / "course.json").write_text('{"price": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="price"):
        build(root, CONFIG)


def test_the_original_course_page_is_never_overwritten(tmp_path):
    assert save_course(tmp_path / "a", b'{"headline": "old"}') == (200, "course-api.json")
    assert save_course(tmp_path / "a", b'{"headline": "new"}') == (200, "course-api-2.json")
    assert json.loads((tmp_path / "a" / "course-api.json").read_text(encoding="utf-8")) == {"headline": "old"}


def test_server_only_accepts_posts_from_udemy(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler({"quizzes": {}}, "js", tmp_path / "s"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        with urllib.request.urlopen(base + "/data.json") as r:
            assert r.headers["Access-Control-Allow-Origin"] == ORIGIN
        for origin, code in ((ORIGIN, 200), ("https://evil.example", 403)):
            req = urllib.request.Request(base + "/save/course", b'{"a": 1}', {"Origin": origin})
            try:
                got = urllib.request.urlopen(req).status
            except urllib.error.HTTPError as e:
                got = e.code
            assert got == code
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_key_rule_is_shared_not_copied():
    js = helper_js(8778)
    assert KEY_JS in js and KEY_JS in print_js([1])
    assert "__KEY_JS__\n" not in js and "__BASE__" not in js


def test_draft_flag_reads_the_draft():
    assert "assessments/?draft=true&page_size" in print_js([1], draft=True)
    assert "draft=true" not in print_js([1])


HARNESS = r"""
const S = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const calls = [];
globalThis.window = globalThis;
globalThis.document = { cookie: 'a=b; csrftoken=tok', createElement: () => ({ set innerHTML(h) {
  this.textContent = h.replace(/<[^>]+>/g, '').replace(/&amp;/g, '&'); } }) };
const res = (o, status = 200) => ({ ok: status < 300, status, json: async () => o, text: async () => (typeof o === 'string' ? o : JSON.stringify(o)) });
globalThis.fetch = async (url, o = {}) => {
  calls.push([o.method || 'GET', url, o.body || null]);
  if (url.endsWith('/data.json')) return res(S.data);
  if (url.endsWith('/save/course')) return res(S.saveOk ? 'course-api.json' : 'x', S.saveOk ? 200 : 500);
  if (o.method === 'PATCH') { if (url.includes('/quizzes/')) Object.assign(S.quiz, JSON.parse(o.body)); else Object.assign(S.course, JSON.parse(o.body)); return res({}); }
  if (url.includes('/assessments/')) { const r = url.includes('draft=true') ? S.draft : S.live; return res({ count: r.length, results: r }); }
  if (url.includes('/quizzes/')) return res(S.quiz);
  return res(S.course);
};
(async () => {
  eval(S.js); await __p.load();
  const out = [];
  for (const [f, ...a] of S.run) { __p[f](...a); while (__p.last() === 'running') await new Promise(r => setTimeout(r, 1)); out.push(__p.last()); }
  console.log(JSON.stringify({ out, patches: calls.filter(c => c[0] === 'PATCH').map(c => [c[1], JSON.parse(c[2])]) }));
})();
"""


def run_helper(root, draft, live, steps, save_ok=True):
    state = {"js": helper_js(8778), "data": build(root, CONFIG), "draft": draft, "live": live, "run": steps,
             "quiz": {"title": "旧", "duration": 5400, "pass_percent": 70}, "course": {"headline": "旧", "url": "/course/x/"},
             "saveOk": save_ok}
    r = subprocess.run([NODE, "-e", HARNESS], input=json.dumps(state), capture_output=True, text=True, encoding="utf-8",
                       timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(not NODE, reason="node が無い")
def test_finish_changes_settings_only_when_every_question_matches(project):
    root, rows = project
    good = [assessment(r) for r in reversed(rows)]                  # 並びが違ってもよい
    got = run_helper(root, good, [], [["finish", "11"]])
    assert got["out"][0].startswith("OK section01-drill-1 下書き") and "PATCH 200" in got["out"][0]
    assert got["patches"] == [["/api-2.0/courses/9/quizzes/11/", {"title": "演習①", "duration": 2700, "pass_percent": 70}]]

    # 解説の1文字だけが違う下書き。件数もリンクの数も同じだが、設定は変えない
    bad = [assessment(rows[0]), assessment(row(q=rows[1][0], correct="1,3", exp="正解です。別の理由。"))]
    got = run_helper(root, bad, [], [["finish", "11"]])
    assert got["out"][0].startswith("MISMATCH") and "食い違い 1問: 2" in got["out"][0]
    assert got["patches"] == []


@pytest.mark.skipif(not NODE, reason="node が無い")
def test_a_duplicated_question_is_caught(project):
    root, rows = project
    got = run_helper(root, [assessment(rows[0])] * 2, [], [["check", "11"]])
    assert "食い違い 1問: 2" in got["out"][0]


@pytest.mark.skipif(not NODE, reason="node が無い")
def test_verify_reads_the_live_version_and_settings(project):
    root, rows = project
    good = [assessment(r) for r in rows]
    got = run_helper(root, good, good, [["verify", "11"], ["finish", "11"], ["verify", "11"]])
    assert "公開中の版" in got["out"][0] and "設定 NG" in got["out"][0] and "title 旧" in got["out"][0]
    assert got["out"][2].endswith("設定 OK")


@pytest.mark.skipif(not NODE, reason="node が無い")
def test_course_page_changes_only_after_the_original_is_saved(project):
    root, _ = project
    got = run_helper(root, [], [], [["courseApply"], ["courseSave"], ["courseApply"]])
    assert "先に courseSave" in got["out"][0] and "読み戻し OK" in got["out"][2]
    assert got["patches"] == [["/api-2.0/courses/9/", {"headline": "新しい文"}]]
    got = run_helper(root, [], [], [["courseSave"], ["courseApply"]], save_ok=False)
    assert got["patches"] == []
