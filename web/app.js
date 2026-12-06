/* SobrIA front-end — vanilla JS + ECharts (vendored). All numbers come from the API. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const S = {
  meta: null, task: "code", objective: "energy", fleetObjective: "energy",
  lines: [], charts: {}, insights: null, evaluation: null, lastRec: null,
};

/* ---------------------------------------------------------------- utils */
async function api(path, body) {
  const r = await fetch(path, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  } : undefined);
  const j = await r.json();
  if (!r.ok) throw new Error(j.detail || "Erreur serveur");
  return j;
}
const nf = (d = 0) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: d });
const fmt = (v, d = 0) => (v == null || isNaN(v) ? "—" : nf(d).format(v));
const sig = (v) => (v == null ? "—" : Math.abs(v) >= 100 ? fmt(v, 0) : Math.abs(v) >= 10 ? fmt(v, 1) : Math.abs(v) >= 1 ? fmt(v, 2) : fmt(v, 3));
function unit(v, units) { // units: [[factor, label], ...] ascending
  let [f, l] = units[0];
  for (const [ff, ll] of units) if (Math.abs(v) >= ff) { f = ff; l = ll; }
  return `${sig(v / f)} ${l}`;
}
const fWh = (v) => unit(v, [[1, "Wh"], [1e3, "kWh"], [1e6, "MWh"], [1e9, "GWh"]]);
const fG = (v) => unit(v, [[1, "g CO₂e"], [1e3, "kg CO₂e"], [1e6, "t CO₂e"]]);
const fMl = (v) => unit(v, [[1, "mL"], [1e3, "L"], [1e6, "m³"]]);
const fImpact = { energy: fWh, carbon: fG, water: fMl };
const impactKey = { energy: "energy_wh", carbon: "carbon_g", water: "water_ml" };
const impactLabel = { energy: "Énergie", carbon: "Carbone", water: "Eau" };
const unitLabel = { energy: "Wh / requête", carbon: "g CO₂e / requête", water: "mL / requête" };
const pct = (v, d = 0) => `${fmt(v, d)} %`;
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const cssv = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 3200); }
function debounce(fn, ms = 250) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
const reasoningLabel = (r) => ({ none: "sans raisonnement", minimal: "raisonnement minimal", low: "raisonnement faible", medium: "raisonnement moyen", high: "raisonnement élevé", reasoning: "modèle de raisonnement", implicit: "raisonnement implicite (latence élevée)" }[r] || r);

/* ---------------------------------------------------------------- charts */
function theme() {
  return {
    text: cssv("--text"), text2: cssv("--text-2"), text3: cssv("--text-3"), grid: cssv("--grid"),
    border: cssv("--border"), surface: cssv("--surface"), brand: cssv("--brand"),
    s1: cssv("--s1"), s2: cssv("--s2"), s3: cssv("--s3"), muted: cssv("--muted-mark"),
  };
}
function chart(id, option) {
  const el = document.getElementById(id);
  if (!el) return;
  let c = S.charts[id];
  // the container may have been re-created (views rebuilt with innerHTML): re-bind the chart
  if (c && c.getDom() !== el) { c.dispose(); c = null; }
  if (!c) { c = echarts.init(el, null, { renderer: "svg" }); S.charts[id] = c; }
  const T = theme();
  c.setOption({
    textStyle: { fontFamily: "Inter, Segoe UI, system-ui, sans-serif", color: T.text2 },
    animationDuration: 400,
    tooltip: {
      backgroundColor: T.surface, borderColor: T.border, textStyle: { color: T.text, fontSize: 12 },
      extraCssText: "box-shadow:0 6px 24px rgba(0,0,0,.12);border-radius:10px;",
    },
    ...option,
  }, true);
}
function axis(T, extra = {}) {
  return {
    axisLine: { lineStyle: { color: T.border } }, axisTick: { show: false },
    axisLabel: { color: T.text2, fontSize: 11 }, splitLine: { lineStyle: { color: T.grid } },
    nameTextStyle: { color: T.text2, fontSize: 11 }, ...extra,
  };
}
window.addEventListener("resize", debounce(() => Object.values(S.charts).forEach((c) => c.resize()), 120));

