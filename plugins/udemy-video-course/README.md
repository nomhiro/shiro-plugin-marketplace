# udemy-video-course

動画講座のレクチャーを、スライドとナレーション台本から**AI音声付きの動画**にするハーネス。
座学（スライド中心）と実践（ハンズオン）の両方を扱う。

実践レクチャーでは、制作者が画面録画ソフトで撮る代わりに、**Claude 自身がブラウザを操作して
1状態ずつ静止画を撮り、塗りつぶし・強調を入れてから動画に組む**モードと、
操作の動きをそのまま見せる**連続録画**のモードを持つ。

## 全体像

```
[既定]   台本 ──► 音声・語末の実測 ──► slides.py ──► make-slide-lecture ──► 冒頭＋本体＋末尾 ──► mp4
           （座学のユニット／実践の本体＝record-practice-screen の塗り済み静止画）   └─ slide-reviewer
[旧型]   台本 + pptx ──────────────────────────► make-lecture-movie ──► mp4
[旧型]   録画 or 画面操作 ──► record-practice-screen ──► make-practice-movie ──► mp4
                                    │                         │
                         cue_stills（強調を目視）              │
                                    ┌─────────────────────────┘
                                    ▼
                    qa_check / leakcheck ──► transcript-reviewer ──► 差し替え
```

実践の素材づくりには4つのモードがある。クラウドIDEでのコマンド実行、
ドキュメントの読み解き、**Web管理コンソールで作成 → 確認 → 削除まで見せる回（既定）**、
そしてコンソールに画面が無いものだけ CLI で見せる回。
初学者向けには**管理コンソールを主体にし、画面に着くまでの手前（検索 → 候補 → 一覧 → 作成）も撮り、
URL で直接飛ばない**。CLI で作って画面は結果を読むだけの形は「イメージしづらい」と差し戻された。

撮影では**制作者のデスクトップに触らない**（操作はタブグループ内の対象のタブと自分のシェルだけ）。
映り込みは**OCR で黒く塗り、塗った後にもう一度 OCR して 0 件を確かめる**。

静止画から組む回では、**尺を「合成済み音声の実尺 + 2.0秒」で決める**。
文字数の見積もりをそのまま完成尺にすると、余裕分がそのまま無音になる
（実測：見積もりだと沈黙率が2割超、実尺だと約10%）。

## スキル

| スキル | 役割 |
|---|---|
| `make-slide-lecture` | **既定の作り方。** Hyperframes のスライド型（白い地・大きな文字・フェードと矢印だけ）で、座学のユニットと実践の本体を作り、冒頭・本体・末尾を1本の講義に連結する。講座の値は `course.yaml` |
| `make-lecture-movie` | 台本＋pptx → AI音声付き動画。実践は既定でスキップする |
| `make-practice-movie` | 録画＋スライド → 録画に同期した実践動画。区間の粒度・沈黙率・映り込みの作法を含む |
| `record-practice-screen` | Claude が画面を操作して実践の素材（`_rec.mp4`）を撮る。塗りつぶしと強調まで |
| `publish-video-course` | 完成した動画を Udemy の動画講座に載せる。書き込みは画面の操作が既定。セクションと講義の作成、10MB を超える動画のアップロード、記事の講義（ボーナス レクチャー）、小テスト（クイズ）の入力、改名と全数の検証、審査前の最終点検、審査結果への対応。公開・提出はしない |

## 参照ファイル

