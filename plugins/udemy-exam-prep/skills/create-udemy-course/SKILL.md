---
name: create-udemy-course
description: Udemy に演習テストコースを新規作成し、タイトル・サブタイトル・説明文・学習目的・メッセージ等の基本設定をブラウザ操作（Claude in Chrome を第一手段、Playwright MCP を代替）で自動入力する。sections.md の front matter と CLAUDE.md から情報を組み立てる。スラッシュコマンド `/udemy-exam-prep:create-udemy-course` または「Udemy にコース作って」で起動。
---

# create-udemy-course

ブラウザ操作（Claude in Chrome を第一手段、Playwright MCP を代替）で Udemy に演習テスト講座を作成し、基本設定を行うオーケストレータスキル。

実装の詳細（ブラウザ手段の選び方とツールの対応表、エラー処理）は [[udemy-bulk-upload]] に従います。以下の手順は Playwright のツール名（`browser_*`）で書いてある。Claude in Chrome では同スキルの対応表で読み替える。このスキルはコース作成シナリオ固有の **入力整理** と **メッセージ生成** に集中します。

## 起動例

```
/udemy-exam-prep:create-udemy-course
Udemy にコース作って
/udemy-exam-prep:create-udemy-course https://www.udemy.com/instructor/course/XXX/manage/basics
```

## 前提条件

- Claude in Chrome が接続済み（第一手段。ユーザーのログイン済み Chrome をそのまま使える）。使えなければ Playwright MCP（プラグイン同梱）
- Playwright を使う場合のみ: Chrome ブラウザが閉じている（Playwright 起動の競合回避）。別プロファイルなのでログインはユーザーに依頼する
- `sections.md`（front matter 含む）と `CLAUDE.md` が記入済み

## 動作モード

| モード | 起動条件 | 実行ステップ |
|-------|----------|------------|
| **新規作成モード** | コース URL の指定なし | ステップ1〜7 全て |
| **既存コース更新モード** | 起動引数にコース URL あり / 「すでにコースは作ってあります」発言 | ステップ4（コース作成）をスキップ。ログイン後に対象URLへ直接遷移 |

既存コース更新モードでは、ユーザーが指定したサブページ（basics / goals / communications/messages）に応じて該当ステップだけを実行する。

## ステップ1: コース情報の準備

`sections.md` の front matter と `CLAUDE.md` から組み立てる。

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/profile.py" sections.md
```

| 項目 | 雛形 / 出典 |
|------|------|
| **コース名**（**60字上限**） | `【認定資格練習問題集】{cert} {cert_name_ja または cert_name}` |
| **サブタイトル**（120字） | 出題領域の要約 + 「フル模試{mock_exams}回・計{総問題数}問・全問詳細解説つき」。**総問題数は `profile.py` の出力の合計値を使う**（`mode: mixed` では本ごとに問題数が違うので掛け算では出ない） |
| **説明文**（200語以上） | 下記構成 |
| **カテゴリ** | IT とソフトウェア > IT資格（最も近いもの） |
| **言語** | 日本語 |
| **レベル** | すべてのレベル |
| **トピック** | Udemy の**管理語彙からしか選べない**。対象資格のトピックが未登録なら最も近い既存語彙を選ぶ |

### コース名は組み立てたら必ず字数を数える

**60字を超えると入力できない。** 雛形どおりに組むと超えることがある。
実績: 出品者の既存表記 `【認定資格練習問題集（日本語）】{code} {英語名}` に揃えたところ、
試験コードが1字長いだけで **61字**になった（既存講座のタイトルがちょうど60字だった）。

```bash
python -c "t=input(); print(len(t), 'OK' if len(t)<=60 else '超過')"
```

超過したら**短縮候補を2〜3個作ってユーザーに選ばせる**（勝手に削らない）。
日本語の括弧部分を削るのが効く（例: `【認定資格練習問題集（日本語）】` →
`【認定資格問題集（日本語）】` で2字、`（日本語）` を外して5字）。
**同じ出品者の既存講座があれば表記を揃える**（カタログ内の一貫性が受講者の信頼になる）。
既存講座のタイトルは、ログイン済みのページから API で一覧できる。**接頭辞が2系統以上ある
出品者もいる**ので、どれに揃えるかをユーザーに確認する:

```javascript
const j = await (await fetch('/api-2.0/users/me/taught-courses/?page_size=100'
  + '&fields[course]=title,id,is_published', { credentials: 'include' })).json();
