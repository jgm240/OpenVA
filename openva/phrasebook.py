"""Exact translations of OpenVA's most common replies. Instant, offline and never wrong (unlike a small AI model rewording
"Okay." into a question). Anything not covered here falls back to the AI model's translation (lang.from_english)."""
from __future__ import annotations

import re
from typing import Callable, Dict, Optional, Union

L = ["de", "fr", "es", "it", "pt", "nl"]

# ---------- building blocks ----------
_UNITS = {  # singular, plural
    "de": {"hour": ("Stunde", "Stunden"), "minute": ("Minute", "Minuten"), "second": ("Sekunde", "Sekunden")},
    "fr": {"hour": ("heure", "heures"), "minute": ("minute", "minutes"), "second": ("seconde", "secondes")},
    "es": {"hour": ("hora", "horas"), "minute": ("minuto", "minutos"), "second": ("segundo", "segundos")},
    "it": {"hour": ("ora", "ore"), "minute": ("minuto", "minuti"), "second": ("secondo", "secondi")},
    "pt": {"hour": ("hora", "horas"), "minute": ("minuto", "minutos"), "second": ("segundo", "segundos")},
    "nl": {"hour": ("uur", "uur"), "minute": ("minuut", "minuten"), "second": ("seconde", "seconden")},
}
_WEEKDAYS = {
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    "es": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
    "it": ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"],
    "pt": ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"],
    "nl": ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"],
}
_MONTHS = {
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"],
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"],
    "it": ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"],
    "pt": ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"],
    "nl": ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"],
}
_EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_WX_KEYS = ["clear", "sunny", "partly cloudy", "cloudy", "overcast", "light rain", "rain", "heavy rain", "light snow", "snow", "fog", "mist",
            "thunderstorm", "patchy rain nearby", "light drizzle"]
_WX_TEXT = {
    "de": "klar|sonnig|teilweise bewölkt|bewölkt|bedeckt|leichter Regen|Regen|starker Regen|leichter Schneefall|Schnee|Nebel|Dunst|Gewitter|stellenweise Regen|leichter Nieselregen",
    "fr": "dégagé|ensoleillé|partiellement nuageux|nuageux|couvert|pluie légère|pluie|forte pluie|légère neige|neige|brouillard|brume|orage|pluie éparse à proximité|bruine légère",
    "es": "despejado|soleado|parcialmente nublado|nublado|cubierto|lluvia ligera|lluvia|lluvia fuerte|nevada ligera|nieve|niebla|neblina|tormenta|lluvia dispersa cerca|llovizna ligera",
    "it": "sereno|soleggiato|parzialmente nuvoloso|nuvoloso|coperto|pioggia leggera|pioggia|pioggia forte|neve leggera|neve|nebbia|foschia|temporale|pioggia sparsa nelle vicinanze|pioviggine leggera",
    "pt": "limpo|ensolarado|parcialmente nublado|nublado|encoberto|chuva fraca|chuva|chuva forte|neve fraca|neve|nevoeiro|névoa|trovoada|chuva dispersa nas proximidades|chuvisco fraco",
    "nl": "helder|zonnig|half bewolkt|bewolkt|bedekt|lichte regen|regen|zware regen|lichte sneeuw|sneeuw|mist|nevel|onweer|lokaal regen in de buurt|lichte motregen",
}
_WEATHER = {lang: dict(zip(_WX_KEYS, txt.split("|"))) for lang, txt in _WX_TEXT.items()}
_WX_SENTENCE = {"de": "In {p} ist es {d} bei {c} Grad.", "fr": "À {p}, il fait {d}, {c} degrés.", "es": "En {p} está {d}, {c} grados.",
                "it": "A {p} è {d}, {c} gradi.", "pt": "Em {p} está {d}, {c} graus.", "nl": "In {p} is het {d}, {c} graden."}


def _dur(s: str, lang: str) -> str:
    def one(m):
        n, u = int(m.group(1)), m.group(2)
        sing, plur = _UNITS[lang][u]
        return f"{n} {sing if n == 1 else plur}"
    return re.sub(r"(\d+) (hour|minute|second)s?", one, s)