| ファイル | 役割 |
|---|---|
| `templates/practice_rec_work/` | 静止画から組む実践動画の作業ディレクトリの雛形（`make_recipe.py`＝区間の正本、`make_json.py`＝スライド台本の差し替え）。コピーして使う |
| `templates/practice_rec_video/` | 連続録画の実践動画の道具の雛形（録画・黒塗り・組み立て・短い映り込みの検査）。講座のリポジトリに写して使う（`record-practice-screen` の B-5） |
| `references/tts-readings.md` | **読み上げ表記一覧**。TTS が誤読する表記（例：`az` を「アズ」と読む）の、台本での書き方と、合成の事故の形（台本に無い文・2回読み・区切りの長さ・モデルの切り替え）。台本を書く前に見る。誤読を見つけたら追記する |
| `references/quality-standards.md` | 座学スライドと台本の品質の基準（1枚に1現象・見た目だけの図を作らない・話の順に出す・講師の一人称・固有名を言い換えない・制作の舞台裏を指さない） |
| `references/self-improvement.md` | 制作の自己改善の仕組み：失敗 → 検出器 → 関門 → 書き戻し先の表、講座側の教訓ファイル、報告の教訓欄、5本ごとのレトロ、自律で進めるときに止まる条件 |
| `templates/reshoot_prompt.md` | 実践の撮影・撮り直しを担当に任せる依頼文の雛形。講座の教訓ファイルを差し込んで使う |
| `templates/script-review_prompt.md` | 台本の初学者役レビューの依頼文の雛形。**音声を作る前に**通す。講座の教訓ファイルを差し込んで使う |
| `templates/course-lessons.md` | 講座側に1つ置く教訓ファイルの雛形（座学と実践で共通） |
| `templates/leak_rules.example.yaml` | 映り込みを塗る規則と点検の規則の雛形。講座にコピーして **git 管理外**にする |
| `references/quiz-authoring.md` | 小テストと「考えてみよう」の作り方。軸の表・形で解ける型の一覧・誤答と解説の書き方 |
| `references/windows-and-ops.md` | Windows と長い処理・ブラウザの運用（timeout が効かない・重い処理は2本まで・誤報を防ぐ・cp932・ブラウザの選び方） |
| `references/japanese-check.md` | 日本語の構成チェック（`yomiyasu`）を音声の前・制作者に見せる前の門にする手順と、台本で残すもの |
| `references/product-status.md` | 機能の状態（GA・プレビュー・終了）の表を正本にし、撮る前と公開前に見直す型 |
| `templates/fact-check_prompt.md` | 事実の照合の依頼文。台本と小テストの事実を1文ずつ一次資料と突き合わせる |
| `templates/quiz-review_prompt.md` | 小テストの確認レビューの依頼文。軸を替えた・作り直したときに通す |
| `templates/udemy_quiz_helpers.js` | Udemy の小テストを画面の操作でまとめて入れる補助関数 |
| `references/slide-format.md` | スライド型の規則（タイトルの常設・動きは2種類・表示は語の話し始め・切り替え・画面の大きさ・ハンズオンの本体の置き方） |
| `references/unit-playbook.md` | 1ユニットの作り方の手順（台本 → 音声 → 語末 → slides.py → 検査）とコマンド |
| `references/production-checklist.md` | 台本・音声・スライドの関門を1枚にまとめた点検表 |
| `templates/course.example.yaml` | 講座の設定ファイル（受講者像・置き場所・章フォルダ・Hyperframes の版・話者・読みの辞書）。講座の直下に `course.yaml` として写す |
| `templates/slide-unit/` | ユニットの雛形（`frame.md` の配色・`hyperframes.json`・`package.json`）。書体は講座が置く |
| `templates/slide_parts.example.py` | 講座の slides.py が共通に使う部品（現在地・要点の行・考えてみよう・画面のキャプチャ）の雛形 |
| `templates/slide-reviewer-extra.md` | slide-reviewer に足す講座だけの観点の雛形（講座の `.claude/slide-reviewer-extra.md`） |

## エージェント

| エージェント | 役割 |
|---|---|
| `transcript-reviewer` | 台本を画面・一次ドキュメントと突き合わせる第三者レビュー。重大度つきの指摘表を出す |
| `slide-reviewer` | スライド型のユニットを、着地のスナップショット・台本・slides.py と突き合わせる第三者レビュー（空の箱・説明の箱・タイトルの言い直し・遅すぎる表示・読み・画面の偏りなど）。講座の追加観点も読む |

## スクリプト

