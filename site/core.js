/* Fonctions pures du site : formats, filtres, espace personnel, export CSV.
   Aucune dépendance au DOM, donc testables avec `node --test`. */
(function (root) {
  "use strict";

  const STORAGE_KEY = "ventureivoire.workspace.v1";
  /* Ancien nom du produit (VC Radar) : on reprend l'espace personnel déjà enregistré dans ce navigateur. */
  const LEGACY_STORAGE_KEY = "vcradar.workspace.v1";

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  /* Adresses affichées en lien : http(s) uniquement. */
  function safeUrl(url) {
    try {
      const parsed = new URL(String(url));
      return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : "";
    } catch (e) { return ""; }
  }

  /* Clé stable d'une startup dans l'espace personnel : le nom sans accents ni ponctuation. */
  function keyOf(name) {
    return String(name || "").normalize("NFD").replace(/[̀-ͯ]/g, "")
      .toLowerCase().replace(/[^a-z0-9]+/g, "");
  }

  /* ---------------------------------------------------------------- formats */

  const nf = (digits) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits });
  const SYMBOL = { USD: "$", EUR: "€", GBP: "£", CAD: "$ CA", XOF: "FCFA" };

  /* Nombre à la française : 21,6 (et non 21.6). */
  function fmtNum(value) { return nf(1).format(value); }

  function compact(value) {
    const abs = Math.abs(value);
    if (abs >= 1e9) return nf(1).format(value / 1e9) + " Md";
    if (abs >= 1e6) return nf(1).format(value / 1e6) + " M";
    if (abs >= 1e3) return nf(0).format(value / 1e3) + " k";
    return nf(0).format(value);
  }

  /* « 4,5 M $ », « 2 M € », « 300 M FCFA ». Renvoie « Non communiqué » sans montant. */
  function fmtAmount(amount, currency) {
    if (amount == null) return "Non communiqué";
    return compact(amount) + " " + (SYMBOL[currency] || currency || "");
  }

  /* Équivalent indicatif en FCFA, ou "" si la devise est inconnue ou déjà en FCFA. */
  function fmtFcfa(amount, currency, rates) {
    if (amount == null || !rates || currency === "XOF") return "";
    const from = rates[currency], xof = rates.XOF;
    if (!from || !xof) return "";
    return "≈ " + compact((amount * from) / xof) + " FCFA";
  }

  function parseDate(iso) {
    if (!iso) return null;
    const date = new Date(iso.length === 10 ? iso + "T00:00:00Z" : iso);
    return isNaN(date) ? null : date;
  }

  function daysSince(iso, now) {
    const date = parseDate(iso);
    if (!date) return null;
    return Math.max(0, Math.floor(((now || new Date()) - date) / 86400000));
  }

  function fmtAge(iso, now) {
    const days = daysSince(iso, now);
    if (days == null) return "Date inconnue";
    if (days === 0) return "Aujourd'hui";
    if (days === 1) return "Hier";
    if (days < 60) return "Il y a " + days + " jours";
    if (days < 730) return "Il y a " + Math.round(days / 30) + " mois";
    return "Il y a " + Math.round(days / 365) + " ans";
  }

  function fmtDate(iso) {
    const date = parseDate(iso);
    return date ? new Intl.DateTimeFormat("fr-FR", { dateStyle: "long", timeZone: "UTC" }).format(date) : "Date inconnue";
  }

  const ROUND_LABELS = {
    "pre-seed": "Pré-amorçage", seed: "Amorçage", "series-a": "Série A", "series-b": "Série B",
    "series-c": "Série C", "series-d": "Série D", "series-e": "Série E", angel: "Business angels",
    bridge: "Tour relais", grant: "Subvention", debt: "Dette",
  };
  const roundLabel = (type) => ROUND_LABELS[type] || "Type de tour non précisé";

  /* ----------------------------------------------------------------- filtres */

  function bestRound(startup) {
    return startup.rounds.find((r) => r.amount != null) || startup.rounds[0] || null;
  }

  function filterStartups(list, options) {
    const o = Object.assign({ q: "", sector: "", minScore: 0, withAmount: false, sort: "score" }, options);
    const needle = keyOf(o.q);
    const out = list.filter((s) => {
      if (needle && !keyOf(s.name + " " + (s.description || "") + " " + (s.sector || "")).includes(needle)) return false;
      if (o.sector && (s.sector || "Autre") !== o.sector) return false;
      if (s.score.total < o.minScore) return false;
      if (o.withAmount && s.largest_round_usd == null) return false;
      return true;
    });
    const by = {
      score: (a, b) => b.score.total - a.score.total,
      recent: (a, b) => String(b.last_seen).localeCompare(String(a.last_seen)),
      amount: (a, b) => (b.largest_round_usd || 0) - (a.largest_round_usd || 0),
      name: (a, b) => a.name.localeCompare(b.name, "fr"),
    }[o.sort] || (() => 0);
    return out.sort((a, b) => by(a, b) || a.name.localeCompare(b.name, "fr"));
  }

  function sectorsOf(list) {
    return Array.from(new Set(list.map((s) => s.sector || "Autre"))).sort((a, b) => a.localeCompare(b, "fr"));
  }

  /* ------------------------------------------------------- espace personnel */

  function emptyWorkspace() {
    return { version: 1, tracked: {}, dismissedDuplicates: [] };
  }

  const clip = (value, max) => String(value == null ? "" : value).slice(0, max);

  /* Nettoie un espace lu depuis le disque ou importé : on ne fait jamais confiance au format. */
  function normalizeWorkspace(input, config) {
    const ws = emptyWorkspace();
    if (!input || typeof input !== "object" || Array.isArray(input)) return ws;
    const stages = (config && config.pipeline_stages) || [];
    const priorities = (config && config.priorities) || [];
    const criteria = ((config && config.scorecard && config.scorecard.criteria) || []).map((c) => c.key);
    const tracked = input.tracked && typeof input.tracked === "object" ? input.tracked : {};
    Object.keys(tracked).slice(0, 2000).forEach((key) => {
      const item = tracked[key];
      if (!item || typeof item !== "object" || !/^[a-z0-9]{1,80}$/.test(key)) return;
      const scores = {};
      criteria.forEach((c) => {
        const n = item.scores && Number(item.scores[c]);
        if (Number.isInteger(n) && n >= 1 && n <= 5) scores[c] = n;
      });
      ws.tracked[key] = {
        name: clip(item.name, 120) || key,
        website: safeUrl(item.website) ? clip(safeUrl(item.website), 300) : "",
        origin: item.origin === "manual" ? "manual" : "radar",
        stage: stages.includes(item.stage) ? item.stage : stages[0] || "",
        priority: priorities.includes(item.priority) ? item.priority : priorities[1] || "",
        note: clip(item.note, 4000),
        scores,
        added: clip(item.added, 30),
      };
    });
    if (Array.isArray(input.dismissedDuplicates)) {
      ws.dismissedDuplicates = input.dismissedDuplicates
        .filter((p) => typeof p === "string" && /^[a-z0-9]+\|[a-z0-9]+$/.test(p)).slice(0, 5000);
    }
    return ws;
  }

  function loadWorkspace(storage, config) {
    try {
      const raw = storage.getItem(STORAGE_KEY) || storage.getItem(LEGACY_STORAGE_KEY);
      return normalizeWorkspace(raw ? JSON.parse(raw) : null, config);
    } catch (e) { return emptyWorkspace(); }
  }

  /* Renvoie true si l'écriture a réussi (navigation privée ou stockage plein : false). */
  function saveWorkspace(storage, ws) {
    try { storage.setItem(STORAGE_KEY, JSON.stringify(ws)); return true; } catch (e) { return false; }
  }

  function trackStartup(ws, info, config, now) {
    const key = keyOf(info.name);
    if (!key || ws.tracked[key]) return key;
    ws.tracked[key] = {
      name: clip(info.name, 120).trim(),
      website: safeUrl(info.website) ? safeUrl(info.website) : "",
      origin: info.origin === "manual" ? "manual" : "radar",
      stage: (config.pipeline_stages || [""])[0],
      priority: (config.priorities || ["", ""])[1] || "",
      note: "", scores: {},
      added: (now || new Date()).toISOString().slice(0, 10),
    };
    return key;
  }

  function pairKey(a, b) {
    const x = keyOf(a), y = keyOf(b);
    return x < y ? x + "|" + y : y + "|" + x;
  }

  /* Note pondérée sur les critères évalués. `coverage` = part du poids évaluée. */
  function scorecardResult(scores, config) {
    const criteria = config.scorecard.criteria;
    const total = criteria.reduce((sum, c) => sum + c.weight, 0);
    let weighted = 0, covered = 0;
    criteria.forEach((c) => {
      const n = scores && scores[c.key];
      if (n) { weighted += (n / 5) * c.weight; covered += c.weight; }
    });
    if (!covered) return { score: null, coverage: 0, complete: false };
    const coverage = covered / total;
    return {
      score: Math.round((weighted / covered) * 100),
      coverage,
      complete: coverage >= config.scorecard.min_coverage,
    };
  }

  /* ------------------------------------------------------------------- CSV */

  /* Neutralise les formules (=, +, -, @) pour qu'un tableur n'exécute rien. */
  function csvCell(value) {
    let text = String(value == null ? "" : value).replace(/[\r\n]+/g, " ");
    if (/^[=+\-@\t]/.test(text)) text = "'" + text;
    return /[",;]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function workspaceCsv(ws, config) {
    const head = ["Startup", "Site web", "Origine", "Étape", "Priorité", "Note scorecard (sur 100)", "Évaluation complète", "Ajoutée le", "Note"];
    const rows = Object.keys(ws.tracked).sort().map((key) => {
      const t = ws.tracked[key];
      const r = scorecardResult(t.scores, config);
      return [t.name, t.website, t.origin === "manual" ? "Saisie manuelle" : "Repérée automatiquement", t.stage, t.priority,
        r.score == null ? "" : r.score, r.score == null ? "" : r.complete ? "oui" : "non", t.added, t.note];
    });
    return [head].concat(rows).map((row) => row.map(csvCell).join(";")).join("\r\n");
  }

  const api = {
    STORAGE_KEY, esc, safeUrl, keyOf, fmtNum, fmtAmount, fmtFcfa, fmtAge, fmtDate, daysSince, roundLabel,
    bestRound, filterStartups, sectorsOf, emptyWorkspace, normalizeWorkspace, loadWorkspace,
    saveWorkspace, trackStartup, pairKey, scorecardResult, csvCell, workspaceCsv,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.VCR = api;
})(typeof window !== "undefined" ? window : globalThis);
