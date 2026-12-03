import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from ventureivoire import build, cli, config, db, demo, export, http, pipeline, sources
from ventureivoire.http import FetchError

SECTORS = config.load_scoring()["sectors"]
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Acme Pay raises $3M seed round</title><link>https://news.example/acme</link>
<description>Payment startup.</description><pubDate>2026-10-30T10:00:00Z</pubDate></item>
<item><title>Opinion: a quiet week</title><link>https://news.example/quiet</link></item>
</channel></rss>"""
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Beta Labs raises $2M</title><link rel="alternate" href="https://atom.example/beta"/>
<updated>2026-10-29T08:00:00Z</updated><summary>&lt;b&gt;Seed&lt;/b&gt;</summary></entry>
<entry><title>Bad link raises $9M</title><link href="javascript:alert(1)"/></entry></feed>"""


class SourceParsingTests(unittest.TestCase):
    def test_rss(self):
        items = sources.parse_feed(RSS)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["published"], "2026-10-30T10:00:00Z")

    def test_atom_and_unsafe_links_dropped(self):
        items = sources.parse_feed(ATOM)
        self.assertEqual([i["url"] for i in items], ["https://atom.example/beta"])
        self.assertEqual(items[0]["summary"], "Seed")  # balises retirées

    def test_entity_declarations_are_refused(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
        with self.assertRaises(sources.ParseError):
            sources.parse_feed(bomb)

    def test_garbage_is_a_parse_error(self):
        with self.assertRaises(sources.ParseError):
            sources.parse_feed(b"<<<not xml")
        with self.assertRaises(sources.ParseError):
            sources.parse_hn(b"not json")

    def test_hn_keeps_only_launches(self):
        payload = json.dumps({"hits": [
            {"title": "Show HN: Foo – a tool", "url": "https://foo.example", "objectID": "1", "points": 10, "created_at": "2026-10-30T00:00:00Z"},
            {"title": "Ask HN: something", "url": None, "objectID": "2"},
            "junk"]}).encode()
        items = sources.parse_hn(payload)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["website"], "https://foo.example")

    def test_dates(self):
        self.assertEqual(sources.to_iso("Fri, 30 Oct 2026 10:00:00 +0200"), "2026-10-30T08:00:00Z")
        self.assertIsNone(sources.to_iso("hier"))


class HttpSafetyTests(unittest.TestCase):
    def test_non_http_schemes_are_refused(self):
        for url in ["file:///etc/passwd", "ftp://x.example/a", "javascript:alert(1)", ""]:
            with self.assertRaises(FetchError):
                http.fetch(url, "test")

    def test_errors_do_not_leak_the_url(self):
        import urllib.error
        failure = urllib.error.HTTPError("https://secret.example/?token=abc", 503, "x", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=failure):
            with self.assertRaises(FetchError) as caught:
                http.fetch("https://secret.example/?token=abc", "test")
        self.assertEqual(caught.exception.category, "HTTP 503")
        self.assertNotIn("secret", str(caught.exception))


