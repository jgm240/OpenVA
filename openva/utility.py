"""The rest of the everyday utility commands: system toggles, maps, unit and currency conversion, definitions,
world clocks, alarms, dice, translation and screenshots."""
from __future__ import annotations

import calendar
import datetime as dt
import json
import random
import re
import shlex
import shutil
import subprocess
import urllib.parse
import urllib.request
from typing import List, Optional

from . import shell, timers
from .notes import _ADD_REMINDER, _osa as _notes_osa, parse_when
from .shell import Tools
from .skills import note, skill


def _run(args: List[str], timeout: int = 20):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def _osa(script: str) -> str:
    r = _run(["osascript", "-e", script])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def _get_json(url: str, timeout: int = 10):
    req = urllib.request.Request(url, headers={"User-Agent": "OpenVA/1"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


# ================= system toggles =================
@skill(r"\b(?:turn|switch|set|enable|disable|toggle)\b.*\b(?P<mode>dark|light) mode\b|\b(?P<mode2>dark|light) mode\s+(?P<s>on|off)\b|\btoggle (?:the )?appearance\b|\bswitch to (?P<mode3>dark|light)\b", first=True)
def dark_mode(m, ctx):
    g = m.groupdict()
    text = m.string.lower()
    mode = g.get("mode") or g.get("mode2") or g.get("mode3") or "dark"
    off = bool(re.search(r"\boff\b|\bdisable\b", text))
    want_dark = (mode == "dark") != off
    toggle = "toggle" in text
    T = Tools(ctx)
    t = T.begin("Switch to dark mode" if want_dark and not toggle else "Switch to light mode" if not toggle else "Toggle dark mode")
    try:
        script = ('tell application "System Events" to tell appearance preferences to set dark mode to not dark mode' if toggle else
                  f'tell application "System Events" to tell appearance preferences to set dark mode to {"true" if want_dark else "false"}')
        _osa(script)
    except Exception:
        T.end(t, False, "needs permission to control System Events")
        return "I couldn't change it. Allow OpenVA to control System Events in System Settings."
    T.end(t, True, "done")
    return "Toggled dark mode." if toggle else ("Dark mode is on." if want_dark else "Light mode is on.")


def _wifi_device() -> Optional[str]:
    out = _run(["networksetup", "-listallhardwareports"]).stdout
    m = re.search(r"Hardware Port: (?:Wi-Fi|AirPort)\s*\nDevice: (\w+)", out)
    return m.group(1) if m else None


@skill(r"\b(?:turn|switch)\s+(?P<s>on|off)\s+(?:the\s+)?wi-?fi\b|\bwi-?fi\s+(?P<s2>on|off)\b|\b(?P<s3>enable|disable)\s+wi-?fi\b", first=True)
def wifi(m, ctx):
    g = m.groupdict()
    s = (g["s"] or g["s2"] or ("on" if g["s3"] == "enable" else "off")).lower()
    T = Tools(ctx)
    t = T.begin(f"Turn Wi-Fi {s}")
    dev = _wifi_device()
    if not dev:
        T.end(t, False, "no Wi-Fi device found")
        return "I couldn't find a Wi-Fi device."
    r = _run(["networksetup", "-setairportpower", dev, s])
    if r.returncode != 0 or "Error" in r.stdout + r.stderr:
        T.end(t, False, (r.stdout + r.stderr).strip()[:80])
        return "I couldn't change Wi-Fi."
    T.end(t, True, f"{dev} is {s}")
    return f"Wi-Fi is {s}."


@skill(r"\b(?:turn|switch)\s+(?P<s>on|off)\s+(?:the\s+)?bluetooth\b|\bbluetooth\s+(?P<s2>on|off)\b", first=True)
def bluetooth(m, ctx):
    s = (m.group("s") or m.group("s2")).lower()
    exe = shutil.which("blueutil", path="/opt/homebrew/bin:/usr/local/bin:" + "/usr/bin")
    T = Tools(ctx)
    t = T.begin(f"Turn Bluetooth {s}")
    if not exe:
        T.end(t, False, "needs the blueutil tool")
        return "To switch Bluetooth by voice I need a small tool. Install it with: brew install blueutil."
    r = _run([exe, "--power", "1" if s == "on" else "0"])
    T.end(t, r.returncode == 0, f"Bluetooth {s}" if r.returncode == 0 else r.stderr.strip()[:80])
    return f"Bluetooth is {s}." if r.returncode == 0 else "I couldn't change Bluetooth."


@skill(r"^(?:please\s+)?(?P<v>mute|unmute)(?:\s+(?:the\s+|my\s+)?(?:sound|volume|audio|mac|computer))?$", first=True)
def mute(m, ctx):
    on = m.group("v").lower() == "mute"
    _osa(f"set volume output muted {'true' if on else 'false'}")
    return "Muted." if on else "Unmuted."


@skill(r"\b(?:turn|put|bring|make)?\s*(?:the\s+)?(?:screen\s+)?brightness\s+(?P<d>up|down)\b|\b(?P<d2>brighten|dim)\s+(?:the\s+)?screen\b|\b(?:increase|decrease|raise|lower)\s+(?:the\s+)?brightness\b", first=True)
def brightness(m, ctx):
    t = m.string.lower()
    up = bool(re.search(r"\bup\b|brighten|increase|raise", t))
    T = Tools(ctx)
    row = T.begin(f"Brightness {'up' if up else 'down'}")
    try:
        _osa('tell application "System Events"\nrepeat 4 times\nkey code %d\nend repeat\nend tell' % (144 if up else 145))
    except Exception:
        T.end(row, False, "needs Accessibility permission")
        return "I couldn't change the brightness. Allow OpenVA under Privacy & Security → Accessibility."
    T.end(row, True, "done")
    return "Brighter." if up else "Dimmer."


@skill(r"\block\s+(?:my\s+|the\s+)?(?:screen|mac|computer|laptop)\b|\block\s+(?:it|up)$", first=True)
def lock_screen(m, ctx):
    r = _run(["pmset", "displaysleepnow"])
    return "Locking." if r.returncode == 0 else "I couldn't lock the screen."


@skill(r"\bput\s+(?:my\s+|the\s+)?(?:mac|computer|laptop)\s+(?:to\s+)?sleep\b|\bgo to sleep\b|^sleep(?:\s+mode)?$", first=True)
def sleep_mac(m, ctx):
    r = _run(["pmset", "sleepnow"])
    return "Going to sleep." if r.returncode == 0 else "I couldn't put the Mac to sleep."


@skill(r"^(?:please\s+)?(?P<a>restart|reboot|shut\s*down|power off|log\s*out|sign out)(?:\s+(?:my|the)\s+(?:mac|computer|laptop))?$", first=True)
def power_action(m, ctx):
    a = re.sub(r"\s+", "", m.group("a").lower())
    verb, what = (("restart", "Restart your Mac") if a in ("restart", "reboot") else ("log out", "Log out") if a in ("logout", "signout") else ("shut down", "Shut down your Mac"))
    return shell.request(ctx, f'osascript -e {shlex.quote(f"tell application " + chr(34) + "System Events" + chr(34) + f" to {verb}")}', fixit=False, risky=True,
                         title=what, detail="Unsaved work in other apps may be lost.", button={"restart": "Restart", "log out": "Log Out"}.get(verb, "Shut Down"), summary=f"I'm ready to {verb}. Confirm?",
                         label=what, done="On it.")


@skill(r"\bempty\s+(?:the\s+|my\s+)?(?:trash|bin)\b", first=True)
def empty_trash(m, ctx):
    return shell.request(ctx, "osascript -e 'tell application \"Finder\" to empty trash'", fixit=False, risky=True, title="Empty the Trash",
                         detail="Everything in the Trash will be permanently deleted.", button="Empty",
                         summary="This permanently deletes everything in the Trash. Empty it?", label="Empty the Trash", done="The Trash is empty.")


@skill(r"\b(?:take|grab|capture)\s+(?:a\s+)?screenshot\b|\bscreenshot\s+(?:of\s+)?(?:my\s+)?screen\b", first=True)
def screenshot(m, ctx):
    path = f"~/Desktop/OpenVA Screenshot {dt.datetime.now():%Y-%m-%d at %H.%M.%S}.png"
    full = path.replace("~", __import__("os").path.expanduser("~"))
    T = Tools(ctx)
    t = T.begin("Take a screenshot")
    r = _run(["screencapture", "-x", full])
    ok = r.returncode == 0 and __import__("os").path.exists(full)
    T.end(t, ok, "Saved to your Desktop" if ok else "failed (Screen Recording permission?)")
    return "Saved a screenshot to your Desktop." if ok else "I couldn't take it. Allow OpenVA under Privacy & Security → Screen Recording."


_PANES = {"wifi": "com.apple.wifi-settings-extension", "wi-fi": "com.apple.wifi-settings-extension", "bluetooth": "com.apple.BluetoothSettings",
          "sound": "com.apple.Sound-Settings.extension", "display": "com.apple.Displays-Settings.extension", "displays": "com.apple.Displays-Settings.extension",
          "battery": "com.apple.Battery-Settings.extension", "notifications": "com.apple.Notifications-Settings.extension",
          "privacy": "com.apple.settings.PrivacySecurity.extension", "keyboard": "com.apple.Keyboard-Settings.extension",
          "trackpad": "com.apple.Trackpad-Settings.extension", "network": "com.apple.Network-Settings.extension",
          "general": "com.apple.systempreferences.GeneralSettings", "focus": "com.apple.Focus-Settings.extension",
          "wallpaper": "com.apple.Wallpaper-Settings.extension", "storage": "com.apple.settings.Storage"}


@skill(r"^(?:please\s+)?(?:open|show|go to)\s+(?:the\s+|my\s+)?(?P<p>wi-?fi|bluetooth|sound|displays?|battery|notifications|privacy|keyboard|trackpad|network|general|focus|wallpaper|storage)\s+settings$", first=True)
def settings_pane(m, ctx):
    pane = m.group("p").lower()
    r = _run(["open", f"x-apple.systempreferences:{_PANES[pane]}"])
    if r.returncode != 0:
        _run(["open", "-a", "System Settings"])
    return f"Opening {pane} settings."


# ================= maps =================
@skill(r"^(?:please\s+)?(?:get\s+)?(?:directions|navigate|route|take me|drive me|how do i get|how can i get|walk me)\s+(?:to|me to)\s+(?P<dest>.+)$", first=True)
def directions(m, ctx):
    dest = m.group("dest").strip()
    t = m.string.lower()
    flag = "w" if re.search(r"\bwalk", t) else "r" if re.search(r"\btransit|bus|train|subway\b", t) else "d"
    url = f"maps://?daddr={urllib.parse.quote(dest)}&dirflg={flag}"
    note(f"Opening {url}")
    _run(["open", url])
    return f"Getting {'walking ' if flag == 'w' else 'transit ' if flag == 'r' else ''}directions to {dest} in Maps."


@skill(r"^(?:please\s+)?(?:find|show(?:\s+me)?|search for|look for)\s+(?P<q>.+?)\s+(?:near me|nearby|around here|close by|near here)$", first=True)
def nearby(m, ctx):
    q = m.group("q").strip()
    _run(["open", f"maps://?q={urllib.parse.quote(q)}"])
    return f"Looking for {q} near you in Maps."


# ================= conversions =================
_NUMS = {"a": 1, "an": 1, "one": 1, "half": 0.5, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "twenty": 20, "fifty": 50, "hundred": 100, "a hundred": 100, "thousand": 1000}
_UNITS = {}                      # name -> (category, factor to the base unit)


def _u(category: str, factor: float, *names: str) -> None:
    for n in names:
        _UNITS[n] = (category, factor)


_u("length", 1, "meter", "meters", "metre", "metres", "m")
_u("length", 1000, "kilometer", "kilometers", "kilometre", "kilometres", "km", "k")
_u("length", 0.01, "centimeter", "centimeters", "centimetre", "centimetres", "cm")
_u("length", 0.001, "millimeter", "millimeters", "mm")
_u("length", 1609.344, "mile", "miles", "mi")
_u("length", 0.3048, "foot", "feet", "ft")
_u("length", 0.0254, "inch", "inches", "in")
_u("length", 0.9144, "yard", "yards", "yd")
_u("mass", 1, "kilogram", "kilograms", "kilo", "kilos", "kg")
_u("mass", 0.001, "gram", "grams", "g")
_u("mass", 0.45359237, "pound", "pounds", "lb", "lbs")
_u("mass", 0.028349523, "ounce", "ounces", "oz")
_u("mass", 6.35029318, "stone", "stones")
_u("volume", 1, "liter", "liters", "litre", "litres", "l")
_u("volume", 0.001, "milliliter", "milliliters", "ml")
_u("volume", 3.785411784, "gallon", "gallons", "gal")
_u("volume", 0.946352946, "quart", "quarts")
_u("volume", 0.473176473, "pint", "pints")
_u("volume", 0.2365882365, "cup", "cups")
_u("volume", 0.0147867648, "tablespoon", "tablespoons", "tbsp")
_u("volume", 0.00492892159, "teaspoon", "teaspoons", "tsp")
_u("volume", 0.0295735296, "fluid ounce", "fluid ounces", "fl oz")
_u("speed", 1, "meters per second", "m/s")
_u("speed", 0.44704, "miles per hour", "mph")
_u("speed", 0.2777778, "kilometers per hour", "km/h", "kph", "kmh")
_u("speed", 0.514444, "knot", "knots")
_u("data", 1, "byte", "bytes")
_u("data", 1e3, "kilobyte", "kilobytes", "kb")
_u("data", 1e6, "megabyte", "megabytes", "mb")
_u("data", 1e9, "gigabyte", "gigabytes", "gb")
_u("data", 1e12, "terabyte", "terabytes", "tb")
_u("temp", 0, "celsius", "centigrade", "°c", "degrees celsius", "c")
_u("temp", 0, "fahrenheit", "°f", "degrees fahrenheit", "f")
_u("temp", 0, "kelvin", "k ")
_NUM = r"-?\d[\d,]*(?:\.\d+)?|a|an|one|half|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty|hundred|thousand"


def _num(s: str) -> float:
    s = s.strip().lower()
    return _NUMS[s] if s in _NUMS else float(s.replace(",", ""))


def _temp(v: float, a: str, b: str) -> float:
    a, b = a[0].lower(), b[0].lower()
    c = v if a == "c" else (v - 32) * 5 / 9 if a == "f" else v - 273.15
    return c if b == "c" else c * 9 / 5 + 32 if b == "f" else c + 273.15


def _unit(name: str):
    n = re.sub(r"^(?:degrees?\s+|square\s+)", "", name.strip().lower().rstrip("."))
    return (n, _UNITS[n]) if n in _UNITS else ((n + "s", _UNITS[n + "s"]) if n + "s" in _UNITS else None)


def _convert(n: float, src: str, dst: str) -> Optional[str]:
    a, b = _unit(src), _unit(dst)
    if not a or not b or a[1][0] != b[1][0]:
        return None
    if a[1][0] == "temp":
        out = _temp(n, a[0], b[0])
    else:
        out = n * a[1][1] / b[1][1]
    pretty = f"{out:,.2f}".rstrip("0").rstrip(".") if abs(out) < 1e9 else f"{out:.3g}"
    return f"{n:g} {a[0]} is {pretty} {b[0]}."


@skill(r"^(?:please\s+)?(?:(?:what(?:'s| is)|how much is|convert)\s+)?(?P<n>" + _NUM + r")\s*(?P<src>[a-z°/ ]+?)\s+(?:to|in|into|equals?)\s+(?P<dst>[a-z°/ ]+)$"
       r"|^(?:please\s+)?how many\s+(?P<dst2>[a-z°/ ]+?)\s+(?:are\s+|is\s+)?(?:in|per)\s+(?:(?P<n2>" + _NUM + r")\s+)?(?P<src2>[a-z°/ ]+)$", first=True)
def convert_units(m, ctx):
    g = m.groupdict()
    src, dst = (g["src"] or g["src2"]).strip(), (g["dst"] or g["dst2"]).strip()
    n = _num(g["n"] or g["n2"] or "1")
    r = _convert(n, src, dst)
    if r:
        note(f"Unit conversion: {n} {src} → {dst}")
    return r                                                    # None = not units; let other skills try


_CUR = {"usd": "USD", "dollar": "USD", "dollars": "USD", "us dollar": "USD", "us dollars": "USD", "$": "USD", "eur": "EUR", "euro": "EUR", "euros": "EUR",
        "€": "EUR", "gbp": "GBP", "british pound": "GBP", "british pounds": "GBP", "sterling": "GBP", "£": "GBP", "jpy": "JPY", "yen": "JPY", "chf": "CHF",
        "franc": "CHF", "francs": "CHF", "swiss franc": "CHF", "swiss francs": "CHF", "cad": "CAD", "canadian dollar": "CAD", "canadian dollars": "CAD",
        "aud": "AUD", "australian dollar": "AUD", "australian dollars": "AUD", "inr": "INR", "rupee": "INR", "rupees": "INR", "cny": "CNY", "yuan": "CNY",
        "rmb": "CNY", "sek": "SEK", "nok": "NOK", "dkk": "DKK", "pln": "PLN", "czk": "CZK", "krw": "KRW", "won": "KRW", "mxn": "MXN", "peso": "MXN", "pesos": "MXN",
        "brl": "BRL", "real": "BRL", "reais": "BRL", "try": "TRY", "lira": "TRY", "nzd": "NZD", "sgd": "SGD", "hkd": "HKD", "zar": "ZAR", "rand": "ZAR"}


@skill(r"^(?:please\s+)?(?:(?:what(?:'s| is)|how much is|convert)\s+)?(?P<n>[\d,]+(?:\.\d+)?)\s*(?P<src>[a-z$€£ ]+?)\s+(?:to|in|into)\s+(?P<dst>[a-z$€£ ]+)$", first=True)
def convert_currency(m, ctx):
    src, dst = _CUR.get(m.group("src").strip().lower()), _CUR.get(m.group("dst").strip().lower())
    if not src or not dst:
        return None
    n = float(m.group("n").replace(",", ""))
    T = Tools(ctx)
    t = T.begin(f"Look up {src} → {dst}")
    try:
        d = _get_json(f"https://api.frankfurter.app/latest?amount={n}&from={src}&to={dst}")
        out = d["rates"][dst]
    except Exception:
        T.end(t, False, "couldn't reach the exchange-rate service")
        return "I couldn't get exchange rates right now."
    T.end(t, True, f"{n:g} {src} = {out:,.2f} {dst} (European Central Bank rates, {d.get('date', '')})")
    return f"{n:g} {src} is {out:,.2f} {dst}."


@skill(r"(?:what(?:'s| is)\s+)?(?P<p>\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+\$?(?P<n>[\d,]+(?:\.\d+)?)", first=True)
def percent_of(m, ctx):
    p, n = float(m.group("p")), float(m.group("n").replace(",", ""))
    return f"{p:g} percent of {n:,.2f}".rstrip("0").rstrip(".") + f" is {p * n / 100:,.2f}".rstrip("0").rstrip(".") + "."


@skill(r"\b(?:tip|gratuity)\b.*?\$?(?P<n>\d[\d,]*(?:\.\d+)?)(?:.*?\bat\s+(?P<p>\d+(?:\.\d+)?)\s*(?:%|percent))?", first=True)
def tip(m, ctx):
    n = float(m.group("n").replace(",", ""))
    p = float(m.group("p") or 18)
    t = n * p / 100
    return f"A {p:g} percent tip on {n:,.2f} is {t:,.2f}, so the total is {n + t:,.2f}."


# ================= dice, coins, spelling, definitions =================
@skill(r"\b(?:flip|toss)\s+a\s+coin\b|\bheads or tails\b", first=True)
def coin(m, ctx):
    return random.choice(["Heads.", "Tails."])


@skill(r"\broll\s+(?:an?\s+)?(?:(?P<k>\d+)\s*)?(?:die|dice|d(?P<s>\d+))\b|\broll\s+a\s+d(?P<s2>\d+)\b", first=True)
def dice(m, ctx):
    sides = int(m.group("s") or m.group("s2") or 6)
    k = int(m.group("k") or 1)
    rolls = [random.randint(1, sides) for _ in range(min(k, 20))]
    return f"You rolled {rolls[0]}." if len(rolls) == 1 else f"You rolled {', '.join(map(str, rolls))}, for a total of {sum(rolls)}."


@skill(r"\b(?:pick|choose|give me)\s+a\s+(?:random\s+)?number\s+(?:between|from)\s+(?P<a>\d+)\s+(?:and|to)\s+(?P<b>\d+)\b|\brandom number\b(?:\s+between\s+(?P<a2>\d+)\s+and\s+(?P<b2>\d+))?", first=True)
def random_number(m, ctx):
    a, b = int(m.group("a") or m.group("a2") or 1), int(m.group("b") or m.group("b2") or 100)
    lo, hi = min(a, b), max(a, b)
    return f"{random.randint(lo, hi)}."


@skill(r"^(?:how (?:do you|to) )?spell\s+(?:the word\s+)?(?P<w>[a-z'-]{2,30})$", first=True)
def spell(m, ctx):
    w = m.group("w")
    return f"{w} is spelled " + ", ".join(w.upper()) + "."


@skill(r"^(?:define|definition of|what(?:'s| is) the definition of|what(?:'s| is) the meaning of)\s+(?P<w>[a-z'-]{2,30})$|^what does\s+(?P<w2>[a-z'-]{2,30})\s+mean$", first=True)
def define(m, ctx):
    w = (m.group("w") or m.group("w2")).lower()
    T = Tools(ctx)
    t = T.begin(f"Look up “{w}”")
    import html
    try:                                                        # Wiktionary's public REST API (no key)
        d = _get_json("https://en.wiktionary.org/api/rest_v1/page/definition/" + urllib.parse.quote(w))
        entry = d["en"][0]
        df = entry["definitions"][0]
        clean = lambda h: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", h))).strip()
        text, pos = clean(df["definition"]), entry["partOfSpeech"].lower()
        ex = clean(df["examples"][0]) if df.get("examples") else ""
    except Exception:
        T.end(t, False, "not found")
        return f"I couldn't find a definition for {w}."
    T.end(t, True, f"{pos}: {text[:80]}")
    return f"{w}, {pos}: {text.rstrip('.')}." + (f" For example: {ex}" if ex else "")


# ================= world clock, alarms, translation =================
_TZ = {"tokyo": "Asia/Tokyo", "new york": "America/New_York", "nyc": "America/New_York", "los angeles": "America/Los_Angeles", "la": "America/Los_Angeles",
       "san francisco": "America/Los_Angeles", "seattle": "America/Los_Angeles", "chicago": "America/Chicago", "denver": "America/Denver", "phoenix": "America/Phoenix",
       "miami": "America/New_York", "boston": "America/New_York", "washington": "America/New_York", "toronto": "America/Toronto", "vancouver": "America/Vancouver",
       "mexico city": "America/Mexico_City", "sao paulo": "America/Sao_Paulo", "são paulo": "America/Sao_Paulo", "buenos aires": "America/Argentina/Buenos_Aires",
       "honolulu": "Pacific/Honolulu", "anchorage": "America/Anchorage", "london": "Europe/London", "dublin": "Europe/Dublin", "lisbon": "Europe/Lisbon",
       "paris": "Europe/Paris", "berlin": "Europe/Berlin", "vienna": "Europe/Vienna", "zurich": "Europe/Zurich", "rome": "Europe/Rome", "madrid": "Europe/Madrid",
       "amsterdam": "Europe/Amsterdam", "brussels": "Europe/Brussels", "stockholm": "Europe/Stockholm", "oslo": "Europe/Oslo", "copenhagen": "Europe/Copenhagen",
       "helsinki": "Europe/Helsinki", "warsaw": "Europe/Warsaw", "prague": "Europe/Prague", "budapest": "Europe/Budapest", "athens": "Europe/Athens",
       "istanbul": "Europe/Istanbul", "moscow": "Europe/Moscow", "kyiv": "Europe/Kyiv", "cairo": "Africa/Cairo", "lagos": "Africa/Lagos", "nairobi": "Africa/Nairobi",
       "johannesburg": "Africa/Johannesburg", "cape town": "Africa/Johannesburg", "dubai": "Asia/Dubai", "tel aviv": "Asia/Jerusalem", "jerusalem": "Asia/Jerusalem",
       "mumbai": "Asia/Kolkata", "delhi": "Asia/Kolkata", "new delhi": "Asia/Kolkata", "bangkok": "Asia/Bangkok", "jakarta": "Asia/Jakarta", "singapore": "Asia/Singapore",
       "hong kong": "Asia/Hong_Kong", "beijing": "Asia/Shanghai", "shanghai": "Asia/Shanghai", "seoul": "Asia/Seoul", "manila": "Asia/Manila",
       "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne", "perth": "Australia/Perth", "auckland": "Pacific/Auckland", "utc": "UTC", "gmt": "UTC"}


@skill(r"\b(?:what(?:'s| is)\s+the\s+time|what time is it|current time|time)\s+(?:right now\s+)?in\s+(?P<c>[a-zà-ÿ .'-]+)$", first=True)
def world_clock(m, ctx):
    city = m.group("c").strip().lower().rstrip("?.")
    tz = _TZ.get(city) or _TZ.get(city.replace("the ", ""))
    if not tz:
        return f"I don't know the time zone for {city}." if len(city.split()) <= 3 else None
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(ZoneInfo(tz))
    here = dt.datetime.now().astimezone()
    day = "" if now.date() == here.date() else (" tomorrow" if now.date() > here.date() else " yesterday")
    return f"It's {now:%-I:%M %p}{day} in {city.title()}."


@skill(r"^(?:please\s+)?(?:set|create|add)\s+(?:an?\s+)?alarm\s+(?:for|at)\s+(?P<when>.+)$|^(?:please\s+)?wake me(?:\s+up)?\s+(?:at|for)\s+(?P<when2>.+)$", first=True, raw=True)
def set_alarm(m, ctx):
    when_text = m.group("when") or m.group("when2")
    _, when = parse_when("alarm " + when_text if re.match(r"\d", when_text) else when_text)
    if not when:
        return "What time should I set it for?"
    secs = (when - dt.datetime.now()).total_seconds()
    if secs <= 0:
        return "That time has already passed."
    T = Tools(ctx)
    t = T.begin(f"Set an alarm for {when:%a %-I:%M %p}")
    timers.add_timer(ctx, secs, "alarm")
    T.end(t, True, "rings while OpenVA is running")
    backup = ""
    try:                                                       # a Reminder too, so something still happens if OpenVA isn't running
        _notes_osa(_ADD_REMINDER, "⏰ Alarm", str(when.year), str(when.month), str(when.day), str(when.hour), str(when.minute))
        backup = " I also added a reminder as a backup."
    except Exception:
        pass
    return f"Alarm set for {when:%-I:%M %p}" + ("" if when.date() == dt.date.today() else f" on {when:%A}") + "." + backup


@skill(r"\b(?:cancel|delete|turn off|remove|clear)\s+(?:the\s+|my\s+)?alarms?\b", first=True)
def cancel_alarm(m, ctx):
    reg = getattr(ctx, "timers", {})
    ids = [k for k, v in reg.items() if v["label"] == "alarm"]
    if not ids:
        return "You have no alarms set."
    for k in ids:
        timers.cancel_id(ctx, k)
    return "Alarm cancelled."


@skill(r"^(?:please\s+)?translate\s+(?P<t>.+?)\s+(?:in|to|into)\s+(?P<lang>[a-z]+)$|^how do you say\s+(?P<t2>.+?)\s+in\s+(?P<lang2>[a-z]+)$", first=True, raw=True)
def translate(m, ctx):
    text, lang = (m.group("t") or m.group("t2")).strip().strip("\"'"), (m.group("lang") or m.group("lang2")).strip().title()
    if not ctx.llm or not ctx.llm.available:
        return "I need an AI model to translate. Turn one on in Settings."
    note(f"Translating to {lang} with {ctx.llm.describe()}")
    out = ctx.llm.once(f"Translate the user's text into {lang}. Reply with only the translation, no quotes or notes.", text, 120)
    return out.strip().strip("\"'") if out else "I couldn't translate that."
