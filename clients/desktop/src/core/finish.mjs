// 「ソラ、おやすみ」「またね」: is all of this line a word that ends the talk? The words are the owner's (the settings, kept on this PC).
// The whole line has to be it: 「もう終わりにしようと思ってるんだけど」 is talk. Around the word only what says nothing more may
// stand (「じゃあ」「ありがとう」「今日は」「…ね」, the name). With the name it is enough that the last piece is the word:
// 「ソラ、もう寝るから、おやすみ」.
export const WORDS = ["おやすみ", "またね", "じゃあね", "バイバイ", "もういいよ", "終わり", "聞くのやめて"];
export const MAX = { words: 30, chars: 20 };

// the spellings of the recognizer and of the owner, made one
const SAME = [[/[お御]休み/g, "おやすみ"], [/又/g, "また"], [/[良好]い/g, "いい"], [/止め/g, "やめ"], [/終わ?り/g, "おわり"], [/終わ?ろ/g, "おわろ"], [/[聞聴訊]/g, "き"],
  [/今日/g, "きょう"], [/明日/g, "あした"], [/有り?難う/g, "ありがとう"], [/大丈夫/g, "だいじょうぶ"], [/分か/g, "わか"], [/待っ/g, "まっ"], [/黙/g, "だま"], [/静か/g, "しずか"], [/下さい/g, "ください"]];
export function core(text) {
  let t = String(text || "").normalize("NFKC");
  for (const [a, b] of SAME) t = t.replace(a, b);
  return t.replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60)).replace(/[\s、。，．,.!?！？「」『』（）()…ー〜~・♪-]/g, "");
}
const esc = (t) => t.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");
const any = (a) => a.filter(Boolean).sort((x, y) => y.length - x.length).map(esc).join("|") || "(?!)";
const BEFORE = "うん|ううん|はい|は[ーあ]?い|あ|えっと|よし|ね[えぇ]?|じゃ[あぁ]?|それじゃ[あぁ]?|それでは|では|もう|きょうは|そろそろ|ありがとう(?:ね|ございま(?:した|す))?|わかった|おっけ|おけ|ごめんね?|とりあえず|いったん";
const AFTER = "なさい|だよ|です|でいいよ?|で|に(?:する|しよう?|して)|ください|くれる|ね|よ|な|わ|か|っ|[ぁぃぅぇぉあいうえ]";

// what may be a word in the settings -> it, or why not
const COMMON = new Set(["うん", "ううん", "はい", "いや", "いいえ", "えっ", "そう", "ねえ", "うんうん", "ありがとう", "わかった", "まって", "だまって", "しずかに", "やめて", "すとっぷ"]);
export function wordOk(text, words = [], name = "") {
  const t = String(text || "").replace(/\s+/g, " ").trim(), k = core(t);
  if (k.length < 2) return { error: "2 文字以上の言葉にしてください。" };
  if (t.length > MAX.chars) return { error: `${MAX.chars} 文字までの言葉にしてください。` };
  if (COMMON.has(k) || (name && k === core(name))) return { error: `「${t}」は、ふつうの会話でも使うので足せません。` };
  if (words.some((w) => core(w) === k)) return { error: "もうあります。" };
  if (words.length >= MAX.words) return { error: `${MAX.words} 個までです。` };
  return { word: t };
}

// what was kept on the PC -> the words (never touched: the ones it starts with)
export function words(saved) {
  if (!Array.isArray(saved)) return [...WORDS];
  const out = [];
  for (const w of saved) { const r = typeof w === "string" ? wordOk(w, out) : {}; if (r.word) out.push(r.word); }
  return out;
}

export class Finish {
  constructor(list = WORDS, names = []) { this.set(list, names); }

  set(list, names = this.names) {
    this.list = [...list]; this.names = names;
    const w = any(list.map(core)), n = `(?:${any(names.map(core))})(?:ちゃん|さん)?`, pre = `(?:${BEFORE}|${n})`;
    this.whole = new RegExp(`^${pre}*(?:${w})(?:${AFTER}|${BEFORE}|${w}|${n})*$`);
    const ends = [...new Set(names.map((x) => core(x).at(-1)).filter(Boolean))].map(esc).join("");
    this.near = ends ? new RegExp(`^.{1,3}[${ends}](?:ちゃん|さん)?$`) : null;
    this.named = new RegExp(`^(?:ね[えぇ]?|じゃ[あぁ]?|うん|はい|もう|それじゃ[あぁ]?)*${n}|${n}$`);
  }

  // "night" (answered with 「おやすみ」), "bye", or null: an ordinary line. named: it was said after the call
  of(text, named = false) {
    if (!this.list.length) return null;
    const t = String(text || "").trim(), k = core(t);
    if (!k || /[?？]\s*$/.test(t)) return null;  // 「終わり？」 asks
    const parts = t.split(/[、。，．,.!！\s]+/).filter((x) => core(x)), last = parts.at(-1);
    // the name misheard (「みんな、またね」「まるな、またね」): a short piece that ends with its sound
    if (parts.length > 1 && this.near?.test(core(parts[0])) && this.whole.test(core(parts.slice(1).join("")))) return this.kind(k);
    if (!this.whole.test(k) && !((named || this.named.test(k)) && k.length <= 30 && this.whole.test(core(last)))) return null;
    return this.kind(k);
  }
  kind(k) { return /おやすみ|ねる/.test(k) ? "night" : "bye"; }
}
