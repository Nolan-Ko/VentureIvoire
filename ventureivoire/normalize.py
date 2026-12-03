"""Normalisation des noms et des domaines, base de la détection des doublons."""

import re
import unicodedata
from urllib.parse import urlparse

LEGAL_SUFFIXES = {
    "inc", "incorporated", "ltd", "limited", "llc", "llp", "plc", "corp", "corporation",
    "co", "gmbh", "ag", "sas", "sarl", "sa", "bv", "nv", "pbc", "pte", "pty",
}
GENERIC_TAILS = {
    "labs", "lab", "technologies", "technology", "tech", "app", "apps", "ai", "hq",
    "io", "group", "systems", "software", "digital", "global", "holdings",
}
# Hébergeurs et réseaux : leur domaine ne désigne pas une entreprise.
SHARED_HOSTS = (
    "github.com", "github.io", "gitlab.com", "medium.com", "youtube.com", "youtu.be",
    "twitter.com", "x.com", "linkedin.com", "facebook.com", "instagram.com",
    "notion.site", "notion.so", "vercel.app", "netlify.app", "herokuapp.com",
    "news.ycombinator.com", "apps.apple.com", "play.google.com", "producthunt.com",
    "substack.com", "wordpress.com", "blogspot.com", "pages.dev", "web.app",
    "firebaseapp.com", "streamlit.app", "huggingface.co", "arxiv.org", "t.me",
)


def strip_accents(text):
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def name_tokens(name):
    text = strip_accents(name or "").lower().replace("&", " and ")
    return [t for t in re.split(r"[^a-z0-9]+", text) if t]


def norm_name(name):
    """Clé de comparaison : minuscules, sans accents, sans forme juridique ni ponctuation."""
    tokens = name_tokens(name)
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return "".join(tokens)


def core_name(name):
    """Comme norm_name, en retirant aussi les suffixes génériques (labs, technologies…)."""
    tokens = name_tokens(name)
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES | GENERIC_TAILS:
        tokens.pop()
    return "".join(tokens)


def domain_of(url):
    """Domaine propre d'une adresse, ou None s'il s'agit d'un hébergeur partagé."""
    if not url:
        return None
    try:
        host = (urlparse(url if "//" in url else "//" + url).hostname or "").lower()
    except ValueError:
        return None
    host = host.removeprefix("www.")
    if not host or "." not in host:
        return None
    for shared in SHARED_HOSTS:
        if host == shared or host.endswith("." + shared):
            return None
    return host
