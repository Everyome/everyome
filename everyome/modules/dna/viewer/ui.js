/* Views for the genome viewer: the sequences (order, rename, flip, leave out, join), a browser for one sequence at a
   time (GC, gaps, contigs, genes, regions, coverage and bases), and export. Drawn in SVG with the theme's colours;
   the engine (engine.py) sends only what one window needs, so large genomes stay quick. */
"use strict";
(() => {
  const E = window.Everyome, H = E.helpers;
  const { $, $$, esc, fmt, toast, guarded, guide, lede, legend, filesTable, followTask } = H;
  const COL = () => H.COL(), PALETTE = () => H.PALETTE();
  // Lengths read better in bases, kb and Mb.
  const bp = n => n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(2) + " Mb" : n >= 1e4 ? (n / 1e3).toFixed(1) + " kb" : fmt(Math.round(n)) + " bp";
  const pct = v => v == null ? "–" : (100 * v).toFixed(1) + "%";

  async function ready(el) {
    let o = await E.call("overview");
    if (o.indexing) {
      el.innerHTML = lede("Reading the genome once to index it. Large genomes take a minute or two; after that every view is quick.") + `<div class="card"><div id="prog"></div></div>`;
      await followTask($("#prog", el));
      o = await E.call("overview");
    }
    return o;
  }
  const warnings = o => o.warnings.map(w => `<div class="notice warn">${esc(w)}</div>`).join("");

  // ---------------------------------------------------------------- sequences
  function metrics(o, now) {
    const row = (k, a, b) => `<tr><td>${k}</td><td class="num">${a}</td><td class="num"><b>${b}</b></td></tr>`;
    return `<table><thead><tr><th></th><th class="num">Input</th><th class="num">Now</th></tr></thead><tbody>
      ${row("Sequences", fmt(o.input.sequences), fmt(now.sequences) + (now.hidden ? ` <span class="small muted">(${fmt(now.hidden)} left out)</span>` : ""))}
      ${row("Total length", bp(o.input.bases), bp(now.bases))}${row("N50", bp(o.input.n50), bp(now.n50))}${row("Largest", bp(o.input.largest), bp(now.largest))}</tbody></table>
      <p class="small muted" style="margin-top:8px">GC ${pct(o.input.gc)} · ${fmt(o.input.ns)} unknown bases (N) in the input.
      ${o.genes ? ` Genes: ${fmt(o.genes.genes)} (${esc(o.genes.format)}).` : ""} ${o.tracks.length ? `Tracks: ${o.tracks.map(t => esc(t.name)).join(", ")}.` : ""}</p>`;
  }

  // GC against coverage (or against length when there is no coverage): odd groups of contigs stand out.
  function blobPlot(points, hasCov) {
    const C = COL(), w = 560, h = 300, Lm = 56, B = 38, T = 10, R = 12;
    const pts = points.filter(p => p.gc != null && (!hasCov || p.coverage != null && p.coverage > 0));
    if (!pts.length) return `<p class="small muted">Nothing to plot yet.</p>`;
    const yv = p => hasCov ? Math.log10(p.coverage) : Math.log10(Math.max(p.length, 100));
    const ys = pts.map(yv), y0 = Math.min(...ys) - .1, y1 = Math.max(...ys) + .1;
    const gcs = pts.map(p => p.gc), g0 = Math.max(0, Math.min(...gcs) - .03), g1 = Math.min(1, Math.max(...gcs) + .03);
    const X = v => Lm + (v - g0) / (g1 - g0 || 1) * (w - Lm - R), Y = v => T + (1 - (v - y0) / (y1 - y0 || 1)) * (h - B - T);
    const big = Math.max(...pts.map(p => p.length));
    let s = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Each sequence by GC content and ${hasCov ? "coverage" : "length"}">`;
    for (let e = Math.ceil(y0); e <= y1; e++) s += `<line x1="${Lm}" x2="${w - R}" y1="${Y(e)}" y2="${Y(e)}" stroke="${C.rule}"/><text x="${Lm - 6}" y="${Y(e) + 4}" text-anchor="end" class="ax">${hasCov ? fmt(10 ** e) + "×" : bp(10 ** e)}</text>`;
    for (let g = Math.ceil(g0 * 20) / 20; g <= g1; g += .05) s += `<text x="${X(g)}" y="${h - B + 15}" text-anchor="middle" class="ax">${Math.round(g * 100)}%</text>`;
    // Intent: big sequences drawn first, so small ones stay visible on top.
    [...pts].sort((a, b) => b.length - a.length).forEach(p => {
      s += `<circle cx="${X(p.gc).toFixed(1)}" cy="${Y(yv(p)).toFixed(1)}" r="${(3 + 14 * Math.sqrt(p.length / big)).toFixed(1)}" fill="${p.hidden ? C.rule : C.golddk}" fill-opacity="${p.hidden ? .5 : .55}"
        stroke="${p.hidden ? C.muted : C.ink}" stroke-width=".6" data-name="${esc(p.name)}" style="cursor:pointer"><title>${esc(p.name)}: ${bp(p.length)}, GC ${pct(p.gc)}${hasCov ? `, coverage ${fmt(p.coverage)}×` : ""}${p.hidden ? " (left out)" : ""}</title></circle>`;
    });
    s += `<text x="${(w + Lm) / 2}" y="${h - 4}" text-anchor="middle" class="ax">GC content</text>
      <text x="14" y="${(h - B) / 2}" transform="rotate(-90 14 ${(h - B) / 2})" text-anchor="middle" class="ax">${hasCov ? "Read coverage (log)" : "Length (log)"}</text></svg>`;
    return s + legend([["kept", C.golddk], ["left out", C.rule]]) + `<p class="small muted">Circle size shows length. Click a circle to find it in the table.</p>`;
  }

  async function sequences(el) {
    const o = await ready(el);
    const hasCov = !!o.coverage_track;
    let shown = 300, sel = new Set(), q = "";
    el.innerHTML = lede(`<b>${esc(o.file)}</b>: ${fmt(o.input.sequences)} sequences, ${bp(o.input.bases)}. Put them in order, rename them, flip or leave some out, and join contigs into scaffolds. Nothing changes the input file; every edit can be undone, and Export writes the edited genome.`) +
      warnings(o) +
      `<div class="grid g2"><div class="card"><div class="label">The genome</div><div id="met"></div>${guide("sequences")}</div>
        <div class="card"><div class="label">${hasCov ? "GC and coverage" : "GC and length"}</div><div id="blob"></div>${guide("gc_coverage")}</div></div>
      <div class="card" style="margin-top:18px"><div class="label">Edit</div>
        <div class="row"><span class="small">Order:</span><button class="btn small" data-sort="length">Longest first</button><button class="btn small" data-sort="name">By name</button>
          <button class="btn small" data-sort="input">As in the file</button><span class="small muted">or drag rows by ⠿</span></div>
        <div class="row" style="margin-top:10px"><label class="small">Leave out sequences shorter than <input type="number" id="minlen" value="1000" min="0" step="100" style="width:110px"> bp</label>
          <button class="btn small" id="short">Leave them out</button><button class="btn small" id="showall">Put every one back</button></div>
        <p class="small" id="selinfo" style="margin:12px 0 6px">Tick sequences to join them into a scaffold (in the order you tick them).</p>
        <div class="row"><input type="text" id="jname" placeholder="scaffold name" style="width:160px" aria-label="Name for the joined scaffold">
          <label class="small">gap <input type="number" id="jgap" value="${o.gap}" min="0" style="width:90px"> N</label>
          <button class="btn small primary" id="join" disabled>Join</button><button class="btn small" id="unsel">Clear ticks</button></div>
        <div class="row" style="margin-top:10px"><button class="btn small" id="undo">Undo last edit</button><button class="btn small" id="reset">Undo every edit</button>
          <span class="small muted" id="edits"></span></div>${guide("edits")}</div>
      <div class="card" style="margin-top:18px"><div class="row" style="justify-content:space-between"><div class="label" id="count">Sequences</div>
        <input type="search" id="q" placeholder="Find a sequence…" style="width:220px" aria-label="Find a sequence"></div>
        <div style="overflow:auto;max-height:640px;margin-top:8px"><table id="tbl"></table></div><div id="more"></div></div>
      <div class="row" style="margin-top:18px"><button class="btn primary" data-go="step:browse">Browse the genome →</button></div>`;

    const order = [];              // ticked names, in the order they were ticked
    const tick = () => {
      $("#join", el).disabled = order.length < 2;
      $("#selinfo", el).innerHTML = order.length ? `Join in this order: <b>${order.map(esc).join(" → ")}</b>` : "Tick sequences to join them into a scaffold (in the order you tick them).";
    };
    const row = r => {
      const parts = r.parts.length > 1 ? `${r.parts.length} contigs: ${r.parts.slice(0, 4).map(p => esc(p.contig) + (p.rev ? " (flipped)" : "")).join(", ")}${r.parts.length > 4 ? "…" : ""}`
        : esc(r.parts[0].contig) + (r.parts[0].rev ? " (flipped)" : "");
      return `<tr draggable="true" data-name="${esc(r.name)}" data-index="${r.index}" style="${r.hidden ? "opacity:.45" : ""}">
        <td><input type="checkbox" data-tick ${order.includes(r.name) ? "checked" : ""} ${r.hidden ? "disabled" : ""} aria-label="Tick ${esc(r.name)}"></td>
        <td class="muted" style="cursor:grab" title="Drag to move">⠿</td><td class="num small muted">${r.index + 1}</td>
        <td><input type="text" data-rename value="${esc(r.name)}" style="width:170px;font-family:var(--mono,monospace)" aria-label="Name of ${esc(r.name)}"></td>
        <td class="num">${bp(r.length)}</td><td class="num">${pct(r.gc)}</td><td class="num">${fmt(r.ns)}</td>
        ${hasCov ? `<td class="num">${r.coverage == null ? "–" : fmt(r.coverage) + "×"}</td>` : ""}${r.genes != null ? `<td class="num">${fmt(r.genes)}</td>` : ""}
        <td class="small">${parts}</td>
        <td style="white-space:nowrap"><button class="btn small" data-act="view">View</button> <button class="btn small" data-act="flip" title="Reverse-complement">Flip</button>
          <button class="btn small" data-act="${r.hidden ? "show" : "hide"}">${r.hidden ? "Put back" : "Leave out"}</button>${r.parts.length > 1 ? ` <button class="btn small" data-act="split">Split</button>` : ""}</td></tr>`;
    };
    const draw = async () => {
      const d = await E.call("contigs", { q, offset: 0, n: shown });
      $("#met", el).innerHTML = metrics(o, d.summary);
      $("#blob", el).innerHTML = blobPlot(d.points, hasCov);
      $("#edits", el).textContent = d.summary.edits ? `${d.summary.edits} edit${d.summary.edits === 1 ? "" : "s"} so far` : "No edits yet";
      $("#count", el).textContent = q ? `${fmt(d.matches)} of ${fmt(d.total)} sequences match` : `${fmt(d.total)} sequences, in order`;
      $("#tbl", el).innerHTML = `<thead><tr><th></th><th></th><th class="num">#</th><th>Name</th><th class="num">Length</th><th class="num">GC</th><th class="num">N</th>
          ${hasCov ? `<th class="num" title="From the track ${esc(o.coverage_track)}">Coverage</th>` : ""}${o.genes ? `<th class="num">Genes</th>` : ""}<th>Made of</th><th></th></tr></thead><tbody>${d.rows.map(row).join("")}</tbody>`;
      $("#more", el).innerHTML = d.matches > d.rows.length ? `<button class="btn small" id="moreb" style="margin-top:10px">Show ${fmt(Math.min(500, d.matches - d.rows.length))} more</button>` : "";
      const mb = $("#moreb", el); if (mb) mb.onclick = () => { shown += 500; draw(); };
    };
    // Every edit goes through here: call, redraw, say what went wrong if it was refused.
    // A refused edit still redraws, so a rejected name goes back to what it was.
    const edit = (btn, method, args, done) => guarded(btn, async () => { try { await E.call(method, args); if (done) done(); } finally { await draw(); } });

    $$("[data-sort]", el).forEach(b => b.onclick = () => edit(b, "sort", { by: b.dataset.sort }));
    $("#short", el).onclick = e => edit(e.currentTarget, "hide_shorter", { min_length: +$("#minlen", el).value || 0 });
    $("#showall", el).onclick = async e => {
      const d = await E.call("contigs", { n: 1e9 }), names = d.rows.filter(r => r.hidden).map(r => r.name);
      if (!names.length) return toast("Nothing is left out.");
      edit(e.currentTarget, "hide", { names, hidden: false });
    };
    $("#join", el).onclick = e => {
      const name = $("#jname", el).value.trim() || order[0];
      edit(e.currentTarget, "join", { names: [...order], name, gap: +$("#jgap", el).value || 0 }, () => { order.length = 0; $("#jname", el).value = ""; tick(); toast(`Joined into ${name}.`, true); });
    };
    $("#unsel", el).onclick = () => { order.length = 0; $$("[data-tick]", el).forEach(c => c.checked = false); tick(); };
    $("#undo", el).onclick = e => edit(e.currentTarget, "undo", {});
    $("#reset", el).onclick = e => { if (confirm("Undo every edit and go back to the genome as it is in the file?")) edit(e.currentTarget, "reset", {}); };
    let t; $("#q", el).addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { q = $("#q", el).value.trim(); draw(); }, 250); });
    $("#blob", el).addEventListener("click", ev => { const c = ev.target.closest("[data-name]"); if (c) { $("#q", el).value = q = c.dataset.name; draw(); } });

    const tbl = $("#tbl", el);
    tbl.addEventListener("change", ev => {
      const tr = ev.target.closest("tr"), name = tr?.dataset.name;
      if (ev.target.matches("[data-tick]")) {
        if (ev.target.checked) order.push(name); else order.splice(order.indexOf(name), 1);
        tick();
      } else if (ev.target.matches("[data-rename]")) {
        const nv = ev.target.value.trim();
        if (nv && nv !== name) edit(null, "rename", { name, new: nv });
        else ev.target.value = name;
      }
    });
    tbl.addEventListener("keydown", ev => { if (ev.key === "Enter" && ev.target.matches("[data-rename]")) ev.target.blur(); });
    tbl.addEventListener("click", ev => {
      const b = ev.target.closest("[data-act]"); if (!b) return;
      const name = b.closest("tr").dataset.name, act = b.dataset.act;
      if (act === "view") view(name, 0, null);
      else if (act === "flip") edit(b, "reverse", { name });
      else if (act === "hide" || act === "show") edit(b, "hide", { names: [name], hidden: act === "hide" });
      else if (act === "split") edit(b, "split", { name });
    });
    // Drag a row onto another to move it there.
    let dragging = null;
    tbl.addEventListener("dragstart", ev => { const tr = ev.target.closest("tr[data-name]"); if (tr) { dragging = tr.dataset.name; ev.dataTransfer.effectAllowed = "move"; } });
    tbl.addEventListener("dragover", ev => { if (dragging && ev.target.closest("tr[data-name]")) ev.preventDefault(); });
    tbl.addEventListener("drop", ev => {
      const tr = ev.target.closest("tr[data-name]"); if (!dragging || !tr || tr.dataset.name === dragging) return;
      ev.preventDefault(); const name = dragging; dragging = null;
      edit(null, "move", { name, index: +tr.dataset.index });
    });
    tbl.addEventListener("dragend", () => { dragging = null; });
    draw();
  }

  // ---------------------------------------------------------------- browse (shared) and checks
  const B = E.genomeBrowser({ ready: async el => { const o = await ready(el); const d = await E.call("contigs", { n: 5000 });
    return { sequences: d.rows.filter(r => !r.hidden).map(r => ({ name: r.name, length: r.length })), warnings: o.warnings }; } });
  const view = (seq, start, end) => { B.goTo(seq, start, end); H.go("step:browse"); };

  async function checks(el) {
    const o = await ready(el);
    const sig = o.tracks.filter(t => t.kind === "signal");
    el.innerHTML = lede("Two checks that help put an assembly together: telomere repeats, which mark the ends of chromosomes, and stretches where read coverage collapses or jumps, which often mark a misassembly. Results stay right after you flip, join or rename.") +
      `<div class="card"><div class="label">Run the checks</div>
        <div class="row"><label class="small">Telomere repeat <select id="motif" style="width:auto">${Object.entries(o.telomeres).map(([m, who]) => `<option value="${m}">${m} (${esc(who)})</option>`).join("")}<option value="">another…</option></select></label>
          <input type="text" id="custom" placeholder="e.g. TTTAGGG" style="width:120px" hidden aria-label="Your telomere repeat">
          <label class="small">look within <input type="number" id="ew" value="5000" min="500" step="500" style="width:90px"> bp of each end</label></div>
        <div class="row" style="margin-top:10px"><label class="small">Coverage from <select id="sig" style="width:auto"><option value="">(skip coverage)</option>${sig.map(t => `<option value="${esc(t.id)}" ${t.id === o.coverage_id ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select></label>
          <label class="small">flag below <input type="number" id="low" value="0.2" min="0" max="1" step="0.05" style="width:70px">× or above <input type="number" id="high" value="3" min="1" step="0.5" style="width:70px">× the typical level, over at least <input type="number" id="run" value="2000" min="500" step="500" style="width:80px"> bp</label></div>
        <div class="row" style="margin-top:12px"><button class="btn primary" id="go">Run the checks</button></div><div id="prog"></div></div>
      <div id="out"></div>`;
    $("#motif", el).onchange = () => { $("#custom", el).hidden = $("#motif", el).value !== ""; };
    const showRes = async () => {
      const r = await E.call("checks");
      if (!r.done) { $("#out", el).innerHTML = ""; return; }
      const ends = e => e.g + e.c >= r.min_copies ? `<b>${fmt(e.g + e.c)}</b> <span class="muted">(${e.c >= e.g ? "C-rich" : "G-rich"})</span>` : `<span class="muted">${fmt(e.g + e.c)}</span>`;
      const both = r.rows.filter(x => /both ends/.test(x.verdict)).length, flag = r.rows.filter(x => /backwards|inside|coverage/.test(x.verdict)).length;
      $("#out", el).innerHTML = `<div class="card" style="margin-top:18px"><div class="label">Results for ${esc(r.motif)}</div>
          <p class="small">${fmt(both)} sequence${both === 1 ? "" : "s"} with telomeres at both ends; ${fmt(flag)} with something to look at.
          ${r.median != null ? ` Typical coverage: ${fmt(+r.median.toFixed(1))}.` : ""} Counts are copies of the repeat within ${fmt(r.end_window)} bp of each end (${r.min_copies} or more marks a telomere).</p>
          <div style="max-height:560px;overflow:auto"><table class="small"><thead><tr><th>Sequence</th><th class="num">Length</th><th class="num">Start</th><th class="num">End</th><th>What it suggests</th><th></th></tr></thead><tbody>
          ${[...r.rows].sort((a, b) => (!!b.verdict - !!a.verdict) || b.length - a.length).map(x => `<tr><td class="mono">${esc(x.name)}</td><td class="num">${bp(x.length)}</td><td class="num">${ends(x.left)}</td><td class="num">${ends(x.right)}</td>
            <td>${esc(x.verdict || "–")}${[...x.inside, ...x.drops.map(d => ({ ...d, what: `coverage ${d.kind === "low" ? "far below" : "far above"} typical (${d.mean})` }))].map(f =>
              ` <button class="chip" data-v="${esc(x.name)}" data-s="${f.start}" data-e="${f.end}">${esc(f.what.split(":")[0])} at ${bp(f.start)}</button>`).join("")}</td>
            <td><button class="btn small" data-v="${esc(x.name)}" data-s="0">View</button></td></tr>`).join("")}</tbody></table></div>
          ${guide("telomeres")}${guide("coverage_checks")}</div>`;
      $$("[data-v]", el).forEach(b => b.onclick = () => {
        const s0 = +b.dataset.s, e0 = b.dataset.e ? +b.dataset.e : null;
        view(b.dataset.v, e0 == null ? 0 : Math.max(0, s0 - 5000), e0 == null ? null : e0 + 5000);
      });
    };
    $("#go", el).onclick = e => guarded(e.currentTarget, async () => {
      const motif = $("#motif", el).value || $("#custom", el).value.trim();
      await E.call("run_checks", { motif, end_window: +$("#ew", el).value || 5000, signal: $("#sig", el).value, low: +$("#low", el).value, high: +$("#high", el).value, min_run: +$("#run", el).value });
      await followTask($("#prog", el)); await showRes();
    });
    showRes();
  }

  // ---------------------------------------------------------------- export
  async function exportView(el) {
    const o = await ready(el);
    const now = o.now, def = o.output_name;
    el.innerHTML = lede("Save the edited genome. The input file is not changed; everything is written to this run's <code>results/</code> folder and noted in the run record.") + warnings(o) +
      `<div class="card"><div class="label">What will be written</div>
        <p class="small">${fmt(now.sequences)} sequences, ${bp(now.bases)}, N50 ${bp(now.n50)}${now.hidden ? `; ${fmt(now.hidden)} left out` : ""}; ${now.edits ? `${now.edits} edit${now.edits === 1 ? "" : "s"}` : "no edits (an exact copy, reformatted)"}.</p>
        <ul class="small"><li><b>&lt;name&gt;.fa</b>: the edited genome</li><li><b>&lt;name&gt;.agp</b>: how each sequence is built from the input contigs (AGP 2.1)</li>
          <li><b>&lt;name&gt;_names.tsv</b>: each input name, its new name, orientation and place, and whether it was kept</li>
          ${o.tracks.filter(t => t.kind === "genes").map(t => `<li><b>${esc(t.name)}</b>: genes, moved onto the new sequences</li>`).join("")}
          ${o.tracks.filter(t => t.kind === "regions" && !/\.(bb|bigbed)$/i.test(t.file)).map(t => `<li><b>${esc(t.name)}</b>: regions, moved the same way</li>`).join("")}
          <li>bookmarks, as BED, if you made any</li></ul>
        ${o.tracks.some(t => t.kind === "signal" || t.kind === "variants" || /\.(bb|bigbed)$/i.test(t.file)) ? `<p class="small muted">Signal, variants and bigBed tracks are not moved: make them again on the edited genome (map the reads, call the variants).</p>` : ""}
        <label class="field" style="margin-top:10px"><span>Name for the files</span><input type="text" id="nm" value="${esc(def || "genome_edited")}" style="max-width:320px"></label>
        ${guide("export")}<div class="row" style="margin-top:12px"><button class="btn primary" id="go">Export</button></div><div id="files"></div></div>`;
    $("#go", el).onclick = e => guarded(e.currentTarget, async () => {
      const r = await E.call("export", { name: $("#nm", el).value.trim() });
      await filesTable($("#files", el));
      const l = r.lifted || {};
      toast(`Saved ${r.files.length} files.${Object.keys(l).length ? ` Moved: ${Object.entries(l).map(([k, x]) => `${k} (${fmt(x.kept)})`).join(", ")}.` : ""}`, true);
    });
    filesTable($("#files", el));
  }

  E.registerViews("dna.viewer", { contigs: sequences, browse: B.browse, checks, export: exportView });
})();
