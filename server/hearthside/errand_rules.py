"""Rules for recognizing and classifying errands (頼みごと) in conversation text.

All pattern tables, note texts, and pure matching helpers live in this single module so errand rules can be read
and tested by kind (server/tests/test_errand_rules.py). State storage and transitions live in server/hearthside/errands.py.
"""
import json
import re
import unicodedata

# ---------- 同意・拒否（確認への返事） ----------
# the answers to 「進めておこうか？」 (「そして」 alone is how STT often hears 「そうして」)
YES = re.compile(r"^(?:うん|はい|ええ|おねがい|お願い|そう(?:して|しよ|だね|[、。]|$)|そして(?=[。、！!ねよ]*$)|いいよ|いいね|それで|たの(?:む|んだ|んで)|頼(?:む|んだ|んで)|よろしく|おっけ|おけ|ok|オーケー|もちろん|ぜひ|"
                 r"書いて|書いとい|かいて|(?:調べ|しらべ|やっ|し|進め|すすめ|探し|まとめ|買っ|送っ|取っ|予約し|注文し|消し)(?:といて|とい?て|ておいて|ちゃって|てくれ|てもらえ|てもらって|てほし|てください|て[。、！!ね]|て$)|(?:任|まか)せ)", re.I)
NO = re.compile(r"^(?:いや|いいえ|ううん|やっぱ|やめ|だめ|違|ちが|いらない|大丈夫|いい(?:や|です|。|$)|書かな|待って|(?:し|やら|調べ)なくて)|やっぱり?、?(?:いいや|やめ|いら)|やめと[くい]|(?:し|やら)なくて(?:いい|大丈夫)")
ASKING = re.compile(r"(?:[？?]|の|かな|だっけ)[。]?$")  # 「うん、どこに残るの？」 is no yes
PLEASE = re.compile(r"お願い|おねがい|頼|任せ|もら|くれ|いい？")

# ---------- 取りやめ・訂正 ----------
# what was taken on at once, taken back
BACK = re.compile(r"やっぱり?、?(?:(?:それ|今の|さっきの)(?:は|の)?、?)?(?:いい(?:や|です|よ(?!ね)|[。、]|$)|いら|やめ|なし|大丈夫|キャンセル|(?:調べ|し|やら|探さ)なくて)"
                  r"|(?:調べ|探さ|さがさ|まとめ|作ら|し|やら)なくて(?:も)?(?:いい|大丈夫)|取り(?:消し|やめ)|^(?:もう)?いらない|^(?:やめて|キャンセル)"
                  r"|^(?:それ|今の|さっきの)(?:は|の)?、?(?:なし|やめ|キャンセル|いらない)")
WRONG = re.compile(r"^(?:いや、?)?(?:違(?:う|くて|います)|ちがう|ちゃうちゃう|そうじゃな)")  # in the next two lines only: later it is about something else

# ---------- アラーム・タイマー（非対応の案内） ----------
# asked to ring at a time: nothing here does, and a 「分かったよ」 would let someone oversleep. Said plainly, not written down.
ALARM = re.compile(r"(?:アラーム|タイマー|目覚まし)[^。？]*(?:かけ|セット|鳴らし|お願い|して(?:くれ|ほしい|$|[。？]))|(?<!に)起こして(?:くれる|くれない|ください|ほしい|もらえ|ね|よ|$|[。？])"
                   r"|(?:時|分|朝)に起こして(?:くれる|くれない？|ください|ほしい|もらえ|ね|よ|$|[。？])|[分時](?:後|間たったら|経ったら|になったら)[^。]*(?:教えて|呼んで|知らせて)")
NO_ALARM = "ごめんね、アラームやタイマーはまだ鳴らせないんだ。大事な時間は、スマホでかけておいてね。"

# ---------- 状態・場所・能力の質問 ----------
ASKS_HOW = re.compile(r"頼みごと|(?:もう|まだ|結果)(?:は|、)*(?:分か|わか|終わ|調べ|出た|どう)|頼んだ|頼んどいた|頼んで(?:た|る|いた)|他に.*頼|お願いした|書き?留めた|(?:さっき|この前|昨日)の.*(?:分かった|わかった|終わった|どうなった|進んだ)"
                      # 「調べられた？」「見つかった？」 (2026-12-17: answered 「調べてきたよ」 with something made up while the errand still ran)
                      r"|(?:調べ(?:られ)?た|しらべ(?:られ)?た|分かった|わかった|見つかった|みつかった|探せた|できた|終わった|どうなった|進んだ)(?:の|かな|ん?だ)?[？?]")
# where the errands are kept, and whether she can look things up at all (2026-12-17: 「分からない」, 「自分では調べられない」)
WHERE = re.compile(r"(?:頼みごと|頼んだ(?:こと|の)|お願いした(?:こと|の)|タスク|調べた(?:こと|の|結果)|結果)[^。]{0,10}(?:どこ|保存|残(?:る|って|す)|見られ|見れ)")
# where a picture or a file made for an errand shows (2026-12-21: 「画像はこのチャットに出る」, made up: there is no such way yet)
FILES_WHERE = re.compile(r"(?:画像|写真|イラスト|絵|動画|ファイル|資料)(?:は|って|が|を|も)?[^。]{0,12}(?:どこ|出る|出て|出せ|見られ|見れ|届|送(?:られ|って|れる)|表示|貼)")
CAN_LOOK = re.compile(r"(?:調べ(?:もの|ること)?|検索|ネット)(?:は|って|が|を)?(?:でき|自分で|するの|して(?:くれ|もらえ)る[？?])|調べられる[？?の]|自分で調べ")

