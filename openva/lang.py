"""Other languages.

How it works: speech recognition runs in your language(s) (needs the multilingual Whisper model), then the AI model turns
your request into a short English command so every built-in skill works, and turns the answer back into your language.
Message, note and reminder text is kept in your own language. Open questions are answered by the AI model directly in
your language. Replies are spoken with a matching system voice.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Dict, List, Optional

from . import config

NAMES = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese", "nl": "Dutch"}

_WORDS = {
    "en": "the and is are what how my you to of it in for on with please time today tomorrow when where who can do does me tell a an joke play some music many much set weather watch battery steps calendar timer".split(),
    "de": "der die das und ist nicht ich wie was wann wo mein meine meinen du bitte uhr heute morgen schick schicke sag sage ruf mach mache "
          "schalte zeig zeige spiel spiele wecker kannst könntest wetter wieviel viele nachricht erinner erinnere stell stelle ein eine einen "
          "mir mich auf für von mit wie spät welche welcher ruf mama papa musik spiel anrufen".split(),
    "fr": "le la les des est quelle quel mon ma mes je tu vous s'il plaît heure aujourd'hui demain appelle envoie dis quand où qui peux "
          "pouvez météo combien rappelle règle mets message pour avec une un minuteur dix minutes qu'est qu'est-ce j'ai joue sur dans du ai-je musique réveil montre pas batterie".split(),
    "es": "el la los las es qué cuál mi mis por favor hora hoy mañana llama envía dile pon cuándo dónde quién puedes tiempo cuánto "
          "recuérdame mensaje para con una un hola en pon temporizador diez minutos tengo calendario reloj pasos batería llama".split(),
    "it": "il lo la gli è che quale mio mia per favore ora oggi domani chiama invia di' metti quando dove chi puoi meteo quanto "
          "ricordami messaggio con una un imposta imposto dieci minuti minuto cosa ho calendario musica mettimi quanti passi orologio batteria sono sveglia ore su sul sulla".split(),
    "pt": "os as é que qual meu minha por favor hora hoje amanhã liga envia diz põe quando onde quem pode tempo quanto "
          "lembra mensagem para com uma um toca põe música minutos temporizador tenho amanhã calendário relógio passos bateria liga mãe no na em dei".split(),
    "nl": "de het een is wat hoe mijn jij alsjeblieft tijd vandaag morgen bel stuur zeg wanneer waar wie kun weer hoeveel "
          "herinner bericht voor met speel muziek zet timer minuten stuur agenda horloge stappen accu bel hoe laat op ik je naar".split(),
}
_ACCENTS = {"de": "äöüß", "fr": "éèêàçùâîôû", "es": "ñ¿¡áíóú", "it": "àèéìòù", "pt": "ãõçáéíóúâê", "nl": "ëï"}


def enabled() -> List[str]:
    """Languages you've turned on in Settings (always includes English)."""
    langs = [l for l in config.load().get("languages", []) if l in NAMES]
    return ["en"] + [l for l in langs if l != "en"]


def multilingual() -> bool:
    return len(enabled()) > 1


def detect_text(text: str, allowed: Optional[List[str]] = None) -> str:
    """A fast offline guess from common words and accents. Returns a language code from `allowed` (default: enabled)."""
    allowed = allowed or enabled()
    if len(allowed) < 2:
        return "en"
    toks = re.findall(r"[a-zà-ÿ'¿¡]+", text.lower())
    if not toks:
        return "en"
    scores: Dict[str, float] = {}
    for code in allowed:
        words = set(_WORDS.get(code, []))
        s = sum(1 for t in toks if t in words)
        s += 1.5 * sum(1 for ch in text.lower() if ch in _ACCENTS.get(code, "")) if code != "en" else 0
        scores[code] = s
    best = max(scores, key=lambda c: (scores[c], c == "en"))
    need = 2.0 if len(toks) >= 4 else 1.0                          # longer text needs more evidence than one stray word
    if best != "en" and scores[best] >= max(need, scores.get("en", 0) + 0.5):
        return best
    return "en"


