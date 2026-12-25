"""patch_quiz / rebalance_options / check_item_rules と、make_sources_md の question-bank 読み。

講座ごとにコピーしていた道具を1か所にまとめたもの。資格固有の値は sections.md だけが持つ。
"""
import json

import pytest

from scripts import check_item_rules, make_sources_md, patch_quiz, rebalance_options, shuffle_options
from scripts.profile import validate_profile
from scripts.validate_quiz_csv import correct_indices, read_rows

SECTIONS = """---
cert: X-1
cert_name: Example
vendor: generic
study_guide: https://example.com
mode: mock-exam
exam: {{minutes: 45, pass_score: 700, language: ja}}
mock_exams: 1
questions_per_exam: 2
question_types: {{multiple-choice: "50%", multi-select: "50%"}}
primary_sources: ["https://docs.example.com"]
domains:
  - {{id: D1, name: "分野 1", ratio: "50%", per_exam: 1}}
  - {{id: D2, name: "分野 2", ratio: "50%", per_exam: 1}}
{extra}---
"""
BANK = """# 一覧

| section | q# | domain | task_statement | tested_concept | scenario | 問題文冒頭 |
|---|---|---|---|---|---|---|
| section02 | Q1 | D1 | 1.1 | ほかの本 | S1 | 別の問題 |

あとがき
"""


def item(q, kind="multiple-choice", n=4, right=(2,), **over):
    opts = [{"text": f"案{q}{'ABCDEF'[k - 1]}", "explanation": ("正解です。" if k in right else "不正解です。") + "理由。",
             "correct": k in right} for k in range(1, n + 1)]
    ask = "どれですか?" if kind == "multiple-choice" else f"{len(right)}つ選択してください。"
    return {"q": q, "type": kind, "question": f"問題 {q} は{ask}", "options": opts,
            "overall": f"まとめ。\n\n出典: https://docs.example.com/p{q} ", "domain": "D1",
            "task": "1.1", "concept": f"論点 {q}", "scenario": "S1"} | over


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def setup(extra=""):
        (tmp_path / "sections.md").write_text(SECTIONS.format(extra=extra), encoding="utf-8")

    setup()
    (tmp_path / "question-bank.md").write_text(BANK, encoding="utf-8")

    def apply(*items, name="p.json"):
        (tmp_path / name).write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        return patch_quiz.main(["x", "apply", "section01-mock", name])

    return tmp_path, setup, apply


# --- patch_quiz ---------------------------------------------------------------

def test_new_section_round_trips_without_any_difference(course):
    root, _, apply = course
    assert apply(item(2, "multi-select", 5, (1, 4), domain="D2"), item(1)) == 0
    quiz, bank = root / "section01-mock" / "quiz.csv", root / "question-bank.md"
    before = quiz.read_bytes(), bank.read_bytes()
    assert patch_quiz.main(["x", "export", "section01-mock", "out.json"]) == 0
    assert patch_quiz.main(["x", "apply", "section01-mock", "out.json"]) == 0
    assert (quiz.read_bytes(), bank.read_bytes()) == before
    text = bank.read_text(encoding="utf-8")
    assert "ほかの本" in text and "あとがき" in text and text.count("| section01 |") == 2


def test_replacing_updates_the_bank_in_place(course):
    root, _, apply = course
    apply(item(1), item(2))
    assert apply(item(1, concept="新しい|論点")) == 0
    rows = [x for x in (root / "question-bank.md").read_text(encoding="utf-8").splitlines() if "| section01 |" in x]
    assert "新しい/論点" in rows[0] and "論点 2" in rows[1]


@pytest.mark.parametrize("bad, message", [
    (item(4), "番号が飛んでいる"),
    (item(1, domain="D9"), "sections.md に無い"),
    (item(1, right=(1, 2)), "正解が 2 個"),
    (item(1, "multi-select", 4, (1, 2, 3, 4)), "正解が 4 個"),
    (item(1, question=""), "question"),
])
def test_nothing_is_written_when_one_item_is_wrong(course, capsys, bad, message):
    root, _, apply = course
    apply(item(1), item(2))
    quiz, bank = root / "section01-mock" / "quiz.csv", root / "question-bank.md"
    before = quiz.read_bytes(), bank.read_bytes()
    assert apply(item(2, question="変えた問題はどれですか?"), bad) == 1
    assert message in capsys.readouterr().out
    assert (quiz.read_bytes(), bank.read_bytes()) == before


def test_a_marker_that_contradicts_the_answer_is_rejected(course, capsys):
    _, _, apply = course
    it = item(1)
    it["options"][0]["explanation"] = "正解です。取り違え。"
    assert apply(it) == 1 and "正誤印" in capsys.readouterr().out


# --- rebalance_options --------------------------------------------------------

def _many(apply):
    return apply(*[item(q) for q in range(1, 41)],
                 *[item(q, "multi-select", 5, (1, 2)) for q in range(41, 47)],
                 *[item(q, n=5) for q in range(47, 52)])


def test_rebalance_evens_out_positions_and_is_repeatable(course):
    root, _, apply = course
    _many(apply)
    quiz = root / "section01-mock" / "quiz.csv"
    original = read_rows(quiz)
    assert rebalance_options.main(["x", str(quiz)]) == 0
    rows = read_rows(quiz)
    first = quiz.read_bytes()
    four = [int(r[14]) for r in rows[1:41]]
    assert [four.count(p) for p in (1, 2, 3, 4)] == [10] * 4
    assert not any(len(set(four[i:i + 4])) == 1 for i in range(37))
    assert sorted(int(r[14]) for r in rows[47:52]) == [1, 2, 3, 4, 5]
    multi = [p for r in rows[41:47] for p in correct_indices(r[14])]
    assert max(map(multi.count, "12345")) - min(map(multi.count, "12345")) <= 1
    assert shuffle_options.drift_rows(rows, original) == []          # 並べ替えだけなので、ずれにならない
    rebalance_options.main(["x", str(quiz)])
    assert quiz.read_bytes() == first


