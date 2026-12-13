"""Built-in skills. Each skill is a function registered with a regex pattern."""
from __future__ import annotations

import ast
import datetime as dt
import json
import operator
import random
import re
import subprocess
import threading
import urllib.parse
import urllib.request
import webbrowser
from typing import Callable, List, Optional, Tuple

Speak = Callable[[str], None]


Trace = Callable[[str, str], None]          # (kind "step" | "thought", text)
_trace: Trace = lambda kind, text: None


def note(text: str) -> None:
    """Record a step for Verbose mode (what a skill is doing right now)."""
    _trace("step", text)


class Context:
    """What a skill can use: a way to speak (for timers) and a flag to quit."""

    def __init__(self, speak: Speak):
        self.speak = speak
        self.quit = False
        self.trace: Trace = lambda kind, text: None
        self.emit: Callable[..., None] = lambda state, **kw: None   # events to the app (approval cards etc.)
        self.tools: list = []                                       # tool-call rows for the current request
        self.pending: Optional[dict] = None                         # a command waiting for approval
        self.via = "typed"                                          # "voice" or "typed": how the current request arrived
        self.llm = None


Handler = Callable[[re.Match, Context], str]
# (pattern, handler, raw, examples). `raw` skills carry your exact words (shell commands, notes, reminders, ...), so they
# are never matched on a cleaned-up copy of what you said. `examples` are sample phrasings used for typo-tolerant matching.
_SKILLS: List[Tuple[re.Pattern, Handler, bool, List[str]]] = []


def skill(pattern: str, first: bool = False, raw: bool = False, examples=()):
    """Register a skill. first=True gives it priority over earlier-registered ones."""
    def deco(fn: Handler) -> Handler:
        entry = (re.compile(pattern, re.I), fn, raw, list(examples))
        _SKILLS.insert(0, entry) if first else _SKILLS.append(entry)
        return fn
    return deco


# ---------- loosening: clean up what was said before matching ----------
SLANG = {"batt": "battery", "btry": "battery", "batry": "battery", "batery": "battery", "whats": "what's", "wat": "what", "wats": "what's", "wht": "what", "whtas": "what's", "hows": "how's", "wheres": "where's",
         "whos": "who's", "thats": "that's", "im": "i'm", "ive": "i've", "dont": "don't", "cant": "can't", "wont": "won't", "didnt": "didn't",
         "isnt": "isn't", "u": "you", "ur": "your", "r": "are", "tmrw": "tomorrow", "tmr": "tomorrow", "tmrrw": "tomorrow", "2moro": "tomorrow",
         "tomorow": "tomorrow", "tonite": "tonight", "msg": "message", "txt": "text", "wanna": "want to", "gonna": "going to", "gotta": "have to",
         "lemme": "let me", "gimme": "give me", "pls": "please", "plz": "please", "thx": "thanks", "ty": "thanks", "w/": "with", "abt": "about",
         "temp": "temperature", "mins": "minutes", "min": "minutes", "secs": "seconds", "sec": "seconds", "hrs": "hours", "weahter": "weather",
         "wether": "weather", "wheather": "weather", "calender": "calendar", "calandar": "calendar", "reminder": "reminder", "remindme": "remind me",
         "alrm": "alarm", "spotfy": "spotify", "sleeep": "sleep", "steeps": "steps"}
_LEAD = re.compile(r"^(?:(?:hey|hi|hello|ok|okay|yo|so|um+|uh+|well|alright|right)[, ]+)+", re.I)
_POLITE = re.compile(r"^(?:(?:can|could|would|will) you(?: please)?|please|pls|plz|i (?:want|need|would like|'d like|wanna) (?:you )?to|i'd like you to|go ahead and|just|"
                     r"i want to know|do me a favou?r and|i was wondering(?: if you could)?|tell me)\s+", re.I)
_TRAIL = re.compile(r"[\s,]+(?:rn|right now|real quick|quickly|for me|please|pls|plz|thanks|thank you|thx|asap|now)$", re.I)