| スクリプト | 何をするか |
|---|---|
| `lecture_movie.py` | 座学の音声合成・スライドPNG化・動画合成。**TTS の失敗・古い音声・モデルの混在があれば終了コード 1 で止まる** |
| `practice_movie.py` | 実践の `calibrate` / `analyze` / `transcript-check` / `build`（同じく止まる） |
| `audio_manifest.py` | 音声フォルダの manifest（本文のハッシュ・モデル・声）。本文が変わった区間だけ作り直し、モデルが混ざる前に止める |
| `deps.py` | 起動時の依存チェック（工程に要るものだけ）。`python deps.py` で、どの Python に何が入っているかを表示する |
| `record` 系 | |
| `build_rec.py` | 静止画フレーム → `_rec.mp4` ＋台本の骨組み。**`--audio-dir` で音声の実尺から尺を決める** |
| `redact.py` | フレームの塗りつぶし（黒ベタ）と強調（周囲を暗くして枠）。`--probe` で座標を先に確認 |
| `box_fit.py` | 強調枠を**文字から 3px 以上離して**置き直し、すき間を検査する。空きが無ければ枠線を 4→3→2px に細くする。誤認する区間は `box_manual.json` で手置き |
| `render_frames.py` | `recipe.json` の塗り・強調を `raw/` に当てて `frames/` を描く（区間ごとの枠線の太さに対応） |
| `cue_stills.py` | 強調を当てた絵をコンタクトシート（4枚/枚）にまとめる。**組み立て前の目視検収**用 |
| `ingest_shot.py` | スクリーンショットを**寸法を確かめてから** `raw/S###.jpg` に取り込む（合わない枚は記録しない）。`fit-window` で表示倍率のある画面の窓の大きさを出す |
| `ocr_mask.py` | 撮ったフレームを OCR で読み、講座の規則ファイルに従って黒ベタで塗る（`masks.json`・`masked/`） |
| `leak_check_ocr.py` | 塗った後をもう一度 OCR し、規則に当たる語が **0 件**であることを確かめる（同じ規則ファイルを読む） |
| `stage_diagram.py` | 段階的に積み上がる構成図を draw.io で生成。**外接矩形を固定**して図の伸縮を防ぐ |
| `QA` 系 | |
| `qa_check.py` | TTS異常（ループ・途切れ・**途中の長い無音**）・沈黙率・体言止め・管理番号を**1コマンド**で検査。静止画から組む回は `--audio-only` の直後にも走らせる |
| `verify_tts.py` | 合成した wav を STT で文字に戻し、**台本と同じ内容か**を照合する（別の文を読む・前置きが付く・冒頭が抜ける合成事故の検出）。照合先は Azure Speech（キーレス）か Google Cloud Speech-to-Text（`--backend`） |
| `hira_check.py` | 音声を窓に切って Gemini に**聞こえた音のとおりひらがなで**書かせる。STT の綴りの癖と TTS の誤読を分ける（読み取り専用） |
| `check_clicks.py` | wav の先頭に埋まったヘッダと、完成動画のクリップ開始点 ±3ms のクリック（「パチッ」）を検出する |
| `leakcheck.py` | 彩度ベースで映り込みの疑いがある区間を洗い出す（探索） |
| `find_text_leak.py` | 消したい文字列のテンプレートを全編に照合する（特定） |
| `detect_events.py` | 録画から画面が変化した瞬間を秒単位で列挙し、区間境界の候補にする（**実録画のみ**） |
| `shift_lead.py` | ナレーションが画面変化に先行するよう、区間の開始を前倒しする（**実録画のみ**） |
| `完成動画の検査` | |
| `empty_frames.py` | 見出しだけで本体が空の時間が 10 秒以上続く区間を画素で探す（ゲート） |
| `still_report.py` | スライドごとに画が止まっている最長の秒数を測る（報告） |
| `final_sweep.py` | 仕様・尺・音量（LUFS）・無音・黒・cue の補間を全本で1枚の表にする（ゲート） |
| `cue_report.py` | cue（台本の一節で強調を出す同期）を使う講座で、音声との照合結果を分母つきで全数集計する（ゲート） |
| `cue_drift.py` | 同上。matched のまま別の文に当たった cue（誤一致）を拾う（ゲート） |
| `slide` 系（make-slide-lecture） | |
| `course_config.py` | 講座の `course.yaml` を作業ディレクトリから上へ探して読む。無ければ既定値。`python course_config.py` で中身を出す |
| `make_unit.py`・`make_bridge.py`・`new_storyboard.py` | ユニットの入れ物・ユニット間の区切りの札・STORYBOARD の器 |
| `tts.py`・`pad_audio.py`・`check_reading.py`・`redo_until.py` | 音声（作った直後に退避）・行頭と行末の無音・STT での照合・読めるまで作り直す |
| `word_times.py`・`make_beats.py`・`dump_beats.py`・`retime.py` | 語末の実測時刻（slides.py の `E(frame, "語")` が引く）・声を替えたときに時刻だけを移す |
| `slide_kit.py` | スライドの部品。タイトルの常設・動き2種類・表示の上限・はみ出しを、生成の時点で例外にする |
| `unit_build.py`・`render_units.py`・`render_status.py` | 組んで検査（lint・check・継ぎ目・snapshot）・1本ずつのレンダリング・何が済んだかを数える |
| `check_coverage.py`・`check_idle.py`・`check_late_reveals.py`・`check_nth.py`・`check_spacing.py`・`check_crossfade.py` | 画面の使い方・増えない時間・遅すぎる表示・同じ語の何回目・行送り・切り替えの窓 |
| `check_quiz_words.py`・`landings.py`・`shot_times.py`・`sheet.py`・`slide_table.py` | 考えてみようの語・着地の時刻・snapshot の時刻・コンタクトシート・ユニット doc の表 |
| `make_lecture.py`・`make_srt.py`・`srt_to_vtt.py`・`lecture_script_view.py`・`set_lines.py`・`set_script_lines.py` | 1本の講義に連結・字幕（手元の確認用）・台本の通し読み・台本の行の差し替え |
| `Udemy` 系 | |
| `udemy_file_server.py` | アップロードする動画を 127.0.0.1 だけで配る（Udemy のページ内スクリプトがファイルを選ぶため。`file_upload` の 10MB 上限を避ける） |
| `udemy_quiz_payload.py` | 小テストの問題を、Udemy のクイズの API（assessments）に送る本文に変える。選択肢数・正解・解説を検証する |

## 品質ゲート

座学・実践とも、各スキルの「🔴 必ず回す検査」の節が手順の正本。失敗と検出器の対応は
`references/self-improvement.md` の表にまとめてある。実践の要点は次のとおり。

**組み立てる前に2つ、`build` のあとに3つ。**

0. `ocr_mask.py` → `leak_check_ocr.py` — **映り込みを OCR で塗り、塗り残し 0 件を確かめる**（静止画から組む回）
0. `cue_stills.py --sheets` — **強調を当てた絵を全数、目で見る**（静止画から組む回）
1. `qa_check.py <台本>` — 合成音声のループ・途切れ、沈黙率（10〜20%）、体言止め、管理番号
2. `leakcheck.py <動画>` — 映り込みの疑いがある区間（ヒットは必ず目視）
3. `transcript-reviewer` — 画面と台本の突き合わせ、一次ドキュメントでの事実確認

**0 を後回しにしない。** 強調の座標の誤りは数値を読んでも分からない。
実測では4レクチャーで9件見つかり、**座標のレビューで気づけたものは0件**だった。
組んだあとに直すと音声の合成からやり直しになる。

**3 を省かない。** 機械チェックはタイムコードと文字面しか見ないため、
「画面に映っていないものを語っている」「仕様として誤っている」は1件も拾えない。

**どのゲートも抜き取りでは当たらない。** 欠陥は1本あたり1〜6件で30〜50枚に散らばる。
枚数が多くてコストが気になるときは、1枚ずつ読むのをやめて
**コンタクトシート（4枚/枚）で全数見る**（画像のコストが約1/4になる）。

