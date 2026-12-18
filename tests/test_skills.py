import re
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "udemy-exam-prep"
SKILLS = PLUGIN / "skills"

EXPECTED = {
    "init-exam-course", "create-sections", "create-section", "create-udemy-course",
    "upload-practice-tests", "quiz-csv-format", "research-cert-docs",
    "udemy-bulk-upload", "handle-student-feedback", "review-section",
}
# 汎用化したのに AI-103 固有の記述が残っていたら退行。
# ベンダー別レシピ表の中の製品名（例: "Azure AI Search hybrid search" という検索クエリ例）は
# 正当なので禁止しない。禁止するのは「この harness が特定資格に固定されている」痕跡のみ。
FORBIDDEN = (
    "AI-103",
    "Foundry",
    "Microsoft Learn が一次情報源",
    "D1=14",
    "生成 AI とエージェント ソリューションの実装",
    "コンピューター ビジョン ソリューションの実装",
    "情報抽出ソリューションの実装",
)


def skill_files():
    return sorted(SKILLS.glob("*/SKILL.md"))


def front_matter(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].strip() == "---", f"{path}: front matter がない"
    end = next(i for i, l in enumerate(lines[1:], 1) if l.strip() == "---")
    return "\n".join(lines[1:end])


def test_all_expected_skills_exist():
    assert {p.parent.name for p in skill_files()} == EXPECTED


def test_every_skill_has_name_and_description():
    for p in skill_files():
        fm = front_matter(p)
        assert re.search(r"^name:\s*\S+", fm, re.M), p
        assert re.search(r"^description:\s*\S+", fm, re.M), p


def test_skill_name_matches_its_directory():
    for p in skill_files():
        name = re.search(r"^name:\s*(\S+)", front_matter(p), re.M).group(1)
        assert name == p.parent.name, p


def test_no_cert_specific_leftovers():
    for p in skill_files():
        text = p.read_text(encoding="utf-8")
        for token in FORBIDDEN:
            assert token not in text, f"{p}: 資格固有語 '{token}' が残っている"


def test_scripts_are_called_through_plugin_root():
    """スキルは Python を再掲せず CLAUDE_PLUGIN_ROOT 経由でスクリプトを呼ぶ。"""
    callers = {
        "quiz-csv-format": "validate_quiz_csv.py",
        "create-section": "shuffle_options.py",
        "init-exam-course": "init_course.py",
        "create-sections": "profile.py",
        "upload-practice-tests": "validate_quiz_csv.py",
        "udemy-bulk-upload": "validate_quiz_csv.py",
        "review-section": "check_invariants.py",
    }
    for skill, script in callers.items():
        text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert "${CLAUDE_PLUGIN_ROOT}" in text, skill
        assert script in text, f"{skill} が {script} を呼んでいない"


def test_create_section_calls_the_whole_pipeline():
    text = (SKILLS / "create-section" / "SKILL.md").read_text(encoding="utf-8")
    for script in ("profile.py", "validate_quiz_csv.py", "validate_exam.py",
                   "normalize_urls.py", "shuffle_options.py"):
        assert script in text, script


def test_entrypoint_skills_document_the_namespaced_invocation():
    for skill in ("init-exam-course", "create-sections", "create-section",
                  "create-udemy-course", "upload-practice-tests"):
        text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert f"/udemy-exam-prep:{skill}" in text, skill


def test_research_skill_lists_every_supported_vendor():
    text = (SKILLS / "research-cert-docs" / "SKILL.md").read_text(encoding="utf-8")
    for vendor in ("anthropic", "microsoft", "github", "cloudflare", "ipa", "generic"):
        assert vendor in text, vendor


def test_shuffle_guidance_warns_against_a_single_fixed_seed():
    """固定シードの既知事故を退行させないための歯止め。"""
    text = (SKILLS / "create-section" / "SKILL.md").read_text(encoding="utf-8")
    assert "quiz.raw.csv" in text
    assert "seed=42" in text  # 事故の実績として明記されている
    assert "再シャッフルの罠" in text


