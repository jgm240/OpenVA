"""User settings in ~/.config/openva/config.json, e.g. {"wake_words": ["jarvis", "hey computer"]}."""
from __future__ import annotations

import json
import os
from typing import List

PATH = os.path.expanduser("~/.config/openva/config.json")
DEFAULT_WAKE = ["OpenVA"]


def load() -> dict:
    try:
        with open(PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def wake_words(override: str = "") -> List[str]:
    """CLI/env override (comma-separated) beats the config file beats the default."""
    raw = override or os.environ.get("OPENVA_WAKE", "")
    words = [w.strip() for w in raw.split(",")] if raw else load().get("wake_words", [])
    words = [w for w in words if isinstance(w, str) and sum(c.isalnum() for c in w) >= 3]
    return words or DEFAULT_WAKE


def wake_aliases() -> List[str]:
    """Spellings Whisper produced for this user's voice during training."""
    return [a for a in load().get("wake_aliases", []) if isinstance(a, str)]


def save(update: dict) -> None:
    cfg = load()
    cfg.update(update)
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w") as f:
        json.dump(cfg, f, indent=2)


def answer_mode() -> str:
    """"ai" (default): the AI model decides what to do with every request: use a built-in skill, search the web, use a tool, or just
    answer. "classic": the older keyword matching for built-in commands, then plain chat (instant and works without any model).
    Without a reachable model OpenVA always falls back to classic."""
    m = load().get("answer_mode")
    return "classic" if m in ("classic", "chat") else "ai"
