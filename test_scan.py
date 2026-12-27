"""Offline checks for matching, restart safety and partial Telegram failures."""
import base64
import datetime as dt
import json
import unittest
from unittest.mock import patch, Mock

from bs4 import BeautifulSoup
import requests

from delivery import Delivery, Ledger, StorageFailure, receipt, recipients
from rules import matches, free
from scan import Scanner, message, duration
from source import Card, AREA, ZONE, SourceError, allowed, parse_detail, parse_page, posted, retry_after

MOMENT = dt.datetime(2026,12,27,13,35,46,tzinfo=ZONE)
CARD = Card("41","https://deti.bazos.sk/inzerat/41/darujem.php","Za odvoz","Pekný stav","BA",MOMENT.date())


class Selection(unittest.TestCase):
    def test_bundles_without_other_hints(self):
        for phrase in ("iPhone s obalom", "iPhone X s krytom", "iPhone 14 Pro s obalom",
                       "iPhone SE s nabíjačkou", "iPhone a obal", "iPad s puzdrom",
                       "obal iPhone darujem obe", "iPhone + kryt", "iPhone plus kryt", "iPhone aj s obalom",
                       "iPhone X spolu s puzdrom", "Apple Watch s remienkom"):
            with self.subTest(phrase=phrase):
                self.assertEqual(matches(phrase,""),"Apple")
                self.assertEqual(matches("Rôzne", "Darujem " + phrase),"Apple")
        for phrase in ("bicykel s pumpou", "bicykel s prilbou", "bicykel s košíkom",
                       "bicykel s blatníkmi", "bicykel s nosičom", "bicykel s kolesami"):
            with self.subTest(phrase=phrase):
                self.assertEqual(matches(phrase,""),"Bicykel")
                self.assertEqual(matches("Darujem",phrase),"Bicykel")

    def test_device_bundles(self):
        for title,body in [
            ("iPhone s obalom", "darujem oboje"),
            ("Obal iPhone", "Darujem obe"),
            ("Obal + iPhone", "Posuniem obidva"),
            ("Obal + iPhone 12", "Posuniem"),
            ("Obal iPhone a telefón", "Darujem"),
            ("iPhone displej rozbitý", "Ale mobil funguje"),
            ("Kryt a mobil iPhone", ""),
            ("Starší iPhone X", "Len kryt je poškodený, telefón funguje."),
            ("Obal na iPhone", "Darujem aj telefón, oboje spolu."),
            ("Obal na telefón a iPhone", "oba sú zachovalé"),
            ("Darujem obal a iPhone X", ""),
            ("Darujem", "obal na mobil, aj iPhone 15"),
            ("iPhone 13", "K nemu je aj kryt a nabíjačka."),
            ("Darujem", "x"*4900 + " s tým aj iPhone SE"),
        ]:
            with self.subTest(title=title,body=body[-50:]):
                self.assertEqual(matches(title,body),"Apple")

    def test_apple(self):
        for name in ("Apple","IPHONE11","i-phone","iPhon","ajfon","ifon","ipone","iphione",
                     "iPhoneX","iPhone11ProMax","iPhoneXR","iPad","iPadPro","iPad Pro","iPod","Apple Watch","Apple TV","Macbook Pro","iMac",
                     "Mac Studio","mac mini","AirPods Pro","Airpody","AirTag","AirTagy","HomePod","Apple Pencil",
                     "Vision Pro","Apple Magic Keyboard","Magic Mouse","Apple Studio Display"):
            with self.subTest(product=name):
                self.assertEqual(matches("Rôzne",f"Darujem starý {name}."),"Apple")

    def test_bikes_and_bundles(self):
        for value in ("bicykel s pumpou","Detské bicykle","bycikel","bicikel","bicyklík",
                      "cyklo, elektrobicykel","e-bike","ebike","bike","bajk","BMX","MTB",
                      "gravel","cesták","horský Trek","Cube, veľkosť rámu L",
                      "pumpa a bicykel","Pumpa na bicykel, darujem obe", "Pumpa + bicykel", "bicykel, brzdy OK", "bicykel kolesá 26 palcov"):
            with self.subTest(value=value):
                self.assertEqual(matches("Darujem veci",value),"Bicykel")

    def test_unrelated(self):
        for title,desc in [
            ("Darujem pumpu na bicykel",""),
            ("Obal na iPhone 11",""),
            ("Puzdro na mobil", "Pasuje na iPhone 13 Pro."),
            ("Darujem kryt iPhone 12", "Použité dvakrát"),
            ("iPhone 11","iba obal"),
            ("Koleso z bicykla",""),
            ("Detská prilba na bicykel",""),
            ("iPhone 13 Pro Max ochranné sklo",""),
            ("Darujem stoličku","ako nová"),
            ("Kúpim iPhone", "za 100"),
            ("Apple Pay", "Apple Music"),
            ("Elektrická kolobežka", ""),
            ("Fitness bike","rotoped"),
            ("Apple pie",""),
        ]:
            with self.subTest(title=title):
                self.assertIsNone(matches(title,desc))

    def test_pricing(self):
        for v in ("0 €","0,00 Eur","Zadarmo","za odvoz","Zdarma","Darujem"):
            self.assertTrue(free(v))
        for v in ("","10 €","1 €","dohodou","0,01 €","V texte"):
            self.assertFalse(free(v))

    def test_region_and_date(self):
        def html(area,addr=CARD.url,stamp="27.12. 2026",price="Zadarmo"):
            fields = "".join(f'<input name="{k}" value="{v}">' for k,v in area.items())
            return BeautifulSoup(fields+f"""<div class="inzeraty">
                <h2><a href="{addr}">Darujem</a></h2>
                <span class="velikost10">- TOP - [{stamp}]</span>
                <div class="inzeratycena">{price}</div>
            </div><a href="/search.php?hlokalita=81105&humkreis=15&cenaod=0&cenado=0&crz=40">2</a>""","html.parser")
        cards,nxt = parse_page(html(AREA),CARD.day)
        self.assertEqual(cards[0].id,CARD.id)
        self.assertTrue(nxt.endswith("crz=40"))
        for kwargs in ({"addr":"https://bazos.sk.other.org/inzerat/41/test.php"},
                       {"stamp":"26.12. 2026"},{"price":"10 €"}):
            self.assertFalse(parse_page(html(AREA,**kwargs),CARD.day)[0])
        with self.assertRaises(SourceError):
            parse_page(html(dict(AREA,humkreis="50")),CARD.day)
        self.assertFalse(allowed("https://bazos.sk@other.org/inzerat/41/test.php"))
        self.assertIsNone(posted("31.2. 2026"))
        self.assertEqual(retry_after("130",90),130)

    def test_detail_and_output(self):
        src = BeautifulSoup('<h1>Darujem</h1><div class="popisdetail">'+'🚲'*3500+' iPhone</div>',"html.parser")
        title,body = parse_detail(src,CARD)
        kind = matches(title,body)
        self.assertEqual(kind,"Apple")
        msg = message(CARD,title,body,kind,MOMENT)
        self.assertLessEqual(len(msg.encode("utf-16-le")),8192)
        self.assertIn("13:35:46",msg)
        self.assertTrue(msg.endswith(CARD.url))
        with self.assertRaises(SourceError):
            parse_detail(BeautifulSoup("","html.parser"),CARD)
        self.assertEqual(duration(MOMENT),2*3600+24*60+14+90)


