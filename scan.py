import base64
import datetime as dt
import json
import logging
import os
import random
import re
import time
import unicodedata
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

WORDS = [
    'vianocny', 'vianoc', 'vianocne', 'novorocne', 'ozdoby', 'kacer',
    'donald', 'mickey', 'micky', 'ducktales', 'disney', 'egmont', 'simpson',
    'komiks', 'komix', 'gigant', 'boby', 'bobi', 'sanky', 'sane', 'stromcek',
    'strom', 'vianocny strom', 'vanocni strom', 'umely strom',
    'umelohmotny strom', 'plastovy strom', 'lego', 'stavebnica',
    'stavebnice', 'duplo', 'ninjago', 'casopis', 'kacer donald', 'ikea',
    'vanocni', 'vanoce', 'svetielka', 'betlehem', 'girlanda',
]
TZ = ZoneInfo('Europe/Bratislava')
RUNTIME = 3 * 3600 + 55 * 60
BASE = 'https://www.bazos.sk'
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')


def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text.lower())
                   if not unicodedata.combining(c))


def free(text):
    text = norm(text).strip()
    return (not text or any(w in text for w in ('zadarmo', 'zdarma', 'darujem', 'za odvoz'))
            or bool(re.fullmatch(r'0+(?:[.,]0+)?\s*(?:eur|€)?', text)))


def date(text):
    m = re.search(r'(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})', text)
    if not m:
        return None
    try:
        return dt.date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def allowed_url(url):
    p = urlparse(url)
    return p.scheme == 'https' and (p.hostname == 'bazos.sk' or (p.hostname or '').endswith('.bazos.sk'))


class State:
    def __init__(self):
        self.api = requests.Session()
        self.api.headers.update({'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                                 'Accept': 'application/vnd.github+json',
                                 'X-GitHub-Api-Version': '2022-11-28'})
        self.url = 'https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY'] + '/contents/state.json'
        r = self.api.get(self.url, params={'ref': 'main'}, timeout=20)
        r.raise_for_status()
        body = r.json()
        self.sha = body['sha']
        self.data = json.loads(base64.b64decode(body['content']))
        if not isinstance(self.data.get('sent'), dict) or not isinstance(self.data.get('pending'), dict):
            raise ValueError('Invalid state')

    def save(self):
        content = base64.b64encode(json.dumps(self.data, ensure_ascii=False).encode()).decode()
        # A retry checks the remote contents first, including ambiguous PUT timeouts.
        for attempt in range(3):
            try:
                current = self.api.get(self.url, params={'ref': 'main'}, timeout=20)
                current.raise_for_status()
                body = current.json()
                if json.loads(base64.b64decode(body['content'])) == self.data:
                    self.sha = body['sha']
                    return
                if body['sha'] != self.sha:
                    raise RuntimeError('State changed externally; stopping to protect delivery history')
                r = self.api.put(self.url, json={'message': 'Update state', 'branch': 'main',
                                    'sha': self.sha, 'content': content}, timeout=20)
                r.raise_for_status()
                self.sha = r.json()['content']['sha']
                return
            except requests.RequestException:
                if attempt == 2:
                    raise RuntimeError('State persistence failed') from None
                time.sleep(3 * (attempt + 1))


def html(session, url, params=None):
    if not allowed_url(url):
        raise ValueError('Invalid listing URL')
    for attempt in range(3):
        try:
            r = session.get(url, params=params, timeout=15)
            r.raise_for_status()
            r.encoding = 'utf-8'
            soup = BeautifulSoup(r.text, 'html.parser')
            if not soup.title or 'bazo' not in norm(soup.title.get_text()):
                raise ValueError('Unexpected page')
            return soup
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise RuntimeError('Page unavailable') from None
            time.sleep((3, 8)[attempt])


def messages(title, description, price, posted, found, link, location):
    text = (f'BAZOŠ vianočný 🎄🎄🎅🏿💵💦\n\nNázov\n{title}\n\n'
            f'Celý popis inzerátu\n{description}\n\nCena\n{price}\n\n'
            f'Dátum pridania\n{posted:%d.%m.%Y}\n\nČas a dátum nájdenia\n'
            f'{found:%H:%M:%S} {found.day}.{found.month}.{found.year}\n\n'
            + (f'Lokalita\n{location}\n\n' if location else '') + f'Link\n{link}')
    # 1,800 code points also fit Telegram's limit with supplementary Unicode.
    return [text[i:i + 1800] for i in range(0, len(text), 1800)]