JSON.stringify(j.results.map(c => [c.id, c.title, c.is_published]));
```

> 実績: ある出品者の講座には「【認定資格練習問題集】」と「【認定資格問題集（日本語）】」の
> 2系統が混在していた。同じベンダーの既存講座に揃える形で確認を取った。
> 同じ一覧で、同じ資格の下書きが既に無いか（重複作成していないか）も確かめられる。

### 説明文の構成

0. **AI 使用の開示（先頭の1文）** — 問題・解説の作成に AI を使う講座は、説明文の先頭に
   「本コースにはAIの使用が含まれています。」を入れる。動画講座の公開申請で、審査からこの1文を求められた
   （文言は変えない）。演習テスト講座でも求められる可能性がある。
   **入れるのはこの1文だけ。** 問題や解説の作成のどこに AI を使ったか、講師と AI の役割の分担などは書かない
   （2026-12-28 制作者「必要以上のことは書かないように」）。審査でそれ以上の開示を求められたら、制作者に聞く。
   **新しい講座でも、入れるかどうかはユーザーに確かめる。** 同じシリーズの既存講座が入れているかを API（`description`）で読み、
   その扱いを見せて聞く。既存の講座に足すときは、公開中の説明文を変えることになる
   > 実績: CCDV-P の新規作成では、同じシリーズの既存4講座が入れていなかったので、制作者が「入れなくていい」と判断した。
   > 旧版のこのスキルは「最初から入れておく」と書いており、確認を取るまで原稿に入っていた
1. コースの目的（1文）
2. 試験概要 — front matter の `exam_code` / `questions_per_exam` / `exam.minutes` / `exam.pass_score` / `exam.max_score` / 受験料 / 有効期限 / 配信方式
3. ドメインとウェイト（front matter の `domains`）
4. 問題集の構成 — 各演習テストの内容と問題数。**`mode: mixed` では本ごとに役割が違うので、`kind` と `questions` と `minutes` を表にして見せる**（受講者が解く順序を判断できるようにする）
5. **出題言語の設計とその理由** — front matter の `exam.language` が実試験に合わせて英語の場合、「本番と同じ英語出題＋全問日本語解説」という設計であることと、その根拠を明記する（受講者が最も知りたい差別化要素）
6. 解説の作り — 正解の理由に加えて不正解選択肢が何を意味しどこが違うかまで説明し、出典 URL を付けていること
7. 学習内容（`sections.md` のセクション一覧）

組み立てた情報を**ユーザーに提示して確認を取る**。確認が取れたら `udemy-course-meta.md` に書き出す。これがサイト入力時の Source of Truth になる。

## ステップ2: ログイン

[[udemy-bulk-upload]] の「ステップ2: ブラウザログイン」に従う。

**ログインが必要な状態に当たったら、そこで停止してユーザーに依頼する。** 資格情報を自分で入力してはいけない。

## ステップ3: 講師ダッシュボードに移動

1. `browser_navigate https://www.udemy.com/instructor/courses/`
2. `browser_snapshot --filename snap.md` でページ構造を確認（下記「スナップショットはファイルに保存する」）

**このページは再描画が激しくフレーム識別子が変わり続ける。** snapshot 直後の
click でも `Ref not found` になるため、**ref ではなく `data-purpose` で指定する**。

## ステップ4: 新しいコースを作成

ウィザードは**4画面**ある（3画面ではない）。

1. `button[data-purpose="new-course-button"]` をクリック
   （`button:has-text("新しいコース")` は「**新しいコースを複製**」にも当たって曖昧マッチで失敗する）
2. **画面1: コースタイプ** — `label[for="course-type-practice"]` をクリックして
   「演習テスト」を選ぶ。**ラジオ本体 `input` は `ud-sr-only` で隠れており、
   パネルの `<span>` がクリックを遮る**のでラベル側を押す。`[checked]` を確認して「続ける」
3. **画面2: 仮のタイトル** — ステップ1のコース名を入力。
   「残り N/60文字です。」のカウンタで字数を確認できる。この時点のタイトルは
   **仮のもので basics ページで変更できる**
4. **画面3: カテゴリー** — `browser_select_option` で選ぶ。選ぶと
   **Udemy Business 推奨コンテンツのパネルが出る**が、カードは選ばず「続ける」
   （通常コースとして作る）
5. **画面4: 週あたりの作業時間アンケート** — 4択で**必須**。選ばないと
   「コースを作成」が `disabled` のまま。内容には影響しない
6. 「コースを作成」をクリック。**goals ページへ遷移**し、URL に `course/<id>` が入る
   （この id を以降のすべてのページで使う）

各画面で snapshot を取って進捗を確認する。要素が見つからなければ
`browser_take_screenshot` でデバッグする。

