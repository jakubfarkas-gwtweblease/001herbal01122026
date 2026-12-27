"""Read-only startup check. No Telegram messages or user data in logs."""
import time

from delivery import Delivery


def check():
    bot = Delivery.from_env()
    root = bot.url.rsplit("/",1)[0]
    for method, payload in [("getMe",{})] + [("getChat",{"chat_id":c}) for c in bot.chats]:
        reply = bot.http.post(root+"/"+method, json=payload,timeout=8,allow_redirects=False)
        if reply.status_code != 200 or reply.json().get("ok") is not True:
            raise RuntimeError("configuration check failed")


if __name__ == "__main__":
    for i in range(3):
        try:
            check()
            print("Ledger readable. Bot and target chat checks passed. No test messages sent.")
            break
        except Exception:
            if i == 2:
                raise SystemExit("Preflight failed. Check ledger or Telegram settings.") from None
            time.sleep(i+1)
