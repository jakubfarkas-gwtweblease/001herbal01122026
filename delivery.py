"""Write-ahead reservations for Telegram alerts.

Keep a stable, opaque key per recipient and numeric listing ID in a dedicated
branch. Even a crash after a successful POST and before its acknowledgement
must not cause a second POST. Only an explicit rejection permits a retry.
"""
import base64
import hashlib
import json
import logging
import os
import time
import uuid

import requests

LOG = logging.getLogger("delivery")


def recipients(main, extra):
    return list(dict.fromkeys(x.strip() for x in [main, *extra.split(",")] if x.strip()))


def receipt(chat, ad_id):
    return hashlib.sha256(f"bazos/v1/{int(chat)}/{int(ad_id)}".encode()).hexdigest()


class StorageFailure(Exception):
    pass


class Ledger:
    def __init__(self, http, repo, token, branch="delivery"):
        self.url = "https://api.github.com/repos/" + repo + "/contents/receipts.json"
        self.http = http
        self.branch = branch
        self.headers = {"Authorization": "Bearer " + token,
                        "Accept": "application/vnd.github+json", "Cache-Control": "no-cache"}
        self.data, self.sha = None, None
        self.refresh()

    def refresh(self):
        for attempt in range(3):
            try:
                res = self.http.get(self.url, headers=self.headers, params={"ref":self.branch},
                                    timeout=12, allow_redirects=False)
                if res.status_code == 200:
                    raw = res.json()
                    doc = json.loads(base64.b64decode(raw["content"]))
                    if (doc.get("schema") != 1 or type(doc.get("ready")) is not bool
                            or not isinstance(doc.get("ids"), dict) or not raw.get("sha")):
                        raise StorageFailure("invalid ledger")
                    self.data, self.sha = doc, raw["sha"]
                    return
                if res.status_code < 500:
                    break
            except (requests.RequestException, ValueError, KeyError, TypeError):
                pass
            if attempt < 2:
                time.sleep(2**attempt)
        raise StorageFailure("ledger unavailable")

    def change(self, update):
        for attempt in range(5):
            doc = {**self.data, "ids":dict(self.data["ids"])}
            if not update(doc):
                return False
            payload = json.dumps(doc, separators=(",", ":"), sort_keys=True).encode()
            if len(payload) > 950000:
                raise StorageFailure("ledger capacity")
            body = {"message":"Save delivery state", "branch":self.branch, "sha":self.sha,
                    "content":base64.b64encode(payload).decode("ascii")}
            try:
                res = self.http.put(self.url, headers=self.headers, json=body, timeout=15,
                                    allow_redirects=False)
                if res.status_code == 200:
                    self.sha = res.json()["content"]["sha"]
                    self.data = doc
                    return True
                if res.status_code < 500 and res.status_code not in (409, 422):
                    raise StorageFailure("ledger write rejected")
            except (requests.RequestException, ValueError, KeyError, TypeError):
                pass
            # Re-read after a concurrent write or ambiguous response. Only the
            # winning UUID can authorize a Telegram POST for a reservation.
            time.sleep(min(4, 1+attempt))
            self.refresh()
            if self.data == doc:
                return True
        raise StorageFailure("ledger write unresolved")

    def start(self, baseline):
        def seed(doc):
            if doc["ready"]:
                return False
            for key in baseline:
                doc["ids"].setdefault(key, "prior")
            doc["ready"] = True
            return True
        return self.change(seed)

    def needs(self, key):
        current = self.data["ids"].get(key)
        return current is None or (type(current) is int and current <= time.time())

    def reserved_or_done(self, key):
        return isinstance(self.data["ids"].get(key), str)

    def claim(self, key):
        nonce = "claim-" + uuid.uuid4().hex
        def update(doc):
            if not doc["ready"]:
                raise StorageFailure("ledger not initialized")
            if doc["ids"].get(key) == nonce:
                return True
            if not self.needs(key):
                return False
            doc["ids"][key] = nonce
            return True
        return nonce if self.change(update) else None

    def close(self, key, nonce, status):
        def update(doc):
            if doc["ids"].get(key) != nonce:
                return False
            doc["ids"][key] = status
            return True
        self.change(update)


class Delivery:
    def __init__(self, ledger, session, token, chats):
        self.ledger = ledger
        self.http = session
        self.url = "https://api.telegram.org/bot" + token + "/sendMessage"
        self.chats = chats
        self.next_send = 0

    @classmethod
    def from_env(cls):
        chats = recipients(os.environ["CHAT_ID"], os.getenv("EXTRA_CHAT_IDS", ""))
        if not chats or not all(c.lstrip("-").isdigit() for c in chats):
            raise ValueError("check chat configuration")
        token = os.environ["TELEGRAM_TOKEN"]
        if not token or not os.environ["GH_TOKEN"]:
            raise ValueError("missing secrets")
        ledger = Ledger(requests.Session(), os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"])
        return cls(ledger, requests.Session(), token, chats)

    def start(self, initial_ids):
        if self.ledger.data["ready"]:
            return
        keys = [receipt(chat, ad_id) for chat in self.chats for ad_id in initial_ids]
        if self.ledger.start(keys):
            LOG.info("Initialized once: %d existing listings muted",len(initial_ids))

    def done(self, ad_id):
        return all(self.ledger.reserved_or_done(receipt(c, ad_id)) for c in self.chats)

    def deliver(self, ad_id, text, valid):
        count = 0
        for chat in self.chats:
            if time.time() < self.next_send or not valid():
                break
            key = receipt(chat, ad_id)
            nonce = self.ledger.claim(key)
            if not nonce:
                continue
            if not valid():
                self.ledger.close(key, nonce, 0)
                break
            try:
                response = self.http.post(self.url, json={"chat_id":chat, "text":text,
                        "link_preview_options":{"is_disabled":True}}, timeout=13, allow_redirects=False)
                data = response.json()
                if response.status_code == 200 and data.get("ok") is True and data.get("result",{}).get("message_id"):
                    result = "sent"
                    count += 1
                elif data.get("ok") is False and 400 <= response.status_code < 500:
                    delay = 300
                    if response.status_code == 429:
                        delay = max(1, int(data.get("parameters",{}).get("retry_after",60)))
                        self.next_send = time.time() + delay
                    result = int(time.time()) + delay + 1
                    LOG.warning("Telegram rejected HTTP %d, retry in %ds",response.status_code,delay)
                else:
                    result = "unknown"
            except (requests.RequestException, ValueError, AttributeError, TypeError):
                result = "unknown"
            if result == "unknown":
                LOG.warning("Telegram acknowledgement missing; no automatic resend")
            self.ledger.close(key, nonce, result)
        return count
