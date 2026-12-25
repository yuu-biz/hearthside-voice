"""Did this exchange take an errand on? The one place that decides it (decide), from the line and the model's reply together, so
that what she said and what is written down do not come apart (2026-12-24: 「〇〇を作って、送る前に確かめて」 was answered
「やっておくね」 and nothing was written, because the reply was looked for by a list of verbs).

It goes by the form of the words, not by a list of what can be asked for:
- a promise is a verb in 〜ておく・〜とく・〜てくる (or, to a request, 「〜するね」「任せて」「了解」) said of her own, not of the talk
  itself (TALK: 「覚えておくね」「待ってるね」「話してみるね」 promise no work) and not on a condition (「教えてくれたら探してくるよ」);
- a request is a line that ends as one (〜て、〜といて、〜てくれる、お願い) with a verb that is not of the talk (「聞いて」「教えて」).
What is listed is the small closed set of the talk's own verbs; anything else counts as work, so a new thing to ask for needs no
new word here. "maybe" (a promise to a line that asked for nothing) is read by the back stage, which may say it was none."""
import re

from .errand_rules import LOOKUP, LOOKUP_OFFER, LOOKUP_SAID, MAKE_FILE, MAKE_HERE, NO, OFFER, REQUEST, RISKY, TAKEN, THANKS, YES, answer_of, plain

# the verbs of the talk itself and of what one only feels or keeps in mind, before て・で (「話して」「覚えておく」)
TALK = re.compile(r"(?:話し|はなし|喋っ|しゃべっ|教え|おしえ|言っ|いっ|聞い|きい|聞か(?:せ|し)|答え|歌っ|うたっ|読ん|説明し|続け|つづけ|待っ|まっ|見|見せ|覚え|おぼえ|忘れ|"
                  r"黙っ|静かにし|落ち着い|頑張っ|がんばっ|気を(?:つけ|付け)|休ん|やすん|寝|呼ん|よん|楽しみにし|応援し|祈っ|願っ|信じ|任せ|まかせ|許し|やめ|辞め|"
                  r"内緒にし|秘密にし|測っ|はかっ|数え|かぞえ|励まし|褒め|ほめ|遊ん|付き合っ|つきあっ|笑っ|想像し|理解し|分かっ|わかっ|思っ|思い出し|心にとめ|心に留め|聞き流し|(?<![ぁ-ん一-龯])い|てい|でい)$")
VERB = r"(?<=[っいしえけせてねべめれげじみきちにびりぎん見来])"  # the end of a verb before て・で
SENTENCE = re.compile(r"[^。！!？?\n]+[。！!？?]*")
KEEP = re.compile(VERB + r"(?:[てで](?:おく|おき(?=ます))|[とど](?:く|き(?=ます)))(?:ね|よ|から|わ|ます|[、。！!…]|$)")  # 「作っておくね」「やっとくよ」
COME = re.compile(VERB + r"[てで](?:くる|き(?=ます)|みる)(?:ね|よ|から|わ|ます|[、。！!…]|$)")  # 「作ってくるね」, and 「楽しくなってくるね」: only to a request
DO = re.compile(r"(?<!にな)(?<!くな)(?:[うくぐすつぬぶむる]|し(?=ます)|り(?=ます))(?:ね|よ|から|ます(?:ね|よ)?)[。！!…]*$")  # 「作るね」「送るね」: only to a request
NOT_DO = re.compile(r"(?:気がする|感じがする|ある|いる|できる|出来る|わかる|分かる|見える|思う|言う|合う|違う|なる|待つ|話す|教える|聞く|覚える|くれる|もらう|すぎる|する(?:よね|んだね))(?:ね|よ|から)[。！!…]*$")
IF = re.compile(r"(?:くれたら|くれれば|もらえたら|もらえれば|くれるなら|言ったとき|言ってくれ|ときは?に?、|なら[、わ])")  # she waits for something first
ACK = re.compile(r"^(?:うん|はい|はーい|了解|りょうかい|わかった|分かった|オッケー|おっけー?|OK|ok|いいよ|もちろん|任せて|まかせて|承知|かしこまり|それじゃあ?|じゃあ?|よし|だよ|です|しました|ました|ね|よ|、|\s)+[。！!…]*$")
ACKED = re.compile(r"了解|りょうかい|わかった|分かった|オッケー|おっけ|OK|ok|いいよ|もちろん|任せて|まかせて|承知|かしこまり")
ECHO = re.compile(r"(?:だね|ですね|のこと(?:だ)?ね|ね)[。！!…]*$")
TELL = re.compile(r"(?:たら|前に|とき|ときに)[^。]{0,16}(?:知らせ|見せ|伝え|確かめ|確認|声(?:を)?かけ|聞く|言う)")  # 「できたら知らせるね」「送る前に見せるね」
REFUSE = re.compile(r"でき(?:ない|ません)|出来ない|無理|ごめん|難しい|分からない|わからない")
# how a line that asks ends (「〜を作って」「〜しといて」「〜してくれる？」「〜、お願い」)
ASKED = re.compile(r"(?:[てで](?:くれ(?:る|ない|ます|ません)?か?|もらえ(?:る|ない|ます|ません)?か?|もらって(?:も)?いい|もらいたい|(?:ほ|欲)しい|くれたら(?:助か|嬉し|うれし|ありがた|いい)[ぁ-ん]*|ください|下さい|ちょうだい|頂戴|いただけ(?:る|ます|ません)か?|おいて|いて)?"
                   r"|[とど]いて|(?:お願い|おねがい)(?:します|できる|していい|しても?いい)?|頼(?:む|んだ|める|みたい)|任せ(?:た|る)|よろしく)(?:です|んだ|けど|な|なあ|ね|よ|かな|、|\s)*[。！!？?…]*$")