# ---------- 調べもの・危ない頼み・予告・最新情報・創作 ----------
# 「ちょっと調べてみてくれる？」 with nothing to look up named: what was being talked about
BARE_LOOKUP = re.compile(r"^(?:ねえ|じゃあ|じゃ|うん|そう|ちょっと|それ|あれ|これ|その(?:こと|話)|今の|さっきの|[をもはの、。\s])*(?:調べ|しらべ|探し|さがし|検索し)(?:て|と)(?:みて|おいて|いて|て)?(?:くれる|くれない|もらえる|ほしい|ください|よ|ね)?[？?。！!]*$")
REQUEST = re.compile(r"(?:調べ|しらべ|探し|さがし|まとめ|比べ|確かめ|確認し|見つけ|見|作っ|書い|買っ|送っ|予約し)(?:て|と)(?:おい|い|け|く|ほし|もら|き|みて|[。！!？?]|$)|下書き|お願い")
# asked for something that leaves the house or cannot be undone: the verb itself is what is asked (「買う前に調べて」 is not)
RISKY = re.compile(r"(?:買っ|注文し|購入し|予約し|予約(?:を|、)?(?:取っ|入れ)|送っ|送信し|返信し|返事し|連絡し|電話し|伝え|投稿し|公開し|消し|削除し|捨て|変え|変更し|設定し|切り替え|キャンセルし|解約し|支払っ|払っ|振り込ん|申し込ん|登録し|入れ替え|再起動し|止め)"
                   r"(?:[てで](?:おい|くれ|もら|ほし|ください|ちょうだい|ね?[。！!]|ね?$)|[とど](?:い[てで]|け))"
                   r"|(?:予約|注文|購入|送信|返信|連絡|削除|設定|変更|解約|登録|支払い)(?:を|は|も|、)?(?:お願い|頼)")
LOOKUP = re.compile(r"(?:調べ|しらべ|探し|さがし|まとめ|比べ)(?:て|と)(?![たる])|下書き")
# talking about intending to ask later (「〜調べてもらおうと思ってて」「〜頼もうかな」): not a request yet
PRELUDE = re.compile(r"(?:もらおう|もらお|頼もう|たのもう|お願いしよう|調べよう|探そう|まとめよう|比べよう|作ろう)"
                     r"(?:と(?:思っ|おもっ|考えて|かんがえて)|かな|かと思|かと|って|なん?だ(?:けど|よね|が)?|$|[。、])"
                     r"|(?:調べ|探し|まとめ|比べ|頼み|お願いし)(?:てもらう|たい)?つもり")
# specific external facts (game guides, item locations, shop hours, prices): do not guess from memory
FACT_LOOK = re.compile(r"攻略|入手(?:方法|場所|手順)|どこで(?:手に入|買え|入手|取れ|見つ)|出現場所|ボス(?:の|を)倒|イベント(?:の)?(?:発生|条件|手順)|営業時間|定休日|アクセス|料金|値段")
FACT_ASK = re.compile(r"教えて|知りたい|どこ|どう|いつ|何時|[？?]|かな|だろう|でしょう")
PLAY = re.compile(r"(?<![電世会])話(?!題|し合)|物語|おはなし|なぞなぞ|しりとり|早口|詩(?:を|、|が)")
# made up in the reply itself (a poem, a story, a game): the model's 「作ってみるよ」 to it takes nothing on (2026-12-17 talk-eval: a poem was written down as an errand)
MAKE_HERE = re.compile(PLAY.pattern + r"|俳句|短歌|川柳|歌詞(?!カ)|替え歌|作文|ダジャレ|だじゃれ|クイズ|即興")
# asked for what changes with the days (the news, what is new, a price, a result): the model's own knowledge is old, so it goes to look
FRESH_TOPIC = re.compile(r"ニュース|新着|速報|最新|トレンド|話題(?:の|に)|流行(?:り|って)|発売|新作|新商品|新機能|リリース|アップデート|株価|為替|相場|順位|ランキング|試合結果|優勝|開催|公開(?:中|予定)|イベント|キャンペーン|セール")
FRESH_TIME = re.compile(r"最近|今日の|昨日の|今週の?|今月の?|ここ(?:数日|最近|[0-9一二三四五六七八九十]+日)|直近|今の|現在の?|今年の|今夜の|今朝の|さっきの|今やってる|やってる")
FRESH_THING = re.compile(r"関連|界隈|業界|分野|動向|進展|新しい(?:こと|もの|の)|ニュース|出来事|事件|話題|動き|状況|様子|情勢|噂|うわさ|発表|アプリ|サービス|映画|ドラマ|アニメ|ゲーム|本|商品|店|お店|イベント|記念日|ランキング|論文|研究|技術")
FRESH_ASK = re.compile(r"教えて|挙げて|あげて|紹介して|知りたい|聞かせて|ない[？?]|ある[？?]|あるかな|どう|どんな|どれ|何|なに|[？?]$|ありそう|おすすめ|面白")
FRESH_NOT = re.compile(r"疲れ|眠い|元気|忙し|大変(?:だった|そう)|(?:見|聞い|読ん|知っ|見て)(?:た|てる|ました)[？?。]?$|(?:最近|今日)(?:は|も|、)?(?:どう|元気|忙しい|疲れ|寒い|暑い)|ニュースで言って|ニュースになってた|どう思う[？?]?$")
PLAIN_ASK = re.compile(r"(?:[？?]|かな|だろう|でしょう)。?$")