### スナップショットはファイルに保存する

引数なしの `browser_snapshot` は**トークン上限を超える**（実測 63,280 文字）。
必ず `filename` を付けてファイルに保存し、`grep` で必要な要素だけ拾う。

**`filename` は Playwright MCP の許可ルート内でなければ拒否される。**
セッションのスクラッチパッドは許可ルートの外なので、そこへ書くと
`File access denied: ... is outside allowed roots` になる。
**講座リポジトリ配下（`.playwright-mcp/` など）に保存し、作業後に消す。**

```bash
grep -nE 'textbox|combobox|button "保存"' snap.md
```

### セレクタは data-purpose → label[for] → クラス部分一致 → ref の順に試す

スキル全体の方針として ref を使うが、**Udemy の画面では ref が当たらない場面が多い**。
実測で効いた指定:

| 対象 | 効いた指定 |
|---|---|
| 「新しいコース」ボタン | `button[data-purpose="new-course-button"]` |
| コースタイプのラジオ | `label[for="course-type-practice"]` |
| ランダム化トグル | `label[class*="ud-switch-container"]` |
| 保存ボタン | `button:has-text("保存")`（**`button:text-is("保存")` は当たらない**） |
| ドロップダウン内の項目 | 毎回 snapshot を取り直して**可視要素の ref**（role 検索は可視要素だけに当たる） |

## 入力前に必ず走査する: ドット付き文字列はリンク判定で落とされる

`CLAUDE.md` / `README.md` / `docs.claude.com` のような `名前.拡張子` 形の文字列は
**外部リンクと判定される**。`.md` はモルドバの ccTLD なのでホスト名として解釈される。
`settings.json` は `.json` が TLD でないため通る。

**欄によって挙動が違う:**

| 欄 | 挙動 |
|---|---|
| 想定する学習者（学習目的・必須条件・対象受講者） | **保存を拒否**し「ここに外部リンクを挿入することはできません。 リンク◯◯を削除し、次に進んでください。」を表示。`api-2.0/courses/<id>/?category=course-goals` が HTTP 400 を返す |
| コース説明・コースメッセージ（リッチテキスト） | **エラーを出さずにその欄だけ破棄する** |

**対策（手順として必ず行う）:** 画面に入れる前に、予定する全値へ
`[A-Za-z0-9_-]+\.[A-Za-z]{2,}` を走査し、該当したら一般名に書き換える。

```
CLAUDE.md の階層      -> プロジェクト指示ファイルの階層
README.md を更新      -> リポジトリの説明を更新
docs.claude.com       -> 実体ホスト（platform.claude.com / code.claude.com）
```

リッチテキスト欄は**黙って捨てられる**ので、事前走査が唯一の防御になる。
実績: 学習目的に「CLAUDE.md 階層」と書いて goals の保存が HTTP 400 で失敗した。

## ★ 長文は「クリップボード経由 + ハッシュ照合」で入れる

**日本語の長文をツールの引数として渡すと、文字単位で化けることがある。**

> 実績: 92文字のサブタイトルを `browser_fill_form` に渡したところ、
> `模擬試験3本` が **`模擬試陳83本`** になって入力された。
> 前後の文は正常で、1文字の置換＋1文字の挿入。
> **これは販売ページに出る文字列**で、目視で読み返して初めて気づいた。

販売ページ・コース説明・コースメッセージ・学習目標は**公開される文字列**なので、
「入れたつもり」で進めてはいけない。次の2段構えにする。

### 1. ツールの引数を通さずに渡す

ローカルファイル → クリップボード → `Ctrl+V` で入れる。
ツール呼び出しの JSON を一切通らないので、化ける経路が無い。

```powershell
Set-Clipboard -Value (Get-Content -Path .\desc.txt -Raw -Encoding UTF8)
```

対象欄にフォーカスしてから `Ctrl+V` を送る。

**別解: `\uXXXX` のエスケープで JS に渡す。** 日本語を ASCII の `\uXXXX` に変換してから
（Python の `json.dumps(text, ensure_ascii=True)`）`javascript_tool` のコードに埋め込むと、
ツールの引数に日本語が乗らないので化ける経路が無い。**複数の欄をまとめて API で保存する**
とき（下記「API で保存できる項目」）はこちらが速い。保存後は API で読み戻してハッシュ照合する。

> **maxlength のある欄に長文を貼ると黙って切られる。**
> タイトル60字・学習目標160字などは制限があるので、
> JSON のような長いデータを一時的に貼るなら**制限のない欄**を使う
> （実績: 学習目標の欄に貼って 160 字で切られ、JSON が壊れた）。

