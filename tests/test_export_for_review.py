import json

import pytest

from scripts.export_for_review import grade, load, main
from scripts.validate_quiz_csv import HEADER, write_rows


def _row(q, correct):
    r = [q, "multi-select" if "," in correct else "multiple-choice"]
    for k in range(1, 7):
        r += [f"OPT{k}", f"EXPL{k}"] if k <= 4 else ["", ""]
    return r + [correct, "OVERALL", "DOMAIN"]


@pytest.fixture
def quiz(tmp_path):
    d = tmp_path / "section03-mock-exam-3"
    d.mkdir()
    write_rows(d / "quiz.csv", [list(HEADER), _row("Q-ONE", "2"), _row("Q-TWO", "1,3")])
    return d / "quiz.csv"


def test_questions_file_never_contains_answers_or_explanations(quiz, tmp_path):
    assert main(["x", str(quiz), "--out", str(tmp_path / "o")]) == 0
    q = (tmp_path / "o" / "section03-mock-exam-3-questions.txt").read_text(encoding="utf-8")
    assert "=== 3-1 ===" in q and "Q-TWO" in q and "4. OPT4" in q
    for leak in ("EXPL", "OVERALL", "DOMAIN", "正解"):
        assert leak not in q
    a = (tmp_path / "o" / "section03-mock-exam-3-answers.txt").read_text(encoding="utf-8")
    assert "正解: 1, 3" in a and "EXPL2" in a and "OVERALL" in a


def test_only_limits_the_export_and_rejects_unknown_ids(quiz, tmp_path):
    assert main(["x", str(quiz), "--out", str(tmp_path / "o"), "--only", "3-2"]) == 0
    q = (tmp_path / "o" / "section03-mock-exam-3-questions.txt").read_text(encoding="utf-8")
    assert "Q-TWO" in q and "Q-ONE" not in q
    assert main(["x", str(quiz), "--out", str(tmp_path / "o"), "--only", "3-9"]) == 2


def test_grade_ignores_order_and_reports_every_kind_of_problem(quiz):
    items = load([quiz])
    assert grade(items, [{"id": "3-1", "answer": [2]}, {"id": "3-2", "answer": [3, 1]}]) == []
    text = "\n".join(grade(items, [
        {"id": "3-1", "answer": 1}, {"id": "3-1", "answer": 2}, {"id": "9-9", "answer": [1]}]))
    for part in ("3-1: 回答 1 / 正解 2", "3-1: 回答が2つ", "9-9: CSV に無い", "3-2: 回答がありません"):
        assert part in text


def test_grade_exit_code(quiz, tmp_path):
    f = tmp_path / "a.json"
    f.write_text(json.dumps([{"id": "3-1", "answer": [2]}]), encoding="utf-8")
    assert main(["x", str(quiz), "--grade", str(f)]) == 1
    assert main(["x", str(quiz), "--grade", str(f), "--only", "3-1"]) == 0


def test_commonsense_counts_only_sure_and_correct(quiz, tmp_path, capsys):
    """外れても、絞れていなくても欠陥ではない。sure で当たった問題だけが「知識が無くても選べる」。"""
    f = tmp_path / "cs.json"

    def run(a, b, *extra):
        f.write_text(json.dumps([dict(a, id="3-1"), dict(b, id="3-2")]), encoding="utf-8")
        return main(["x", str(quiz), "--commonsense", str(f), *extra])

    hit = {"answer": [2], "strength": "sure", "how": "echo", "why": "言い換え"}
    assert run(hit, {"answer": [1, 2], "strength": "sure"}) == 0          # 1/2 は目安ちょうど
    out = capsys.readouterr().out
    assert "1/2 問" in out and "3-1 [echo] 言い換え" in out and "- 3-2" not in out
    assert run(hit, {"answer": [1, 3], "strength": "lean"}) == 0
    capsys.readouterr()
    assert run(hit, {"answer": [1, 3], "strength": "sure"}) == 0           # 超えても落とさず、人が決める
    assert capsys.readouterr().out.startswith("WARN section3")
    assert run(hit, {"answer": [1, 3], "strength": "sure"}, "--sure-limit", "1") == 0
    assert capsys.readouterr().out.startswith("OK section3")
    assert run(hit, {"answer": [1, 3]}) == 1                               # strength の書き漏れ


def test_duplicate_section_numbers_stop(quiz, tmp_path):
    assert main(["x", str(quiz), str(quiz), "--out", str(tmp_path / "o")]) == 2
