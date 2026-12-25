from scripts.check_option_balance import analyze, main, option_lengths, problems, warnings
from scripts.validate_quiz_csv import HEADER, write_rows


def row(lengths, correct, qt="multiple-choice"):
    """指定した文字数の選択肢を持つ行を作る。"""
    r = ["Q?", qt]
    for k in range(6):
        if k < len(lengths):
            r += ["x" * lengths[k], "解説"]
        else:
            r += ["", ""]
    r += [str(correct), "overall", "Domain 1"]
    return r


def build(tmp_path, rows, name="quiz.csv"):
    p = tmp_path / name
    write_rows(p, [list(HEADER)] + rows)
    return p


def test_option_lengths_counts_only_filled_options():
    assert option_lengths(row([10, 20, 30, 40], 1)) == {1: 10, 2: 20, 3: 30, 4: 40}


# --- margin の定義 -----------------------------------------------------------

def test_margin_is_how_much_the_answer_beats_the_runner_up(tmp_path):
    """正解120字・2位100字なら margin は +20%。"""
    p = build(tmp_path, [row([120, 100, 80, 60], 1)])
    e = analyze(p)["per_question"][0]
    assert abs(e["margin"] - 0.20) < 1e-9


def test_margin_is_negative_when_the_answer_is_not_longest(tmp_path):
    """正解80字・2位120字なら margin は負。"""
    p = build(tmp_path, [row([120, 80, 100, 60], 2)])
    e = analyze(p)["per_question"][0]
    assert e["margin"] < 0


def test_being_longest_by_a_hair_is_not_a_defect(tmp_path):
    """1文字差で最長になっても攻略できない。二値の「最長か」はこれを欠陥と誤報した。"""
    rows = [row([101, 100, 100, 100], 1) for _ in range(8)]
    result = analyze(build(tmp_path, rows))
    assert result["longest"] == 8            # 全問「最長」
    assert result["mean_margin"] < 0.02      # しかし margin はほぼ 0
    assert problems(result) == []            # 欠陥として報告しない


# --- 検出すべきもの ----------------------------------------------------------

def test_detects_a_conspicuously_long_answer(tmp_path):
    """正解が2位を大きく上回る問題は個別に報告する。"""
    rows = [row([100, 100, 100, 100], c) for c in (1, 2, 3, 4)] * 3
    rows[0] = row([200, 100, 100, 100], 1)
    result = analyze(build(tmp_path, rows))
    assert any("Q1" in e and "2位より" in e for e in problems(result))


def test_detects_systematically_long_answers(tmp_path):
    """全問で正解が長ければ、平均 margin の超過として報告する。"""
    rows = [row([160, 100, 100, 100], 1) for _ in range(12)]
    result = analyze(build(tmp_path, rows))
    assert result["mean_margin"] > 0.50
    errs = problems(result)
    assert any("margin の平均" in e for e in errs)
    assert any("目立って長い問題が" in e for e in errs)


def test_spread_is_only_a_warning(tmp_path, capsys):
    """散らばりだけでは正解を選べないので WARN。終了コードは 0（後続の工程を止めない）。"""
    rows = [row([100, 100, 100, 100], c) for c in (1, 2, 3, 4)] * 3
    rows[0] = row([300, 100, 100, 100], 2)   # 正解は2位以下だが散らばりが大きい
    p = build(tmp_path, rows)
    result = analyze(p)
    assert result["per_question"][0]["margin"] < 0
    assert problems(result) == []
    assert any("Q1" in w and "散らばり" in w for w in warnings(result))
    assert main(["x", str(p)]) == 0
    assert "WARN" in capsys.readouterr().out


def test_a_large_ratio_with_a_small_gap_is_not_a_defect(tmp_path):
    """製品名のような短い選択肢では、数字の差でも割合が大きく出る。字数の差で見る。"""
    rows = [row([20, 20, 20, 20], c) for c in (1, 2, 3, 4)] * 3
    rows[0] = row([27, 20, 20, 20], 1)       # +35% だが7字差
    assert problems(analyze(build(tmp_path, rows))) == []
    rows[0] = row([28, 20, 20, 20], 1)       # 8字差で FAIL
    errs = problems(analyze(build(tmp_path, rows)))
    assert len(errs) == 1 and "Q1" in errs[0]


def test_a_large_gap_with_a_small_ratio_is_not_a_defect(tmp_path):
    rows = [row([110, 100, 100, 100], 1)] + [row([100] * 4, 2) for _ in range(11)]
    assert problems(analyze(build(tmp_path, rows))) == []


def test_small_gaps_still_fail_when_systematic(tmp_path):
    """1問ごとには見逃す差でも、全問で続けば平均の判定で落ちる。"""
    rows = [row([25, 20, 20, 20], 1) for _ in range(12)]
    assert any("margin の平均" in e for e in problems(analyze(build(tmp_path, rows))))


def test_warns_when_only_the_answer_is_short(tmp_path):
    rows = [row([100] * 4, c) for c in (1, 2, 3, 4)] * 3
    rows[2] = row([60, 100, 100, 100], 1)
    result = analyze(build(tmp_path, rows))
    assert problems(result) == []
    assert any("目立って短い" in w and "Q3" in w for w in warnings(result))


def test_warns_when_the_answer_is_the_sole_longest_too_often(tmp_path):
    rows = [row([102, 100, 100, 100], 1)] * 4 + [row([100] * 4, 2)] * 6
    assert any("だけが最長" in w for w in warnings(analyze(build(tmp_path, rows))))
    assert not any("だけが最長" in w for w in warnings(analyze(build(tmp_path, rows[1:]))))   # 9問では判定しない


# --- 通すべきもの ------------------------------------------------------------

def test_balanced_file_passes(tmp_path):
    rows = [row([100, 102, 98, 101], c) for c in (1, 2, 3, 4)] * 3
    result = analyze(build(tmp_path, rows))
    assert abs(result["mean_margin"]) < 0.05
    assert problems(result) == []


def test_a_few_long_answers_are_tolerated(tmp_path):
    """12問中1問だけ margin 超過なら体系的な偏りではない。

    個別の報告は出るが、平均・割合の判定では落とさない。
    """
    rows = [row([100, 100, 100, 100], c) for c in (1, 2, 3, 4)] * 3
    rows[0] = row([130, 100, 100, 100], 1)
    result = analyze(build(tmp_path, rows))
    errs = problems(result)
    assert any("Q1" in e for e in errs)
    assert not any("margin の平均" in e for e in errs)
    assert not any("目立って長い問題が" in e for e in errs)


def test_multi_select_is_ignored(tmp_path):
    """multi-select は正解が複数なので長さ比較の対象にしない。"""
    rows = [row([200, 100, 100, 100], "1,2", qt="multi-select") for _ in range(5)]
    assert analyze(build(tmp_path, rows))["n"] == 0


def test_reports_mean_ratio_for_context(tmp_path):
    """正解長が他の平均の何倍かも出す（報告用）。"""
    rows = [row([200, 100, 100, 100], 1) for _ in range(4)]
    assert abs(analyze(build(tmp_path, rows))["mean_ratio"] - 2.0) < 1e-9