/* ---------------------------------------------------------------- tabs / theme */
$$(".tab").forEach((b) => b.addEventListener("click", () => {
  history.replaceState(null, "", `#${b.dataset.tab}`);
  $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${b.dataset.tab}`));
  if (b.dataset.tab === "observatory") renderObservatory();
  if (b.dataset.tab === "method") renderMethod();
  if (b.dataset.tab === "fleet" && !$("#fleetOut").innerHTML) runFleet();
  setTimeout(() => Object.values(S.charts).forEach((c) => c.resize()), 30);
}));
$("#themeBtn").addEventListener("click", () => {
  const d = document.documentElement;
  d.dataset.theme = d.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("sobria-theme", d.dataset.theme);
  rerenderAll();
});
function rerenderAll() {
  if (S.lastRec) renderRecommendation(S.lastRec);
  if (S.lastFleet) renderFleet(S.lastFleet);
  if (S.insights && $("#view-observatory").classList.contains("active")) renderObservatory(true);
  if (S.evaluation && $("#view-method").classList.contains("active")) renderMethod(true);
}

/* ================================================================ COPILOT */
function initCopilot() {
  const m = S.meta;
  $("#taskChips").innerHTML = Object.entries(m.tasks).map(([k, t]) =>
    `<button class="chip ${k === S.task ? "on" : ""}" data-task="${k}" title="${esc(t.desc)}">${esc(t.label)}</button>`).join("");
  $$("#taskChips .chip").forEach((c) => c.addEventListener("click", () => setTask(c.dataset.task, true)));
  const opts = [`<option value="best_quality">Meilleur modèle de la tâche (qualité max.)</option>`]
    .concat(m.models.map((x) => `<option value="${esc(x)}">${esc(x)}</option>`));
  $("#baseline").innerHTML = opts.join("");
  $("#hostChecks").innerHTML = m.hosts.map((h) => `<label class="check"><input type="checkbox" value="${esc(h)}" checked /> ${esc(h)}</label>`).join("");
  ["#tokens", "#quality"].forEach((s) => $(s).addEventListener("input", () => { syncLabels(); runRec(); }));
  ["#maxTtft", "#nReq", "#baseline", "#inclImputed"].forEach((s) => $(s).addEventListener("change", runRec));
  $("#hostChecks").addEventListener("change", runRec);
  segment("#objectiveSeg", (v) => { S.objective = v; runRec(); });
  $("#classifyBtn").addEventListener("click", classifyPrompt);
  $("#prompt").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) classifyPrompt(); });
  setTask("code", false);
  syncLabels();
}
function segment(sel, cb) {
  $$(`${sel} button`).forEach((b) => b.addEventListener("click", () => {
    $$(`${sel} button`).forEach((x) => x.classList.toggle("on", x === b)); cb(b.dataset.v);
  }));
}
function setTask(task, setTokens) {
  S.task = task;
  $$("#taskChips .chip").forEach((c) => c.classList.toggle("on", c.dataset.task === task));
  const t = S.meta.tasks[task];
  $("#taskBench").innerHTML = `Mesurée par : ${t.benchmarks.map(esc).join(" · ")}`;
  if (setTokens) $("#tokens").value = t.default_tokens;
  syncLabels(); runRec();
}
function syncLabels() {
  $("#tokensVal").textContent = `${fmt(+$("#tokens").value)} tokens`;
  $("#qualityVal").textContent = `≥ ${$("#quality").value} %`;
}
async function classifyPrompt() {
  const p = $("#prompt").value.trim();
  if (!p) { toast("Écrivez d'abord une requête."); return; }
  const r = await api("/api/classify", { prompt: p });
  $("#classifyOut").innerHTML = `Tâche détectée : <b>${esc(r.task_label)}</b> · réponse estimée ≈ <b>${fmt(r.tokens)} tokens</b>
    <span class="muted">(confiance ${fmt(r.confidence * 100)} % · ${esc(r.method)})</span>`;
  $("#tokens").value = r.tokens;
  setTask(r.task, false);
}
const runRec = debounce(async () => {
  const hostsAll = $$("#hostChecks input"); const hosts = hostsAll.filter((i) => i.checked).map((i) => i.value);
  const body = {
    task: S.task, tokens: +$("#tokens").value, min_rel_quality: +$("#quality").value / 100,
    max_ttft: $("#maxTtft").value ? +$("#maxTtft").value : null,
    hosts: hosts.length === hostsAll.length ? null : hosts,
    objective: S.objective, baseline: $("#baseline").value,
    n_requests: Math.max(1, +$("#nReq").value || 1), include_imputed: $("#inclImputed").checked,
  };
  try { const r = await api("/api/recommend", body); S.lastRec = r; renderRecommendation(r); }
  catch (e) { toast(e.message); }
}, 200);

function renderRecommendation(r) {
  const obj = r.objective, key = impactKey[obj], F = fImpact[obj];
  const b = r.baseline, rec = r.recommended;
  if (!rec) {
    $("#hero").innerHTML = `<div><div class="eyebrow">Aucune recommandation</div><div class="model">Contraintes trop strictes</div>
      <div class="meta">${esc(r.message)}</div></div>`;
    $("#kpis").innerHTML = ""; drawScatter(r); drawPrice(r); $("#altTable").innerHTML = ""; return;
  }
  const s = r.savings[obj];
  const same = r.same_as_baseline;
  const conf = r.decision_confidence;
  const confTag = conf >= 0.95 ? `<span class="tag good">✓ économie quasi certaine (${fmt(conf * 100, 1)} %)</span>`
    : conf >= 0.75 ? `<span class="tag">économie probable (${fmt(conf * 100)} %)</span>`
      : `<span class="tag warn">⚠ écart dans l'incertitude (${fmt(conf * 100)} %)</span>`;
  const imp = rec.imputed_share > 0 ? `<span class="tag warn">score en partie imputé</span>` : "";
  $("#hero").innerHTML = `
    <div>
      <div class="eyebrow">Modèle recommandé · ${esc(r.task_label)}</div>
      <div class="model">${esc(rec.model)}</div>
      <div class="meta">${esc(rec.company)} · hébergé chez ${esc(rec.host)} · ${esc(reasoningLabel(rec.reasoning))} · 1er mot en ${sig(rec.ttft_s)} s</div>
      <div style="margin-top:8px"><span class="tag good">qualité ${fmt(rec.rel_quality * 100)} % du meilleur</span>${confTag}${imp}</div>
      <div class="vs">Référence : <b>${esc(b.model)}</b> — ${esc(b.label)} · ${F(b[key])} par requête · qualité ${fmt(b.rel_quality * 100)} %</div>
    </div>
    <div class="big-num">
      ${same ? `<div class="n">0<small> %</small></div><div class="l">La référence est déjà le meilleur choix</div>`
        : `<div class="n">−${fmt(s.pct)}<small> %</small></div>
      <div class="l">${impactLabel[obj].toLowerCase()} par requête vs référence</div>
      ${obj === "energy" ? `<div class="r">fourchette scénarios Min/Max : −${fmt(s.pct_min_scenario)} % à −${fmt(s.pct_max_scenario)} %</div>` : ""}`}
    </div>`;
  const sv = r.savings, eq = r.equivalences, N = r.n_requests;
  $("#kpis").innerHTML = [
    kpi("Énergie par requête", fWh(rec.energy_wh), `référence : ${fWh(b.energy_wh)}`),
    kpi(`Énergie évitée · ${fmt(N)} req.`, fWh(sv.energy.at_scale), `au lieu de ${fWh(b.energy_wh * N)} avec la référence`),
    kpi("Carbone évité", fG(sv.carbon.at_scale), `≈ ${sig(eq.car_years)} voiture(s) thermique(s) · 1 an`),
    kpi("Eau évitée", fMl(sv.water.at_scale), `≈ ${sig(eq.people_water_years)} pers. · eau potable 1 an`),
  ].join("");
  drawScatter(r); drawPrice(r);
  const alts = r.alternatives;
  $("#altNote").textContent = `${r.n_feasible} modèle(s) conforme(s) sur ${r.n_candidates} évalués`;
  $("#altTable").innerHTML = `<thead><tr><th>Modèle</th><th>Hébergeur</th><th class="num">Qualité</th><th class="num">${impactLabel[obj]} / req.</th>
    <th class="num">vs réf.</th><th class="num">1er mot</th><th class="num">Part « réflexion »</th></tr></thead><tbody>` +
    alts.map((a) => `<tr class="${a.model === rec.model ? "hl" : ""}"><td><b>${esc(a.model)}</b></td><td>${esc(a.host)}</td>
      <td class="num">${fmt(a.rel_quality * 100)} %</td><td class="num">${F(a[key])}</td>
      <td class="num">${pct(-(1 - a[key] / b[key]) * 100)}</td><td class="num">${sig(a.ttft_s)} s</td>
      <td class="num">${fmt(a.fixed_share * 100)} %</td></tr>`).join("") +
    `<tr class="base"><td><b>${esc(b.model)}</b> <span class="muted">(référence)</span></td><td></td><td class="num">${fmt(b.rel_quality * 100)} %</td>
      <td class="num">${F(b[key])}</td><td class="num">—</td><td class="num">${sig(b.ttft_s)} s</td><td></td></tr></tbody>`;
}
const kpi = (k, v, s) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`;

function drawScatter(r) {
  const T = theme(), key = impactKey[r.objective];
  const rec = r.recommended ? r.recommended.model : null, base = r.baseline.model;
  const pt = (c) => ({ value: [c[key], c.rel_quality * 100], name: c.model, c });
  const C = r.candidates;
  const pareto = C.filter((c) => c.pareto).sort((a, b) => a[key] - b[key]);
  const fmtTip = (p) => {
    const c = p.data.c; if (!c) return "";
    return `<b>${esc(c.model)}</b><br>${esc(c.host)} · ${esc(reasoningLabel(c.reasoning))}<br>
      Qualité : <b>${fmt(c.rel_quality * 100)} %</b> du meilleur<br>${impactLabel[r.objective]} : <b>${fImpact[r.objective](c[key])}</b><br>
      1er mot : ${sig(c.ttft_s)} s${c.feasible ? "" : "<br><i>hors contraintes</i>"}`;
  };
  chart("chartScatter", {
    grid: { left: 56, right: 18, top: 50, bottom: 48 },
    legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: T.text2, fontSize: 11 } },
    tooltip: { trigger: "item", formatter: fmtTip },
    xAxis: axis(T, { type: "log", name: unitLabel[r.objective], nameLocation: "middle", nameGap: 30,
      axisLabel: { color: T.text2, fontSize: 11, formatter: (v) => sig(v) } }),
    yAxis: axis(T, { type: "value", name: "Qualité (% du meilleur)", nameLocation: "middle", nameGap: 36, min: (v) => Math.max(0, Math.floor(v.min / 10) * 10), max: 100 }),
    series: [
      { name: "Hors contraintes", type: "scatter", symbolSize: 8, itemStyle: { color: T.muted },
        data: C.filter((c) => !c.feasible).map(pt), z: 1 },
      { name: "Conformes", type: "scatter", symbolSize: 9, itemStyle: { color: T.s1, borderColor: T.surface, borderWidth: 1.5 },
        data: C.filter((c) => c.feasible && c.model !== rec && c.model !== base).map(pt), z: 2,
        markLine: { silent: true, symbol: "none", lineStyle: { color: T.text3, type: "dashed", width: 1 },
          label: { color: T.text2, fontSize: 10, formatter: `seuil ${fmt(r.min_rel_quality * 100)} %`, position: "insideEndTop" },
          data: [{ yAxis: r.min_rel_quality * 100 }] } },
      { name: "Frontière de Pareto", type: "line", data: pareto.map(pt), symbol: "none", z: 1,
        lineStyle: { color: T.text3, width: 1.5 }, step: "end", tooltip: { show: false } },
      { name: "Référence", type: "scatter", symbolSize: 14, itemStyle: { color: T.s2, borderColor: T.surface, borderWidth: 2 }, z: 4,
        data: C.filter((c) => c.model === base).map(pt),
        label: { show: true, position: "left", formatter: (p) => p.name, color: T.text, fontSize: 11, fontWeight: 600 } },
      { name: "Recommandé", type: "scatter", symbolSize: 16, itemStyle: { color: T.brand, borderColor: T.surface, borderWidth: 2 }, z: 5,
        data: rec ? C.filter((c) => c.model === rec).map(pt) : [],
        label: { show: true, position: "right", formatter: (p) => p.name, color: T.text, fontSize: 11, fontWeight: 700 } },
    ],
  });
}
function drawPrice(r) {
  const T = theme(), curve = r.price_curve || [];
  const cur = Math.round(r.min_rel_quality * 1000) / 10;
  chart("chartPrice", {
    grid: { left: 56, right: 18, top: 24, bottom: 48 },
    tooltip: { trigger: "axis", formatter: (ps) => { const p = ps[0]; const d = curve[p.dataIndex];
      return `Seuil ≥ <b>${fmt(d.threshold * 100, 1)} %</b><br>Modèle : <b>${esc(d.model)}</b><br>Économie : <b>${pct(d.savings_pct)}</b>`; } },
    xAxis: axis(T, { type: "value", min: 70, max: 100, name: "Qualité exigée (% du meilleur)", nameLocation: "middle", nameGap: 30,
      axisLabel: { color: T.text2, fontSize: 11, formatter: "{value} %" } }),
    yAxis: axis(T, { type: "value", name: "Économie vs référence (%)", nameLocation: "middle", nameGap: 36, min: (v) => Math.min(0, Math.floor(v.min / 10) * 10), max: 100 }),
    series: [{
      type: "line", step: "end", data: curve.map((d) => [d.threshold * 100, d.savings_pct]),
      lineStyle: { color: T.brand, width: 2 }, symbol: "circle", symbolSize: 7, itemStyle: { color: T.brand },
      areaStyle: { color: T.brand, opacity: 0.08 },
      markLine: { silent: true, symbol: "none", lineStyle: { color: T.s2, width: 1.5 },
        label: { formatter: "votre seuil", color: T.text2, fontSize: 10 }, data: [{ xAxis: cur }] },
    }],
  });
}

/* ================================================================ FLEET */
function initFleet() {
  const m = S.meta;
  $("#preset").innerHTML = Object.entries(m.presets).map(([k, p]) => `<option value="${k}">${esc(p.label)}</option>`).join("") +
    `<option value="custom">Personnalisé</option>`;
  $("#fleetBaseline").innerHTML = m.models.map((x) => `<option ${x === m.default_baseline ? "selected" : ""}>${esc(x)}</option>`).join("");
  $("#preset").addEventListener("change", () => { const p = m.presets[$("#preset").value]; if (p) { S.lines = structuredClone(p.lines); renderLines(); runFleet(); } });
  $("#maxModels").addEventListener("input", () => { $("#maxModelsVal").textContent = $("#maxModels").value; });
  $("#maxModels").addEventListener("change", runFleet);
  ["#fleetBaseline", "#growth"].forEach((s) => $(s).addEventListener("change", runFleet));
  segment("#fleetObjSeg", (v) => { S.fleetObjective = v; runFleet(); });
  $("#addLine").addEventListener("click", () => { S.lines.push({ task: "writing", requests: 100000, tokens: 300, min_rel_quality: 0.85 }); $("#preset").value = "custom"; renderLines(); });
  $("#runFleet").addEventListener("click", runFleet);
  $("#maxModelsVal").textContent = $("#maxModels").value;
  S.lines = structuredClone(m.presets.startup.lines);
  renderLines();
}
function renderLines() {
  const tasks = S.meta.tasks;
  $("#linesTable").innerHTML = `<thead><tr><th>Usage (tâche)</th><th class="num">Requêtes / mois</th><th class="num">Tokens / réponse</th>
    <th class="num">Qualité min.</th><th class="num">1er mot max. (s)</th><th></th></tr></thead><tbody>` +
    S.lines.map((l, i) => `<tr data-i="${i}">
      <td><select data-f="task">${Object.entries(tasks).map(([k, t]) => `<option value="${k}" ${k === l.task ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</select></td>
      <td class="num"><input type="number" data-f="requests" value="${l.requests}" min="0" step="1000" /></td>
      <td class="num"><input type="number" data-f="tokens" value="${l.tokens}" min="50" max="8000" step="50" /></td>
      <td class="num"><input type="number" data-f="min_rel_quality" value="${Math.round(l.min_rel_quality * 100)}" min="30" max="100" step="1" /></td>
      <td class="num"><input type="number" data-f="max_ttft" value="${l.max_ttft ?? ""}" min="0" step="1" placeholder="—" /></td>
      <td><button class="del" title="Supprimer">×</button></td></tr>`).join("") + "</tbody>";
  $$("#linesTable tr[data-i]").forEach((tr) => {
    const i = +tr.dataset.i;
    $$("[data-f]", tr).forEach((inp) => inp.addEventListener("change", () => {
      const f = inp.dataset.f; let v = inp.value;
      if (f === "task") S.lines[i].task = v;
      else if (f === "min_rel_quality") S.lines[i][f] = Math.min(1, Math.max(0.3, (+v || 90) / 100));
      else if (f === "max_ttft") S.lines[i][f] = v === "" ? null : +v;
      else S.lines[i][f] = +v;
      $("#preset").value = "custom";
    }));
    $(".del", tr).addEventListener("click", () => { S.lines.splice(i, 1); $("#preset").value = "custom"; renderLines(); });
  });
}
async function runFleet() {
  const body = {
    lines: S.lines.map((l) => ({ ...l, max_ttft: l.max_ttft || null })), max_models: +$("#maxModels").value,
    objective: S.fleetObjective, baseline: $("#fleetBaseline").value, growth_monthly: +$("#growth").value,
  };
  try {
    $("#runFleet").textContent = "Optimisation…";
    const r = await api("/api/optimise", body); S.lastFleet = r; renderFleet(r);
  } catch (e) { toast(e.message); } finally { $("#runFleet").textContent = "Optimiser la flotte"; }
}
function renderFleet(r) {
  if (r.status !== "ok") {
    $("#fleetOut").innerHTML = `<div class="panel"><b>Infaisable.</b> <span class="muted">${esc(r.message)}</span></div>`; return;
  }
  const o = r.objective, F = fImpact[o];
  const tm = r.totals_month, eq = r.annual_equivalences, a = r.annual_savings;
  const sp = r.savings_pct[o];
  $("#fleetOut").innerHTML = `
    <div class="panel hero">
      <div>
        <div class="eyebrow">Flotte optimisée · ${r.models_used.length} modèle(s)</div>
        <div class="model">${r.models_used.map(esc).join(" · ")}</div>
        <div class="meta">${fmt(r.requests_month)} requêtes / mois · qualité moyenne conservée : <b>${fmt(r.quality_retention.optimised * 100)} %</b> du meilleur
          (référence : ${fmt(r.quality_retention.baseline * 100)} %)</div>
        <div class="vs">Référence : <b>${esc(r.baseline_model)}</b> pour tous les usages · −${fmt(r.savings_pct_vs_best_quality[o])} % aussi vs « meilleur modèle par usage »</div>
      </div>
      <div class="big-num"><div class="n">−${fmt(sp)}<small> %</small></div>
        <div class="l">${impactLabel[o].toLowerCase()} mensuelle vs référence</div>
        <div class="r">scénarios Min/Max (énergie) : −${fmt(r.savings_pct_energy_range[0])} % / −${fmt(r.savings_pct_energy_range[1])} %</div></div>
    </div>
    <div class="kpis">
      ${kpi("Énergie / mois", fWh(tm.optimised.energy), `au lieu de ${fWh(tm.baseline.energy)}`)}
      ${kpi("Énergie évitée sur 12 mois", fWh(a.energy), `avec la croissance choisie`)}
      ${kpi("CO₂e évité sur 12 mois", fG(a.carbon), `≈ ${sig(eq.car_years)} voiture(s) thermique(s) · 1 an`)}
      ${kpi("Eau évitée sur 12 mois", fMl(a.water), `≈ ${sig(eq.pools)} piscine(s) olympique(s)`)}
    </div>
    <div class="two">
      <div class="panel"><div class="panel-head"><h3>Affectation optimale</h3><span class="muted small">solveur ${esc(r.solver.name)}</span></div>
        <div class="table-wrap"><table class="tbl" id="allocTable"></table></div></div>
      <div class="panel"><div class="panel-head"><h3>Consommation mensuelle par usage</h3><span class="muted small">kWh</span></div>
        <div class="chart" id="chartAlloc" style="height:300px"></div></div>
    </div>
    <div class="panel"><div class="panel-head"><h3>Projection sur 12 mois</h3><span class="muted small">énergie mensuelle (MWh), croissance ${fmt(+$("#growth").value * 100)} % / mois</span></div>
      <div class="chart" id="chartProj" style="height:280px"></div></div>`;
  $("#allocTable").innerHTML = `<thead><tr><th>Usage</th><th>Modèle affecté</th><th class="num">Qualité</th><th class="num">Wh / req.</th>
    <th class="num">Réf. Wh / req.</th><th class="num">kWh / mois</th></tr></thead><tbody>` +
    r.allocation.map((x) => `<tr><td>${esc(x.task_label)}</td><td class="alloc-model">${esc(x.model)}<div class="muted small">${esc(x.host)}</div></td>
      <td class="num">${fmt(x.rel_quality * 100)} %</td><td class="num">${sig(x.energy_wh_per_req)}</td>
      <td class="num">${sig(x.baseline_energy_wh_per_req)}</td><td class="num">${fmt(x.energy_kwh_month)}</td></tr>`).join("") + "</tbody>";
  const T = theme();
  const cats = r.allocation.map((x) => x.task_label);
  chart("chartAlloc", {
    grid: { left: 150, right: 30, top: 30, bottom: 30 },
    legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: T.text2, fontSize: 11 } },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v) => `${fmt(v)} kWh` },
    xAxis: axis(T, { type: "value" }), yAxis: axis(T, { type: "category", data: cats, inverse: true, splitLine: { show: false } }),
    series: [
      { name: `Référence (${r.baseline_model})`, type: "bar", data: r.allocation.map((x) => x.baseline_kwh_month), itemStyle: { color: T.s2, borderRadius: [0, 4, 4, 0] }, barGap: "15%", barMaxWidth: 16 },
      { name: "Optimisé", type: "bar", data: r.allocation.map((x) => x.energy_kwh_month), itemStyle: { color: T.brand, borderRadius: [0, 4, 4, 0] }, barMaxWidth: 16 },
    ],
  });
  const P = r.projection;
  chart("chartProj", {
    grid: { left: 62, right: 24, top: 30, bottom: 36 },
    legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, textStyle: { color: T.text2, fontSize: 11 } },
    tooltip: { trigger: "axis", valueFormatter: (v) => `${sig(v)} MWh` },
    xAxis: axis(T, { type: "category", data: P.months.map((m) => `M${m}`), boundaryGap: false, splitLine: { show: false } }),
    yAxis: axis(T, { type: "value", name: "MWh / mois", nameLocation: "middle", nameGap: 40 }),
    series: [
      { name: `Référence (${r.baseline_model})`, type: "line", data: P.baseline_mwh, lineStyle: { color: T.s2, width: 2 }, itemStyle: { color: T.s2 }, symbol: "none" },
      { name: "Flotte optimisée", type: "line", data: P.optimised_mwh, lineStyle: { color: T.brand, width: 2 }, itemStyle: { color: T.brand }, symbol: "none", areaStyle: { color: T.brand, opacity: 0.1 } },
    ],
  });
}

