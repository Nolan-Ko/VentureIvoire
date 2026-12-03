import unittest

from ventureivoire import extract


class FundingTests(unittest.TestCase):
    def test_usd_seed_with_investors(self):
        r = extract.extract_funding(
            "Kora Pay raises $4.5M seed round led by Atlas Ventures and Baobab Capital")
        self.assertEqual(r["company"], "Kora Pay")
        self.assertEqual(r["round_type"], "seed")
        self.assertEqual(r["amount"], 4_500_000)
        self.assertEqual(r["currency"], "USD")
        self.assertEqual(r["investors"], ["Atlas Ventures", "Baobab Capital"])

    def test_euro_symbol_and_word(self):
        r = extract.extract_funding("Nimbus Agro secures €2 million to bring cold storage to farmers")
        self.assertEqual((r["company"], r["amount"], r["currency"]), ("Nimbus Agro", 2_000_000, "EUR"))

    def test_french_title_with_decimal_comma(self):
        r = extract.extract_funding("Medilink Afrique lève 1,5 million d'euros pour sa plateforme")
        self.assertEqual((r["company"], r["amount"], r["currency"]), ("Medilink Afrique", 1_500_000, "EUR"))

    def test_fcfa_with_space_separated_thousands(self):
        r = extract.extract_funding("Sahel Fresh raises 300 000 000 FCFA to digitise market logistics")
        self.assertEqual((r["amount"], r["currency"]), (300_000_000, "XOF"))

    def test_round_without_amount_is_kept_with_none(self):
        r = extract.extract_funding("Hexa Mobility raises Series B")
        self.assertEqual(r["round_type"], "series-b")
        self.assertIsNone(r["amount"])

    def test_descriptor_before_name_is_dropped(self):
        r = extract.extract_funding("Fintech startup Paystack raises $8M")
        self.assertEqual(r["company"], "Paystack")

    def test_amount_in_summary_is_used_when_title_has_none(self):
        r = extract.extract_funding("Solara Grid raises Series A", "Le tour s'élève à $12 million.")
        self.assertEqual(r["amount"], 12_000_000)

    def test_non_announcements_are_ignored(self):
        for title in [
            "Why founders are rethinking their pricing pages",
            "Will venture funding recover next year?",
            "How Acme raises $5M without a pitch deck",
            "$5 million is not enough, says investor",
            "Acme raises $5 for coffee",
            "",
        ]:
            self.assertIsNone(extract.extract_funding(title), title)

    def test_weak_verb_needs_round_or_funding_word(self):
        self.assertIsNone(extract.extract_funding("Acme announces $5M price drop"))
        self.assertIsNotNone(extract.extract_funding("Acme lands $5M seed round"))


class LaunchTests(unittest.TestCase):
    def test_launch_hn_with_yc_batch(self):
        r = extract.extract_launch("Launch HN: Nimbus Agro (YC S26) – cold storage for farmers")
        self.assertEqual(r["name"], "Nimbus Agro")
        self.assertEqual(r["description"], "cold storage for farmers")

    def test_show_hn_dash_and_colon(self):
        self.assertEqual(extract.extract_launch("Show HN: Lumio Learn – flashcards")["name"], "Lumio Learn")
        self.assertEqual(extract.extract_launch("Show HN: Lumio: flashcards")["name"], "Lumio")

    def test_personal_projects_and_bare_titles_are_ignored(self):
        self.assertIsNone(extract.extract_launch("Show HN: I built a tiny RSS reader"))
        self.assertIsNone(extract.extract_launch("Show HN: Foo"))
        self.assertIsNone(extract.extract_launch("Ask HN: How do you price an API?"))


class SectorTests(unittest.TestCase):
    SECTORS = {"Fintech": ["payment", "lending"], "Santé": ["health", "clinic"]}

    def test_best_match_wins(self):
        self.assertEqual(extract.classify_sector("Mobile payment and lending app", self.SECTORS), "Fintech")

    def test_whole_words_only(self):
        self.assertIsNone(extract.classify_sector("unhealthy habits", self.SECTORS))


if __name__ == "__main__":
    unittest.main()
