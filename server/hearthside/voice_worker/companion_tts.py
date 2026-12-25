"""The companion's voice: Irodori-TTS v5 kept loaded, one sentence per request (server/hearthside/companion/voice.py starts it).

Run with the Python of the Irodori-TTS v5 checkout, inside the house's gate (gpu0 stays held while it runs):
  <irodori>/.venv/bin/python companion_tts.py SETTINGS.json
SETTINGS (written by the server, mode 600): repo, checkpoint, precision, codec_device (cpu or cuda), voice_caption, style_caption, lock_text,
lock_file, seed, num_steps, cfg (a dict of SamplingRequest cfg_* fields), duration_scale, ref_seconds (a latent reference is cut to this; 0 = whole).

Protocol: one JSON object per line on stdin and on stdout (everything else the model prints goes to stderr).
  <- {"holding": true}                       gpu0 is held; nothing is loaded yet (the server loads the LLM first)
  -> {"cmd": "load"}
  <- {"ready": true, "load_s": 9.1, "voice_s": 1.2}   model loaded; the voice (lock_file) made from the caption if missing
  -> {"cmd": "speak", "text": "...", "out": "/path.wav", "seed": 1, "ref": "/voice.wav", "num_steps": 24}   ref, num_steps: optional
     ref may be a latent (.pt, latent_ref.py); with it "reading": {"cfg_guidance_mode": "alternating", "rescale_k": 1.2, "rescale_sigma": 3.0}
  <- {"ok": true, "out": "...", "seconds": 2.4, "synth_s": 0.4}  or {"ok": false, "error": "..."}
     duration_scale (>1 slower) and eq (a list of bands, clip_tidy.check_eq): optional, for this clip: the character's speed and sound
  -> {"cmd": "character", "voice_caption": "...", "style_caption": "...", "lock_text": "...", "lock_file": "/x.wav", "seed": 1}
  <- {"ok": true, "voice_s": 1.2}   another character's own voice (the caption's) from now on; the model stays loaded
  stdin closed: exit (the gate then releases gpu0).
The character's voice: made once from the voice caption (the model's own voices) into lock_file and then used as the
reference of every sentence, so it does not drift. A speak request may name another reference (a voice the owner chose
in the server; the server decides which clients may use which voice).
"""
import json
import os
import sys
import tempfile
import time


