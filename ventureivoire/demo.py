"""Mode démonstration : données fictives hors ligne, pour essayer le site sans rien configurer."""

import re
from datetime import timedelta
from pathlib import Path

from .config import ROOT

SAMPLE_DIR = ROOT / "sample"

DEMO_SOURCES = [
    {"key": "demo_funding", "name": "Démo : flux Levées", "type": "rss", "group": "démo",
     "enabled": True, "evidence": "reported", "url": "demo://funding",
     "notes": "Fichier sample/funding.xml (entreprises fictives).", "file": "funding.xml"},
    {"key": "demo_afrique", "name": "Démo : flux Afrique", "type": "rss", "group": "démo",
     "enabled": True, "evidence": "reported", "url": "demo://afrique",
     "notes": "Fichier sample/afrique.xml (entreprises fictives).", "file": "afrique.xml"},
    {"key": "demo_hn", "name": "Démo : Hacker News", "type": "hackernews", "group": "démo",
     "enabled": True, "evidence": "reported", "url": "demo://hn", "queries": ["Show HN"],
     "notes": "Fichier sample/hn.json (projets fictifs).", "file": "hn.json"},
]

TOKEN = re.compile(r"\{\{DAYS_AGO:(\d+)\}\}")


def render(text, now):
    """Remplace {{DAYS_AGO:n}} par une date ISO : les exemples restent toujours « récents »."""
    return TOKEN.sub(
        lambda m: (now - timedelta(days=int(m.group(1)))).strftime("%Y-%m-%dT%H:%M:%SZ"),
        text,
    )


def make_fetcher(now, sample_dir=SAMPLE_DIR):
    files = {s["key"]: s["file"] for s in DEMO_SOURCES}

    def fetcher(url, source):
        path = Path(sample_dir) / files[source["key"]]
        return render(path.read_text(encoding="utf-8"), now).replace(
            '"url": null', '"url": ""').encode("utf-8")

    return fetcher