## 依存

```bash
pip install -r scripts/requirements.txt
```

加えて、システム側に **ffmpeg / ffprobe**、**LibreOffice（soffice）** が要る。
スライド型には **node / npx**（`npx hyperframes@<版>`）と **faceless-explainer のスキル**（`assemble-index.mjs`・`transitions.mjs`・`audio.mjs`）、
書体 **BIZ UDPGothic**（npm の `@fontsource/biz-udpgothic`。SIL OFL）が要る。`python scripts/deps.py slide` で確かめる。
段階図を作るなら **draw.io desktop**、音声合成にはクラウドTTSの認証が要る。

## 講座固有のもの

用語規約・カリキュラム設計書・一次情報のスナップショットは**講座リポジトリ側に置く**。
このプラグインは作り方（ハーネス）だけを持つ。次も講座側に置く：

- 映り込みの規則ファイル（`templates/leak_rules.example.yaml` から作る。**git 管理外**）
- 制作の教訓ファイル（`templates/course-lessons.md` から作る。座学と実践で1つ）
- スライド型の講座の設定 `course.yaml`・部品 `videos/_shared/<講座>_parts.py`・読みの辞書 `tts-readings.tsv`・slide-reviewer の追加観点
- TTS モデルの既定（環境変数 `VIDEO_COURSE_TTS_MODEL`）、照合先（環境変数 `VERIFY_TTS_BACKEND`＝`azure`｜`google`、
  azure のエンドポイントは `SPEECH_ENDPOINT`、google と `hira_check.py` のプロジェクトは `GOOGLE_CLOUD_PROJECT`）。
  API キーなどの秘密情報はリポジトリの外に置き、画面・ログ・コミットに出さない

## 変更履歴

### 0.7.9

公開中の動画講座の作り直し（2026-12-28〜30。25本を差し替え）から足した。

- `record-practice-screen` B-5（新規）と `templates/practice_rec_video/`（新規）：専用の非表示ブラウザの連続録画で、操作の動きを見せるハンズオン動画を作る。
  講座で使った道具から、固有の名前と場所を外した（塗る語は講座の `leak_rules.yaml`、場所は `rec.config.json` から読む）。
  確かめたこと：組み立ては、公開済みの1本（2分35秒）を作り直して、各行の時刻・コマ数・抜き取った3コマの画が元と一致した。
  録画と黒塗りは、手元の検証用のページで動いた。**実際の管理コンソールでは、書き直した後の版をまだ動かしていない**（最初の1本は試し撮りから始める）
- `publish-video-course`：差し替えの前後で無料プレビューの一覧を比べる、照合は asset の `title` で行う、添付ファイルを消す手順（制作者が一覧を見て了解したものだけ）
- `tts-readings.md`：「題名」を「ていめい」と読むことがある

### 0.7.8

AI-200 の L7-1 と第6章の制作（2026-12-07）で、手で確かめていた3点を道具にした。

- `check_quiz_words.py`：考えてみようが4択（「よっつ目、」）でも選択肢を4つに切る。今までは3つ目と4つ目を1つの選択肢として数えていた。3択の出力は前と同じ。
  小テストの `<L>_quiz.md` を渡すと、`### Q` ごとに問いと `- A.`〜`- D.` の選択肢を切って同じ検査をし、正解の位置も出す（本編が無いので ◆ は出さない）
- `slide_table.py`：`--write` の先が無い・フォルダ・空のとき、Traceback（Windows ではフォルダを開いて PermissionError）ではなく
  「ユニット doc が見つかりません」と出して終了コード 2 で止める。区切りの札は doc が無いので `--write` を外す。ユニットに STORYBOARD.md が無いときも 2
- `tts.py`：作る行の台詞が前に録ったときと違えば、消えた言い方（かな・漢字・英数字の3字以上）を slides.py で探し、残っていれば行番号つきの WARN を出す（止めない）。
  台本の「届けられなかったもの」を「失敗したもの」に直して `--only` で録り直したが、画面には前の言い方が残っていた。
  前の台詞は audio_meta.json の `voices[].text`（今回から書く）と STORYBOARD.md の voiceover の両方（同じ行を2回録り直しても、slides.py を組み直すまでは知らせる）。
  画面に短く書いた語（台詞「配信不能の置き場所に残っている」→ 画面「配信不能の置き場所」）も、4字以上の重なりで拾う。比べる関数は `check_phrases.py` の `reworded_warnings()`。
  `redo_until.py` は tts.py の出力を捨てていたので、1回目の WARN の行だけ見せる
- `check_reading.py`：行ごとの一致率・兆候・書き起こしと、wav の大きさ・更新時刻を `<ユニット>/reading_check.json` に残す（`--frame` のときは前の結果に重ねる）。
  公開前に照合を見直したとき（AI-200、2026-12-13）、結果が残っておらず、外れた行を探すのに音声の長さから当たりを付け直した。
  wav のほうが新しい行は、録り直したあと照合していない行として見分けられる
- `redo_until.py --instruction <指示書>`：講座の中で声を分けているとき（AI-200 はハンズオンだけ男性の声。2026-12-27）、その声で録り直す。
  今までは course.yaml の声でしか録り直せず、1行だけ別の声になるおそれがあった