### 2. 入れた後にハッシュで照合する

ページ側とローカル側で SHA256 の先頭16桁を比べる。
**改行を除いて連結してから取る**と、リッチテキスト側の改行の扱いに影響されない。

```javascript
const ed = document.querySelector('div[contenteditable="true"]');
const flat = ed.innerText.split('\n').filter(s => s.trim()).map(s => s.trim()).join('');
const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(flat));
[...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('').slice(0, 16);
```

```python
hashlib.sha256("".join(l.strip() for l in text.split("\n") if l.strip()).encode()).hexdigest()[:16]
```

**保存後にリロードして、もう一度照合する。** 入力時に一致していても
保存されていないことがある（上記のコース画像と同じ）。

## 保存の確認（飛ばすと壊れる）

**保存直後の「成功アラート」とサイドバーの「完了済み」を成功の根拠にしてはいけない。**
Udemy は入力をエラーも出さずに破棄することがある（上のドット付き文字列の節を参照）。
必ず**リロードして実際の値を読む**。

### リロード直後のスナップショットは描画途中を読む

**「値が空」と「まだ描画されていない」は区別できない。** 実測:

- コースメッセージページ: 1回目 textbox **0件** -> 2回目 0件 -> **3回目でようやく2件**
- basics ページ: ロケールの選択肢が **0/105件**、サブカテゴリーの combobox 自体が存在しない

そのため検証は次の順で行う。

1. **まず期待する要素の件数を数える**（`grep -c 'textbox' snap.md` など）
2. 0 件ならスナップショットを取り直す
3. 件数が揃ってから**値そのものを読む**

コースメッセージの「完了済み」は歓迎・お祝いの**どちらか片方でも立つ**ため、
片方の欠落に気づけない。両方の本文を実際に読んで確認する。

## ステップ5: コースの基本設定（basics ページ）

URL: `/instructor/course/<id>/manage/basics/`

- タイトル（60文字制限）
- サブタイトル（120文字制限）
- 説明文（最低200語）
  - **「200語」はロケールで数え方が変わる。** 英語のロケールでは日本語が 0 語に数えられ、足りないと出る。コースの言語を日本語にすると文字数で判定される
  - 説明欄はリッチテキスト（ProseMirror）。箇条書きはツールバーのリストボタンで作る（「・」を打っても箇条書きにならない）。
    contenteditable の欄に JS で入れるときは、`focus()` → `document.execCommand('selectAll')` → `document.execCommand('insertText', false, 文)` で入れると React に伝わる
  - **旧い下書きを流用するときは、最初に今の説明・学習目標・前提・対象者を読み、作り直しの対象に入れる**（全講義を上げた後も説明が旧版のまま提出の直前まで残った）
- 言語（日本語）/ レベル（すべてのレベル）/ カテゴリ・サブカテゴリ

入力手順:
1. `browser_snapshot` で入力欄を特定
2. `browser_click` でフォーカス
3. `browser_type` で値入力（ドロップダウンは `browser_select_option`）
4. 全項目入力後、「保存」を `browser_click`

### browser_type は全置換動作（fill）

`browser_type` は内部的に Playwright の `fill()` を呼ぶため、**既存テキストを全置換**する。追記したい場合でも「フルテキストを入れ直す」ようにする。`End` キー押下 + `browser_type` の組み合わせは効かない。

### 保存ボタンの ref はページ遷移なしで再採番されることがある

basics → 別ページに移動した後で保存ボタンの ref が `e51 → e49` のように変わるケースを確認。「保存」名で直前 snapshot から ref を取り直してから click する。ref が古いと **隣の「コース設定」リンクに当たって `confirm` ダイアログ（「変更内容は保存されない可能性があります」）が出る**事故になる。

事故った場合の復旧:
1. `browser_handle_dialog accept=false`（このページに留まる）
2. 直前 snapshot で「保存」ボタンの最新 ref を取得
3. 再度クリック

### コース画像のアップロード

Udemy 仕様: **750×422 ピクセル / .jpg/.jpeg/.gif/.png / テキスト含む画像不可**

#### 入力画像の正規化

ユーザーが渡した画像は十中八九「サイズが違う / バイト数が大きすぎる / アスペクト比が違う」のいずれか。`PIL` で正規化してから渡す。

