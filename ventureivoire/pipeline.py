"""Ingestion : transforme les éléments lus en startups, levées et mentions, puis cherche les doublons."""

import json
import sys
from datetime import datetime, timezone

from . import extract, resolve, sources as source_readers
from .db import set_meta
from .http import FetchError

ISO = "%Y-%m-%dT%H:%M:%SZ"
SAME_ROUND_WINDOW_DAYS = 60
SAME_AMOUNT_TOLERANCE = 0.05


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def stamp(moment=None):
    """Date ISO UTC. Accepte un datetime, une chaîne déjà formatée, ou rien (maintenant)."""
    if moment is None:
        moment = utc_now()
    if isinstance(moment, str):
        return moment
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime(ISO)


def _day(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d")
    except ValueError:
        return None


# ------------------------------------------------------------ levées


def _same_amount(old_amount, old_currency, amount, currency):
    if old_amount is None or amount is None:
        return True  # un article ajoute parfois le montant que l'autre ne donne pas
    if old_currency != currency:
        return False
    return abs(old_amount - amount) <= SAME_AMOUNT_TOLERANCE * max(old_amount, amount)


def _same_type(old_type, round_type):
    return old_type is None or round_type is None or old_type == round_type


def _close_dates(first, second):
    a, b = _day(first), _day(second)
    return a is None or b is None or abs((a - b).days) <= SAME_ROUND_WINDOW_DAYS


def record_round(conn, startup_id, funding, announced, article_id):
    """Enregistre une levée ; si le même tour est déjà connu, ajoute seulement la source."""
    for row in conn.execute("SELECT * FROM rounds WHERE startup_id = ?", (startup_id,)).fetchall():
        if (
            _same_type(row["round_type"], funding["round_type"])
            and _same_amount(row["amount"], row["currency"], funding["amount"], funding["currency"])
            and _close_dates(row["announced"], announced)
        ):
            investors = json.loads(row["investors"])
            for name in funding["investors"]:
                if name not in investors:
                    investors.append(name)
            conn.execute(
                "UPDATE rounds SET round_type = COALESCE(round_type, ?), "
                "amount = COALESCE(amount, ?), currency = COALESCE(currency, ?), "
                "amount_raw = COALESCE(amount_raw, ?), investors = ?, announced = MIN(announced, ?) "
                "WHERE id = ?",
                (funding["round_type"], funding["amount"], funding["currency"],
                 funding["amount_raw"], json.dumps(investors, ensure_ascii=False),
                 announced, row["id"]),
            )
            round_id = row["id"]
            break
    else:
        round_id = conn.execute(
            "INSERT INTO rounds(startup_id, round_type, amount, currency, amount_raw, investors, announced) "
            "VALUES(?,?,?,?,?,?,?)",
            (startup_id, funding["round_type"], funding["amount"], funding["currency"],
             funding["amount_raw"], json.dumps(funding["investors"], ensure_ascii=False), announced),
        ).lastrowid
    conn.execute(
        "INSERT OR IGNORE INTO round_sources(round_id, article_id) VALUES(?,?)", (round_id, article_id)
    )
    return round_id


# --------------------------------------------------------- ingestion


def ingest_items(conn, source, items, sectors, now_stamp):
    """Enregistre les éléments d'une source. Renvoie (nb_lus, nb_nouveaux).

    Tout article nouveau est conservé (c'est ce qui permet de ne pas le relire demain),
    mais seuls ceux qui annoncent une levée ou un lancement créent une startup.
    """
    seen = new = 0
    for item in items:
        seen += 1
        if conn.execute("SELECT 1 FROM articles WHERE url = ?", (item["url"],)).fetchone():
            continue
        published = item["published"] or now_stamp
        article_id = conn.execute(
            "INSERT INTO articles(source_key, url, title, summary, published, fetched_at, points) "
            "VALUES(?,?,?,?,?,?,?)",
            (source["key"], item["url"], item["title"], item["summary"], published,
             now_stamp, item["points"]),
        ).lastrowid
        new += 1

        sector = extract.classify_sector(item["title"] + ". " + item["summary"], sectors)
        funding = extract.extract_funding(item["title"], item["summary"])
        launch = None if funding else extract.extract_launch(item["title"])
        try:
            if funding:
                startup_id = resolve.upsert_startup(
                    conn, funding["company"], published, sector=sector)
                kind = "funding"
                record_round(conn, startup_id, funding, published[:10], article_id)
            elif launch:
                startup_id = resolve.upsert_startup(
                    conn, launch["name"], published, website=item["website"],
                    description=launch["description"], sector=sector)
                kind = "launch"
            else:
                continue
        except ValueError:
            continue  # nom inutilisable : l'article reste enregistré, sans startup
        conn.execute(
            "INSERT OR IGNORE INTO signals(startup_id, article_id, kind) VALUES(?,?,?)",
            (startup_id, article_id, kind),
        )
    return seen, new


def refresh_duplicates(conn):
    rows = conn.execute("SELECT id, name, norm_name, domain FROM startups").fetchall()
    pairs = resolve.find_duplicate_pairs(rows)
    conn.execute("DELETE FROM duplicate_candidates")
    conn.executemany(
        "INSERT INTO duplicate_candidates(a_id, b_id, reason, score) VALUES(?,?,?,?)", pairs
    )
    return len(pairs)


def run_sources(conn, source_list, fetcher, sectors, now=None):
    """Collecte chaque source activée ; une source en panne n'arrête pas les autres.

    `now` : datetime ou chaîne ISO. Renvoie une liste de dictionnaires
    {source, status, seen, new, error}, un par source activée.
    """
    now_stamp = stamp(now)
    outcomes = []
    for source in source_list:
        if not source.get("enabled", True):
            continue
        status, error, seen, new = "ok", None, 0, 0
        try:
            items = source_readers.collect(source, fetcher)
            seen, new = ingest_items(conn, source, items, sectors, now_stamp)
        except FetchError as problem:
            conn.rollback()
            status, error = "erreur", problem.category
        except source_readers.ParseError as problem:
            conn.rollback()
            status, error = "erreur", str(problem)
        except Exception as problem:  # une source défaillante ne doit jamais bloquer la publication
            conn.rollback()
            status, error = "erreur", "Erreur interne"
            print("Source %s : %s: %s" % (source["key"], type(problem).__name__, problem), file=sys.stderr)
        conn.execute(
            "INSERT INTO runs(source_key, started, finished, status, items_seen, items_new, error) "
            "VALUES(?,?,?,?,?,?,?)",
            (source["key"], now_stamp, now_stamp, status, seen, new, error),
        )
        conn.commit()
        outcomes.append(
            {"source": source["key"], "status": status, "seen": seen, "new": new, "error": error}
        )
    refresh_duplicates(conn)
    set_meta(conn, "last_run", now_stamp)
    conn.commit()
    return outcomes
