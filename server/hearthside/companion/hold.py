"""What holds the server's GPU for the head when the voice is on a machine of its own (remote.HttpVoice): the gate wraps it as
it would wrap the voice worker. Its first line says it holds; it ends when its stdin does (the session lets the GPU go)."""
import json
import sys

if __name__ == "__main__":
    sys.stdout.write(json.dumps({"holding": True}) + "\n")
    sys.stdout.flush()
    for _ in sys.stdin:
        pass
