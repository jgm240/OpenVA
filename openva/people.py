"""People: Contacts lookups, iMessage/SMS, FaceTime, phone calls and email.

Anything that reaches another person (a message, a call, an email) is shown on an approval card with the recipient and
the exact text first. Nothing is sent until you click the button or say yes. Contacts come from the Contacts app
(macOS asks once for permission). Messages and calls to numbers also need your iPhone's relay for SMS and phone calls.
"""
from __future__ import annotations

import re
import shlex
import subprocess
from typing import List, Optional

from . import shell
from .shell import Tools
from .skills import note, skill

# ---------- Contacts ----------
_CONTACTS = '''
on run argv
  set q to item 1 of argv
  set out to ""
  tell application "Contacts"
    set hits to (every person whose name contains q or nickname contains q)
    repeat with p in hits
      set ph to ""
      repeat with x in phones of p
        set ph to ph & (label of x) & "=" & (value of x) & ";"
      end repeat
      set em to ""
      repeat with x in emails of p
        set em to em & (value of x) & ";"
      end repeat
      set bd to ""
      try
        set b to birth date of p
        set bd to ((month of b as integer) as text) & "/" & ((day of b) as text)
      end try
      set out to out & (name of p) & tab & ph & tab & em & tab & bd & linefeed
    end repeat
  end tell
  return out
end run'''