# ---------- translation through the AI model ----------
_TO_EN = """You turn a spoken request in {lang} into a short English command for a voice assistant. Translate fully and literally; never summarize. Examples:
- "Wie spät ist es?" -> What time is it?
- "Welcher Tag ist heute?" -> What day is it today?
- "Wie ist das Wetter?" -> What's the weather?
- "Wie viele Schritte habe ich gemacht?" -> How many steps have I taken?
- "Wie ist der Akku meiner Uhr?" -> What's my watch battery?
- "Was ist 15 Prozent von 80?" -> What is 15 percent of 80?
- "Rechne 5 Meilen in Kilometer um" -> Convert 5 miles to kilometers
- "Stell einen Timer auf 10 Minuten" -> Set a timer for 10 minutes
- "Spiel etwas von Taylor Swift" -> Play Taylor Swift
- "Pausiere die Musik" -> Pause the music
- "Was steht morgen in meinem Kalender?" -> What's on my calendar tomorrow?
- "Habe ich neue E-Mails?" -> Do I have any new emails?
- "Erinnere mich morgen um 9 an den Zahnarzt" -> Remind me tomorrow at 9 to Zahnarzt
- "Ruf Papa an" -> Call Papa
- "Quelle heure est-il ?" -> What time is it?
- "Mets un minuteur de dix minutes" -> Set a timer for 10 minutes
- "Imposta un timer di dieci minuti" -> Set a timer for 10 minutes
- "Pon un temporizador de diez minutos" -> Set a timer for 10 minutes
- "Põe um temporizador de dez minutos" -> Set a timer for 10 minutes
- "Zet een timer van tien minuten" -> Set a timer for 10 minutes
- "Metti Taylor Swift su Spotify" -> Play Taylor Swift on Spotify
- "Pon Taylor Swift en Spotify" -> Play Taylor Swift on Spotify
- "¿Qué tiempo hace hoy?" -> What's the weather today?
Rules: translate only the instruction. Keep names exactly as written (Mama stays Mama). Keep any message, note or reminder content in its original language, word for word. Write numbers and times as digits. Output only the English command, nothing else."""

_FROM_EN = ("Translate this sentence into {lang}, addressing the user informally. Translate only what is written; add nothing. Keep every number, "
            "time, unit and name exactly as written, using digits (never spell numbers out, never change 12-hour times to 24-hour). "
            "Output only the translation, no quotes or notes.")


_FRAMES = {
    "de": [(r"^(?:schick|schicke|sende|schreib|schreibe)\s+(?P<who>(?!(?:eine?|einen|nachricht|sms|imessage|text|an|dass)\b)[^\s:,]+(?:\s+(?!(?:eine?|einen|nachricht|sms|imessage|text|an|dass)\b)[^\s:,]+)?)\s+(?:eine?\s+)?(?:nachricht|sms|imessage|text)\s*[:,]?\s*(?:dass\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^(?:schick|sende|schreib)\s+(?:eine?\s+)?(?:nachricht|sms|text)\s+an\s+(?P<who>[^\s:,]+)\s*[:,]?\s*(?:dass\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^sag(?:e)?\s+(?P<who>[^\s:,]+)\s*,?\s*(?:dass\s+)?(?P<msg>.+)$", "Tell {who} {msg}"),
           (r"^merk\s+dir\s*,?\s*(?:dass\s+)?(?P<msg>.+)$", "Remember that {msg}")],
    "fr": [(r"^(?:envoie|écris|envoyer)\s+(?:un\s+)?(?:message|sms|texto)\s+à\s+(?P<who>[^\s:,]+)\s*[:,]?\s*(?:que\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^dis\s+à\s+(?P<who>[^\s:,]+)\s*,?\s*(?:que\s+)?(?P<msg>.+)$", "Tell {who} {msg}"),
           (r"^(?:souviens-toi|rappelle-toi|retiens)\s+(?:que\s+)?(?P<msg>.+)$", "Remember that {msg}")],
    "es": [(r"^(?:envía|envia|manda|escribe)\s+(?:un\s+)?(?:mensaje|sms)\s+a\s+(?P<who>[^\s:,]+)\s*[:,]?\s*(?:que\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^dile\s+a\s+(?P<who>[^\s:,]+)\s*,?\s*(?:que\s+)?(?P<msg>.+)$", "Tell {who} {msg}"),
           (r"^recuerda\s+(?:que\s+)?(?P<msg>.+)$", "Remember that {msg}")],
    "it": [(r"^(?:invia|manda|scrivi)\s+(?:un\s+)?(?:messaggio|sms)\s+a\s+(?P<who>[^\s:,]+)\s*[:,]?\s*(?:che\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^di'?\s+a\s+(?P<who>[^\s:,]+)\s*,?\s*(?:che\s+)?(?P<msg>.+)$", "Tell {who} {msg}"),
           (r"^ricorda\s+(?:che\s+)?(?P<msg>.+)$", "Remember that {msg}")],
    "pt": [(r"^(?:envia|manda|escreve)\s+(?:uma\s+)?(?:mensagem|sms)\s+(?:para|a)\s+(?P<who>[^\s:,]+)\s*[:,]?\s*(?:que\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^diz\s+(?:à|a)\s+(?P<who>[^\s:,]+)\s*,?\s*(?:que\s+)?(?P<msg>.+)$", "Tell {who} {msg}"),
           (r"^lembra-te\s+(?:que\s+)?(?P<msg>.+)$", "Remember that {msg}")],
    "nl": [(r"^(?:stuur|schrijf)\s+(?P<who>[^\s:,]+)\s+(?:een\s+)?(?:bericht|sms)\s*[:,]?\s*(?:dat\s+)?(?P<msg>.+)$", "Text {who} saying {msg}"),
           (r"^zeg\s+(?:tegen\s+)?(?P<who>[^\s:,]+)\s*,?\s*(?:dat\s+)?(?P<msg>.+)$", "Tell {who} {msg}"),
           (r"^onthoud\s+(?:dat\s+)?(?P<msg>.+)$", "Remember that {msg}")],
}


