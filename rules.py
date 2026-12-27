"""Lokálne filtre nad celým názvom aj popisom. Bazoš sa pýta iba na oblasť a cenu."""
import re
import unicodedata


def norm(text):
    text = unicodedata.normalize("NFKD", text or "").casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def free(price):
    p = " ".join((price or "").lower().split())
    return bool(re.fullmatch(r"(?:zadarmo|zdarma|darujem|za odvoz|0+(?:[,.]0+)?)(?:\s*(?:eur|€))?", p))


# Exact product names and common Slovak inflections/spelling variants.
APPLE = (
    r"(?:i ?phone?|ajfon|ifon|ipone|iphione)(?:y|ov|u|om|e)?(?: ?(?:xsmax|xs|xr|x|se|\d{1,2}(?:s|c|se|promax|pro|max|plus|mini|e)?))?",
    r"(?:i ?pad|iped|i ?pod)(?:y|u|om|ov|e|pro|air|mini|touch)?(?: ?\d{1,2})?",
    r"(?:mac ?book|macbok|mekbuk)(?:air|pro|y|u|om|ov|a)?",
    r"i ?mac(?:u|y|om|ov)?|mac ?(?:mini|pro|studio|os)|macintosh|mac(?: m[1-9])?",
    r"(?:apple ?watch|i ?watch)(?:se|ultra)?(?: ?\d{1,2})?",
    r"air ?pod(?:s|y|ov|mi)?(?:pro|max)?(?: ?[1-4])?",
    r"apple ?tv|home ?pod(?:mini)?|air ?tag(?:s|y|ov|om)?|(?:apple )?vision ?pro",
    r"(?:apple )?(?:studio display|pro display xdr)|apple ?pencil|magic (?:mouse|keyboard|trackpad)|air ?port (?:express|extreme)|apple",
)
BIKE = (
    r"(?:e ?|elektro ?|dvoj)?(?:bicyk|bicik|bycik|bycyk)(?:el|l|le|la|lu|li|lom|lov|lami|loch|ik|lik|lika|liky|elky|likov|liku|likom)",
    r"bickel|bicikl|bycikel|bicykelik(?:y|ov)?|bajk(?:y|u|om|ov)?|elektrobajk|bicygl(?:e|y)?",
    r"(?:e ?|elektro ?|mountain ?|city ?|road ?|gravel ?|fat ?|trekking ?)?bike(?:s|y|u|om|ov)?",
    r"mtb|bmx|gravel(?:ak)?|cestak|horsak|horsky bicykel|celoodpruzeny bicykel|cyklokros|skladaci bicykel",
)
# A brand on its own (e.g. Trek, Cube) may be a car, bag or toy.
BIKE_BRANDS = r"(?:trek|cube|specialized|giant|kellys|merida|ctm|scott|canyon|rockrider|author)"
BIKE_SPECS = r"(?:velkost ramu|prevodov|velkost kolies|[12]\d palcov|odpruzena vidlica|horsky|cestny|trekingovy)"


def wordset(parts):
    return re.compile(r"\b(?:" + "|".join(parts) + r")\b")