def normalize_light(text: str) -> str:
    """Safe tidy-ups only: apostrophes, greeting/politeness at the start, 'please' at the end."""
    t = text.replace("\u2019", "'").replace("\u2018", "'").strip()
    for _ in range(3):
        before = t
        t = _LEAD.sub("", t).strip() if _LEAD.sub("", t).strip() else t
        t = _POLITE.sub("", t).strip()
        t = re.sub(r"[\s,]+(?:please|pls|plz)$", "", t, flags=re.I)
        if t == before:
            break
    return t or text


def normalize_full(text: str) -> str:
    """Also expands slang and typos and drops filler like 'rn' or 'for me'."""
    t = normalize_light(text)
    words = [SLANG.get(w.lower(), w) if re.fullmatch(r"[A-Za-z0-9/]+", w) else w for w in t.split()]
    t = " ".join(words)
    for _ in range(2):
        t = _TRAIL.sub("", t).strip()
    return re.sub(r"\s+", " ", t) or text


# ---------- typo-tolerant fallback for read-only questions ----------
_STOP = {"what", "what's", "whats", "is", "are", "was", "the", "a", "an", "my", "me", "i", "you", "your", "do", "does", "did", "how",
         "much", "many", "tell", "show", "give", "get", "check", "to", "of", "on", "in", "at", "for", "it", "this", "that", "right", "now",
         "please", "can", "could", "would", "about", "currently", "today's", "current", "level", "status", "number", "of"}
_SYN = {"charge": "battery", "charged": "battery", "charging": "battery", "juice": "battery", "power": "battery", "pulse": "heart", "bpm": "heart",
        "hr": "heart", "hrt": "heart", "walked": "steps", "walk": "steps", "step": "steps", "slept": "sleep", "sleeping": "sleep",
        "rested": "readiness", "recovery": "readiness", "recovered": "readiness", "forecast": "weather", "raining": "weather", "rain": "weather",
        "o'clock": "time", "clock": "time", "date": "date", "day": "date", "emails": "mail", "email": "mail", "inbox": "mail", "messages": "mail",
        "schedule": "calendar", "agenda": "calendar", "meetings": "calendar", "events": "calendar", "playing": "playing", "song": "playing", "track": "playing"}


def _tokens(text: str) -> List[str]:
    out = []
    for w in re.findall(r"[a-z0-9']+", text.lower()):
        w = _SYN.get(w, SLANG.get(w, w))
        if w in _STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def _similarity(a: List[str], b: List[str]) -> Tuple[float, int]:
    """Dice score over tokens, where near-spellings count as equal ("batery" ~ "battery"). Returns (score, matched)."""
    import difflib
    pool, matched = list(b), 0
    for t in a:
        best, bi = 0.0, -1
        for i, u in enumerate(pool):
            r = 1.0 if t == u else (difflib.SequenceMatcher(None, t, u).ratio() if min(len(t), len(u)) >= 4 else 0.0)
            if r >= 0.8 and r > best:
                best, bi = r, i
        if bi >= 0:
            matched += 1
            pool.pop(bi)
    return (2 * matched / (len(a) + len(b)) if a and b else 0.0), matched


def fuzzy_match(text: str):
    """(skill entry, example phrase, score) for the closest known phrasing, or None."""
    toks = _tokens(text)
    if len(toks) < 2 or len(toks) > 8:               # one word ("battery") is too vague to guess at
        return None
    best = None
    for entry in _SKILLS:
        for ex in entry[3]:
            etoks = _tokens(ex)
            if len(etoks) < 2:                       # examples with a single keyword are covered by the regexes
                continue
            score, matched = _similarity(toks, etoks)
            if matched >= 2 and score >= 0.75 and (best is None or score > best[2]):
                best = (entry, ex, score)
    return best


def _invoke(fn, m, ctx):
    """Runs a skill, turning "that tool doesn't exist here" (a macOS-only command on a non-mac OS) into a plain
    message instead of a crash. Windows/Linux builds are a smaller first cut; see windows/README.md."""
    try:
        return fn(m, ctx)
    except FileNotFoundError:
        return "That needs a macOS-only tool that isn't on this computer, so I can't do it here."