BEG = re.compile(r"お願い|おねがい|頼(?:む|んだ|める|みたい)|任せ(?:た|る)|よろしく")
TE = re.compile(VERB + r"(?:[てで](?=お(?:い|け|く)|くれ|もら|(?:ほ|欲)し|くだ|下さ|ちょう|頂|いただ|み[てた]|き[てた]|[ねよな、。！!？?…\s]|$)|[とど]い[てで])")  # (not the って of 「はるって呼んで」)
AUX = re.compile(r"(?:[っんし見い][てで]|[てで](?:おい|い|もらっ|くれ|き|み)|[とど]い)$")  # the 「おい」 of 「覚えておいて」: the verb is the one before it
SMALL_WORDS = re.compile(r"ありがとう?|助かる|よろしく|お願い(?:します|ね)?|おねがい|頼(?:む|んだ)|任せた?|待って(?:る|て)?|楽しみ(?:にしてる)?|それ(?:で|じゃあ)?|これ(?:で)?|さっきの|今の|じゃあ?|うん|はい|そう(?:して|だね)?|いいよ|"
                         r"[はもをがのでにとねよかな、。！!？?\s]")
# a question about what was just taken on: 「誰がやるの？」「どこに残るの？」「いつ分かる？」, and nothing else in it (「案内人ってどこにいるの？」 has a thing of its own)
SAID_OF_IT = re.compile(r"誰が|だれが|どこに|どこで|いつ(?:まで|ごろ|頃)?|どう(?:やって)?(?=分か|わか|見)")
ITS_WORDS = re.compile(r"(?:結果|答え|頼みごと|アクティビティ|くらい|ぐらい|なるほど|ちなみに|それって|これって|って|残|出|見(?:れば|え|ら)?|分か|わか|終わ|でき|出来|や(?:って|る)|する|し(?:て)?|調べ|作|届|知らせ|く(?:る|れる)|来る|くれ|れば|[えるられいんだですます]|ん)")


CANNOT = "ごめん、さっきのは、わたしにはできないことだった。引き受けられないや。"


def sentences(text):
    return [x.strip() for x in SENTENCE.findall(text or "") if x.strip()]


def _of_talk(before):
    return bool(TALK.search(before) or AUX.search(before))


def _here(line):
    """A poem, a story, a riddle: made in the reply."""
    return bool(MAKE_HERE.search(line) and not (LOOKUP.search(line) or RISKY.search(line) or MAKE_FILE.search(line)))


def asks_work(line):
    """Does the line ask for something to be done outside the reply? By its form (see above), whatever the thing is."""
    if _here(line or ""):
        return False
    if RISKY.search(line or "") or REQUEST.search(line or "") and LOOKUP.search(line):
        return True
    for s in sentences(plain(line)):
        if not ASKED.search(s):
            continue
        if any(not _of_talk(s[:m.start()]) for m in TE.finditer(s)):
            return True
        if BEG.search(s) and not TE.search(s) and len(SMALL_WORDS.sub("", s)) >= 2:  # 「猫の絵、お願い」
            return True
    return False


