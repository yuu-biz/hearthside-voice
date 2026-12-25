"""Rules for judging heard text: barge-in intent, holds, sentence endings, echo stripping, and garbled text."""
import re

HALLUCINATIONS = ("ご視聴ありがとうございました", "チャンネル登録", "字幕")
# sounds made while thinking, nothing more (「うん」「ううん」 are words: yes and no)
FILLERS = re.compile(r"^(?:えーっと|えっと|えーと|あのー?|その|うーん|んー|まあ|えー|あー|うー|おー|え|あ|お|ー|っ)+$")
ASK_AGAIN = ["ごめん、よく聞き取れなかった。もう一回言ってくれる？", "ん？ ちょっと聞こえなかったかも。もう一回いい？", "ごめんね、今のもう一回言って？"]
UNHEARD = {
    "silent": "音声が検出できませんでした。マイクの選択と距離を確認してください",
    "empty": "聞き取れませんでした。もう一度話してください",
    "short": "音声が短すぎます。もう一度話してください",
    "garbled": "うまく聞き取れませんでした。話し直すか、修正して送信してください",
    "noise": "音声以外の音 (物音・咳など) のみでした",
    "filler": "「えー」「あの」だけでした",
    "echo": "読み上げ音声をマイクが拾ったため無視しました",
    "not_to_me": "ほかの音（動画など）が鳴っていて、話しかけた言葉には聞こえなかったため無視しました",
}

# said to her (a question, a request, you): with other sound playing, a long line without any of it is the other sound's
TO_ME = re.compile(r"[？?]|君|きみ|あなた|お前|おまえ|ねえ|教えて|聞いて|聞かせて|見て|して(?:くれ|ほしい|もらえ|よ|ね)|ちょうだい|ください|頼む|お願い|どう(?:思|かな|する)|"
                   r"(?:の|か|かな|かね|よね|でしょ|だろ|じゃない)[。、！!…]*$|しよう|しない[。、！!…]*$|ありがとう|おはよう|こんにちは|こんばんは|おやすみ|ただいま")
WORDS = re.compile(r"[一-龯々]{2,}|[ァ-ヶー]{3,}|[A-Za-z]{3,}")


def not_to_me(text, last_reply="", called=False, max_chars=12):
    """With other sound playing (a video, the TV: the client says so, other_sound): a line longer than max_chars that does not call
    her, is not said to her (TO_ME) and does not go on from her last reply (it asked something, or the line has one of its words)
    is taken for that sound. Never used alone: it can drop a line of the user's that is like a narration."""
    core = re.sub(r"[\s、。，．,.!?！？…〜~「」]", "", text or "")
    if called or len(core) <= max_chars or TO_ME.search(text or ""):
        return False
    last = (last_reply or "").strip()
    if re.search(r"[？?]$", last) or set(WORDS.findall(text)) & set(WORDS.findall(last)):
        return False
    return True

# What was said over the voice while it read aloud (the intent of a barge-in), by word lists (fast): aizuchi, a sound of listening (go on reading), stop (no, wait, that is not it:
# stop and answer it) or talk (a question, something new: stop and answer it). Matched on hiragana without marks and ー.
AIZUCHI = ("うん", "ええ", "はい", "へえ", "へぇ", "ほう", "ほお", "ふうん", "ふん", "ふむ", "なるほど", "そうなんだ", "そうなの", "そうなんですね",
           "そっか", "そうか", "そうかあ", "そうだね", "そうですね", "そうだよね", "たしかに", "確かに", "わかる", "分かる", "わかった", "分かった",
           "いいね", "いいなあ", "いいな", "すごい", "すごいね", "ほんと", "ほんとに", "本当", "本当に", "まじ", "まじか", "おお", "ああ", "あ", "お", "へ",
           "ね", "よね", "なあ", "え", "えっ", "っ", "あの", "えと", "えっと", "まあ", "うむ", "おけ", "おっけ", "了解", "りょうかい")
STOPS = ("いや", "いえ", "いいえ", "ううん", "違", "ちが", "待って", "まって", "待て", "ちょっと待", "ちょっとまって", "すとっぷ", "やめて", "止めて",
         "とめて", "もういい", "そうじゃな", "じゃなくて", "じゃない", "だめ", "静かに", "しずかに", "黙って", "だまって", "ごめん", "聞いた", "知ってる",
         "しってる", "そこまで", "おしまい", "終わり", "いらない", "要らない")
