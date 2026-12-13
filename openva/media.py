"""Music: play/pause/skip for Spotify or Apple Music, and "play <something> on Spotify".

Spotify can't search from the desktop app's scripting interface, so for `play <query>` we look
the query up in Spotify's Web API (free developer app, client credentials, no login) and hand
the resulting URI to the desktop app. Add to ~/.config/openva/config.json:

    {"spotify": {"client_id": "...", "client_secret": "..."}}

Without keys, "play <query>" opens Spotify's search for you instead. Config "music_app" may be
"spotify" or "music" to force a player.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from typing import Optional, Tuple

from . import config
from .skills import note, skill

GENERIC = {"music", "some music", "something", "some songs", "songs", "a song", "the music",
           "spotify", "apple music", "my music", "anything", "something good", "it", "playback"}


# ---------- which player ----------
def _running(app: str) -> bool:
    return subprocess.run(["pgrep", "-xq", app], capture_output=True).returncode == 0


def _installed(app: str) -> bool:
    return subprocess.run(["open", "-Ra", app], capture_output=True).returncode == 0


def player(prefer: Optional[str] = None) -> str:
    """'Spotify' or 'Music'. Explicit request > config > whichever is running > Spotify if installed."""
    want = (prefer or config.load().get("music_app") or "").lower()
    if want.startswith("spot"):
        return "Spotify"
    if want in ("music", "apple music"):
        return "Music"
    if _running("Spotify"):
        return "Spotify"
    if _running("Music"):
        return "Music"
    return "Spotify" if _installed("Spotify") else "Music"


def _osa(script: str, timeout: int = 20) -> str:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def _launch(app: str):
    if not _running(app):
        subprocess.run(["open", "-g", "-a", app], capture_output=True)
        for _ in range(30):
            time.sleep(0.5)
            if _running(app):
                time.sleep(2)           # let it finish starting
                return


def _tell(app: str, verb: str) -> str:
    _launch(app)
    return _osa(f'tell application "{app}" to {verb}')


# ---------- Spotify Web API (search only) ----------
_token = {"value": "", "exp": 0.0}


def _spotify_creds() -> Tuple[str, str]:
    c = config.load().get("spotify", {})
    return c.get("client_id") or os.environ.get("SPOTIFY_CLIENT_ID", ""), \
        c.get("client_secret") or os.environ.get("SPOTIFY_CLIENT_SECRET", "")


def _api(url: str, data: Optional[bytes] = None, headers: Optional[dict] = None):
    req = urllib.request.Request(url, data, headers or {})
    return json.load(urllib.request.urlopen(req, timeout=10))


def _spotify_token() -> Optional[str]:
    cid, sec = _spotify_creds()
    if not cid or not sec:
        return None
    if _token["value"] and time.time() < _token["exp"] - 30:
        return _token["value"]
    auth = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    r = _api("https://accounts.spotify.com/api/token", b"grant_type=client_credentials",
             {"Authorization": "Basic " + auth, "Content-Type": "application/x-www-form-urlencoded"})
    _token.update(value=r["access_token"], exp=time.time() + r.get("expires_in", 3600))
    return _token["value"]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def spotify_search(query: str) -> Optional[Tuple[str, str]]:
    """Returns (uri, spoken name) for the best match, or None."""
    tok = _spotify_token()
    if tok is None:
        raise PermissionError("no keys")
    q, kind = query, "track,artist"
    t = re.search(r"\b(playlist|album)\b", query, re.I)
    if t:
        kind = t.group(1).lower()
        q = re.sub(r"\b(?:the\s+)?(?:playlist|album)\b", "", query, flags=re.I).strip()
    url = "https://api.spotify.com/v1/search?" + urllib.parse.urlencode({"q": q, "type": kind, "limit": 3})
    r = _api(url, headers={"Authorization": "Bearer " + tok})
    if kind == "track,artist":
        artists, tracks = r.get("artists", {}).get("items", []), r.get("tracks", {}).get("items", [])
        # "play Taylor Swift" -> the artist; "play Blinding Lights by The Weeknd" -> the track
        if artists and (_norm(artists[0]["name"]) == _norm(q) or not tracks or " by " not in query.lower()
                        and _norm(artists[0]["name"]) in _norm(q)):
            a = artists[0]
            return a["uri"], a["name"]
        if tracks:
            t0 = tracks[0]
            return t0["uri"], f"{t0['name']} by {t0['artists'][0]['name']}"
        return None
    items = r.get(kind + "s", {}).get("items", [])
    items = [i for i in items if i]
    return (items[0]["uri"], items[0]["name"]) if items else None


# ---------- skills ----------
@skill(r"^(?:please\s+)?(?:play|put on|listen to)\b\s*(?P<q>.*?)(?:\s+(?:on|in|using|with)\s+(?P<app>spotify|apple music|music))?$", first=True, raw=True)
def play(m, ctx):
    q = m.group("q").strip()
    app_word = (m.group("app") or "").lower()
    # "play spotify" / "play music on spotify" / "play some music"
    if _norm(q) in GENERIC or _norm(q) in ("", "music"):
        if _norm(q) in ("spotify", "apple music"):
            app_word = _norm(q)
        app = player(app_word)
        try:
            _tell(app, "play")
        except Exception:
            return f"I couldn't control {app}. Allow OpenVA to control it in System Settings."
        return f"Playing {app}."
    app = player(app_word)
    note(f"Player: {app}. Looking for “{q}”")
    if app == "Music":
        script = ('tell application "Music"\\nset r to (every track of library playlist 1 whose name contains "%s" or artist contains "%s")\\n'
                  'if (count of r) is 0 then return "none"\\nplay item 1 of r\\nreturn name of item 1 of r\\nend tell') % (q.replace('"', ""), q.replace('"', ""))
        try:
            _launch("Music")
            out = _osa(script.replace("\\n", "\n"))
        except Exception:
            return "I couldn't control Apple Music."
        return f"I couldn't find {q} in your library." if out == "none" else f"Playing {out}."
    try:
        hit = spotify_search(q)
    except PermissionError:
        subprocess.run(["open", "spotify:search:" + urllib.parse.quote(q)], capture_output=True)
        return (f"I opened Spotify's search for {q}. To play things hands-free, add a Spotify client ID "
                "and secret to the OpenVA config.")
    except Exception:
        return "I couldn't reach Spotify's search."
    if not hit:
        return f"I couldn't find {q} on Spotify."
    uri, name = hit
    note(f"Spotify search found {name} ({uri})")
    try:
        _tell("Spotify", f'play track "{uri}"')
    except Exception:
        return "I couldn't control the Spotify app. Is it installed and signed in?"
    return f"Playing {name} on Spotify."


def _verb(app: str, v: str) -> str:
    try:
        _tell(app, v)
        return "Okay."
    except Exception:
        return f"I couldn't control {app}."


@skill(r"^(?:please\s+)?(?:pause|stop)(?:\s+(?:the\s+)?(?:music|song|track|playback|spotify))?$", first=True)
def pause(m, ctx):
    return _verb(player(), "pause")


@skill(r"^(?:please\s+)?(?:resume|continue|unpause)(?:\s+(?:the\s+)?(?:music|song|track|playback|spotify))?$", first=True)
def resume(m, ctx):
    return _verb(player(), "play")


@skill(r"^(?:please\s+)?(?:next|skip)(?:\s+(?:this\s+|the\s+)?(?:song|track))?$", first=True)
def next_track(m, ctx):
    return _verb(player(), "next track")


@skill(r"^(?:please\s+)?(?:previous|go back|last)(?:\s+(?:the\s+)?(?:song|track))?$", first=True)
def prev_track(m, ctx):
    return _verb(player(), "previous track")


@skill(r"\bwhat(?:'?s| is)\s+(?:playing|this song|this track)\b|\bwho(?:'?s| is)\s+(?:singing|playing)\b|\bwhat song\b", first=True, examples=["what's playing", 'what song is this', "who's singing"])
def now_playing(m, ctx):
    for app in ([player()] + [a for a in ("Spotify", "Music") if a != player()]):
        if not _running(app):
            continue
        try:
            out = _osa(f'tell application "{app}"\nif player state is stopped then return ""\n'
                       'return (name of current track) & " by " & (artist of current track)\nend tell')
        except Exception:
            continue
        if out:
            return f"{out}."
    return "Nothing is playing."