def test_udemy_skills_record_the_six_test_limit():
    for skill in ("udemy-bulk-upload", "upload-practice-tests"):
        text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert "最大6" in text, skill


def test_udemy_skills_refuse_to_enter_credentials():
    for skill in ("udemy-bulk-upload", "create-udemy-course",
                  "upload-practice-tests"):
        text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert "資格情報を自分で入力してはいけない" in text, skill


def test_skills_do_not_press_publish():
    """公開はプロジェクトの CLAUDE.md の方針が優先。記載がなければ押さない既定は残す。

    無条件の「押さない」は、ユーザー承認のうえで公開を自動化対象にしたプロジェクトと
    食い違った。一方で既定（記載なし）で押してしまうと、受講者に見える操作を無断で行う。
    """
    for skill in ("create-udemy-course", "upload-practice-tests"):
        text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert "公開方針はプロジェクトの `CLAUDE.md` を優先して読む" in text, skill
        assert "記載がなければ、審査提出と公開ボタンは押さない" in text, skill
        assert "- **審査提出と公開ボタンは押さない。**" not in text, skill   # 無条件の旧記述


def test_upload_reads_the_project_publish_policy_first():
    """プロジェクトの CLAUDE.md で公開を自動化対象に変えている場合があり、スキルの既定と食い違った。"""
    text = _skill("upload-practice-tests")
    assert "公開方針はプロジェクトの `CLAUDE.md` を優先して読む" in text
    assert "記載がなければ、審査提出と公開ボタンは押さない" in text


# --- 実測で踏んだ罠がスキルに残っているか ----------------------------------
#
# どれも「①②の検査を通ったのに成果物が壊れる」型の事故。散文が消えると
# 次の資格で同じ事故をやり直すので、要点の在処をテストで固定する。

def _skill(name):
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def test_create_section_generates_the_style_contract_before_authoring():
    text = _skill("create-section")
    assert "--print-contract" in text
    assert "散文で書き写さない" in text


def test_create_section_makes_the_ownership_table_a_phase_1a_deliverable():
    assert "AUTHORING-GUARDRAILS.md" in _skill("create-section")
    assert "論点の所有表" in _skill("create-section")


def test_create_section_verifies_part_files_instead_of_trusting_reports():
    text = _skill("create-section")
    assert "完了報告を成果物の存在の根拠にしない" in text
    assert "1回置いてから再確認" in text


def test_upload_warns_that_the_question_list_renders_late():
    """reload 直後の0件を失敗と誤認すると、成功したテストを作り直す事故になる。"""
    text = _skill("upload-practice-tests")
    assert "期待件数に達するまで" in text


def test_upload_keeps_a_working_locator_for_the_add_question_button():
    assert 'aria-label="質問を追加"' in _skill("upload-practice-tests")


def test_course_messages_have_a_documented_length_limit():
    """字数超過は成功アラートを出しながら黙って破棄される。"""
    text = _skill("create-udemy-course")
    assert "1,000字" in text
    assert "残り字数" in text


def test_snapshot_filename_must_stay_inside_the_allowed_roots():
    assert "allowed roots" in _skill("create-udemy-course")


# --- 精読レビュー（R3 後の任意工程） ----------------------------------------

def test_review_section_runs_every_post_fix_check():
    text = _skill("review-section")
    for script in ("check_invariants.py", "validate_quiz_csv.py", "validate_exam.py"):
        assert f"${{CLAUDE_PLUGIN_ROOT}}/scripts/{script}" in text, script
    assert "write_rows" in text