```python
from PIL import Image

src = 'courseImage.png'
im = Image.open(src).convert('RGB')
W, H = im.size

TARGET_W, TARGET_H = 750, 422
target_ratio = TARGET_W / TARGET_H
cur_ratio = W / H

if cur_ratio > target_ratio:
    new_w = int(H * target_ratio)
    x = (W - new_w) // 2
    im = im.crop((x, 0, x + new_w, H))
else:
    new_h = int(W / target_ratio)
    y = (H - new_h) // 2
    im = im.crop((0, y, W, y + new_h))

im = im.resize((TARGET_W, TARGET_H), Image.LANCZOS)
im.save('courseImage-udemy.jpg', 'JPEG', quality=90, optimize=True, progressive=True)
```

- **JPEG 推奨**（写真風画像なら 80KB 前後に収まる）
- PNG だと写真は数百KB〜数MBに膨らみアップロード失敗の原因になる
- 元画像が RGBA の場合は `convert('RGB')` 必須（JPEG は alpha 非対応）

#### ★ 「画像をトリミング」を押さないと保存されない

**ファイルを選ぶだけでは保存されない。** アップロード自体は成功し
「画像のアップロードに成功しました」と出るが、**ヘッダーの保存ボタンは無効のまま**で、
リロードすると placeholder に戻る。

> 実績: 2回アップロードして2回とも成功トーストが出たのに、
> API で確認すると `image_750x422` が `.../placeholder.jpg` のままだった。

手順:

1. ファイルを選ぶ（成功トーストが出る）
2. **「画像をトリミング」を押す** — これでフォームが dirty になり保存ボタンが有効化される
3. 保存ボタンを押す
4. **API で実際に入ったか確認する**（トーストを信用しない）

```javascript
const r = await fetch('/api-2.0/courses/<id>/?fields[course]=image_750x422',
                      { credentials: 'include' });
const j = await r.json();
// placeholder.jpg を含んでいたら保存されていない
```

#### S3 multipart アップロードエラー対処

UI に「One or more of the specified parts could not be found...」と出る場合、Udemy 裏側の AWS S3 multipart アップロードが失敗している。

| 原因 | 対処 |
|------|------|
| ファイル名に日本語・空白・特殊文字 | 半角英数のみに改名（例: `course-image.jpg`） |
| ファイルが大きすぎる（>2MB） | 上記 PIL スクリプトで JPEG quality 90 に変換 |
| アップロード途中の残骸が残っている | **ページをリロード**してから再アップ |
| 広告ブロッカー/プライバシー拡張が S3 リクエストを遮断 | シークレットウィンドウで開き直す |
| VPN / 企業プロキシで S3 へのマルチパート POST がドロップ | VPN を切る |
| ブラウザ依存 | Edge / Firefox / Safari で試す |

#### 画像が無いときに生成する

ユーザーから画像を渡されず、作るように頼まれたときは、画像生成モデルで作る（使えるモデルとスクリプトはユーザーの環境による。
制作者に聞くか、別のプロジェクトに既存の生成スクリプトが無いかを探す）。

- **同じシリーズの既存講座の画像を参照画像として渡す**（編集・参照入力のあるモデルなら edit で）。構図・色・文字の配置がそろい、カタログで同じシリーズに見える
- 横長（例: 1536×1024）で作り、上の「入力画像の正規化」で 750×422 に切り出す。**切り出した後の画像を見て、上下の要素が欠けていないか確かめる。**
  中央で切ると欠けるときは、切り出す位置をずらす
- 既存の画像に文字・ロゴに似たマーク・バッジのような形が入っていれば、生成した画像にも入る。下の「規約上の注意」を**生成する前に**ユーザーに伝え、
  そのうえで既存にそろえるかを決めてもらい、判断を `udemy-course-meta.md` に残す
- プロンプトと参照に渡した画像は `udemy-course-meta.md` に書く（作り直すときに同じ見た目に戻せるように）

> 実績: CCDV-P では、既存の Claude 講座2本の画像を参照に渡して 1536×1024 で生成した。中央で 16:9 に切ると上のアイコンが欠けたので、
> 上から30px の位置で切り出した。文字と星形のマークは既存講座と同じく入っており、規約上のリスクを meta に記録した。

#### 規約上の注意（テキスト・ロゴ・バッジ意匠）

Udemy ガイドラインは画像内に以下を含めることを禁止している。

- 任意のテキスト（コースタイトル含む）
- 第三者のロゴ・商標（審査でリジェクトされやすい）
- 「Udemy」ロゴを自前画像内に重ねること

**このスキルが作るのは常に他社の認定資格の非公式教材なので、次の2つが構造的なリスクになる。**

- **資格ベンダーのロゴ**（ロゴマーク・ロゴタイプの両方）
- **公式の認定バッジを模した意匠** — バッジ・シール・メダルの形に資格名を入れたもの。
  非公式教材が公式の認定バッジに見える画像を出すことは、審査のリジェクト以前に
  受講者に誤認させうる

