"""What the light voice (companion_tts_chibi.py) does to a line before chibi-yomi reads it. Only the standard library, so the
server's tests run it too.

clean(text)          the marks for another voice's feelings out: [warm], <emphasis>, [小声で], 🤭. chibi knows none and would read them aloud
people(text, keep)   方 said of a person written かた (and of a choice, after この and the like, ほう), where the words around it leave no doubt. chibi-yomi reads most 方 as ほう and, when
                     unsure, a mix of the two (「その方は」 came out as ソノホタワ). What could be either is left as it is: 「若い方がいい」 is
                     ほう, 「若い方がいる」 is かた, 「この方が担当です」 is not decided here. keep: the words the house gave a
                     reading of, which are not touched."""
import re

# a tag: letters only ([warm], </emphasis>, <break time="1s"/>), or Japanese in brackets that ends as a way of speaking does ([優しく], ［小声で］)
TAG = re.compile(r"</?[A-Za-z][^<>\n]{0,80}>|[\[［【]/?[A-Za-z][A-Za-z0-9 _:,.=\"'-]{0,60}[\]］】]"
                 r"|[\[［][^\[\]［］\n]{1,16}(?:に|く|で|声|笑|笑い|泣き|ため息|息|間|調)[\]］]|[\[［](?:笑|泣|怒|照)[\]］]")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]+")

# what follows when two things are compared: 「〜の方がいい」 is ほう
BETTER = (r"(?:ずっと|もっと|断然|絶対|やっぱり|やはり|むしろ|ちょっと|少し|だいぶ|かなり|まだ)?(?:いい|良|よ[いかくさ]|好き|すき|楽|らく|ラク|早|速|遅|安|高|大き|小さ|長|短|"
          r"上|下|まし|マシ|得|詳し|合[うっいわ]|便利|簡単|強|弱|近|遠|難|むずか|似合|正し|向[いか]|嬉|うれし|助か|面白|おもしろ|おいし|美味し|人気|無難|自然|大事|大切|先(?!生|輩|方|程|日))")
# what only a person does, after が
DOES = (r"(?:い(?:る|ます|まし|ません|た|て|ない|らっしゃ|らし)|お(?:り|ら|見え|越し|いで|待ち|話し|住まい|っしゃ)|来|き(?:た|ます|まし|て)|言[いっうわ]|話し|教え|くれ|くださ|"
        r"待[ちっ]|立[ちっ]|座|住[まみんむ]|働|倒れ|亡くな|困[っりる]|(?:電話|対応|案内|説明)(?:し|いた|を|さ)|訪ね|挨拶|笑[いっう])(?![^、。]{0,4}(?:やす|にく))")
END = r"(?=[、。，．,.!！?？…」』)）\s]|$)"
TO = r"に(?!し(?!ま[いっ])|す[るれ]|決|変|替)"  # 「〜の方にする」 is a choice
OF = r"を(?!選|取|と[りっれろ]|使|買|食|飲|見)"
AFTER = rf"(?:{END}|(?=[ともやへの]|{TO}|{OF}|から|で[すしも、]|だ[っとよねがけ]|って|ばかり|たち|達|お願|お待))"  # after 方, whatever is meant to be compared aside
GA = rf"(?=が{DOES})"
MANY = r"(?=が(?:多|少な))"

ROLE = (r"(?:ご?担当|受け?付け?|係り?|初めて|はじめて|お急ぎ|お連れ|お越し|お困り|お待ち|お住まい|ご?希望|ご?家族|ご?遺族|ご?近所|ご?年配|ご?高齢|お年寄り|目上|お休み|お子さん連れ|お子様連れ|"
        r"一般|関係者|参加者|地元|多く|大勢|おおぜい|たくさん|大半|看護師|介護士|司会|配達|宅配|運転手|店員|警備|来場者|出演者|経験者|専門家)の")  # people, whatever comes next
