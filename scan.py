"""Darujem BA. Run with --probe for read-only diagnostics. Sending requires --live."""
import argparse
import datetime as dt
import logging
import time

from delivery import Delivery, StorageFailure
from vyber import select as matches
from source import Source, SourceError, now

LOG = logging.getLogger("scan")
INTERVAL = 25
REFRESH = 1800


def message(card, title, description, label, found):
    header = f"🎁 DARUJEM BA · {label} · ZADARMO\n\n{title[:240]}\n\n"
    footer = f"\n\n{card.location[:100]}\n🕒 Nájdené {found:%H:%M:%S}\n{card.url}"
    # Telegram counts UTF-16 units. Always keep the link in the same alert.
    size = 4096 - len((header+footer).encode("utf-16-le"))//2
    raw = description.encode("utf-16-le")
    if len(raw) > size*2:
        description = raw[:max(0,size-1)*2].decode("utf-16-le", errors="ignore") + "…"
    return header + description + footer


def duration(start):
    # External dispatch at local 00/04/08/12/16/20. Serialize jobs at the
    # workflow level. A mid-cycle deployment hands over at the next boundary.
    following = start.replace(minute=0,second=0,microsecond=0) + dt.timedelta(hours=4-start.hour%4)
    return int(following.timestamp() - start.timestamp()) + 90


class Scanner:
    def __init__(self, source, delivery=None):
        self.source = source
        self.delivery = delivery
        self.cache = {}
        self.first = {}
        self.held = {}
        self.day = None

    def scan(self, clock=now):
        started = time.monotonic()
        today = clock().date()
        if self.day != today:
            self.cache.clear()
            self.first.clear()
            self.held.clear()
            self.day = today
        cards = self.source.listings(today)
        found = clock()
        if found.date() != today:
            return dict(total=0, checked=0, hits=0, sent=0, failed=0, pending=0)
        if self.delivery:
            self.delivery.start(cards)
        fresh, old, deferred = [], [], 0
        for key, card in cards.items():
            if self.delivery and self.delivery.done(key):
                continue
            self.first.setdefault(key,found)
            if self.held.get(key,0) > started:
                deferred += 1
                continue
            last = self.cache.get(key)
            if last is None or last[0] != card.signature:
                fresh.append(card)
            elif started - last[1] >= REFRESH:
                old.append(card)
        checked = hits = sent = failed = 0
        # The newest cards are first. A detail outage cannot permanently hide
        # an ad or use the entire next interval for re-reading old listings.
        selected = fresh[:10] if fresh else old[:1]
        for card in selected:
            if time.monotonic() - started > INTERVAL - 4 or clock().date() != today:
                break
            key = card.id
            try:
                pair = self.source.detail(card)
            except SourceError as ex:
                if ex.delay:
                    raise
                failed += 1
                self.held[key] = time.monotonic()+40
                LOG.warning("Retry detail later: %s", ex)
                continue
            checked += 1
            if pair and (kind := matches(*pair)):
                hits += 1
                if self.delivery:
                    body = message(card,*pair,kind,self.first[key])
                    sent += self.delivery.deliver(key,body,lambda: clock().date() == today)
                    if not self.delivery.done(key):
                        deferred += 1
                        self.held[key] = time.monotonic()+INTERVAL
                        continue
            self.cache[key] = card.signature,time.monotonic()
        return dict(total=len(cards), checked=checked, hits=hits, sent=sent, failed=failed,
                    pending=deferred + max(0,len(fresh)-checked))


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--cycles",type=int,default=0)
    args = parser.parse_args()
    limit = args.cycles or (2 if args.probe else 0)
    if limit < 0:
        parser.error("cycles must be positive")
    start = now()
    deadline = time.monotonic() + duration(start)
    scanner = Scanner(Source())
    previous = None
    good = failures = read = 0
    LOG.info("Starting %s. Target interval %ds. Local time %s", "live" if args.live else "probe", INTERVAL, start.strftime("%H:%M:%S"))
    while time.monotonic() < deadline or (limit and not good):
        tick = time.monotonic()
        try:
            if args.live and scanner.delivery is None:
                scanner.delivery = Delivery.from_env()
            result = scanner.scan()
            good += 1
            read += result["checked"]
            elapsed = time.monotonic() - tick
            span = f"{tick-previous:.2f}" if previous else "-"
            if good <= 3 or good%20 == 0 or result["hits"] or result["failed"] or failures:
                LOG.info("Round %d start-gap=%ss work=%.2fs %s", good, span, elapsed, result)
            previous = tick
            failures = 0
            if limit and good >= limit:
                if args.probe and result["total"] and not read:
                    raise RuntimeError("no details were readable")
                return
            delay = max(1, INTERVAL-elapsed)
        except (StorageFailure,SourceError) as error:
            failures += 1
            if isinstance(error,StorageFailure):
                scanner.delivery = None
            delay = max(getattr(error,"delay",0),min(300,INTERVAL*2**min(4, failures-1)))
            LOG.warning("Paused: %s. Retry in %ds",error,delay)
            if args.probe or (limit and failures >= 3):
                raise
        time.sleep(max(0,min(delay,deadline-time.monotonic())))
    LOG.info("Stopped after %d successful rounds",good)
    if not good:
        raise RuntimeError("no successful round")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(message)s",datefmt="%H:%M:%S")
    try:
        main()
    except Exception as exc:
        # Never log HTTP exceptions with credential-bearing URLs.
        LOG.error("Stopped (%s)",type(exc).__name__)
        raise SystemExit(1) from None