def frame_to_english(text: str, lang: str) -> Optional[str]:
    """Message/remember requests are rebuilt in English by code, so the person's name and the words to send stay untouched."""
    for pat, tmpl in _FRAMES.get(lang, []):
        m = re.match(pat, text.strip().rstrip("?!."), re.I)
        if m:
            g = {k: v.strip() for k, v in m.groupdict().items() if v}
            if len(g.get("msg", "")) >= 2:
                return tmpl.format(who=g.get("who", ""), msg=g["msg"]).replace("  ", " ")
    return None


def to_english(llm, text: str, lang: str) -> Optional[str]:
    framed = frame_to_english(text, lang)
    if framed:
        return framed
    if not llm or not llm.available:
        return None
    out = llm.once(_TO_EN.format(lang=NAMES.get(lang, lang)), text, 80, 0)
    out = (out or "").strip().strip("\"'").splitlines()[0].strip() if out and out.strip() else None
    if not out or len(out) > 3 * len(text) + 40:
        return None
    if re.match(r"(?i)^(?:you can|i can|sure|here|certainly|of course|to |the command)\b", out):     # an explanation, not a command
        return None
    return out.rstrip(".")


def _digits(text: str) -> List[str]:
    """Numbers as digit strings, ignoring separators: '2,166' and '2.166' both become '2166'."""
    return sorted(re.sub(r"[.,](?=\d)", "", n) for n in re.findall(r"\d[\d.,]*\d|\d", text))


def _digit_variants(text: str) -> List[List[str]]:
    """The numbers of `text`, plus the variant where 12-hour times became 24-hour (a German "16:13 Uhr" is fine for "4:13 PM")."""
    out = [_digits(text)]

    def to24(m):
        h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "PM" else 0)
        return f"{h}:{m.group(2)}"
    t24 = re.sub(r"\b(\d{1,2}):(\d{2})\s*([AaPp][Mm])\b", to24, text)
    if t24 != text:
        out.append(_digits(t24))
    return out


def from_english(llm, text: str, lang: str) -> Optional[str]:
    """The reply in the user's language, or None (the caller then keeps the English reply). A translation that loses or
    changes a number is rejected: small models do that."""
    if not llm or not llm.available or "```" in text:        # code/output blocks stay as they are
        return None
    src = re.sub(r"\b(?:your|my) watch\b", lambda m: m.group(0).replace("watch", "smartwatch"), text, flags=re.I)   # "Uhr", not "Uhrzeiger"
    out = llm.once(_FROM_EN.format(lang=NAMES.get(lang, lang)), src, 200, 0)
    out = out.strip().strip("\"'") if out and out.strip() else None
    if out and len(out) > 3 * len(text) + 40:                  # a rambling answer is not a translation
        return None
    if out and _digits(out) not in _digit_variants(text):
        return None
    return out


