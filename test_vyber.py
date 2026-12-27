import unittest

from rules import norm
from vyber import select


APPROVED = (
    "nový", "nová", "nové", "nevyužijem", "nevyužijeme", "posuniem", "posunieme",
    "vlak", "vlaky", "vláčik", "vláčiky", "vláčiková dráha", "stavebnica", "stavebnice",
    "LEGO", "Schleich", "Montessori", "motorické", "látkové plienky", "učiaca veža",
    "učiace veže", "multifunkčné", "Duplo", "Technic", "Ninjago", "Playmobil",
    "Magna-Tiles", "Connetix", "magnetická stavebnica", "BRIO", "drevená železnica",
    "koľajnice", "vláčikodráha", "nepoužité", "nerozbalené", "zabalené", "nenosené",
    "originálne balenie", "Garmin", "GoPro",
)


class DarujemBA(unittest.TestCase):
    def test_keywords_in_title_and_full_text(self):
        for phrase in APPROVED:
            for variant in (phrase, norm(phrase), phrase.upper()):
                with self.subTest(phrase=variant):
                    self.assertTrue(select(variant, "Osobný odber."))
                    self.assertTrue(select("Darujem veci", "Bezplatne. " + variant + "!"))

    def test_variants(self):
        for phrase in ("Magna Tiles", "MAGNATILES", "go pro", "GoPro12", "GoPro HERO 10",
                       "vlacikodraha","vláčikové dráhy","stavebnicu","stavebníc",
                       "látkových plienok","plienky látkové","učiacu vežu","učiacej veže",
                       "multifunkčný","multifunkčnou","motorická kocka","v originálnom balení",
                       "nenosená","nepoužitý","nerozbalená","zabalený","koľajničky"):
            with self.subTest(phrase=phrase):
                self.assertTrue(select("Za odvoz", phrase))

    def test_only_hyper(self):
        for product in ("iPhone s obalom","iPad","MacBook Pro","AirPods", "Apple Watch",
                        "bicykel s pumpou","horský Trek","e-bike","bicykle","MTB",
                        "Cube, veľkosť rámu L", "obal na iPhone", "pumpa na bicykel"):
            with self.subTest(product=product):
                self.assertIsNone(select("Nový " + product, "Posuniem, nevyužijem."))
                self.assertIsNone(select("Darujem LEGO", "Posuniem " + product + " aj s príslušenstvom."))

    def test_only_selected_keywords(self):
        for phrase in ("Nové Mesto","Nový most","Devínska Nová Ves","Nové Zámky",
                       "posteľ","znovu","vlákno","obnovy","elektrická kolobežka","motor",
                       "vianočný stromček","časopisy","Technické údaje","technicky","koláč",
                       "IKEA","Nintendo","PlayStation","Xbox","Kinder","oblečenie","Garminova ulica"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(select("Za odvoz", phrase))
        self.assertIsNone(select("Kúpim LEGO",""))
        self.assertIsNone(select("Ponuka", "Hľadám nové vláčiky."))

    def test_one_category_and_long_description(self):
        self.assertEqual(select("LEGO Duplo","Posuniem nové vláčiky"), "LEGO")
        self.assertEqual(select("Nové Mesto", "nová učiaca veža"), "Učiaca veža")
        self.assertEqual(select("Za odvoz","x "*4800 + "montessori"), "Montessori")
        self.assertEqual(select("Nove Mesto","úplne nová"), "Nové")
        self.assertEqual(select("Použitá hračka","nový"), "Nové")
        self.assertEqual(select("Vlak", "Posuniem"), "Vláčiky")
        self.assertEqual(select("Nová multifunkčná vec", "nevyužijem"), "Multifunkčné")
        self.assertEqual(select("posuniem nový stôl", "Nové Mesto"), "Nové")