def _osa(script: str, *args: str, timeout: int = 40) -> str:
    r = subprocess.run(["osascript", "-e", script, "--", *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout


_cache: dict = {}


def find_contacts(query: str) -> List[dict]:
    import time as _t
    key = query.strip().lower()
    hit = _cache.get(key)
    if hit and _t.time() - hit[0] < 60:
        return hit[1]
    res = _find_contacts(query)
    _cache[key] = (_t.time(), res)
    return res


def _find_contacts(query: str) -> List[dict]:
    raw = _osa(_CONTACTS, query.strip())
    out = []
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or not parts[0].strip():
            continue
        phones = []
        for item in filter(None, parts[1].split(";")):
            label, _, val = item.partition("=")
            phones.append((re.sub(r"_\$!<(.*?)>!\$_", r"\1", label).lower(), val.strip()))
        out.append({"name": parts[0].strip(), "phones": phones, "emails": [e for e in parts[2].split(";") if e],
                    "birthday": parts[3].strip() if len(parts) > 3 else ""})
    return out


def _rank(c: dict, q: str) -> int:
    n, q = c["name"].lower(), q.lower().strip()
    if n == q:
        return 0
    if n.split()[0] == q or q in n.split():
        return 1
    return 2


def resolve(ctx, who: str, T: Tools, need: str = "phone"):
    """One contact (dict), or a spoken message explaining why not. `need`: phone | email | any."""
    who = who.strip().strip("'\"")
    if re.fullmatch(r"\+?[\d ()-]{6,}", who):
        return {"name": who, "phones": [("mobile", re.sub(r"[^\d+]", "", who))], "emails": [], "birthday": ""}
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", who, re.I):
        return {"name": who, "phones": [], "emails": [who], "birthday": ""}
    t = T.begin(f"Find {who} in Contacts")
    try:
        hits = find_contacts(who)
    except Exception:
        T.end(t, False, "couldn't read Contacts")
        return "I couldn't read your contacts. Allow OpenVA to control Contacts in System Settings."
    if not hits:
        T.end(t, False, "no match")
        return f"I couldn't find {who} in your contacts."
    hits.sort(key=lambda c: _rank(c, who))
    best = [c for c in hits if _rank(c, who) == _rank(hits[0], who)]
    if len(best) > 1:
        T.end(t, False, f"{len(best)} matches")
        return f"I found {len(best)} contacts for {who}: " + ", ".join(c["name"] for c in best[:5]) + ". Which one?"
    c = best[0]
    T.end(t, True, f"{c['name']} · " + (c["phones"][0][1] if c["phones"] else c["emails"][0] if c["emails"] else "no number or email"))
    return c


def best_phone(c: dict) -> Optional[str]:
    for label, val in c["phones"]:
        if any(k in label for k in ("mobile", "iphone", "cell")):
            return val
    return c["phones"][0][1] if c["phones"] else None


def handle_for(c: dict) -> Optional[str]:
    return best_phone(c) or (c["emails"][0] if c["emails"] else None)


# ---------- iMessage / SMS ----------
_SEND = '''
on run argv
  set theHandle to item 1 of argv
  set theText to item 2 of argv
  tell application "Messages"
    try
      set svc to 1st service whose service type = iMessage
      send theText to buddy theHandle of svc
    on error
      set svc to 1st service whose service type = SMS
      send theText to buddy theHandle of svc
    end try
  end tell
end run'''


def _clean_message(msg: str) -> str:
    msg = msg.strip().strip('"“”')
    return msg[0].upper() + msg[1:] if msg else msg


@skill(r"^(?:please\s+)?(?:send\s+)?(?:an?\s+)?(?:text|message|imessage|i-message|sms)(?:\s+message)?\s+to\s+(?P<who>.+?)\s+(?:saying|that says|that|to say|says|:)\s*(?P<msg>.+)$"
       r"|^(?:please\s+)?(?:text|message|imessage|i-message)\s+(?P<who2>[A-Za-z][\w .'-]{0,40}?)\s*(?:,|:|saying|that says|that|to say|says)\s*(?P<msg2>.+)$", first=True, raw=True)
def send_message(m, ctx):
    g = m.groupdict()
    who, msg = (g["who"] or g["who2"] or "").strip(), _clean_message(g["msg"] or g["msg2"] or "")
    if not who or not msg:
        return "Who should I text, and what should it say?"
    T = Tools(ctx)
    c = resolve(ctx, who, T)
    if isinstance(c, str):
        return c
    return _confirm_text(ctx, c, msg)


def _confirm_text(ctx, c: dict, msg: str) -> str:
    handle = handle_for(c)
    if not handle:
        return f"{c['name']} has no phone number or email in your contacts."
    cmd = f"osascript -e {shlex.quote(_SEND)} -- {shlex.quote(handle)} {shlex.quote(msg)}"
    return shell.request(ctx, cmd, fixit=False, risky=False, title=f"Send message to {c['name']}", detail=msg, button="Send",
                         summary=f"I'll text {c['name']}: {msg}. Send it?", label=f"Send message to {c['name']}", kind="message", who=c["name"], say=msg,
                         done=f"Sent to {c['name']}.")


def _name_and_message(text: str):
    """"Mom I'm late" / "John Smith see you at 6" -> (contact name, message), trying a two-word name first."""
    words = text.split()
    for n in (2, 1):
        if len(words) > n:
            name, msg = " ".join(words[:n]), " ".join(words[n:])
            try:
                if find_contacts(name):
                    return name, msg
            except Exception:
                return None
    return None


@skill(r"^(?:please\s+)?(?:text|message|imessage|i-message)\s+(?P<nm>.+)$"
       r"|^(?:please\s+)?tell\s+(?!me\b|my\b|us\b|the\b|him\b|her\b|them\b)(?P<nm2>.+)$", first=True, raw=True)
def quick_message(m, ctx):
    text = (m.group("nm") or m.group("nm2")).strip()
    split = _name_and_message(text)
    if not split:
        # "text Bob hello" is clearly a text request; "tell Bob hello" might just be chat, so let it fall through
        return f"I couldn't find {text.split()[0]} in your contacts." if m.group("nm") else None
    name, msg = split
    T = Tools(ctx)
    c = resolve(ctx, name, T)
    return c if isinstance(c, str) else _confirm_text(ctx, c, _clean_message(msg))


# ---------- FaceTime and phone calls ----------
def _call(ctx, who: str, scheme: str, kind: str, noun: str):
    T = Tools(ctx)
    c = resolve(ctx, who, T)
    if isinstance(c, str):
        return c
    handle = handle_for(c)
    if not handle:
        return f"{c['name']} has no phone number or email in your contacts."
    if scheme == "tel" and not best_phone(c):
        return f"{c['name']} has no phone number."
    url = f"{scheme}://{handle}"
    return shell.request(ctx, f"open {shlex.quote(url)}", fixit=False, risky=False, title=f"{kind} {c['name']}", detail=handle, button="Call",
                         summary=f"I'll start {noun} {c['name']}. Go ahead?", label=f"{kind} {c['name']}",
                         kind=("facetime" if scheme.startswith("facetime") else "call"), who=c["name"],
                         done=f"Calling {c['name']}.")


@skill(r"^(?:please\s+)?(?:facetime|face time)\s+(?P<audio>audio\s+)?(?:call\s+)?(?P<who>.+)$"
       r"|^(?:please\s+)?(?:start\s+|make\s+)?(?:a\s+)?(?P<kind>video|facetime|face time|audio)\s+call\s+(?:with\s+|to\s+)?(?P<who2>.+)$", first=True, raw=True)
def facetime(m, ctx):
    g = m.groupdict()
    who = (g["who"] or g["who2"]).strip()
    audio = bool(g.get("audio")) or (g.get("kind") or "").lower() == "audio"
    return _call(ctx, who, "facetime-audio" if audio else "facetime", "FaceTime audio call with" if audio else "FaceTime video call with",
                 "a FaceTime audio call with" if audio else "a FaceTime video call with")


@skill(r"^(?:please\s+)?(?:call|phone|dial|ring)\s+(?P<who>(?!my\s+watch|the\s+watch|me\b).+)$", first=True, raw=True)
def phone_call(m, ctx):
    who = m.group("who").strip()
    if re.search(r"\b(?:watch|instinct)\b", who, re.I):
        return None                                           # "ring my watch" belongs to the watch skill
    return _call(ctx, who, "tel", "Phone call to", "a phone call to")


# ---------- contact info ----------
@skill(r"\bwhat(?:'s| is)\s+(?P<who>.+?)(?:'s|s'|s)\s+(?P<what>phone number|number|phone|e-?mail(?: address)?|birthday|mobile)\b"
       r"|\bwhen is\s+(?P<who2>.+?)(?:'s|s)\s+(?P<what2>birthday)\b"
       r"|\b(?:what(?:'s| is)|give me|tell me)\s+the\s+(?P<what3>phone number|number|e-?mail(?: address)?)\s+(?:for|of)\s+(?P<who3>.+)$", first=True)
def contact_info(m, ctx):
    g = m.groupdict()
    who = (g["who"] or g["who2"] or g["who3"]).strip()
    what = (g["what"] or g["what2"] or g["what3"]).lower()
    if who.lower() in ("my", "your", "the", "this", "that"):
        return None
    T = Tools(ctx)
    c = resolve(ctx, who, T)
    if isinstance(c, str):
        return c if not re.search(r"\b(?:my|the|this)\b", who, re.I) else None
    if "birthday" in what:
        if c["birthday"]:
            import calendar
            mo, _, d = c["birthday"].partition("/")
            try:
                return f"{c['name']}'s birthday is on {calendar.month_name[int(mo)]} {int(d)}."
            except (ValueError, IndexError):
                return f"{c['name']}'s birthday is on {c['birthday']}."
        return f"{c['name']} has no birthday in your contacts."
    if "mail" in what:
        return f"{c['name']}'s email is {c['emails'][0]}." if c["emails"] else f"{c['name']} has no email in your contacts."
    p = best_phone(c)
    spoken = ("plus " if p and p.strip().startswith("+") else "") + " ".join(re.sub(r"\D", "", p or ""))
    return f"{c['name']}'s number is {spoken}." if p else f"{c['name']} has no phone number in your contacts."


# ---------- email ----------
_MAIL = '''
on run argv
  tell application "Mail"
    set m to make new outgoing message with properties {subject:(item 2 of argv), content:((item 3 of argv) & return), visible:false}
    tell m to make new to recipient at end of to recipients with properties {address:(item 1 of argv)}
    send m
  end tell
end run'''


@skill(r"^(?:please\s+)?(?:send\s+)?(?:an?\s+)?e-?mail\s+(?:to\s+)?(?P<who>.+?)(?:\s+(?:about|regarding|with (?:the )?subject)\s+(?P<subj>.+?))?\s+(?:saying(?:\s+that)?|that says|that|to say|says)\s+(?P<body>.+)$", first=True, raw=True)
def send_email(m, ctx):
    who, body, subj = m.group("who").strip(), _clean_message(m.group("body")), (m.group("subj") or "").strip()
    T = Tools(ctx)
    c = resolve(ctx, who, T)
    if isinstance(c, str):
        return c
    if not c["emails"]:
        return f"{c['name']} has no email address in your contacts."
    subject = subj[0].upper() + subj[1:] if subj else (body[:48] + ("…" if len(body) > 48 else ""))
    to = c["emails"][0]
    cmd = f"osascript -e {shlex.quote(_MAIL)} -- {shlex.quote(to)} {shlex.quote(subject)} {shlex.quote(body)}"
    return shell.request(ctx, cmd, fixit=False, risky=False, title=f"Send email to {c['name']}", detail=f"To: {to}\nSubject: {subject}\n\n{body}",
                         button="Send", summary=f"I'll email {c['name']} with the subject {subject}. Send it?", label=f"Send email to {c['name']}", kind="email", who=c["name"], say=subject,
                         done=f"Email sent to {c['name']}.")