def deliver(session, state, ad_id):
    item = state.data['pending'][ad_id]
    if date(item['posted']) != dt.datetime.now(TZ).date():
        del state.data['pending'][ad_id]
        state.save()
        return
    for index in range(item['next'], len(item['parts'])):
        try:
            r = session.post('https://api.telegram.org/bot' + os.environ['TELEGRAM_TOKEN'] + '/sendMessage',
                             json={'chat_id': os.environ['CHAT_ID'], 'text': item['parts'][index]}, timeout=20)
            if r.status_code == 429:
                time.sleep(min(r.json().get('parameters', {}).get('retry_after', 30), 60))
                return
            if r.status_code != 200 or not r.json().get('ok'):
                logging.warning('Delivery unavailable (HTTP %s)', r.status_code)
                return
        except (requests.RequestException, ValueError):
            logging.warning('Delivery unavailable')
            return
        item['next'] = index + 1
        state.save()
        time.sleep(1)
    state.data['sent'][ad_id] = item['posted']
    del state.data['pending'][ad_id]
    state.save()
    logging.info('Delivered listing %s', ad_id)


def scan(session, state, deadline):
    success = 0
    for word in WORDS:
        if time.monotonic() >= deadline:
            break
        try:
            soup = html(session, BASE + '/search.php', {'hledat': word, 'rubriky': 'www',
                        'hlokalita': '81105', 'humkreis': '15', 'cenaod': '0', 'cenado': '0'})
            success += 1
        except RuntimeError:
            logging.warning('Search unavailable: %s', word)
            time.sleep(min(30, max(0, deadline - time.monotonic())))
            continue
        for ad in soup.select('.inzeraty'):
            if time.monotonic() >= deadline:
                break
            a = ad.select_one('h2 a')
            if not a:
                continue
            link = urljoin(BASE, a.get('href', ''))
            m = re.search(r'/inzerat/(\d+)/', link)
            if not m or not allowed_url(link):
                continue
            ad_id = m[1]
            if ad_id in state.data['sent'] or ad_id in state.data['pending']:
                continue
            p = ad.select_one('.inzeratycena')
            price = p.get_text(' ', strip=True) if p else ''
            if not free(price):
                continue
            d = ad.select_one('.velikost10')
            posted = date(d.get_text(' ', strip=True) if d else '')
            if posted != dt.datetime.now(TZ).date():
                continue
            found = dt.datetime.now(TZ)
            try:
                detail = html(session, link)
            except RuntimeError:
                continue
            desc = detail.select_one('.popisdetail')
            if desc is None:
                logging.warning('Description unavailable: %s', ad_id)
                continue
            h = detail.select_one('h1')
            location = ad.select_one('.inzeratylok')
            parts = messages(h.get_text(' ', strip=True) if h else a.get_text(' ', strip=True),
                             desc.get_text('\n', strip=True), price or 'Neuvedená', posted, found,
                             link, location.get_text(' ', strip=True) if location else '')
            state.data['pending'][ad_id] = {'parts': parts, 'next': 0, 'posted': posted.strftime('%d.%m.%Y')}
            state.save()
            deliver(session, state, ad_id)
            time.sleep(1)
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    return success


def main():
    for key in ('TELEGRAM_TOKEN', 'CHAT_ID', 'GH_TOKEN', 'GITHUB_REPOSITORY'):
        if not os.environ.get(key):
            raise RuntimeError('Missing configuration: ' + key)
    state = State()
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'sk-SK,sk;q=0.9'})
    deadline = time.monotonic() + RUNTIME
    logging.info('Started; %s queries; duration 235 minutes', len(WORDS))
    while time.monotonic() < deadline:
        for ad_id in list(state.data['pending']):
            if time.monotonic() >= deadline:
                break
            deliver(session, state, ad_id)
        ok = scan(session, state, deadline)
        pause = random.uniform(30, 40) if ok else 300
        time.sleep(min(pause, max(0, deadline - time.monotonic())))
    state.save()
    logging.info('Finished')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Exception strings from HTTP libraries may contain authentication URLs.
        logging.error('Stopped due to configuration or persistence failure')
        raise SystemExit(1) from None
