"""音声認識（Speech-to-Text）を呼ぶ道具の、処理全体の上限時間（2026-12-07 新設）。

1回の `recognize` には timeout=180 を付けてあるが、認証やチャンネルの用意で止まると効かない
（AI-200 で check_reading.py が4時間、make_beats.py が10分以上、返らないまま止まっていた。やり直すと数十秒で通った）。
処理全体に上限を置き、超えたら知らせて終了コード 124 で止める。

    import stt_watchdog
    stt_watchdog.start(len(frames), "check_reading.py")

上限の既定は 120 + 90 × ファイル数（秒）。環境変数 STT_DEADLINE_S（秒）で変えられる。
"""
from __future__ import annotations

import os
import sys
import threading

EXIT_CODE = 124


def deadline(n_files: int) -> float:
    env = os.environ.get("STT_DEADLINE_S")
    if env:
        return float(env)
    return 120.0 + 90.0 * max(1, n_files)


def start(n_files: int, label: str) -> threading.Timer:
    sec = deadline(n_files)

    def fire() -> None:
        sys.stdout.flush()
        print(f"\nFAIL: {label} が {sec:.0f} 秒で終わらなかったので止めた（音声認識の応答待ちの疑い）。"
              "そのままもう一度回す。上限は環境変数 STT_DEADLINE_S（秒）で変えられる",
              file=sys.stderr, flush=True)
        os._exit(EXIT_CODE)

    t = threading.Timer(sec, fire)
    t.daemon = True
    t.start()
    return t
