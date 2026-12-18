"""What the AI model sees about OpenVA's built-in skills. The model decides which skill fits a request (in any language) and writes
the request in the skill's example form; only the chosen skill's own pattern then pulls the details (names, times, numbers) out of it.
Nothing is chosen by scanning the user's words across skills any more.  name: (what it does, example request)"""
from __future__ import annotations

CATALOG = {
    # time, weather, small things
    "time_": ("current time", "what time is it"), "date": ("today's date or weekday, only when asked for the date or day", "what's the date"),
    "world_clock": ("time in another city", "what time is it in Tokyo"), "weather": ("weather now, for a city only if the user names one", "what's the weather"),
    "battery": ("the Mac's battery level", "what's my battery"), "joke": ("tell a joke", "tell me a joke"),
    "calc": ("arithmetic on numbers: add, subtract, multiply, divide", "what is 12 times 7"), "percent_of": ("percentages", "what is 15 percent of 80"),
    "tip": ("tip and total", "tip on 45 at 20 percent"), "convert_units": ("unit conversion", "convert 5 miles to km"),
    "convert_currency": ("currency conversion (live rates)", "100 dollars in euros"), "coin": ("flip a coin", "flip a coin"),
    "dice": ("roll dice", "roll a dice"), "random_number": ("random number", "pick a number between 1 and 10"),
    "spell": ("spell a word", "spell necessary"), "define": ("dictionary definition of ONE word, only when asked to define a word or what a word means", "define serendipity"),
    "translate": ("translate given text into another language, only when the user says translate or how do you say", "translate good morning to Spanish"),
    # timers, alarms, reminders, notes, memory
    "set_timer": ("start a timer, optional label", "set a pasta timer for 10 minutes"), "cancel_timer": ("cancel timers", "cancel all timers"),
    "timer_status": ("time left on timers", "how long is left on my timer"), "set_alarm": ("alarm at a clock time", "set an alarm for 7am"),
    "cancel_alarm": ("cancel the alarm", "cancel the alarm"), "add_reminder": ("Reminders app, optional time", "remind me to call mom tomorrow at 5pm"),
    "list_reminders": ("read open reminders", "what are my reminders"), "add_note": ("save a note in Notes", "take a note: buy milk"),
    "read_notes": ("read latest notes", "read my notes"), "remember": ("remember a fact about the user", "remember that my wifi code is on the fridge"),
    "recall": ("recall remembered facts", "what do you remember"), "forget": ("forget a remembered fact", "forget the wifi code"),
    "forget_all": ("forget everything remembered", "forget everything"),
    # calendar, mail, people
    "agenda": ("calendar for today or tomorrow", "what's on my calendar tomorrow"), "add_event": ("add a calendar event", "add lunch with Sam to my calendar tomorrow at noon"),
    "mail": ("unread email summary", "any new mail"), "briefing": ("a spoken summary of the day (weather, calendar, watch, mail): for good morning, brief me, my day", "good morning"),
    "send_message": ("send a text or iMessage to a person: the user names a recipient and what to say, even without the word text, e.g. tell Mama I am late (asks for approval)", "text Mom saying I'll be late"), "send_email": ("send an email (asks for approval)", "email Anna about dinner saying are we still on for Friday"),
    "phone_call": ("phone call (asks for approval)", "call Mom"), "facetime": ("FaceTime video or audio (asks for approval)", "FaceTime Mom"),
    "contact_info": ("a contact's number, email or birthday", "what's Mom's number"),
    # music
    "play": ("play music on Spotify or Apple Music", "play Taylor Swift on Spotify"), "pause": ("pause music", "pause"), "resume": ("resume music", "resume"),
    "next_track": ("next song", "next song"), "prev_track": ("previous song", "previous song"), "now_playing": ("what song is playing", "what's playing"),
    "volume_set": ("set output volume 0-100", "volume 40"), "volume_step": ("volume louder or quieter", "turn the volume up"),
    # watch (Garmin Instinct)
    "watch_battery": ("watch battery", "what's my watch battery"), "heart_rate": ("heart rate RIGHT NOW only, one number, nothing about a day or period", "what's my heart rate"),
    "heart_rate_day": ("heart rate over a PERIOD: throughout the day, today, this morning, last hour, yesterday, average/min/max, how was my HR", "how was my heart rate today"), "resting_hr": ("resting heart rate", "my resting heart rate"),
    "graph": ("draw a chart/graph/plot in the chat: of watch data over time (heart rate, stress, steps, body battery), a maths function, or a list of numbers", "graph my heart rate today"), "steps": ("step count today", "how many steps have I taken"), "sleep": ("last night's sleep", "how did I sleep"), "readiness": ("recovery/readiness score", "what's my readiness"),
    "watch_connected": ("is the watch connected", "is my watch connected"), "ring": ("make the watch ring (find it)", "ring my watch"), "stop_ring": ("stop the watch ringing", "stop ringing my watch"),
    "sync_status": ("when the watch last synced / how the sync is going (question only)", "when was the last sync"), "sync_time": ("set the watch clock", "sync my watch time"), "sync_health": ("download health data from the watch", "sync my watch"),
    "weather_to_watch": ("push weather to the watch", "send the weather to my watch"), "message": ("show a message on the watch", "tell my watch dinner is ready"),
    "send_brief_to_watch": ("push the morning brief/summary to the Garmin watch specifically (distinct from briefing, which speaks it)", "send my morning brief to my watch"),
    # Mac
    "open_app": ("launch a Mac application by name (Safari, Calculator, Notes, Spotify…)", "open Calculator"), "dark_mode": ("dark or light mode", "turn on dark mode"), "wifi": ("Wi-Fi on/off", "turn off wifi"),
    "bluetooth": ("Bluetooth on/off", "turn bluetooth on"), "mute": ("mute/unmute", "mute"), "brightness": ("screen brightness up/down", "brightness up"),
    "lock_screen": ("lock the screen", "lock my screen"), "sleep_mac": ("put the Mac to sleep", "put my mac to sleep"),
    "power_action": ("restart, shut down, log out (asks first)", "restart"), "empty_trash": ("empty the Trash (asks first)", "empty the trash"),
    "screenshot": ("save a screenshot to the Desktop", "take a screenshot"), "settings_pane": ("open a System Settings pane", "open bluetooth settings"),
    "directions": ("directions in Maps", "directions to Vienna airport"), "nearby": ("places near the user in Maps", "find coffee near me"),
    "run_shortcut": ("run a macOS Shortcut by name", "run my morning routine shortcut"), "list_shortcuts": ("list Shortcuts", "list my shortcuts"),
    "look_at_screen": ("describe or explain what's on the screen / an error shown", "what's on my screen"),
    "look_at_clipboard": ("summarize/explain what the user copied", "summarize what I copied"),
    "make_folder": ("create a folder (asks first)", "create a folder called Taxes on my desktop"),
    "trash_item": ("move a file/folder to the Trash after checking it (asks first)", "remove the old-installers folder in my downloads"),
    "list_folder": ("list files in Downloads/Desktop/Documents", "show me the files in my downloads"),
    "search": ("open a web search in the browser (only if asked for the browser)", "search for cats in my browser"),
    "bye": ("quit OpenVA", "goodbye"),
}


def prompt_lines() -> str:
    return "\n".join(f'  {name}: {desc} — "{ex}"' for name, (desc, ex) in CATALOG.items())
