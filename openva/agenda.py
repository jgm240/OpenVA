"""Calendar, Mail and a daily briefing (Calendar.app and Mail.app through AppleScript; macOS asks permission once)."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
from typing import List, Optional

from . import skills
from .notes import parse_when
from .shell import Tools
from .skills import note, skill


def _osa(script: str, *args: str, timeout: int = 40) -> str:
    r = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


_EVENTS = '''
on run argv
  set startOffset to (item 1 of argv as integer)
  set d1 to (current date)
  set time of d1 to 0
  set d1 to d1 + (startOffset * 86400)
  set d2 to d1 + 86400
  set out to ""
  tell application "Calendar"
    repeat with c in calendars
      try
        repeat with e in (every event of c whose start date is greater than or equal to d1 and start date is less than d2)
          set out to out & (((start date of e) - d1) as integer) & tab & (allday event of e) & tab & (summary of e) & linefeed
        end repeat
      end try
    end repeat
  end tell
  return out
end run'''


def events(day_offset: int) -> List[tuple]:
    """[(minutes since midnight | None for all-day, title)] sorted by time."""
    raw = _osa(_EVENTS, str(day_offset))
    out = []
    for line in raw.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            secs, allday, title = parts
            out.append((None if allday == "true" else int(float(secs)) // 60, title))
    return sorted(out, key=lambda e: (e[0] is not None, e[0] or 0))


def _clock(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{(h % 12) or 12}{':%02d' % m if m else ''} {'AM' if h < 24 and h % 24 < 12 else 'PM'}"


def describe_day(day_offset: int) -> str:
    evs = events(day_offset)
    when = "today" if day_offset == 0 else "tomorrow"
    if not evs:
        return f"Nothing on your calendar {when}."
    parts = [f"{t}" + ("" if mins is None else f" at {_clock(mins)}") for mins, t in evs[:5]]
    more = f", and {len(evs) - 5} more" if len(evs) > 5 else ""
    return f"You have {len(evs)} thing{'s' if len(evs) != 1 else ''} {when}: " + "; ".join(parts) + more + "."


@skill(r"\bwhat(?:'?s| is)\s+(?:on\s+)?(?:my\s+)?(?:calendar|schedule|agenda)(?:\s+(?P<d1>today|tomorrow))?|\bwhat do i have\s+(?P<d2>today|tomorrow)\b|\b(?:my\s+)?(?:schedule|agenda|calendar)\s+(?:for\s+)?(?P<d3>today|tomorrow)\b|\bnext (?:event|meeting|appointment)\b", first=True, examples=["what's on my calendar", "what's on my calendar today", "what's on my calendar tomorrow", 'my schedule today', 'my schedule tomorrow', 'what do I have today', 'what do I have tomorrow', 'next meeting'])
def agenda(m, ctx):
    day = (m.groupdict().get("d1") or m.groupdict().get("d2") or m.groupdict().get("d3") or "today").lower()
    T = Tools(ctx)
    t = T.begin(f"Read Calendar ({day})")
    try:
        text = describe_day(1 if day == "tomorrow" else 0)
    except Exception:
        T.end(t, False, "couldn't read it")
        return "I couldn't read your calendar. Allow OpenVA to control Calendar in System Settings."
    T.end(t, True, text.split(":")[0] if ":" in text else text)
    if "next" in m.string.lower():
        evs = [e for e in events(0) if e[0] is not None]
        now = dt.datetime.now()
        nxt = [e for e in evs if e[0] > now.hour * 60 + now.minute]
        return f"Your next event today is {nxt[0][1]} at {_clock(nxt[0][0])}." if nxt else "No more events today."
    return text


_ADD = '''
on run argv
  set theTitle to item 1 of argv
  set d to (current date)
  set year of d to (item 2 of argv as integer)
  set month of d to 1
  set day of d to (item 4 of argv as integer)
  set month of d to (item 3 of argv as integer)
  set hours of d to (item 5 of argv as integer)
  set minutes of d to (item 6 of argv as integer)
  set seconds of d to 0
  tell application "Calendar"
    set cal to missing value
    repeat with c in calendars
      try
        if (writable of c) is true and (name of c) is not "Birthdays" and (name of c) is not "Siri Suggestions" then
          set cal to c
          exit repeat
        end if
      end try
    end repeat
    if cal is missing value then error "no writable calendar"
    make new event at end of events of cal with properties {summary:theTitle, start date:d, end date:d + ((item 7 of argv as integer) * 60)}
    return name of cal
  end tell
end run'''


@skill(r"^(?:please\s+)?(?:add|create|schedule|put|book)\s+(?:an?\s+)?(?:(?:event|meeting|appointment)\s+)?(?P<t>.+?)\s+(?:to|on|in)\s+(?:my\s+)?calendar(?P<rest>.*)$|^(?:please\s+)?(?:schedule|book)\s+(?P<t2>.+)$", first=True, raw=True)
def add_event(m, ctx):
    text = (m.group("t") or "") + " " + (m.group("rest") or "") if m.group("t") else m.group("t2")
    title, when = parse_when(text)
    title = re.sub(r"^(?:called|named|an?\s+)\s*", "", title.strip(" ,"), flags=re.I)
    if not title:
        return "What should the event be called?"
    if not when:
        return "When should it be? Say something like: tomorrow at 3pm."
    T = Tools(ctx)
    t = T.begin(f"Add “{title}” to Calendar")
    try:
        cal = _osa(_ADD, title[0].upper() + title[1:], str(when.year), str(when.month), str(when.day), str(when.hour), str(when.minute), "60")
    except Exception as e:
        T.end(t, False, "couldn't add it")
        return "I couldn't add that. Allow OpenVA to control Calendar in System Settings."
    T.end(t, True, f"{when:%a %b %-d, %-I:%M %p} · calendar “{cal}” · 1 hour")
    return f"Added {title} on {when:%A} at {_clock(when.hour * 60 + when.minute)}."


_MAIL = '''
tell application "Mail"
  set n to unread count of inbox
  set out to (n as text) & linefeed
  set msgs to (messages of inbox whose read status is false)
  repeat with i from 1 to (count of msgs)
    if i > 3 then exit repeat
    set mm to item i of msgs
    set out to out & (sender of mm) & tab & (subject of mm) & linefeed
  end repeat
  return out
end tell'''


def mail_summary() -> str:
    raw = _osa(_MAIL, timeout=30).splitlines()
    n = int(raw[0]) if raw and raw[0].isdigit() else 0
    if n == 0:
        return "No unread mail."
    senders = []
    for line in raw[1:]:
        who, _, subject = line.partition("\t")
        senders.append(re.sub(r"\s*<.*?>", "", who).strip() + (f" about {subject.strip()}" if subject.strip() else ""))
    return f"You have {n} unread email{'s' if n != 1 else ''}" + (f", the latest from {'; '.join(senders)}." if senders else ".")


@skill(r"\b(?:any|do i have)\s+(?:new\s+|unread\s+)?(?:mail|e-?mails?)\b|\bcheck\s+(?:my\s+)?(?:mail|e-?mail)\b|\bunread\s+(?:mail|e-?mails?)\b|\bhow many\s+(?:unread\s+)?(?:mail|e-?mails)\b", first=True, examples=['any new mail', 'check my mail', 'unread emails', 'how many unread emails'])
def mail(m, ctx):
    T = Tools(ctx)
    t = T.begin("Check Mail inbox")
    try:
        text = mail_summary()
    except Exception:
        T.end(t, False, "couldn't read it")
        return "I couldn't read your mail. Allow OpenVA to control Mail in System Settings."
    T.end(t, True, text.split(",")[0].rstrip("."))
    return text


# ---------- daily briefing ----------
@skill(r"\b(?:daily|morning|my)\s+briefing\b|^brief me$|^good morning$|\bwhat(?:'s| is) my day (?:look like|like)\b|\bbrief me\b", first=True)
def briefing(m, ctx):
    T = Tools(ctx)
    hour = dt.datetime.now().hour
    parts = [("Good morning." if hour < 12 else "Good afternoon." if hour < 18 else "Good evening.")]

    t = T.begin("Weather")
    w = skills.fetch_weather("")
    T.end(t, bool(w), (w or "unavailable")[:90])
    if w:
        parts.append(w)

    t = T.begin("Calendar today")
    try:
        c = describe_day(0)
        T.end(t, True, c.split(":")[0].rstrip("."))
        parts.append(c)
    except Exception:
        T.end(t, False, "unavailable")

    try:                                                           # the watch app's data, when it has any
        from . import watch
        snap = watch.widget()
    except Exception:
        snap = None
    t = T.begin("Watch")
    if snap and snap.get("sleepMinutes"):
        sl = snap["sleepMinutes"]
        line = f"You slept {sl // 60} hours {sl % 60} minutes" + (f", and your readiness is {snap['readinessScore']}" if snap.get("readinessScore") is not None else "") + "."
        parts.append(line)
        T.end(t, True, line)
    elif snap and snap.get("steps") is not None:
        T.end(t, True, f"{snap['steps']:,} steps so far · battery {snap.get('batteryPercent', '?')}%")
    else:
        T.end(t, False, "no recent data")

    t = T.begin("Mail")
    try:
        mm = mail_summary()
        T.end(t, True, mm.split(",")[0].rstrip("."))
        parts.append(mm.split(", the latest")[0].rstrip(".") + ".")
    except Exception:
        T.end(t, False, "unavailable")
    return " ".join(parts)
