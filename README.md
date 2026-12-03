# VentureIvoire

Un site de veille sur les startups et les levées de fonds, construit à partir de sources publiques gratuites.
Il se compose de trois parties qui se suivent :

| Partie | Dossier | Rôle |
|---|---|---|
| **Moteur de découverte** | `ventureivoire/` (Python, aucune dépendance à installer) | Lit des flux RSS et Hacker News, repère les levées et les lancements, fusionne les doublons, calcule un score expliqué, écrit des fichiers JSON. |
| **Site** | `site/` (HTML, CSS et JavaScript, sans framework) | Affiche ces fichiers : tableau de bord, découverte, doublons, et un espace personnel (suivi, scorecard, pipeline). |
| **Automatisation** | `.github/workflows/` | Chaque jour, GitHub collecte, reconstruit le site et le publie gratuitement sur GitHub Pages. Rien ne tourne sur votre ordinateur. |

Aucune clé d'API, aucun serveur, aucune base à héberger. La base SQLite est conservée entre deux exécutions sur une branche du dépôt.

## Essayer tout de suite (données fictives, hors ligne)

Il faut Python 3.10 ou plus récent.

```sh
python -m ventureivoire demo     # génère des données FICTIVES dans site/data/
python -m ventureivoire serve    # ouvre http://127.0.0.1:8000
```

Le site affiche un bandeau « Données de démonstration » tant que ces données sont là. Les entreprises de l'exemple sont inventées.

## Mettre en ligne (une seule fois)

1. Créez un dépôt GitHub **public** (Pages et Actions y sont gratuits) et envoyez-y tout ce dossier sur la branche `main`.
2. Dépôt > **Settings > Pages > Build and deployment > Source** : choisissez **GitHub Actions**.
3. Onglet **Actions** > « Collecte quotidienne et publication » > **Run workflow**. Ce premier lancement manuel fait la vraie collecte.
4. Ouvrez le journal de l'étape « Vérifier les sources » : elle indique pour chaque source si elle répond (OK ou ÉCHEC). Désactivez ou corrigez dans `config/sources.json` celles qui échouent.
5. Facultatif : Settings > Secrets and variables > Actions > **Variables** > `VIV_USER_AGENT` avec, par exemple, `VentureIvoire/1.0 (votre nom, contact@exemple.org)`. Sans elle, un nom générique est utilisé. N'y mettez une adresse e-mail que si vous le décidez.

Ensuite, le site se met à jour tous les jours à 07 h 17 UTC. Un simple changement de code republie sans collecter.

> GitHub peut désactiver les workflows planifiés d'un dépôt public sans aucune activité pendant 60 jours. Si le site ne se met plus à jour, réactivez le workflow dans l'onglet Actions.

## Personnaliser

- **Sources** : `config/sources.json`. Ajoutez un flux RSS en copiant un bloc `"type": "rss"`. Mettez `"enabled": false` pour en couper un. Testez avec `python -m ventureivoire check-sources`.
- **Score** : `config/scoring.json`. Poids (somme = 100), seuils « À examiner en priorité » et « À surveiller », secteurs et mots-clés.
- **FCFA** : les montants sont aussi affichés en FCFA avec des taux **fixes et indicatifs** (1 € = 655,957 FCFA, parité officielle). Les autres taux sont à mettre à jour à la main dans `config/scoring.json`.
- **Espace personnel** : `site/data/config.json` (étapes du pipeline, priorités, grille du scorecard).

## Comment ça marche

1. **Collecte** : chaque source est lue ; une source en panne n'arrête pas les autres. Les articles déjà vus sont ignorés.
2. **Extraction par règles** (`ventureivoire/extract.py`) : un titre comme « Kora Pay raises $4.5M seed round led by Atlas Ventures » donne l'entreprise, le montant, la devise, le tour et les investisseurs. Pas d'IA externe : des règles lisibles et testées.
3. **Fusion** : une même startup citée sous plusieurs noms (« Acme Inc. » et « ACME », ou deux noms avec le même site web) est enregistrée une fois. Une même levée annoncée par deux médias devient une seule levée avec deux sources.
4. **Doublons probables** : les noms qui diffèrent d'un suffixe (« Solara Grid » et « Solara Grid Technologies ») ou d'une lettre sont proposés à la relecture. Rien n'est fusionné sans vous.
5. **Score préliminaire** (sur 100) : montant levé, solidité des preuves, attention, investisseurs, fraîcheur. **Une information absente n'est pas un zéro** : le facteur affiche « Non communiqué », la confiance baisse, et sous trois facteurs connus le verdict est « Données insuffisantes ».
6. **Export** : le moteur écrit `site/data/*.json`, que le site lit. Votre liste, vos notes et vos scores restent dans **votre navigateur** (sauvegarde et restauration dans « Mes startups »).

## Limites à connaître

- **Les sources réelles n'ont pas pu être testées depuis l'environnement où ce projet a été construit** (réseau bloqué). Le moteur est testé sur des flux d'exemple. Les adresses de Techpoint Africa, Disrupt Africa et EU-Startups sont à vérifier au premier lancement (étape 4 ci-dessus).
- L'extraction lit des titres avec des règles simples : elle **manque des levées plutôt que d'en inventer**, mais elle peut se tromper sur un nom ou un montant. Chaque levée affichée renvoie vers ses articles pour vérification.
- Un montant levé n'est ni une valorisation ni un chiffre d'affaires. Le score n'est pas une recommandation d'investissement.
- Respectez les conditions d'utilisation des sources : seuls les titres, liens et courts résumés sont conservés.

## Commandes

```sh
python -m ventureivoire demo            # données fictives pour essayer
python -m ventureivoire run             # collecte réelle + écriture des fichiers du site
python -m ventureivoire export          # réécrit les fichiers du site depuis la base
python -m ventureivoire check-sources   # teste chaque source activée
python -m ventureivoire duplicates      # liste les doublons probables
python -m ventureivoire status          # compteurs de la base
python -m ventureivoire build           # construit dist/, la copie à publier
python -m ventureivoire serve           # site local sur http://127.0.0.1:8000

python -m unittest discover -s tests -t .   # tests du moteur
node --test "tests/*.test.mjs"              # tests du site (Node 20 ou plus)
```

## Organisation

```text
ventureivoire/        moteur : sources, extract, resolve, score, pipeline, export, cli
config/         sources.json et scoring.json
sample/         flux FICTIFS utilisés par `demo`
site/           le site (index.html, app.js, core.js, app.css, data/config.json)
tests/          tests Python et JavaScript
.github/        collecte quotidienne + publication, et tests
```
