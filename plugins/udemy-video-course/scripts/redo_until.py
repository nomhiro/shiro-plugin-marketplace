"""誤読した行を、STT で『読めた』と判定できるまで作り直す（読めた時点で止める。読めた版を上書きしない）。

    python redo_until.py <unit-slug> <frame> --need 語1,語2 [--ban 語3,語4] [--max 6]
    python redo_until.py <unit-slug> <frame> --hira のんに,なにに [--max 6]

--hira: 正しい読み,疑う読み1,疑う読み2…（ひらがな）。hira_narrow.py の狭い窓で数え、正しい読みが1回以上出て、
        疑う読みが半分以下なら「読めた」。英字の語（none など）は STT が綴りで返すので --need では判定できない。
        hira_narrow は Vertex AI の Gemini を呼ぶ（環境変数 GOOGLE_CLOUD_PROJECT）。--need・--ban と一緒に使うと両方を満たすまで回す

--need: STT の書き起こしに**全部入っている**こと（小文字化・空白除去で比べる。例: auc,過学習）
--ban : 入っていてはいけない語（誤読の綴り。例: 英雄,競売）
--instruction: 話者の指示書（tts.py にそのまま渡す）。講座の中で声を分けているユニット（ハンズオンだけ男性の声など）では**必ず付ける**。
               付けないと course.yaml の声で録り直され、1行だけ別の声になる
tts.py は `--only <frame>` で呼ぶ（他の行は据え置き）。check_reading.py は `--frame` で1行だけ見る。
最大 --max 回で諦めて、最後の版を残し、終了コード 2（耳で確かめる語として報告する）。
作り直したあとの pad_audio・check_clicks・make_beats・sync-durations・dump_beats は手でやる。
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import course_config  # noqa: E402


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("unit")
    ap.add_argument("frame", type=int)
    ap.add_argument("--need", default="")
    ap.add_argument("--ban", default="")
    ap.add_argument("--max", type=int, default=6)
    ap.add_argument("--hira", default="", help="正しい読み,疑う読み…（ひらがな。hira_narrow.py で数える）")
    ap.add_argument("--instruction", default="", help="話者の指示書（既定: course.yaml の tts.instruction）")
    a = ap.parse_args(argv[1:])
    if a.instruction and not Path(a.instruction).is_file():
        print(f"指示書がありません: {a.instruction}", file=sys.stderr)
        return 2
    voice = ["--instruction", a.instruction] if a.instruction else []
    need = [norm(x) for x in a.need.split(",") if x]
    ban = [norm(x) for x in a.ban.split(",") if x]
    env = {"PYTHONIOENCODING": "utf-8"}
    import os
    env = {**os.environ, **env}
    proj = str(course_config.load().unit(a.unit))
    hira = [x for x in a.hira.split(",") if x]
    if a.hira and len(hira) < 2:
        print("--hira は「正しい読み,疑う読み」の2つ以上", file=sys.stderr)
        return 2
    if not (need or ban or hira):
        print("--need・--ban・--hira のどれかを指定する", file=sys.stderr)
        return 2
    for i in range(1, a.max + 1):
        r = subprocess.run([sys.executable, str(HERE / "tts.py"), proj, "--only", str(a.frame), *voice],
                           capture_output=True, env=env)
        if i == 1:   # tts.py の WARN（読みの辞書に当たらない az・slides.py に残る消した言い方。0.7.8）は出力を捨てずに見せる
            for l in r.stdout.decode("utf-8", "replace").splitlines():
                if l.startswith("WARN"):
                    print(l)
        out = subprocess.run([sys.executable, str(HERE / "check_reading.py"), proj, "--frame", str(a.frame)],
                             capture_output=True, text=True, encoding="utf-8", env=env).stdout
        line = next((l for l in out.splitlines() if re.match(rf"\s*{a.frame}\s", l)), "")
        n = norm(line)
        ok = all(x in n for x in need) and not any(x in n for x in ban)
        if ok and hira:
            ok, counts = hira_ok(proj, a.frame, hira, env)
            line = f"{counts}  {line.strip()}"
        print(f"try {i}: {'OK' if ok else 'NG'}  {line.strip()[:200]}")
        if ok:
            return 0
    print("読めた版が得られなかった（最後の版を残した）→ 耳で確かめる語として報告する")
    return 2


def hira_ok(proj: str, frame: int, hira: list[str], env: dict) -> tuple[bool, str]:
    """hira_narrow.py で数える。正しい読みが1回以上 かつ 終了コード 0（疑う読みが半分以下）で読めたとする。"""
    wav = Path(proj) / "assets" / "voice" / f"{frame:02d}.wav"
    r = subprocess.run([sys.executable, str(HERE / "hira_narrow.py"), str(wav), *hira],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=900)
    counts = next((l for l in r.stdout.splitlines() if l.startswith("数:")), "数: （出力なし）")
    m = re.search(rf"{re.escape(hira[0])}=(\d+)", counts)
    good = int(m.group(1)) if m else 0
    return r.returncode == 0 and good > 0, counts


if __name__ == "__main__":
    sys.exit(main(sys.argv))
