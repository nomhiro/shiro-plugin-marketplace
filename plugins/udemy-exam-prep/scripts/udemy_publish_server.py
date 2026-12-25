"""投入した下書きの全問照合、テスト名・時間の変更、講座ページの更新を手伝うサーバー。

公開中の講座の全問を差し替えるときに使う。流れは次のとおり。

1. 一括アップロードで下書きを置き換える（ここまでは受講者に見えない）
2. `__p.finish(quizId)` — 下書きの全問を quiz.csv と照合し、**一致したときだけ**テスト名・時間などを変える
3. 画面の「変更内容を公開」で公開する（このサーバーもヘルパーも公開はしない）
4. `__p.verify(quizId)` — 受講者に見えている版と設定を、もう一度確かめる
5. `__p.courseSave()` → `__p.courseApply()` — 講座ページの元の文面をファイルに保存してから、新しい文面に変える

照合の式は `upload_fingerprint.py` の `row_key` / `KEY_JS` を使う（ここには書かない）。
照合する値と文面はこのサーバーが配るので、長い値を手で写さずに済む。127.0.0.1 だけで待ち受け、
https://www.udemy.com のページにだけ応答する。

設定ファイル（JSON。例: .upload/publish.json）:

    {"course_id": 1234567,
     "quizzes": {"111": {"section": "section01-drill-d1"},
                 "222": {"section": "section04-mock-exam-1", "title": "模擬試験 第1回", "minutes": 45}},
     "pass_percent": 70, "is_randomized": true,
     "course": ".upload/course.json"}

- `minutes` を省くと sections.md の値を使う
- `title` / `pass_percent` / `is_randomized` は、書いたときだけ変える（変える内容は起動時に表示する）
- `course` は PATCH で送る内容の JSON（headline / description / what_you_will_learn_data など、変える項目だけ）。省いてよい

使い方（バックグラウンドで起動し、終わったら停止する）:
    python "${CLAUDE_PLUGIN_ROOT}/scripts/udemy_publish_server.py" <project_root> --config .upload/publish.json
"""
from __future__ import annotations

import argparse
import http.server
import json
import sys
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._console import safe_stdout  # noqa: E402
from scripts.linkify_csv import linkify_text  # noqa: E402
from scripts.profile import ProfileError, load_profile, section_specs  # noqa: E402
from scripts.upload_fingerprint import KEY_JS, question_hashes  # noqa: E402
from scripts.validate_quiz_csv import HEADER, read_rows  # noqa: E402

HELPER = Path(__file__).resolve().parent / "udemy_publish_helper.js"
ORIGIN = "https://www.udemy.com"
COURSE_KEYS = {
    "title", "headline", "description", "what_you_will_learn_data", "requirements_data", "who_should_attend_data",
}
MAX_BODY = 2_000_000


def _specs(root: Path) -> dict[str, dict]:
    try:
        return {s["slug"]: s for s in section_specs(load_profile(root / "sections.md"))}
    except (ProfileError, OSError, KeyError):
        return {}


def build(root: Path, config: dict) -> dict:
    """ページに渡すデータを作る。設定の誤りは ValueError。"""
    specs = _specs(root)
    overall = HEADER.index("Overall Explanation")
    quizzes, used = {}, {}
    for quiz_id, q in config["quizzes"].items():
        if not str(quiz_id).isdigit():
            raise ValueError(f"quizId が数字ではない: {quiz_id}")
        section = q["section"]
        if section in used:
            raise ValueError(f"{section} が quizId {used[section]} と {quiz_id} の両方にある")
        used[section] = quiz_id
        rows = read_rows(root / section / "quiz.csv")[1:]
        spec = specs.get(section, {})
        settings = {}
        minutes = q.get("minutes", spec.get("minutes"))
        if q.get("title"):
            settings["title"] = q["title"]
        if minutes:
            settings["duration"] = int(minutes) * 60          # API の duration は秒
        for key in ("pass_percent", "is_randomized"):
            if key in config:
                settings[key] = config[key]
        if not settings:
            raise ValueError(f"{section}: 変える設定が無い（title / minutes が sections.md にも設定にも無い）")
        quizzes[str(quiz_id)] = {
            "section": section, "keys": question_hashes(rows),
            "linked": sum("<a " in linkify_text(r[overall]) for r in rows), "settings": settings,
        }
    course = None
    if config.get("course"):
        course = json.loads((root / config["course"]).read_text(encoding="utf-8"))
        extra = set(course) - COURSE_KEYS
        if extra or not course:
            raise ValueError(f"講座ページの JSON に扱わない項目がある、または空: {sorted(extra)}")
    return {"courseId": int(config["course_id"]), "quizzes": quizzes, "course": course}


