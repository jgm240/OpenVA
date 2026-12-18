"""Voice commands for Instinct Companion (the Garmin Instinct Mac app in ~/OpenGITS).

Actions go through its `instinct://` URL scheme (`open -g`, so it doesn't steal focus and the
app is launched in the background if needed). Questions are answered from the status.json file
the app keeps up to date in ~/Library/Application Support/InstinctCompanion/.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import time
import urllib.parse

from .skills import note, skill

STATUS = os.path.expanduser("~/Library/Application Support/InstinctCompanion/status.json")
WIDGET = os.path.expanduser("~/Library/Application Support/InstinctCompanion/widget.json")
W = r"(?:my\s+|the\s+)?(?:garmin\s+|instinct\s+)?(?:watch|instinct)"


def _instinct(path: str, **query) -> bool:
    url = "instinct://" + path
    if query:
        url += "?" + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
    note(f"Opening {url} in Instinct Companion")
    return subprocess.run(["open", "-g", url], capture_output=True).returncode == 0


NOT_FOUND = "I couldn't reach Instinct Companion. Is the app installed?"


def _status():
    """(data, error). Error is a sentence to speak if the data can't be trusted."""
    try:
        with open(STATUS) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None, "I can't see Instinct Companion's data. Open the app first."
    try:
        age = (dt.datetime.now(dt.timezone.utc)
               - dt.datetime.fromisoformat(d["updated"].replace("Z", "+00:00"))).total_seconds()
    except (KeyError, ValueError):
        age = 0
    if age > 600:
        return None, "Instinct Companion isn't running right now."
    if not d.get("connected"):
        return None, "Your watch isn't connected."
    return d, ""


# ---------- actions ----------
@skill(rf"\b(?:ring|buzz|find|locate|beep)\b.*{W}\b|\bwhere(?:'?s| is)\s+{W}\b|\b{W}\b.*\b(?:ring|buzz|beep)\b", first=True)
def ring(m, ctx):
    return "Ringing your watch." if _instinct("find-watch") else NOT_FOUND


@skill(rf"\b(?:stop|silence|quiet|cancel|end)\b.*(?:{W}|ringing|buzzing)\b|\bi\s+(?:found|have)\s+{W}\b", first=True)
def stop_ring(m, ctx):
    return "Okay, stopped." if _instinct("stop-find-watch") else NOT_FOUND


@skill(rf"\b(?:sync|set|update|fix)\b.*{W}.*\b(?:time|clock)\b|\b(?:sync|set|update)\b.*\b(?:time|clock)\b.*{W}", first=True)
def sync_time(m, ctx):
    return "Syncing your watch clock." if _instinct("sync-time") else NOT_FOUND


@skill(rf"\b(?:sync|download|update|refresh)\b.*(?:{W}|health)(?:\s+(?:data|stats))?\b(?!.*\b(?:time|clock|weather)\b)", first=True)
def sync_health(m, ctx):
    return "Syncing health data from your watch." if _instinct("sync-now") else NOT_FOUND


@skill(rf"\bweather\b.*\b(?:to|on)\b.*{W}|\b(?:send|push|update|refresh)\b.*\bweather\b.*{W}", first=True)
def weather_to_watch(m, ctx):
    return "Sending the weather to your watch." if _instinct("weather") else NOT_FOUND


@skill(r"\b(?:send|push|put)\s+(?:the\s+|my\s+)?morning\s+(?:brief(?:ing)?|summary)\s+(?:to|on)\s+(?:my\s+)?(?:watch|instinct)\b"
       r"|\bmorning\s+(?:brief(?:ing)?|summary)\s+(?:to|on)\s+(?:my\s+)?(?:watch|instinct)\b", first=True)
def send_brief_to_watch(m, ctx):
    return "Sent your morning brief to your watch." if _instinct("morning-brief") else NOT_FOUND


@skill(rf"^(?:please\s+)?(?:send|show|text|notify|push)\s+(?:a\s+)?(?:(?:message|notification)\s+)?(?:to\s+)?{W}\s*(?:saying|that says|:|,)?\s*(?P<t>.+)$"
       rf"|^(?:please\s+)?(?:send|show|text|push)\s+(?:a\s+)?(?:(?:message|notification)\s+)?(?P<t2>.+?)\s+to\s+{W}$"
       rf"|^(?:please\s+)?tell\s+{W}\s+(?P<t3>.+)$", first=True, raw=True)
def message(m, ctx):
    text = (m.group("t") or m.group("t2") or m.group("t3") or "").strip()
    if not text:
        return "What should the message say?"
    text = text[0].upper() + text[1:]
    ok = _instinct("notify", title="OpenVA", body=text)
    return f"Sent “{text}” to your watch." if ok else NOT_FOUND


