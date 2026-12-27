"""Návrh na kontrolu pred zapnutím. Prepínače nemenia nastavenia HYPER."""
import re
from rules import matches as products, norm, WANTED

# Ak sa v oboch chatoch nemá objaviť rovnaký výrobok, nastaviť na False.
INCLUDE_HYPER = True

# Spracúva sa celý názov aj úplný popis lokálne. Jeden inzerát má jeden výsledok.
GROUPS = (
    ("Kolobežka", r"e ?kolobez(?:k|o)\w*|elektro ?kolobez\w*|elektrick\w* kolobez\w*|e ?scooter\w*"),
    ("Vláčiky", r"vlak(?:y|ov|om|u|och|mi)?|vlacik\w*|vlakova draha"),
    ("Stavebnice", r"sta[vc]ebnic\w*|lego"),
    ("Schleich", r"schleich"),
    ("Montessori", r"montessori"),
    ("Motorika", r"motorick\w*"),
    ("Plienky", r"latkov\w* (?:\w+ ){0,2}plien\w*|plien\w* (?:\w+ ){0,2}latkov\w*"),
    ("Učiaca veža", r"uciac\w* (?:\w+ ){0,2}vez(?:a|e|i|u|ou|iam|ach|ami|ick\w*)|uciac\w* vezi"),
    ("Multifunkčné", r"multifunkcn\w*"),
    ("Nevyužijem", r"nevyuzijem(?:e)?"),
    ("Posuniem", r"posuniem(?:e)?"),
    ("Nové", r"novy|nova|nove"),
)
COMPILED = [(label,re.compile(r"\b(?:"+pattern+r")\b")) for label,pattern in GROUPS]

# Samotný názov obce ani mestská časť nie sú informáciou o stave predmetu.
PLACE = re.compile(r"\b(?:nove mesto(?: nad vahom)?|nove zamky|nova ves|nova dedinka|novy svet|novy most|novy rok)\b")


def select(title, description, include_hyper=INCLUDE_HYPER):
    t, body = norm(title), norm(description)
    category = products(title,description)
    if category:
        return category if include_hyper else None
    if WANTED.search(t) or WANTED.search(body):
        return None
    fields = (PLACE.sub(" ",t), PLACE.sub(" ",body))
    for label,pattern in COMPILED:
        if any(pattern.search(field) for field in fields):
            return label
    return None