_AIZ = re.compile("^(?:" + "|".join(sorted(map(re.escape, AIZUCHI), key=len, reverse=True)) + ")+$")


def kana_core(text):
    """hiragana, without marks, spaces and ー (for the word lists)."""
    t = "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in (text or ""))
    return re.sub(r"[\s、。，．,.!?！？「」『』（）()…ー〜~・-]", "", t)


def intent_of(text):
    """aizuchi, stop or talk (see AIZUCHI)."""
    k = kana_core(text)
    if not k:
        return "aizuchi"
    if "？" not in text and "?" not in text and len(k) <= 12 and _AIZ.match(k):
        return "aizuchi"
    head = re.sub(r"^(?:あ|え|えっ|お|ん|あの|えっと)", "", k)
    if any(head.startswith(w) or (w in k and len(w) >= 3) for w in STOPS):
        return "stop"
    return "talk"


# 「ちょっと待って」「静かにしてて」「考えさせて」: a short fixed answer, and then silence (no LLM: it asks back, or starts to talk).
# The line must end with it: 「三十分も待ってたのに」 and 「待って、それって何の話？」 are ordinary lines.
_PLEASE = r"(?:て|ておいて)?(?:くれる|くれない|くれ|ください|ほしい|もらえる|もらっていい)?(?:ね|よ|な|かな)?(?:ごめんね?)?$"  # not 「待ってる」
HOLDS = {"wait": re.compile(r"(?:待っ|まっ)て" + _PLEASE),
         "quiet": re.compile(r"(?:静かにし|しずかにし|黙っ|だまっ)て" + _PLEASE),
         "think": re.compile(r"考え(?:させて" + _PLEASE[:-1] + r"|る(?:ね|から))$")}
HOLD_TEXT = {"wait": ["うん、待ってるね。", "うん、ゆっくりでいいよ。"], "quiet": ["うん、静かにしてるね。"], "think": ["うん、ゆっくり考えてね。"]}


def hold_of(text, max_chars=32):
    """wait, quiet or think when the line asks for nothing but that, else None. The last sentence, or the one before it
    (「静かにしててくれる？ 考えごとしたいから。」), decides; a question or a longer story does not count."""
    parts = [k for k in (kana_core(x) for x in re.split(r"[。！？!?\n]", text or "")) if k]
    if not parts or len("".join(parts)) > max_chars:
        return None
    for k in parts[-1:] + ([parts[-2]] if len(parts) > 1 and parts[-1].endswith(("から", "ので", "ごめん", "ごめんね")) else []):
        for kind, rx in HOLDS.items():
            if rx.search(k) and not re.search(r"何を|なにを|誰|だれ|一緒に|いっしょに", k):
                return kind
    return None


INTENT_SYSTEM = ("AI が声で長めの返事を読み上げている途中に、ユーザーが次の言葉を挟んだ（マイクの声を機械で文字にしたもの）。"
                 "どれに当たるかを、ラベルだけで答える。\n"
                 "aizuchi: 相づち・聞いているしるし・続けてほしい（例: うん、へえ、なるほど）\n"
                 "stop: 否定・訂正・制止・もういい（例: いや、違う、待って、それ知ってる）\n"
                 "talk: 質問・新しい話・頼みごと（例: それって何時まで？、ところで明日の天気は？）")

# How what was said ends, for when to answer. The recognizer puts 。 after anything, so only ？ and the words tell.
OPEN_END = re.compile(r"(?:けど|けれど|けども|んで|ので|のに|から|たら|なら|れば|とか|って|たり|ながら|し|が|を|は|に|と|も|へ|や|で|さ"
                      r"|えっと|えーと|あの|その|なんか|それで|でも|だから|そしたら|まあ)$")
DONE_WORDS = re.compile(r"(?:こんにちは|こんばんは|なに|何|もっと|ずっと|ちょっと|ほんと|本当|どうも|ありがとう|なんで|何で|まで|から[よね]|ください|下さい|やめて|待って|まって|教えて|おしえて)$")
DONE_END = re.compile(r"(?:[よねなぞぜわかだたいうくぐすつぬぶむるま]|ません|もん|じゃん|ちゃん|くん|さん|てん)$")


