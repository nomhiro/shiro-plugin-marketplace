# azure-burst

手元のPCでは重い処理のあいだだけ、Azure の高性能マシン（Linux）を借りる Claude Code のスキル。
3Dの描画、動画の書き出し、大量のデータ処理などを移して早く終わらせ、結果を戻したらマシンを消す。

## 守ること

`scripts/burst.py` が止める。

- **月の上限**: 今月の実際の費用に、定常的にかかっている費用の残り日数ぶんと、借りる分を足して月末の見込みを出し、上限の手前の線を超えるなら作らない。定常の費用は、資源ごとに、この2週間と直近3日の1日の費用の中央値の大きいほう。1日だけの費用は、残りの日数に掛けない。費用を読めないときも作らない
- **消し忘れ**: 作った直後に自動停止を付ける。付けられなければ、その場で消す
- **消す範囲**: この道具が印を付けた資源だけ。リソースグループは消さない
- **送るもの**: 鍵や認証情報に見える名前のファイルは送らない
- **接続**: SSH は、借りた人の今の IP アドレスからだけ。鍵は1回ごとに作り、終わったら消す

止められるのは、このスキルで借りるマシンの分だけ。ほかの資源の費用が増えて上限を超えることまでは防げない。

## 入れ方

```
/plugin marketplace add nomhiro/shiro-plugin-marketplace
/plugin install azure-burst@shiro-plugin-marketplace
```

## 準備

1. Azure CLI（`az login` 済み）、Python 3.12 以上、`ssh` と `scp`
2. リソースグループを1つ用意する: `az group create -n <名前> -l <地域>`
3. 自動停止に使う機能を登録する（無料）: `az provider register -n Microsoft.DevTestLab`
4. `~/.claude/azure-burst/config.json` を作る

```json
{
  "monthly_limit": 50000,
  "currency": "JPY",
  "resource_group": "<手順2の名前>",
  "regions": ["eastus2", "japaneast"],
  "margin": 0.1
}
```

`monthly_limit` はサブスクリプション全体の月の上限。`margin` が 0.1 なら、上限の90%を超える見込みのときに止まる。

## 使い方

```bash
python scripts/burst.py check --one 60 --count 221 --mem 4   # 手元で足りるか
python scripts/burst.py status
python scripts/burst.py plan --cpu 64 --hours 2
python scripts/burst.py --help
```

頼まなくても、エージェントが重い処理を始める前に、PCの空き、CPU・メモリ・GPU・ディスクの必要量、時間、ほかの作業への影響、費用を合わせて見て、借りるほうがよければ自分で借りて進める。借りたときは、理由とおよその費用を1行で伝える。
気づけるように、セッションの始めに短い案内を出す（`hooks/hooks.json`）。設定ファイルのないPCでは何も出さない。
「この描画を Azure で動かして」と頼んでもよい。
手順は [SKILL.md](skills/azure-burst/SKILL.md)、マシンの選び方は [machine-guide.md](skills/azure-burst/references/machine-guide.md)。

## まだ試していないこと

GPU のマシン、Mac と Linux の手元からの利用。
