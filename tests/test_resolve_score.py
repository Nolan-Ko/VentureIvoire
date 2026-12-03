import unittest
from datetime import datetime, timezone

from ventureivoire import config, db, normalize, resolve, score

NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)
STAMP = "2026-11-01T00:00:00Z"


class NormalizeTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(normalize.norm_name("Acme, Inc."), "acme")
        self.assertEqual(normalize.norm_name("Café Océan SAS"), "cafeocean")
        self.assertEqual(normalize.core_name("Solara Grid Technologies"), "solaragrid")
        self.assertEqual(normalize.norm_name("Inc"), "inc")  # jamais vide

    def test_domains(self):
        self.assertEqual(normalize.domain_of("https://www.Example.com/x?y=1"), "example.com")
        self.assertIsNone(normalize.domain_of("https://github.com/someone/repo"))
        self.assertIsNone(normalize.domain_of("https://someone.github.io/"))
        self.assertIsNone(normalize.domain_of("not a url"))
        self.assertIsNone(normalize.domain_of(None))


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")

    def test_same_normalised_name_is_one_startup(self):
        a = resolve.upsert_startup(self.conn, "Acme Inc.", STAMP)
        b = resolve.upsert_startup(self.conn, "ACME", STAMP)
        self.assertEqual(a, b)

    def test_same_domain_merges_different_names(self):
        a = resolve.upsert_startup(self.conn, "Lumio Learn", STAMP, website="https://www.lumio.example/")
        b = resolve.upsert_startup(self.conn, "Lumio", STAMP, website="https://lumio.example/med")
        self.assertEqual(a, b)

    def test_known_values_are_never_overwritten(self):
        a = resolve.upsert_startup(self.conn, "Acme", STAMP, website="https://acme.example", description="Première")
        resolve.upsert_startup(self.conn, "Acme", STAMP, website="https://autre.example", description="Seconde", sector="Fintech")
        row = self.conn.execute("SELECT * FROM startups WHERE id = ?", (a,)).fetchone()
        self.assertEqual((row["domain"], row["description"], row["sector"]), ("acme.example", "Première", "Fintech"))

    def test_empty_name_is_refused(self):
        with self.assertRaises(ValueError):
            resolve.upsert_startup(self.conn, "  ", STAMP)

    def test_duplicate_candidates(self):
        for name, site in [("Solara Grid", None), ("Solara Grid Technologies", None),
                           ("Kora Pay", None), ("Koro Pay", None), ("Totally Different", None)]:
            resolve.upsert_startup(self.conn, name, STAMP, website=site)
        pairs = resolve.find_duplicate_pairs(self.conn.execute("SELECT * FROM startups").fetchall())
        label = {r["id"]: r["name"] for r in self.conn.execute("SELECT id, name FROM startups")}
        names = {frozenset({label[a], label[b]}) for a, b, _, _ in pairs}
        self.assertIn(frozenset({"Solara Grid", "Solara Grid Technologies"}), names)
        self.assertIn(frozenset({"Kora Pay", "Koro Pay"}), names)
        self.assertEqual(len(pairs), 2)

    def test_one_edit_rule_ignores_short_names_and_larger_gaps(self):
        self.assertTrue(resolve.within_one_edit("korapay", "koropay"))
        self.assertTrue(resolve.within_one_edit("korapay", "korapays"))
        self.assertFalse(resolve.within_one_edit("korapay", "kopapay2"))
        self.assertFalse(resolve.within_one_edit("abc", "abc"))
        for name in ("Sendy", "Senda"):
            resolve.upsert_startup(self.conn, name, STAMP)
        rows = self.conn.execute("SELECT * FROM startups").fetchall()
        self.assertEqual(resolve.find_duplicate_pairs(rows), [])  # 5 lettres : trop court pour conclure


def data(rounds=None, articles=None):
    return {"rounds": rounds or [], "articles": articles or []}


def article(source="a", evidence="reported", points=None, published="2026-10-30T00:00:00Z"):
    return {"source_key": source, "evidence": evidence, "points": points, "published": published}


class ScoreTests(unittest.TestCase):
    CONFIG = config.load_scoring()

    def run_score(self, d):
        return score.score_startup(d, self.CONFIG, NOW)

    def test_no_data_is_insufficient_not_zero_with_confidence(self):
        result = self.run_score(data())
        self.assertEqual(result["verdict"], "Données insuffisantes")
        self.assertEqual(result["confidence"], "faible")
        self.assertEqual(len(result["missing"]), 5)

    def test_missing_amount_is_unknown_not_zero_ratio(self):
        result = self.run_score(data([{"amount": None, "currency": None, "investors": []}], [article()]))
        funding = next(f for f in result["factors"] if f["key"] == "funding")
        self.assertIsNone(funding["ratio"])
        self.assertIn("Montant levé", result["missing"])

    def test_bigger_round_scores_higher_and_caps(self):
        def funding_ratio(amount):
            r = self.run_score(data([{"amount": amount, "currency": "USD", "investors": []}], [article()]))
            return next(f for f in r["factors"] if f["key"] == "funding")["ratio"]
        self.assertLess(funding_ratio(500_000), funding_ratio(5_000_000))
        self.assertEqual(funding_ratio(500_000_000), 1.0)
        self.assertEqual(funding_ratio(10_000), 0.0)

    def test_corroboration_raises_evidence(self):
        one = self.run_score(data(articles=[article("a")]))
        two = self.run_score(data(articles=[article("a"), article("b")]))
        ev = lambda r: next(f for f in r["factors"] if f["key"] == "evidence")["ratio"]
        self.assertGreater(ev(two), ev(one))

    def test_recency_decays(self):
        fresh = self.run_score(data(articles=[article(published="2026-10-25T00:00:00Z")]))
        old = self.run_score(data(articles=[article(published="2025-11-01T00:00:00Z")]))
        rec = lambda r: next(f for f in r["factors"] if f["key"] == "recency")["ratio"]
        self.assertEqual(rec(fresh), 1.0)
        self.assertEqual(rec(old), 0.0)

    def test_total_never_exceeds_100(self):
        rich = data([{"amount": 1e9, "currency": "USD", "investors": ["A", "B", "C", "D"]}],
                    [article("a", "regulatory", 999), article("b", "regulatory", 999)])
        self.assertLessEqual(self.run_score(rich)["total"], 100)

    def test_weights_sum_to_100(self):
        self.assertEqual(sum(self.CONFIG["weights"].values()), 100)


if __name__ == "__main__":
    unittest.main()