/* ================================================================ OBSERVATORY */
async function renderObservatory(force) {
  if (!S.insights) S.insights = await api("/api/insights");
  else if (!force && S.obsDone) return;
  S.obsDone = true;
  const I = S.insights.insights, T = theme();
  const g5 = I.reasoning_tax["GPT-5"];
  const worstPair = I.host_effect.slice().sort((a, b) => b.factor - a.factor)[0];
  const bt = S.evaluation ? null : null; // (backtest shown in Méthode)
  const fs = I.fixed_share;
  $("#obsKpis").innerHTML = [
    `<div class="kpi"><div class="k">Écart d'énergie dans le catalogue</div><div class="v">×${fmt(I.spread.factor)}</div>
      <div class="t">entre le modèle le plus sobre et le plus énergivore</div><div class="s">${esc(I.spread.min_model)} ${sig(I.spread.min_wh)} Wh → ${esc(I.spread.max_model)} ${sig(I.spread.max_wh)} Wh</div></div>`,
    `<div class="kpi"><div class="k">Taxe du raisonnement (GPT-5)</div><div class="v">×${fmt(g5.energy_factor, 1)}</div>
      <div class="t">d'énergie entre « minimal » et « high »</div><div class="s">dont ×${fmt(g5.variants[3].energy_wh / g5.variants[2].energy_wh, 1)} de « medium » à « high » pour +${fmt(g5.variants[3].quality - g5.variants[2].quality, 1)} pt de qualité</div></div>`,
    `<div class="kpi"><div class="k">Même modèle, autre configuration</div><div class="v">×${fmt(worstPair.factor, 1)}</div>
      <div class="t">${esc(worstPair.label.toLowerCase())}</div><div class="s">${esc(worstPair.a)} vs ${esc(worstPair.b.replace(worstPair.a.split(" Latency")[0], "").trim() || worstPair.b)}</div></div>`,
    `<div class="kpi"><div class="k">Énergie de « réflexion »</div><div class="v">${fmt(fs.reasoning_median * 100)} %</div>
      <div class="t">de l'énergie d'un modèle de raisonnement est dépensée avant le 1er mot</div><div class="s">contre ${fmt(fs.non_reasoning_median * 100)} % pour les autres (médianes)</div></div>`,
  ].join("");

  const groups = { none: "Sans raisonnement", reasoning: "Avec raisonnement (explicite ou implicite)", minimal: "Raisonnement minimal" };
  const grp = (r) => (r === "none" ? "none" : r === "minimal" ? "minimal" : "reasoning");  // implicit -> reasoning
  const col = { none: T.s1, reasoning: T.s2, minimal: T.s3 };
  chart("chartCatalog", {
    grid: { left: 58, right: 20, top: 36, bottom: 46 },
    legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: T.text2, fontSize: 11 } },
    tooltip: { formatter: (p) => `<b>${esc(p.data.m.model)}</b><br>${esc(p.data.m.host)} · ${esc(reasoningLabel(p.data.m.reasoning))}<br>Énergie : <b>${sig(p.data.m.energy_wh)} Wh</b><br>Qualité générale : <b>${fmt(p.data.m.quality, 1)}</b>/100` },
    xAxis: axis(T, { type: "log", name: "Wh par requête (1 000 tokens)", nameLocation: "middle", nameGap: 28, axisLabel: { color: T.text2, fontSize: 11, formatter: (v) => sig(v) } }),
    yAxis: axis(T, { type: "value", name: "Qualité générale (moy. des tâches)", nameLocation: "middle", nameGap: 34 }),
    series: Object.entries(groups).map(([k, label]) => ({
      name: label, type: "scatter", symbolSize: 10,
      itemStyle: { color: col[k], borderColor: T.surface, borderWidth: 1.5 },
      data: I.scatter.filter((m) => grp(m.reasoning) === k).map((m) => ({ value: [m.energy_wh, m.quality], m })),
    })),
  });

  const fam = I.reasoning_tax, cats = [], vals = [];
  Object.entries(fam).forEach(([f, d]) => d.variants.forEach((v) => { cats.push(v.model.replace(f + " ", "").replace(/[()]/g, "") + `\n${f}`); vals.push(v); }));
  chart("chartReasoning", {
    grid: { left: 56, right: 16, top: 30, bottom: 56 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const v = vals[ps[0].dataIndex];
      return `<b>${esc(v.model)}</b><br>Énergie : <b>${sig(v.energy_wh)} Wh</b><br>Qualité générale : <b>${fmt(v.quality, 1)}</b><br>Part « réflexion » : ${fmt(v.fixed_share * 100)} %<br>1er mot : ${sig(v.ttft_s)} s`; } },
    xAxis: axis(T, { type: "category", data: cats, axisLabel: { color: T.text2, fontSize: 10, interval: 0 }, splitLine: { show: false } }),
    yAxis: axis(T, { type: "value", name: "Wh / requête", nameLocation: "middle", nameGap: 34 }),
    series: [{ type: "bar", data: vals.map((v) => v.energy_wh), barMaxWidth: 26,
      itemStyle: { color: (p) => [T.s1, T.s1, T.s1, T.s1].at(0), borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: "top", color: T.text2, fontSize: 10, formatter: (p) => `Q ${fmt(vals[p.dataIndex].quality)}` } }],
  });

  const hp = I.host_effect, hc = [], hv = [];
  hp.forEach((p) => { const lo = p.energy_a <= p.energy_b; hc.push(p.a, p.b); hv.push({ v: p.energy_a, lo, p }, { v: p.energy_b, lo: !lo, p }); });
  chart("chartHosts", {
    grid: { left: 210, right: 50, top: 10, bottom: 26 },
    tooltip: { trigger: "item", formatter: (p) => { const d = hv[p.dataIndex]; return `<b>${esc(hc[p.dataIndex])}</b><br>${sig(d.v)} Wh / requête<br>Écart dans la paire : ×${fmt(d.p.factor, 1)}<br>${esc(d.p.label)}`; } },
    xAxis: axis(T, { type: "value", name: "Wh" }),
    yAxis: axis(T, { type: "category", data: hc, inverse: true, axisLabel: { color: T.text2, fontSize: 11 }, splitLine: { show: false } }),
    series: [{ type: "bar", barMaxWidth: 14, data: hv.map((d) => ({ value: d.v, itemStyle: { color: d.lo ? T.brand : T.s2, borderRadius: [0, 4, 4, 0] } })),
      label: { show: true, position: "right", fontSize: 10, color: T.text2, formatter: (p) => hv[p.dataIndex].lo ? "" : `×${fmt(hv[p.dataIndex].p.factor, 1)}` } }],
  });

  const H = I.hosts.slice().sort((a, b) => a.carbon_per_wh - b.carbon_per_wh);
  chart("chartIntensity", {
    title: [{ text: "g CO₂e / Wh", left: "2%", top: 0, textStyle: { fontSize: 12, color: T.text2, fontWeight: 600 } },
      { text: "mL d'eau / Wh", left: "52%", top: 0, textStyle: { fontSize: 12, color: T.text2, fontWeight: 600 } }],
    grid: [{ left: 80, width: "34%", top: 28, bottom: 20 }, { left: "62%", right: 30, top: 28, bottom: 20 }],
    tooltip: { trigger: "item" },
    xAxis: [axis(T, { type: "value", gridIndex: 0 }), axis(T, { type: "value", gridIndex: 1 })],
    yAxis: [axis(T, { type: "category", data: H.map((h) => h.host), gridIndex: 0, inverse: true, splitLine: { show: false } }),
      axis(T, { type: "category", data: H.map((h) => h.host), gridIndex: 1, inverse: true, splitLine: { show: false } })],
    series: [
      { type: "bar", xAxisIndex: 0, yAxisIndex: 0, data: H.map((h) => h.carbon_per_wh), barMaxWidth: 14, itemStyle: { color: T.s1, borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: "right", fontSize: 10, color: T.text2, formatter: (p) => fmt(p.value, 3) } },
      { type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: H.map((h) => h.water_per_wh), barMaxWidth: 14, itemStyle: { color: T.s1, borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: "right", fontSize: 10, color: T.text2, formatter: (p) => fmt(p.value, 2) } },
    ],
  });

  const sel = $("#trendModel");
  if (!sel.options.length) {
    sel.innerHTML = S.meta.models.map((m) => `<option ${m === "GPT-5 (high)" ? "selected" : ""}>${esc(m)}</option>`).join("");
    sel.addEventListener("change", drawTrend);
  }
  drawTrend();
}
async function drawTrend() {
  const T = theme(), m = $("#trendModel").value;
  const t = await api(`/api/trends/${encodeURIComponent(m)}`);
  const cw = S.insights.trends.catalogue_weekly;
  const vol = S.insights.trends.volatility_cv;
  chart("chartTrend", {
    grid: { left: 58, right: 24, top: 30, bottom: 30 },
    legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, textStyle: { color: T.text2, fontSize: 11 } },
    tooltip: { trigger: "axis", valueFormatter: (v) => (v == null ? "—" : `${sig(v)} Wh`) },
    xAxis: axis(T, { type: "time", splitLine: { show: false } }),
    yAxis: axis(T, { type: "value", name: "Wh (1 000 tokens)", nameLocation: "middle", nameGap: 34 }),
    series: [
      { name: m, type: "line", data: t.weeks.map((w, i) => [w, t.energy_wh[i]]), lineStyle: { color: T.brand, width: 2 }, itemStyle: { color: T.brand }, symbol: "none" },
      { name: "Médiane du catalogue", type: "line", data: cw.weeks.map((w, i) => [w, cw.median_wh[i]]), lineStyle: { color: T.text3, width: 1.5, type: "dashed" }, itemStyle: { color: T.text3 }, symbol: "none" },
    ],
  });
  $("#trendNote").textContent = `Valeurs hebdomadaires, normalisées à 1 000 tokens par le modèle physique (temps de service). Sur les 90 derniers jours, la variabilité jour à jour est faible pour la plupart des modèles (CV médian ≈ ${fmt(vol.median * 100, 1)} %, 90e centile ${fmt(vol.p90 * 100)} %) : une décision prise aujourd'hui reste valable dans les semaines suivantes, ce que confirme le backtest.`;
}