**ユーザーから渡された画像に上記が含まれていたら、アップロード前に必ず指摘し、
ロゴ・バッジ意匠を外した画像を提案する。** そのうえでユーザーが「この画像を使う」と
判断したら、その判断に従ってアップロードし、**判断と理由を `udemy-course-meta.md` に記録する**
（審査で差し戻されたときに経緯を追えるように）。指摘を省いて黙って上げることはしない。

実績:
- ある講座では、八角形バッジに資格名と星を入れ、ベンダーのロゴマークを3箇所に配置した画像を
  渡された。指摘してテキスト・ロゴ・バッジ意匠を含まない画像に差し替えた
- 別の講座では、ベンダーのロゴと「〇〇 CERTIFIED」の盾形バッジ入りの画像を指摘したが、
  ユーザーが「問題ないので使う」と判断した。判断を meta に記録してアップロードした

あわせて**説明文に「本コースは〇〇非公式の第三者教材です」の1行を入れる**ことを推奨する
（審査リジェクトの回避と受講者の誤解防止の両方に効く）。

ユーザーが渡した画像に上記が含まれている場合は、**アップロード前に必ず指摘**する。リジェクト後の作り直しコストが高い。

## API で保存できる項目（画面操作より速く確実）

ログイン済みのページから、コースの項目の多くを API で読み書きできる。CSRF トークンは
cookie の `csrftoken` を `X-CSRFToken` ヘッダーに付ける。**保存後は必ず GET で読み戻して照合する。**

```javascript
const csrf = document.cookie.split('; ').find(c => c.startsWith('csrftoken='))?.split('=')[1];
await fetch('/api-2.0/courses/<id>/', { method: 'PATCH', credentials: 'include',
  headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf,
             'X-Requested-With': 'XMLHttpRequest' },
  body: JSON.stringify(payload) });
```

| 項目 | キー（PATCH `/api-2.0/courses/<id>/`） | 実測 |
|---|---|---|
| 学習目的・必須条件・対象受講者 | `what_you_will_learn_data` / `requirements_data` / `who_should_attend_data`（各 `{items: [...]}`） | 保存でき、読み戻しが一致した |
| サブタイトル・説明文 | `headline` / `description`（HTML。`<p>` `<strong>` `<ul><li>`。**表は使えない**ので箇条書きにする） | 保存でき、画面の保存ボタンで上書きしても一致した |
| レベル | `instructional_level_id`（1=初級 / 2=中級 / 3=専門 / 0=すべて） | 保存できた |
| カテゴリ・サブカテゴリ | `primary_category_id` / `primary_subcategory_id` | **反映されなかった**。basics ページの select で設定する |

画面で説明欄を直すときは、欄がリッチテキスト（ProseMirror）なので、**箇条書きはツールバーのリストボタンで作る**
（「・」を打っても箇条書きにならない）。入力後は innerText を原稿と突き合わせる（原稿に無い語が末尾に紛れていた例がある）。

### 公開中の講座のランディングページを直すとき

- **原稿は Udemy の現行値から作る。** `udemy-course-meta.md` の原稿は、公開後に Udemy 側で直した分が反映されていないことがある。
  GET `/api-2.0/courses/<id>/?fields[course]=title,headline,description,what_you_will_learn_data,requirements_data,who_should_attend_data`
  とコースメッセージ（下記）を読んで保存しておき（変更前の記録になる）、直したい箇所だけを置き換える。置き換え元が1回だけ現れることをスクリプトで確かめる
  > 実績: 4講座の日本語出題版への更新で、meta の原稿は旧タイトル（試験コードの変更前）や旧表記を含んでいた。そのまま入れると Udemy の新しい値を古い値に戻すところだった。
- 送る前に、字数（サブタイトル120・学習目的160・メッセージ1,000）、ドット付き文字列、Markdown の記号（`**`・バッククォート・`|`）を検査する
- 保存・PATCH・読み戻しは `udemy_publish_server.py` でまとめてできる。変える項目だけの JSON を `course` に指定し（書式と起動は
  スクリプトの冒頭と [[upload-practice-tests]]「下書きを照合してからテスト名・時間を変える」）、ページで `__p.courseSave()` →
  `__p.last()` で保存できたのを確かめる → `__p.courseApply()`。元の文面は `archive/<日付>-course-page/` に残り、保存できるまで変更は送られない。
  **文面はユーザーの了承を取ってから送る**（受講者にすぐ見える）
