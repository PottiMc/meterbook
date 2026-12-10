"""Texts of the reading reminders (Home Assistant notification and calendar file) in every UI language.

German and English are written by the project; the other languages are machine translations like
those of the user interface.
"""

from __future__ import annotations

from datetime import date

LANGS = ("de", "en", "fr", "it", "es", "pt", "pl", "sv", "da", "nb", "nl")

NOTIFICATION: dict[str, dict[str, str]] = {
    "de": {
        "title": "Zählerstände ablesen",
        "title_property": "Zählerstände ablesen – {property}",
        "intro": "Bitte ablesen:",
        "last": "zuletzt {date}",
        "never": "noch nie abgelesen",
        "fixed": "Stichtag {date}",
        "open": "Meterbook öffnen",
        "test_title": "Meterbook: Test der Erinnerung",
        "test_none": "Die Erinnerung kommt hier an. Zurzeit ist kein Zähler fällig.",
    },
    "en": {
        "title": "Time to read your meters",
        "title_property": "Time to read your meters – {property}",
        "intro": "Please read:",
        "last": "last {date}",
        "never": "never read",
        "fixed": "reading day {date}",
        "open": "Open Meterbook",
        "test_title": "Meterbook: reminder test",
        "test_none": "The reminder arrives here. No meter is due at the moment.",
    },
    "fr": {
        "title": "Relever les compteurs",
        "title_property": "Relever les compteurs – {property}",
        "intro": "À relever :",
        "last": "dernier relevé le {date}",
        "never": "jamais relevé",
        "fixed": "jour de relevé {date}",
        "open": "Ouvrir Meterbook",
        "test_title": "Meterbook : test du rappel",
        "test_none": "Le rappel arrive bien ici. Aucun compteur n’est à relever pour le moment.",
    },
    "it": {
        "title": "Leggere i contatori",
        "title_property": "Leggere i contatori – {property}",
        "intro": "Da leggere:",
        "last": "ultima lettura {date}",
        "never": "mai letto",
        "fixed": "data di lettura {date}",
        "open": "Apri Meterbook",
        "test_title": "Meterbook: prova del promemoria",
        "test_none": "Il promemoria arriva qui. Al momento nessun contatore è da leggere.",
    },
    "es": {
        "title": "Leer los contadores",
        "title_property": "Leer los contadores – {property}",
        "intro": "Por leer:",
        "last": "última lectura {date}",
        "never": "nunca leído",
        "fixed": "día de lectura {date}",
        "open": "Abrir Meterbook",
        "test_title": "Meterbook: prueba del recordatorio",
        "test_none": "El recordatorio llega aquí. Ahora mismo no hay ningún contador pendiente.",
    },
    "pt": {
        "title": "Ler os contadores",
        "title_property": "Ler os contadores – {property}",
        "intro": "Por ler:",
        "last": "última leitura {date}",
        "never": "nunca lido",
        "fixed": "dia de leitura {date}",
        "open": "Abrir o Meterbook",
        "test_title": "Meterbook: teste do lembrete",
        "test_none": "O lembrete chega aqui. De momento não há nenhum contador por ler.",
    },
    "pl": {
        "title": "Odczytaj liczniki",
        "title_property": "Odczytaj liczniki – {property}",
        "intro": "Do odczytu:",
        "last": "ostatnio {date}",
        "never": "jeszcze nie odczytano",
        "fixed": "dzień odczytu {date}",
        "open": "Otwórz Meterbook",
        "test_title": "Meterbook: test przypomnienia",
        "test_none": "Przypomnienie dociera tutaj. Obecnie żaden licznik nie wymaga odczytu.",
    },
    "sv": {
        "title": "Dags att läsa av mätarna",
        "title_property": "Dags att läsa av mätarna – {property}",
        "intro": "Läs av:",
        "last": "senast {date}",
        "never": "aldrig avläst",
        "fixed": "avläsningsdag {date}",
        "open": "Öppna Meterbook",
        "test_title": "Meterbook: test av påminnelsen",
        "test_none": "Påminnelsen kommer fram hit. Just nu behöver ingen mätare läsas av.",
    },
    "da": {
        "title": "Tid til at aflæse målerne",
        "title_property": "Tid til at aflæse målerne – {property}",
        "intro": "Aflæs:",
        "last": "senest {date}",
        "never": "aldrig aflæst",
        "fixed": "aflæsningsdag {date}",
        "open": "Åbn Meterbook",
        "test_title": "Meterbook: test af påmindelsen",
        "test_none": "Påmindelsen kommer frem her. Lige nu skal ingen måler aflæses.",
    },
    "nb": {
        "title": "Tid for å lese av målerne",
        "title_property": "Tid for å lese av målerne – {property}",
        "intro": "Les av:",
        "last": "sist {date}",
        "never": "aldri avlest",
        "fixed": "avlesningsdag {date}",
        "open": "Åpne Meterbook",
        "test_title": "Meterbook: test av påminnelsen",
        "test_none": "Påminnelsen kommer fram hit. Akkurat nå skal ingen måler leses av.",
    },
    "nl": {
        "title": "Meterstanden opnemen",
        "title_property": "Meterstanden opnemen – {property}",
        "intro": "Graag opnemen:",
        "last": "laatst {date}",
        "never": "nog nooit opgenomen",
        "fixed": "peildatum {date}",
        "open": "Meterbook openen",
        "test_title": "Meterbook: test van de herinnering",
        "test_none": "De herinnering komt hier aan. Er hoeft op dit moment geen meter te worden opgenomen.",
    },
}