def _clock(s: str, lang: str) -> str:
    m = re.match(r"(\d{1,2}):(\d{2}) ([AP]M)", s)
    if not m:
        return s
    h = int(m.group(1)) % 12 + (12 if m.group(3) == "PM" else 0)
    hh, mm = h, m.group(2)
    return {"de": f"{hh}:{mm} Uhr", "fr": f"{hh} h {mm}", "es": f"{hh}:{mm}", "it": f"{hh}:{mm}", "pt": f"{hh}:{mm}", "nl": f"{hh}:{mm}"}[lang]


def _date(s: str, lang: str) -> str:
    m = re.match(r"(\w+), (\w+) (\d{1,2}), (\d{4})", s)
    if not m or m.group(1) not in _EN_DAYS or m.group(2) not in _EN_MONTHS:
        return s
    wd, mo = _WEEKDAYS[lang][_EN_DAYS.index(m.group(1))], _MONTHS[lang][_EN_MONTHS.index(m.group(2))]
    d, y = int(m.group(3)), m.group(4)
    return {"de": f"{wd}, {d}. {mo} {y}", "fr": f"{wd} {d} {mo} {y}", "es": f"{wd}, {d} de {mo} de {y}", "it": f"{wd} {d} {mo} {y}",
            "pt": f"{wd}, {d} de {mo} de {y}", "nl": f"{wd} {d} {mo} {y}"}[lang]


Fn = Callable[[re.Match, str], str]
Entry = Union[str, Fn]


def _t(**kw: Entry) -> Dict[str, Entry]:
    return kw


def _num(n: str, lang: str) -> str:
    return n.replace(",", ".") if lang in ("de", "es", "it", "pt", "nl") and False else n.replace(",", "")


_ONOFF = {"de": ("an", "aus"), "fr": ("activé", "désactivé"), "es": ("activado", "desactivado"), "it": ("attivo", "disattivato"),
          "pt": ("ativado", "desativado"), "nl": ("aan", "uit")}

