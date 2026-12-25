"""外部エージェントを起動する関数 (waker) の最小の見本。

hearthside-errands-watch は、新しい依頼が入ると wake() を引数なしで呼ぶ。
成功なら None (または偽の値)、失敗なら理由の文字列を返す。
"""
import subprocess


def wake():
    """外部のエージェントやスクリプトを起動する。この見本は、何もしない true を呼ぶ。"""
    try:
        r = subprocess.run(["true"], capture_output=True, text=True, timeout=15)
    except OSError as e:
        return f"command failed: {e}"
    return None if r.returncode == 0 else (r.stderr.strip() or f"exit {r.returncode}")