def response(status=200, **data):
    res = Mock(status_code=status)
    res.json.return_value = data
    return res


class Database:
    """In-memory clone of GitHub Contents' write-if-current behavior."""
    def __init__(self,ready=True):
        self.version = 0
        self.content = base64.b64encode(json.dumps(dict(schema=1,ready=ready,ids={})).encode()).decode()
        self.blocked = self.lose_reply = False

    def get(self,*a,**kwargs):
        return response(sha=str(self.version),content=self.content)

    def put(self,url,json,**kwargs):
        if self.blocked:
            return response(403)
        if json["sha"] != str(self.version):
            return response(409)
        self.version += 1
        self.content = json["content"]
        if self.lose_reply:
            self.lose_reply = False
            raise requests.Timeout
        return response(content={"sha":str(self.version)})

    def ledger(self):
        return Ledger(self,"example/example","dummy")


class DeliveryChecks(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.tg = Mock()
        self.ok = response(ok=True,result={"message_id":125})
        self.tg.post.return_value = self.ok
        self.chats = recipients("123","123, 123, ,123")
        self.clock = lambda:True

    def bot(self):
        return Delivery(self.db.ledger(),self.tg,"dummy",self.chats)

    def test_duplicates_after_restart_and_repost(self):
        for i in range(6):
            bot = self.bot()
            bot.start(["41"])
            bot.deliver("41",str(i),self.clock)
        self.assertEqual(self.tg.post.call_count,1)
        self.assertTrue(self.bot().done("41"))

    def test_no_second_attempt_when_result_unknown(self):
        self.tg.post.side_effect = requests.Timeout
        self.bot().deliver("41","1",self.clock)
        self.bot().deliver("41","2",self.clock)
        self.assertEqual(self.tg.post.call_count,1)
        self.assertEqual(self.db.ledger().data["ids"][receipt("123","41")],"unknown")

    def test_crash_before_ack(self):
        self.db.ledger().claim(receipt("123","41"))
        self.bot().deliver("41","2",self.clock)
        self.tg.post.assert_not_called()

    @patch("delivery.time.sleep")
    def test_simultaneous_stale_writer(self,sleep):
        first,other = self.bot(), self.bot()
        first.deliver("41","first",self.clock)
        other.deliver("41","second",self.clock)
        self.assertEqual(self.tg.post.call_count,1)
        self.assertTrue(other.done("41"))

    @patch("delivery.time.sleep")
    def test_lost_github_response(self,sleep):
        self.db.lose_reply = True
        self.bot().deliver("41","first",self.clock)
        self.bot().deliver("41","second",self.clock)
        self.assertEqual(self.tg.post.call_count,1)

    def test_fail_closed_and_wrong_day(self):
        self.db.blocked = True
        with self.assertRaises(StorageFailure):
            self.bot().deliver("41","first",self.clock)
        self.db.blocked = False
        self.bot().deliver("41","second",Mock(side_effect=[True,False]))
        self.tg.post.assert_not_called()

    def test_partial_telegram_rejection_and_recovery(self):
        self.chats = recipients("123","234, 123")
        self.tg.post.side_effect = [self.ok,response(429,ok=False,parameters={"retry_after":29}),self.ok]
        self.assertEqual(self.bot().deliver("41","hello",self.clock),1)
        self.assertEqual(self.bot().deliver("41","hello",self.clock),0)
        with patch("delivery.time.time",return_value=10**11):
            self.assertEqual(self.bot().deliver("41","hello",self.clock),1)
        self.assertEqual([x.kwargs["json"]["chat_id"] for x in self.tg.post.call_args_list],["123","234","234"])
        self.assertTrue(self.bot().done("41"))

    def test_one_time_migration(self):
        self.db = Database(ready=False)
        self.bot().start(["41"])
        self.bot().start(["42"])
        self.assertTrue(self.bot().done("41"))
        self.assertFalse(self.bot().done("42"))

    def test_generic_title_and_cache(self):
        data = Mock()
        data.listings.return_value = {"41":CARD}
        data.detail.return_value = ("Za odvoz","Posuniem nové LEGO a vláčik s koľajnicami")
        scanner = Scanner(data,self.bot())
        scanner.scan(lambda:MOMENT)
        scanner.scan(lambda:MOMENT)
        Scanner(data,self.bot()).scan(lambda:MOMENT)
        self.assertEqual(data.detail.call_count,1)
        self.assertEqual(self.tg.post.call_count,1)
        self.assertIn("Nájdené 13:35:46",self.tg.post.call_args.kwargs["json"]["text"])
        self.assertIn(CARD.url,self.tg.post.call_args.kwargs["json"]["text"])
        self.assertIn("DARUJEM BA · LEGO",self.tg.post.call_args.kwargs["json"]["text"])

    @patch("delivery.time.sleep")
    def test_overlapping_scanners_cannot_post_twice(self,sleep):
        data = Mock()
        data.listings.return_value = {"41":CARD}
        data.detail.return_value = ("Za odvoz","Posuniem nové LEGO a vláčik s koľajnicami")
        first, stale = Scanner(data,self.bot()), Scanner(data,self.bot())
        first.scan(lambda:MOMENT)
        stale.scan(lambda:MOMENT)
        self.tg.post.assert_called_once()

    @patch("scan.time.monotonic")
    def test_temporary_detail_error_and_recovery(self, ticks):
        data = Mock()
        data.listings.return_value = {"41": CARD}
        data.detail.side_effect = [SourceError("simulated failure"), ("Darujem", "LEGO BRIO")]
        scanner = Scanner(data, self.bot())
        ticks.return_value = 10
        result = scanner.scan(lambda: MOMENT)
        self.assertEqual((result["failed"], result["pending"]), (1, 1))
        ticks.return_value = 35
        self.assertEqual(scanner.scan(lambda: MOMENT)["pending"], 1)
        self.tg.post.assert_not_called()
        ticks.return_value = 60
        result = scanner.scan(lambda: MOMENT)
        self.assertEqual((result["pending"],result["sent"]), (0,1))
        ticks.return_value = 85
        self.assertEqual(scanner.scan(lambda: MOMENT)["sent"], 0)
        self.tg.post.assert_called_once()

    def test_unrelated_cached_then_edited(self):
        data = Mock()
        data.listings.return_value = {"41":CARD}
        data.detail.side_effect = [("Veci","IKEA"),("Veci","Garmin")]
        scanner = Scanner(data,self.bot())
        for i in range(2):
            scanner.scan(lambda:MOMENT)
        self.assertEqual(data.detail.call_count,1)
        self.tg.post.assert_not_called()
        data.listings.return_value = {"41":Card("41",CARD.url,"Veci","Zmena","BA",CARD.day)}
        scanner.scan(lambda:MOMENT)
        self.tg.post.assert_called_once()