# ---------- questions ----------
def _need(key, phrase):
    d, err = _status()
    if err:
        return None, err
    if d.get(key) is None:
        return None, f"I don't have {phrase} yet."
    return d, ""


@skill(rf"\b{W}\b.*\b(?:batt(?:ery|ry)?|charge[ds]?|juice)\b|\b(?:batt(?:ery|ry)?|charge[ds]?)\b.*{W}\b|\bhow(?:'?s| is)\s+{W}\s+batt|\bhow charged is\s+{W}\b", first=True, examples=["what's my watch battery", 'watch battery level', 'how charged is my watch'])
def watch_battery(m, ctx):
    d, err = _need("batteryPercent", "your watch battery")
    return err or f"Your watch is at {d['batteryPercent']} percent."


@skill(r"\b(?:heart\s*rate|heartrate|pulse|bpm)\b|\b(?:what(?:'s| is)|check|show|tell me)\s+(?:my\s+)?hr\b|\bmy\s+hr\b", first=True, examples=["what's my heart rate", 'heart rate', 'my pulse'])
def heart_rate(m, ctx):
    d, err = _need("heartRate", "a heart rate")
    return err or f"Your heart rate is {d['heartRate']}."


@skill(r"\bhow many steps\b|\bmy steps\b|\bsteps (?:today|so far|have i)\b|\bstep count\b", first=True, examples=['how many steps have I taken', 'my step count', 'steps today'])
def steps(m, ctx):
    d, err = _need("steps", "a step count")
    if err:
        return err
    goal = d.get("stepGoal")
    tail = f", {round(100 * d['steps'] / goal)} percent of your goal." if goal else "."
    return f"You've taken {d['steps']:,} steps{tail}"


@skill(rf"\bis\s+{W}\s+(?:connected|paired|on|online)\b|\b{W}\s+(?:connection|status)\b", first=True, examples=['is my watch connected'])
def watch_connected(m, ctx):
    d, err = _status()
    return err or "Yes, your watch is connected."


def widget():
    """The watch app's snapshot (sleep, readiness, steps, ...), or None when it's missing or older than a day."""
    try:
        with open(WIDGET) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if time.time() - float(d.get("updated", 0)) > 86400:
        return None
    return d


def _hm(minutes: int) -> str:
    return f"{minutes // 60} hours {minutes % 60} minutes"


@skill(r"\bhow (?:did i|well did i) sleep\b|\bhow much sleep\b|\bmy sleep\b|\bsleep (?:last night|score|data)\b", first=True, examples=['how did I sleep', 'how much sleep did I get', 'my sleep last night'])
def sleep(m, ctx):
    d = widget()
    if not d or not d.get("sleepMinutes"):
        last = _last_sleep()
        since = f" The newest sleep I have is from {last:%B %-d}." if last else ""
        if last and (dt.datetime.now() - last).total_seconds() < 36 * 3600:
            return (f"I only have the start of your sleep, at {last:%-I:%M %p} on {last:%A}. The rest of the night hasn't come through from the watch, "
                    "so I can't give you a total yet. Try: sync my watch.")
        return "Your watch hasn't recorded last night's sleep." + since + " Wear it to bed, then sync: sync my watch."
    s = d["sleepMinutes"]
    deep, rem = d.get("deepMinutes"), d.get("remMinutes")
    extra = f" About {_hm(deep)} was deep sleep and {_hm(rem)} was REM." if deep and rem else ""
    return f"You slept {_hm(s)}." + extra


def _last_sleep():
    """Date of the newest sleep sample in the watch's health data, or None."""
    try:
        with open(HEALTH) as f:
            rows = json.load(f).get("sleep", [])
        return dt.datetime.fromtimestamp(max(r["date"] for r in rows) + _APPLE_EPOCH) if rows else None
    except (OSError, ValueError):
        return None


@skill(r"\b(?:my\s+)?(?:readiness|recovery)\b|\bhow (?:recovered|rested) am i\b", first=True, examples=["what's my readiness", 'how recovered am I', 'my recovery score'])
def readiness(m, ctx):
    d = widget()
    if not d or d.get("readinessScore") is None:
        return "I don't have a readiness score yet. It needs a night of sleep data from your watch."
    return f"Your readiness is {d['readinessScore']} out of 100" + (f", which is {d['readinessLabel'].lower()}." if d.get("readinessLabel") else ".")


@skill(r"\bresting heart rate\b", first=True, examples=['my resting heart rate'])
def resting_hr(m, ctx):
    d = widget()
    if not d or d.get("restingHeartRate") is None:
        return "I don't have a resting heart rate yet."
    return f"Your resting heart rate is {d['restingHeartRate']}."


# ---------- heart rate over a period (from the watch app's stored readings) ----------
HEALTH = os.path.expanduser("~/Library/Application Support/InstinctCompanion/health.json")
_APPLE_EPOCH = 978307200                      # the file stores seconds since 2001-01-01