# ---------- モデルの返事の判定（引き受け・確認・申し出・お礼） ----------
OFFER = re.compile(r"進めて(?:おこ|おく|おき|おい|とこ|とく)[^。！]*(?:か[？?。]?|[？?])|頼みごとに書いて(?:おこ|おく|おき|とこ|とく)")  # the model asks before it takes something on
TAKEN = re.compile(r"(?:(?:調べ|しらべ|探し|さがし|まとめ|比べ|確かめ|確認し|見つけ|用意し|書き留め|作っ|進め|下書き(?:を|は|、)*(?:書い|し))(?:て|と)(?:くる|おく|みる|く)|(?:見|聞い)てくる)(?:ね|よ|から)")  # it takes it on
LOOKUP_SAID = re.compile(r"(?:調べる|まとめる|比べる|探す|見る)(?:ね|よ)|(?:分かったら|できたら|終わったら)[^。]{0,4}知らせる")  # the same said shorter, after a request
LOOKUP_OFFER = re.compile(r"(?:調べ|しらべ|探し|さがし|見|確かめ|確認し|まとめ|比べ)(?:て(?:こよ|おこ|みよ|いこ)(?:う|っ)|よ(?:う|っ))か[？?。]?$|調べてみる[？?]$")
ANY_OFFER = re.compile(r"(?:しよう|しよっ|おこう|おこっ|こよう|こよっ|みよう|みよっ|あげよう|出そう|話そう|作ろう|やろう|数えよう)か[？?。]?$")
# a word that only nods to what was just taken on (2026-12-17: 「了解」 right after 「調べてくるね」 got a second 「調べてくるね」 and a second errand)
THANKS = re.compile(r"^(?:うん|はい|はーい|じゃあ|ありがとう?|ありがと|助かる|よろしく|お願い|おねがい|頼(?:む|んだ)|任せた|楽しみ(?:にしてる)?|待ってる|了解|りょうかい|"
                    r"オッケー|おっけー?|OK|ok|わかった|分かった|いいよ|それで|ね|よ|だ|です|、|。|！|!|ー|〜|しま?す|ございます)+$")

# ---------- モデルへの添え書き ----------
NOTE_HERE = "（調べる頼みではないので、この返事の中で自分で答える）"
NOTE_KNOW = ("（調べる頼みではない。知っていることなら答える。今の値段や相場、店や窓口の時間のように調べないと分からないことは、数字を言わずに"
             "「それは分からないや。調べてこようか？」と言う。「調べられない」「調べることはできない」とは言わない。裏の係に渡せば調べられる）")
NOTE_FACT = ("（ゲームの攻略、アイテムの入手場所や手順、店の営業時間や値段など、外の具体的な事実は自分の記憶では答えない。"
             "手順や場所を推測して書かず、「それは分からないや。調べてこようか？」と 1〜2 文で短く答える。「調べられない」「調べてくるね」とは言わない）")
NOTE_GO = "（すぐ引き受ける頼み。進めるかは聞き返さない）"
NOTE_FRESH = ("（新しい情報が要る頼み。あなたの知っていることは古いので、自分では答えず、一般論も言わない。"
              "「〇〇を調べてくるね。分かったら知らせるね」と引き受ける。〇〇には、直前の話の題目があれば、それを入れる）")
NOTE_RISKY = "（この頼みは、まだ引き受けない。「〇〇、だね。進めておこうか？」と先に聞く）"
NOTE_ASKED = "（「進めておこうか？」は、さっき聞いた。もう聞かずに、いまの言葉に答える）"
NOTE_AWAY = "（いま、裏の係は止まっていて、すぐには始められない。調べてくるとは言わず、「〇〇だね、書き留めておくね。今は進める係が止まってるから、動いたら始めるね。」と答える）"
NOTE_WAIT = "（まだ結果が来ていない頼みごと: {}。それについて聞かれたら、まだ終わっていないと、この状態のとおりに言う。「調べてきたよ」「分かったよ」と言ったり、結果を作ったりしない）"
NOTE_BARE = "（何を調べるかの言葉が無い。直前の話の題目を調べる頼みとして、「〇〇を調べてくるね」と題目を入れて引き受ける。何を調べるかを聞き返さない）"
NOTE_WHERE = "（頼みごとは一覧に残る。画面の「アクティビティ」で、状態と結果を見られる。終わったら声でも知らせる）"
NOTE_FILES_WHERE = "（頼みごとで作った画像やファイルを、この会話に出す道はまだない。結果の文は画面の「アクティビティ」で見られる。「このチャットに出る」などと、無い道を作って答えない）"
# ---------- what the house's worker does (the settings worker, worker_can, worker_results; T1) ----------
KINDS = ("lookup", "write", "make", "act")  # look up (and compare, the latest), sum up and draft, make a file (a picture...), act outside (send, buy, book)
KIND_JA = {"lookup": "調べもの・比べもの", "write": "まとめ・下書き", "make": "画像などのファイルを作ること", "act": "送る・買う・予約するなど外ですること"}
RESULTS = "画面の「アクティビティ」"  # where the results are seen, as the notes say it; a house says its own (worker_results)
MAKE_FILE = re.compile(r"(?:画像|イラスト|絵|写真|動画|ムービー|音楽|曲|BGM|効果音|音声|ファイル|スライド|ロゴ|アイコン|壁紙|PDF|pdf|図|グラフ|表)"
                       r"(?:を|も|、)?[^。？?]{0,12}(?:作っ|作成|描い|かい|生成|書き出|用意し|出し|仕上げ)(?:て|と)")
ACT = re.compile(r"(?:予約|注文|購入|申し込み|申込|支払い|振り込み|送信|返信|連絡)(?:を|、)?(?:し(?:て|と)|お願い)")
WRITE = re.compile(r"(?:まとめ|下書き|清書|要約)|(?:文章|メール|手紙|返事|案内|説明書|メモ|記事|レポート|企画書)(?:を|の|、)?[^。？?]{0,8}(?:書い|作っ)(?:て|と)")
NOTE_NONE = {
    "lookup": "（この家には、会話の外で調べものをする係がいない。引き受けず、「調べてくるね」とは言わない。知っている範囲で答えられるなら「知ってる範囲だと」と断って答え、"
              "新しい情報や外の具体的な事実（値段、時間、ニュース）は「それは調べられないんだ」と正直に言う）",
    "write": "（この家には、会話の外でまとめや下書きをする係がいない。「書いてくるね」と引き受けず、この返事の中で短く自分でまとめる。長いものは「ここでは短くしかできないんだ」と言う）",
    "make": "（この家では、画像や音などのファイルを作ることはできない。引き受けず、「作ってくるね」とは言わず、「それはできないんだ」と正直に言う）",
    "act": "（この家では、送る・買う・予約するなど、会話の外で何かをすることはできない。引き受けず、「それはできないんだ」と正直に言う）",
}
NOTE_CAN_LOOK_NONE = "（この家には、会話の外で調べものをする係がいない。「調べものはできないんだ。知ってる範囲でなら答えられるよ」と正直に言う）"
NOTE_NO_FILES = "（この家では、画像や音などのファイルを作ることはできない。どこかに出ると答えない）"


