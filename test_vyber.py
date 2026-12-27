import unittest

from vyber import select


class SelectionPreview(unittest.TestCase):
    def test_keywords_and_accents(self):
        for phrase in ("iPhone s obalom", "iPad", "darujem obal iPhone a telefón", "Apple",
                       "detský bicykel s pumpou","Nové", "NOVÁ","novy","nevyužijeme",
                       "nevyužijem","posuniem","e kolobežka","e-kolobezka","elektrokolobežka",
                       "elektrická kolobežka","vlak","vlaciky","vláčiková dráha","stacebnice",
                       "stavebnica","stavebnice","LEGO","Schleich","Montessori","motorické",
                       "látkové plienky","látkových plienok","učiacu vežu","učiace veže",
                       "multifunkčné","multifunkčná"):
            with self.subTest(phrase=phrase):
                self.assertTrue(select("Za odvoz","Darujem " + phrase))

    def test_partial_words_and_places(self):
        for phrase in ("Nové Mesto","Nový most","Devínska Nová Ves","Nové Zámky",
                       "posteľ","znovu","vlákno","obnovy","bežná kolobežka","motor", "vianočný stromček"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(select("Za odvoz",phrase))

    def test_single_tag_and_optional_routing(self):
        self.assertEqual(select("LEGO","Posuniem novú stavebnicu"),"Stavebnice")
        self.assertIsNone(select("Kúpim LEGO",""))
        self.assertIsNone(select("Darujem","Posuniem nový iPhone aj s krytom",False))
        self.assertEqual(select("Darujem","Posuniem nový iPhone aj s krytom",True),"Apple")
        self.assertEqual(select("Darujem","Posuniem nový bicykel s pumpou",True),"Bicykel")
        self.assertEqual(select("Nove Mesto","nová učiaca veža"),"Učiaca veža")
        self.assertTrue(select("Za odvoz","x "*4800 + "montessori"))
