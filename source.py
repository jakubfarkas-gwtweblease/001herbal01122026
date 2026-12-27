"""Read the regional free feed, then open the full text of every new listing."""
import datetime as dt
import re
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit, parse_qs
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import requests

from rules import free, norm

ZONE = ZoneInfo("Europe/Bratislava")
BASE = "https://www.bazos.sk/search.php"
AREA = {"hlokalita":"81105", "humkreis":"15", "cenaod":"0", "cenado":"0"}
QUERY = {**AREA, "hledat":"", "rubriky":"www", "Submit":"Hľadať"}


def now():
    return dt.datetime.now(ZONE)


def posted(value):
    m = re.search(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})", value)
    if m:
        try:
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            pass
    return None


def allowed(url):
    p = urlsplit(url)
    host = p.hostname or ""
    return (p.scheme == "https" and not p.username and not p.password
            and p.netloc == host and (host == "bazos.sk" or host.endswith(".bazos.sk")))


def text(node, selector):
    part = node.select_one(selector)
    return part.get_text(" ", strip=True) if part else ""


class SourceError(Exception):
    def __init__(self, message, delay=0):
        self.delay = delay
        super().__init__(message)


def retry_after(value, fallback):
    try:
        return max(fallback, int(value))
    except (ValueError,TypeError):
        try:
            return max(fallback, int(parsedate_to_datetime(value).timestamp()-time.time())+1)
        except (ValueError,TypeError,AttributeError,OverflowError):
            return fallback


@dataclass(frozen=True)
class Card:
    id: str
    url: str
    title: str
    preview: str
    location: str
    day: dt.date

    @property
    def signature(self):
        return self.title, self.preview, self.day


def parse_page(soup, day, page=1):
    for name, value in AREA.items():
        field = soup.select_one(f'input[name="{name}"]')
        if not field or field.get("value") != value:
            raise SourceError("area or price filter missing")
    rows = soup.select(".inzeraty")
    if not rows:
        raise SourceError("empty results or markup changed")
    cards, dates, past = [], 0, False
    for row in rows:
        stamp = text(row, ".velikost10, .datum")
        when = posted(stamp)
        if not when:
            continue
        dates += 1
        if when < day and "top" not in stamp.lower():
            past = True
        if when != day or not free(text(row, ".inzeratycena, .cena")):
            continue
        a = row.select_one("h2 a[href*='/inzerat/']")
        if not a:
            continue
        url = urljoin(BASE, a["href"])
        m = re.fullmatch(r"/inzerat/(\d+)/[^/]*", urlsplit(url).path)
        if not m or not allowed(url):
            continue
        cards.append(Card(str(int(m[1])), url, a.get_text(" ", strip=True),
                          text(row, ".popis, .inzeratypopis"), text(row, ".inzeratylok"), day))
    if not dates or not soup.select_one(".inzeraty .inzeratycena, .inzeraty .cena"):
        raise SourceError("unrecognized search results")
    if not past:
        for a in soup.select("a[href]"):
            if a.get_text(strip=True) != str(page+1):
                continue
            url = urljoin(BASE, a["href"])
            p = urlsplit(url)
            fields = parse_qs(p.query)
            if (p.hostname == "www.bazos.sk" and p.path == "/search.php" and allowed(url)
                    and all(fields.get(k) == [v] for k,v in AREA.items())
                    and fields.get("crz", [""])[0].isdigit()):
                return cards, url
    return cards, None


def parse_detail(soup, card):
    desc = soup.select_one(".popisdetail, [itemprop=description]")
    if desc is None:
        raise SourceError("full description unavailable")
    return text(soup, "h1") or card.title, desc.get_text("\n", strip=True)


class Source:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent":"Mozilla/5.0", "Accept-Language":"sk-SK,sk;q=0.9"})
        self.last = 0

    def get(self, url, params=None, detail=False):
        if not allowed(url):
            raise SourceError("invalid link")
        time.sleep(max(0, 1 - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        try:
            res = self.session.get(url, params=params, timeout=(4,8), allow_redirects=False)
        except requests.RequestException:
            raise SourceError("source connection failed") from None
        if detail and res.status_code in (404,410):
            return None
        if res.status_code != 200:
            delay = {429:90, 503:60, 403:300}.get(res.status_code, 0)
            raise SourceError(f"source HTTP {res.status_code}", retry_after(res.headers.get("Retry-After"), delay))
        soup = BeautifulSoup(res.content, "html.parser", from_encoding="utf-8")
        if "bazos" not in norm(text(soup, "title")):
            raise SourceError("unexpected page",60)
        return soup

    def listings(self, day):
        url, result, visited = BASE, {}, set()
        while url:
            if url in visited or len(visited) >= 20:
                raise SourceError("unexpected pagination")
            visited.add(url)
            rows, url = parse_page(self.get(url, QUERY if url == BASE else None), day, len(visited))
            for card in rows:
                result.setdefault(card.id,card)
        return result

    def detail(self, card):
        soup = self.get(card.url, detail=True)
        return parse_detail(soup, card) if soup is not None else None