def test_check_does_not_write(course):
    root, _, apply = course
    _many(apply)
    quiz = root / "section01-mock" / "quiz.csv"
    before = quiz.read_bytes()
    assert rebalance_options.main(["x", str(quiz), "--check"]) == 0 and quiz.read_bytes() == before


def test_a_patch_is_drift_but_a_rebalance_is_not(course):
    """原本がある本では、差し替えたら shuffle_options が止まり、並べ替えだけなら止まらない。"""
    root, _, apply = course
    _many(apply)
    quiz = root / "section01-mock" / "quiz.csv"
    shuffle_options.ensure_raw(quiz)
    rebalance_options.main(["x", str(quiz)])
    assert not shuffle_options.raw_is_stale(quiz, quiz.with_name("quiz.raw.csv"))
    apply(item(1, question="変えた問題はどれですか?"))
    assert shuffle_options.raw_is_stale(quiz, quiz.with_name("quiz.raw.csv"))


# --- check_item_rules ---------------------------------------------------------

def _bad_items():
    a = item(1)
    a["options"][0]["text"] = "すべてを止める"
    b = item(2, "multi-select", 5, (1, 2), question="2025年4月の更新後に使えるものを3つ選択してください。")
    return a, b


def test_rules_warn_by_default_and_fail_when_declared(course, capsys):
    root, setup, apply = course
    apply(*_bad_items())
    capsys.readouterr()
    quiz = str(root / "section01-mock" / "quiz.csv")
    assert check_item_rules.main(["x", quiz]) == 0
    out = capsys.readouterr().out
    assert out.startswith("WARN") and "極端な語「すべて」" in out and "時期の表現" in out and "3つと書いてある" in out
    setup("item_rules: {stem_max: 160}\n")
    assert check_item_rules.main(["x", quiz]) == 1


def test_allowed_words_are_limited_to_their_section(course):
    root, setup, apply = course
    apply(_bad_items()[0], item(2))
    quiz = str(root / "section01-mock" / "quiz.csv")
    for section, code in (("section01", 0), ("section02", 1)):
        setup(f"item_rules: {{allow: [{{section: {section}, word: すべて, reason: 画面の項目名}}]}}\n")
        assert check_item_rules.main(["x", quiz]) == code


def test_extreme_words_in_the_answer_are_fine_and_lengths_need_a_limit(course):
    root, setup, apply = course
    it = item(1)
    it["options"][1]["text"] = "必ず確認する"
    apply(it, item(2))
    quiz = str(root / "section01-mock" / "quiz.csv")
    setup("item_rules: {}\n")
    assert check_item_rules.main(["x", quiz]) == 0
    setup("item_rules: {option_max: 5}\n")
    assert check_item_rules.main(["x", quiz]) == 1


def test_json_is_checked_with_the_other_gates(course, capsys):
    root, setup, _ = course
    setup("item_rules: {}\n")
    f = root / "items.json"
    f.write_text(json.dumps([item(7)], ensure_ascii=False), encoding="utf-8")
    assert check_item_rules.main(["x", str(f)]) == 0, capsys.readouterr().out
    long = item(7)
    long["options"][1]["text"] = "とても長い正解の選択肢" * 4
    long["options"][0]["text"] = "必ず止める"
    f.write_text(json.dumps([long], ensure_ascii=False), encoding="utf-8")
    assert check_item_rules.main(["x", str(f)]) == 1
    out = capsys.readouterr().out
    assert "Q7: 誤答に極端な語" in out and "2位より" in out


def test_profile_rejects_malformed_item_rules(course):
    from scripts.profile import load_profile
    base = load_profile("sections.md")
    assert validate_profile(base) == []
    base["item_rules"] = {"stem_max": "160", "typo": 1, "allow": [{"word": "すべて"}]}
    errs = "\n".join(validate_profile(base))
    assert "stem_max" in errs and "typo" in errs and "allow" in errs


def test_malformed_item_rules_stop_the_check(course, capsys):
    root, setup, apply = course
    apply(item(1), item(2))
    setup("item_rules: {stem_max: '160'}\n")
    assert check_item_rules.main(["x", str(root / "section01-mock" / "quiz.csv")]) == 2
    assert "stem_max" in capsys.readouterr().out


# --- make_sources_md ----------------------------------------------------------

def test_sources_can_be_built_from_the_question_bank(course):
    root, _, apply = course
    apply(item(1), item(2))
    assert make_sources_md.main(["x", "section01-mock", "--date", "2026-01-02"]) == 0
    text = (root / "section01-mock" / "sources.md").read_text(encoding="utf-8")
    assert "https://docs.example.com/p2" in text and "| Q2 | D1 | 1.1 | 論点 2 | S1 | 2 |" in text
    assert "ほかの本" not in text


def test_a_stale_bank_rows_file_loses_to_the_question_bank(course):
    root, _, apply = course
    apply(item(1), item(2))
    parts = root / "section01-mock" / "_parts"
    parts.mkdir()
    (parts / "bank-rows.md").write_text(
        "| section01 | Q1 | D1 | 1.1 | 古い論点 | S1 | 古い問題 |\n| section01 | Q2 | D1 | 1.1 | 論点 2 | S1 | 問題 2 は |\n",
        encoding="utf-8")
    make_sources_md.main(["x", "section01-mock"])
    text = (root / "section01-mock" / "sources.md").read_text(encoding="utf-8")
    assert "論点 1" in text and "古い論点" not in text
