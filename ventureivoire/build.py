"""Construit dist/ : la copie du site que GitHub Pages publie."""

import hashlib
import json
import shutil
from pathlib import Path

REQUIRED = ["index.html", "app.js", "core.js", "app.css", "data/config.json"]
VERSIONED = ["app.css", "core.js", "app.js"]


def build_site(site_dir, out_dir):
    """Copie le site, ajoute un hash d'URL aux scripts et styles et vérifie les fichiers.

    Le hash force les navigateurs à recharger scripts et styles dès qu'ils changent,
    pour que la page et son code ne soient jamais décalés après une mise à jour.
    Renvoie la liste des avertissements (données absentes, mode démonstration).
    """
    site_dir, out_dir = Path(site_dir).resolve(), Path(out_dir).resolve()
    if out_dir == site_dir or site_dir in out_dir.parents:
        raise ValueError("Le dossier de sortie ne doit pas être dans le dossier du site.")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(site_dir, out_dir)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    for name in REQUIRED:
        if not (out_dir / name).is_file():
            raise FileNotFoundError("Fichier manquant : " + name)
    index = out_dir / "index.html"
    html = index.read_text(encoding="utf-8")
    for asset in VERSIONED:
        digest = hashlib.sha256((out_dir / asset).read_bytes()).hexdigest()[:10]
        quoted = '"%s"' % asset
        if quoted not in html:
            raise ValueError("index.html ne référence pas " + asset)
        html = html.replace(quoted, '"%s?v=%s"' % (asset, digest))
    index.write_text(html, encoding="utf-8")

    warnings = []
    missing = [f for f in ("startups.json", "status.json", "duplicates.json", "news.json")
               if not (out_dir / "data" / f).is_file()]
    if missing:
        warnings.append("Données absentes (%s) : le site affichera « Pas encore de données »."
                        % ", ".join(missing))
    status = out_dir / "data" / "status.json"
    if status.is_file():
        try:
            if json.loads(status.read_text(encoding="utf-8")).get("mode") == "demo":
                warnings.append("Les données publiées sont des données de DÉMONSTRATION fictives.")
        except ValueError:
            warnings.append("status.json est illisible.")
    return warnings
