"""Reminders and Notes, backed by the macOS Reminders and Notes apps."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
from typing import Optional, Tuple

from .skills import note, skill

_TIME = r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?"


def _osa(script: str, *args: str) -> str:
    """Run AppleScript; args are passed via `on run argv`, so text is never spliced in."""
    r = subprocess.run(["osascript", "-e", script, *args],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def parse_when(text: str, now: Optional[dt.datetime] = None) -> Tuple[str, Optional[dt.datetime]]:
    """Split '... tomorrow at 5pm' into ('...', datetime). Returns (text, None) if no time."""
    now = now or dt.datetime.now()
    text = text.strip()

    m = re.search(r"\s*\bin (\d+|an?|one|half an) (second|minute|min|hour|day)s?\b", text, re.I)
    if m:
        n = m.group(1).lower()
        n = 0.5 if n == "half an" else 1 if n in ("a", "an", "one") else int(n)
        unit = {"second": 1, "minute": 60, "min": 60, "hour": 3600, "day": 86400}[m.group(2).lower()]
        return (text[:m.start()] + text[m.end():]).strip(), now + dt.timedelta(seconds=n * unit)

    day = None
    m = re.search(r"\s*\b(tomorrow|today|tonight)\b", text, re.I)
    if m:
        word = m.group(1).lower()
        day = now.date() + dt.timedelta(days=1 if word == "tomorrow" else 0)
        text = text[:m.start()] + text[m.end():]
    hour = minute = None
    m = re.search(r"\s*\b(?:at\s+)?" + _TIME, text, re.I)
    if m:
        hour, minute = int(m.group(1)) % 12, int(m.group(2) or 0)
        hour += 12 if m.group(3).lower() == "p" else 0
        text = text[:m.start()] + text[m.end():]
    else:
        m = re.search(r"\s*\bat (noon|midnight)\b", text, re.I)
        if m:
            hour, minute = (12 if m.group(1).lower() == "noon" else 0), 0
            text = text[:m.start()] + text[m.end():]
    if hour is None and day is None:
        return text.strip(), None
    if hour is None:
        hour, minute = 9, 0
    when = dt.datetime.combine(day or now.date(), dt.time(hour, minute))
    if day is None and when <= now:        # "at 5pm" said after 5pm means tomorrow
        when += dt.timedelta(days=1)
    return text.strip(" ,"), when


_ADD_REMINDER = '''
on run argv
  set theTitle to item 1 of argv
  tell application "Reminders"
    if (count of argv) > 1 then
      set d to current date
      set year of d to (item 2 of argv as integer)
      set month of d to 1
      set day of d to (item 4 of argv as integer)
      set month of d to (item 3 of argv as integer)
      set hours of d to (item 5 of argv as integer)
      set minutes of d to (item 6 of argv as integer)
      set seconds of d to 0
      make new reminder with properties {name:theTitle, remind me date:d}
    else
      make new reminder with properties {name:theTitle}
    end if
  end tell
end run'''


def _spoken(when: dt.datetime, now: Optional[dt.datetime] = None) -> str:
    now = now or dt.datetime.now()
    t = when.strftime("%-I:%M %p").replace(":00", "")
    delta = (when.date() - now.date()).days
    day = "today" if delta == 0 else "tomorrow" if delta == 1 else when.strftime("%A, %B %-d")
    return f"{day} at {t}"


@skill(r"^(?:please\s+)?remind me\s+(?:to\s+|about\s+)?(?P<t>.+)", first=True, raw=True)
def add_reminder(m, ctx):
    title, when = parse_when(m.group("t"))
    note(f"Parsed reminder: “{title}”" + (f" due {when:%a %b %-d, %-I:%M %p}" if when else " with no time"))
    if not title:
        return "What should I remind you about?"
    title = title[0].upper() + title[1:]
    args = [title]
    if when:
        args += [str(when.year), str(when.month), str(when.day), str(when.hour), str(when.minute)]
    try:
        _osa(_ADD_REMINDER, *args)
    except Exception as e:
        return f"I couldn't add that reminder. Check that OpenVA can control Reminders. {e}"[:200]
    return f"Okay, I'll remind you to {title[0].lower() + title[1:]} {_spoken(when)}." if when \
        else f"Okay, added {title.lower()} to your reminders."


@skill(r"\b(?:what are|what's|read|show|list)\s+(?:me\s+)?(?:my\s+)?(?:upcoming\s+)?reminders\b", first=True)
def list_reminders(m, ctx):
    script = '''tell application "Reminders"
      set out to {}
      repeat with r in (reminders whose completed is false)
        set end of out to name of r
        if (count of out) >= 5 then exit repeat
      end repeat
      set AppleScript's text item delimiters to ". "
      return out as text
    end tell'''
    try:
        out = _osa(script)
    except Exception:
        return "I couldn't read your reminders."
    return ("Your reminders: " + out + ".") if out else "You have no reminders."


@skill(r"^(?:please\s+)?(?:(?:take|make|add|write|create)\s+(?:down\s+)?(?:a\s+)?note|note(?:\s+down)?)"
       r"(?:\s+(?:that|saying|to myself))?\s*[:,]?\s*(?P<t>.*)", first=True, raw=True)
def add_note(m, ctx):
    text = m.group("t").strip()
    if not text:
        return "What should the note say?"
    text = text[0].upper() + text[1:]
    script = '''on run argv
      set t to item 1 of argv
      tell application "Notes" to make new note with properties {body:t}
    end run'''
    # Notes bodies are HTML; the first line becomes the title.
    html = "<div>" + text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") + "</div>"
    try:
        _osa(script, html)
    except Exception:
        return "I couldn't save that note. Check that OpenVA can control Notes."
    return "Noted."


@skill(r"\b(?:read|show|what are|what's|list)\s+(?:me\s+)?(?:my\s+)?(?:last\s+|latest\s+|recent\s+)?notes?\b", first=True)
def read_notes(m, ctx):
    script = '''tell application "Notes"
      set out to {}
      set n to count of notes
      if n > 3 then set n to 3
      repeat with i from 1 to n
        set end of out to plaintext of note i
      end repeat
      set AppleScript's text item delimiters to ". "
      return out as text
    end tell'''
    try:
        out = _osa(script)
    except Exception:
        return "I couldn't read your notes."
    return ("Your latest notes: " + re.sub(r"\s+", " ", out)) if out else "You have no notes."
