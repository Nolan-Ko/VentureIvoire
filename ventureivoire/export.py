"""Écrit les fichiers JSON lus par le site (dossier site/data/).

`config.json` n'est pas écrit ici : c'est un fichier du site, modifiable à la main
(étapes du pipeline, priorités, grille du scorecard).
"""

import json
from pathlib import Path

from . import score as scoring_module
from .db import get_meta
from .pipeline import stamp, utc_now

NEWS_LIMIT = 100


def _names(source_list):
    return {s["key"]: s["name"] for s in source_list}


def _evidence(source_list):
    return {s["key"]: s.get("evidence", "reported") for s in source_list}


def build_startups(conn, source_list, cfg, now):
    names, evidence = _names(source_list), _evidence(source_list)
    rates = cfg["rates_to_usd"]
    startups = []
    for row in conn.execute("SELECT * FROM startups ORDER BY id"):
        rounds = []
        for r in conn.execute(
            "SELECT * FROM rounds WHERE startup_id = ? ORDER BY announced DESC, id", (row["id"],)
        ).fetchall():
            sources = [
                {"title": a["title"], "url": a["url"], "name": names.get(a["source_key"], a["source_key"])}
                for a in conn.execute(
                    "SELECT a.title, a.url, a.source_key FROM round_sources rs "
                    "JOIN articles a ON a.id = rs.article_id WHERE rs.round_id = ? "
                    "ORDER BY a.published, a.id", (r["id"],))
            ]
            rounds.append(
                {
                    "round_type": r["round_type"],
                    "amount": r["amount"],
                    "currency": r["currency"],
                    "amount_raw": r["amount_raw"],
                    "investors": json.loads(r["investors"]),
                    "announced": r["announced"],
                    "sources": sources,
                }
            )
        articles = [
            {
                "title": a["title"],
                "url": a["url"],
                "published": a["published"],
                "source": names.get(a["source_key"], a["source_key"]),
                "source_key": a["source_key"],
                "kind": a["kind"],
                "points": a["points"],
                "evidence": evidence.get(a["source_key"], "reported"),
            }
            for a in conn.execute(
                "SELECT a.*, s.kind FROM signals s JOIN articles a ON a.id = s.article_id "
                "WHERE s.startup_id = ? ORDER BY a.published DESC, a.id DESC", (row["id"],))
        ]
        usd = [
            u for u in (scoring_module.to_usd(r["amount"], r["currency"], rates) for r in rounds)
            if u is not None
        ]
        startups.append(
            {
                "id": row["id"],
                "name": row["name"],
                "website": row["website"],
                "domain": row["domain"],
                "description": row["description"],
                "sector": row["sector"],
                "first_seen": row["first_seen"],
                "last_seen": row["last_seen"],
                "rounds": rounds,
                "articles": articles,
                "largest_round_usd": round(max(usd)) if usd else None,
                "score": scoring_module.score_startup(
                    {"rounds": rounds, "articles": articles}, cfg, now),
            }
        )
    startups.sort(key=lambda s: (-s["score"]["total"], s["name"].lower()))
    return startups


def build_duplicates(conn):
    return [
        {"a": row["a_id"], "b": row["b_id"], "reason": row["reason"], "score": row["score"]}
        for row in conn.execute(
            "SELECT a_id, b_id, reason, score FROM duplicate_candidates ORDER BY score DESC, a_id, b_id")
    ]


def build_news(conn, source_list):
    names = _names(source_list)
    return [
        {
            "title": row["title"],
            "url": row["url"],
            "published": row["published"],
            "source": names.get(row["source_key"], row["source_key"]),
            "startup_id": row["startup_id"],
            "kind": row["kind"],
        }
        for row in conn.execute(
            "SELECT a.title, a.url, a.published, a.source_key, s.startup_id, s.kind "
            "FROM signals s JOIN articles a ON a.id = s.article_id "
            "ORDER BY a.published DESC, a.id DESC LIMIT ?", (NEWS_LIMIT,))
    ]


def build_status(conn, source_list, mode, now):
    sources = []
    for source in source_list:
        last = conn.execute(
            "SELECT * FROM runs WHERE source_key = ? ORDER BY id DESC LIMIT 1", (source["key"],)
        ).fetchone()
        sources.append(
            {
                "key": source["key"],
                "name": source["name"],
                "group": source.get("group", ""),
                "enabled": source.get("enabled", True),
                "evidence": source.get("evidence", "reported"),
                "notes": source.get("notes", ""),
                "last_status": last["status"] if last else None,
                "last_run": last["finished"] if last else None,
                "last_seen": last["items_seen"] if last else None,
                "last_new": last["items_new"] if last else None,
                "last_error": last["error"] if last else None,
            }
        )
    count = lambda table: conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
    return {
        "generated_at": stamp(now),
        "mode": mode,
        "last_collect": get_meta(conn, "last_collect"),
        "counts": {
            "startups": count("startups"),
            "articles": count("articles"),
            "rounds": count("rounds"),
            "duplicates": count("duplicate_candidates"),
        },
        "sources": sources,
    }


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def export_site(conn, out_dir, source_list, cfg, now=None, mode="live"):
    """Écrit startups.json, duplicates.json, news.json et status.json ; renvoie le statut."""
    now = now or utc_now()
    out_dir = Path(out_dir)
    generated = stamp(now)
    meta = {
        "generated_at": generated,
        "mode": mode,
        "weights": cfg["weights"],
        "thresholds": cfg["thresholds"],
        "rates_to_usd": cfg["rates_to_usd"],
        "rates_note": cfg["rates_note"],
    }
    write_json(out_dir / "startups.json",
               {"meta": meta, "startups": build_startups(conn, source_list, cfg, now)})
    write_json(out_dir / "duplicates.json", build_duplicates(conn))
    write_json(out_dir / "news.json", build_news(conn, source_list))
    status = build_status(conn, source_list, mode, now)
    write_json(out_dir / "status.json", status)
    return status