PLACE = r"(?:お?店|会社|病院|役所|市役所|区役所|学校|ホテル|駅|銀行|郵便局|交番|施設|管理会社)の"  # its people, or towards it
OTHER = r"(?:他|ほか|別)の"
SEX = r"(?:女|男|女性|男性|若い|お?年上|年下)(?:の)?"
KIND = r"(?:優しい|やさしい|若い|親切な|素敵な|すてきな|真面目な|まじめな|立派な|誠実な|不自由な|背の高い|背の低い|詳しい|穏やかな|気さくな|温厚な|上品な|有名な|偉い|えらい)"
DOING = r"(?:困って|悩んで|苦しんで|住んで|お住まいになって|働いて|参加して|お待ちになって)(?:い?る|い?た|います|いらっしゃる)"
HONOUR = r"(?:いらっしゃる|いらっしゃった|おられる|おられた|亡くなった|亡くなられた|なさった|くださる|くださった|下さった|おっしゃる|おっしゃった)"
SURE = [re.compile(p) for p in (
    rf"(?:{ROLE}|{HONOUR})(方)(?:{AFTER}|(?=[がは](?!{BETTER})))",
    rf"{PLACE}(方)(?:{GA}|(?=[にと](?:も|は)?(?:会|聞|き(?:い|き|く)|尋|伝|頼|お願|渡|相談|言|話|挨拶|お礼)))",
)]
# not when the line compares (より, どっち): it is left alone
LIKELY = [re.compile(p) for p in (
    rf"{OTHER}(方)(?:{END}|{GA}|(?={TO}|{OF}|[とも]|の[^。]|から))",
    rf"(?<![一-龠々]){SEX}(方)(?:{GA}|(?=で[すし]|だっ))",
    rf"(?:{KIND}|{DOING})(方)(?:{END}|{GA}|{MANY}|(?={TO}|{OF}|[ともの]|から|で[すし、]|だ[っよねと]|ばかり|たち|達))",
    rf"(?<![一-龠々ぁ-ん])(?:この|その|あの)(方)(?:{GA}|(?={TO}|{OF}|[との]|から|は(?!{BETTER})))",
    rf"(?<![一-龠々ぁ-ん])どの(方)(?:{GA}|(?={TO}|{OF}|と))",
    rf"(?<=[いなるただ])(方)(?=に(?:も|は)?(?:声をかけ|話しかけ|教えてもら|教わ|お礼|お会い|会[いっう]|道を)|が(?:いらっしゃ|おっしゃ|案内して|教えてくれ|手を振|声をかけ|話しかけ))",
    r"(?:とても|すごく|すっごく|本当に|ほんとに|ほんとうに)[^、。]{1,8}[いな](方)(?=だ[っよねと]|で[すし、])",
)]
# a choice or a side, said with この and the like, where chibi-yomi mixes the two readings (「この方にしよう」: コノカウニ)
SIDE = [re.compile(p) for p in (
    rf"(?<![一-龠々ぁ-ん])(?:この|その|あの|どの|どちらの)(方)(?=に(?:し(?!ま[いっ])|す[るれ])|を選|が{BETTER})",
    r"[こそあど]っちの(方)(?![一-龠々])",
)]
COMPARES = re.compile(r"より(?!かか)|どっち|どちら|片方|両方|反対|一方")
SENTENCE = re.compile(r"[^。!！?？\n]*[。!！?？\n]*")


def clean(text):
    """The line without the marks of another voice's feelings (and the spaces they leave)."""
    return re.sub(r"[ \t]{2,}", " ", EMOJI.sub("", TAG.sub("", text))).strip()


def people(text, keep=()):
    if "方" not in text:
        return text
    words = [w for w in keep if "方" in w]
    held = {i for w in words for m in re.finditer(re.escape(w), text) for i in range(*m.span())}
    at, side = set(), {m.start(1) for r in SIDE for m in r.finditer(text)}
    for s in SENTENCE.finditer(text):
        for r in SURE + ([] if COMPARES.search(s.group()) else LIKELY):
            at.update(s.start() + m.start(1) for m in r.finditer(s.group()))
    return "".join("かた" if i in at - held - side else "ほう" if i in side - held else c for i, c in enumerate(text))
