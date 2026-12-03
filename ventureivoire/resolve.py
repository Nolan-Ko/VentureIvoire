"""Résolution d'entités : une même startup sous plusieurs noms, et doublons probables.

Deux règles, volontairement prudentes :
- À l'enregistrement, deux mentions sont la même startup si elles ont le même site web
  ou le même nom normalisé (« Acme Inc. » = « ACME »).
- Ensuite, les paires qui se ressemblent sans être fusionnées sont proposées comme
  doublons probables. Ce ne sont que des candidats : une personne décide.
"""

from collections import defaultdict

from .normalize import core_name, domain_of, norm_name

# En dessous de cette longueur, une lettre d'écart change de nom (Sendy / Senda) : on ne conclut pas.
MIN_FUZZY_LENGTH = 6

REASON_DOMAIN = "Même site web"
REASON_SUFFIX = "Même nom à un suffixe près (labs, technologies…)"
REASON_TYPO = "Noms presque identiques (une lettre d'écart)"


def within_one_edit(a, b):
    """Vrai si les deux chaînes diffèrent d'exactement une lettre (remplacée, ajoutée ou retirée)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = sorted((a, b), key=len)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1:]


def upsert_startup(conn, name, seen_at, website=None, description="", sector=None):
    """Crée la startup ou retrouve celle qui existe déjà ; renvoie son identifiant.

    Une valeur déjà connue n'est jamais écrasée : seules les cases vides sont complétées.
    """
    name = (name or "").strip()
    key = norm_name(name)
    if not key:
        raise ValueError("Nom de startup vide")
    domain = domain_of(website)

    row = None
    if domain:
        row = conn.execute(
            "SELECT * FROM startups WHERE domain = ? ORDER BY id LIMIT 1", (domain,)
        ).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM startups WHERE norm_name = ?", (key,)).fetchone()

    if row is None:
        cursor = conn.execute(
            "INSERT INTO startups(name, norm_name, website, domain, description, sector, first_seen, last_seen) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (name, key, website if domain else None, domain, description or "", sector,
             seen_at, seen_at),
        )
        return cursor.lastrowid

    updates = {}
    if seen_at > row["last_seen"]:
        updates["last_seen"] = seen_at
    if seen_at < row["first_seen"]:
        updates["first_seen"] = seen_at
    if not row["domain"] and domain:
        updates["website"], updates["domain"] = website, domain
    if not row["description"] and description:
        updates["description"] = description
    if not row["sector"] and sector:
        updates["sector"] = sector
    if updates:
        assignments = ", ".join("%s = ?" % column for column in updates)
        conn.execute(
            "UPDATE startups SET %s WHERE id = ?" % assignments, (*updates.values(), row["id"])
        )
    return row["id"]


def find_duplicate_pairs(rows):
    """Renvoie des tuples (id_a, id_b, raison, score) avec id_a < id_b, du plus sûr au moins sûr.

    `rows` : lignes de la table startups (id, name, norm_name, domain). La recherche des noms
    à une lettre près passe par un index des variantes « une lettre retirée » : deux noms à une
    lettre d'écart partagent forcément une variante, donc le coût reste linéaire.
    """
    items = {}
    by_domain = defaultdict(list)
    by_core = defaultdict(list)
    by_variant = defaultdict(set)
    for row in rows:
        core = core_name(row["name"])
        items[row["id"]] = {"id": row["id"], "norm": row["norm_name"], "core": core}
        if row["domain"]:
            by_domain[row["domain"]].append(row["id"])
        by_core[core].append(row["id"])
        if len(core) >= MIN_FUZZY_LENGTH:
            by_variant[core].add(row["id"])
            for i in range(len(core)):
                by_variant[core[:i] + core[i + 1:]].add(row["id"])

    pairs = {}

    def add(first, second, reason, score):
        a, b = sorted((first, second))
        if a != b and ((a, b) not in pairs or score > pairs[(a, b)][1]):
            pairs[(a, b)] = (reason, score)

    for ids in by_domain.values():
        for index, first in enumerate(ids):
            for second in ids[index + 1:]:
                add(first, second, REASON_DOMAIN, 1.0)
    for ids in by_core.values():
        for index, first in enumerate(ids):
            for second in ids[index + 1:]:
                if items[first]["norm"] != items[second]["norm"]:
                    add(first, second, REASON_SUFFIX, 0.95)
    for ids in by_variant.values():
        ordered = sorted(ids)
        for index, first in enumerate(ordered):
            for second in ordered[index + 1:]:
                if within_one_edit(items[first]["core"], items[second]["core"]):
                    add(first, second, REASON_TYPO, 0.85)

    return sorted(
        ((a, b, reason, score) for (a, b), (reason, score) in pairs.items()),
        key=lambda pair: (-pair[3], pair[0], pair[1]),
    )