def run_skill(name: str, request: str, ctx: Context):
    """Run the skill the AI chose. Only that skill's own pattern is used, to pull the details (names, times, numbers) out of `request`.
    Returns ("ok", reply) / ("nomatch", None) when the wording doesn't fit that skill / ("unknown", None)."""
    global _trace
    _trace = ctx.trace
    entries = [e for e in _SKILLS if e[1].__name__ == name]
    if not entries:
        return "unknown", None
    original = request.strip().rstrip("?.!").strip()
    for t in dict.fromkeys([original, normalize_light(original).rstrip("?.!").strip(), normalize_full(original).rstrip("?.!").strip()]):
        for pat, fn, _raw, _ex in entries:
            m = pat.search(t)
            if m:
                found = {k: v for k, v in m.groupdict().items() if v}
                ctx.trace("step", f"The AI chose skill “{name}”" + (f" with {found}" if found else ""))
                return "ok", _invoke(fn, m, ctx)
    return "nomatch", None


def dispatch(text: str, ctx: Context) -> Optional[str]:
    global _trace
    _trace = ctx.trace
    original = text.strip().rstrip("?.!").strip()
    light, full = normalize_light(original).rstrip("?.!").strip(), normalize_full(original).rstrip("?.!").strip()
    variants = [("", original)]
    if light != original:
        variants.append(("light", light))
    if full not in (original, light):
        variants.append(("full", full))
    for kind, t in variants:
        for pat, fn, raw, _ex in _SKILLS:
            if raw and kind == "full":
                continue                                  # these carry your exact words; never match a rewritten copy
            m = pat.search(t)
            if m:
                found = {k: v for k, v in m.groupdict().items() if v}
                if kind:
                    ctx.trace("step", f"Understood “{original}” as “{t}”")
                ctx.trace("step", f"Matched skill “{fn.__name__}”" + (f" with {found}" if found else ""))
                reply = _invoke(fn, m, ctx)
                if reply is not None:               # a skill may decline (None) and let later ones try
                    return reply
    hit = fuzzy_match(full)
    if hit:
        (pat, fn, _raw, _ex), example, score = hit
        m = pat.search(example)
        if m:
            ctx.trace("step", f"Closest known request: “{example}” ({score:.0%} match)")
            ctx.trace("step", f"Matched skill “{fn.__name__}”")
            reply = fn(m, ctx)
            if reply is not None:
                return reply
    return None


def _osa(script: str) -> str:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return r.stdout.strip()


# ---------- basics ----------
@skill(r"\b(goodbye|bye|quit|exit|shut down|stop listening)\b")
def bye(m, ctx):
    ctx.quit = True
    return "Goodbye!"


@skill(r"^(hi|hello|hey)\b|how are you")
def hello(m, ctx):
    return random.choice(["Hello! How can I help?", "Hi there. What can I do for you?"])


@skill(r"\bwhat('?s| is) your name|who are you")
def name(m, ctx):
    return "I'm OpenVA, an open-source voice assistant."


@skill(r"\bwhat time\b|\bthe time\b", examples=['what time is it', 'the time', "what's the time"])
def time_(m, ctx):
    return "It's " + dt.datetime.now().strftime("%-I:%M %p").lstrip("0") + "."


@skill(r"\bwhat day\b|\bwhat('?s| is) (the |today'?s )?(date|day)\b|\btoday'?s date\b", examples=["what's the date", 'what day is it', "today's date"])
def date(m, ctx):
    return "Today is " + dt.datetime.now().strftime("%A, %B %-d, %Y") + "."


@skill(r"\bjoke\b")
def joke(m, ctx):
    return random.choice([
        "Why do programmers prefer dark mode? Because light attracts bugs.",
        "I would tell you a UDP joke, but you might not get it.",
        "There are 10 kinds of people: those who understand binary and those who don't.",
    ])


# ---------- math ----------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg,
        ast.Mod: operator.mod}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 100:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported")


@skill(r"^(?:what('?s| is)|calculate|compute)\s+(?P<expr>[\d\s.+\-*/x×÷^%()]*(?:plus|minus|times|divided by|over|to the power of|[+\-*/x×÷^])[\d\s.+\-*/x×÷^%()plusminetdvbohrw]*)$", raw=True)
def calc(m, ctx):
    e = m.group("expr").lower()
    for a, b in [("plus", "+"), ("minus", "-"), ("times", "*"), ("divided by", "/"),
                 ("over", "/"), ("to the power of", "**"), ("x", "*"), ("×", "*"),
                 ("÷", "/"), ("^", "**")]:
        e = e.replace(a, b)
    try:
        v = _eval(ast.parse(e.strip(), mode="eval"))
    except Exception:
        return "Sorry, I couldn't work that out."
    return f"That's {round(v, 6):g}."