- PATCH のあとは GET の値が原稿と完全に一致するかを比べる。**公開ページ（`/course/<slug>/`）は API より遅れて切り替わる**（実績: 1講座は1時間近く旧文面のままだった）。反映の確認は API の読み戻しで行い、公開ページはしばらくしてから見る

演習テストの設定と投入は [[upload-practice-tests]]（テストの作成は API では 403 になる）。
動画講座の**クイズ**（simple-quiz）は別の経路で、`udemy-video-course` の `publish-video-course` が扱う。

## ステップ5.5: 想定する学習者ページ（goals ページ）

URL: `/instructor/course/<id>/manage/goals/`

- **学習目的（Learning Objectives）** — 最低4個、推奨7〜14個（160文字制限）
- **必須条件（Requirements）** — 1個以上
- **対象受講者（Target Audience）** — 1個以上

各セクションは「解答1」textbox + 「応答に追加します」ボタンで構成。

### 「応答に追加します」ボタンは空 textbox があると効かない

連続クリックで一気に N 個増やそうとしても、最後の空 textbox があると2回目以降が無視される。必ず**「直前の textbox に値を入れてから次の追加ボタンを押す」**順序で進める。

```
type(解答N) → click(応答に追加します) → type(解答N+1) → click(応答に追加します) → ...
```

### ref の予測パターン

新しく追加される textbox の ref は、**同一セクション内では一定値ずつ**増える。
**ただし増分はセクションごとに違う。**

| イベント | ref の動き |
|---------|----------|
| 最初の追加（セクション初の動的追加） | 既存ref から大ジャンプ（例 e140 → e393） |
| 同一セクション内2回目以降 | **一定値ずつ増える。増分はそのセクションの1行の構造で決まる** |
| 別セクションでの最初の追加 | 再び大ジャンプ |

実測した増分:

| セクション | 増分 | 実測値 |
|---|---|---|
| 学習目的 | **+15** | f77e369 → 384 → 399 → 414 → 429 → 444（5回連続で的中） |
| 必須条件 | **+11** | f77e464 → 475 |

**増分を他セクションに持ち込まないこと。** 必須条件で +15 を当てはめて
`Ref f77e479 not found` になり、snapshot の取り直しが必要になった。

したがって: **セクションが変わったら必ず snapshot を取り、
そのセクションでの1回目と2回目の差から増分を測ってから予測に入る。**
予測が外れたら snapshot で再確認するフォールバックは常に用意しておく。

### textbox の name 重複

3セクションすべてに「解答1」が存在する。`getByRole('textbox', { name: '解答1' })` は曖昧マッチになるため、**必ず ref で指定**する。「応答に追加します」ボタンも3個あり、`first()` / `nth(1)` / `nth(2)` を使う。

## ステップ6: コースメッセージの設定（communications/messages ページ）

`sections.md` の情報をもとに動的に組み立てる。

> **このページは読み込んだだけで「未保存の変更あり」になることがある。** 保存してリロードし
> 本文が残っていることを確かめたあとでも、`navigate` で別ページへ移ろうとすると
> `beforeunload` の確認ダイアログで止まり、ネイティブのダイアログが出るとブラウザ操作が
> 固まる（実績: ユーザーに「このサイトを離れる」を押してもらって復帰した）。
> **保存とリロードでの確認を済ませてから**、ダイアログが出うることをユーザーに伝え、
> 出たら押してもらう。**別のページへ移るときは、このタブから移らず新しいタブで開く**とダイアログを避けられる。

### 既存のメッセージを書き換える（Claude in Chrome）

**API の PATCH / PUT（`/api-2.0/courses/<id>/course-messages/<messageId>/`）は 500 になる。** 画面の「保存」は
一覧への POST（`/api-2.0/courses/<id>/course-messages/`）を送り、既存の2件（welcome / complete）をそのまま更新する。
読み取りは GET `/api-2.0/courses/<id>/course-messages/` でできる。

1. メッセージ画面の2つの編集欄（`[contenteditable="true"]`）を、今の本文と突き合わせてどちらが歓迎・お祝いかを決める
2. 欄に focus し、**Selection API で欄の中身を全部選んでから**、`text/html` を入れた `DataTransfer` で `paste` イベントを送る。
   `document.execCommand('selectAll')` は使わない。全部選べていないと、前の本文の後ろや途中に差し込まれる
   ```javascript
   ed.focus();
   const rg = document.createRange(); rg.selectNodeContents(ed);
   const sel = getSelection(); sel.removeAllRanges(); sel.addRange(rg);
   await new Promise(r => setTimeout(r, 200));
   const dt = new DataTransfer(); dt.setData('text/html', html); dt.setData('text/plain', 本文のテキスト);
   ed.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
   ```
   > 実績: `execCommand('selectAll')` のあとに paste を送ったら、本文が置き換わらず、前の本文の後ろに足されたり（字数が倍）途中に差し込まれたりした。どちらも保存前の照合で気づいた。`Range.selectNodeContents(欄)` で選び直すと、2欄とも置き換わった（2026-12 の CCAR-P）