def reply_instruction(lang: str) -> str:
    """Tell the chat model which language to answer in (so an English question after a German one isn't answered in German)."""
    if lang != "en":
        return f"\nThe user writes in {NAMES.get(lang, lang)}. Always reply in {NAMES.get(lang, lang)}."
    return "\nReply in English." if multilingual() else ""


# ---------- speaking: a system voice for the language ----------
_voices: Dict[str, Optional[str]] = {}


_PREFER = {"de": ["Anna", "Markus", "Petra", "Yannick"], "fr": ["Thomas", "Amélie", "Jacques", "Audrey"], "es": ["Mónica", "Paulina", "Jorge", "Diego"],
           "it": ["Alice", "Luca"], "pt": ["Luciana", "Joana", "Felipe"], "nl": ["Xander", "Ellen", "Claire"]}


def voice_for(lang: str) -> Optional[str]:
    """A system voice for the language: Premium/Enhanced first, then a good default, never a novelty voice."""
    if lang in _voices:
        return _voices[lang]
    best = None
    try:
        out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
        cands = []
        for line in out.splitlines():
            m = re.match(r"^(.*?)\s+([a-z]{2})[_-]([A-Z]{2})\s+#", line)
            if m and m.group(2) == lang:
                full = m.group(1).strip()
                base = full.split(" (")[0]
                quality = 0 if "Premium" in full else 1 if "Enhanced" in full else 2
                pref = _PREFER.get(lang, [])
                cands.append((quality, pref.index(base) if base in pref else 99, full))
        cands.sort()
        best = cands[0][2] if cands and cands[0][1] != 99 else (cands[0][2] if cands else None)
    except Exception:
        pass
    _voices[lang] = best
    return best


# ---------- is the multilingual speech model installed? ----------
def model_cached(name: str) -> bool:
    d = os.path.expanduser(f"~/.cache/huggingface/hub/models--Systran--faster-whisper-{name}/snapshots")
    return os.path.isdir(d) and any(os.scandir(d))


# ---------- spoken confirmations for messages, calls and email (fixed phrases; the message itself is never translated) ----------
_CONFIRM = {
    "de": {"message": "Ich schicke {who}: {say}. Senden?", "call": "Ich rufe {who} an. Soll ich?", "facetime": "Ich starte einen FaceTime-Anruf mit {who}. Soll ich?",
           "email": "Ich maile {who} mit dem Betreff {say}. Senden?"},
    "fr": {"message": "J'envoie à {who} : {say}. J'envoie ?", "call": "J'appelle {who}. J'y vais ?", "facetime": "Je lance un appel FaceTime avec {who}. J'y vais ?",
           "email": "J'envoie un e-mail à {who} avec l'objet {say}. J'envoie ?"},
    "es": {"message": "Le envío a {who}: {say}. ¿Lo envío?", "call": "Voy a llamar a {who}. ¿Sigo?", "facetime": "Inicio una llamada de FaceTime con {who}. ¿Sigo?",
           "email": "Envío un correo a {who} con el asunto {say}. ¿Lo envío?"},
    "it": {"message": "Mando a {who}: {say}. Lo invio?", "call": "Chiamo {who}. Procedo?", "facetime": "Avvio una chiamata FaceTime con {who}. Procedo?",
           "email": "Mando un'email a {who} con oggetto {say}. La invio?"},
    "pt": {"message": "Vou enviar a {who}: {say}. Envio?", "call": "Vou ligar para {who}. Posso?", "facetime": "Vou iniciar uma chamada FaceTime com {who}. Posso?",
           "email": "Vou enviar um e-mail a {who} com o assunto {say}. Envio?"},
    "nl": {"message": "Ik stuur {who}: {say}. Versturen?", "call": "Ik bel {who}. Doorgaan?", "facetime": "Ik start een FaceTime-gesprek met {who}. Doorgaan?",
           "email": "Ik mail {who} met onderwerp {say}. Versturen?"},
}


def confirm_phrase(lang: str, kind: str, who: str, say: str) -> Optional[str]:
    t = _CONFIRM.get(lang, {}).get(kind)
    return t.format(who=who, say=say) if t else None
