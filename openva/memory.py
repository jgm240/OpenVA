"""Things you ask OpenVA to remember, kept in ~/.config/openva/memory.json and given to the AI model as context."""
from __future__ import annotations

import json
import os
import re
import time
from typing import List

from .skills import note, skill

PATH = os.path.expanduser("~/.config/openva/memory.json")
MAX_FACTS = 60


def load() -> List[dict]:
    try:
        with open(PATH) as f:
            return [x for x in json.load(f) if isinstance(x, dict) and x.get("text")]
    except (OSError, ValueError):
        return []


def save(facts: List[dict]) -> None:
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w") as f:
        json.dump(facts[-MAX_FACTS:], f, indent=2, ensure_ascii=False)


def prompt() -> str:
    """Text appended to the model's instructions, or ''."""
    facts = load()
    if not facts:
        return ""
    return "\nThings the user asked you to remember (use them when relevant):\n" + "\n".join(f"- {f['text']}" for f in facts)


def _words(t: str) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if len(w) > 2 and w not in ("the", "and", "that", "what", "when", "who", "does", "did", "about", "tell")}


@skill(r"^(?:please\s+)?remember\s+(?:that\s+)?(?P<f>.+)$", first=True, raw=True)
def remember(m, ctx):
    text = m.group("f").strip().rstrip(".")
    text = text[0].upper() + text[1:]
    facts = load()
    if any(f["text"].lower() == text.lower() for f in facts):
        return "I already know that."
    facts.append({"text": text, "date": time.strftime("%Y-%m-%d")})
    save(facts)
    note(f"Saved to memory ({len(facts)} facts): {text}")
    return "Got it, I'll remember that."


@skill(r"\bwhat (?:do you|did you) (?:remember|know)(?: about (?P<topic>.+?))?$|^what do you know about me$|\bwhat have i told you\b", first=True)
def recall(m, ctx):
    facts = load()
    topic = (m.groupdict().get("topic") or "").strip()
    if topic.lower() in ("me", "myself"):
        topic = ""
    if topic:
        t = _words(topic)
        facts = [f for f in facts if t & _words(f["text"])]
    if not facts:
        return f"I don't remember anything about {topic}." if topic else "I don't remember anything yet. Say: remember that…"
    shown = facts[-6:]
    more = f" And {len(facts) - 6} more." if len(facts) > 6 else ""
    return "I remember: " + "; ".join(f["text"] for f in shown) + "." + more


@skill(r"^(?:please\s+)?forget\s+(?:everything|all)(?:\s+(?:you know|you remember))?$", first=True, raw=True)
def forget_all(m, ctx):
    n = len(load())
    save([])
    return f"Okay, I forgot all {n} things." if n else "There was nothing to forget."


@skill(r"^(?:please\s+)?forget\s+(?:that\s+|about\s+)?(?P<f>.+)$", first=True, raw=True)
def forget(m, ctx):
    t = _words(m.group("f"))
    facts = load()
    keep = [f for f in facts if not (t and t <= _words(f["text"]) | t and len(t & _words(f["text"])) >= max(1, len(t) // 2 + len(t) % 2))]
    if len(keep) == len(facts):
        return "I couldn't find that in my memory."
    save(keep)
    return f"Okay, I forgot {len(facts) - len(keep)} thing{'s' if len(facts) - len(keep) != 1 else ''}."