- `retime.py`（新規）：声を替えたあと、slides.py の `E()` を書き直さずに、前の声の語の並びへ新しい声の時刻を移す
- `make_lecture.py`：映像のヘッダー（SPS/PPS）が違うユニットが混ざっていたら、組に分けて出して止める。手元と借りたマシンで分けて書き出すと、
  解像度やコマ数が同じでもヘッダーが変わり、今までの検査では見つからなかった
- `templates/udemy_replace_lectures.js`（新規）：Udemy の講義の動画を、講義を消さずにまとめて差し替えるページ内スクリプト
- `publish-video-course`：説明文の AI の使用の開示を、定型文・合成音声・返金の案内だけにした。価格を先に決める、見返す講義を先に公開する、
  アップロード中のタブを前面に出しておく、無料プレビューを読み返す、コース画像の作り方を足した

### 0.7.6

AI-200 の L2-1 の制作（2026-12-04）で手間がかかった3点を、道具とレビューの依頼文に入れた。

- `redo_until.py --hira 正しい読み,疑う読み…`：英字の語の誤読（none を「なに」と読むなど）を、`hira_narrow.py` の狭い窓で数えて判定する。
  STT は英字を綴りで返すので、`--need` では読めたかを判定できなかった。正しい読みが1回以上出て、疑う読みが半分以下なら止める
- `check_phrases.py`（新規）：slides.py に書いた `E(frame, "語", nth)` を全部引いて、_beats.md に無い語を一度に並べる。
  1行を録り直すと、ほかの行も STT の綴りが変わることがあり、最初の KeyError で止まるたびに直していた。
  `unit_build.py` は slides.py が失敗したときにこれを呼ぶ
- `templates/quiz-review_prompt.md` 見る点8：レビュー役の直し案を表に通すときに確かめる3つ（形の多数派・問いの写し・正解だけ最長）を書いた。
  前の回の案をそのまま採った問いが、確認の回で高になった
- `slide_kit.py` の `text()`：行頭の空白を改行しない空白に置き換える。SVG が行頭の空白を詰めるので、コードの字下げ（with の中の行など）が消えていた（AI-200 の L2-1・L2-4・L3-1・L6-4 で、毎回手で改行しない空白を書いていた）
- `slide_kit.sync_voiceover(unit)`（新規）と `make_bridge.py` の slides.py の雛形：区切りの札を組むたびに、STORYBOARD.md の voiceover を SCRIPT.md の読み上げの行に合わせる。台本を直しても、STORYBOARD に make_bridge の雛形の文が残っていた（AI-200 の L6-1・L6-4）。既にある区切りの札の slides.py には入らない（作り直すか、`sync_voiceover(UNIT)` の1行を足す）
- `slide_kit.py` の `reveal()`：1枚の中で同じ名前の reveal を2回使ったら止める。HTML の id が重なり、後の層が描き直して、ほかの枠が最後まで見えなかった（AI-200 の L6-6。組み立ても検査も通り、2つのレビューで初めて見つかった）
- `tts.py`：読みの辞書で置き換えたあとも単独の `az <サブコマンド>` が残っている行を、音声を作る前に WARN で知らせる。辞書に句の無い `az monitor` の az を「アジュール」と読んだ（AI-200 の L6-6）
- `stt_watchdog.py`（新規）：音声認識を呼ぶ `word_times.py`・`check_reading.py` に、処理全体の上限時間を置く（既定 120 + 90 × ファイル数 秒。環境変数 `STT_DEADLINE_S` で変えられる）。超えたら終了コード 124 で止まる。
  1回の recognize の timeout だけでは止まらず、check_reading が4時間、make_beats が10分以上返らなかった。`make_beats.py` は 124 のとき1回だけやり直す

### 0.7.5

台本に入れないもの（くり返し・わざわざ説明しなくていいこと・AI くさい言い方）を、型・検査・レビューの観点にした。
ある講座で受講者のレビュー（★1）に「重複した内容が多く、時間の割に内容がない。AIで適当に作ったんだろうなと思う」と書かれ、実践33本を作り直したときの型。長さの上限は設けない。

- `japanese-check.md`：節「台本で直すもの」（くり返し・要らない説明・AI くさい言い方の表と grep）
- `make-practice-movie`：節「🔴 実践の型」（導入1枚・README の前置きを読まない・共通の準備は最初の回だけ・末尾2枚）。必ず回す検査に、音声の前の日本語の構成チェックを足した
- `record-practice-screen`：共通の準備は最初のハンズオンでだけ全部撮る
- `transcript-reviewer`：観点14（くり返し・要らない説明・AI くささ）
- `publish-video-course` §6：公開・差し替えの4週後に、講義ごとの視聴の数字を基準値と比べる
- `self-improvement.md`・`production-checklist.md`：上を失敗の表と関門に足した
### 0.7.4

`publish-video-course` に、審査の要修正「レクチャーの解説欄の外部サイトのリンク」で得た決まりを足した（AZ-104 の講座。ハンズオン 28 本の説明に README の URL を書いていた）。

- §4-2（新規）: 外部リンクは説明欄に書かず、講義の「外部リソース」に置く。画面の手順・読み取りの項目・多数を直すときのループの注意
- §6・§7: 説明欄の外部 URL が 0 件かを、審査の前の点検に入れた
- §8: この指摘への対応の仕方と、コースメッセージのページで「ページを離れますか」の確認が出てタブが止まる罠
### 0.7.3

