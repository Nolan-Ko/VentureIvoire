"""Lecture des sources : flux RSS/Atom et API Hacker News.

Chaque lecteur renvoie une liste de dictionnaires :
    {url, title, summary, published (ISO UTC ou None), points, website}
"""

import html
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

TAG_RE = re.compile(r"<[^>]+>")


class ParseError(Exception):
    pass


def clean_text(value, limit=600):
    text = html.unescape(TAG_RE.sub(" ", value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def to_iso(value):
    """Convertit une date RSS (RFC 822) ou ISO 8601 en ISO 8601 UTC, ou None."""
    if not value:
        return None
    value = value.strip()
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child_text(element, *names):
    for child in element:
        if _local(child.tag) in names and (child.text or "").strip():
            return child.text.strip()
    return ""


def _atom_link(element):
    chosen = ""
    for child in element:
        if _local(child.tag) != "link":
            continue
        href = child.attrib.get("href", "")
        if child.attrib.get("rel", "alternate") == "alternate" and href:
            return href
        chosen = chosen or href
    return chosen


def _is_http(url):
    return bool(url) and url.lower().startswith(("https://", "http://"))


def parse_feed(data):
    """Lit un flux RSS 2.0 ou Atom. Refuse les déclarations d'entités (attaques XML)."""
    if b"<!entity" in data.lower():
        raise ParseError("Flux refusé")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ParseError("Flux illisible") from None
    items = []
    for element in root.iter():
        kind = _local(element.tag)
        if kind == "item":
            url = _child_text(element, "link") or _child_text(element, "guid")
            summary = _child_text(element, "description", "summary", "encoded")
            published = _child_text(element, "pubDate", "date", "published", "updated")
        elif kind == "entry":
            url = _atom_link(element)
            summary = _child_text(element, "summary", "content")
            published = _child_text(element, "published", "updated")
        else:
            continue
        title = clean_text(_child_text(element, "title"), 300)
        if not title or not _is_http(url):
            continue
        items.append(
            {
                "url": url.strip(),
                "title": title,
                "summary": clean_text(summary),
                "published": to_iso(published),
                "points": None,
                "website": None,
            }
        )
    return items


HN_PREFIXES = ("show hn:", "launch hn:")


def parse_hn(data):
    """Lit la réponse JSON de l'API Hacker News (Algolia)."""
    try:
        payload = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        raise ParseError("Réponse illisible") from None
    hits = payload.get("hits") if isinstance(payload, dict) else None
    if not isinstance(hits, list):
        raise ParseError("Réponse inattendue")
    items = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        title = clean_text(str(hit.get("title") or ""), 300)
        if not title.lower().startswith(HN_PREFIXES):
            continue
        discussion = "https://news.ycombinator.com/item?id=%s" % hit.get("objectID")
        link = hit.get("url") or ""
        website = link if _is_http(link) else None
        points = hit.get("points")
        items.append(
            {
                "url": discussion,
                "title": title,
                "summary": "",
                "published": to_iso(hit.get("created_at") or ""),
                "points": points if isinstance(points, int) else None,
                "website": website,
            }
        )
    return items


def collect(source, fetcher):
    """Télécharge et lit une source. `fetcher(url, source)` renvoie des octets."""
    kind = source.get("type")
    if kind == "rss":
        return parse_feed(fetcher(source["url"], source))
    if kind == "hackernews":
        items, seen = [], set()
        for query in source.get("queries", ["Show HN"]):
            url = "%s?query=%s&tags=story&hitsPerPage=50" % (
                source["url"],
                urllib.parse.quote('"%s"' % query),
            )
            for item in parse_hn(fetcher(url, source)):
                if item["url"] not in seen:
                    seen.add(item["url"])
                    items.append(item)
        return items
    raise ParseError("Type de source inconnu")
