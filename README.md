# OpenVA

An open-source, local-first voice assistant for macOS: wake word, typed chat, and dozens of built-in skills.

> OpenVA is an independent, community project. It is not affiliated with, endorsed by, or sponsored by Apple, Garmin, Spotify,
> Ollama or Anthropic. Product and service names mentioned (Apple Music, Garmin Instinct, Spotify, Ollama, Claude…) are used
> only to describe interoperability and belong to their respective owners.

**[Download v0.1.0](https://github.com/jgm240/OpenVA/releases/tag/v0.1.0)** — macOS (`OpenVA.app`, Ollama bundled), Linux
(real, tested `x86_64`/`arm64` binaries), or Windows (source only for now — see the release notes). Or build it yourself
with `./build_app.sh` (macOS, below) / `windows/` (Windows, Linux). macOS: it isn't notarized, so right-click → Open the
first time.

- **Wake word:** "Hey OpenVA"
- **Speech-to-text:** local Whisper (faster-whisper), nothing leaves your Mac
- **Text-to-speech:** macOS `say`
- **Skills:** time, date, math, timers, weather, open apps, web search, volume,
  music, battery, jokes, reminders and notes (saved to the Reminders and Notes apps)
- **Fallback:** set `ANTHROPIC_API_KEY` and unrecognized questions go to Claude

## Run

```bash
python3 -m openva --text            # no dependencies, type commands
pip3 install -r requirements.txt    # then voice mode:
python3 -m openva                   # say "Hey OpenVA, what time is it?"
```

Options: `--no-wake`, `--model small.en`, `--voice Samantha`. Your terminal needs
microphone permission.

## Add a skill

In `openva/skills.py`:

```python
@skill(r"\bflip a coin\b")
def coin(m, ctx):
    return random.choice(["Heads.", "Tails."])
```

## Mac app

```bash
./build_app.sh          # builds OpenVA.app (menu bar app, ~200 MB with its Python env)
open OpenVA.app
```

- Lives in the menu bar (three-arc icon, spins while active). Menu: **Listen Now**,
  **Preview Animation**, **Restart Assistant**, **Open Log**.
- Say "Hey OpenVA" and a floating overlay with three counter-rotating semicircles appears.
- Logo and icon: `assets/` (regenerate with `tools/make_icon.swift`).
- Optional Claude fallback: put your key in `~/.config/openva/anthropic_key`.
- Logs: `~/Library/Logs/OpenVA.log`. Grant Microphone and Automation access when asked.

## Custom wake word

Menu bar → **Wake Word…**, or edit `~/.config/openva/config.json`:

```json
{ "wake_words": ["jarvis", "hey computer"] }
```

CLI: `python3 -m openva --wake "jarvis,hey computer"` (or `OPENVA_WAKE`). Pick something
distinctive and at least 3 letters; spaces/dots between letters are tolerated, so "Open VA"
still matches "OpenVA". Say a greeting ("hey", "hi", "ok") first if you like.

## Train your wake word

Menu bar → **Train Wake Word…**. You say "Hey OpenVA" five times; OpenVA calibrates your mic's
noise threshold and learns how speech recognition spells the phrase in *your* voice
(e.g. "open via"), saved as `wake_aliases` in the config. Changing the wake word resets this.
CLI: `python3 -m openva --train`.

## Free AI for open-ended questions

Unrecognized questions go to an LLM if one is configured. Free options:

- **Ollama** (local, no account, no limits): menu bar → **Use Ollama**. It uses models you've
  already pulled (`ollama list`; pick one under **Ollama Model**) and starts `ollama serve` if
  needed. It never pulls anything. Config: `{"use_ollama": true, "ollama_model": "llama3.2"}`.
- **Free-tier cloud APIs** (Groq, Google Gemini, OpenRouter `:free` models; limits change) via
  `~/.config/openva/config.json`:
  ```json
  { "llm": { "base_url": "https://api.groq.com/openai/v1",
             "model": "llama-3.3-70b-versatile", "api_key": "YOUR_KEY" } }
  ```
- Anthropic: `~/.config/openva/anthropic_key` / `ANTHROPIC_API_KEY` (paid).

## Chat window and shortcut

- Menu bar → **Open OpenVA** opens a SwiftUI chat window: conversation history (kept in
  `~/Library/Application Support/OpenVA/history.json`), suggestion chips, a mic button, and the
  arc orb. Voice and typed requests both appear in it.
- **Type to OpenVA…** is the quick bar. Its global shortcut defaults to ⌥Space; change it with
  menu bar → **Change Shortcut…** (click the box, press the keys). Saved as `hotkey` in the config.

## Instinct Companion (Garmin watch) commands

Needs the Instinct Companion app. Actions use its `instinct://` URLs; questions
read its `status.json`.

| Say | Does |
|---|---|
| "Ring my watch" / "Where's my watch?" | find-watch |
| "Stop ringing" / "I found my watch" | stop-find-watch |
| "Sync my watch time" / "Sync my watch" | set clock / download health data |
| "Send the weather to my watch" / "Morning brief" | weather push / brief |
| "Send dinner is ready to my watch", "Tell my watch …" | notification on the watch |
| "Watch battery", "What's my heart rate?", "How many steps?", "Is my watch connected?" | answers from status.json |

## Music (Spotify or Apple Music)

"Play music", "pause", "resume", "next song", "previous song", "what's playing?", and
"play Blinding Lights by The Weeknd on Spotify". Searching needs a free Spotify developer app
(developer.spotify.com/dashboard, no login flow) in `~/.config/openva/config.json`:

```json
{ "spotify": { "client_id": "…", "client_secret": "…" }, "music_app": "spotify" }
```

Without keys, "play X" opens Spotify's search instead. `music_app` can be `spotify` or `music`.

## History and Settings

- In the chat field and the quick bar, **↑ / ↓** walk through what you've typed before (it survives
  restarts), like a terminal. ↓ past the newest entry returns to what you were typing.