CALENDAR: dict[str, dict[str, str]] = {
    "de": {
        "calendar": "Meterbook – Ablesetermine",
        "read": "Zähler ablesen: {name}",
        "every": "Ablesen alle {days} Tage.",
        "fixed": "Stichtag für die Ablesung.",
        "last": "Zuletzt abgelesen am {date}.",
        "never": "Noch nie abgelesen.",
    },
    "en": {
        "calendar": "Meterbook – reading dates",
        "read": "Read meter: {name}",
        "every": "Read every {days} days.",
        "fixed": "Fixed reading day.",
        "last": "Last read on {date}.",
        "never": "Never read so far.",
    },
    "fr": {
        "calendar": "Meterbook – dates de relevé",
        "read": "Relever le compteur : {name}",
        "every": "Relever tous les {days} jours.",
        "fixed": "Jour de relevé fixe.",
        "last": "Dernier relevé le {date}.",
        "never": "Jamais relevé jusqu’à présent.",
    },
    "it": {
        "calendar": "Meterbook – date di lettura",
        "read": "Leggere il contatore: {name}",
        "every": "Leggere ogni {days} giorni.",
        "fixed": "Data di lettura fissa.",
        "last": "Ultima lettura il {date}.",
        "never": "Mai letto finora.",
    },
    "es": {
        "calendar": "Meterbook – fechas de lectura",
        "read": "Leer el contador: {name}",
        "every": "Leer cada {days} días.",
        "fixed": "Día de lectura fijo.",
        "last": "Última lectura el {date}.",
        "never": "Nunca leído hasta ahora.",
    },
    "pt": {
        "calendar": "Meterbook – datas de leitura",
        "read": "Ler o contador: {name}",
        "every": "Ler a cada {days} dias.",
        "fixed": "Dia de leitura fixo.",
        "last": "Última leitura a {date}.",
        "never": "Ainda nunca lido.",
    },
    "pl": {
        "calendar": "Meterbook – terminy odczytów",
        "read": "Odczytaj licznik: {name}",
        "every": "Odczyt co {days} dni.",
        "fixed": "Stały dzień odczytu.",
        "last": "Ostatni odczyt: {date}.",
        "never": "Jeszcze nie odczytano.",
    },
    "sv": {
        "calendar": "Meterbook – avläsningsdagar",
        "read": "Läs av mätare: {name}",
        "every": "Läs av med {days} dagars mellanrum.",
        "fixed": "Fast avläsningsdag.",
        "last": "Senast avläst {date}.",
        "never": "Aldrig avläst hittills.",
    },
    "da": {
        "calendar": "Meterbook – aflæsningsdatoer",
        "read": "Aflæs måler: {name}",
        "every": "Aflæs med {days} dages mellemrum.",
        "fixed": "Fast aflæsningsdag.",
        "last": "Senest aflæst {date}.",
        "never": "Aldrig aflæst indtil nu.",
    },
    "nb": {
        "calendar": "Meterbook – avlesningsdatoer",
        "read": "Les av måler: {name}",
        "every": "Les av med {days} dagers mellomrom.",
        "fixed": "Fast avlesningsdag.",
        "last": "Sist avlest {date}.",
        "never": "Aldri avlest til nå.",
    },
    "nl": {
        "calendar": "Meterbook – opnamedata",
        "read": "Meter opnemen: {name}",
        "every": "Opnemen om de {days} dagen.",
        "fixed": "Vaste peildatum.",
        "last": "Laatst opgenomen op {date}.",
        "never": "Nog nooit opgenomen.",
    },
}

_DATE_FORMATS = {
    "de": "%d.%m.%Y", "fr": "%d/%m/%Y", "it": "%d/%m/%Y", "es": "%d/%m/%Y", "pt": "%d/%m/%Y", "pl": "%d.%m.%Y",
    "sv": "%Y-%m-%d", "da": "%d.%m.%Y", "nb": "%d.%m.%Y", "nl": "%d-%m-%Y",
}
# English: the country decides; without one the unambiguous ISO date
_ENGLISH_DATES = {"US": "%m/%d/%Y", "GB": "%d/%m/%Y", "IE": "%d/%m/%Y", "AU": "%d/%m/%Y", "CA": "%Y-%m-%d"}


def language(code: str | None) -> str:
    """Supported language for a language tag (``de-AT`` → de, ``no``/``nn`` → nb); English otherwise."""
    base = (code or "").replace("_", "-").split("-")[0].lower()
    if base in ("no", "nn"):
        base = "nb"
    return base if base in LANGS else "en"


def fmt_date(day: date, lang: str, country: str | None = None) -> str:
    if lang == "en":
        return day.strftime(_ENGLISH_DATES.get((country or "").upper(), "%Y-%m-%d"))
    return day.strftime(_DATE_FORMATS.get(lang, "%Y-%m-%d"))
