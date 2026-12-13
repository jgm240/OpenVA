"""Several named timers at once. The app shows live countdowns in the menu bar (it gets `timers` events)."""
from __future__ import annotations

import re
import threading
import time
import uuid

from .skills import note, skill

WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "sixty": 60}
UNIT = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
_NUM = r"(?:\d+(?:\.\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r"|half(?: an?)?)"
_PART = rf"({_NUM})\s*(second|sec|minute|min|hour|hr)s?"


def parse_duration(text: str):
    """'1 hour and 30 minutes' -> 5400.0; None when there's no duration."""
    total, found = 0.0, False
    t = text.lower().replace("half an hour", "30 minutes").replace("a half hour", "30 minutes")
    for n, u in re.findall(_PART, t):
        n = n.strip()
        val = float(n) if re.fullmatch(r"\d+(?:\.\d+)?", n) else (0.5 if n.startswith("half") else float(WORDS[n]))
        total += val * UNIT[u]
        found = True
    return total if found and total > 0 else None


def _fmt(secs: float) -> str:
    secs = int(round(secs))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    parts = ([f"{h} hour{'s' if h != 1 else ''}"] if h else []) + ([f"{m} minute{'s' if m != 1 else ''}"] if m else []) \
        + ([f"{s} second{'s' if s != 1 else ''}"] if s and not h else [])
    return " ".join(parts) or "0 seconds"


def _registry(ctx) -> dict:
    if not hasattr(ctx, "timers"):
        ctx.timers = {}
    return ctx.timers


def _publish(ctx) -> None:
    ctx.emit("timers", list=[{"id": k, "label": v["label"], "end": v["end"], "total": v["total"]} for k, v in _registry(ctx).items()])


def _fire(ctx, tid: str) -> None:
    t = _registry(ctx).pop(tid, None)
    if not t:
        return
    _publish(ctx)
    ctx.speak(f"Your {t['label']} timer is done." if t["label"] else "Your timer is done.")


def _find(ctx, label: str):
    reg = _registry(ctx)
    if not label:
        return list(reg)
    lab = re.sub(r"[^a-z0-9 ]", "", label.lower()).strip()
    return [k for k, v in reg.items() if lab and lab in v["label"].lower()]


def add_timer(ctx, secs: float, label: str = "") -> str:
    tid = uuid.uuid4().hex[:6]
    th = threading.Timer(secs, lambda: _fire(ctx, tid))
    th.daemon = True
    _registry(ctx)[tid] = {"label": label, "end": time.time() + secs, "total": secs, "thread": th}
    th.start()
    _publish(ctx)
    note(f"Timer {tid}: {secs:.0f} s" + (f" labelled “{label}”" if label else ""))
    return tid


@skill(r"^(?:please\s+)?(?:set|start|create|begin)\s+(?:a\s+|an\s+|another\s+)?(?:new\s+)?(?:(?P<l1>[a-z][a-z ]*?)\s+)?timer\b(?P<rest>.*)$", first=True)
def set_timer(m, ctx):
    secs = parse_duration(m.group("rest") or "") or parse_duration(m.string)
    if not secs:
        return "For how long?"
    label = ""
    lm = re.search(r"\b(?:called|named|labell?ed|for the)\s+(?P<l>[a-z][a-z ]*?)(?:\s+(?:timer|for)\b|$)", m.group("rest") or "")
    if lm:
        label = lm.group("l").strip()
    elif m.group("l1") and m.group("l1").lower() not in ("a", "an", "new", "another", "the", "my"):
        label = m.group("l1").strip()
    add_timer(ctx, secs, label)
    return f"{'Your ' + label + ' timer is' if label else 'Timer'} set for {_fmt(secs)}."


@skill(r"\b(?:cancel|stop|delete|clear|remove|turn off)\s+(?:the\s+|my\s+|all\s+(?:of\s+)?(?:my\s+|the\s+)?)?(?:(?P<l>[a-z][a-z ]*?)\s+)?timers?\b", first=True)
def cancel_timer(m, ctx):
    reg = _registry(ctx)
    if not reg:
        return None                                   # nothing to cancel: let other skills (e.g. music "stop") answer
    label = (m.group("l") or "").strip()
    everything = "all" in m.string.lower().split()
    ids = list(reg) if everything or not label or label in ("the", "my") else _find(ctx, label)
    if not ids:
        return f"I don't have a timer called {label}."
    if len(ids) > 1 and not everything and not label:
        pass
    for k in ids:
        t = reg.pop(k, None)
        if t:
            t["thread"].cancel()
    _publish(ctx)
    return "Timers cancelled." if len(ids) > 1 else "Timer cancelled."


@skill(r"\bhow (?:long|much time)\b.*\b(?:left|remaining|on)\b|\bwhat timers\b|\b(?:list|show)\s+(?:me\s+)?(?:my\s+)?timers\b|\btimers?\s+(?:left|remaining|status)\b|\bhow long is (?:the |my )?(?:[a-z ]+ )?timer\b", first=True, examples=['how long is left on my timer', 'what timers do I have', 'list my timers', 'timers remaining'])
def timer_status(m, ctx):
    reg = _registry(ctx)
    if not reg:
        return "You have no timers running."
    now = time.time()
    parts = [f"{v['label'] + ': ' if v['label'] else ''}{_fmt(max(0, v['end'] - now))} left" for v in reg.values()]
    return ("You have " + str(len(parts)) + " timers. " if len(parts) > 1 else "") + "; ".join(parts) + "."


def cancel_id(ctx, tid: str) -> None:
    t = _registry(ctx).pop(tid, None)
    if t:
        t["thread"].cancel()
        _publish(ctx)