APPLE_RE = wordset(APPLE)
BIKE_RE = wordset(BIKE)
BRAND = wordset((BIKE_BRANDS,))
SPEC = wordset((BIKE_SPECS,))
PART = wordset((
    r"obal\w*|kryt\w*|puzdr\w*|case|skl[oa]|foli\w*|ochrann\w*|krabic\w*|skatulk\w*",
    r"kabel\w*|kabl\w*|nabijack\w*|charger|adapter\w*|dock|drziak\w*|stojan\w*",
    r"task[ayu]|kosik\w*|nosic\w*|blatnik\w*|sedl[oa]|pedal\w*|retaz\w*|dus[aeu]|plast[eoy]?",
    r"prilb\w*|helm\w*|pump[auy]|svetl[oa]|zamok|zamky|remien\w*|naram\w*|pasik\w*",
    r"klucenk\w*|displej\w*|display|baterk\w*|bateri\w*|ram|ramy|riadidla|koles[oa]|pneumatik\w*",
    r"brzd\w*|kotuc\w*|vidlic\w*|sedack\w*|stupack\w*|diel\w*|suciastk\w*|prislusenstvo",
    r"klavesnic\w*|mys|sluchadlov\w*|tvrdene sklo",
))
WANTED = re.compile(r"^(?:(?:prosim|dobry den) )?(?:kupim|zhanam|hladam|prijmem|vezmem|daruje niekto|kto daruje|vymenim)\b")
IRRELEVANT = wordset((r"apple (?:pay|music|store|id|carplay|juice|pie)|big apple|mac adresa|mac address|mac kozmetika|mac make up|iphone styl|stacionarn\w* bicykel|fitness bike|dirt bike|pit bike|motor bike",))
COMPAT = re.compile(r"\b(?:pre|na|ku|k|z|zo|pod|od|do|vhodn\w* pre|kompatibiln\w* s)\s*$")
BUNDLE = wordset((r"obe|oboje|oba|obidv\w*|obidva|obaja|aj s|vratane|spolu s|spolu aj|sucastou je aj",))
OFFER = re.compile(r"\b(?:darujem|prenecham|posuniem|ponukam|pridam|venujem|dam|odovzdam|aj|a|plus|samotn\w*|vratane)(?: \w+){0,3} $")
EXPLICIT_PART = re.compile(r"\b(?:iba|len|samotn\w*) (?:obal\w*|kryt\w*|puzdr\w*|sklo|krabic\w*|ram|koles\w*|diel\w*)\b")
MODEL = re.compile(r"^(?:(?:pro|max|plus|mini|ultra|air|se|xs|xr|x|\d+(?:gb|tb|s|pro)?) )*$")


def matches(title, description):
    """Prefer recall. Reject standalone parts only when there is clear evidence."""
    t, body = norm(title.replace("+"," a ")), norm(description.replace("+"," a "))
    combined = t + " " + body
    if (WANTED.search(t) or WANTED.search(body)) and not re.search(
            r"\b(?:darujem|posuniem|venujem|kto si vezme|kto si zoberie)\b", combined):
        return None
    for label, pattern in (("Apple", APPLE_RE), ("Bicykel", BIKE_RE)):
        other = IRRELEVANT.sub(" ", combined)
        if not pattern.search(other):
            continue
        if BUNDLE.search(combined) or re.search(
                r"\b(?:(?:obal|kryt|pumpa|prilba) (?:a|plus) |(?:a|aj|plus) (?:mobil|telefon|bicykel|iphone)\b|"
                r"(?:telefon|mobil|bicykel) (?:je )?(?:funguje|funkcn\w*|pojazdn\w*)|"
                r"(?:brzdy|kolesa|displej) (?:su |je )?(?:ok|rozbit\w*|funkcn\w*|\d+))", combined):
            return label
        if (EXPLICIT_PART.search(combined) or re.search(
                r"\b(?:bez telefonu|telefon nie je sucastou|bicykel nie je sucastou|bez bicykla)\b", combined)):
            continue
        for field in (t, body):
            field = IRRELEVANT.sub(" ", field)
            for hit in pattern.finditer(field):
                before, after = field[:hit.start()], field[hit.end():].lstrip()
                # "darujem obal na iPhone" vs "darujem iPhone s obalom".
                prefix = list(PART.finditer(before))
                if prefix:
                    tail = before[prefix[-1].end():].lstrip()
                    if COMPAT.search(before) or not OFFER.search(tail):
                        continue
                if COMPAT.search(before) and PART.search(t):
                    continue
                if not before and field != t and PART.search(t) and not re.search(
                        r"\b(?:darujem|pridam|posuniem|venujem|funguje|funkcn\w*|odblokovan\w*)\b", after):
                    continue
                trailing = PART.search(after)
                if trailing and not after.startswith("plus ") and MODEL.fullmatch(after[:trailing.start()]):
                    continue
                return label
    if BRAND.search(combined) and SPEC.search(combined) and not PART.search(t):
        return "Bicykel"
    return None