def test_review_section_keeps_the_lessons_from_the_first_run():
    """機械スキャンだけでは拾えなかった実績と、共通シート・抜き取り照合の要点を固定する。"""
    text = _skill("review-section")
    assert "なぜ機械スキャンだけで済ませないか" in text
    assert "約400件" in text
    for kind in ("A:", "B:", "C:"):
        assert kind in text, kind
    assert "| 問題# | カラム | 原文抜粋 | 種別 | 推奨修正 | 要確認 |" in text
    assert "全エージェントに同一のテキスト" in text
    assert "英語ラベルを創作しない" in text
    assert "抜き取りで機械照合" in text
    assert "再シャッフルしない" in text


def test_create_section_points_to_review_and_invariants():
    text = _skill("create-section")
    assert "[[review-section]]" in text
    assert "check_invariants.py" in text
    assert "source_scope" in text
    assert "raw ドリフト" in text


# --- 出題傾向の校正・粒度・精読後の保護（ある講座6本300問の作問で踏んだ事故） ---------

def test_create_section_calibrates_question_style_before_authoring():
    """校正より前に作った本は、後の粒度見直しで約3割を差し替えた。"""
    text = _skill("create-section")
    assert "Step 2.7: 出題傾向の校正" in text
    assert "中核論点を繰り返し問う" in text
    assert "論点と正解を先に決めてから書かせる" in text
    assert "--dry-run" in text
    assert "問う中身の粒度は drill も mock も同じ" in text
    assert "ステップ6: 出題傾向の校正" in _skill("research-cert-docs")


def test_review_section_rechecks_balance_and_marks_the_section_reviewed():
    text = _skill("review-section")
    assert "${CLAUDE_PLUGIN_ROOT}/scripts/check_option_balance.py" in text
    assert "${CLAUDE_PLUGIN_ROOT}/scripts/audit_course.py" in text
    assert "${CLAUDE_PLUGIN_ROOT}/scripts/normalize_spacing.py" in text
    assert ".reviewed" in text
    assert "表の左右を逆に読み" in text


def test_udemy_skills_record_the_working_api_recipes():
    upload = _skill("upload-practice-tests")
    assert "/api-2.0/courses/<courseId>/quizzes/<quizId>/" in upload
    assert "`duration` は秒" in upload
    assert "API では読めない。**" not in upload           # 旧記述（実測と食い違った）
    assert "安全判定" in upload
    course = _skill("create-udemy-course")
    assert "what_you_will_learn_data" in course
    assert "taught-courses" in course
    assert "判断と理由を `udemy-course-meta.md` に記録する" in course
    assert "2つ目が効いた" in _skill("udemy-bulk-upload")


def test_author_brief_template_no_longer_prefers_unused_concepts():
    """「未使用の概念を優先」は周辺論点への流れを生んだ（3本で80問以上の差し戻し）。"""
    tmpl = (PLUGIN / "templates" / "exam-course" / "AUTHOR-BRIEF.md.tmpl").read_text(encoding="utf-8")
    assert "まだ一度も使われていない概念**を優先する" not in tmpl
    assert "## 12. 出題の型と粒度" in tmpl
    assert "--dry-run" in tmpl


def test_first_publish_and_upload_fingerprint_are_documented():
    """CCDV-P の新規作成から公開までで見つかった不足（0.8.9）。

    初回公開の手順（slug は変えられない）、空のカリキュラムでの追加ボタン、
    未公開コースでは投入直後に API で照合できること、AI 開示は新規でも確かめること。
    """
    bulk = _skill("udemy-bulk-upload")
    assert "コースを初めて公開する（未公開のコース）" in bulk
    assert "slug は一度決めると変えられない" in bulk
    assert "getAttribute('aria-label')" in bulk
    upload = _skill("upload-practice-tests")
    assert "upload_fingerprint.py" in upload
    assert "一度も公開していない | 投入した内容そのもの" in upload
    assert "  2. 審査提出\n" not in upload                 # 実態と違った旧ひな形
    course = _skill("create-udemy-course")
    assert "新しい講座でも、入れるかどうかはユーザーに確かめる" in course
    assert "可能性が高いので、最初から入れておく" not in course      # 旧記述
    assert "#### 画像が無いときに生成する" in course