# ---------- apps & web ----------
_APP_ALIASES = {"settings": "System Settings", "system preferences": "System Settings",
                "preferences": "System Settings", "browser": "Safari", "web browser": "Safari",
                "chrome": "Google Chrome", "vscode": "Visual Studio Code", "code": "Visual Studio Code",
                "word": "Microsoft Word", "excel": "Microsoft Excel", "messages": "Messages"}
_FILLER = {"my", "the", "a", "an", "up", "me", "your", "our"}


def _app_name(raw: str) -> str:
    w = raw.lower().split()
    while w and w[0] in _FILLER:
        w.pop(0)
    while w and w[-1] == "please":
        w.pop()
    if len(w) > 1 and w[-1] in ("app", "application"):
        w.pop()
    name = " ".join(w)
    return _APP_ALIASES.get(name, name.title())


@skill(r"\b(?:open|launch|start)\s+(?P<app>[a-z0-9 .]+)$", raw=True)
def open_app(m, ctx):
    app = _app_name(m.group("app"))
    if not app:
        return "Which app should I open?"
    r = subprocess.run(["open", "-a", app], capture_output=True)
    return f"Opening {app}." if r.returncode == 0 else f"I couldn't find an app called {app}."


@skill(r"\b(?:search|google|look up)\s+(?:the web\s+|for\s+)*(?P<q>.+?)\s+(?:in|with|using|on)\s+(?:my\s+|the\s+)?(?:browser|safari|chrome|firefox)\b", raw=True)
def search(m, ctx):
    q = m.group("q")
    webbrowser.open("https://duckduckgo.com/?q=" + urllib.parse.quote(q))
    return f"Opening a search for {q} in your browser."


def fetch_weather(city: str = "") -> Optional[str]:
    url = "https://wttr.in/" + urllib.parse.quote(city.strip()) + "?format=j1"
    note(f"Fetching the weather from {url}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
        d = json.load(urllib.request.urlopen(req, timeout=8))
        cur = d["current_condition"][0]
        where = d["nearest_area"][0]["areaName"][0]["value"]
        return (f"In {where} it's {cur['weatherDesc'][0]['value'].lower().strip()} and "
                f"{cur['temp_F']} degrees Fahrenheit, {cur['temp_C']} Celsius.")
    except Exception:
        return None


@skill(r"\bweather(?:\s+(?:in|for|at)\s+(?P<city>[a-z .,]+))?", examples=["what's the weather", "how's the weather", 'weather forecast'])
def weather(m, ctx):
    return fetch_weather(m.group("city") or "") or "I couldn't get the weather right now."


# ---------- system ----------
@skill(r"\bvolume\s+(?:to\s+)?(?P<v>\d{1,3})")
def volume_set(m, ctx):
    v = max(0, min(100, int(m.group("v"))))
    _osa(f"set volume output volume {v}")
    return f"Volume set to {v}."


@skill(r"\b(turn|volume)\s+(?:the\s+)?(?:volume\s+)?(?P<d>up|down)|\b(?P<d2>louder|quieter)")
def volume_step(m, ctx):
    up = (m.group("d") or "") == "up" or m.group("d2") == "louder"
    cur = int(_osa("output volume of (get volume settings)") or 50)
    new = max(0, min(100, cur + (15 if up else -15)))
    _osa(f"set volume output volume {new}")
    return f"Volume {new}."


@skill(r"\b(?:my|mac|macbook|laptop|computer)\b.*\bbattery\b|\bbattery\s+(?:level|percent(?:age)?|status|left|remaining)\b|\bhow much battery\b|^battery$|^what(?:'s| is)\s+battery\b",
       examples=["what's my battery", 'battery level', 'mac battery'])
def battery(m, ctx):
    out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    p = re.search(r"(\d+)%", out)
    return f"Battery is at {p.group(1)} percent." if p else "I couldn't read the battery."