3. 欄の innerText が原稿と一致するのを確かめてから、右上の「保存」を実マウスで押す
4. GET で、件数が2件のままで、本文（HTML）が原稿と一致するのを確かめる

> 実績: 5講座のメッセージ9件をこの手順で書き換えた。7件とも HTML まで原稿と一致し、件数も2件のままだった。

### 歓迎のメッセージ（構成）

1. 試験対策コースへの歓迎と感謝
2. コースの概要（問題数、演習テスト数）
3. 学習の進め方（4ステップ: 順番に解く → 解説確認 → 復習 → 繰り返し）
4. Q&Aセクションへの案内
5. 合格祈願

### お祝いのメッセージ（構成）

1. コース修了のお祝いと感謝
2. 本コースで習得した知識の要約（front matter の `domains` の一覧）
3. 試験に向けたアドバイス（苦手分野の復習、落ち着いて解答、合格スコアは front matter の `exam.pass_score` を使う）
4. 合格祈願と謝辞

### ★ コースメッセージは1,000字上限。超えると黙って破棄される

**エラーも警告も出ない。** 保存すると成功アラートが出てサイドバーも「完了済み」に
なるのに、リロードすると本文が空になっている。

> 実績: お祝いのメッセージを約1,300字で投入 → 画面には表示されていたが
> リロードすると0字。**2回繰り返して初めて字数だと気づいた。**
> 590字に縮めて通った。

**カウンタは「残り字数」を表示する**（残り字数 = 1,000 − 入力字数）。
709字入れると `309` と出る。**入力字数だと読み違えないこと。**

```bash
# 投入前に必ず数える
python -c "import io,sys; t=io.open(sys.argv[1],encoding='utf-8').read(); print(len(t), 'OK' if len(t)<=1000 else '超過')" msg.txt
```

これは[ドット付き文字列](#入力前に必ず走査する-ドット付き文字列はリンク判定で落とされる)と
並ぶ「黙って捨てられる」原因その2。**リッチテキスト欄は事前検査が唯一の防御**になる。

## ステップ7: 結果報告

- 作成したコースの URL をユーザーに報告
- 設定した内容の一覧を表示
- `udemy-course-meta.md` に実施結果（コース URL・入力済み項目・未実施項目）を追記
- 演習テストの投入は [[upload-practice-tests]]、初めての公開は [[udemy-bulk-upload]]「コースを初めて公開する（未公開のコース）」

## 注意事項

- Udemy UI はアクセシビリティツリーベース → `browser_snapshot` の ref / role / name を使う（CSS セレクタ禁止）
- 入力が長い説明文は一度に投入せず、適宜 `browser_snapshot` で確認
- 既存コースの「テスト追加」だけが目的なら本スキルではなく [[upload-practice-tests]] を使う
- `browser_type` は `fill()` で全置換動作 — 既存値への追記はできない
- ボタン/リンクの ref はページ内 DOM 操作で再採番されることがある。click 前に「保存」「応答に追加します」など **name で snapshot から最新 ref を取得**する
- ref 直指定が失敗したら snapshot を取り直すフォールバック。CSS selector / aria-label セレクタは Udemy の動的構造では当たらないことが多い
- 大きな画像（>2MB）は S3 multipart で失敗しやすい。PIL で 750×422 / JPEG quality 90 に正規化してから渡す
- 画像にテキスト・第三者ロゴが含まれる場合はアップロード前にユーザーへ警告
- **演習テストを追加するにはコースが有料設定済みである必要がある**
- **公開方針はプロジェクトの `CLAUDE.md` を優先して読む。** ユーザーの承認のうえで審査提出・公開を
  自動化の対象に変えているプロジェクトがある（`CLAUDE.md` の方針欄に変更日とともに書かれている）。
  その記載があればそれに従って押してよい。**記載がなければ、審査提出と公開ボタンは押さない。**
  ここは人が判断する工程（[[upload-practice-tests]] と同じ方針）

## 関連スキル

- [[udemy-bulk-upload]] — ブラウザ操作レシピ（Claude in Chrome / Playwright）
- [[upload-practice-tests]] — 既存コースへのテストアップロード