def hr_samples():
    """[(unix_time, bpm)] oldest first, or []."""
    try:
        with open(HEALTH) as f:
            raw = json.load(f).get("heartRate", [])
    except (OSError, ValueError):
        return []
    return sorted((float(r["date"]) + _APPLE_EPOCH, int(r["bpm"])) for r in raw if r.get("bpm"))


def _period(text: str, now: float):
    """(start, end, spoken label) for words like today, yesterday, this morning, last hour, last night."""
    t = text.lower()
    n = dt.datetime.fromtimestamp(now)
    midnight = n.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    if "last hour" in t or "past hour" in t:
        return now - 3600, now, "in the last hour"
    if "yesterday" in t:
        return midnight - 86400, midnight, "yesterday"
    if "last night" in t or "overnight" in t:
        return midnight - 2 * 3600, midnight + 7 * 3600, "overnight"
    if "morning" in t:
        return midnight + 5 * 3600, midnight + 12 * 3600, "this morning"
    if "afternoon" in t:
        return midnight + 12 * 3600, midnight + 18 * 3600, "this afternoon"
    return midnight, now, "today"


@skill(r"\b(?:heart\s*rate|heartrate|pulse|hr|bpm)\b.*\b(?:throughout|all day|over the day|during the day|today|yesterday|this morning|this afternoon|last hour|past hour|last night|overnight|"
       r"average|avg|highest|lowest|trend|history|the day|so far)\b|\b(?:average|highest|lowest|peak|max(?:imum)?|min(?:imum)?)\s+(?:heart\s*rate|pulse|hr|bpm)\b|\bhow was my (?:heart\s*rate|hr|pulse)\b|\bmy (?:heart\s*rate|hr|pulse)\b.*\b(?:been|was)\b", first=True,
       examples=["how was my heart rate today", "heart rate throughout the day", "average heart rate today", "highest heart rate today", "my heart rate this morning"])
def heart_rate_day(m, ctx):
    samples = hr_samples()
    if not samples:
        return "I don't have heart rate history from your watch yet. Sync it first: sync my watch."
    now = time.time()
    start, end, label = _period(m.string, now)
    part = [(t, b) for t, b in samples if start <= t <= end]
    if len(part) < 5:
        return f"I only have {len(part)} heart rate readings {label}."
    bpms = [b for _, b in part]
    lo_t, lo = min(part, key=lambda x: x[1])
    hi_t, hi = max(part, key=lambda x: x[1])
    avg = round(sum(bpms) / len(bpms))
    clock = lambda ts: dt.datetime.fromtimestamp(ts).strftime("%-I:%M %p")
    last_t, last = samples[-1]
    age = (now - last_t) / 60
    latest = f" Your latest reading is {last}" + (f", from {int(age)} minutes ago." if age > 10 else ".") if label in ("today", "in the last hour", "this morning", "this afternoon") else ""
    # hour by hour, for the chat (a code block is shown but not read aloud)
    hours = {}
    for t, b in part:
        hours.setdefault(dt.datetime.fromtimestamp(t).hour, []).append(b)
    scale_lo, scale_hi = min(bpms), max(bpms)
    rows = []
    for h in sorted(hours):
        v = hours[h]
        a = round(sum(v) / len(v))
        bar = "█" * max(1, round(18 * (a - scale_lo) / max(1, scale_hi - scale_lo)))
        rows.append(f"{h:02d}:00  avg {a:3d}  ({min(v)}-{max(v)})  {bar}")
    note(f"{len(part):,} heart rate readings {label}")
    return (f"{label.capitalize() if label != 'in the last hour' else 'In the last hour'}, your heart rate averaged {avg}, from a low of {lo} at {clock(lo_t)} "
            f"to a high of {hi} at {clock(hi_t)}.{latest}\n```\nHeart rate by hour (average, range)\n" + "\n".join(rows) + "\n```")


@skill(r"\b(?:how(?:'s| is)|is|did)\b.*\bsync(?:ing)?\b(?!.*\b(?:time|clock)\b)|\blast sync\b|\bwhen did .*sync", first=True,
       examples=["how is the sync going", "when was the last sync", "did my watch sync"])
def sync_status(m, ctx):
    try:
        with open(STATUS) as f:
            iso = json.load(f).get("lastHealthSync")
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    except (OSError, ValueError, AttributeError):
        return "I can't tell when your watch last synced. Say: sync my watch."
    mins = int((dt.datetime.now(t.tzinfo) - t).total_seconds() / 60)
    ago = "just now" if mins < 1 else f"{mins} minutes ago" if mins < 90 else f"{mins // 60} hours ago"
    return f"Your watch last synced health data {ago}, at {t:%-I:%M %p}."