AI-200 の L0-1 の制作（2026-11-28）で見つかった3点を直した。

- `make_bridge.py`: 区切りの札の `slides.py` が講座の部品（`course.yaml` の parts_dir の `*_parts.py`）を読み込まず、
  帯とタイトルの無い画面になっていた。部品が1つだけあれば import する行を足し、部品に `set_domain` があれば
  同じレクチャーの冒頭（`lecture-<lec>-open/slides.py`）と同じ呼び出しを写す（無ければ `None`）
- `slide-format.md` §2d・`quiz-authoring.md`: 試験・講座の案内の回（第0章など）には考えてみようを置かない。
  小テストも作らないと提案してよい（制作者の指示。理由は PLAN に残す）
- `tts.py`・`hira_check.py`・`hira_narrow.py`: 書き終えたあとプロセスが戻らず約30分止まったことが2回あった（Windows。原因は未確定）。
  1回の呼び出しに上限（`--timeout`。TTS 180 秒・Gemini 60 秒）を付け、終わる前にクライアントを閉じて `os._exit` で抜ける。
  TTS が途中の行で失敗したら、それまでに作った行を `audio_meta.json` に書いて退避してから止める

### 0.7.1

compact の型のとき、`agenda_rows`（冒頭の「このレクチャーの流れ」）と `bridge_rows`（区切りの札）も compact の大きさにした。
0.7.0 では classic の寸法（縦いっぱい・文字 4.0）のままで、AI-200 の講座が部品の側で置き換えていた。

- 行の名前 2.8（`lesson_rows` と同じ）、高さ `box_h`、隙間 20px、幅は最も長い名前から（下限 960px）。塊を画面の中央に置く
- classic の出力は変えていない（変更の前後で HTML が同じことを確かめた）

### 0.7.0

スライド型に **compact の型**を足した（`course.yaml` の `slide_style: compact`。既定は従来の classic）。

- 文字を小さくし（ふつうの文字 2.4／2.0、教材ページの行 2.8／2.4）、**箱の寸法を文字から決める**補助を `slide_kit` に足した:
  `box_h`・`box_w`・`pair_geom`・`text_rows`・`card_h`・`card_w`・`card_line_y`・`top_for`
- `lesson_rows`・`position_map` と雛形の `position`・`summary_rows`・`exam_row`・選択肢・`card` は、compact のとき寸法を文字から決め、中身の塊の中心を画面の中央に置く
- 規則は `references/slide-format.md`「2b-2. compact の型」。既存の講座の1ユニットを作業用の写しで作り直して比べ、制作者が承認した
- インストール先だけを直していた修正（AZ-104 の制作中。2026-10-31〜11-01）をソースに戻した:
  `slide_kit.reveal` の `strict_order`（画面の枚の reveal が時刻の逆順なら止める）、`hira_narrow.py` の出現ごとの数え、
  `ocr_mask.py` の文字化けの検出、`slide-reviewer` と `hira_check.py` の GCP プロジェクトの渡し方、初学者役レビューの観点12

### 0.6.0

講座ごとに写して直していた Hyperframes のスライド型の工程を、プラグインに上げた（直しが片方の講座にしか入らなくなっていた）。

- **スキル `make-slide-lecture`**：前提の確かめ方・講座の準備・1ユニットの流れ・ハンズオンの本体・1本の講義への連結・必ず回す検査
- **道具 32本**：講座の値（受講者像・章フォルダ・雛形の場所・Hyperframes の版・話者・読みの辞書・退避先）を `course.yaml` から読む（`course_config.py`）。
  シェルの3本（unit_build・render_units・render_status）は Windows でも動くように Python にした（振る舞いは同じ）
- `tts.py` の読みの辞書は、埋め込みの表をやめて講座の `tts-readings.tsv`（lecture_movie と同じ形式）にした。作った直後に `after-tts/` へ自動で退避する
- `check_clicks.py` にユニットのフォルダを渡すモードを足した（`assets/voice` と、`index.html` の時刻で完成動画を測る）
- **エージェント `slide-reviewer`**：汎用の観点は本体に、講座だけの観点は講座の `.claude/slide-reviewer-extra.md` に分けた
- references に `slide-format.md`・`unit-playbook.md`・`production-checklist.md`、templates に `course.example.yaml`・`slide-unit/`・`slide_parts.example.py`・`slide-reviewer-extra.md`
- 確かめたこと：既存の講座の4ユニット（座学・冒頭・実践の本体2本）で、移した検査の出力と、slides.py から作り直した HTML（63枚）と STORYBOARD が講座の版と一致した。
  `tts.py --dry-run` が TTS に渡す文字列も一致した
- 移さなかったもの：小テストの ref 番号を数える道具（`udemy_quiz_payload.py` と publish-video-course に置き換わった）、画面を切り出して拡大する部品（エディターは窓全体を映す）

### 0.5.0

ハンズオン中心の資格講座1本（10 セクション・講義 65・小テスト 24・約 5 時間半）を作り、Udemy の審査に出した実測から反映した。

- **音声の不具合を直した**：指示ファイルの `---` の行だけを消していたので、その後ろの運用メモまで演技指示として TTS に渡していた。
  `---` より前だけを渡す。**演技指示は既定で渡さない**（`--style` で渡す。content filter が正当な台詞を決定的に拒否するため）
