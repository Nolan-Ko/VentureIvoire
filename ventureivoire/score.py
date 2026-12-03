"""Score préliminaire d'une startup, expliqué facteur par facteur.

Ce n'est pas une évaluation d'investissement : il résume la quantité et la solidité des
signaux publics trouvés. Règle centrale : une information absente n'est PAS un zéro. Le
facteur est alors « non communiqué » (ratio None), il rapporte 0 point, il est listé dans
`missing` et il baisse la confiance. Rien n'est estimé ni inventé.
"""

import math
from datetime import datetime, timezone

LABELS = {
    "funding": "Montant levé",
    "evidence": "Solidité des preuves",
    "attention": "Attention de la communauté",
    "investors": "Investisseurs identifiés",
    "recency": "Fraîcheur",
}
EVIDENCE_BASE = {"reported": 0.4, "company-announced": 0.55, "regulatory": 0.8}
EVIDENCE_NAMES = {
    "reported": "presse",
    "company-announced": "annonce de l'entreprise",
    "regulatory": "dépôt officiel",
}
EVIDENCE_RANK = {"reported": 0, "company-announced": 1, "regulatory": 2}
DEFAULT_FUNDING_FLOOR_USD = 100_000
MENTIONS_FOR_FULL_ATTENTION = 5
HN_POINTS_FOR_FULL_ATTENTION = 200
INVESTORS_FOR_FULL_SCORE = 3

VERDICT_PRIORITY = "À examiner en priorité"
VERDICT_WATCH = "À surveiller"
VERDICT_WEAK = "Signal faible"
VERDICT_UNKNOWN = "Données insuffisantes"


def parse_iso(value):
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def to_usd(amount, currency, rates):
    if amount is None or currency not in rates:
        return None
    return amount * rates[currency]


def spaced(number):
    return format(int(round(number)), ",").replace(",", " ")


def plural(count, singular, many):
    return singular if count == 1 else many


def funding_ratio(usd, full_points_usd, floor_usd):
    """Échelle logarithmique : passer de 1 à 10 M$ compte autant que de 100 k$ à 1 M$."""
    if usd <= floor_usd:
        return 0.0
    return min(1.0, math.log(usd / floor_usd) / math.log(full_points_usd / floor_usd))


def score_startup(info, cfg, now):
    """`info` : {rounds: [{amount, currency, investors}], articles: [{source_key, evidence, points, published}]}."""
    weights, rates = cfg["weights"], cfg["rates_to_usd"]
    rounds, articles = info.get("rounds", []), info.get("articles", [])
    factors = []

    def add(key, ratio, detail):
        weight = weights[key]
        points = 0.0 if ratio is None else round(weight * max(0.0, min(1.0, ratio)), 1)
        factors.append(
            {
                "key": key,
                "label": LABELS[key],
                "weight": weight,
                "ratio": None if ratio is None else round(max(0.0, min(1.0, ratio)), 3),
                "points": points,
                "detail": detail,
            }
        )

    # Montant levé
    usd_amounts = [
        usd
        for usd in (to_usd(r.get("amount"), r.get("currency"), rates) for r in rounds)
        if usd is not None
    ]
    if usd_amounts:
        biggest = max(usd_amounts)
        floor = cfg.get("funding_floor_usd", DEFAULT_FUNDING_FLOOR_USD)
        add("funding", funding_ratio(biggest, cfg["funding_full_points_usd"], floor),
            "Plus grosse levée connue : environ %s $ (conversion indicative)." % spaced(biggest))
    else:
        add("funding", None, "Montant non communiqué.")

    # Solidité des preuves
    if articles:
        source_keys = {a["source_key"] for a in articles}
        kinds = [a.get("evidence") or "reported" for a in articles]
        best = max(kinds, key=lambda k: EVIDENCE_RANK.get(k, 0))
        ratio = min(1.0, EVIDENCE_BASE.get(best, 0.4) + 0.2 * (len(source_keys) - 1))
        add("evidence", ratio, "%d mention(s) dans %d source(s) ; meilleure nature de preuve : %s." % (
            len(articles), len(source_keys), EVIDENCE_NAMES.get(best, best)))
    else:
        add("evidence", None, "Aucune source.")

    # Attention de la communauté
    if articles:
        points = max((a.get("points") or 0 for a in articles), default=0)
        ratio = max(len(articles) / MENTIONS_FOR_FULL_ATTENTION, points / HN_POINTS_FOR_FULL_ATTENTION)
        detail = "%d mention(s)." % len(articles)
        if points:
            detail = "%d mention(s), jusqu'à %d points sur Hacker News." % (len(articles), points)
        add("attention", ratio, detail)
    else:
        add("attention", None, "Aucune mention.")

    # Investisseurs identifiés
    investors = {name for r in rounds for name in (r.get("investors") or [])}
    if investors:
        add("investors", len(investors) / INVESTORS_FOR_FULL_SCORE,
            "%d investisseur(s) nommé(s)." % len(investors))
    else:
        add("investors", None, "Investisseurs non communiqués.")

    # Fraîcheur
    dates = [d for d in (parse_iso(a.get("published")) for a in articles) if d is not None]
    if dates:
        days = max(0, (now - max(dates)).days)
        ratio = 1.0 if days <= 7 else 0.6 if days <= 30 else 0.3 if days <= 90 else 0.0
        add("recency", ratio, "Dernière mention il y a %d jour(s)." % days)
    else:
        add("recency", None, "Date inconnue.")

    known = sum(1 for f in factors if f["ratio"] is not None)
    total = round(sum(f["points"] for f in factors))
    thresholds = cfg["thresholds"]
    if known < 3:
        verdict = VERDICT_UNKNOWN
    elif total >= thresholds["priority"]:
        verdict = VERDICT_PRIORITY
    elif total >= thresholds["watch"]:
        verdict = VERDICT_WATCH
    else:
        verdict = VERDICT_WEAK
    return {
        "total": total,
        "verdict": verdict,
        "confidence": "élevée" if known >= 4 else "moyenne" if known == 3 else "faible",
        "factors": factors,
        "missing": [f["label"] for f in factors if f["ratio"] is None],
    }
