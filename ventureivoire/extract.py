"""Extraction par règles : repère les levées de fonds et les lancements dans des titres.

Aucune IA externe : des expressions régulières lisibles et testées. C'est volontairement
prudent. Mieux vaut manquer une levée que d'inventer une entreprise, donc en cas de doute
la fonction renvoie None.
"""

import re

# ---------------------------------------------------------------- montants

NUM = r"(?<![\d.,])(\d{1,3}(?:\s\d{3})+|\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)"

SYMBOL_RE = re.compile(
    r"(US\$|CA\$|\$|€|£)\s?" + NUM + r"\s?(billion|million|thousand|bn|mn|m|b|k)?\b",
    re.I,
)
WORD_RE = re.compile(
    NUM
    + r"\s?(milliards?|millions?|mille|md|bn|mn|m|k)?\s?(?:d['’]\s?|de\s+)?"
    + r"(euros?\b|dollars?\b|us\s?dollars?\b|fcfa\b|xof\b|francs?\s+cfa\b|usd\b|eur\b|gbp\b|livres?\b|€|\$)",
    re.I,
)

MULTIPLIERS = {
    "billion": 1e9, "milliard": 1e9, "milliards": 1e9, "md": 1e9, "bn": 1e9, "b": 1e9,
    "million": 1e6, "millions": 1e6, "mn": 1e6, "m": 1e6,
    "thousand": 1e3, "mille": 1e3, "k": 1e3,
}

CURRENCIES = {
    "$": "USD", "us$": "USD", "ca$": "CAD", "€": "EUR", "£": "GBP",
    "euro": "EUR", "euros": "EUR", "eur": "EUR",
    "dollar": "USD", "dollars": "USD", "usd": "USD",
    "fcfa": "XOF", "xof": "XOF", "franc cfa": "XOF", "francs cfa": "XOF",
    "gbp": "GBP", "livre": "GBP", "livres": "GBP",
}


def parse_number(text):
    text = re.sub(r"\s", "", text.strip())
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", text):
        return float(re.sub(r"[.,]", "", text))
    return float(text.replace(",", "."))


def _currency(token):
    token = re.sub(r"\s+", " ", token.strip().lower())
    if token.startswith("us ") or token.startswith("us"):
        token = "dollars" if "dollar" in token else token
    return CURRENCIES.get(token)


def find_amount(text):
    """Renvoie (valeur, devise, texte brut, position) du premier montant, ou None."""
    candidates = []
    for pattern in (SYMBOL_RE, WORD_RE):
        for match in pattern.finditer(text):
            if pattern is SYMBOL_RE:
                number, suffix, symbol = match.group(2), match.group(3), match.group(1)
            else:
                number, suffix, symbol = match.group(1), match.group(2), match.group(3)
            currency = _currency(symbol)
            if not currency:
                continue
            try:
                value = parse_number(number)
            except ValueError:
                continue
            if suffix:
                value *= MULTIPLIERS.get(suffix.lower(), 1)
            elif value < 1000:
                continue  # « 5 $ » sans unité n'est pas une levée
            candidates.append((match.start(), value, currency, match.group(0).strip()))
            break
    if not candidates:
        return None
    start, value, currency, raw = min(candidates)
    return value, currency, raw, start


# ------------------------------------------------------------------ tours

ROUND_PATTERNS = [
    ("pre-seed", r"pre[- ]?seed|pré[- ]?amorçage"),
    ("seed", r"\bseed\b|\bamorçage\b"),
    ("series-a", r"\bseries\s+a\b|\bs[ée]rie\s+a\b"),
    ("series-b", r"\bseries\s+b\b|\bs[ée]rie\s+b\b"),
    ("series-c", r"\bseries\s+c\b|\bs[ée]rie\s+c\b"),
    ("series-d", r"\bseries\s+d\b|\bs[ée]rie\s+d\b"),
    ("series-e", r"\bseries\s+e\b|\bs[ée]rie\s+e\b"),
    ("angel", r"\bangel\b|business angels?"),
    ("bridge", r"\bbridge\b"),
    ("grant", r"\bgrant\b|\bsubvention\b"),
    ("debt", r"venture debt|\bdebt\b|\bdette\b|credit facility"),
]
ROUND_RES = [(name, re.compile(pattern, re.I)) for name, pattern in ROUND_PATTERNS]


def find_round(text):
    for name, pattern in ROUND_RES:
        if pattern.search(text):
            return name
    return None


# ---------------------------------------------------------------- verbes

STRONG = (
    r"raises|raised|raising|secures|secured|closes|closed|"
    r"lève|lèvent|a levé|levé|boucle|bouclé|sécurise"
)
WEAK = (
    r"lands|landed|bags|bagged|nabs|nabbed|snags|scores|gets|receives|received|banks|"
    r"announces|announced|unveils|picks up|pulls in|wins|grabs|rakes in|obtains|"
    r"annonce|décroche|réalise|obtient"
)
VERB_RE = re.compile(r"\b(?:(%s)|(%s))\b" % (STRONG, WEAK), re.I)
FUNDING_WORDS_RE = re.compile(
    r"funding|financing|investment|round|levée|financement|investissement", re.I
)

# ----------------------------------------------------------------- noms

DESCRIPTORS = {
    "startup", "start-up", "fintech", "healthtech", "edtech", "agritech", "insurtech",
    "proptech", "cleantech", "medtech", "regtech", "legaltech", "foodtech", "company",
    "platform", "firm", "maker", "developer", "provider", "e-commerce", "ecommerce",
    "marketplace", "scaleup", "scale-up",
}
STOP_FIRST = {
    "the", "a", "an", "this", "that", "these", "those", "its", "our", "your", "new",
    "how", "why", "what", "when", "who", "where", "is", "are", "will", "can", "should",
    "le", "la", "les", "un", "une", "cette", "ce",
}
STOP_NAMES = {"company", "startup", "it", "he", "she", "they", "firm", "entreprise"}