- **Open OpenVA → Settings** (or menu bar → **Settings…**, ⌘,): wake word, shortcut, speaking voice,
  speech-recognition size, Ollama, music player and Spotify keys, plus clear history / restart / log.

## Wordmark

`assets/wordmark.png` (transparent) and `wordmark-preview.png` are a liquid-glass "OpenVA" lockup, letters only (no ring or
icon, so it can't be read as a redrawing of anyone else's rings/orb mark), rendered by `tools/make_wordmark.swift` in JetBrains
Mono ExtraBold (`assets/fonts/`, SIL Open Font License; the license text sits next to the font).

## Verbose mode

Menu bar → Open OpenVA → ⋯ → **Verbose Mode** (or Settings → Verbose). Each reply gets a collapsible (open by default)
**Thought process**: which skill matched and what it did, plus the model's own reasoning when it shares
any (Anthropic extended thinking; local reasoning models such as DeepSeek-R1 or Qwen3 via Ollama). While a
request is running the steps stream in live. Off by default; turning it on makes Claude requests slower
because thinking is enabled. CLI: with `"verbose": true` in the config, `--text` mode prints the steps too.

## Icon

The app icon and animated Dock icon are the liquid-glass "Open / VA" wordmark on a tile whose colours
cycle (`app/Logo.swift`, `tools/make_icon.swift`).

## Running commands (with approval)

- "Run command ls -la", "terminal: df -h", or "run a command to show my disk space" (the AI model writes it).
- A card appears with the exact command. Nothing runs until you click **Allow Once** (or say / type "yes").
  **Deny** (or "no") drops it. Unanswered requests expire after 2 minutes.
- Commands run in zsh in your home folder with a 30 s limit; output appears in the chat as a code block.
- Risky-looking commands (sudo, rm, mv, redirects, `git push`, …) can only be approved with the button or by
  typing "yes", never by a spoken "yes".
- Every request and decision is logged to `~/.config/openva/commands.log`. Switch the feature off in
  Settings → Commands (`"commands_enabled": false`).

### Step-by-step file jobs

"Remove the old-installers folder in my downloads" runs like a small agent, with each step shown in the
chat as a tool call: check `~/Downloads` → find `old-installers` → list its contents → tell you what's in it →
ask for approval → move it to the Trash through Finder (so Put Back works) → verify it's gone. Creating a
folder works the same way (check the location, check the name is free, ask, create, verify).