def _said(sentence, form):
    """The end of the first promise in the sentence made in this form, or None."""
    if re.search(r"[？?]$", sentence) or IF.search(sentence):
        return None
    return next((m.end() for m in form.finditer(sentence) if not _of_talk(sentence[:m.start()])), None)


def promised(reply):
    """Did the reply say she will do something (by TAKEN's verbs, or by the form 〜ておく・〜とく of any verb not of the talk)?"""
    return any(_said(s, KEEP) or TAKEN.search(s) and not IF.search(s) for s in sentences(reply))


def promise_end(text):
    """Where the sentence that takes an errand on (「うん、調べてくるね。」「やっておくね。」) ends in text, once it has ended; else None."""
    at = 0
    for m in SENTENCE.finditer(text or ""):
        s, at = m.group(0), m.end()
        if re.search(r"[。！!]$", s) and (TAKEN.search(s) or _said(s, KEEP)):
            return at
    return None


def _agreed(reply):
    """To a request: the reply only takes it (「了解！できたら見せるね。」「うん、猫の絵を作るね。」), and does not do it here, ask or refuse."""
    ss = sentences(reply)
    if not ss or len(reply) > 80 or len(ss) > 4 or re.search(r"[「『\n]", reply) or REFUSE.search(reply) or any(re.search(r"[？?]$|かな[。…]*$", s) or IF.search(s) for s in ss):
        return False
    kinds = ["do" if _said(s, COME) or DO.search(s) and not NOT_DO.search(s) or TELL.search(s) else "ack" if ACK.search(s) else "echo" if ECHO.search(s) else "" for s in ss]
    return all(kinds) and ("do" in kinds or bool(ACKED.search(reply)))


def _again(line):
    """Only about what was just taken on (「よろしくね」「誰がやるの？」), nothing of its own (「鳥の絵もお願い」 is another one)."""
    if SAID_OF_IT.search(line):
        return bool(re.search(r"(?:[？?]|の|かな)[。、]*$", line)) and len(SMALL_WORDS.sub("", ITS_WORDS.sub("", SAID_OF_IT.sub("", line)))) < 2
    if REQUEST.search(line.replace("お願い", "")) or RISKY.search(line):
        return False
    return len(SMALL_WORDS.sub("", line)) < 2 or answer_of(line) == "yes" and not asks_work(line)


def decide(line, reply, *, live_taken=False, pending=False):
    """What the exchange did: 'ask' (she asked whether to go on: a yes writes it down), 'go' (taken on: it is written down),
    'maybe' (she promised something nobody asked for: the back stage reads whether it is an errand) or None.
    live_taken: something was taken on just before and is still under way. pending: she had asked 「進めておこうか？」 and waits."""
    line, reply = line or "", reply or ""
    if live_taken and THANKS.match(plain(line)):  # 「了解」「よろしく」 right after something was taken on: nothing new is asked for
        return None                               # (a 「うん」 to 「調べてこようか？」 does ask for it)
    if live_taken and _again(line):  # 「うん、調べてくるね」 again, about the same
        return None
    if OFFER.search(reply):
        return "ask"
    if _here(line):  # 「詩を作って」: made in the reply, nothing to carry out, unless she puts it off (「作っておくね」)
        return "go" if any(_said(s, KEEP) for s in sentences(reply)) else None
    # 「調べてこようか？…教えてくれたら探してくるよ」: it offered first, and took on nothing yet (the yes to it is errand_rules.wanted's).
    # 「調べてくるね。ついでに〜も調べてこようか？」 took the first on.
    before = []
    for s in sentences(reply):
        if LOOKUP_OFFER.search(s):
            break
        before.append(s)
    first = "".join(before)
    asked = asks_work(line)
    if TAKEN.search(first) and promised(first) or LOOKUP_SAID.search(first) and REQUEST.search(line) and not IF.search(first):
        return "go"
    if promised(first):
        return "go" if asked or pending else "maybe"
    if asked and first == "".join(sentences(reply)) and _agreed(reply):
        return "go"
    if pending and YES.search(plain(line)) and not NO.search(plain(line)) and _agreed(reply):  # a yes with more to it (「うん、それで、送る前に見せてほしいな…」)
        return "go"
    return None