def chunk_decode(codec, seconds=2.0):
    """Decode the codec `seconds` at a time (1 s of context on each side, cut off again). Whole-sentence decoding took VRAM
    in proportion to the sentence: 8.3 GB at 14 s, 11 GB at 28 s, next to a 4.9 GB LLM on a 12 GB card
    (bench/gemma-moecache-20261216, tts/). The waveform differs by less than -60 dB."""
    import torch
    from irodori_tts.inference_runtime import FRAMES_PER_SECOND
    whole, step, pad = codec.decode_latent, int(seconds * FRAMES_PER_SECOND), int(FRAMES_PER_SECOND)

    def chunked(latent):  # (B, frames, dim) -> (B, 1, samples)
        n, out = latent.shape[1], []
        for s in range(0, n, step):
            a, b = max(0, s - pad), min(n, s + step + pad)
            y = whole(latent[:, a:b])
            hop = y.shape[-1] // (b - a)
            out.append(y[..., (s - a) * hop:(min(s + step, n) - a) * hop].cpu())
        return torch.cat(out, -1)

    codec.decode_latent = chunked


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        st = json.load(f)
    proto = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)  # the model's prints go to stderr; stdout carries the protocol only

    def send(d):
        proto.write(json.dumps(d, ensure_ascii=False) + "\n")
        proto.flush()

    send({"holding": True})
    line = sys.stdin.readline()
    if not line or json.loads(line).get("cmd") != "load":
        return
    t0 = time.time()
    sys.path.insert(0, st["repo"])
    os.chdir(st["repo"])
    import latent_ref
    from clip_tidy import check_eq, tidy
    import soundfile as sf
    import torch
    from irodori_tts.inference_runtime import RuntimeKey, get_cached_runtime
    from irodori_tts.request import SamplingRequest

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    rt, _ = get_cached_runtime(RuntimeKey(checkpoint=st["checkpoint"], model_device=dev, model_precision=st.get("precision", "fp32"),
                                        codec_device=dev if st.get("codec_device") == "cuda" else "cpu"))
    load_s = time.time() - t0
    chunk_decode(rt.codec)

    checked, checked_dir = {}, tempfile.TemporaryDirectory(prefix="latent-")

    def latent(path):
        """A copy of the latent that passed latent_ref.load, cut to ref_seconds: Irodori takes a path, so it gets this one."""
        s = os.stat(path)
        key = (path, s.st_mtime_ns, s.st_size)
        if key not in checked:
            p = os.path.join(checked_dir.name, f"{len(checked)}.pt")
            torch.save(latent_ref.load(path, float(st.get("ref_seconds") or 0)), p)
            checked[key] = p
        return checked[key]

    def synth(text, out, seed, ref, steps=None, reading=None, scale=None, eq=None):
        req = dict(text=text, seed=seed, duration_scale=scale or st.get("duration_scale", 1.0), **(st.get("cfg") or {}))
        if steps or st.get("num_steps"):
            req["num_steps"] = int(steps or st["num_steps"])
        if latent_ref.is_latent(ref):
            req["ref_latent"] = latent(ref)
            req.update(latent_ref.check_reading(reading))
        elif ref:
            req["ref_wav"] = ref
        else:
            req["voice_caption"] = st.get("voice_caption") or None
        if st.get("style_caption"):
            req["style_caption"] = st["style_caption"]
        r = rt.synthesize(SamplingRequest(**req), log_fn=None)
        x = r.audio.detach().to("cpu", torch.float32).numpy()
        rate = r.sample_rate
        del r
        if dev == "cuda":
            torch.cuda.empty_cache()  # give back what this sentence needed: the LLM shares the card
        x = x[0] if x.ndim == 2 else x
        x = tidy(x, rate, check_eq(eq))
        tmp = out + ".tmp.wav"
        sf.write(tmp, x, rate, subtype="PCM_16")
        os.replace(tmp, out)
        return len(x) / rate

    def own_voice():
        """The character's own voice (from its caption) in lock_file, made if missing: -> (reference, seconds it took or None)."""
        lock, made = st.get("lock_file"), None
        if lock and not os.path.exists(lock):
            t1 = time.time()
            os.makedirs(os.path.dirname(lock), mode=0o700, exist_ok=True)
            synth(st["lock_text"], lock, int(st.get("seed", 1)), None)
            os.chmod(lock, 0o600)
            made = round(time.time() - t1, 2)
        return (lock if lock and os.path.exists(lock) else None), made

    ref, voice_s = own_voice()
    lock = st.get("lock_file")
    # the first synthesis warms up kernels: do it now, not on the first reply
    warm = os.path.join(os.path.dirname(lock or st["repo"]), ".warm.wav")
    try:
        synth("はい。", warm, 1, ref)
        os.unlink(warm)
    except Exception as e:  # noqa: BLE001 - reported, the real requests will show the error
        print(f"warm-up failed: {e}", file=sys.stderr)
    send({"ready": True, "load_s": round(load_s, 2), "voice_s": voice_s, "device": dev})
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if m.get("cmd") == "character":  # another character: its caption's voice, its own lock file
            try:
                for k in ("voice_caption", "style_caption", "lock_text", "lock_file", "seed"):
                    if k in m:
                        st[k] = m[k]
                ref, made = own_voice()
                send({"ok": True, "voice_s": made})
            except Exception as e:  # noqa: BLE001
                send({"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"})
            continue
        if m.get("cmd") != "speak":
            continue
        t1 = time.time()
        try:
            r = m.get("ref") or ref
            if m.get("ref") and not os.path.isfile(m["ref"]):
                raise FileNotFoundError(f"no reference voice {m['ref']}")
            sec = synth(m["text"], m["out"], int(m.get("seed", st.get("seed", 1))), r, m.get("num_steps"), m.get("reading"), m.get("duration_scale"), m.get("eq"))
            send({"ok": True, "out": m["out"], "seconds": round(sec, 2), "synth_s": round(time.time() - t1, 3)})
        except Exception as e:  # noqa: BLE001
            send({"ok": False, "out": m.get("out"), "error": f"{type(e).__name__}: {str(e)[:300]}"})


if __name__ == "__main__":
    main()