## More things it can do

- **Follow-up and barge-in**: after a spoken reply it keeps listening for 8 s without the wake word, and talking over a
  reply stops it (Settings → Conversation). Streaming replies show as they're written; the ■ button stops them.
- **Shortcuts**: "run my morning routine shortcut", "list my shortcuts". Exact names run; near-misses ask first.
- **Screen & clipboard**: "what's on my screen?", "what's this error?", "summarize what I copied". The screen version freezes
  the screen with a Visual-Intelligence-style glow overlay. Needs Screen Recording permission and a vision model.
- **Agent mode** (⋯ menu / Settings): the AI uses tools step by step; reading is automatic, changes need approval. Or start
  a request with "agent: …".
- **Timers**: several at once, named ("set a pasta timer for 10 minutes"), live countdown in the menu bar, "cancel all timers".
- **Memory**: "remember that…", "what do you remember?", "forget …".
- **Calendar and Mail**: "what's on my calendar tomorrow?", "add lunch with Sam to my calendar tomorrow at noon",
  "any new mail?", plus "good morning" for a spoken briefing (weather, calendar, watch, mail).
- **Watch**: "how did I sleep?", "what's my readiness?", "resting heart rate" (from the watch app's snapshot).
- **Voice engine**: Piper neural voices (Settings → Voice) and an optional tiny model for wake-word detection.

## openva-ai (custom local model)

`models/openva-ai.Modelfile` defines `openva-ai`, a model built on your local `llama3.2` with OpenVA's personality and
rules baked in (short spoken answers, never claims to have done things, points to "run command…" / agent mode).
Build it with `ollama create openva-ai -f models/openva-ai.Modelfile` (no download; it reuses the llama3.2 weights),
chat with it via `ollama run openva-ai`, and pick it under Settings → AI answers.

## System prompt

Settings → **Show System Prompt** displays what the chat model is told before every message (plus any remembered facts);
**Edit System Prompt** changes it. Your version is saved to `~/.config/openva/system_prompt.txt`; **Reset to Default**
restores the built-in one (`openva/system_prompt.txt`).

## "Ask OpenVA" in the right-click menu

Select text in almost any app → right-click → **Services → Ask OpenVA**. The quick bar opens with the selection attached;
type a question about it, or just press Return to have it explained. In Finder, right-click a file → **Quick Actions /
Services → Ask OpenVA about this File** (text files are read; others send their name and size). The selection goes
straight to the AI model, never through the command skills. If the items don't appear, enable them in System Settings →
Keyboard → Keyboard Shortcuts → Services; you can give them a shortcut there too.

## How loosely it listens

Commands are matched in tiers: your exact words first, then a lightly cleaned copy ("hey", "can you", "please"), then a
copy with slang and typos expanded ("whats", "batt", "tmrw", "calender"). Skills that carry your exact words (shell
commands, notes, reminders, "remember…", Shortcuts, music search) never see the rewritten copy, so your text is never
changed. Read-only questions (watch stats, weather, time, calendar, mail…) also have a typo-tolerant fallback that picks
the closest known phrasing. Verbose mode shows "Understood … as …" or "Closest known request …" when this kicked in.

## Messages, calls, and everyday tasks

- **Messages / email / calls** (every send or call shows a card with the recipient and exact text first; nothing goes out until
  you click or say yes): "text Mom I'm running late", "tell Mom happy birthday", "send a message to John saying …",
  "FaceTime Mom", "FaceTime audio Anna", "call Mom", "email Anna about dinner saying …". Contacts come from the Contacts app.
  Also "what's Mom's number?", "when is Anna's birthday?". iMessage works directly; SMS and phone calls need your iPhone's
  relay. Reading incoming messages isn't possible (Apple gives no API without Full Disk Access).
- **Mac controls**: dark/light mode, Wi-Fi, Bluetooth (needs `brew install blueutil`), mute, brightness, lock, sleep,
  screenshot, "open Bluetooth settings"; restart, shut down, log out and empty Trash ask first.
- **Everyday**: directions and "find coffee near me" (Maps), unit and currency conversion, percentages and tips, define / spell,
  coin / dice / random number, world clocks ("what time is it in Tokyo"), alarms, translation (needs an AI model).
- **Command fixer**: commands written by an AI model are repaired before the approval card (xdg-open → open, apt → brew,
  sed -i, quoting paths with spaces, …) and refused when they can't work on a Mac (missing tools, syntax errors, systemctl).

## Other languages

Settings → **Languages**: turn on German, French, Spanish, Italian, Portuguese or Dutch (English always stays on).
- **Typing** works immediately: your AI model turns the request into an English command so every skill works, then translates
  the answer back (a translation that would change a number is dropped and the English answer is used instead). Messages and
  "remember…" keep your own words, and contacts keep their names ("Schick Mama eine Nachricht: Ich komme später").
- **Speaking** needs the multilingual Whisper model: click **Download** there (about 145 MB, from Hugging Face; OpenVA never
  downloads it by itself). Until then spoken requests are still understood as English.
- Replies are spoken with a matching system voice (Anna, Thomas, Mónica, Alice, …); the Piper voice is English only.
- The app's own menus and buttons are still English.

The most common replies (time, date, weather, timers, music, watch stats, "Okay.", "Done.", …) come from a built-in phrasebook
(`openva/phrasebook.py`: German complete, the other languages for the everyday set), so they are instant and always exact.
Everything else is translated by the AI model, and dropped back to English if a number would change.

All six languages (German, French, Spanish, Italian, Portuguese, Dutch) now share the same coverage: language detection,
message/"remember" phrasing parsed in code, spoken confirmations, the phrasebook (including weather in your language), and
a matching system voice. Turn them on in Settings → Languages.

## Model setting

Settings → **Model**: choose where answers come from (This Mac via Ollama, Anthropic with your API key, another
OpenAI-compatible server, or Automatic), then pick the chat model and the screen model from your installed Ollama models
(shown with sizes). "In use" shows what's active. `openva-ai` (models/openva-ai.Modelfile) is built on gemma3:4b.

## Search the Internet, and Agent Mode Only

- **Web search**: "search the internet for …", "google …", "look up … online", "what's the latest news about …". It searches DuckDuckGo
  (Wikipedia if DuckDuckGo refuses), reads the best two pages on your Mac, and your model answers in your language with a Sources
  list. Say "… in my browser" to open the browser instead. Private-network addresses are never fetched. Turn it off in Settings → Internet.
- **Agent Mode Only** (the "Agent only" button in the chat header, ⋯ menu, or Settings): every request goes to the AI agent instead of
  the built-in commands. The agent can call the built-in commands as a tool (`assistant`), search the web, read pages and files, and run
  commands with approval. Slower (several model calls per request) but it can combine steps.

## Smart mode: the AI decides (default)

Every request goes to your AI model, which decides what to do. It is not matched against keywords:
1. **Route** (a constrained choice, so it can't invent names): one of the ~85 built-in skills, `chat`, `web` or `files`.
2. **Details**: for a skill the model writes the command in that skill's example form (names, times, numbers, in any language; the text
   of messages and notes stays in your words); for the web it writes the search query from the conversation.
Then it runs: the skill, a streaming chat answer, a web search that reads the best pages, or the file/shell agent (with approval).
It takes ~3 s per request. The header pill switches between **Smart** and **Classic** (the older keyword commands: instant, no model needed).
If the model can't be reached, Classic takes over automatically. Ollama runs through its native API with a fixed context so the model
stays loaded.

## Display Graph

"graph my heart rate today", "chart my stress yesterday", "plot sin(x)", "graph x^2 from -5 to 5", "chart 3, 5, 9, 2".
Watch data (heart rate, stress, steps, body battery, calories, distance) for today, this morning, the last hour, yesterday, etc.,
maths functions (evaluated safely, no code execution) and lists of numbers. The chat draws a real chart (Swift Charts); it isn't read aloud.

## Rebuilding openva-ai

`python3 tools/build_model.py` regenerates `models/openva-ai.Modelfile` from the skill catalog (so the model always knows the current skills),
adds the rules (no pretending actions happened, no guessing live facts, answer in the user's language) and worked examples in several languages,
then runs `ollama create openva-ai`. It's gemma3:4b with that knowledge built in (prompt-level, no weight training, no extra disk space).

## Knowledge pack

`openva/knowledge.md` (~9 KB, ~2.5k tokens: macOS shortcuts and Terminal, code, maths and science, geography, history, languages, health,
cooking, how to use OpenVA) goes into every chat answer's prompt, for any model. Add your own facts in `~/.config/openva/knowledge.md`
(appended automatically); turn it all off with `"knowledge": false` in config. Chat uses an 8192-token context (`num_ctx` in config).
A reminder at the end tells the model to say "I'd need to look that up" for news, scores, prices and current office holders (Smart mode sends
those to web search anyway). `tools/build_model.py` also bakes the pack into the `openva-ai` model.

## Menu bar icon and the Type to OpenVA bar

Clicking the menu bar icon opens **Type to OpenVA** (the same bar as the hotkey). Right-click (or Control-click) the icon for the full menu
(Settings, Wake Word, Timers, Quit…). The bar is a rounded capsule with a **mic button**: tap it to speak instead of typing (the spinner shows
listening, your words appear in the bar, the answer shows below; tap again to stop). Esc or clicking away closes it.

## Making openva-ai from any pulled model

Settings → Model → **Make openva-ai model…** lists every model you've already pulled; pick one and OpenVA builds `openva-ai` on top of
it (`ollama create`, streamed live in Settings). This is the same knowledge pack and rules as `tools/build_model.py` (now in
`openva/modelbuild.py`, shared by both), just FROM whichever model you chose instead of always gemma3:4b. It copies weights, so it adds
almost no disk space, and finishes in seconds once the base model is already pulled. Pick `openva-ai` under "Chat model" afterward to use it.

## Ollama starts itself

OpenVA runs `ollama serve` on its own whenever it's needed and nothing answers on its port yet: when a chat/routing request first
needs Ollama, when the screen-caption model is picked, when Settings lists your pulled models, when the menu bar's model submenu opens,
when you turn on "Use Ollama", and before "Make openva-ai model…" builds. You don't need to start it yourself first.

## Pull Model

Settings → Model → **Pull Model…** opens a small dialog: type any Ollama model name (e.g. `gpt-oss:latest`, `llama3.2:1b`,
`qwen2.5:7b`) and it runs the equivalent of `ollama pull <name>`, with a live progress bar and percentage in Settings. It resumes a
partial download if you've tried that model before, and shows Ollama's own error (e.g. an unknown name) if the pull fails. Starts
`ollama serve` itself first if it isn't running. The model list refreshes automatically once it's done.

## Bundled Ollama

`./build_app.sh` downloads an Ollama release (`ollama-darwin.tgz` from [github.com/ollama/ollama](https://github.com/ollama/ollama),
MIT-licensed) and bundles it — the `ollama` binary plus its `.dylib`/`.so` runners, left flat together the way the release
itself lays them out, since the binary needs them alongside it — into `OpenVA.app/Contents/Resources/ollama/`, with Ollama's
own `LICENSE` file, so OpenVA works without you installing Ollama yourself. `openva/llm.py` and the Swift app prefer that
bundled copy and fall back to a system install (Homebrew, etc.) if there isn't one. Skip it with `./build_app.sh --no-ollama`;
it adds about 600&nbsp;MB to the app (the universal arm64+x86_64 build, with CPU runners for several processor generations)
and needs a one-time download the first time you build (cached at `~/.cache/openva/` after that).

## Windows / Linux (early, unofficial)

`windows/` has a first cut of OpenVA outside macOS: `python -m windows.app` opens a normal window (like the Mac app, not just
a tray tool) around the same Python backend, with typed chat, one-shot mic input, and a Settings dialog; closing it tucks it
back to a tray icon. `windows/pyinstaller.spec` packages it into a standalone `OpenVA.exe` (built on Windows). It hasn't been
run on a real Windows machine yet — see `windows/README.md` for what works, what doesn't, and the natural next steps.