- **読みの辞書**（`<repo>/tts-readings.tsv`）：台本の表記を変えずに TTS に渡す読みだけを直す。辞書を直すとその区間だけ作り直す
- **音声の自動退避**：作った直後に `<repo>/_audio-backup/<日付>/<basename>/` へ写す（合成は再現できない。手で退避していた）
- **`hira_narrow.py`**：狭い窓で読みの割れを数え、疑う読みが過半数のときだけ録り直す（STT の揺れで録り直しが終わらなかった）
- **Udemy の書き込みは画面の操作を既定に**：ページ内からの API の POST は自動モードの判定で止められた。
  小テストの罠（別の小テストに3問入った・4つ目の回答欄・D の正解のラジオ・関連する講義の候補）と補助関数、
  ボーナス レクチャーの決まり（講義名は「ボーナスレクチャー」だけ・説明欄は空。審査で差し戻された）、
  未公開の講義の全数確認（公開済みの講座に足した講義が約2週間見えなかった）、審査前の最終点検（説明が旧版のまま提出の直前まで残った）、
  審査結果への返信の扱い（Enter で投稿・自動で修正済み）
- **`udemy_quiz_payload.py --from-md --qs`**：小テストの原稿から直接読み、画面の操作用の文を書き出す。`udemy_file_server.py` は `08b` を受ける
- **出どころの扱いを講座の方針に**（`quality-standards.md` 11）：既定は「言わない」。制作者の指示と逆の基準になっていた
- **品質の基準 29〜41**：機能紹介には必ず実際の画面・字は撮るときに大きく・塗りは個人の情報だけ・生成 AI の返答は例として扱う・
  タイトルの語を枚の最初に使わない・レクチャーの型 など
- **新しい参照**：`quiz-authoring.md`（「形で解ける」問いが10回以上再発した型の一覧）・`windows-and-ops.md`・`japanese-check.md`・`product-status.md`
- **新しい依頼文**：`fact-check_prompt.md`（初回で言いすぎ6・ずれ2）・`quiz-review_prompt.md`。`script-review_prompt.md` に選択肢の表と分割
- **撮影**（`record-practice-screen`）：OAuth の承認は制作者・秘密を画面に出さない・Fork の確かめ方・github.com の型・生成 AI の実機デモ・
  撮り直しの手順。OCR が読めない残り（4回）の見方。`leak_rules.example.yaml` に GitHub の典型
- **レビュー**（`transcript-reviewer`）：制作者の指摘から足した観点 11 項目、台本と画面の対応の取り違え
- **自己改善**（`self-improvement.md`）：制作者の指摘をその場でレビューの観点にする、検出器を厳しい閾値で1回回す、
  写した道具の直しを写し元に返す。教訓の種別に「小テスト」「Udemy」など
- 沈黙率は目標値にしない（待ちの無音は許し、操作中の無音だけ直す）。実践を既定で飛ばす理由を「別の経路で組むため」に直した
- `udemy-exam-prep` 0.8.2：受講者への返信で、制作の後に状態が変わったものは「誤り」と書かない・内部の作業を書かない。
  説明の 200 語はロケールで数え方が変わる

### 0.4.0

資格講座1本（図解を中心にした座学 241 本・約 19 時間）を作り、Udemy に載せた実測から反映した。

- **照合先を選べるように**：`verify_tts.py --backend azure|google`。Gemini-TTS と同じ GCP プロジェクトで照合まで完結できる。
  既存の `--endpoint` だけの呼び方は Azure のまま動く。Google はインラインの音声が1分までなので、長い区間は無音の所で55秒以内に切って順に認識する。応答待ちに timeout を付けた
  （STT の応答待ちで数時間止まったプロセスがあった）
- **STT の癖と誤読を分ける**：`hira_check.py`。STT はヒントの語に引かれて綴り、同じ音が行ごとに別の語に割れる。
  綴りだけで誤読と決めて作り直すと空回りした（約15回作り直しても同じ綴り）。ひらがなで書き起こすと全部正しい音だった
- **クリックの検出**：`check_clicks.py`。ヘッダ付きの WAV の連結で 44 バイトが鳴っていた（受講者役の耳で発覚。動画3本を作り終えた後）。
  直すときはゼロで埋める（削ると尺と時刻がずれる）
- **Udemy の動画講座に載せる**：`publish-video-course` スキル、`udemy_file_server.py`、`udemy_quiz_payload.py`。
  `file_upload` は 10MB 上限で動画が通らないので、ページ内でファイルの選択を再現した（241 本・失敗 0）。
  クイズ（simple-quiz）51 本・158 問を API で入れた。講義名に番号を入れない・アップロード中に改名を始める・
  AI 使用の開示（審査で求められた）・問題の DELETE が効かないときは PUT で上書き、を手順にした
- **品質の基準**（`quality-standards.md` 15〜28）：表示は話し始めに（全本で約200件が話し終わりに出ていた）・
  中身の無い箱を先に出さない・箱は図だけ・教材ページ・見やすさの数値・細字と太字の重ね書き・幾何は計算で描く・
  音だけで通じるか・台本の字数の上限・考えてみようの解け方・レクチャーを通しで見る
