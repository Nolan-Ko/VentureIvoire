/* VentureIvoire : vues et interactions. Les données viennent de data/*.json ; l'espace personnel reste dans ce navigateur. */
(function () {
  "use strict";
  const V = window.VCR;
  const E = V.esc;
  const app = document.getElementById("app");
  const S = {
    cfg: null, meta: null, startups: [], status: null, duplicates: [], news: [],
    ws: V.emptyWorkspace(), now: new Date(), saveFailed: false,
    filters: { q: "", sector: "", minScore: 0, withAmount: false, sort: "score" },
  };
  const byId = (id) => S.startups.find((s) => String(s.id) === String(id));

  /* ------------------------------------------------------------ chargement */

  async function getJson(file, optional) {
    const res = await fetch("data/" + file, { cache: "no-cache" });
    if (res.status === 404 && optional) return null;
    if (!res.ok) throw new Error("Impossible de charger " + file + " (code " + res.status + ").");
    return res.json();
  }

  async function load() {
    try {
      S.cfg = await getJson("config.json");
      const [startups, status, duplicates, news] = await Promise.all([
        getJson("startups.json", true), getJson("status.json", true),
        getJson("duplicates.json", true), getJson("news.json", true),
      ]);
      if (startups) { S.meta = startups.meta; S.startups = startups.startups || []; }
      S.status = status; S.duplicates = duplicates || []; S.news = news || [];
      S.ws = V.loadWorkspace(window.localStorage, S.cfg);
    } catch (error) {
      app.innerHTML = '<div class="empty"><h1>Chargement impossible</h1><p class="error">' + E(error.message) +
        '</p><p>Ouvrez le site depuis un serveur (<code>python -m ventureivoire serve</code>) et non en double-cliquant sur le fichier.</p></div>';
      return false;
    }
    return true;
  }

  function persist() {
    const ok = V.saveWorkspace(window.localStorage, S.ws);
    if (!ok && !S.saveFailed) {
      S.saveFailed = true;
      toast("Ce navigateur bloque l'enregistrement (navigation privée ou stockage plein). Sauvegardez votre espace en JSON pour ne rien perdre.");
    }
    updateCounts();
  }

  function toast(message) {
    const old = document.querySelector(".toast");
    if (old) old.remove();
    const node = document.createElement("div");
    node.className = "toast"; node.setAttribute("role", "status"); node.textContent = message;
    document.body.appendChild(node);
    setTimeout(() => node.remove(), 5000);
  }

  function updateCounts() {
    const n = Object.keys(S.ws.tracked).length;
    document.getElementById("count-suivi").textContent = n ? String(n) : "";
  }

  function updateBadge() {
    const badge = document.getElementById("modebadge");
    if (!S.status) { badge.textContent = "Aucune donnée pour l'instant."; return; }
    if (S.status.mode === "demo") {
      badge.innerHTML = '<span class="demo">Données de démonstration</span><br>Entreprises fictives, à ne pas utiliser pour décider.';
    } else {
      badge.innerHTML = "<strong>Sources publiques</strong><br>Mise à jour : " + E(V.fmtAge(S.status.last_collect || S.status.generated_at, S.now).toLowerCase());
    }
  }

  /* --------------------------------------------------------------- éléments */

  const cls = (total) => (total >= S.meta.thresholds.priority ? "" : total >= S.meta.thresholds.watch ? "watch" : "weak");
  const scoreBar = (s) =>
    '<span class="scorebar"><b>' + s.score.total + '</b><span class="track" aria-hidden="true"><span class="fill ' + cls(s.score.total) +
    '" style="width:' + s.score.total + '%"></span></span></span>';

  function amountHtml(round) {
    if (!round || round.amount == null) return '<span class="amt muted">Non communiqué</span>';
    const fcfa = V.fmtFcfa(round.amount, round.currency, S.meta.rates_to_usd);
    return '<span class="amt"><b>' + E(V.fmtAmount(round.amount, round.currency)) + "</b>" + (fcfa ? '<span class="sub">' + E(fcfa) + "</span>" : "") + "</span>";
  }

  const link = (s) => '<a href="#startup/' + s.id + '">' + E(s.name) + "</a>";
  const empty = (title, body) => '<div class="empty"><h2>' + E(title) + "</h2>" + body + "</div>";
  const noData = () => empty("Pas encore de données",
    "<p>Le site n'a trouvé aucun fichier de données. Pour l'essayer tout de suite avec des exemples fictifs, lancez :</p>" +
    "<p><code>python -m ventureivoire demo</code></p><p>Pour collecter de vraies sources : <code>python -m ventureivoire run</code>.</p>");

  /* ------------------------------------------------------------ vue radar */

  function radar(list) {
    const W = 760, H = 380, m = { l: 48, r: 16, t: 14, b: 46 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b, MAXAGE = 120;
    const t = S.meta.thresholds;
    const X = (age) => m.l + (1 - Math.min(age, MAXAGE) / MAXAGE) * iw;
    const Y = (score) => m.t + (1 - score / 100) * ih;
    const rad = (usd) => (usd ? 6 + 12 * Math.min(1, Math.max(0, (Math.log10(usd) - 5) / (Math.log10(2e7) - 5))) : 7);
    let g = "";
    [0, 25, 50, 75, 100].forEach((v) => { g += '<line x1="' + m.l + '" x2="' + (W - m.r) + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="var(--filet)" stroke-width="1"/><text x="' + (m.l - 8) + '" y="' + (Y(v) + 4) + '" text-anchor="end">' + v + "</text>"; });
    [[t.watch, "À surveiller"], [t.priority, "À examiner en priorité"]].forEach(([v, label]) => {
      g += '<line x1="' + m.l + '" x2="' + (W - m.r) + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="var(--faible)" stroke-width="1.4" stroke-dasharray="5 4"/>' +
        '<text x="' + (m.l + 6) + '" y="' + (Y(v) - 5) + '">' + E(label) + " (" + v + ")</text>";
    });
    [0, 30, 60, 90, 120].forEach((d) => { g += '<text x="' + X(d) + '" y="' + (H - m.b + 18) + '" text-anchor="' + (d === 0 ? "end" : d === 120 ? "start" : "middle") + '">' + (d === 0 ? "aujourd'hui" : d === 120 ? "120 jours et plus" : d + " jours") + "</text>"; });
    g += '<text x="' + (m.l + iw / 2) + '" y="' + (H - 6) + '" text-anchor="middle">Dernière mention (plus récent à droite)</text>';
    g += '<text transform="translate(12 ' + (m.t + ih / 2) + ') rotate(-90)" text-anchor="middle">Score préliminaire</text>';

    const pts = list.map((s) => {
      const age = V.daysSince(s.last_seen, S.now); const usd = s.largest_round_usd;
      return { s, x: X(age == null ? MAXAGE : age), y: Y(s.score.total), r: rad(usd), hollow: usd == null };
    }).sort((a, b) => b.r - a.r);
    let dots = "";
    pts.forEach((p) => {
      const color = p.s.score.total >= t.priority ? "var(--lagune)" : p.s.score.total >= t.watch ? "var(--signal)" : "var(--faible)";
      const label = p.s.name + ", score " + p.s.score.total + ", " + (p.hollow ? "montant non communiqué" : V.fmtAmount(p.s.rounds.find((r) => r.amount != null).amount, p.s.rounds.find((r) => r.amount != null).currency));
      dots += '<a href="#startup/' + p.s.id + '" aria-label="' + E(label) + '"><circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="' + p.r.toFixed(1) + '" fill="' +
        (p.hollow ? "var(--papier)" : color) + '" stroke="' + (p.hollow ? color : "var(--papier)") + '" stroke-width="' + (p.hollow ? 2.5 : 1.5) + '"><title>' + E(label) + "</title></circle></a>";
    });
    const placed = []; let labels = "";
    pts.slice().sort((a, b) => b.s.score.total - a.s.score.total).forEach((p) => {
      const w = p.s.name.length * 6.3, onRight = p.x + p.r + 6 + w < W - 4;
      const x0 = onRight ? p.x + p.r + 5 : p.x - p.r - 5 - w, y0 = p.y - 7;
      if (placed.some((b) => x0 < b.x + b.w + 3 && x0 + w + 3 > b.x && y0 < b.y + 14 && y0 + 14 > b.y)) return;
      placed.push({ x: x0, y: y0, w });
      labels += '<text class="pt-label" x="' + (onRight ? p.x + p.r + 5 : p.x - p.r - 5) + '" y="' + (p.y + 4) + '" text-anchor="' + (onRight ? "start" : "end") + '">' + E(p.s.name) + "</text>";
    });
    const key = (fill, stroke, w, text) => '<li><svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="6.5" fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + w + '"/></svg>' + text + "</li>";
    return '<div class="radar-wrap"><svg viewBox="0 0 ' + W + " " + H + '" role="group" aria-label="Radar des startups : score selon la fraîcheur de la dernière mention">' + g + dots + labels + "</svg>" +
      '<ul class="legend">' + key("var(--lagune)", "var(--papier)", 1.5, "À examiner en priorité") + key("var(--signal)", "var(--papier)", 1.5, "À surveiller") +
      key("var(--faible)", "var(--papier)", 1.5, "Signal faible") + key("var(--papier)", "var(--faible)", 2.5, "Cercle creux : montant non communiqué") + "</ul>" +
      '<p class="radar-caption">Plus un cercle est grand, plus la levée connue est importante (échelle logarithmique). Cliquez sur un cercle pour ouvrir la fiche.</p></div>';
  }

  /* ----------------------------------------------------------------- vues */

  function viewTableau() {
    if (!S.meta) return "<h1>Tableau de bord</h1>" + noData();
    const list = S.startups, n = list.length;
    const prio = list.filter((s) => s.score.total >= S.meta.thresholds.priority && s.score.verdict !== "Données insuffisantes").length;
    const flat = [];
    list.forEach((s) => s.rounds.forEach((r) => flat.push({ s, r })));
    flat.sort((a, b) => String(b.r.announced).localeCompare(String(a.r.announced)));
    const recent = flat.filter((x) => { const d = V.daysSince(x.r.announced, S.now); return d != null && d <= 90; }).length;
    const open = S.duplicates.filter((d) => !isDismissed(d)).length;
    const tracked = Object.keys(S.ws.tracked).length;
    let html = "<h1>Tableau de bord</h1>";
    html += '<p class="lead">' + n + " startup" + (n > 1 ? "s repérées" : " repérée") + (prio ? ", dont " + prio + " à examiner en priorité" : "") + ". " +
      recent + " levée" + (recent > 1 ? "s annoncées" : " annoncée") + " ces 90 derniers jours.</p>";
    if (!n) return html + empty("Aucune startup repérée", "<p>La collecte n'a encore rien trouvé. Sur GitHub, lancez-la depuis l'onglet Actions (bouton « Run workflow »). En local, lancez <code>python -m ventureivoire run</code>, ou essayez <code>python -m ventureivoire demo</code> pour voir des données fictives.</p>");
    html += radar(list);
    html += '<section class="section"><h2>Levées annoncées récemment</h2><ul class="list">';
    flat.slice(0, 8).forEach(({ s, r }) => {
      html += '<li><div><span class="what">' + link(s) + '</span><div class="meta">' + E(V.roundLabel(r.round_type)) + ", annoncée " + E(V.fmtAge(r.announced, S.now).toLowerCase()) +
        ", " + r.sources.length + " source" + (r.sources.length > 1 ? "s" : "") + '</div></div><div class="amount">' + amountHtml(r) + "</div></li>";
    });
    html += "</ul></section>";
    html += '<section class="section"><h2>À faire</h2><ul class="list">' +
      '<li><div><span class="what">Doublons probables</span><div class="meta">' + (open ? open + " paire" + (open > 1 ? "s" : "") + " de fiches à vérifier." : "Aucune paire à vérifier.") + '</div></div><a href="#doublons">Voir</a></li>' +
      '<li><div><span class="what">Mes startups</span><div class="meta">' + (tracked ? tracked + " suivie" + (tracked > 1 ? "s" : "") + " dans ce navigateur." : "Vous ne suivez encore aucune startup.") + '</div></div><a href="#' + (tracked ? "pipeline" : "decouvrir") + '">' + (tracked ? "Ouvrir le pipeline" : "Découvrir") + "</a></li></ul></section>";
    return html;
  }

  function resultsTable(list) {
    if (!list.length) return empty("Aucun résultat", "<p>Aucune startup ne correspond à ces filtres. Élargissez la recherche ou baissez le score minimum.</p>");
    let rows = "";
    list.forEach((s) => {
      const best = V.bestRound(s);
      rows += "<tr><td class=\"first\"><span class=\"name\">" + link(s) + '</span><span class="sub">' + E(s.sector || "Autre") + "</span></td>" +
        '<td data-label="Score">' + scoreBar(s) + '</td><td data-label="Levée" class="num">' + amountHtml(best) + '</td>' +
        '<td data-label="Dernière mention">' + E(V.fmtAge(s.last_seen, S.now)) + '</td><td data-label="Sources" class="num">' +
        new Set(s.articles.map((a) => a.source_key)).size + "</td></tr>";
    });
    return '<table class="data stack"><caption>' + list.length + " résultat" + (list.length > 1 ? "s" : "") + '</caption><thead><tr><th scope="col">Startup</th><th scope="col">Score</th><th scope="col" class="num">Levée</th><th scope="col">Dernière mention</th><th scope="col" class="num">Sources</th></tr></thead><tbody>' + rows + "</tbody></table>";
  }

  function viewDecouvrir() {
    if (!S.meta) return "<h1>Découvrir</h1>" + noData();
    const f = S.filters;
    const opts = (items, current, all) => '<option value="">' + all + "</option>" + items.map((x) => '<option' + (x === current ? " selected" : "") + ">" + E(x) + "</option>").join("");
    return "<h1>Découvrir</h1><p class=\"lead\">Toutes les startups repérées dans les sources, avec leur score préliminaire.</p>" +
      '<form class="toolbar" id="filters" role="search" onsubmit="return false">' +
      '<label>Rechercher<input type="search" id="f-q" value="' + E(f.q) + '" placeholder="Nom, secteur, description"></label>' +
      '<label>Secteur<select id="f-sector">' + opts(V.sectorsOf(S.startups), f.sector, "Tous les secteurs") + "</select></label>" +
      '<label>Score minimum<select id="f-min">' + [0, 30, 50, 70].map((v) => '<option value="' + v + '"' + (f.minScore === v ? " selected" : "") + ">" + (v ? v + " et plus" : "Aucun") + "</option>").join("") + "</select></label>" +
      '<label>Trier par<select id="f-sort">' + [["score", "Score"], ["recent", "Mention la plus récente"], ["amount", "Montant levé"], ["name", "Nom"]].map(([v, l]) => '<option value="' + v + '"' + (f.sort === v ? " selected" : "") + ">" + l + "</option>").join("") + "</select></label>" +
      '<label class="check"><input type="checkbox" id="f-amount"' + (f.withAmount ? " checked" : "") + ">Montant connu seulement</label></form>" +
      '<div id="results">' + resultsTable(V.filterStartups(S.startups, f)) + "</div>";
  }

  function viewStartup(id) {
    const s = byId(id);
    if (!s) return '<p class="crumb"><a href="#decouvrir">Retour à la liste</a></p>' + empty("Fiche introuvable", "<p>Cette startup n'existe plus dans les données actuelles. Elle a peut-être été fusionnée avec une autre fiche.</p>");
    const key = V.keyOf(s.name), tracked = S.ws.tracked[key];
    let html = '<p class="crumb"><a href="#decouvrir">Retour à la liste</a></p><div class="fiche-head"><h1>' + E(s.name) + "</h1>";
    html += '<p class="muted">' + E(s.sector || "Secteur non déterminé") + ". " + (s.website && V.safeUrl(s.website) ? 'Site web : <a href="' + E(V.safeUrl(s.website)) + '" rel="noopener noreferrer" target="_blank">' + E(s.domain || "site web") + "</a>" : "Site web non communiqué") +
      ". Repérée " + E(V.fmtAge(s.first_seen, S.now).toLowerCase()) + ".</p>";
    if (s.description) html += "<p>" + E(s.description) + "</p>";
    html += '<div class="actions">' + (tracked ? '<span class="tag priority">Dans mes startups</span><a class="btn ghost small" href="#suivi">Gérer</a>' :
      '<button class="btn" type="button" data-act="track" data-id="' + s.id + '">Suivre cette startup</button>') + "</div></div>";
    html += '<section class="section"><h2>Score préliminaire : ' + s.score.total + " sur 100</h2><p class=\"verdict\">" + E(s.score.verdict) + ", confiance " + E(s.score.confidence) + ".</p>";
    html += '<div class="notice">Ce score résume des faits publics. Ce n\'est pas une recommandation d\'investissement. Un montant levé n\'est ni une valorisation ni un chiffre d\'affaires.</div>';
    s.score.factors.forEach((f) => {
      html += '<div class="factor"><span class="label">' + E(f.label) + '</span><span class="bar track" role="img" aria-label="' + (f.ratio == null ? "Non communiqué" : Math.round(f.ratio * 100) + " pour cent") + '"><span class="fill" style="width:' + (f.ratio == null ? 0 : Math.round(f.ratio * 100)) + '%"></span></span>' +
        '<span class="pts">' + (f.ratio == null ? '<span class="unknown">Non communiqué</span>' : V.fmtNum(f.points) + " / " + f.weight) + '</span><span class="detail">' + E(f.detail) + "</span></div>";
    });
    html += "</section>";
    html += '<section class="section"><h2>Levées annoncées</h2>';
    if (!s.rounds.length) html += "<p class=\"muted\">Aucune levée annoncée dans les sources collectées.</p>";
    else {
      html += '<ul class="list">';
      s.rounds.forEach((r) => {
        html += '<li><div><span class="what">' + E(V.roundLabel(r.round_type)) + '</span><div class="meta">Annoncée le ' + E(V.fmtDate(r.announced)) + (r.investors.length ? ". Investisseurs : " + E(r.investors.join(", ")) : ". Investisseurs non communiqués") + ".</div>" +
          '<ul class="sources">' + r.sources.map((x) => '<li><a href="' + E(V.safeUrl(x.url)) + '" rel="noopener noreferrer" target="_blank">' + E(x.name) + "</a>, « " + E(x.title) + " »</li>").join("") + '</ul></div><div class="amount">' + amountHtml(r) + "</div></li>";
      });
      html += "</ul>";
    }
    html += "</section>";
    html += '<section class="section"><h2>Mentions</h2><ul class="list">' + s.articles.map((a) => '<li><div><span class="what"><a href="' + E(V.safeUrl(a.url)) + '" rel="noopener noreferrer" target="_blank">' + E(a.title) + '</a></span><div class="meta">' + E(a.source) +
      ", " + E(V.fmtAge(a.published, S.now).toLowerCase()) + (a.points != null ? ", " + a.points + " points" : "") + "</div></div></li>").join("") + "</ul></section>";
    const dups = S.duplicates.filter((d) => d.a === s.id || d.b === s.id);
    if (dups.length) {
      html += '<section class="section"><h2>Doublons probables</h2><ul class="list">' + dups.map((d) => {
        const other = byId(d.a === s.id ? d.b : d.a);
        return other ? "<li><div><span class=\"what\">" + link(other) + '</span><div class="meta">' + E(d.reason) + "</div></div></li>" : "";
      }).join("") + "</ul></section>";
    }
    if (tracked) html += '<section class="section"><h2>Ma note</h2><textarea data-change="note" data-key="' + key + '" aria-label="Note sur ' + E(s.name) + '">' + E(tracked.note) + "</textarea></section>";
    return html;
  }

  const isDismissed = (d) => { const a = byId(d.a), b = byId(d.b); return !a || !b || S.ws.dismissedDuplicates.includes(V.pairKey(a.name, b.name)); };

  function viewDoublons() {
    if (!S.meta) return "<h1>Doublons probables</h1>" + noData();
    const open = S.duplicates.filter((d) => byId(d.a) && byId(d.b) && !isDismissed(d));
    const closed = S.duplicates.filter((d) => byId(d.a) && byId(d.b) && isDismissed(d));
    const row = (d, restore) => {
      const a = byId(d.a), b = byId(d.b), pk = V.pairKey(a.name, b.name);
      return '<div class="dup"><div><div class="pair">' + link(a) + " et " + link(b) + '</div><div class="meta">' + E(d.reason) + ". Les deux fiches sont conservées : ce sont des candidats à vérifier à la main.</div></div>" +
        '<div class="actions"><button class="btn ghost small" type="button" data-act="' + (restore ? "restore" : "dismiss") + '" data-pair="' + E(pk) + '">' + (restore ? "Rétablir" : "Entreprises différentes") + "</button></div></div>";
    };
    let html = "<h1>Doublons probables</h1><p class=\"lead\">Fiches dont le nom ou le site web se ressemblent. Le moteur ne fusionne seul que les noms identiques et les sites web identiques ; le reste se vérifie ici.</p>";
    html += open.length ? '<div class="section">' + open.map((d) => row(d, false)).join("") + "</div>" : empty("Rien à vérifier", "<p>Aucune paire de fiches ne se ressemble assez pour être signalée.</p>");
    if (closed.length) html += '<section class="section"><details><summary>Paires écartées (' + closed.length + ")</summary>" + closed.map((d) => row(d, true)).join("") + "</details></section>";
    return html;
  }

  function stageSelect(key, t) { return '<select data-change="stage" data-key="' + key + '" aria-label="Étape de ' + E(t.name) + '">' + S.cfg.pipeline_stages.map((x) => "<option" + (x === t.stage ? " selected" : "") + ">" + E(x) + "</option>").join("") + "</select>"; }
  function prioritySelect(key, t) { return '<select data-change="priority" data-key="' + key + '" aria-label="Priorité de ' + E(t.name) + '">' + S.cfg.priorities.map((x) => "<option" + (x === t.priority ? " selected" : "") + ">" + E(x) + "</option>").join("") + "</select>"; }
  const radarMatch = (t, key) => S.startups.find((s) => V.keyOf(s.name) === key);

  function viewSuivi() {
    const keys = Object.keys(S.ws.tracked).sort((a, b) => S.ws.tracked[a].name.localeCompare(S.ws.tracked[b].name, "fr"));
    let html = "<h1>Mes startups</h1><p class=\"lead\">Votre liste personnelle. Elle reste dans ce navigateur : rien n'est envoyé à un serveur.</p>";
    html += '<form class="form-grid section" id="add-form" novalidate><label>Nom de la startup<input type="text" id="a-name" required maxlength="120" autocomplete="off"></label>' +
      '<label>Site web (facultatif)<input type="url" id="a-url" placeholder="https://"></label><div><button class="btn" type="submit">Ajouter à ma liste</button></div><p class="error wide" id="a-error" hidden></p></form>';
    if (!keys.length) html += empty("Votre liste est vide", '<p>Ajoutez une startup à la main ci-dessus, ou ouvrez une fiche dans <a href="#decouvrir">Découvrir</a> et choisissez « Suivre cette startup ».</p>');
    else {
      html += '<section class="section"><table class="data stack"><caption>' + keys.length + ' startup' + (keys.length > 1 ? "s" : "") + '</caption><thead><tr><th scope="col">Startup</th><th scope="col">Étape</th><th scope="col">Priorité</th><th scope="col">Note</th><th scope="col"><span class="sr">Actions</span></th></tr></thead><tbody>';
      keys.forEach((key) => {
        const t = S.ws.tracked[key], match = radarMatch(t, key);
        html += '<tr><td class="first"><span class="name">' + (match ? link(match) : E(t.name)) + '</span><span class="sub">' + (t.origin === "manual" ? "Saisie manuelle" : "Repérée automatiquement") + "</span></td>" +
          '<td data-label="Étape">' + stageSelect(key, t) + '</td><td data-label="Priorité">' + prioritySelect(key, t) + '</td><td data-label="Note"><details><summary>' + (t.note ? "Voir la note" : "Ajouter une note") + '</summary><textarea data-change="note" data-key="' + key + '" aria-label="Note sur ' + E(t.name) + '">' + E(t.note) + '</textarea></details></td>' +
          '<td><button class="btn danger small" type="button" data-act="untrack" data-key="' + key + '" aria-label="Retirer ' + E(t.name) + ' de ma liste">Retirer</button></td></tr>';
      });
      html += "</tbody></table></section>";
    }
    html += '<section class="section"><h2>Sauvegarde</h2><p>Vos données ne sont enregistrées que dans ce navigateur. Exportez-les pour les garder ou les déplacer.</p><div class="actions">' +
      '<button class="btn ghost" type="button" data-act="backup">Sauvegarder (JSON)</button><label class="btn ghost" style="display:inline-flex;align-items:center;cursor:pointer">Restaurer une sauvegarde<input type="file" id="restore" class="sr-focus" accept="application/json,.json"></label>' +
      '<button class="btn ghost" type="button" data-act="csv"' + (keys.length ? "" : " disabled") + ">Exporter en CSV</button></div></section>";
    return html;
  }

  function critSummary(t) {
    const r = V.scorecardResult(t.scores, S.cfg);
    return r.score == null ? "Non évaluée" : r.score + " sur 100" + (r.complete ? "" : " (évaluation incomplète)");
  }

  function viewScorecard() {
    const keys = Object.keys(S.ws.tracked).sort((a, b) => S.ws.tracked[a].name.localeCompare(S.ws.tracked[b].name, "fr"));
    let html = "<h1>Scorecard</h1><p class=\"lead\">Notez chaque startup de 1 à 5 sur cinq critères. Les critères laissés vides ne comptent pas, et la note est marquée incomplète si moins de " + Math.round(S.cfg.scorecard.min_coverage * 100) + " % du poids est évalué.</p>";
    if (!keys.length) return html + empty("Aucune startup à noter", '<p>Ajoutez d\'abord une startup dans <a href="#suivi">Mes startups</a>.</p>');
    html += '<div class="section">';
    keys.forEach((key) => {
      const t = S.ws.tracked[key];
      html += '<details class="crit"><summary><span>' + E(t.name) + '</span><span data-result="' + key + '">' + E(critSummary(t)) + '</span></summary><div class="body">';
      S.cfg.scorecard.criteria.forEach((c) => {
        const id = "c-" + key + "-" + c.key;
        html += '<div class="crit-row"><label for="' + id + '">' + E(c.label) + ' <span class="muted small">(poids ' + c.weight + ')</span></label><select id="' + id + '" data-change="score" data-key="' + key + '" data-crit="' + c.key + '"><option value="">Non évalué</option>' +
          S.cfg.scorecard.scale.map((label, i) => '<option value="' + (i + 1) + '"' + (t.scores[c.key] === i + 1 ? " selected" : "") + ">" + E(label) + "</option>").join("") + '</select><span class="hint">' + E(c.hint) + " À vérifier : " + E(c.proof) + "</span></div>";
      });
      html += "</div></details>";
    });
    return html + "</div>";
  }

  function viewPipeline() {
    const keys = Object.keys(S.ws.tracked);
    let html = "<h1>Pipeline</h1><p class=\"lead\">Où en est chaque dossier. Déplacez une startup d'une étape à l'autre avec les boutons.</p>";
    if (!keys.length) return html + empty("Le pipeline est vide", '<p>Ajoutez des startups dans <a href="#suivi">Mes startups</a> pour les voir ici.</p>');
    const stages = S.cfg.pipeline_stages;
    html += '<div class="board section">';
    stages.forEach((stage, index) => {
      const items = keys.filter((k) => S.ws.tracked[k].stage === stage).sort((a, b) => S.ws.tracked[a].name.localeCompare(S.ws.tracked[b].name, "fr"));
      html += '<section class="col" aria-label="' + E(stage) + '"><h3><span>' + E(stage) + '</span><span class="muted">' + items.length + "</span></h3>";
      items.forEach((key) => {
        const t = S.ws.tracked[key], match = radarMatch(t, key);
        html += '<div class="item"><span class="name">' + (match ? link(match) : E(t.name)) + '</span><span class="small muted">Priorité ' + E(t.priority.toLowerCase()) + "</span>" +
          '<div class="moves"><button class="btn ghost small" type="button" data-act="move" data-dir="-1" data-key="' + key + '"' + (index === 0 ? " disabled" : "") + ' aria-label="Déplacer ' + E(t.name) + " vers « " + E(stages[index - 1] || "") + ' »">←</button>' +
          '<button class="btn ghost small" type="button" data-act="move" data-dir="1" data-key="' + key + '"' + (index === stages.length - 1 ? " disabled" : "") + ' aria-label="Déplacer ' + E(t.name) + " vers « " + E(stages[index + 1] || "") + ' »">→</button></div></div>';
      });
      html += "</section>";
    });
    return html + "</div>";
  }

  function viewStatut() {
    if (!S.status) return "<h1>Statut des données</h1>" + noData();
    const st = S.status;
    let html = "<h1>Statut des données</h1><p class=\"lead\">" + (st.mode === "demo" ? "Ces données sont des exemples fictifs générés hors ligne." : "Données collectées dans des sources publiques gratuites.") + "</p>";
    html += '<p>Fichiers générés ' + E(V.fmtAge(st.generated_at, S.now).toLowerCase()) + ". Dernière collecte : " + (st.last_collect ? E(V.fmtDate(st.last_collect)) : "aucune") + ". " +
      st.counts.startups + " startups, " + st.counts.articles + " articles, " + st.counts.rounds + " mentions de levée, " + st.counts.duplicates + " doublon(s) probable(s).</p>";
    html += '<section class="section"><h2>Sources</h2><table class="data stack"><thead><tr><th scope="col">Source</th><th scope="col">État</th><th scope="col" class="num">Lus</th><th scope="col" class="num">Nouveaux</th><th scope="col">Dernière exécution</th></tr></thead><tbody>';
    st.sources.forEach((src) => {
      const state = !src.enabled ? '<span class="tag">Désactivée</span>' : src.last_status === "ok" ? '<span class="tag priority">Fonctionne</span>' : src.last_status === "erreur" ? '<span class="tag warn">Erreur : ' + E(src.last_error || "inconnue") + "</span>" : '<span class="tag">Jamais lancée</span>';
      html += '<tr><td class="first"><span class="name">' + E(src.name) + '</span><span class="sub">' + E(src.group) + (src.notes ? ". " + E(src.notes) : "") + '</span></td><td data-label="État">' + state + '</td><td data-label="Lus" class="num">' + (src.last_seen == null ? "—" : src.last_seen) +
        '</td><td data-label="Nouveaux" class="num">' + (src.last_new == null ? "—" : src.last_new) + '</td><td data-label="Dernière exécution">' + (src.last_run ? E(V.fmtAge(src.last_run, S.now)) : "—") + "</td></tr>";
    });
    html += "</tbody></table></section>";
    const w = S.meta.weights;
    html += '<section class="section"><h2>Poids du score préliminaire</h2><ul class="list">' + Object.keys(w).map((k) => {
      const label = (S.startups[0] && S.startups[0].score.factors.find((f) => f.key === k) || {}).label || k;
      return "<li><span>" + E(label) + '</span><span class="amount">' + w[k] + " points</span></li>";
    }).join("") + "</ul><p class=\"muted small\" style=\"margin-top:.8rem\">" + E(S.meta.rates_note || "") + "</p></section>";
    return html;
  }

  function viewApropos() {
    return "<h1>À propos</h1>" +
      '<section class="section"><h2>Ce que fait VentureIvoire</h2><p>Un moteur Python lit chaque jour des sources publiques gratuites (flux de presse, Hacker News), repère les annonces de levées de fonds et les lancements, regroupe les mentions d\'une même startup et calcule un score préliminaire explicable. Ce site affiche le résultat et vous laisse suivre, noter et classer vos dossiers.</p></section>' +
      '<section class="section"><h2>Ce qu\'il ne fait pas</h2><ul><li>Il ne donne aucun conseil d\'investissement.</li><li>Il ne remplace ni une vérification auprès de l\'entreprise ni un dépôt officiel.</li><li>Il ne présente jamais un montant levé comme une valorisation ou un chiffre d\'affaires.</li><li>Il ne remplit pas les trous : une information absente s\'affiche « Non communiqué ».</li></ul></section>' +
      '<section class="section"><h2>Limites à connaître</h2><ul><li>L\'extraction lit des titres d\'articles avec des règles simples. Elle manque des levées plutôt que d\'en inventer, mais elle peut se tromper sur un nom.</li><li>Les équivalents en FCFA utilisent des taux fixes et indicatifs.</li><li>Votre liste, vos notes et vos scores sont enregistrés dans ce navigateur seulement. Sauvegardez-les depuis « Mes startups ».</li></ul></section>';
  }

  /* --------------------------------------------------------------- routage */

  const ROUTES = { tableau: viewTableau, decouvrir: viewDecouvrir, doublons: viewDoublons, suivi: viewSuivi, scorecard: viewScorecard, pipeline: viewPipeline, statut: viewStatut, apropos: viewApropos };

  function parseHash() {
    const parts = location.hash.replace(/^#/, "").split("/");
    const name = parts[0] || "tableau";
    return name === "startup" ? { name: "startup", id: parts[1] || "" } : { name: ROUTES[name] ? name : "tableau" };
  }

  function render(options) {
    const route = parseHash();
    const keepScroll = options && options.keepScroll ? window.scrollY : null;
    app.innerHTML = route.name === "startup" ? viewStartup(route.id) : ROUTES[route.name]();
    document.querySelectorAll("[data-nav]").forEach((a) => {
      const active = a.dataset.nav === route.name || (route.name === "startup" && a.dataset.nav === "decouvrir");
      if (active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    document.title = (route.name === "startup" && byId(route.id) ? byId(route.id).name + " : " : "") + "VentureIvoire";
    if (keepScroll != null) window.scrollTo(0, keepScroll);
  }

  /* Le focus passe au contenu seulement quand la personne change de vue. Au chargement, il reste
     au début de la page pour que le lien d'évitement et le menu soient atteints en premier avec Tab. */
  function go(initial) {
    render();
    window.scrollTo(0, 0);
    if (!initial) app.focus({ preventScroll: true });
    document.getElementById("nav").classList.remove("open");
    document.getElementById("nav-toggle").setAttribute("aria-expanded", "false");
  }

  /* ---------------------------------------------------------- interactions */

  function download(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function refreshResults() {
    const box = document.getElementById("results");
    if (box) box.innerHTML = resultsTable(V.filterStartups(S.startups, S.filters));
  }

  app.addEventListener("click", (event) => {
    const el = event.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act;
    if (act === "track") {
      const s = byId(el.dataset.id);
      if (s) { V.trackStartup(S.ws, { name: s.name, website: s.website, origin: "radar" }, S.cfg, new Date()); persist(); toast(s.name + " est dans votre liste."); render({ keepScroll: true }); }
    } else if (act === "untrack") {
      const t = S.ws.tracked[el.dataset.key];
      if (t && window.confirm("Retirer " + t.name + " de votre liste ? Sa note et ses scores seront perdus.")) { delete S.ws.tracked[el.dataset.key]; persist(); render({ keepScroll: true }); }
    } else if (act === "move") {
      const t = S.ws.tracked[el.dataset.key]; const stages = S.cfg.pipeline_stages;
      const next = stages.indexOf(t.stage) + Number(el.dataset.dir);
      if (t && next >= 0 && next < stages.length) { t.stage = stages[next]; persist(); render({ keepScroll: true }); }
    } else if (act === "dismiss" || act === "restore") {
      const pair = el.dataset.pair, list = S.ws.dismissedDuplicates;
      if (act === "dismiss" && !list.includes(pair)) list.push(pair);
      if (act === "restore") S.ws.dismissedDuplicates = list.filter((p) => p !== pair);
      persist(); render({ keepScroll: true });
    } else if (act === "backup") {
      download("ventureivoire-sauvegarde.json", JSON.stringify(S.ws, null, 1), "application/json");
    } else if (act === "csv") {
      download("ventureivoire-mes-startups.csv", "﻿" + V.workspaceCsv(S.ws, S.cfg), "text/csv;charset=utf-8");
    }
  });

  app.addEventListener("change", (event) => {
    const el = event.target;
    if (el.id === "f-sector") { S.filters.sector = el.value; refreshResults(); return; }
    if (el.id === "f-min") { S.filters.minScore = Number(el.value); refreshResults(); return; }
    if (el.id === "f-sort") { S.filters.sort = el.value; refreshResults(); return; }
    if (el.id === "f-amount") { S.filters.withAmount = el.checked; refreshResults(); return; }
    if (el.id === "restore" && el.files[0]) {
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const restored = V.normalizeWorkspace(JSON.parse(String(reader.result)), S.cfg);
          const n = Object.keys(restored.tracked).length;
          if (window.confirm("Remplacer votre liste actuelle par cette sauvegarde (" + n + " startup" + (n > 1 ? "s" : "") + ") ?")) { S.ws = restored; persist(); toast("Sauvegarde restaurée."); render({ keepScroll: true }); }
        } catch (e) { toast("Ce fichier n'est pas une sauvegarde valide. Choisissez un fichier créé par « Sauvegarder (JSON) »."); }
      };
      reader.readAsText(el.files[0]);
      return;
    }
    const key = el.dataset.key, t = key && S.ws.tracked[key];
    if (!t) return;
    const kind = el.dataset.change;
    if (kind === "stage") t.stage = el.value;
    else if (kind === "priority") t.priority = el.value;
    else if (kind === "note") t.note = el.value.slice(0, 4000);
    else if (kind === "score") {
      const n = Number(el.value);
      if (n >= 1 && n <= 5) t.scores[el.dataset.crit] = n; else delete t.scores[el.dataset.crit];
      const out = app.querySelector('[data-result="' + key + '"]');
      if (out) out.textContent = critSummary(t);
    }
    persist();
  });

  app.addEventListener("input", (event) => {
    if (event.target.id === "f-q") { S.filters.q = event.target.value; refreshResults(); }
  });

  app.addEventListener("submit", (event) => {
    if (event.target.id !== "add-form") return;
    event.preventDefault();
    const name = document.getElementById("a-name").value.trim(), url = document.getElementById("a-url").value.trim();
    const error = document.getElementById("a-error");
    const fail = (message) => { error.textContent = message; error.hidden = false; };
    if (!name) return fail("Indiquez le nom de la startup.");
    if (!V.keyOf(name)) return fail("Ce nom ne contient ni lettre ni chiffre.");
    if (url && !V.safeUrl(url)) return fail("L'adresse du site doit commencer par http:// ou https://.");
    if (S.ws.tracked[V.keyOf(name)]) return fail("Cette startup est déjà dans votre liste.");
    V.trackStartup(S.ws, { name, website: url, origin: "manual" }, S.cfg, new Date());
    persist(); toast(name + " ajoutée."); render({ keepScroll: true });
  });

  document.getElementById("nav-toggle").addEventListener("click", (event) => {
    const nav = document.getElementById("nav");
    const open = nav.classList.toggle("open");
    event.currentTarget.setAttribute("aria-expanded", String(open));
  });

  /* « Aller au contenu » : on déplace le focus sans changer l'adresse, sinon le routeur quitterait la vue en cours. */
  document.querySelector(".skip-link").addEventListener("click", (event) => {
    event.preventDefault();
    app.focus();
  });

  window.addEventListener("hashchange", () => go(false));
  load().then((ok) => { if (!ok) return; updateBadge(); updateCounts(); go(true); });
})();