def helper_js(port: int) -> str:
    return (HELPER.read_text(encoding="utf-8")
            .replace("  __KEY_JS__\n", KEY_JS).replace("'__BASE__'", f"'http://127.0.0.1:{port}'"))


def save_course(save_dir: Path, body: bytes) -> tuple[int, str]:
    """元の文面を保存する。既にあるファイルは上書きしない（最初に保存した「変更前」を守る）。"""
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("講座の JSON ではない")
    save_dir.mkdir(parents=True, exist_ok=True)
    dst = save_dir / "course-api.json"
    n = 2
    while dst.exists():
        dst = save_dir / f"course-api-{n}.json"
        n += 1
    dst.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 200, dst.name


def make_handler(data: dict, js: str, save_dir: Path):
    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, code: int, body: str = "", kind: str = "text/plain"):
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
            self.send_header("Access-Control-Allow-Headers", "content-type")
            self.send_header("Access-Control-Allow-Methods", "GET,POST")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self):
            self._send(204)

        def do_GET(self):
            if self.path == "/publish-helper.js":
                return self._send(200, js, "text/javascript")
            if self.path == "/data.json":
                return self._send(200, json.dumps(data, ensure_ascii=False), "application/json")
            return self._send(404, "not found")

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if self.path != "/save/course" or self.headers.get("Origin") != ORIGIN or not 0 < size <= MAX_BODY:
                return self._send(403, "forbidden")
            try:
                code, text = save_course(save_dir, self.rfile.read(size))
            except (ValueError, OSError) as e:
                code, text = 400, str(e)
            return self._send(code, text)

        def log_message(self, *args):
            pass

    return Handler


def main(argv: list[str]) -> int:
    safe_stdout()
    ap = argparse.ArgumentParser(description="下書きの全問照合と、テスト名・時間・講座ページの変更を手伝う")
    ap.add_argument("root", help="講座のルート（section0N-*/quiz.csv と sections.md がある場所）")
    ap.add_argument("--config", required=True, help="設定ファイル（root からの相対パスでよい）")
    ap.add_argument("--save-dir", help="講座ページの元の文面の保存先（既定: archive/<今日>-course-page）")
    ap.add_argument("--port", type=int, default=8778)
    a = ap.parse_args(argv[1:])

    root = Path(a.root).resolve()
    try:
        data = build(root, json.loads((root / a.config).read_text(encoding="utf-8")))
    except (ValueError, KeyError, OSError) as e:
        print(f"FAIL 設定を読めない: {e!r}")
        return 1
    for quiz_id, q in data["quizzes"].items():
        print(f"{quiz_id}: {q['section']} {len(q['keys'])}問 リンク {q['linked']} "
              f"{json.dumps(q['settings'], ensure_ascii=False)}")
    if data["course"]:
        print("講座ページ: " + ", ".join(data["course"]))
    save_dir = root / (a.save_dir or f"archive/{date.today().isoformat()}-course-page")
    with http.server.ThreadingHTTPServer(("127.0.0.1", a.port),
                                         make_handler(data, helper_js(a.port), save_dir)) as srv:
        print(f"serving on http://127.0.0.1:{a.port}", flush=True)
        srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