/* ================================================================ METHOD */
async function renderMethod(force) {
  if (!S.evaluation) S.evaluation = await api("/api/evaluation");
  else if (!force && S.methodDone) return;
  S.methodDone = true;
  const E = S.evaluation, T = theme();
  $("#pipeline").innerHTML = [
    ["01", "Nettoyage", "Parsing des %, « -- », virgules ; 519 doublons de clé fusionnés ; 5 lignes sans impact écartées."],
    ["02", "Modèle d'impact", "E = w × (TTFT + L / débit), calibré sur 49 jours ; carbone = E × CIF, eau = E × (WUE/PUE + WUE source)."],
    ["03", "Qualité par tâche", "13 benchmarks → 9 profils de tâche ; trous comblés par KNN choisi par validation croisée."],
    ["04", "Décision", "Routeur : min. impact s.c. qualité ≥ seuil, latence, hébergeurs. Flotte : MILP exact (HiGHS)."],
    ["05", "Preuve", "Backtest hors-période sur la consommation réellement observée après chaque décision."],
  ].map(([n, t, d]) => `<div class="step"><div class="n">ÉTAPE ${n}</div><div class="t">${t}</div><div class="d">${d}</div></div>`).join("");

  const b9 = E.backtest["0.9"], im = E.impact_model, imp = E.imputation;
  $("#evalKpis").innerHTML = [
    kpi("Économie réalisée (backtest, seuil 90 %)", `−${fmt(b9.mean_savings_vs_baseline_pct)} %`, `vs ${esc(b9.baseline_model)} · min. −${fmt(b9.min_savings_vs_baseline_pct)} % sur ${b9.n_dates} dates`),
    kpi("vs « meilleur modèle par tâche »", `−${fmt(b9.mean_savings_vs_best_quality_pct)} %`, `qualité conservée : ${fmt(b9.mean_quality_retention * 100)} % du meilleur`),
    kpi("Écart à l'oracle (regret)", `${fmt(b9.mean_regret_vs_oracle_pct, 1)} %`, "vs le meilleur choix possible connaissant le futur"),
    kpi("Erreur de l'estimateur d'énergie", `${fmt(im.out_of_time.hybrid_median_ape, 1)} %`, `erreur médiane hors-période (MAPE ${fmt(im.out_of_time.hybrid_mape, 1)} %)`),
  ].join("");

  const P = b9.per_date;
  chart("chartBacktest", {
    grid: { left: 56, right: 16, top: 34, bottom: 30 },
    legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: T.text2, fontSize: 11 } },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: (v) => `−${fmt(v, 1)} %` },
    xAxis: axis(T, { type: "category", data: P.map((d) => d.date), splitLine: { show: false } }),
    yAxis: axis(T, { type: "value", name: "Économie réalisée (%)", nameLocation: "middle", nameGap: 34, max: 100 }),
    series: [
      { name: `vs ${b9.baseline_model} pour tout`, type: "bar", data: P.map((d) => d.savings_vs_baseline_pct), itemStyle: { color: T.s2, borderRadius: [4, 4, 0, 0] }, barMaxWidth: 18 },
      { name: "vs meilleur modèle de chaque tâche", type: "bar", data: P.map((d) => d.savings_vs_best_quality_pct), itemStyle: { color: T.s1, borderRadius: [4, 4, 0, 0] }, barMaxWidth: 18 },
    ],
  });
  $("#btTable").innerHTML = `<thead><tr><th>Seuil qualité</th><th class="num">Économie vs ${esc(b9.baseline_model)}</th><th class="num">vs meilleur/tâche</th>
    <th class="num">Qualité conservée</th><th class="num">Regret oracle</th><th class="num">Erreur prévision</th></tr></thead><tbody>` +
    Object.entries(E.backtest).map(([k, v]) => `<tr><td>≥ ${fmt(+k * 100)} %</td><td class="num">−${fmt(v.mean_savings_vs_baseline_pct, 1)} %</td>
      <td class="num">−${fmt(v.mean_savings_vs_best_quality_pct, 1)} %</td><td class="num">${fmt(v.mean_quality_retention * 100, 1)} %</td>
      <td class="num">${fmt(v.mean_regret_vs_oracle_pct, 1)} %</td><td class="num">${fmt(v.mean_prediction_error_pct, 1)} %</td></tr>`).join("") + "</tbody>";

  const o = im.out_of_time, u = im.unseen_length;
  $("#impactTable").innerHTML = `<thead><tr><th>Estimateur d'énergie / requête</th><th class="num">Hors-période (MAPE / méd.)</th><th class="num">Longueur jamais vue (MAPE / méd.)</th></tr></thead><tbody>
    <tr class="hl"><td><b>Hybride SobrIA</b> (physique calibrée)</td><td class="num">${fmt(o.hybrid_mape, 1)} % / ${fmt(o.hybrid_median_ape, 1)} %</td><td class="num">${fmt(u.hybrid_mape, 1)} % / ${fmt(u.hybrid_median_ape, 1)} %</td></tr>
    <tr><td>Physique seule</td><td class="num">${fmt(o.physical_mape, 1)} % / ${fmt(o.physical_median_ape, 1)} %</td><td class="num">${fmt(u.physical_mape, 1)} % / ${fmt(u.physical_median_ape, 1)} %</td></tr>
    <tr><td>Proportionnel aux tokens (référence)</td><td class="num">${fmt(o.proportional_mape, 1)} %</td><td class="num">${fmt(u.proportional_mape, 1)} % / ${fmt(u.proportional_median_ape, 1)} %</td></tr>
    <tr><td>Dernière mesure à la même longueur</td><td class="num">${fmt(o.common_naive_lookup_mape, 1)} % <span class="muted">(${fmt(o.naive_coverage_pct)} % de couverture)</span></td><td class="num">impossible</td></tr></tbody>`;
  $("#imputeTable").innerHTML = `<thead><tr><th>Imputation des benchmarks manquants</th><th class="num">Erreur absolue moy. (points)</th></tr></thead><tbody>` +
    Object.entries(imp.results).sort((a, b) => a[1].mae - b[1].mae).map(([k, v]) => `<tr class="${k === imp.best ? "hl" : ""}"><td>${esc(k)}${k === imp.best ? " <b>✓ retenu</b>" : ""}</td>
      <td class="num">${fmt(v.mae, 1)} ± ${fmt(v.mae_std, 1)}</td></tr>`).join("") +
    `<tr><td colspan="2" class="muted small">${esc(imp.protocol)} · ${imp.n_models} modèles</td></tr></tbody>`;

  const dq = E.data_quality;
  const pr = dq.projection_100B_over_1B["Energy Consumption of N Billion Prompts (MWh)"];
  $("#dqList").innerHTML = [
    `<b>Impacts déterministes :</b> carbone = énergie × CIF (écart max ${dq.check_carbon_eq_energy_x_cif.toExponential(0)}), eau sur site = énergie × WUE/PUE, « Combined » = moyenne Min/Max. Prédire le carbone par ML à partir de ces colonnes serait une fuite de données : nous utilisons la relation exacte.`,
    `<b>Énergie ≈ temps de service × puissance :</b> la formule (TTFT + L/débit) × P × PUE explique ${fmt(dq.physical_formula_r2_log * 100)} % de la variance (log) ; ratio médian ${fmt(dq.physical_formula_ratio["50%"], 3)}.`,
    `<b>Colonnes de projection incohérentes :</b> « Energy/Household/University … 100 Billion » ne valent pas 100 × la colonne 1B dans ${fmt(pr.share_rows_not_100x, 1)} % des lignes (ratio min. ${fmt(pr.min_ratio)}). Nous recalculons les projections à partir des valeurs par requête.`,
    `<b>Facteur « vol transatlantique » instable :</b> de ${fmt(dq.atlantic_flight_factor_range[0])} à ${fmt(dq.atlantic_flight_factor_range[1])} tCO₂e selon les lignes : équivalence non utilisée.`,
    `<b>Intelligence Index rééchelonné</b> le ${Object.keys(dq.aaii_rescale_dates)[0]} (${Object.values(dq.aaii_rescale_dates)[0]} modèles changent le même jour, ex. GPT-5 high 68 → 44) : non comparable dans le temps, d'où l'usage des benchmarks bruts (stables).`,
    `<b>${dq.key_duplicate_rows} doublons de clé</b> (date × modèle × longueur, hébergeur DeepSeek) : mesures répétées le même jour, fusionnées par moyenne.`,
    `<b>Paramètres d'infrastructure non constants par hébergeur</b> (contrairement à l'annexe) : le CIF change le 2025-10-26 (AWS 0,385 → 0,30 ; Azure 0,3528 → 0,34) et l'utilisation GPU dépend de la taille du modèle.`,
    `<b>Couverture :</b> Chatbot Arena ne contient que « -- » ; Intelligence Index absent dans ${fmt(dq.missing_pct["Artificial Analysis Intelligence Index"], 1)} % des lignes ; la longueur 2 000 tokens n'existe qu'entre avril et juillet 2026.`,
  ].map((x) => `<li>${x}</li>`).join("");
}

/* ================================================================ boot */
(async function boot() {
  const saved = localStorage.getItem("sobria-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  try {
    S.meta = await api("/api/meta");
    $("#dataBadge").textContent = `Catalogue au ${new Date(S.meta.catalog_end).toLocaleDateString("fr-FR")} · ${S.meta.models.length} modèles`;
    initCopilot(); initFleet();
    const h = location.hash.replace("#", "");
    if (h) { const b = document.querySelector(`.tab[data-tab="${h}"]`); if (b) b.click(); }
  } catch (e) { toast("API indisponible : " + e.message); }
})();
