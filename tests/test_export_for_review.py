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


def test_duplicate_section_numbers_stop(quiz, tmp_path):
    assert main(["x", str(quiz), str(quiz), "--out", str(tmp_path / "o")]) == 2
