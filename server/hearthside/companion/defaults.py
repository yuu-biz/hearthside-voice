"""The defaults of the companion's settings, in one place: the table of [companion]
(DEFAULTS) and of [desk] (DESK), and how they are read. Nothing else in the companion says a value for a setting of
these two sections; what the house writes in its own settings (its settings file: where its programs are, its voice, its
model) is laid over them. Every key a part reads is here, so a part may read it with [] ."""

DEFAULTS = {
    # the profile (who the companion is): <the house's profiles folder>/<profile>.yaml. profile_file: a path to such a file
    # instead (talk-eval's --character, a character under trial); it wins when given. [companion] character, the key of
    # before 2026-12-17, is not read any more: it is an error to have it (characters.profile_path)
    "profile": "luna",  # the bundled character (examples/house/profiles/luna): her voice made from a caption; sora/ is a second example
    "profile_file": "",
    "model": "chat-model",  # the name the [llm] server knows the model by (llama-server takes any; Ollama needs its own)
    "summarize_at_tokens": 4000,
    "keep_recent_turns": 6,
    "max_context_tokens": 16000,
    "summary_max_chars": 800,
    "idle_stop_minutes": 15,
    "keep_audio_turns": 30,
    # the voice's worker: "" = the house's (places.voice_worker(): hearthside/voice_worker/companion_tts.py, Irodori v5 in Python); else a
    # command (a list: program and arguments, the settings file is added last) that speaks the same lines on stdin and
    # stdout (see companion_tts.py) and runs inside the house's gate in its place. tts_needs_ref: it cannot make the character's voice from its caption
    # (Irodori v5 MF): the voice made earlier by companion_tts.py, or a chosen voice, is its reference
    "tts_worker": [],
    "tts_needs_ref": False,
    # voices of a character with a small worker of their own on the CPU, chosen in the list of voices (light.py): {name: {label, character,
    # python, model, yomi, voice, threads, words}}. None: nothing changes
    "light_voices": {},
    "tts_precision": "fp32",
    "tts_num_steps": 40,
    "tts_codec_device": "cpu",
    # the first sound: the first piece of a reply may end at 、 (first_comma_chars) or after a particle (first_phrase_chars,
    # 0 = off) instead of waiting for 。; first_steps: Irodori's steps for that piece only (0 = tts_num_steps)
    "first_comma_chars": 12,
    "first_phrase_chars": 0,
    # ... and with the sound of listening off (reactions false), after a particle once this long (0: as with it on): with
    # nothing to fill the wait, the first words are what is heard first
    "quiet_first_phrase_chars": 6,
    "first_steps": 0,
    # a chosen voice's reference is cut to this many seconds (a copy, 600, in the companion's folder): Irodori v5 takes up
    # to 120 s, and a long one (80 s) did not fit next to Gemma 4 in 12 GB (CUDA out of memory)
    "voice_ref_seconds": 15,
    # speech to text for the microphone (POST /api/v1/companion/listen): speech.cpp's worker kept loaded on the CPU
    # (gpu0 is full with Gemma 4 and Irodori). The audio is deleted once it is text.
    # where speech.cpp is (stt_exe, stt_model_dir, vad_exe, vad_wasm_dir): the house's settings say; none otherwise
    "stt_exe": "",
    "stt_model": "qwen3-asr-1.7b",  # a name or a .gguf speech.cpp's `speech worker` takes (with stt_exe of a release that knows it)
    # how the model is told the names (the character's, stt_hints): "prompt" (Qwen3-ASR's context), "keywords" (Haas's
    # vocabulary) or "" (Kanaria takes none)
    "stt_hint_as": "prompt",
    "stt_pad_s": 0,  # near silence added at both ends
    # nothing written though there is speech: again, louder and with more silence around, for a short answer only (Haas
    # misses a lone 「うん」 in 3 of 8 otherwise)
    "stt_retry_empty": False,
    "stt_options": {},  # more options of `speech worker`'s transcribe ({"decoding": "beam"}, ...)
    "stt_model_dir": "",
    "stt_device": "cpu",
    "stt_threads": 8,
    # The recognizer shares the CPU with whatever else runs on the server (other workers: load 36 on 16 cores took 10 s+ and dropped
    # utterances, 2026-12-17). CPUWeight of its unit (systemd's default is 100; only against the units beside it, not a
    # guarantee) keeps its share when the CPU is full. 0 = leave it alone. A lower nice value needs privilege: not used.
    "stt_cpu_weight": 400,
    # A recognition that took this long (it takes 0.2-1 s on a free CPU) is answered with busy=true: the screen says the
    # machine is crowded, so a slow or missing answer is not taken for a broken microphone.
    "stt_slow_s": 3.0,
    "stt_language": "ja",
    "stt_max_seconds": 60,
    "stt_idle_minutes": 15,
    "stt_silence_db": -45,  # the loudest 50 ms of the recording quieter than this: silence (nothing is transcribed)
    # hands-free listening (2026-12-14): the client finds where someone speaks (Silero VAD) and sends each
    # utterance; the server checks it again (stt_vad: the speech in it, by speech.cpp's `speech vad`), drops what is not
    # speech, our own voice heard back (echo: like what was read aloud in the last echo_window_seconds) or nothing
    # (empty, one letter, fillers), asks again in the character's words when it is garbled, and passes the rest on.
    "stt_vad": True,
    "vad_model": "silero-vad",
    "vad_exe": "",  # speech.cpp for `speech vad` (a CPU-only release is enough: 0.01 s an utterance)
    "vad_min_speech_s": 0.1,  # less speech than this in an utterance: noise (a knock); a quick 「うん」 is 0.1 to 0.2 s
    "voiced_min_ms": 40,  # less of a voice's own sound (voiced.py) than this: key strokes, clicks (0 = not looked at)
    "ask_min_speech_s": 0.8,  # a garbled result with at least this much speech: ask again (less: dropped)
    "echo_window_seconds": 40,
    "echo_similarity": 0.6,  # this share of the heard text's letter pairs in what was read aloud: our own voice
    # a video or music on the client's PC, heard by its microphone: the client measures how alike the two sounds move (/listen alike, 0..1).
    # At other_same or more the utterance is that sound and is dropped, unless it calls her by name; under it, it is taken as said to her.
    # In a simulation (2026-12-24, clients/desktop/src/core/other.mjs): the sound alone 0.69 to 0.97 (19 in 20 at 0.79 or more), someone
    # speaking over it, as loud as it, 0.79 at most; with it in headphones 0.56 at most. 0: not looked at
    "other_same": 0.8,
    "vad_wasm_dir": "",  # speech.cpp's WebAssembly build (Silero VAD in the page)
    # the rules the page uses (GET /api/v1/companion "vad"); a resident app on a PC can follow the same
    "vad_client": {"threshold": 0.5, "threshold_playing": 0.8, "min_speech_ms": 200, "end_silence_ms": 700, "pad_ms": 300,
                   "max_speech_s": 20, "barge_in_ms": 400, "barge_in_db": 10,
                   # sooner answers (2026-12-15; early_ms 0 = as before):
                   # after early_ms of silence what was said so far goes to /listen already (early=true); when it is text
                   # and the silence goes on, the turn ends after end_done_ms (the text ends like a whole sentence, or
                   # stops the reading), end_silence_ms (not sure) or end_open_ms (it ends in the middle: 「〜けど」「駅前で」).
                   "early_ms": 200, "end_done_ms": 400, "end_open_ms": 1200,
                   # someone speaking over the reading: the words so far are looked at after peek_ms of speech and again
                   # every 200 ms (needs a quick recognizer), and 「いや」「待って」 stop the reading there and then
                   # (0: only barge_in_ms, or the end of what is said)
                   "peek_ms": 0,
                   # speaking on before the reply's first sound: the two go as one line, and the reply is written again
                   "merge": True},
    # the first sound sooner (2026-12-15; False = as before). first_alone: the LLM stops after the first piece of
    # a reply, so that Irodori has the GPU for itself (0.35 s instead of 0.8-1.0 s), and goes on once that piece is
    # speech. prime: after a reply the LLM reads the conversation up to where the next line will stand (first token
    # 0.4-0.5 s instead of 0.7-1.3 s)
    "first_alone": True,
    "prime": True,
    # the back stage of an errand (2026-12-20): the reply takes it on in a few words (「うん、調べてくるね。」), then the back
    # stage reads it again from the talk before it (what 「それ」 left out, a name the speech to text got wrong) and says what it
    # took on in a second bubble (told at the next pause, as news), or, unsure, asks once (「〇〇のことだよね？」).
    # rewrite_model: "" = the conversation's model; rewrite_url: "" = where the conversation's head is, else an OpenAI-compatible
    # server of its own; rewrite_thinking: let it think (no budget: Gemma 4 with a budget leaks its drafts into the answer). Off:
    # with Gemma 4 26B-A4B (one 12 GB GPU shared with the voice) it wrote the errand as well without it (errands.yaml: 100% both) in 3 s instead of 28 s (max 121 s);
    # rewrite_preempt: a turn that starts meanwhile stops it and it goes on after (one slot for both: the first words never wait for it)
    "rewrite": False,
    "rewrite_model": "",
    "rewrite_url": "",
    "rewrite_thinking": False,
    "rewrite_max_tokens": 4096,
    "rewrite_timeout_seconds": 45,
    "rewrite_preempt": True,
    "tell_time": True,  # the time now goes with the newest line (a model that does not know it makes one up)
    # a short sound of listening (「うん。」) while the reply is being made, from the character's `reactions` (made once,
    # with the voice in use); not in the conversation. See reaction_for. False: never
    "reactions": True,
    # which lines get one (as many as two in three; before: 7, 2, 0)
    "reaction_min_chars": 4,  # shorter lines get none
    "reaction_every": 1,  # at most one line in this many gets one
    "reaction_run": 3,  # after this many in a row, one line without (0: no limit)
    "reaction_max_s": 1.0,  # a longer clip is not used: the reply would wait for it
    "quick": True,  # the time, timers and the weather answered by rule, without the LLM (quick.py)
    # background errands (docs/worker.md): found in what is said, confirmed in one sentence, written down
    "tasks": True,
    # 「待って」「静かにしてて」: a fixed short answer instead of the model's (hold_of; the character's `holds`)
    "hold": True,
    # the pause the page leaves between the clips of a reply (not before the first), by how the sentence before ends:
    # 。！？ (sentence), 、 (comma: a long sentence cut at a comma for a quick first sound), anything else (paragraph:
    # a line or a list item). Irodori's clips have 0.04 s of silence at each end and pause 0.3-0.7 s at a comma inside a
    # sentence (median 0.35 s, 2026-12-14): a sentence's end wants a little more than that
    "gaps_ms": {"sentence": 450, "comma": 200, "paragraph": 700},
    # what was said over the voice: the word lists first; a short text they do not know (「まじで」「そうそう」) goes to
    # the conversation's model (0.3-0.4 s, 0.6 s at most while Irodori reads)
    "intent_llm": True,
    "intent_llm_max_chars": 7,  # was 12: asking takes the place of the conversation in the one slot (2-3 s more to the answer), so only for what could be an aizuchi
    "intent_llm_timeout_s": 0.8,  # past this (the model is still writing a reply or a summary: one slot), the word lists' answer (0.3-0.6 s when free)
    "stt_prompt": "",  # words the recognizer should expect, besides the character's name and stt_hints
    "mic_url": "",  # the https address of the page, shown where the mic cannot be used (an http entrance)
    # how this house says what the notes to the model say of who does the errands, {the notes' wording: the house's} (the notes call
    # them 「裏の係」; a house with its own name for it writes {"裏の係": "裏の<its name>"}: the longer wording is replaced first)
    "errand_words": {},
    # what this house's worker does (T1): worker false = there is none (nothing is taken on: she says what she cannot do, and answers
    # what she knows as what she knows); worker_can = what it does of errand_rules.KINDS (lookup, write, make, act); worker_results =
    # where the results are seen, as she says it. The part of the rules about errands (RULES.md's {{errands}}) is made from these.
    "worker": True,
    "worker_can": ["lookup", "write", "make", "act"],
    "worker_results": "画面の「アクティビティ」",
    "voice": "",  # a voice name of the house's voices (saved or voice_refs_file); "" = the character's voice made from its caption
}


