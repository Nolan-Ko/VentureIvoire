"""Chemins et chargement des fichiers de configuration."""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_sources(path=None):
    return load_json(path or ROOT / "config" / "sources.json")["sources"]


def load_scoring(path=None):
    return load_json(path or ROOT / "config" / "scoring.json")


def db_path():
    return Path(os.environ.get("VIV_DB", ROOT / "data" / "ventureivoire.db"))


def demo_db_path():
    return Path(os.environ.get("VIV_DEMO_DB", ROOT / "data" / "demo.db"))


def site_data_dir():
    return Path(os.environ.get("VIV_SITE_DATA", ROOT / "site" / "data"))


def user_agent():
    return os.environ.get(
        "VIV_USER_AGENT",
        "VentureIvoire/1.0 (projet personnel ; remplacez par votre contact via VIV_USER_AGENT)",
    )