def clean_company(prefix):
    """Extrait un nom d'entreprise plausible du début d'un titre, ou None."""
    text = prefix
    if ":" in text:
        text = text.rsplit(":", 1)[1]
    text = re.split(r"\s*[,;(–—]\s*|\s+-\s+", text.strip())[0].strip()
    tokens = text.split()
    last_descriptor = -1
    for index, token in enumerate(tokens):
        word = token.lower().strip(",.")
        if word in DESCRIPTORS or word.endswith("-based"):
            last_descriptor = index
    if 0 <= last_descriptor < len(tokens) - 1:
        tokens = tokens[last_descriptor + 1:]
    if not 1 <= len(tokens) <= 5:
        return None
    first = tokens[0]
    if first.lower() in STOP_FIRST:
        return None
    if not (first[0].isupper() or first[0].isdigit() or any(c.isupper() for c in first[1:])):
        return None
    name = " ".join(tokens).strip(" -–—:'\"“”‘’")
    if len(name) < 2 or len(name) > 60 or name.lower() in STOP_NAMES:
        return None
    if re.fullmatch(r"[\d\W]+", name):
        return None
    return name


# ------------------------------------------------------------ investisseurs

LED_RE = re.compile(
    r"(?:co-led by|led by|dirigée? par|menée? par|conduite? par)\s+(.+?)"
    r"(?:\s+(?:with|and participation|avec|et la participation)\b|[.;]|$)",
    re.I,
)
PART_RE = re.compile(
    r"(?:participation from|participation of|backed by|soutenue? par|"
    r"avec la participation de)\s+(.+?)(?:[.;]|$)",
    re.I,
)
SPLIT_RE = re.compile(r",\s*(?:and\s+|et\s+)?|\s+and\s+|\s+et\s+|\s+&\s+")
GENERIC_INVESTORS = {
    "existing investors", "investors", "others", "other investors", "angels",
    "investisseurs existants", "d'autres investisseurs",
}


def find_investors(text):
    names = []
    for pattern in (LED_RE, PART_RE):
        match = pattern.search(text)
        if not match:
            continue
        for part in SPLIT_RE.split(match.group(1)):
            name = part.strip(" -–—:'\"“”")
            name = re.sub(r"^(?:and|et|with|from)\s+", "", name, flags=re.I)
            if not name or name.lower() in GENERIC_INVESTORS:
                continue
            if not (name[0].isupper() or name[0].isdigit()) or len(name.split()) > 5:
                continue
            if name not in names:
                names.append(name)
    return names[:8]


# ---------------------------------------------------------------- levées


def extract_funding(title, summary=""):
    """Renvoie un dictionnaire décrivant la levée annoncée par un titre, ou None."""
    title = (title or "").strip()
    if not title or "?" in title:
        return None
    verb = VERB_RE.search(title)
    if not verb:
        return None
    company = clean_company(title[: verb.start()])
    if not company:
        return None

    snippet = (summary or "")[:300]
    amount = find_amount(title) or find_amount(snippet)
    round_type = find_round(title) or find_round(snippet)
    if amount is None and round_type is None:
        return None
    is_strong = verb.group(1) is not None
    if not is_strong and not (round_type or FUNDING_WORDS_RE.search(title)):
        return None
    if amount and find_amount(title) and amount[3] < verb.start():
        return None  # le montant précède le verbe : phrase d'un autre type

    return {
        "company": company,
        "round_type": round_type,
        "amount": amount[0] if amount else None,
        "currency": amount[1] if amount else None,
        "amount_raw": amount[2] if amount else None,
        "investors": find_investors(title + ". " + snippet),
    }


# ------------------------------------------------------------ lancements

HN_TITLE_RE = re.compile(r"^(?:show|launch) hn:\s*(.+)$", re.I)
YC_RE = re.compile(r"\s*\((?:yc\s*)?[a-z]?\d{2}[^)]*\)\s*$|\s*\(yc[^)]*\)\s*$", re.I)
NOT_A_NAME = {"i", "my", "we", "our", "a", "an", "the", "how", "this", "show", "using"}


def extract_launch(title):
    """Titres « Show HN: Nom – description » ou « Launch HN: Nom (YC S24) – description »."""
    match = HN_TITLE_RE.match((title or "").strip())
    if not match:
        return None
    rest = match.group(1)
    parts = re.split(r"\s+[–—-]\s+|:\s+", rest, maxsplit=1)
    if len(parts) < 2:
        return None
    name = YC_RE.sub("", parts[0]).strip(" -–—:'\"“”")
    description = parts[1].strip()
    words = name.split()
    if not 1 <= len(words) <= 4 or words[0].lower() in NOT_A_NAME:
        return None
    if not (name[0].isupper() or name[0].isdigit() or any(c.isupper() for c in name[1:])):
        return None
    return {"name": name, "description": description[:200]}


# --------------------------------------------------------------- secteurs


def classify_sector(text, sectors):
    """Renvoie le secteur dont le plus de mots-clés apparaissent dans le texte, ou None."""
    lowered = (text or "").lower()
    best, best_hits = None, 0
    for sector, keywords in sectors.items():
        hits = sum(
            1
            for keyword in keywords
            if re.search(r"(?<!\w)" + re.escape(keyword.lower()) + r"(?!\w)", lowered)
        )
        if hits > best_hits:
            best, best_hits = sector, hits
    return best