DESK = {
    "idle_minutes": 5,  # a conversation the client started gives gpu0 back this long after its last line
    "rest_minutes": 5,  # told that nobody listens now (rest): everything stays loaded this long, unless another needs the GPU
    "watch_hours": 3,  # a client told "not now" hears when the GPU is free, if that comes within this
    "free_seconds": 5,  # free for this long without a break: free
    "follow_seconds": 45,  # the client goes on listening without a call for this long after the last exchange
    "warm_minutes": 20,  # the recognizer stays loaded this long after the client last sent something to wake
    "clip_quiet_seconds": 8,  # the fixed lines are made after this long without a line
}


# What a character file leaves out (characters.load_character), and what a character made from a name and a personality starts
# with (character_files.make_character): the second is written into its character.yaml so that it can be seen and changed
CHARACTER = {
    "greeting": "",
    "about": "",  # who she is in a few words, for the others of the house to know ({{others}}: 「ソラは元気で明るい女の子。」)
    "former_ids": [],
    "voice_caption": "落ち着いた大人の女性の声。やや低めで、柔らかい。",
    "style_caption": "",
    "lock_text": "こんにちは。今日は、声の調子を確かめるために、この文を読んでいます。",
    "voice_seed": 1,
    "sampling": {"temperature": 0.7, "top_p": 0.9, "top_k": 40, "min_p": 0.05},
    "max_tokens": 400,
    "voice": "",
    "voice_file": "",
    "voice_reading": {},
    "speed": 1.0,
    "eq": [],
}
NEW_CHARACTER = {
    "greeting": "こんにちは。",
    "heard_as": [],
    "reactions": {"hear": ["うん。", "うんうん。", "へえ。", "そっか。", "そうなんだ。"], "think": ["うーん。", "えっとね。", "そうだなあ。", "そうだね。"]},
    "holds": {"wait": ["うん、待ってるね。", "うん、ゆっくりでいいよ。"], "quiet": ["うん、静かにしてるね。"], "think": ["うん、ゆっくり考えてね。"]},
    "ask_again": ["ごめん、よく聞き取れなかった。もう一回言ってくれる？", "ん？ ちょっと聞こえなかったかも。もう一回いい？", "ごめんね、今のもう一回言って？"],
    "stt_hints": [],
    "stt_keywords": [],
    "voice_caption": "落ち着いた大人の女性の声。やや低めで、柔らかい。",
    "lock_text": "こんにちは。今日は、声の調子を確かめるために、この文を読んでいます。",
    "voice_seed": 1,
    "sampling": {"temperature": 0.7, "top_p": 0.9, "top_k": 40, "min_p": 0.05},
    "max_tokens": 400,
}

SECTIONS = {"companion": DEFAULTS, "desk": DESK}


def read(places, section):
    """A section as the companion uses it: its defaults, then what the house's settings say (a copy; the house's own
    dict is not changed). An unknown section has no defaults."""
    return {**SECTIONS.get(section, {}), **places.settings(section)}
