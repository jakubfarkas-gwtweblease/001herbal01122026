"""Výber pre Darujem BA. Jedna ponuka má vždy najviac jednu značku."""
import re

from rules import APPLE_RE, BIKE_RE, IRRELEVANT, WANTED, matches as hyper, norm

# Konkrétny predmet má prednosť pred všeobecnými výrazmi o stave.
# norm() mení pomlčky a interpunkciu na medzery a odstraňuje diakritiku.
GROUPS = (
    ("Garmin", r"garmin(?:u|om|y|ov|ka|ky|iek)?"),
    ("GoPro", r"go ?pro(?:[0-9]{1,2}|hero[0-9]{0,2})?"),
    ("LEGO", r"lego(?:m|v[ayeiou]|[0-9]+)?|duplo|technic|ninjago"),
    ("Playmobil", r"play ?mobil(?:u|om)?"),
    ("Magnetická stavebnica", r"magna ?tiles?|connetix|magnetick\w* (?:\w+ ){0,2}stavebnic\w*"),
    ("Stavebnice", r"sta[vc]ebnic\w*"),
    ("BRIO", r"brio"),
    ("Vláčiky", r"vlak(?:y|ov|om|u|och|mi)?|vlacik\w*|vlacikova drah\w*|vlaciko drah\w*|"
                r"dreven\w* (?:\w+ ){0,2}zeleznic\w*|kolajnic\w*"),
    ("Schleich", r"schleich"),
    ("Montessori", r"montessori"),
    ("Motorika", r"motorick\w*"),
    ("Látkové plienky", r"latkov\w* (?:\w+ ){0,2}plien\w*|plien\w* (?:\w+ ){0,2}latkov\w*"),
    ("Učiaca veža", r"uciac\w* (?:\w+ ){0,2}vez(?:a|e|i|u|ou|iam|ach|ami|ick\w*)"),
    ("Multifunkčné", r"multifunkcn\w*"),
    ("Originálne balenie", r"originaln\w* balen(?:ie|ia|i|im|iach|iam|iami)"),
    ("Nepoužité", r"nepouzit(?:[aeyu]|om|ym|ych|ej|emu|ou|eho|ymi)"),
    ("Nerozbalené", r"nerozbalen(?:[aeyu]|om|ym|ych|ej|emu|ou|eho|ymi)"),
    ("Zabalené", r"zabalen(?:[aeyu]|om|ym|ych|ej|emu|ou|eho|ymi)"),
    ("Nenosené", r"nenosen(?:[aeyu]|om|ym|ych|ej|emu|ou|eho|ymi)"),
    ("Nové", r"novy|nova|nove"),
    ("Nevyužijem", r"nevyuzijem(?:e)?"),
    ("Posuniem", r"posuniem(?:e)?"),
)
PATTERNS = [(label, re.compile(r"\b(?:" + pattern + r")\b")) for label, pattern in GROUPS]

# Samotný názov obce ani mestská časť nie sú informáciou o stave predmetu.
PLACE = re.compile(r"\b(?:nove mesto(?: nad vahom)?|nove zamky|nova ves|nova dedinka|novy svet|novy most|novy rok)\b")


def select(title, description):
    """Apple a bicykle patria do HYPER aj pri zhode s viacerými slovami."""
    title, description = title or "", description or ""
    t, body = norm(title), norm(description)
    if hyper(title, description):
        return None
    # Ani samostatné doplnky typu „nový kryt na iPhone“ neposielame cez všeobecné slová.
    combined = IRRELEVANT.sub(" ", t + " " + body)
    if APPLE_RE.search(combined) or BIKE_RE.search(combined):
        return None
    if WANTED.search(t) or WANTED.search(body):
        return None
    fields = (PLACE.sub(" ", t), PLACE.sub(" ", body))
    for label, pattern in PATTERNS:
        if any(pattern.search(field) for field in fields):
            return label
    return None