def ending_of(text):
    """done (a whole sentence, a question), open (stops in the middle) or unsure."""
    t = (text or "").strip()
    if re.search(r"[？?！!]$", t):
        return "done"
    t = re.sub(r"[\s。、，．,.…ー〜~]+$", "", t)
    if DONE_WORDS.search(t):
        return "done"
    if OPEN_END.search(t):
        return "open"
    return "done" if len(t) >= 3 and DONE_END.search(t) else "unsure"


def pairs(text):
    t = re.sub(r"[\s、。，．,.!?！？「」『』（）()…ー〜~・-]", "", text or "")
    return [t[i:i + 2] for i in range(len(t) - 1)] or ([t] if t else [])


def echo_score(heard, spoken):
    """The share of the heard text's letter pairs found in what was read aloud (0..1): the best of any two sentences read
    one after the other. Not all of them together: 「明日も寒いのかな」 was made up of bits of five replies (2026-12-15)."""
    h = pairs(heard)
    if not h:
        return 0.0
    best = 0
    for i in range(max(1, len(spoken) - 1)):
        said = set(pairs("".join(spoken[i:i + 2])))
        best = max(best, sum(1 for x in h if x in said))
    return round(best / len(h), 2)


def strip_echo(text, spoken, similarity):
    """The heard text without what was read aloud: the text is cut at its marks (、。！？ and spaces) and the pieces
    that are mostly what was read (echo_score >= similarity, at least 3 letter pairs) are left out; so 「違う、」 in
    「違う、そうじゃない」 spoken over the voice stays though the voice said 「違うよ」. Short pieces next to such a
    piece go too when they are in what was read. An aizuchi (「そうなんだ」, often in the reading too) and a short
    stop (「いや」「待って」) are never taken for our own voice. Returns (what is left, the score of the whole text)."""
    whole = echo_score(text, spoken)
    k = kana_core(text)
    kind = intent_of(text)
    if kind == "aizuchi" or (len(pairs(text)) < 4 and kind == "stop"):
        return text, whole  # an aizuchi taken for our voice or ours for an aizuchi: either way the reading goes on
    pieces = [x for x in re.split(r"(?<=[、。！？!?，,\s])", text) if x.strip()]
    said = kana_core("".join(spoken))
    # a piece of the word lists (「違う違う、」「そうじゃなくて、」) is ours only when the voice said just that
    marks = [len(pairs(x)) >= 3 and echo_score(x, spoken) >= similarity and (intent_of(x) == "talk" or kana_core(x) in said)
             for x in pieces]
    if not any(marks):
        if whole >= similarity and len(pairs(text)) >= 4 and not (intent_of(text) == "stop" and k not in said):
            return "", whole
        return text, whole
    keep = []
    for i, x in enumerate(pieces):
        if marks[i]:
            continue
        near = (i > 0 and marks[i - 1]) or (i + 1 < len(pieces) and marks[i + 1])
        if near and len(pairs(x)) < 3 and kana_core(x) in said and intent_of(x) == "talk":
            continue
        keep.append(x)
    return "".join(keep).strip(), whole


def tidy_heard(text):
    """The recognizers' marks made the same: 「どうかな? 傘を」 (Haas) -> 「どうかな？傘を」."""
    t = re.sub(r"[?？]", "？", (text or "").strip())
    t = re.sub(r"!", "！", t)
    return re.sub(r"(?<=[。、？！ぁ-んァ-ヶ一-龠])\s+(?=[ぁ-んァ-ヶー一-龠])", "", t)


def judge_heard(text, audio_s):
    """None when the text can go on to the conversation, else why not: empty, short (one letter), garbled (a piece
    repeated over and over, mostly symbols, far more letters than the audio can hold, or a known stock phrase of
    speech-to-text models on noise)."""
    core = re.sub(r"[\s、。，．,.!?！？「」『』（）()…ー〜~・-]", "", text or "")
    if not core:
        return "empty"
    if len(core) < 2:
        return "short"
    if re.search(r"(.{1,6}?)\1{4,}", core):
        return "garbled"
    words = len(re.findall(r"[\w\u3040-\u30ff\u3400-\u9fff]", core))
    if words < len(core) * 0.6:
        return "garbled"
    if audio_s and len(core) > 4 and len(core) > audio_s * 16 + 6:
        return "garbled"
    if any(h in core for h in HALLUCINATIONS) and len(core) < 24:
        return "garbled"
    return None