# (English regex, {language: format string or function(match, lang)})
_B = [
    (r"Okay\.", _t(de="Okay.", fr="D'accord.", es="Vale.", it="Va bene.", pt="Certo.", nl="Oké.")),
    (r"Done\.", _t(de="Erledigt.", fr="C'est fait.", es="Hecho.", it="Fatto.", pt="Feito.", nl="Klaar.")),
    (r"Playing (?P<x>.+) on Spotify\.", _t(de="Spiele {x} auf Spotify.", fr="Je lance {x} sur Spotify.", es="Reproduciendo {x} en Spotify.",
                                           it="Riproduco {x} su Spotify.", pt="A tocar {x} no Spotify.", nl="Ik speel {x} op Spotify.")),
    (r"Playing (?P<x>.+)\.", _t(de="Spiele {x}.", fr="Je lance {x}.", es="Reproduciendo {x}.", it="Riproduco {x}.", pt="A tocar {x}.", nl="Ik speel {x}.")),
    (r"Nothing is playing\.", _t(de="Es läuft nichts.", fr="Rien n'est en lecture.", es="No se está reproduciendo nada.", it="Non sta suonando nulla.",
                                 pt="Nada está a tocar.", nl="Er speelt niets.")),
    (r"Muted\.", _t(de="Stumm geschaltet.", fr="Son coupé.", es="Silenciado.", it="Audio disattivato.", pt="Sem som.", nl="Gedempt.")),
    (r"Unmuted\.", _t(de="Ton ist wieder an.", fr="Son rétabli.", es="Sonido activado.", it="Audio attivato.", pt="Som ativado.", nl="Geluid aan.")),
    (r"Timer set for (?P<d>.+)\.", {l: (lambda m, lang, f=f: f.format(d=_dur(m.group("d"), lang))) for l, f in zip(L, [
        "Timer auf {d} gestellt.", "Minuteur réglé sur {d}.", "Temporizador de {d}.", "Timer impostato per {d}.", "Temporizador de {d}.", "Timer ingesteld op {d}."])}),
    (r"Your (?P<n>.+) timer is set for (?P<d>.+)\.", {l: (lambda m, lang, f=f: f.format(n=m.group("n"), d=_dur(m.group("d"), lang))) for l, f in zip(L, [
        "Dein {n}-Timer ist auf {d} gestellt.", "Ton minuteur {n} est réglé sur {d}.", "Tu temporizador de {n} está en {d}.",
        "Il timer {n} è impostato per {d}.", "O teu temporizador de {n} está em {d}.", "Je {n}-timer staat op {d}."])}),
    (r"Timer cancelled\.", _t(de="Timer abgebrochen.", fr="Minuteur annulé.", es="Temporizador cancelado.", it="Timer annullato.", pt="Temporizador cancelado.", nl="Timer geannuleerd.")),
    (r"Timers cancelled\.", _t(de="Timer abgebrochen.", fr="Minuteurs annulés.", es="Temporizadores cancelados.", it="Timer annullati.", pt="Temporizadores cancelados.", nl="Timers geannuleerd.")),
    (r"You have no timers running\.", _t(de="Es läuft kein Timer.", fr="Aucun minuteur en cours.", es="No hay temporizadores activos.", it="Nessun timer in corso.",
                                         pt="Não há temporizadores ativos.", nl="Er loopt geen timer.")),
    (r"It's (?P<t>\d{1,2}:\d{2} [AP]M)\.", {l: (lambda m, lang, f=f: f.format(t=_clock(m.group("t"), lang))) for l, f in zip(L, [
        "Es ist {t}.", "Il est {t}.", "Son las {t}.", "Sono le {t}.", "São {t}.", "Het is {t}."])}),
    (r"Today is (?P<d>.+)\.", {l: (lambda m, lang, f=f: f.format(d=_date(m.group("d"), lang))) for l, f in zip(L, [
        "Heute ist {d}.", "Nous sommes {d}.", "Hoy es {d}.", "Oggi è {d}.", "Hoje é {d}.", "Het is vandaag {d}."])}),
    (r"Your watch is at (?P<n>\d+) percent\.", _t(de="Deine Uhr hat {n} Prozent.", fr="Ta montre est à {n} pour cent.", es="Tu reloj está al {n} por ciento.",
                                                  it="Il tuo orologio è al {n} per cento.", pt="O teu relógio está a {n} por cento.", nl="Je horloge staat op {n} procent.")),
    (r"Battery is at (?P<n>\d+) percent\.", _t(de="Der Akku ist bei {n} Prozent.", fr="La batterie est à {n} pour cent.", es="La batería está al {n} por ciento.",
                                                it="La batteria è al {n} per cento.", pt="A bateria está a {n} por cento.", nl="De batterij staat op {n} procent.")),
    (r"Your heart rate is (?P<n>\d+)\.", _t(de="Dein Puls ist {n}.", fr="Ta fréquence cardiaque est de {n}.", es="Tu frecuencia cardíaca es {n}.",
                                            it="La tua frequenza cardiaca è {n}.", pt="A tua frequência cardíaca é {n}.", nl="Je hartslag is {n}.")),
    (r"You've taken (?P<n>[\d,]+) steps, (?P<p>\d+) percent of your goal\.", {l: (lambda m, lang, f=f: f.format(n=m.group("n").replace(",", ""), p=m.group("p"))) for l, f in zip(L, [
        "Du hast {n} Schritte gemacht, das sind {p} Prozent deines Ziels.", "Tu as fait {n} pas, soit {p} pour cent de ton objectif.",
        "Has dado {n} pasos, el {p} por ciento de tu objetivo.", "Hai fatto {n} passi, il {p} per cento del tuo obiettivo.",
        "Deste {n} passos, {p} por cento do teu objetivo.", "Je hebt {n} stappen gezet, {p} procent van je doel."])}),
    (r"You've taken (?P<n>[\d,]+) steps\.", {l: (lambda m, lang, f=f: f.format(n=m.group("n").replace(",", ""))) for l, f in zip(L, [
        "Du hast {n} Schritte gemacht.", "Tu as fait {n} pas.", "Has dado {n} pasos.", "Hai fatto {n} passi.", "Deste {n} passos.", "Je hebt {n} stappen gezet."])}),
    (r"Ringing your watch\.", _t(de="Deine Uhr klingelt.", fr="Ta montre sonne.", es="Tu reloj está sonando.", it="Il tuo orologio sta suonando.", pt="O teu relógio está a tocar.", nl="Je horloge gaat over.")),
    (r"Okay, stopped\.", _t(de="Okay, gestoppt.", fr="D'accord, arrêté.", es="Vale, detenido.", it="Va bene, fermato.", pt="Certo, parado.", nl="Oké, gestopt.")),
    (r"Opening (?P<x>.+)\.", _t(de="Öffne {x}.", fr="J'ouvre {x}.", es="Abriendo {x}.", it="Apro {x}.", pt="A abrir {x}.", nl="Ik open {x}.")),
    (r"Sent to (?P<x>.+)\.", _t(de="An {x} gesendet.", fr="Envoyé à {x}.", es="Enviado a {x}.", it="Inviato a {x}.", pt="Enviado a {x}.", nl="Verstuurd naar {x}.")),
    (r"Calling (?P<x>.+)\.", _t(de="Ich rufe {x} an.", fr="J'appelle {x}.", es="Llamando a {x}.", it="Chiamo {x}.", pt="A ligar a {x}.", nl="Ik bel {x}.")),
    (r"Got it, I'll remember that\.", _t(de="Verstanden, das merke ich mir.", fr="Compris, je m'en souviendrai.", es="Entendido, lo recordaré.", it="Capito, lo ricorderò.",
                                         pt="Entendido, vou lembrar-me disso.", nl="Begrepen, dat onthoud ik.")),
    (r"Okay, I won't run it\.", _t(de="Okay, ich führe es nicht aus.", fr="D'accord, je ne l'exécute pas.", es="Vale, no lo ejecuto.", it="Va bene, non lo eseguo.",
                                    pt="Certo, não o executo.", nl="Oké, ik voer het niet uit.")),
    (r"Heads\.", _t(de="Kopf.", fr="Pile.", es="Cara.", it="Testa.", pt="Cara.", nl="Kop.")),
    (r"Tails\.", _t(de="Zahl.", fr="Face.", es="Cruz.", it="Croce.", pt="Coroa.", nl="Munt.")),
    (r"Syncing your watch clock\.", _t(de="Ich synchronisiere die Uhrzeit deiner Uhr.", fr="Je synchronise l'heure de ta montre.", es="Sincronizando la hora de tu reloj.",
                                        it="Sincronizzo l'ora del tuo orologio.", pt="A sincronizar a hora do teu relógio.", nl="Ik synchroniseer de tijd van je horloge.")),
    (r"Syncing health data from your watch\.", _t(de="Ich lade die Gesundheitsdaten von deiner Uhr.", fr="Je récupère les données de santé de ta montre.",
                                                   es="Descargando los datos de salud de tu reloj.", it="Scarico i dati sulla salute dal tuo orologio.",
                                                   pt="A descarregar os dados de saúde do teu relógio.", nl="Ik haal de gezondheidsgegevens van je horloge op.")),
    (r"Dark mode is on\.", _t(de="Der dunkle Modus ist an.", fr="Le mode sombre est activé.", es="El modo oscuro está activado.", it="La modalità scura è attiva.",
                              pt="O modo escuro está ativado.", nl="De donkere modus staat aan.")),
    (r"Light mode is on\.", _t(de="Der helle Modus ist an.", fr="Le mode clair est activé.", es="El modo claro está activado.", it="La modalità chiara è attiva.",
                               pt="O modo claro está ativado.", nl="De lichte modus staat aan.")),
    (r"Wi-Fi is (?P<s>on|off)\.", {l: (lambda m, lang, f=f: f.format(s=_ONOFF[lang][m.group("s") == "off"])) for l, f in zip(L, [
        "WLAN ist {s}.", "Le Wi-Fi est {s}.", "El Wi-Fi está {s}.", "Il Wi-Fi è {s}.", "O Wi-Fi está {s}.", "Wifi staat {s}."])}),
]
# German also gets the weather (Celsius only), since that is what people there want to hear.
_W = r"In (?P<p>.+?) it's (?P<d>.+?)\s+and (?P<f>-?\d+) degrees Fahrenheit, (?P<c>-?\d+) Celsius\."


def translate(text: str, lang: str) -> Optional[str]:
    """Exact phrasebook translation of a skill reply, or None."""
    text = text.strip()
    m = re.fullmatch(_W, text)                                # weather: Celsius only, the condition in your language
    if m and lang in _WX_SENTENCE:
        desc = _WEATHER[lang].get(m.group("d").lower().strip(), m.group("d"))
        return _WX_SENTENCE[lang].format(p=m.group("p"), d=desc, c=m.group("c"))
    for pat, tr in _B:
        m = re.fullmatch(pat, text)
        if m and lang in tr:
            entry = tr[lang]
            return entry(m, lang) if callable(entry) else entry.format(**m.groupdict())
    return None