def kind_of(text):
    """What a request asks the worker for (KINDS), or None (not one of them: an answer to an offer, a line about something else)."""
    t = text or ""
    if MAKE_HERE.search(t) and not MAKE_FILE.search(t):
        return None  # a story, a haiku: made in the reply
    if RISKY.search(t) or ACT.search(t):
        return "act"
    if MAKE_FILE.search(t):
        return "make"
    if WRITE.search(t):
        return "write"
    if LOOKUP.search(t) or BARE_LOOKUP.search(plain(t)) or fresh(t):
        return "lookup"
    return None


def house_errands(can, results=RESULTS):
    """The part of the system text about errands, made from what the house's worker does (can: the KINDS it does; empty: no worker).
    It stands where RULES.md has {{errands}}. The worker is 「裏の係」 here: a house says its own word for it (errand_words)."""
    if not can:
        return ("# 調べもの・作業\n"
                "- この家には、会話の外で仕事をする係がいない。調べもの、画像などのファイルを作ること、送る・買う・予約するなど、会話の外ですることはできない。\n"
                "- そういうことを頼まれたら引き受けず、「それはできないんだ」と正直に言う。知っている範囲で答えられることは「知ってる範囲だと」と断ってから答える。\n"
                "- まとめや短い下書きのように、この返事の中でできることは、その場で短く自分でする。")
    cant = [KIND_JA[k] for k in KINDS if k not in can]
    out = ["# 調べもの・作業",
           "- あなたには、会話の外で動く裏の係がいる。会話の外でする仕事は、裏の係に渡せる。裏の係にできること: " + "、".join(KIND_JA[k] for k in KINDS if k in can) + "。"]
    if cant:
        out.append("- 裏の係にもできないこと（" + "、".join(cant) + "）は、引き受けず「それはできないんだ」と正直に言う。")
    if "lookup" in can:
        out.append("- 外の具体的な事実を聞かれただけのときは、自分から調べに行かず、「調べてこようか？」と一言聞く。"
                   "「調べられない」「調べることはできない」とは言わない（裏の係に渡せば調べられる）。")
    if {"lookup", "write"} & set(can):
        what = "、".join(w for k, w in (("lookup", "調べもの、比べること"), ("write", "まとめ、下書き")) if k in can)
        say = "〇〇を調べてくるね。分かったら知らせるね。" if "lookup" in can else "〇〇をまとめてくるね。できたら知らせるね。"
        out.append(f"- {what}を「調べて」「まとめて」のように頼まれたら、聞き返さずにその場で引き受ける。"
                   f"聞き違いに気づけるよう、何をするかを相手の言葉でくわしく入れて、「{say}」のように言う。")
    if "lookup" in can:
        out.append("- 「〜調べてもらおうと思ってて」「〜頼もうかな」のように、まだ頼むつもりを話しているだけのときは、すぐ引き受けず、"
                   "具体的に何を知りたいかを聞くか「調べてこようか？」と申し出る。")
    if "make" in can:
        out.append("- 「〇〇の絵を作って」のように画像などのファイルを作ることを頼まれたら、会話の中で直接は作れないけれど裏の係に渡せるので、"
                   "「〇〇の絵を作ってくるね。できたら知らせるね。」と引き受ける。「画像（絵、動画、声）を作れる？」と聞かれたら、"
                   "「作れるよ。作ってほしいものを言ってくれたら、頼んでくるね」のように答え、「できない」とは言わない。")
    out.append("- 結果は、あとで知らせとして届く。届く前に「調べてきたよ」「見つかったよ」と言ったり、結果を作ったりしない。"
               "頼みごとの結果が実際に届いたこと以外は「調べたよ」と言わず、前の頼みごとの結果に無いことを結果として話さない。")
    if "act" in can:
        out.append("- 送る、買う、予約する、消す、設定を変えることを頼まれたら、引き受ける前に「〇〇を買う、だね。進めておこうか？」と 1 回だけ確認する。"
                   "返事がはっきりしなくても、もう一度は聞かない。")
    out += ["- 「調べてくるね」のように引き受けるのは、頼まれたときだけ。お話、遊び、相談、自分のこと、言葉の意味や一般の知識は頼みごとではないので、その場で答える。",
            f"- 頼みごとの仕組みを聞かれたら（どこに残る、誰がやる、いつ終わる）、その場で答える: 裏の係に渡して、頼みごとは一覧に残り、{results}で状態と結果を見られる。"
            "早ければ数分で終わって、声で知らせる。この質問を、新しい頼みごとにしない。",
            "- 頼みごとがどこまで進んだかは、発言の頭の「（頼みごと: …）」に書いてあるときだけ、そのとおりに答える。書いてなければ「まだ分からない」と言う。"]
    return "\n".join(out)


def house_others(others):
    """The line about the other characters of this house ({{others}} in HOUSE.md): others is [(name, about)] of the ones that can be
    switched to (about: their character.yaml's own words for who they are; may be empty). None: no line."""
    if not others:
        return ""
    who = "、".join(f"「{n}」" for n, _ in others)
    names = "、".join(n for n, _ in others)
    about = "".join(f"{n}は{a.rstrip('。')}。" for n, a in others if a)
    head = "もう一人のコンパニオン" if len(others) == 1 else "ほかのコンパニオン"
    return (f"- 同じアプリの中で切り替えられる{head}に{who}がいる。{names}のことは知っていて、{about}"
            f"調べものや天気、タイマーなど、できることはあなたと同じで、違うのは声と話し方だけ。{names}のことを聞かれたら、知らないと言わず自然に答える。")