class PipelineTests(unittest.TestCase):
    SOURCES = [
        {"key": "good", "name": "Bon", "type": "rss", "url": "https://good.example/feed", "evidence": "reported"},
        {"key": "bad", "name": "Panne", "type": "rss", "url": "https://bad.example/feed", "evidence": "reported"},
        {"key": "off", "name": "Éteinte", "type": "rss", "url": "https://off.example/feed", "enabled": False},
    ]

    @staticmethod
    def fetcher(url, source):
        if source["key"] == "bad":
            raise FetchError("HTTP 503")
        return RSS

    def test_failing_source_does_not_stop_others_and_rerun_adds_nothing(self):
        conn = db.connect(":memory:")
        first = pipeline.run_sources(conn, self.SOURCES, self.fetcher, SECTORS, now="2026-11-01T00:00:00Z")
        by_key = {s["source"]: s for s in first}
        self.assertEqual(by_key["good"]["new"], 2)
        self.assertEqual((by_key["bad"]["status"], by_key["bad"]["error"]), ("erreur", "HTTP 503"))
        self.assertNotIn("off", by_key)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM startups").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM rounds").fetchone()[0], 1)
        second = pipeline.run_sources(conn, self.SOURCES, self.fetcher, SECTORS, now="2026-11-02T00:00:00Z")
        self.assertEqual({s["source"]: s["new"] for s in second}["good"], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM rounds").fetchone()[0], 1)

    def test_hacker_news_launch_creates_startup_with_domain(self):
        conn = db.connect(":memory:")
        payload = json.dumps({"hits": [{"title": "Show HN: Foo Bar – a tool", "url": "https://foobar.example/",
                                         "objectID": "7", "points": 50, "created_at": "2026-10-30T00:00:00Z"}]}).encode()
        source = {"key": "hn", "name": "HN", "type": "hackernews", "url": "https://hn.example/api", "queries": ["Show HN"]}
        pipeline.run_sources(conn, [source], lambda u, s: payload, SECTORS, now="2026-11-01T00:00:00Z")
        row = conn.execute("SELECT * FROM startups").fetchone()
        self.assertEqual((row["name"], row["domain"]), ("Foo Bar", "foobar.example"))


class EndToEndDemoTests(unittest.TestCase):
    def test_demo_export_structure(self):
        scoring = config.load_scoring()
        now = datetime(2026, 11, 1, tzinfo=timezone.utc)
        stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "demo.db")
            pipeline.run_sources(conn, demo.DEMO_SOURCES, demo.make_fetcher(now), scoring["sectors"], now=stamp)
            status = export.export_site(conn, Path(tmp) / "out", demo.DEMO_SOURCES, scoring, now=now, mode="demo")
            payload = json.loads((Path(tmp) / "out" / "startups.json").read_text(encoding="utf-8"))
            dups = json.loads((Path(tmp) / "out" / "duplicates.json").read_text(encoding="utf-8"))
            conn.close()
        self.assertEqual(status["mode"], "demo")
        names = [s["name"] for s in payload["startups"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("rates_to_usd", payload["meta"])
        kora = next(s for s in payload["startups"] if s["name"] == "Kora Pay")
        self.assertEqual(len(kora["rounds"]), 1)            # deux médias, une seule levée
        self.assertEqual(len(kora["rounds"][0]["sources"]), 2)
        self.assertEqual(sum(1 for s in payload["startups"] if s["name"].startswith("Lumio")), 1)  # fusion par domaine
        self.assertEqual(len(dups), 1)
        self.assertTrue(all(0 <= s["score"]["total"] <= 100 for s in payload["startups"]))

    def test_demo_sample_data_is_flagged_as_fictional(self):
        for name in ("funding.xml", "afrique.xml", "hn.json"):
            self.assertIn("FICTI", (demo.SAMPLE_DIR / name).read_text(encoding="utf-8").upper())


class BuildTests(unittest.TestCase):
    def make_site(self, root):
        site = Path(root) / "site"
        (site / "data").mkdir(parents=True)
        (site / "index.html").write_text('<link href="app.css"><script src="core.js"></script><script src="app.js"></script>', encoding="utf-8")
        for name in ("app.js", "core.js", "app.css", "data/config.json"):
            (site / name).write_text("x", encoding="utf-8")
        return site

    def test_hashes_and_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = self.make_site(tmp)
            warnings = build.build_site(site, Path(tmp) / "dist")
            html = (Path(tmp) / "dist" / "index.html").read_text(encoding="utf-8")
            self.assertRegex(html, r'"app\.js\?v=[0-9a-f]{10}"')
            self.assertTrue((Path(tmp) / "dist" / ".nojekyll").exists())
            self.assertTrue(any("absentes" in w for w in warnings))

    def test_demo_data_triggers_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = self.make_site(tmp)
            (site / "data" / "status.json").write_text('{"mode": "demo"}', encoding="utf-8")
            self.assertTrue(any("DÉMONSTRATION" in w for w in build.build_site(site, Path(tmp) / "dist")))

    def test_output_inside_site_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = self.make_site(tmp)
            with self.assertRaises(ValueError):
                build.build_site(site, site / "dist")

    def test_missing_file_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = self.make_site(tmp)
            (site / "app.js").unlink()
            with self.assertRaises(FileNotFoundError):
                build.build_site(site, Path(tmp) / "dist")


class CliTests(unittest.TestCase):
    def test_every_command_has_help(self):
        with self.assertRaises(SystemExit) as caught:
            cli.main(["--help"])
        self.assertEqual(caught.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
