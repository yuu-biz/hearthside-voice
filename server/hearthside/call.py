"""Being called by name: is this piece of speech a call (「ねえ、ソラ」, 「ソラ、今何時？」), and what is left of a line without it.

The name and how the recognizer writes it are in the character file and nowhere else (name, heard_as, heard_call; what it
was seen to write: kept as heard_as, heard_fix). A short name is the end of other words (「するな」「来るな」), so it counts
only at the head of a sentence or right after a calling word."""
import re

CALL = r"(?:ねえ+|ネエ|ねー+|ねぇ+|ね|おーい|おい|やあ|もしもし|あのね?|ヘイ|へい|ハロー|オーケー|オッケー)"
MARK = r"、。，．,.!?！？…\s"
SEP = rf"[{MARK}ー〜~]*"
LEAD = rf"^{SEP}(?:(?:えっと|えーと|あ|あー|うーん|じゃあ|それで){SEP})?"
# right after the name, with no pause: talk about her, not to her
ABOUT = re.compile(r"^(?:が|を|に|の|は|と(?!りあえず|ころで)|って|も(?!う|し|っと)|で(?!も)|から|より|みたい|じゃな|だ(?:っ|よ|ね|と|。|$)|です|ちゃん|さん|くん|君|言(?:って|う|い))")
SENTENCE = re.compile(r"(?<=[。？?！!])")


class Call:
    def __init__(self, name, heard_as=(), heard_call=(), heard_fix=(), heard_words=None):
        self.name = name
        # other words the recognizer writes wrong, as they are written and as they should be (「あおぞら」 -> 「青空」):
        # only what means nothing else
        self.words = dict(heard_words or {})
        self.words_re = re.compile("|".join(map(re.escape, sorted(self.words, key=len, reverse=True)))) if self.words else None
        # forms the recognizer wrote for the name that are nothing else, wherever they stand (「ルマちゃんって画像生成できる？」): written as the name before anything reads the line. A ちゃん or さん on the form stays on the name.
        fixes = sorted(heard_fix, key=len, reverse=True)
        self.fix_re = re.compile("|".join(map(re.escape, fixes))) if fixes else None
        forms = sorted({name, *heard_as}, key=len, reverse=True)
        n = rf"(?:{'|'.join(map(re.escape, forms))})(?:ちゃん|さん)?"
        self.head = re.compile(rf"{LEAD}(?P<call>{CALL}{SEP})?{n}(?!{n})(?P<sep>{SEP})(?P<rest>.*)$", re.S)
        self.whole = re.compile(rf"^{SEP}(?:{'|'.join(map(re.escape, heard_call))}){SEP}$") if heard_call else None
        self.cut = re.compile(rf"(^|[。？?！!])(\s*{CALL})。\s*(?={n})")  # 「ねー。ソラ、…」: a short pause written as an end

    @classmethod
    def of(cls, character):
        return cls(character["name"], character.get("heard_as") or (), character.get("heard_call") or (), character.get("heard_fix") or (), character.get("heard_words") or {})

    def fix(self, text):
        """The text with the name written as it is where the recognizer wrote it as one of heard_fix."""
        if not text:
            return text
        if self.words_re:
            text = self.words_re.sub(lambda m: self.words[m[0]], text)
        if not self.fix_re:
            return text
        return self.fix_re.sub(lambda m: self.name + (re.search(r"(?:ちゃん|さん)$", m[0]) or [""])[0], text)

    def _rest(self, line):
        """What follows the name in this one sentence, or None: it does not begin with a call."""
        if self.whole and self.whole.match(line):
            return ""
        m = self.head.match(line)
        if not m:
            return None
        rest = m["rest"]
        if rest and not re.search(rf"[{MARK}]", m["sep"]):
            # nothing between: 「ソラ三分測って」 is a call, 「ソラが言ってた」「ソラパーク」 are not
            if ABOUT.match(rest) or re.match(r"[ァ-ヶ]", rest):
                return None
        return rest

    def called(self, text):
        """What follows the call (「」 when nothing does), or None: not called."""
        lines = SENTENCE.split(self.cut.sub(r"\1\2、", text or ""))
        for i, line in enumerate(lines):
            rest = self._rest(line)
            if rest is not None:
                return (rest + "".join(lines[i + 1:])).strip()
        return None

    def without(self, text):
        """The line without the call at its beginning (the call alone stays as it is)."""
        first, *more = SENTENCE.split(self.cut.sub(r"\1\2、", text or ""))
        rest = self._rest(first)
        return (rest + "".join(more)).strip() or text if rest is not None else text

    def only(self, text):
        return self.called(text) == ""