NOTE_PRELUDE = "（まだ頼むつもりの話・予告の段階なので、今はまだ引き受けず「調べてくるね」とは言わない。具体的に何を知りたいかを聞くか、「調べてこようか？」と申し出て、同意があってから引き受ける）"
NOTE_AGREE_LOOKUP = "（直前の「調べてこようか？」への同意。「そして」は「そうして」の聞き違い。続きを待ったり聞き返したりせず、直前の話題を「〇〇を調べてくるね。分かったら知らせるね。」と引き受ける）"
NOTE_AGREE_OFFER = "（直前の「〜しようか？」の申し出への同意。「そして」は「そうして」の聞き違い。続きを待ったり聞き返したりせず、申し出たことをそのまま始める）"
# with the back stage (rewrite): the reply only takes it on, short; what it is about is said again once it has been read
# (the second bubble). Naming it in the first words is where a misheard name or a missing 「それ」 went wrong (2026-12-20)
NOTE_GO_SHORT = "（すぐ引き受ける頼み。何をかは聞き返さず、「うん、調べてくるね。」のように 1 文だけで短く引き受ける。何を頼まれたかは、このあと言い直す）"
NOTE_BARE_SHORT = "（何を調べるかの言葉が無いが、直前の話の題目のこと。何をかを聞き返さず、「うん、調べてくるね。」と 1 文だけで短く引き受ける）"
NOTE_FRESH_SHORT = ("（新しい情報が要る頼み。あなたの知っていることは古いので、自分では答えず、一般論も言わない。"
                    "「うん、調べてくるね。分かったら知らせるね。」と短く引き受ける）")
NOTE_AGREE_SHORT = "（直前の「調べてこようか？」への同意。「そして」は「そうして」の聞き違い。続きを待ったり聞き返したりせず、「うん、調べてくるね。」と短く引き受ける）"
NOTE_CAN_LOOK = "（調べものは、裏の係に渡して調べられる。「自分ではできない」とは言わない。頼まれたら引き受ける）"

NEWS_LATE_S = 300  # after 5 minutes, "そうだ、" (remembering it) sounds natural; sooner, it was just asked
ALIKE = 0.7  # this share of the shorter errand's letter pairs in a live one: nearly the same words
ALIKE_S = 1800
STATE_JA = {"written": "書き留めただけで、まだ進んでいない", "running": "進めているところ", "asking": "画面での「はい」を待っている", "handed": "別の担当に渡して、返事を待っている", "done": "終わった", "failed": "うまくいかなかった", "cancelled": "取りやめた"}


def plain(text):
    t = re.sub(r"^[\s、。ー]+", "", text or "")
    return re.sub(r"^(?:あ|あー|えっと|えーと|じゃあ|じゃ|ごめん)[、。]+", "", t).strip()


def fresh(text):
    """Does the line ask for what only a look at today's world can answer (「最近の宇宙開発のニュースで面白いのを挙げて」)? By its words alone."""
    t = plain(text)
    if not t or FRESH_NOT.search(t) or not FRESH_ASK.search(t):
        return False
    return bool(FRESH_TOPIC.search(t) and (FRESH_TIME.search(t) or not PLAY.search(t))) or bool(FRESH_TIME.search(t) and FRESH_THING.search(t))


def _pairs(text):
    t = re.sub(r"[「」\s。、]|(?:を|について)?(?:調べる|探す|まとめる|比べる|確かめる|見つける|する)$", "", text or "")
    return {t[i:i + 2] for i in range(len(t) - 1)}