- **読み上げ**（`tts-readings.md` C5〜C8）：ヘッダの連結とゼロ埋め、演技指示と content filter、合成の非決定性と退避、STT の癖
- **自律で進める型**（`self-improvement.md` §5）：段階ゲート、並列の上限、同じ回を2人に渡さない、台本の凍結、
  完了通知で止まらない、PID で止める、外部ツールの版の固定、状態の一覧表
- **台本レビューの依頼文**：`templates/script-review_prompt.md`

### 0.3.0

資格講座1本（座学49本・実践19本）を作り、実践13本を撮り直した実測から反映した。

- **黙って失敗しない**：TTS に失敗した区間があると終了コード 1 で止まり、動画を組まない（以前は無音の静止画で組んで 0。
  503 の2枚が無音のまま公開候補になった）。起動時に依存とどの Python で動いているかを確かめる（`deps.py`。
  PATH の Python が入れ替わって処理が黙って抜けた）。`requirements.txt` に `verify_tts.py` の依存を足した
- **音声の manifest**：本文のハッシュ・モデル・声を記録する。座学も本文が変わった区間だけ作り直す
  （台本を直したのに古い音声のまま組まれ、強調のきっかけ10件が照合に落ちた）。既存の音声と違うモデルで作ろうとすると
  止まる（モデルを切り替えたとき、変わらない区間が古いモデルのまま残った）
- **verify_tts**：認証のタイムアウトを 60 秒にし、全区間が「認識結果が空」のときは照合先の故障（終了コード 3）として
  NG と分ける（照合先のリソースが別の講座の後片付けで消え、全区間が NG になった）。座学の speech_NN の対応を直した
- **完成動画の検査**：`empty_frames.py`（承認済みの3本にも空白が見つかった）、`still_report.py`
  （20 秒を超えて静止するスライドが 242 枚）、`final_sweep.py`、`cue_report.py`（3,206 件中 64 件が補間、最大 26 秒のずれ）、
  `cue_drift.py`（誤一致で最大 27 秒のずれ）
- **実践の撮影**：管理コンソール主体・手前を撮る・URL で直接飛ばない、を既定にした（CLI 先行の形で撮った13本を撮り直した）。
  デスクトップに触らない規則、撮影が止まったら先にリソースを消して報告、後片付け（同名の確認・RG の外に残るもの・
  一覧 0 件の画面）、課金を断定しない書き方
- **OCR による黒塗りと全数点検**（`ocr_mask.py`・`leak_check_ocr.py`）、**寸法の検査つき取り込み**（`ingest_shot.py`）
- **リファレンスとテンプレート**：品質の基準、TTS の事故の形、自己改善の仕組み、撮り直しの依頼文、教訓ファイル

## 今後の課題

次の版以降で検討する（優先度「中」以下）。

- **座学の scenes.yaml 経路（Remotion）の移植**：シーンDSL・読み込み検査（YAML の罠・ラベル幅の警告）・cue の同期
  （faster-whisper。入れたら `deps.py` に `sync` を足し、cue があるのに無ければ止める）・段階表示・`cue_check.py`・
  `scene_qa.py`。汎用のコアと分野ごとの図のパックに分ける。Remotion のライセンス条件を README に書く
- **cue の照合器の表を2層に**：かな⇔漢字と一般の同音語はプラグイン、分野の語は講座側
- **Gemini API 経由の TTS**（新しい世代のモデル）：振り分け・429/5xx の再試行・402 の明示
  （WAV ヘッダの連結と演技指示の content filter は 0.4.0 で `tts-readings.md` に書いた。合成側の実装は未）
- **講座側の写しの整理**：スライド型の講座の `tools/` を、このプラグインの scripts と `course.yaml` に置き換える
- 塗りの道具：行の中の語だけを塗るモード、アバターの画像照合（`image_templates`）、読み落とした所の箱を規則に書く（`extra_boxes`）、
  拡大して読み直す点検（`--scale 2`）と帯のシート、`fixed_boxes` の `only` と当たった数の表、塗った理由の記録
- **作り直しを1本流すドライバ**（ロック → 検査 → 退避 → 音声 → 動画 → 照合 → 検査 → 要約1行）と、
  並列のレンダ作業者（キュー・排他・空きメモリ待ち・停止ファイル）
- **実践の2段ビルドの雛形**（stage1：退避 → 見積もり → TTS → 照合、stage2：実尺で組み直し → build）と、
  完成動画の全区間シート（区間ごとに 10%・90% の位置）
- **講座単位の点検ブリーフ**（全本の方針違反と座学との矛盾を拾う）と、完成動画 QA の依頼文（初学者レビューは 0.4.0 で追加）
- **アップロードの進捗の受け口**（ページ内スクリプトの進み具合を 127.0.0.1 に POST して進捗ファイルに書く小さなサーバー）と、それを読む poller。
  0.4.0 の `publish-video-course` は手順だけ書いた
- **Udemy 動画講座の差し替え**の残り（配布 zip の差し替えと読み直し、ライブラリ整理の罠。アップロードと小テストは 0.4.0 の `publish-video-course`）
- **管理コンソールの操作のくせ・VM を使う観測の決まり**（クラウドごとの参照ファイルに分ける）
- 台本の声の決まり（講師の一人称）と使わない語の表を `qa_check.py` の機械検査に入れる
- 状況表と承認の管理、Windows のプロセス管理の注意（固まった Python とロックを消す順番）
- `--concurrency` のような効かないオプションの整理、描画を変えたときの回帰確認の手順
