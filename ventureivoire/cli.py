"""Ligne de commande : python -m ventureivoire <commande>."""

import argparse
import sys
from datetime import datetime, timezone

from . import config, db, demo, export, pipeline
from .http import FetchError, fetch
from . import sources as source_readers


def _live_fetcher():
    agent = config.user_agent()
    return lambda url, source: fetch(url, agent)


def cmd_init_db(args):
    db.connect(config.db_path()).close()
    print("Base prête :", config.db_path())
    return 0


def cmd_run(args):
    source_list = config.load_sources()
    scoring = config.load_scoring()
    conn = db.connect(config.db_path())
    now = datetime.now(timezone.utc)
    summary = pipeline.run_sources(
        conn, source_list, _live_fetcher(), scoring["sectors"],
        now=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    db.set_meta(conn, "last_collect", now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    conn.commit()
    for line in summary:
        print("%-22s %-7s lus=%-4d nouveaux=%-4d %s" % (
            line["source"], line["status"], line["seen"], line["new"], line["error"] or ""))
    export.export_site(conn, config.site_data_dir(), source_list, scoring, now=now)
    print("Fichiers du site écrits dans", config.site_data_dir())
    failed = [s for s in summary if s["status"] != "ok"]
    # Quelques sources en échec ne doivent pas empêcher la publication ; toutes en échec, si.
    return 1 if summary and len(failed) == len(summary) else 0


def cmd_export(args):
    source_list = config.load_sources()
    conn = db.connect(config.db_path())
    export.export_site(conn, config.site_data_dir(), source_list, config.load_scoring())
    print("Fichiers du site écrits dans", config.site_data_dir())
    return 0


def cmd_demo(args):
    path = config.demo_db_path()
    for suffix in ("", "-wal", "-shm"):
        path.with_name(path.name + suffix).unlink(missing_ok=True)
    scoring = config.load_scoring()
    conn = db.connect(path)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    summary = pipeline.run_sources(
        conn, demo.DEMO_SOURCES, demo.make_fetcher(now), scoring["sectors"], now=stamp)
    db.set_meta(conn, "last_collect", stamp)
    conn.commit()
    status = export.export_site(
        conn, config.site_data_dir(), demo.DEMO_SOURCES, scoring, now=now, mode="demo")
    for line in summary:
        print("%-14s lus=%-3d nouveaux=%-3d" % (line["source"], line["seen"], line["new"]))
    print("%d startups, %d levées, %d doublon(s) probable(s)." % (
        status["counts"]["startups"], status["counts"]["rounds"], status["counts"]["duplicates"]))
    print("Données FICTIVES écrites dans", config.site_data_dir())
    return 0


def _open(args):
    return db.connect(config.demo_db_path() if args.demo else config.db_path())


def cmd_status(args):
    conn = _open(args)
    for table in ("startups", "articles", "rounds", "duplicate_candidates"):
        print("%-22s %d" % (table, conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]))
    print("Dernière collecte :", db.get_meta(conn, "last_collect", "jamais"))
    return 0


def cmd_duplicates(args):
    conn = _open(args)
    rows = conn.execute(
        "SELECT d.reason, d.score, a.name AS a_name, b.name AS b_name"
        " FROM duplicate_candidates d JOIN startups a ON a.id = d.a_id"
        " JOIN startups b ON b.id = d.b_id ORDER BY d.score DESC").fetchall()
    if not rows:
        print("Aucun doublon probable.")
    for row in rows:
        print("%.2f  %s  <->  %s   (%s)" % (row["score"], row["a_name"], row["b_name"], row["reason"]))
    return 0


def cmd_check_sources(args):
    fetcher = _live_fetcher()
    ok = True
    for source in config.load_sources():
        if not source.get("enabled", True):
            print("%-22s désactivée" % source["key"])
            continue
        try:
            items = source_readers.collect(source, fetcher)
            print("%-22s OK       %d élément(s)" % (source["key"], len(items)))
        except FetchError as failure:
            ok = False
            print("%-22s ÉCHEC    %s" % (source["key"], failure.category))
        except source_readers.ParseError as failure:
            ok = False
            print("%-22s ÉCHEC    %s" % (source["key"], failure))
    return 0 if ok else 1


def cmd_build(args):
    from .build import build_site
    out = config.ROOT / "dist"
    warnings = build_site(config.ROOT / "site", out)
    for text in warnings:
        print("Attention :", text)
    print("Site construit dans", out)
    return 0


def cmd_serve(args):
    import functools
    import http.server
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(config.ROOT / "site"))
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print("Site local : http://127.0.0.1:%d   (Ctrl+C pour arrêter)" % args.port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
    return 0


COMMANDS = {
    "init-db": (cmd_init_db, "crée la base SQLite"),
    "run": (cmd_run, "collecte les sources, met à jour la base et écrit les fichiers du site"),
    "export": (cmd_export, "réécrit les fichiers du site depuis la base"),
    "demo": (cmd_demo, "génère des données fictives hors ligne pour essayer le site"),
    "status": (cmd_status, "affiche les compteurs de la base"),
    "duplicates": (cmd_duplicates, "liste les doublons probables"),
    "check-sources": (cmd_check_sources, "teste chaque source activée"),
    "build": (cmd_build, "construit dist/, la copie du site à publier"),
    "serve": (cmd_serve, "affiche le site sur http://127.0.0.1:8000"),
}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ventureivoire", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (_, help_text) in COMMANDS.items():
        command = sub.add_parser(name, help=help_text)
        if name == "serve":
            command.add_argument("--port", type=int, default=8000, help="port local (8000 par défaut)")
        if name in ("status", "duplicates"):
            command.add_argument("--demo", action="store_true",
                                 help="lit la base de démonstration au lieu de la vraie base")
    args = parser.parse_args(argv)
    return COMMANDS[args.command][0](args)


if __name__ == "__main__":
    sys.exit(main())