def alike(a, b):
    """Said in nearly the same words (2026-12-17: asked again in other words while the first ran, it was taken twice and its
    result read twice): most of the shorter one's letter pairs are in the other. Whether it is the same errand: same_errand."""
    x, y = _pairs(a), _pairs(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= ALIKE


# what an errand does, by its last verb: the same thing looked up and booked are two errands
DOES = (("look", r"調べ|しらべ|探|さがす|まとめ|比べ|確かめ|確認|見つけ|検索"), ("make", r"作成|作|つく|描|かく|書|生成|用意"), ("send", r"送|返信|返事|連絡|伝え|投稿|公開"),
        ("buy", r"買|購入|注文|予約|申し込"), ("remove", r"消|削除|捨て|解約|キャンセル"))
DOES_END = re.compile("(?:を|について|、)?(?:" + "|".join(f"(?P<{k}>{v})" for k, v in DOES) + r")[ぁ-ん]{0,2}(?:する|して|しておく|ておく)?$")
SMALL = re.compile(r"(?:について|のこと|さん|[のをはがもにでとへ])*")  # what two wordings of one errand may differ in


def _core(text):
    """(what it does or None, what it is about): the letters compared, the kana as hiragana, no marks, 「〜のお店」 as 「〜屋」."""
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = re.sub(r"[ァ-ヶ]", lambda m: chr(ord(m.group()) - 0x60), re.sub(r"[「」『』\s。、・!?！？]", "", t))
    t = re.sub(r"の?お?店(?!長|員)|屋さん", "屋", t)
    m = DOES_END.search(t)
    return (m.lastgroup, t[:m.start()]) if m else (None, t)


def same_errand(a, b):
    """Is b the errand a said again? True: the same words, or said more closely (「近くの本屋さん」 and 「大阪梅田の近くの本屋さん」).
    False: another one. None: nearly the same words with one thing in the place of another (「猫の絵」 and 「鳥の絵」, 2026-12-23: the
    second was lost), beside it (「猫と鳥の絵」) or done with it (looked up, then booked): another errand, unless it is a name heard
    wrong (「食堂」 and 「植頭」) or another way to say it, which the words alone do not tell (same_request asks the model)."""
    if a == b:
        return True
    if not alike(a, b):
        return False
    (do_a, x), (do_b, y) = _core(a), _core(b)
    nx, ny = sorted(re.findall(r"\d+", x)), sorted(re.findall(r"\d+", y))
    if nx and ny and nx != ny:
        return False
    if do_a and do_b and do_a != do_b:
        return None
    import difflib
    only_x, only_y = [], []
    for tag, i, j, k, n in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if tag != "equal":
            only_x += [x[i:j]] if not SMALL.fullmatch(x[i:j]) else []
            only_y += [y[k:n]] if not SMALL.fullmatch(y[k:n]) else []
    if only_x and only_y or not all(w.endswith("の") for w in only_x + only_y):
        return None
    return True


def same_request(old, new):
    """The question to the model when the words alone do not tell (same_errand None). old, new: the errands' wordings."""
    return [{"role": "system", "content":
             "声で頼まれた 2 つの頼みごとが、同じ頼みか、別の頼みかを見分ける。文は、マイクの声を機械で文字にしたものから作ったので、名前が音の近い別の字になっていることがある（聞き違い）。\n"
             "- 物、場所、日時、数、することのどれかが違えば「別」。\n- 違うのが、同じ名前の聞き違い（読みがほとんど同じで、片方は意味の通らない字）か、言い方や言葉の順番だけなら「同じ」。\n- 迷ったら「別」。\n"
             "例: 「犬の写真を探す」と「馬の写真を探す」→ 別\n例: 「明日の京都の天気を調べる」と「明日の東京の天気を調べる」→ 別\n"
             "例: 「駅前のほしぞら食堂の定休日を調べる」と「駅前のほしぞら商道の定休日を調べる」→ 同じ\n例: 「明日の京都の天気を調べる」と「京都の明日の天気を教える」→ 同じ\n例: 「駅前の宿を調べる」と「駅前の宿を予約する」→ 別\n例: 「りんごのケーキの作り方を調べる」と「りんごとバナナのケーキの作り方を調べる」→ 別\n"
             "「同じ」か「別」だけを書く。"},
            {"role": "user", "content": f"前の頼み: {old}\n今の頼み: {new}"}]


def read_same(answer):
    """Only a plain 「同じ」 is a yes; anything else (no answer, too) keeps both."""
    return re.sub(r"[「」\s。]", "", answer or "") == "同じ"


def answer_of(text):
    t = plain(text)
    if NO.search(t):
        return "no"
    if ASKING.search(t) and not PLEASE.search(t):
        return None
    return "yes" if YES.search(t) and len(t) <= 24 else None


def is_take_back(line, lines=0):
    """Does `line` cancel/correct an errand just taken on? `lines`: turns elapsed since it was taken."""
    t = plain(line)
    return bool(len(t) <= 60 and (BACK.search(t) or lines < 2 and WRONG.search(t)))


def wanted(text, last_reply=""):
    """Does the line itself ask for something to be looked up (or agree to 「調べてこようか？」), whatever the reply says? With the
    back stage, such a line is taken on even when the reply asked back what to look up (「何を調べたらいい？」 to 「ちょっと調べ
    てみてよ」 right after a name, 2026-12-20): the back stage finds what it is about, or lets the question stand."""
    t = plain(text)
    if not t or PRELUDE.search(t) or RISKY.search(t) or ASKS_HOW.search(t) or WHERE.search(t) or CAN_LOOK.search(t):
        return False
    if MAKE_HERE.search(t) and not LOOKUP.search(t):
        return False
    agreed = bool(last_reply and answer_of(t) == "yes" and LOOKUP_OFFER.search(last_reply.strip()))
    # 「ほしくず霊さーだよ」 to 「何を調べたらいいかな？」: the answer to the question what to look up
    answered = bool(last_reply and ASKED_WHAT.search(last_reply) and len(t) <= 30 and answer_of(t) != "no" and not (BACK.search(t) or ASKS.search(t)))
    return bool(BARE_LOOKUP.search(t) or LOOKUP.search(t) and REQUEST.search(t) or agreed or answered)


WHICH = re.compile(r"^「?(?:どこの|どの|どっちの|どちらの)")  # the back stage asks which one of a common name: not asked, it is looked up
ASKED_WHAT = re.compile(r"(?:何|なに)(?:を|について)(?:調べ|探|しらべ)[^。]*[？?]")
ASKS = re.compile(r"[？?]$|(?:かな|なの|の)$")  # the line asks something itself


def asked_name(ask):
    """The name an unsure back stage asks about (「のんびり食堂のことかな？」 -> のんびり食堂), or None."""
    m = re.match(r"^(?:どこの)?「?([^「」、。？?]{2,30}?)」?(?:っていう[^、。？?]{0,8})?(?:のこと|って|で合って|でいい|で良い|かな|だよね)", ask or "")
    return m.group(1) if m else None


def near(text, name):
    """The words in text nearest to name (the same start, to the end of the word), or None."""
    import difflib
    blocks = [b for b in difflib.SequenceMatcher(None, text, name, autojunk=False).get_matching_blocks() if b.size >= 2]
    if not blocks:
        return None
    i, end = blocks[0].a, max(b.a + b.size for b in blocks if b.a < blocks[0].a + len(name) + 2)
    while end < len(text) and end - i < len(name) + 2 and text[end] not in "のにをはがとでも、。「」（） ":
        end += 1
    w = text[i:end]
    return w if difflib.SequenceMatcher(None, w, name, autojunk=False).ratio() >= 0.5 else None


def heard_right(ask, reply, talk):
    """The back stage asks about the name as it was heard (「のんびり植頭のことだよね？」) while the reply said a name near it that
    was in the talk before (「のんびり食堂を調べてくるね。」): that name, else None."""
    said = asked_name(ask)
    w = said and near(reply or "", said)
    return w if w and w != said and w in talk else None


def by_ask(task, ask):
    """The back stage, unsure, asks about one name (「のんびり食堂のことかな？」) and may still write the name as it was heard in
    the errand (「のんびり植頭について調べる」): the errand, with the name asked about put in place of the nearest words."""
    want = asked_name(ask)
    if not want or not task or want in task:
        return task
    w = near(task, want)
    return task.replace(w, want, 1) if w else task


def classify_note(text, last_reply="", *, worker_near=True, asked=False, has_taken=False, dropped="", short=False, can=KINDS):
    """Build the model's hint note for `text`. Returns (note_text, include_status). short: the back stage says again what
    was taken on (rewrite): the reply takes it on in a few words. can: what the house's worker does (KINDS; empty: there is
    none): a request for anything else is not taken on, and the note says what to answer instead (NOTE_NONE)."""
    text = text or ""
    if set(can) != set(KINDS):
        k = kind_of(text)
        if not can:
            extra = (NOTE_CAN_LOOK_NONE if CAN_LOOK.search(text) else "") + (NOTE_NO_FILES if FILES_WHERE.search(text) else "")
            if k:
                return extra + NOTE_NONE[k], False
            if extra or WHERE.search(text):
                return extra, False
        elif k and k not in can:
            return NOTE_NONE[k], True
    short = short and not MAKE_HERE.search(text)  # 「桃太郎を短くまとめて話して」 is made in the reply: not 「うん、調べてくるね。」
    go, bare, fresh_note, agree = (NOTE_GO_SHORT, NOTE_BARE_SHORT, NOTE_FRESH_SHORT, NOTE_AGREE_SHORT) if short else (NOTE_GO, NOTE_BARE, NOTE_FRESH, NOTE_AGREE_LOOKUP)
    out = f"（さっき引き受けた「{dropped}」は取りやめた）" if dropped else ""
    if WHERE.search(text):
        out += NOTE_WHERE
    if FILES_WHERE.search(text):
        out += NOTE_FILES_WHERE
    if CAN_LOOK.search(text):
        out += NOTE_CAN_LOOK
    agreed_lookup = bool(last_reply and answer_of(text) == "yes" and LOOKUP_OFFER.search(last_reply.strip()))
    agreed_offer = bool(last_reply and not agreed_lookup and answer_of(text) == "yes" and ANY_OFFER.search(last_reply.strip()))
    if RISKY.search(text):
        out += NOTE_RISKY
    elif PRELUDE.search(text):
        return out + NOTE_PRELUDE, True
    elif LOOKUP.search(text):
        if short and worker_near:
            out += bare if BARE_LOOKUP.search(plain(text)) else go
        else:
            out += (go if worker_near else "") + (NOTE_BARE if BARE_LOOKUP.search(plain(text)) else "")  # away: NOTE_AWAY follows
    elif agreed_lookup and not can:
        return out + NOTE_NONE["lookup"], False
    elif agreed_lookup:
        out += agree if worker_near else ""
    elif agreed_offer:
        return out + NOTE_AGREE_OFFER, True
    elif fresh(text):
        out += fresh_note if worker_near else ""
    elif asked:
        out += NOTE_ASKED
    elif PLAY.search(text):
        return out + NOTE_HERE, False
    elif FACT_LOOK.search(text) and FACT_ASK.search(text) and not (REQUEST.search(text) or ASKS_HOW.search(text) or has_taken):
        return out + NOTE_FACT, False
    elif PLAIN_ASK.search(text) and not (REQUEST.search(text) or ASKS_HOW.search(text) or has_taken):
        return out + NOTE_KNOW, False
    if (REQUEST.search(text) or RISKY.search(text) or fresh(text) or agreed_lookup) and not worker_near and can:  # none at all: nothing is written to wait
        out += NOTE_AWAY
    return out, True


def lines_before(before, n=200):
    return "".join(f"{'ユーザー' if m['role'] == 'user' else 'コンパニオン'}（前）: {m['content'][:n]}\n" for m in before)


def context_of(before):
    """The talk just before an errand, short, for whoever carries it out: 「それ」「ニュースを調べて」 mean what was being talked about."""
    return " / ".join(f"{'ユーザー' if m['role'] == 'user' else 'コンパニオン'}: {' '.join(m['content'].split())[:120]}" for m in before)[:480]


def request(text, reply, before=()):
    """The model's wording of an errand the companion has just taken on, or asked about. before: the exchanges before it
    (「じゃあ、それ調べて」: what the line leaves out is what was being talked about)."""
    said = lines_before(before, 300)
    return [{"role": "system", "content":
             "ユーザーが AI のコンパニオンに話しかけた言葉（マイクの声を機械で文字にしたもの）と、コンパニオンの返事を読む。"
             "コンパニオンは、会話の外でする仕事を引き受けたか、進めるかを聞いた。その仕事を、40 字以内の「〜する」の形で 1 つだけ書く。言われたことだけで書き、足りないことを作らない。「送る前に確かめて」のような条件も入れる。\n"
             "ただし、言葉が「それ」「あれ」「ニュース」「さっきの話」のように足りないときは、直前の会話（（前））で話していた題目を入れて、調べる言葉にする。直前の話と関係のない一般的な話にしない。\n"
             "言葉の中の前提（「〜が解決されたらしい」「〜が発表された」）は、本当か分からないので、事実として書かず、それが本当かも調べる形にする。\n"
             "例: 「来週の京都の天気、分かる？」→ 来週の京都の天気を調べる\n例: 「母の日の花、注文しといて」→ 母の日の花を注文する\n"
             "例: 「最近新しい彗星が肉眼で見えるらしいけど、いつ見えるか調べて」→ 新しい彗星が肉眼で見えるという話が本当か、いつ見えるかを調べる\n"
             "例: （前）宇宙開発のニュースの話をしていて、「ニュースを調べて」→ 最近の宇宙開発のニュースを調べる\n例: （前）京都旅行の話をしていて、「それ、調べといて」→ 京都旅行の宿や行き方を調べる"},
            {"role": "user", "content": f"{said}ユーザー: {text}\nコンパニオン: {reply}"}]


REWRITE_SYSTEM = (
    "あなたは、声で話す AI の話し相手「{name}」の裏方。{name}はオーナーの頼みごとを引き受け、裏の担当（調べもの・まとめ・下書き・画像などを作る係）に渡す。"
    "いま、オーナーの言葉に{name}が返事をした。直前の会話を読んで、裏の担当に渡す頼みを「それだけで通じる」形に書き直す。\n"
    "- 「それ」「さっきの」「ちょっと調べて」のように対象が省かれていたら、直前の会話で話していた対象（店・作品・場所・物の名前）を補う。"
    "すぐ前の話題とは限らず、二つ三つ前の話題のこともある。\n"
    "- オーナーの言葉は、マイクの声を機械で文字にしたもの。聞き違いがある。直前の会話に出た名前と音が近い言葉は、その名前の聞き違いとして直す"
    "（例: 会話に「ほしぞら食堂」が出ていて「ほしぞら商道の定休日」→「ほしぞら食堂の定休日」）。\n"
    "- 言い直し（「違う、〜じゃなくて〜」「〜を調べてってことだよ」）は、新しい方を採る。\n"
    "- 「送る前に確かめて」「金曜までに」のような条件は、落とさずに task に入れる（例: 「町内会の案内を作り、送る前に確かめる」）。\n"
    "- 言われていないことは足さない。言葉の中の前提（「〜らしい」）は事実として書かず、本当かも調べる形にする。\n"
    "- 対象が会話のどこにも無いとき、候補が二つあって決められないとき、聞き違いの直しに自信がないときだけ、sure を false にして、ask に短い確かめを 1 つ書く。そのときも task は、いちばんありそうな候補（直した名前）で書く（「うん」でそのまま渡す）。\n"
    "- 「水族館の休みの日」「駅前のパン屋」のように、どこのかを言わない一般の名前でも、それで頼みが通じるなら sure は true のまま（どこのかは裏の担当が調べる。オーナーに聞き返さない）。\n"
    "- 頼みごとではなかった（雑談や、何かを頼む前の話）なら、kind を \"なし\" にする。\n"
    "JSON を 1 つだけ書く。ほかの文は書かない:\n"
    "{{\"kind\": \"頼み\" か \"なし\", \"task\": 裏の担当に渡す頼み（50 字以内、「〜を調べる」「〜をまとめる」「〜を作る」の形。対象の名前を必ず入れる）, "
    "\"sure\": true か false, \"say\": {name}が続けて言う一言（何を頼まれたかを具体的に言い直す。「〇〇の〜、調べてくるね。」「〇〇の〜、作ってくるね。」のように 40 字以内。{name}の口調で）, "
    "\"ask\": sure が false のときの確かめ（「〇〇のことだよね？」のように 30 字以内）。sure が true なら \"\"}}")


def rewrite_request(name, text, reply, before=()):
    """The back stage's request (rewrite): the errand just taken on, written so that it is understood alone (what 「それ」 or
    a bare 「調べて」 left out, a name the speech to text got wrong), with what to say about it next (say) or, when unsure,
    one short question (ask). before: the exchanges before the line, oldest first."""
    said = "".join(f"{'オーナー' if m['role'] == 'user' else name}: {' '.join(m['content'].split())[:200]}\n" for m in before) or "（なし）\n"
    return [{"role": "system", "content": REWRITE_SYSTEM.format(name=name)},
            {"role": "user", "content": f"（直前の会話）\n{said}（いまの言葉）\nオーナー: {text}\n{name}: {reply}"}]


TAKE_WORDS = re.compile(r"^(?:うん|はーい|はい|オッケー|わかった)[、。！]*|[、。]*(?:" + TAKEN.pattern + r")[。！!]*|(?:分かったら|わかったら|できたら)[^。]{0,4}知らせるね[。！!]*|[、。！!\s]")


def said_already(say, reply):
    """The second bubble (say) would only say again what the reply said (「高尾山の週末の混み具合だね、調べてくるね。」 and
    「高尾山の週末の混み具合、調べてくるね。」): its words, without the taking on, are nearly all in the reply's. A name the back
    stage put right (「ルミナス芸都」 -> 「ルミナスゲート」) is not."""
    import difflib
    a, b = TAKE_WORDS.sub("", say or ""), TAKE_WORDS.sub("", reply or "")
    if not a:
        return True
    same = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return same >= 0.85 * len(a)


def read_rewrite(answer):
    """The back stage's answer as {kind, task, sure, say, ask}, or None when it is not that."""
    m = re.search(r"\{.*\}", answer or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        # a string not opened with " (Gemma 4, 2026-12-20): `"task": 「ほしくずレーサー」について調べる"`, `"task": ほのぼのキッチンの…"`
        try:
            d = json.loads(re.sub(r'("(?:kind|task|say|ask)"\s*:\s*)(?=[^"\s])', r'\1"', m.group(0)))
        except ValueError:
            return None
    if not isinstance(d, dict):
        return None
    one = lambda k, n: re.sub(r"\s+", " ", re.sub(r"[「」]", "", str(d.get(k) or ""))).strip()[:n]  # noqa: E731
    out = {"kind": "なし" if str(d.get("kind") or "").strip() == "なし" else "頼み", "task": one("task", 80).rstrip("。"),
           "sure": d.get("sure") is not False and str(d.get("sure")).lower() != "false", "say": one("say", 80), "ask": one("ask", 60)}
    if out["kind"] == "頼み" and len(out["task"]) < 3:
        return None
    return out


def read(answer, text):
    """The errand in one sentence from the model's answer, or None."""
    a = re.sub(r"[「」\s]", "", (answer or "").strip().split("\n")[0]).rstrip("。")
    return a if 2 < len(a) <= 60 and not a.startswith("なし") else None
