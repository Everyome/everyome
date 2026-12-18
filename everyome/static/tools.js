/* Bench tools: calculators (molarity, dilution, serial dilution, a buffer from stock solutions, percent solutions,
   DNA and RNA concentration) and common buffer recipes scaled to any volume and strength. Loaded after app.js and uses
   its helpers. Everything is worked out in the page, so it works the same in Everyome Pocket with no network. */
"use strict";

(() => {
  // ------------------------------------------------------------------ units (factor to the base unit)
  const U = {
    mass: [["g", 1], ["mg", 1e-3], ["µg", 1e-6], ["ng", 1e-9]],
    vol: [["L", 1], ["mL", 1e-3], ["µL", 1e-6]],
    molar: [["M", 1], ["mM", 1e-3], ["µM", 1e-6], ["nM", 1e-9], ["pM", 1e-12]],
  };
  // Intent: concentrations for dilutions come in four families; C1 and C2 must be in the same one.
  const CONC = [["M", "molar", 1], ["mM", "molar", 1e-3], ["µM", "molar", 1e-6], ["nM", "molar", 1e-9], ["pM", "molar", 1e-12],
    ["mg/mL", "mass", 1], ["µg/mL", "mass", 1e-3], ["ng/µL", "mass", 1e-3], ["µg/µL", "mass", 1], ["g/L", "mass", 1],
    ["%", "percent", 1], ["X", "fold", 1], ["U/µL", "units", 1], ["U/mL", "units", 1e-3]];
  const concOf = name => CONC.find(c => c[0] === name);

  // A number shown with 4 significant figures, without trailing zeros.
  const num = v => { if (!isFinite(v)) return "–"; const a = Math.abs(v);
    const s = a >= 1e5 || (a > 0 && a < 1e-3) ? v.toExponential(3) : (+v.toPrecision(4)).toString(); return s.replace(/\.?0+e/, "e"); };
  // A quantity in the unit that keeps the number between 1 and 1000 (base value in, "12.5 mL" out).
  const best = (v, list) => { const u = list.find(([, f]) => Math.abs(v) / f >= 1) || list[list.length - 1]; return `${num(v / u[1])} ${u[0]}`; };

  const unitSel = (id, list, def) => `<select id="${id}-u" aria-label="Unit">${list.map(([n]) => `<option ${n === def ? "selected" : ""}>${n}</option>`).join("")}</select>`;
  const qty = (id, label, list, def, val = "") => `<label class="field"><span>${label}</span><span class="qty"><input type="number" inputmode="decimal" step="any" min="0" id="${id}" value="${val}">${unitSel(id, list, def)}</span></label>`;
  const plain = (id, label, val = "", unit = "") => `<label class="field"><span>${label}</span><span class="qty"><input type="number" inputmode="decimal" step="any" min="0" id="${id}" value="${val}">${unit ? `<span class="unit muted" style="padding:9px 8px">${unit}</span>` : ""}</span></label>`;
  const factor = (el, id, list) => list.find(([n]) => n === $(`#${id}-u`, el).value)[1];
  const val = (el, id) => { const x = $(`#${id}`, el).value; return x === "" ? NaN : +x; };
  const out = (el, html, bad = false) => { const o = $("#calcout", el); o.className = "calcout" + (bad ? " bad" : ""); o.innerHTML = html; };
  const solveChoice = (opts, def) => `<div class="seg-solve" role="radiogroup" aria-label="Work out">${opts.map(([v, l]) =>
    `<button type="button" class="chip" role="radio" data-solve="${v}" aria-pressed="${v === def}" aria-checked="${v === def}">${l}</button>`).join("")}</div>`;
  // Intent: the quantity being worked out is shown in place but can't be typed into, so it is clear which one it is.
  function wireSolve(el, def, ids, calc) {
    let solve = def;
    const mark = () => { ids.forEach(([k, id]) => { const i = $(`#${id}`, el); i.readOnly = k === solve; i.classList.toggle("solve", k === solve); i.tabIndex = k === solve ? -1 : 0; });
      $$("[data-solve]", el).forEach(b => { b.setAttribute("aria-pressed", b.dataset.solve === solve); b.setAttribute("aria-checked", b.dataset.solve === solve); }); };
    $$("[data-solve]", el).forEach(b => b.onclick = () => { solve = b.dataset.solve; mark(); calc(solve); });
    el.addEventListener("input", () => calc(solve)); el.addEventListener("change", () => calc(solve));
    mark(); calc(solve);
  }
  const page = (el, kicker, title, lede_) => { el.innerHTML = head("⚗︎", kicker, title, lede_); };

  // ------------------------------------------------------------------ the calculators
  const TOOLS = [
    { id: "molarity", title: "Molarity", text: "Grams to weigh out for a solution, or the concentration you made" },
    { id: "dilution", title: "Dilution", text: "C₁V₁ = C₂V₂: how much stock to add" },
    { id: "serial", title: "Serial dilution", text: "A dilution series for standards, with the volume to move along" },
    { id: "stocks", title: "Buffer from stocks", text: "Mix stock solutions to final concentrations, and the water to add" },
    { id: "nucleic", title: "DNA and RNA", text: "ng/µL to nM and copies, from the length" },
    { id: "percent", title: "Percent solutions", text: "% w/v and % v/v" },
    { id: "recipes", title: "Buffer recipes", text: "TAE, TBE, PBS, TE, SSC, LB and more, scaled to your volume" },
  ];

  VIEWS["tool:molarity"] = el => {
    page(el, "Bench tools", "Molarity", "Mass = concentration × volume × molecular weight. Pick what to work out; fill in the rest.");
    el.insertAdjacentHTML("beforeend", `<div class="card">${solveChoice([["mass", "Mass to weigh"], ["conc", "Concentration"], ["vol", "Volume"]], "mass")}
      <div class="calc">${plain("mw", "Molecular weight (formula weight)", "58.44", "g/mol")}${qty("conc", "Concentration", U.molar, "M", "1")}
        ${qty("vol", "Final volume", U.vol, "mL", "100")}${qty("mass", "Mass", U.mass, "g", "")}</div>
      <div id="calcout" class="calcout"></div>
      <p class="small muted" style="margin:10px 0 0">Use the formula weight on the bottle: it includes any water of crystallisation (for example MgCl₂·6H₂O is 203.3 g/mol, not 95.2).</p></div>`);
    wireSolve(el, "mass", [["mass", "mass"], ["conc", "conc"], ["vol", "vol"]], s => {
      const mw = val(el, "mw"), c = val(el, "conc") * factor(el, "conc", U.molar), v = val(el, "vol") * factor(el, "vol", U.vol), m = val(el, "mass") * factor(el, "mass", U.mass);
      if (!(mw > 0)) return out(el, "Enter the molecular weight.", true);
      if (s === "mass") { if (!(c > 0 && v > 0)) return out(el, "Enter the concentration and volume.", true);
        const g = c * v * mw; $("#mass", el).value = num(g / factor(el, "mass", U.mass));
        return out(el, `Weigh out <b>${best(g, U.mass)}</b> and dissolve in water to a final volume of ${best(v, U.vol)}.`); }
      if (s === "conc") { if (!(m > 0 && v > 0)) return out(el, "Enter the mass and volume.", true);
        const M = m / mw / v; $("#conc", el).value = num(M / factor(el, "conc", U.molar));
        return out(el, `${best(m, U.mass)} in ${best(v, U.vol)} is <b>${best(M, U.molar)}</b>.`); }
      if (!(m > 0 && c > 0)) return out(el, "Enter the mass and concentration.", true);
      const L = m / mw / c; $("#vol", el).value = num(L / factor(el, "vol", U.vol));
      return out(el, `Dissolve ${best(m, U.mass)} to a final volume of <b>${best(L, U.vol)}</b> for ${best(c, U.molar)}.`);
    });
  };

  VIEWS["tool:dilution"] = el => {
    page(el, "Bench tools", "Dilution", "C₁ × V₁ = C₂ × V₂. C₁ is the stock, C₂ what you want, V₂ the volume you want to end with.");
    const cl = CONC.map(c => [c[0], c[2]]);
    el.insertAdjacentHTML("beforeend", `<div class="card">${solveChoice([["v1", "Stock to add (V₁)"], ["c2", "Final concentration (C₂)"], ["v2", "Final volume (V₂)"], ["c1", "Stock concentration (C₁)"]], "v1")}
      <div class="calc">${qty("c1", "Stock concentration (C₁)", cl, "mM", "100")}${qty("v1", "Stock to add (V₁)", U.vol, "µL", "")}
        ${qty("c2", "Final concentration (C₂)", cl, "mM", "10")}${qty("v2", "Final volume (V₂)", U.vol, "mL", "1")}</div>
      <div id="calcout" class="calcout"></div></div>`);
    wireSolve(el, "v1", [["c1", "c1"], ["v1", "v1"], ["c2", "c2"], ["v2", "v2"]], s => {
      const u1 = concOf($("#c1-u", el).value), u2 = concOf($("#c2-u", el).value);
      if (u1[1] !== u2[1]) return out(el, `The stock is in ${u1[0]} and the final concentration in ${u2[0]}; use the same kind of unit for both (to go between mass and molar, use Molarity first).`, true);
      const c1 = val(el, "c1") * u1[2], c2 = val(el, "c2") * u2[2], v1 = val(el, "v1") * factor(el, "v1", U.vol), v2 = val(el, "v2") * factor(el, "v2", U.vol);
      const cu = CONC.filter(c => c[1] === u1[1]).map(c => [c[0], c[2]]).filter((c, i, a) => a.findIndex(x => x[1] === c[1]) === i);
      const say = (V1, V2) => V1 > V2 ? "That needs more stock than the final volume: the stock is weaker than the concentration you want."
        : `Add <b>${best(V1, U.vol)}</b> of stock to <b>${best(V2 - V1, U.vol)}</b> of diluent (${best(V2, U.vol)} in total).`;
      if (s === "v1") { if (!(c1 > 0 && c2 > 0 && v2 > 0)) return out(el, "Enter C₁, C₂ and V₂.", true);
        const V1 = c2 * v2 / c1; $("#v1", el).value = num(V1 / factor(el, "v1", U.vol)); return out(el, say(V1, v2), V1 > v2); }
      if (s === "v2") { if (!(c1 > 0 && c2 > 0 && v1 > 0)) return out(el, "Enter C₁, C₂ and V₁.", true);
        const V2 = c1 * v1 / c2; $("#v2", el).value = num(V2 / factor(el, "v2", U.vol)); return out(el, say(v1, V2), v1 > V2); }
      if (s === "c2") { if (!(c1 > 0 && v1 > 0 && v2 > 0)) return out(el, "Enter C₁, V₁ and V₂.", true);
        const C2 = c1 * v1 / v2; $("#c2", el).value = num(C2 / u2[2]); return out(el, `${best(v1, U.vol)} of stock in ${best(v2, U.vol)} gives <b>${best(C2, cu)}</b>.`, v1 > v2); }
      if (!(c2 > 0 && v1 > 0 && v2 > 0)) return out(el, "Enter V₁, C₂ and V₂.", true);
      const C1 = c2 * v2 / v1; $("#c1", el).value = num(C1 / u1[2]); return out(el, `The stock must be <b>${best(C1, cu)}</b>.`);
    });
  };

  VIEWS["tool:serial"] = el => {
    page(el, "Bench tools", "Serial dilution", "Each tube is the one before it diluted by the same factor, as for a standard curve.");
    const cl = CONC.map(c => [c[0], c[2]]);
    el.insertAdjacentHTML("beforeend", `<div class="card"><div class="calc">${qty("start", "First tube's concentration", cl, "ng/µL", "10")}
        ${plain("fold", "Dilution factor", "10", "-fold")}${plain("n", "Number of tubes (including the first)", "6")}${qty("vf", "Volume left in each tube", U.vol, "µL", "100")}</div>
      <div id="calcout" class="calcout"></div><div id="series" style="margin-top:14px"></div></div>`);
    const calc = () => {
      const u = concOf($("#start-u", el).value), c0 = val(el, "start"), f = val(el, "fold"), n = Math.round(val(el, "n")), vf = val(el, "vf") * factor(el, "vf", U.vol);
      if (!(c0 > 0 && f > 1 && n >= 2 && n <= 40 && vf > 0)) { $("#series", el).innerHTML = ""; return out(el, "Enter a concentration, a factor above 1, 2 to 40 tubes and a volume.", true); }
      const t = vf / (f - 1);
      out(el, `Put <b>${best(vf, U.vol)}</b> of diluent in tubes 2 to ${n}. Make tube 1 with ${best(vf + t, U.vol)} at the starting concentration, then move <b>${best(t, U.vol)}</b> from each tube into the next and mix. Take ${best(t, U.vol)} out of the last tube too, so every tube ends with ${best(vf, U.vol)}.`);
      $("#series", el).innerHTML = `<div class="tablewrap"><table><thead><tr><th>Tube</th><th>Concentration</th><th>Dilution of tube 1</th></tr></thead><tbody>${Array.from({ length: n }, (_, i) =>
        `<tr><td>${i + 1}</td><td class="mono">${num(c0 / f ** i)} ${esc(u[0])}</td><td class="mono">${i ? `1 : ${num(f ** i)}` : "–"}</td></tr>`).join("")}</tbody></table></div>`;
    };
    el.addEventListener("input", calc); el.addEventListener("change", calc); calc();
  };

  // A buffer made from stock solutions: each component's volume, then water to the final volume.
  VIEWS["tool:stocks"] = el => {
    page(el, "Bench tools", "Buffer from stocks", "List each stock and the final concentration you want; this works out how much of each to add.");
    const cl = CONC.map(c => [c[0], c[2]]);
    const rows = JSON.parse(localStorage.getItem("everyome-stocks") || "null") || [
      { name: "Tris-HCl pH 8.0", s: "1", su: "M", f: "10", fu: "mM" }, { name: "EDTA pH 8.0", s: "0.5", su: "M", f: "1", fu: "mM" }, { name: "NaCl", s: "5", su: "M", f: "150", fu: "mM" }];
    el.insertAdjacentHTML("beforeend", `<div class="card"><div class="calc" style="margin-bottom:14px">${qty("total", "Final volume", U.vol, "mL", "50")}</div>
      <div class="tablewrap"><table class="stocks"><thead><tr><th>Component</th><th>Stock</th><th></th><th>Final</th><th></th><th>Add</th><th></th></tr></thead><tbody id="srows"></tbody></table></div>
      <div class="row" style="margin-top:10px"><button type="button" class="btn small" id="sadd">Add a component</button></div>
      <div id="calcout" class="calcout"></div></div>`);
    const sel = (v, k) => `<select data-k="${k}" aria-label="Unit">${cl.map(([n]) => `<option ${n === v ? "selected" : ""}>${n}</option>`).join("")}</select>`;
    const draw = () => { $("#srows", el).innerHTML = rows.map((r, i) => `<tr data-i="${i}"><td><input type="text" data-k="name" value="${esc(r.name)}" aria-label="Component"></td>
      <td><input type="number" step="any" min="0" inputmode="decimal" data-k="s" value="${esc(r.s)}" aria-label="Stock concentration"></td><td>${sel(r.su, "su")}</td>
      <td><input type="number" step="any" min="0" inputmode="decimal" data-k="f" value="${esc(r.f)}" aria-label="Final concentration"></td><td>${sel(r.fu, "fu")}</td>
      <td class="out" data-out></td><td><button type="button" class="btn small" data-del="${i}" aria-label="Remove ${esc(r.name || "this component")}">✕</button></td></tr>`).join(""); calc(); };
    const calc = () => {
      const V = val(el, "total") * factor(el, "total", U.vol); let used = 0, bad = "";
      $$("#srows tr", el).forEach(tr => {
        const r = rows[+tr.dataset.i], a = concOf(r.su), b = concOf(r.fu), o = $("[data-out]", tr);
        if (a[1] !== b[1]) { o.textContent = "units differ"; bad = bad || `${r.name || "A component"}: the stock and final concentrations need the same kind of unit.`; return; }
        const s = +r.s * a[2], f = +r.f * b[2];
        if (!(s > 0) || !(f >= 0) || r.s === "" || r.f === "") { o.textContent = "–"; return; }
        if (f > s) { o.textContent = "stock too weak"; bad = bad || `${r.name || "A component"}: the stock is weaker than the final concentration.`; return; }
        const v = f * V / s; used += v; o.textContent = best(v, U.vol);
      });
      if (!(V > 0)) return out(el, "Enter the final volume.", true);
      if (bad) return out(el, bad, true);
      if (used > V) return out(el, `The stocks add up to ${best(used, U.vol)}, more than the final volume. Use stronger stocks or a larger volume.`, true);
      out(el, `Add the volumes above, then water to <b>${best(V, U.vol)}</b> (about <b>${best(V - used, U.vol)}</b> of water).`);
      localStorage.setItem("everyome-stocks", JSON.stringify(rows));
    };
    el.addEventListener("input", ev => { const tr = ev.target.closest("tr[data-i]"); if (tr && ev.target.dataset.k) rows[+tr.dataset.i][ev.target.dataset.k] = ev.target.value; calc(); });
    el.addEventListener("change", ev => { const tr = ev.target.closest("tr[data-i]"); if (tr && ev.target.dataset.k) rows[+tr.dataset.i][ev.target.dataset.k] = ev.target.value; calc(); });
    el.addEventListener("click", ev => {
      const d = ev.target.closest("[data-del]"); if (d) { rows.splice(+d.dataset.del, 1); draw(); }
      if (ev.target.id === "sadd") { rows.push({ name: "", s: "", su: "M", f: "", fu: "mM" }); draw(); $$("#srows input[data-k=name]", el).pop().focus(); }
    });
    draw();
  };

  // Molecular weights from length, as NEB's calculator gives them (https://nebiocalculator.neb.com/).
  const NA_MW = { ds: [617.96, 36.04, "bp", "Double-stranded DNA"], ss: [308.97, 18.02, "nt", "Single-stranded DNA"], rna: [320.5, 159.0, "nt", "RNA (single-stranded)"] };
  VIEWS["tool:nucleic"] = el => {
    page(el, "Bench tools", "DNA and RNA", "Between mass concentration (ng/µL, as a NanoDrop or Qubit gives it) and molar concentration, from the length.");
    el.insertAdjacentHTML("beforeend", `<div class="card">${solveChoice([["nm", "nM from ng/µL"], ["ng", "ng/µL from nM"]], "nm")}
      <div class="calc"><label class="field"><span>Molecule</span><select id="kind">${Object.entries(NA_MW).map(([k, v]) => `<option value="${k}">${v[3]}</option>`).join("")}</select></label>
        ${plain("len", "Length", "500", "bp or nt")}${plain("ng", "Concentration (ng/µL)", "20", "ng/µL")}${plain("nm", "Molar concentration", "", "nM")}</div>
      <div id="calcout" class="calcout"></div>
      <p class="small muted" style="margin:10px 0 0">Molecular weight: dsDNA = bp × 617.96 + 36.04; ssDNA = nt × 308.97 + 18.02; RNA = nt × 320.5 + 159.0 g/mol
        (<a href="https://nebiocalculator.neb.com/" target="_blank" rel="noopener">NEBioCalculator</a>).</p></div>`);
    wireSolve(el, "nm", [["ng", "ng"], ["nm", "nm"]], s => {
      const k = NA_MW[$("#kind", el).value], L = val(el, "len"); if (!(L > 0)) return out(el, "Enter the length.", true);
      const mw = L * k[0] + k[1];
      let nM;
      if (s === "nm") { const ng = val(el, "ng"); if (!(ng > 0)) return out(el, "Enter the concentration in ng/µL.", true); nM = ng * 1e6 / mw; $("#nm", el).value = num(nM); }
      else { nM = val(el, "nm"); if (!(nM > 0)) return out(el, "Enter the concentration in nM.", true); $("#ng", el).value = num(nM * mw / 1e6); }
      out(el, `<b>${num(nM * mw / 1e6)} ng/µL</b> = <b>${num(nM)} nM</b> for a ${num(L)} ${k[2]} molecule (${num(mw)} g/mol): ${num(nM * 6.02214076e8)} copies per µL.`);
    });
  };

  VIEWS["tool:percent"] = el => {
    page(el, "Bench tools", "Percent solutions", "w/v: grams per 100 mL (1% agarose is 1 g in 100 mL). v/v: millilitres per 100 mL (70% ethanol).");
    el.insertAdjacentHTML("beforeend", `<div class="card"><div class="calc"><label class="field"><span>Kind</span><select id="kind"><option value="wv">w/v (a solid)</option><option value="vv">v/v (a liquid)</option></select></label>
        ${plain("pct", "Percent", "1", "%")}${qty("vol", "Final volume", U.vol, "mL", "100")}${plain("pure", "Strength of what you start from (v/v only)", "100", "%")}</div>
      <div id="calcout" class="calcout"></div></div>`);
    const calc = () => {
      const p = val(el, "pct"), v = val(el, "vol") * factor(el, "vol", U.vol), wv = $("#kind", el).value === "wv", pure = val(el, "pure");
      $("#pure", el).closest(".field").hidden = wv;
      if (!(p > 0 && v > 0)) return out(el, "Enter the percent and the volume.", true);
      if (wv) return out(el, `Weigh <b>${best(p / 100 * v * 1000, U.mass)}</b> and make up to ${best(v, U.vol)}.`);
      if (!(pure >= p)) return out(el, "What you start from must be at least as strong as the percent you want.", true);
      const take = p / pure * v;
      out(el, `Take <b>${best(take, U.vol)}</b> and add water to ${best(v, U.vol)} (about ${best(v - take, U.vol)} of water; liquids like ethanol shrink a little on mixing, so top up to the mark).`);
    };
    el.addEventListener("input", calc); el.addEventListener("change", calc); calc();
  };

  // ------------------------------------------------------------------ buffer recipes
  // Amounts are for 1 L at the recipe's base strength; they scale with volume and strength.
  // [name, amount, unit, note]; units: g or mL. Sources: Green & Sambrook, Molecular Cloning, 4th ed. (CSHL Press, 2012)
  // and the recipes of Cold Spring Harbor Protocols (https://cshprotocols.cshlp.org).
  const R = [
    { id: "tae", name: "TAE", group: "Gels", base: 50, strengths: [50, 10, 1], vol: 1000, final: "1X: 40 mM Tris-acetate, 1 mM EDTA, about pH 8.3",
      items: [["Tris base", 242, "g"], ["Glacial acetic acid", 57.1, "mL", "add in a fume hood"], ["0.5 M EDTA pH 8.0", 100, "mL"]],
      steps: ["Dissolve the Tris base in about 70% of the final volume of water.", "Add the acetic acid and EDTA.", "Make up to the final volume with water. Don't adjust the pH."],
      use: "Dilute 50X to 1X for agarose gels and running buffer (20 mL in 1 L)." },
    { id: "tbe", name: "TBE", group: "Gels", base: 10, strengths: [10, 5, 1, 0.5], vol: 1000, final: "1X: 89 mM Tris-borate, 2 mM EDTA, about pH 8.3",
      items: [["Tris base", 108, "g"], ["Boric acid", 55, "g", "reproductive toxicant: gloves, don't breathe the dust"], ["0.5 M EDTA pH 8.0", 40, "mL"]],
      steps: ["Dissolve the Tris base and boric acid in about 80% of the final volume of water.", "Add the EDTA.", "Make up to the final volume with water."],
      use: "10X tends to precipitate in storage; 5X keeps better. Gels are usually run in 0.5X or 1X." },
    { id: "pbs", name: "PBS", group: "Buffers", base: 1, strengths: [10, 1], vol: 1000, final: "1X: 137 mM NaCl, 2.7 mM KCl, 10 mM Na₂HPO₄, 1.8 mM KH₂PO₄, pH 7.4",
      items: [["NaCl", 8, "g"], ["KCl", 0.2, "g"], ["Na₂HPO₄ (anhydrous)", 1.44, "g"], ["KH₂PO₄", 0.24, "g"]],
      steps: ["Dissolve in about 80% of the final volume of water.", "Adjust to pH 7.4 with HCl.", "Make up to the final volume. Autoclave or filter (0.22 µm)."],
      use: "Using Na₂HPO₄·2H₂O instead? Use 1.78 g per litre of 1X; ·7H₂O, 2.68 g." },
    { id: "pbst", name: "PBST (PBS + 0.1% Tween 20)", group: "Buffers", base: 1, strengths: [1], vol: 1000, final: "1X PBS with 0.1% (v/v) Tween 20",
      items: [["10X PBS", 100, "mL"], ["Tween 20", 1, "mL", "viscous: cut the tip, pipette slowly"]],
      steps: ["Add the 10X PBS to about 800 mL of water per litre.", "Add the Tween 20 and mix gently until dissolved.", "Make up to the final volume."] },
    { id: "tbs", name: "TBS", group: "Buffers", base: 10, strengths: [10, 1], vol: 1000, final: "1X: 20 mM Tris, 137 mM NaCl, pH 7.6",
      items: [["Tris base", 24.2, "g"], ["NaCl", 80, "g"]],
      steps: ["Dissolve in about 80% of the final volume of water.", "Adjust to pH 7.6 with concentrated HCl.", "Make up to the final volume."] },
    { id: "tbst", name: "TBST (TBS + 0.1% Tween 20)", group: "Buffers", base: 1, strengths: [1], vol: 1000, final: "1X TBS with 0.1% (v/v) Tween 20",
      items: [["10X TBS", 100, "mL"], ["Tween 20", 1, "mL", "viscous: cut the tip, pipette slowly"]],
      steps: ["Add the 10X TBS to about 800 mL of water per litre.", "Add the Tween 20 and mix gently until dissolved.", "Make up to the final volume."] },
    { id: "te", name: "TE pH 8.0", group: "Buffers", base: 1, strengths: [10, 1], vol: 100, final: "1X: 10 mM Tris-HCl pH 8.0, 1 mM EDTA",
      items: [["1 M Tris-HCl pH 8.0", 10, "mL"], ["0.5 M EDTA pH 8.0", 2, "mL"]],
      steps: ["Mix the stocks with water to the final volume.", "Autoclave or filter (0.22 µm)."] },
    { id: "ssc", name: "SSC", group: "Buffers", base: 20, strengths: [20, 2, 1], vol: 1000, final: "1X: 150 mM NaCl, 15 mM sodium citrate, pH 7.0",
      items: [["NaCl", 175.3, "g"], ["Trisodium citrate dihydrate", 88.2, "g"]],
      steps: ["Dissolve in about 80% of the final volume of water.", "Adjust to pH 7.0 with HCl.", "Make up to the final volume and autoclave."] },
    { id: "edta", name: "0.5 M EDTA pH 8.0", group: "Stocks", base: 1, strengths: [1], vol: 500, final: "0.5 M EDTA, pH 8.0",
      items: [["Na₂EDTA·2H₂O", 186.1, "g"], ["NaOH pellets", 20, "g", "about; add until pH 8.0. Corrosive"]],
      steps: ["Add the EDTA to about 80% of the final volume of water and stir hard.", "Add NaOH a little at a time: EDTA only dissolves as the pH nears 8.0.", "Make up to the final volume and autoclave."] },
    { id: "tris", name: "1 M Tris-HCl", group: "Stocks", base: 1, strengths: [1], vol: 500, final: "1 M Tris-HCl at the pH you set",
      items: [["Tris base", 121.1, "g"], ["Concentrated HCl", 42, "mL", "about, for pH 8.0 (≈60 mL for 7.6, ≈70 mL for 7.4). Corrosive: fume hood"]],
      steps: ["Dissolve the Tris base in about 80% of the final volume of water.", "Add HCl to the pH you want, at room temperature: Tris's pH falls about 0.03 per °C as it warms.", "Make up to the final volume and autoclave."] },
    { id: "nacl", name: "5 M NaCl", group: "Stocks", base: 1, strengths: [1], vol: 500, final: "5 M NaCl",
      items: [["NaCl", 292.2, "g"]], steps: ["Dissolve in about 80% of the final volume of water (it is slow; warm gently).", "Make up to the final volume and autoclave."] },
    { id: "mgcl2", name: "1 M MgCl₂", group: "Stocks", base: 1, strengths: [1], vol: 100, final: "1 M MgCl₂",
      items: [["MgCl₂·6H₂O", 203.3, "g", "very hygroscopic: open a fresh bottle"]], steps: ["Dissolve in water to the final volume.", "Autoclave or filter."] },
    { id: "naoac", name: "3 M sodium acetate pH 5.2", group: "Stocks", base: 1, strengths: [1], vol: 100, final: "3 M sodium acetate, pH 5.2",
      items: [["Sodium acetate trihydrate", 408.3, "g"]], steps: ["Dissolve in about 70% of the final volume of water.", "Adjust to pH 5.2 with glacial acetic acid.", "Make up to the final volume and autoclave."] },
    { id: "sds", name: "10% SDS", group: "Stocks", base: 1, strengths: [1], vol: 100, final: "10% (w/v) SDS",
      items: [["SDS", 100, "g", "wear a mask when weighing: the powder irritates the airways"]],
      steps: ["Dissolve in about 80% of the final volume of water; warm to 68 °C to help.", "Make up to the final volume. Don't autoclave."] },
    { id: "tgs", name: "SDS-PAGE running buffer (Tris-glycine-SDS)", group: "Proteins", base: 10, strengths: [10, 1], vol: 1000, final: "1X: 25 mM Tris, 192 mM glycine, 0.1% SDS, about pH 8.3",
      items: [["Tris base", 30.3, "g"], ["Glycine", 144, "g"], ["SDS", 10, "g", "wear a mask when weighing"]],
      steps: ["Dissolve in about 80% of the final volume of water.", "Make up to the final volume. Don't adjust the pH."] },
    { id: "towbin", name: "Transfer buffer (Towbin)", group: "Proteins", base: 1, strengths: [1], vol: 1000, final: "1X: 25 mM Tris, 192 mM glycine, 20% methanol",
      items: [["Tris base", 3.03, "g"], ["Glycine", 14.4, "g"], ["Methanol", 200, "mL", "toxic and flammable: fume hood"]],
      steps: ["Dissolve the Tris and glycine in about 70% of the final volume of water.", "Add the methanol and make up to the final volume.", "Chill before use."] },
    { id: "lb", name: "LB broth (Miller)", group: "Bacteria", base: 1, strengths: [1], vol: 1000, final: "10 g/L tryptone, 5 g/L yeast extract, 10 g/L NaCl",
      items: [["Tryptone", 10, "g"], ["Yeast extract", 5, "g"], ["NaCl", 10, "g"]],
      steps: ["Dissolve in about 90% of the final volume of water.", "Make up to the final volume and autoclave.", "Add antibiotics once it has cooled below about 55 °C."] },
    { id: "lbagar", name: "LB agar", group: "Bacteria", base: 1, strengths: [1], vol: 500, final: "LB with 1.5% agar (about 25 plates per 500 mL)",
      items: [["Tryptone", 10, "g"], ["Yeast extract", 5, "g"], ["NaCl", 10, "g"], ["Agar", 15, "g"]],
      steps: ["Mix in about 90% of the final volume of water and make up to the volume (agar won't dissolve until autoclaved).", "Autoclave; cool to about 55 °C.", "Add antibiotics, swirl and pour."] },
    { id: "dye", name: "6X DNA loading dye", group: "Gels", base: 1, strengths: [1], vol: 10, final: "6X: 30% glycerol, 0.25% bromophenol blue, 0.25% xylene cyanol FF",
      items: [["Glycerol", 300, "mL"], ["Bromophenol blue", 2.5, "g"], ["Xylene cyanol FF", 2.5, "g"]],
      steps: ["Mix with water to the final volume.", "Store at 4 °C. Use 1 µL per 5 µL of sample."] },
  ];
  const amount = (a, unit) => unit === "g" ? best(a, U.mass) : best(a / 1000, U.vol);

  VIEWS["tool:recipes"] = el => {
    const pick = localStorage.getItem("everyome-recipe") || "tae";
    page(el, "Bench tools", "Buffer recipes", "Common lab recipes, scaled to the volume and strength you want. Check them against your lab's own recipe and the safety data sheets.");
    const groups = [...new Set(R.map(r => r.group))];
    el.insertAdjacentHTML("beforeend", `${groups.map(g => `<div class="chips" style="margin:0 0 8px"><span class="label" style="min-width:70px">${esc(g)}</span>${R.filter(r => r.group === g).map(r =>
        `<button type="button" class="chip" data-r="${r.id}" aria-pressed="${r.id === pick}">${esc(r.name)}</button>`).join("")}</div>`).join("")}
      <div class="card recipe" id="rcard" style="margin-top:14px"></div>
      <p class="small muted">Recipes follow Green and Sambrook, <i>Molecular Cloning: A Laboratory Manual</i>, 4th edition (Cold Spring Harbor Laboratory Press, 2012), and the recipes in
        <a href="https://cshprotocols.cshlp.org" target="_blank" rel="noopener">Cold Spring Harbor Protocols</a>.</p>`);
    const show = id => {
      const r = R.find(x => x.id === id) || R[0]; localStorage.setItem("everyome-recipe", r.id);
      $$("[data-r]", el).forEach(b => b.setAttribute("aria-pressed", b.dataset.r === r.id));
      $("#rcard", el).innerHTML = `<h3 style="margin:0 0 4px">${esc(r.name)}</h3><p class="small muted" style="margin:0 0 14px">${esc(r.final)}</p>
        <div class="calc" style="margin-bottom:14px">${qty("rvol", "Volume to make", U.vol, r.vol >= 1000 ? "L" : "mL", r.vol >= 1000 ? r.vol / 1000 : r.vol)}
          ${r.strengths.length > 1 ? `<label class="field"><span>Strength</span><select id="rstr">${r.strengths.map(s => `<option value="${s}" ${s === r.base ? "selected" : ""}>${s}X</option>`).join("")}</select></label>` : ""}</div>
        <div class="tablewrap"><table><thead><tr><th>Component</th><th style="text-align:right">Amount</th><th>Note</th></tr></thead><tbody id="ritems"></tbody></table></div>
        <ol id="rsteps" style="margin:14px 0 0"></ol>${r.use ? `<p class="small" style="margin:12px 0 0">${esc(r.use)}</p>` : ""}
        <div class="row" style="margin-top:14px"><button type="button" class="btn small" id="rprint">Print</button></div>`;
      const calc = () => {
        const L = val(el, "rvol") * factor(el, "rvol", U.vol), s = $("#rstr", el) ? +$("#rstr", el).value : r.base, k = L * s / r.base;
        $("#ritems", el).innerHTML = (L > 0 ? r.items.map(([n, a, u, note]) => `<tr><td>${esc(n)}</td><td class="amt">${amount(a * k, u)}</td><td class="small muted">${esc(note || "")}</td></tr>`).join("")
          + `<tr><td>Water</td><td class="amt">to ${best(L, U.vol)}</td><td></td></tr>` : `<tr><td colspan="3">Enter a volume.</td></tr>`);
        $("#rsteps", el).innerHTML = r.steps.map(x => `<li>${esc(x)}</li>`).join("");
      };
      $("#rcard", el).oninput = calc; $("#rcard", el).onchange = calc; $("#rprint", el).onclick = () => window.print();
      calc();
    };
    el.addEventListener("click", ev => { const b = ev.target.closest("[data-r]"); if (b) show(b.dataset.r); });
    show(pick);
  };

  // ------------------------------------------------------------------ the area: big buttons, and the sidebar
  VIEWS.tools = el => {
    page(el, "Bench tools", "Bench tools", "Calculators and recipes for making up reagents. They work without a network, on the computer and on a phone or iPad.");
    el.insertAdjacentHTML("beforeend", `<div class="areas-grid toolgrid">${TOOLS.map(t => `<button class="choice areabox" data-go="tool:${t.id}"><h3>${esc(t.title)}</h3><p>${esc(t.text)}</p></button>`).join("")}</div>`);
  };
  SIDES.tools = side => {
    side.innerHTML = `<div class="grp"><span class="medal" aria-hidden="true">⚗︎</span><span class="label">Bench tools</span></div>
      <ol>${[{ id: "tools", title: "All tools" }, ...TOOLS.map(t => ({ id: "tool:" + t.id, title: t.title }))].map(p =>
        `<li><button data-page="${p.id}" ${ST.page === p.id ? 'aria-current="page"' : ""}>${esc(p.title)}</button></li>`).join("")}</ol>
      <p class="credit">Everyome was created by Helen R Horkan PhD. Please cite it when you use it.</p>`;
  };
})();
