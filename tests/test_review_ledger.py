"""review_ledger.py: 重い指摘が、直しも見送りもされないまま残るのを防ぐ。"""
import json
import re
from pathlib import Path

import pytest

from scripts.review_ledger import findings, main, shape_error
from scripts.validate_quiz_csv import HEADER, write_rows


def _row(q, correct="2", texts=("A", "B", "C", "D")):
    r = [q, "multiple-choice"]
    for t in texts:
        r += [t, f"{t} の説明"]
    return r + ["", "", "", "", correct, "まとめ", "分野"]


@pytest.fixture
def env(tmp_path):
    d = tmp_path / "section03-mock"
    d.mkdir()
    quiz = d / "quiz.csv"

    def save(*rows):
        write_rows(quiz, [list(HEADER), *rows])

    save(_row("Q1"), _row("Q2"), _row("Q3"))
    src = tmp_path / "solve.json"
    src.write_text(json.dumps([
        {"id": "3-1", "answer": [2], "flags": [{"kind": "two_valid", "why": "C も正しい"}]},
        {"id": "3-2", "answer": [1], "flags": [{"kind": "giveaway", "why": "長い"}]},
        {"id": "3-3", "answer": [2], "flags": []},
    ]), encoding="utf-8")
    led = str(tmp_path / "ledger.json")

    def run(cmd, *args):
        return main(["x", cmd, *map(str, args), "--ledger", led])

    assert run("add", quiz, "--from", src) == 0
    return quiz, save, src, run


def test_a_matching_answer_does_not_hide_a_heavy_flag(env, capsys):
    """回答が正解と一致していても、two_valid が未処理なら止まる（実際に見落としかけた形）。"""
    quiz, _, _, run = env
    assert run("check", quiz) == 1
    out = capsys.readouterr().out
    assert "3-1 two_valid: 処理が書かれていない" in out and "3-2 mismatch" in out
    assert "giveaway" not in out and "軽い指摘 1 件" in out


def test_kept_needs_a_reason_and_is_listed(env, capsys):
    quiz, save, _, run = env
    assert run("set", 1, "kept", " ") == 2
    assert run("set", 1, "kept", "公式の説明どおり") == 0
    save(_row("Q1"), _row("Q2 を直した"), _row("Q3"))
    assert run("set", 2, "fixed", "問題文を直した") == 0
    assert run("check", quiz) == 0
    assert "公式の説明どおり" in capsys.readouterr().out


def test_fixed_must_really_change_the_question(env, capsys):
    quiz, save, _, run = env
    run("set", 1, "fixed", "誤答を替えた")
    run("set", 2, "kept", "解いた担当の読み違い")
    assert run("check", quiz) == 1
    # 並べ替えだけでは「直した」ことにならない
    save(_row("Q1", "1", ("B", "A", "C", "D")), _row("Q2"), _row("Q3"))
    assert run("check", quiz) == 1
    assert "変わっていない" in capsys.readouterr().out
    save(_row("Q1", texts=("A", "B", "C2", "D")), _row("Q2"), _row("Q3"))
    assert run("check", quiz) == 0


def test_a_leak_can_be_fixed_in_the_other_question(env):
    quiz, save, _, run = env
    run("set", 2, "kept", "読み違い")
    run("set", 1, "fixed", "漏らしていた側を直した", "--in", "3-3")
    assert run("check", quiz) == 1
    save(_row("Q1"), _row("Q2"), _row("Q3 を直した"))
    assert run("check", quiz) == 0


def test_a_change_made_before_the_finding_does_not_count(env, tmp_path):
    """2回目の点検の指摘は、2回目に集めた時点の問題と比べる。"""
    quiz, save, _, run = env
    save(_row("Q1 改"), _row("Q2 改"), _row("Q3 改"))
    run("set", 1, "fixed", "直した")
    run("set", 2, "fixed", "直した")
    second = tmp_path / "solve2.json"
    second.write_text(json.dumps([{"id": "3-1", "answer": [2], "flags": [{"kind": "cross_hint", "why": "Q3 が教える"}]}]),
                      encoding="utf-8")
    run("add", quiz, "--from", second)
    run("set", 3, "fixed", "Q3 を直した", "--in", "3-3")
    assert run("check", quiz) == 1


def test_adding_twice_keeps_the_dispositions(env):
    quiz, _, src, run = env
    run("set", 1, "kept", "理由")
    run("set", 2, "kept", "理由")
    assert run("add", quiz, "--from", src) == 0
    assert run("check", quiz) == 0


def test_premise_findings_and_common_sense_answers(env, tmp_path, capsys):
    quiz, _, _, run = env
    run("set", 1, "kept", "理由")
    run("set", 2, "kept", "理由")
    cs = tmp_path / "commonsense.json"          # 外れるのが普通なので、不一致として集めない
    cs.write_text(json.dumps([{"id": "3-3", "answer": [4], "strength": "guess"}]), encoding="utf-8")
    assert run("add", quiz, "--from", cs) == 0 and run("check", quiz) == 0
    pr = tmp_path / "premise.json"
    pr.write_text(json.dumps([{"id": "3-3", "kind": "unclear_ask", "severity": "mid", "why": "問いが無い"}]),
                  encoding="utf-8")
    assert run("add", quiz, "--from", pr) == 0 and run("check", quiz) == 1


def test_a_file_whose_numbers_cannot_be_read_is_rejected(env, tmp_path, capsys):
    """読めない番号を黙って飛ばすと、指摘があっても 0 件に見える。"""
    quiz, _, _, run = env
    bad = tmp_path / "other.json"
    bad.write_text(json.dumps([{"q": 1, "answer": [1], "flags": [{"kind": "two_valid", "why": "x"}]}]), encoding="utf-8")
    assert run("add", quiz, "--from", bad) == 2
    assert "quiz.csv に無い番号が 1 件" in capsys.readouterr().out


@pytest.mark.parametrize("entry", [
    {"id": "3-1", "answer": [2], "issues": [{"kind": "two_valid", "why": "x"}]},      # flags ではない
    {"id": "3-1", "answer": [2], "flags": [{"type": "two_valid", "why": "x"}]},       # kind ではない
    {"id": "3-1", "severity": "mid", "type": "unclear", "problem": "x"},
    {"id": "3-1", "severity": "重大", "kind": "unclear", "why": "x"},
])
def test_an_unknown_shape_is_rejected(env, tmp_path, entry):
    quiz, _, _, run = env
    bad = tmp_path / "other.json"
    bad.write_text(json.dumps([entry]), encoding="utf-8")
    assert run("add", quiz, "--from", bad) == 2


@pytest.mark.parametrize("agent, count", [("blind-solver", 1), ("premise-reviewer", 1), ("commonsense-solver", 0)])
def test_the_format_in_each_agent_file_is_readable(agent, count):
    """エージェントの出力例と、台帳の読み方がずれないようにする。"""
    text = (Path(__file__).resolve().parent.parent / "plugins" / "udemy-exam-prep" / "agents" / f"{agent}.md"
            ).read_text(encoding="utf-8")
    entries = json.loads(re.search(r"```json\n(.*?)```", text, re.S)[1])
    assert [shape_error(e) for e in entries] == [None]
    got = findings(entries, {})
    assert len(got) == count and all(f["kind"] != "?" and f["why"] for f in got)


def test_check_without_a_ledger_fails(env, tmp_path):
    quiz = env[0]
    assert main(["x", "check", str(quiz), "--ledger", str(tmp_path / "none.json")]) == 2
