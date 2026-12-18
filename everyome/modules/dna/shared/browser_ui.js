/* The genome browser any DNA module can show: one sequence at a time with GC, gaps, contigs and any number of tracks
   (genes, regions and peaks, signal, variants), bookmarks, sequence search, and the view saved as SVG or PNG.
   The engine side is everyome/modules/dna/viewer/browser.py. A module's ui.js calls Everyome.genomeBrowser({ready})
   and registers the returned browse view; `ready(el)` resolves to {sequences: [{name, length}], warnings} once the
   genome is indexed. */
"use strict";
(() => {
  const E = window.Everyome, H = E.helpers;
  const { $, $$, esc, fmt, toast, guarded, guide, lede, followTask } = H;
  const COL = () => H.COL(), PALETTE = () => H.PALETTE();
  const bp = n => n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(2) + " Mb" : n >= 1e4 ? (n / 1e3).toFixed(1) + " kb" : fmt(Math.round(n)) + " bp";
  const HEIGHTS = { signal: { s: 28, m: 50, l: 90 }, rows: { s: 3, m: 6, l: 12 } };
  const KIND = { signal: "signal", regions: "regions", genes: "genes", variants: "variants" };

  // Pack features into rows so none overlap (in screen pixels, with room for a label when it fits). Never drops a
  // feature: names go first when it's crowded, then crowded ones share the last row.
  function pack(items, X, maxRows) {
    const place = withLabels => {
      const ends = [];
      return [...items].sort((a, b) => a.start - b.start).map(f => {
        const x0 = X(f.start), x1 = Math.max(X(f.end), x0 + 2);
        let r = ends.findIndex(e => e < x0 - 4);
        if (r < 0) { r = ends.length < maxRows ? ends.length : -1; if (r >= 0) ends.push(0); }
        if (r >= 0) ends[r] = x1 + (withLabels && f.label ? Math.min(140, f.label.length * 6.5) : 0);
        return { ...f, row: r, labelled: withLabels && !!f.label };
      });
    };
    let out = place(true);
    if (out.some(f => f.row < 0)) out = place(false);
    return out.map(f => f.row < 0 ? { ...f, row: maxRows - 1 } : f);
  }
  // Long names lose their middle, so replicates (…control_rep1, …control_rep2) stay apart.
  const short = (t, n = 20) => t.length > n ? t.slice(0, 7) + "…" + t.slice(-(n - 8)) : t;
  const title = (x, y, text, col) => `<text x="${x}" y="${y}" class="ax" style="font-weight:600">${col ? `<tspan style="fill:${col}">● </tspan>` : ""}${esc(text)}</text>`;

  // ---------------------------------------------------------------- drawing one window
  function draw(v, meta, prefs, W) {
    const C = COL(), P = PALETTE(), Lm = 150, R = 8, X = x => Lm + (x - v.start) / (v.end - v.start) * (W - Lm - R), bw = (W - Lm - R) / v.bins;
    const groups = [...new Set(meta.map(t => t.group).filter(Boolean))];
    const colour = t => prefs.colours?.[t.id] || (t.kind === "genes" ? C.ox : t.kind === "variants" ? C.plum
      : t.group ? P[groups.indexOf(t.group) % P.length] : t.kind === "regions" ? C.golddk : P[meta.indexOf(t) % P.length]);
    const height = t => prefs.heights?.[t.id] || "m";
    let y = 4, s = "", back = "";
    const line = yy => `<line x1="0" x2="${W}" y1="${yy}" y2="${yy}" stroke="${C.rule}" stroke-opacity=".6"/>`;
    const clipStart = `<g clip-path="url(#gvclip)">`;
    // Whole sequence, with the window marked.
    const OX = x => Lm + x / v.length * (W - Lm - R);
    s += `<rect x="${Lm}" y="${y + 4}" width="${W - Lm - R}" height="8" fill="${C.parch}" data-jump="1" style="cursor:pointer"><title>Click to jump along ${esc(v.seq)}</title></rect>`;
    if (v.parts.length > 1) v.parts.forEach((p, i) => s += `<rect x="${OX(p.start)}" y="${y + 4}" width="${Math.max(1, OX(p.end) - OX(p.start))}" height="8" fill="${i % 2 ? C.goldlt : C.gold}" pointer-events="none"/>`);
    s += `<rect x="${OX(v.start)}" y="${y + 1}" width="${Math.max(2, OX(v.end) - OX(v.start))}" height="14" fill="none" stroke="${C.ox}" stroke-width="2" pointer-events="none"/>`;
    s += `<text x="4" y="${y + 13}" class="ax">${esc(v.seq)}</text>`;
    y += 22;
    // Ruler: exact positions when zoomed in.
    const span = v.end - v.start, step = 10 ** Math.floor(Math.log10(span / 5)), tick = span / step > 10 ? step * 2 : step;
    let ruler = "";
    for (let t = Math.ceil(v.start / tick) * tick; t <= v.end; t += tick) ruler += `<line x1="${X(t)}" x2="${X(t)}" y1="${y + 14}" y2="${y + 20}" stroke="${C.muted}"/><text x="${X(t)}" y="${y + 11}" text-anchor="middle" class="ax">${span < 20000 ? fmt(t) : bp(t)}</text>`;
    s += clipStart + ruler + "</g>"; y += 24; s += line(y); y += 4;
    const top = y;
    // Bookmarks: a labelled strip; their bands are drawn behind every track at the end.
    if (v.bookmarks.length) {
      let body = "";
      v.bookmarks.forEach(b => {
        const a = X(b.start), e = Math.max(X(b.end), a + 2);
        back += `<rect x="${a}" y="${top}" width="${e - a}" height="__H__" fill="${C.gold}" fill-opacity=".14" pointer-events="none"/>`;
        body += `<g data-bm="${esc(b.id)}" style="cursor:pointer"><rect x="${a}" y="${y + 2}" width="${e - a}" height="12" fill="${C.gold}"/><title>${esc(b.name)}${b.note ? " · " + esc(b.note) : ""}</title>
          ${e - a > 40 ? `<text x="${a + 3}" y="${y + 12}" class="ax" style="fill:${C.ink}">${esc(b.name)}</text>` : ""}</g>`;
      });
      s += title(4, y + 12, "Bookmarks") + clipStart + body + "</g>"; y += 18; s += line(y); y += 4;
    }
    // Contigs that make up this stretch, with their direction; Ns (unknown bases) as dark blocks.
    let ct = "";
    v.parts.forEach((p, i) => {
      const a = X(Math.max(p.start, v.start)), b = X(Math.min(p.end, v.end));
      ct += `<rect x="${a}" y="${y + 3}" width="${Math.max(1, b - a)}" height="12" fill="${i % 2 ? C.goldlt : C.gold}"><title>${esc(p.contig)}${p.rev ? " (flipped)" : ""}: ${bp(p.end - p.start)}</title></rect>`;
      if (b - a > 60) ct += `<text x="${(a + b) / 2}" y="${y + 13}" text-anchor="middle" class="ax" style="fill:${C.ink}" pointer-events="none">${p.rev ? "◀︎ " : ""}${esc(p.contig)}${p.rev ? "" : " ▶︎"}</text>`;
    });
    v.ns.forEach((n, i) => { if (n > .5) ct += `<rect x="${Lm + i * bw}" y="${y + 1}" width="${Math.max(1, bw)}" height="16" fill="${C.ink}"><title>Unknown bases (N)</title></rect>`; });
    s += title(4, y + 12, "Contigs") + clipStart + ct + "</g>"; y += 20; s += line(y); y += 4;
    // GC content per bin, around the window's mean.
    if (prefs.gc !== false) {
      const gcs = v.gc.filter(g => g != null), mean = gcs.reduce((a, b) => a + b, 0) / (gcs.length || 1);
      const lo = Math.min(...gcs, mean - .05), hi = Math.max(...gcs, mean + .05), GH = 36, GY = g => y + 4 + (1 - (g - lo) / (hi - lo || 1)) * GH;
      let gpath = "", open = false;
      v.gc.forEach((g, i) => { if (g == null) { open = false; return; } gpath += `${open ? "L" : "M"}${(Lm + (i + .5) * bw).toFixed(1)} ${GY(g).toFixed(1)}`; open = true; });
      s += title(4, y + 12, `GC ${Math.round(lo * 100)}–${Math.round(hi * 100)}%`) + clipStart +
        `<line x1="${Lm}" x2="${W - R}" y1="${GY(mean)}" y2="${GY(mean)}" stroke="${C.muted}" stroke-dasharray="3 3"/><path d="${gpath}" fill="none" stroke="${C.golddk}" stroke-width="1.4"/></g>`;
      y += GH + 8; s += line(y); y += 4;
    }
    // Signal scale: the same for every signal track, the same within a group, each its own, or a fixed top.
    const sig = v.tracks.filter(t => t.kind === "signal");
    const peak = t => Math.max(1e-9, ...(t.values || []).filter(x => x != null));
    // A track set to "own scale" (read coverage, by default) never shares, so it doesn't flatten the others.
    const own = new Set(prefs.own || []), shared = sig.filter(x => !own.has(x.id));
    const scaleOf = t => {
      const m = meta.find(x => x.id === t.id), mode = prefs.scale || "shared";
      if (own.has(t.id) || mode === "each") return peak(t);
      if (mode === "fixed" && +prefs.fixed > 0) return +prefs.fixed;
      if (mode === "group") return m.group ? Math.max(...shared.filter(x => meta.find(y => y.id === x.id).group === m.group).map(peak)) : peak(t);
      return Math.max(...shared.map(peak));
    };
    const order = prefs.order?.length ? [...v.tracks].sort((a, b) => (prefs.order.indexOf(a.id) + 1 || 999) - (prefs.order.indexOf(b.id) + 1 || 999)) : v.tracks;
    order.forEach(t => {
      const m = meta.find(x => x.id === t.id); if (!m) return;
      const col = colour(m), h = height(m);
      let body = "", th = 0;
      if (t.kind === "signal") {
        const top = scaleOf(t), CH = HEIGHTS.signal[h], CY = c => y + 4 + (1 - Math.min(1, c / top)) * CH;
        (t.values || []).forEach((c, i) => { if (c != null && c > 0) body += `<rect x="${Lm + i * bw}" y="${CY(c)}" width="${Math.max(1, bw)}" height="${y + 4 + CH - CY(c)}" fill="${col}" fill-opacity=".85"/>`; });
        body += `<text x="${Lm + 2}" y="${y + 11}" class="ax">${fmt(+top.toPrecision(3))}</text>`;
        th = CH + 4;
      } else if (t.density || t.cover) {
        const vals = t.density || t.cover, topv = Math.max(...vals, 1e-9);
        body += vals.map((d, i) => d ? `<rect x="${Lm + i * bw}" y="${y + 4 + 22 * (1 - d / topv)}" width="${Math.max(1, bw)}" height="${22 * d / topv}" fill="${col}" fill-opacity=".75"/>` : "").join("")
          + `<text x="${W - R}" y="${y + 12}" text-anchor="end" class="ax">${t.density ? `${fmt(t.count)} here; zoom in to see each one` : "share covered; zoom in to see each one"}</text>`;
        th = 28;
      } else if (t.kind === "genes") {
        const gs = pack((t.items || []).map((g, i) => ({ ...g, i, label: g.name || g.id })), X, HEIGHTS.rows[h]), RH = 22;
        gs.forEach(g => {
          const gy = y + 4 + g.row * RH, a = Math.max(Lm - 2, X(g.start)), b = Math.min(W - R + 2, Math.max(X(g.end), X(g.start) + 1)), mid = gy + 7;
          body += `<g data-f="${esc(t.id)}:${g.i}" style="cursor:pointer"><title>${esc(g.name || g.id)}${g.product ? " · " + esc(g.product) : ""} (${g.strand}) ${bp(g.end - g.start)}</title>
            <line x1="${a}" x2="${b}" y1="${mid}" y2="${mid}" stroke="${col}"/>`;
          (g.exons || [[g.start, g.end]]).forEach(([s0, e0]) => body += `<rect x="${X(s0)}" y="${mid - 3}" width="${Math.max(1, X(e0) - X(s0))}" height="6" fill="${col}" fill-opacity=".55"/>`);
          (g.cds || []).forEach(([s0, e0]) => body += `<rect x="${X(s0)}" y="${mid - 5}" width="${Math.max(1, X(e0) - X(s0))}" height="10" fill="${col}"/>`);
          if (b - a > 14) body += `<path d="${g.strand === "-" ? `M${a + 8} ${mid - 4}L${a + 3} ${mid}L${a + 8} ${mid + 4}` : `M${b - 8} ${mid - 4}L${b - 3} ${mid}L${b - 8} ${mid + 4}`}" fill="none" stroke="${C.ink}" stroke-width="1.2"/>`;
          if (g.labelled && b < W - 40) body += `<text x="${b + 4}" y="${mid + 4}" class="ax" style="fill:${C.ink}">${esc(g.label)}</text>`;
          body += `</g>`;
        });
        const rows = Math.max(1, ...gs.map(g => g.row + 1));
        if (!t.count) body += `<text x="${Lm}" y="${y + 14}" class="ax">none here</text>`;
        th = rows * RH;
      } else if (t.kind === "regions") {
        // Peaks are shaded by their signal (or score), with a tick at the summit.
        const items = (t.items || []).map((r, i) => ({ ...r, i, label: r.name })), strength = r => r.signal ?? (+r.score || 0);
        const topv = Math.max(1e-9, ...items.map(strength)), rs = pack(items, X, HEIGHTS.rows[h]);
        rs.forEach(r => {
          const a = Math.max(Lm - 2, X(r.start)), b = Math.min(W - R + 2, Math.max(X(r.end), X(r.start) + 1)), ry = y + 4 + r.row * 14;
          const op = strength(r) ? .35 + .65 * strength(r) / topv : .85;
          body += `<g data-f="${esc(t.id)}:${r.i}" style="cursor:pointer"><rect x="${a}" y="${ry}" width="${b - a}" height="10" fill="${col}" fill-opacity="${op.toFixed(2)}"/>
            ${r.summit != null ? `<line x1="${X(r.summit)}" x2="${X(r.summit)}" y1="${ry - 1}" y2="${ry + 11}" stroke="${C.ink}" stroke-width="1.5"/>` : ""}
            <title>${esc(r.name || "region")} ${bp(r.end - r.start)}${r.signal != null ? ` · signal ${r.signal}` : r.score ? ` · score ${esc(r.score)}` : ""}${r.q != null ? ` · −log10 q ${r.q}` : ""}</title></g>`;
        });
        const rows = Math.max(1, ...rs.map(r => r.row + 1));
        if (!t.count) body += `<text x="${Lm}" y="${y + 12}" class="ax">none here</text>`;
        th = rows * 14 + 2;
      } else if (t.kind === "variants") {
        // Each variant as a tick (SNVs and indels in different colours); zoomed in, each sample's genotype below.
        const items = t.items || [], samples = m.samples || [], withGt = items.some(x => x.gts);
        body += items.map((x, i) => `<rect data-f="${esc(t.id)}:${i}" x="${X(x.start) - .5}" y="${y + 3}" width="${Math.max(2, X(x.end) - X(x.start))}" height="12" fill="${x.kind === "SNV" ? col : C.golddk}" style="cursor:pointer"><title>${esc(x.ref)} → ${esc(x.alt)} (${x.kind}) · QUAL ${esc(x.qual)} · ${esc(x.filter)}</title></rect>`).join("");
        th = 18;
        if (withGt && samples.length) {
          const gc = { "0": C.parch, "1": C.gold, "2": C.ox };
          samples.forEach((smp, k) => {
            const sy = y + 20 + k * 9;
            body += `<text x="${Lm - 4}" y="${sy + 7}" text-anchor="end" class="ax" style="font-size:8px">${esc(smp)}</text>`;
            items.forEach(x => { const g = x.gts?.[k]; if (g && g !== ".") body += `<rect x="${X(x.start) - 1}" y="${sy}" width="${Math.max(3, X(x.end) - X(x.start))}" height="7" fill="${gc[g]}"><title>${esc(smp)}: ${g === "0" ? "same as reference" : g === "1" ? "one copy" : "two copies"}</title></rect>`; });
          });
          th += samples.length * 9 + 4;
        }
        if (!t.count) body += `<text x="${Lm}" y="${y + 14}" class="ax">none here</text>`;
      }
      s += title(4, y + 12, short(m.name), m.group || t.kind === "signal" ? col : null).replace("<text", `<text data-track="${esc(t.id)}"`) +
        `<title>${esc(m.name)}${m.group ? ` (${esc(m.group)})` : ""}: ${esc(m.file)}</title>` + clipStart + body + "</g>";
      y += Math.max(th, 18) + 4; s += line(y); y += 4;
    });
    // Sequence matches and check results, when there are any here.
    if (v.matches?.length) {
      const body = v.matches.map(h => `<g data-match="1"><rect x="${X(h.start)}" y="${y + 3}" width="${Math.max(2, X(h.end) - X(h.start))}" height="10" fill="${C.wine}"/><title>${esc(h.text)} (${h.strand}) · ${h.mismatches} mismatch${h.mismatches === 1 ? "" : "es"}</title></g>`).join("");
      s += title(4, y + 12, "Matches") + clipStart + body + "</g>"; y += 18; s += line(y); y += 4;
    }
    if (v.checks?.length) {
      const body = v.checks.map(c => `<g><rect x="${X(c.start)}" y="${y + 3}" width="${Math.max(2, X(c.end) - X(c.start))}" height="10" fill="${c.kind === "telomere" ? C.plum : C.wine}" fill-opacity=".8"/><title>${esc(c.what)}</title></g>`).join("");
      s += title(4, y + 12, "Checks") + clipStart + body + "</g>"; y += 18; s += line(y); y += 4;
    }
    // Bases: letters when there's room, coloured blocks when there isn't.
    if (v.bases) {
      const per = (W - Lm - R) / v.bases.length, base = { A: P[0], C: P[1 % P.length], G: P[2 % P.length], T: P[3 % P.length] };
      let body = "";
      for (let i = 0; i < v.bases.length; i++) {
        const b = v.bases[i], x = Lm + i * per;
        if (per >= 8) body += `<text x="${x + per / 2}" y="${y + 14}" text-anchor="middle" style="font:600 ${Math.min(13, per)}px monospace;fill:${base[b] || C.muted}">${b}</text>`;
        else body += `<rect x="${x}" y="${y + 4}" width="${Math.max(.5, per)}" height="12" fill="${base[b] || C.ink}"/>`;
      }
      s += title(4, y + 14, "Bases") + body; y += 22;
    } else {
      s += `<text x="${Lm}" y="${y + 12}" class="ax">Zoom in to ${bp(2500)} or less to see the bases.</text>`; y += 18;
    }
    back = back.replaceAll("__H__", String(y - top));
    const clip = `<defs><clipPath id="gvclip"><rect x="${Lm}" y="0" width="${W - Lm - R}" height="${y}"/></clipPath></defs>`;
    return { svg: `<svg class="chart" id="gv" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${y}" width="${W}" height="${y}" style="max-width:none;user-select:none;cursor:grab" role="img"
      aria-label="Genome browser: ${esc(v.seq)} from ${v.start} to ${v.end}">${clip}<g clip-path="url(#gvclip)">${back}</g>${s}</svg>`, X, Lm, R };
  }

  // ---------------------------------------------------------------- the view as a figure
  // Intent: the saved file looks like the screen; styles that come from the page's CSS are written into the SVG.
  function figure(svgEl, caption) {
    const clone = svgEl.cloneNode(true), C = COL();
    const src = [svgEl, ...svgEl.querySelectorAll("*")], dst = [clone, ...clone.querySelectorAll("*")];
    src.forEach((n, i) => {
      if (n.tagName === "text" || n.tagName === "tspan") {
        const cs = getComputedStyle(n);
        dst[i].setAttribute("style", `${dst[i].getAttribute("style") || ""};font-family:${cs.fontFamily}, Helvetica, Arial, sans-serif;font-size:${cs.fontSize};font-weight:${cs.fontWeight};fill:${cs.fill}`);
      }
    });
    clone.removeAttribute("style");
    const [, , w, h] = clone.getAttribute("viewBox").split(" ").map(Number), extra = 22;
    clone.setAttribute("viewBox", `0 0 ${w} ${h + extra}`); clone.setAttribute("width", w); clone.setAttribute("height", h + extra);
    const bg = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    Object.entries({ x: 0, y: 0, width: w, height: h + extra, fill: C.card || "#ffffff" }).forEach(([k, val]) => bg.setAttribute(k, val));
    clone.insertBefore(bg, clone.firstChild);
    const cap = document.createElementNS("http://www.w3.org/2000/svg", "text");
    Object.entries({ x: 8, y: h + 15, style: `font:12px sans-serif;fill:${C.muted}` }).forEach(([k, val]) => cap.setAttribute(k, val));
    cap.textContent = caption;
    clone.appendChild(cap);
    return { text: new XMLSerializer().serializeToString(clone), w, h: h + extra };
  }
  function download(blob, name) {
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  async function saveFigure(svgEl, name, caption, format) {
    const f = figure(svgEl, caption);
    if (format === "svg") return download(new Blob([f.text], { type: "image/svg+xml" }), name + ".svg");
    const img = new Image(), scale = 3;
    await new Promise((ok, bad) => { img.onload = ok; img.onerror = () => bad(new Error("Couldn't draw the figure.")); img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(f.text); });
    const cv = document.createElement("canvas"); cv.width = f.w * scale; cv.height = f.h * scale;
    const ctx = cv.getContext("2d"); ctx.scale(scale, scale); ctx.drawImage(img, 0, 0);
    await new Promise(ok => cv.toBlob(b => { download(b, name + ".png"); ok(); }, "image/png"));
  }

  // ---------------------------------------------------------------- the browse view
  E.genomeBrowser = (opts = {}) => {
    const AT = { seq: null, start: 0, end: null };
    const goTo = (seq, start = 0, end = null) => Object.assign(AT, { seq, start, end });

    async function browse(el) {
      const o = await opts.ready(el);
      const seqs = o.sequences || [];
      if (!seqs.length) { el.innerHTML = `<div class="notice warn">There are no sequences to show.</div>`; return; }
      const tr = await E.call("tracks");
      const meta = tr.tracks, prefs = { order: meta.map(t => t.id), hidden: [], own: [], colours: {}, heights: {}, scale: "shared", gc: true, ...tr.prefs };
      for (const t of meta) if (!prefs.order.includes(t.id)) prefs.order.push(t.id);
      if (!AT.seq || !seqs.some(r => r.name === AT.seq)) goTo(seqs.reduce((a, b) => b.length > a.length ? b : a).name);   // the longest first
      el.innerHTML = lede(opts.lede || "One sequence at a time, from end to end down to single bases. Drag to move along, double-click to zoom in, or type a place such as <code>chr2:120000-180000</code> or a gene name.") +
        [...(o.warnings || []), ...(tr.warnings || [])].filter((w, i, a) => a.indexOf(w) === i).map(w => `<div class="notice warn">${esc(w)}</div>`).join("") +
        `<div class="card"><div class="row"><label class="small">Sequence <select id="seq" style="width:auto;max-width:260px">${seqs.slice(0, 5000).map(r => `<option value="${esc(r.name)}" ${r.name === AT.seq ? "selected" : ""}>${esc(r.name)} (${bp(r.length)})</option>`).join("")}</select></label>
            <input type="text" id="loc" placeholder="chr1:1000-5000, a gene or a bookmark" style="width:250px" aria-label="Go to a place, gene or bookmark"><button class="btn small" id="go">Go</button>
            <button class="btn small" data-z="0.5" title="Zoom in">＋</button><button class="btn small" data-z="2" title="Zoom out">−</button>
            <button class="btn small" data-p="-0.5" title="Move left">◀︎</button><button class="btn small" data-p="0.5" title="Move right">▶︎</button><button class="btn small" id="whole">Whole sequence</button></div>
          <div class="row" style="margin-top:8px"><span class="small muted" id="where"></span><span style="flex:1"></span>
            <button class="btn small" id="mark">Bookmark this view</button><button class="btn small" data-fig="svg">Save as SVG</button><button class="btn small" data-fig="png">Save as PNG</button></div>
          <div id="hits"></div><div id="view" style="margin-top:10px;overflow:hidden"></div>${guide("tracks")}</div>
        <div class="card" style="margin-top:18px" id="info" hidden></div>
        <details class="card" style="margin-top:18px" ${meta.length ? "" : "hidden"}><summary class="label" style="cursor:pointer">Tracks: show, order, colour and scale</summary><div id="tlist" style="margin-top:12px"></div></details>
        <div class="grid g2" style="margin-top:18px"><div class="card"><div class="label">Bookmarks</div><div id="bms"></div>${guide("bookmarks")}</div>
          <div class="card"><div class="label">Find a sequence</div>
            <div class="row"><input type="text" id="pat" placeholder="a motif or primer, e.g. TGACTCA" style="flex:1;min-width:180px" aria-label="Sequence to find">
              <label class="small">mismatches <select id="mm" style="width:auto">${[0, 1, 2, 3].map(k => `<option>${k}</option>`).join("")}</select></label></div>
            <div class="row" style="margin-top:8px"><label class="small"><input type="radio" name="scope" value="here" checked> this sequence</label><label class="small"><input type="radio" name="scope" value="all"> every sequence</label>
              <button class="btn small primary" id="find">Find</button></div><div id="mprog"></div><div id="mres"></div>${guide("search")}</div></div>`;
      let v = null, busy = 0, saveT;
      const savePrefs = () => { clearTimeout(saveT); saveT = setTimeout(() => E.call("track_prefs", { prefs }).catch(() => {}), 400); };

      // The track list: shown, order, colour, height; and the signal scale.
      const trackList = () => {
        const C = COL(), P = PALETTE(), groups = [...new Set(meta.map(t => t.group).filter(Boolean))];
        const def = t => t.kind === "genes" ? C.ox : t.kind === "variants" ? C.plum : t.group ? P[groups.indexOf(t.group) % P.length] : t.kind === "regions" ? C.golddk : P[meta.indexOf(t) % P.length];
        const toHex = c => /^#[0-9a-f]{6}$/i.test(c) ? c : "#" + H.hexRgb(c).map(x => x.toString(16).padStart(2, "0")).join("");
        const ordered = [...meta].sort((a, b) => prefs.order.indexOf(a.id) - prefs.order.indexOf(b.id));
        $("#tlist", el).innerHTML = `<div class="row small" style="margin-bottom:10px"><span>Signal scale:</span>
            ${[["shared", "the same for every track"], ["group", "the same within a group"], ["each", "each its own"], ["fixed", "fixed top"]].map(([k, l]) => `<label><input type="radio" name="scale" value="${k}" ${prefs.scale === k ? "checked" : ""}> ${l}</label>`).join("")}
            <input type="number" id="fixed" min="0" step="any" value="${esc(prefs.fixed ?? "")}" style="width:90px" aria-label="Fixed top of the signal scale">
            <label><input type="checkbox" id="gcshow" ${prefs.gc !== false ? "checked" : ""}> GC</label></div>
          <table class="small"><thead><tr><th>Show</th><th>Track</th><th>Group</th><th>Kind</th><th>Colour</th><th>Height</th><th>Own scale</th><th></th></tr></thead><tbody>
          ${ordered.map((t, i) => `<tr data-t="${esc(t.id)}"><td><input type="checkbox" data-show ${prefs.hidden.includes(t.id) ? "" : "checked"} aria-label="Show ${esc(t.name)}"></td>
            <td title="${esc(t.file)}">${esc(t.name)}${t.count != null ? ` <span class="muted">(${fmt(t.count)})</span>` : ""}</td><td>${esc(t.group || "–")}</td><td>${esc(KIND[t.kind] || t.kind)}${t.peaks ? " (peaks)" : ""}</td>
            <td><input type="color" data-col value="${toHex(prefs.colours[t.id] || def(t))}" aria-label="Colour of ${esc(t.name)}"></td>
            <td><select data-h style="width:auto">${[["s", "small"], ["m", "medium"], ["l", "large"]].map(([k, l]) => `<option value="${k}" ${(prefs.heights[t.id] || "m") === k ? "selected" : ""}>${l}</option>`).join("")}</select></td>
            <td>${t.kind === "signal" ? `<input type="checkbox" data-own ${prefs.own.includes(t.id) ? "checked" : ""} aria-label="${esc(t.name)} on its own scale">` : ""}</td>
            <td style="white-space:nowrap"><button class="btn small" data-up ${i ? "" : "disabled"} aria-label="Move up">↑</button> <button class="btn small" data-down ${i < ordered.length - 1 ? "" : "disabled"} aria-label="Move down">↓</button></td></tr>`).join("")}</tbody></table>`;
      };
      const tl = $("#tlist", el);
      tl.addEventListener("change", e => {
        const id = e.target.closest("tr")?.dataset.t;
        if (e.target.name === "scale") prefs.scale = e.target.value;
        else if (e.target.id === "fixed") { prefs.fixed = +e.target.value || null; prefs.scale = "fixed"; trackList(); }
        else if (e.target.id === "gcshow") prefs.gc = e.target.checked;
        else if (e.target.matches("[data-own]")) prefs.own = e.target.checked ? [...prefs.own, id] : prefs.own.filter(x => x !== id);
        else if (e.target.matches("[data-show]")) prefs.hidden = e.target.checked ? prefs.hidden.filter(x => x !== id) : [...prefs.hidden, id];
        else if (e.target.matches("[data-col]")) prefs.colours[id] = e.target.value;
        else if (e.target.matches("[data-h]")) prefs.heights[id] = e.target.value;
        savePrefs(); show();
      });
      tl.addEventListener("click", e => {
        const b = e.target.closest("[data-up],[data-down]"); if (!b) return;
        const id = b.closest("tr").dataset.t, i = prefs.order.indexOf(id), j = i + (b.matches("[data-up]") ? -1 : 1);
        [prefs.order[i], prefs.order[j]] = [prefs.order[j], prefs.order[i]];
        trackList(); savePrefs(); render();
      });

      const render = () => {
        if (!v) return;
        const box = $("#view", el), W = v.W;
        const r = draw(v, meta, prefs, W);
        box.innerHTML = r.svg; v.X = r.X; v.Lm = r.Lm; v.R = r.R;
      };
      const show = async () => {
        const box = $("#view", el), W = Math.max(640, Math.floor(box.clientWidth || 900));
        const my = ++busy;
        const d = await E.call("view", { seq: AT.seq, start: Math.round(AT.start), end: AT.end == null ? null : Math.round(AT.end), width: W });
        if (my !== busy) return;                    // a newer view was asked for while this one loaded
        v = d; v.W = W; AT.start = d.start; AT.end = d.end;
        render();
        $("#where", el).textContent = `${AT.seq}:${fmt(d.start + 1)}–${fmt(d.end)} (${bp(d.end - d.start)})`;
      };
      const go = (seq, start, end) => { goTo(seq, start, end); $("#seq", el).value = seq; $("#hits", el).innerHTML = ""; return show(); };
      const zoom = (f, centre) => {
        const c = centre ?? (AT.start + AT.end) / 2, half = Math.max(10, (AT.end - AT.start) * f / 2);
        AT.start = Math.max(0, c - half); AT.end = Math.min(v.length, c + half); show();
      };
      $("#seq", el).onchange = () => go($("#seq", el).value, 0, null);
      $("#whole", el).onclick = () => go(AT.seq, 0, null);
      $$("[data-z]", el).forEach(b => b.onclick = () => zoom(+b.dataset.z));
      $$("[data-p]", el).forEach(b => b.onclick = () => { const w = AT.end - AT.start; AT.start = Math.max(0, Math.min(v.length - w, AT.start + w * +b.dataset.p)); AT.end = AT.start + w; show(); });
      const pad = h => Math.max(200, (h.end - h.start) * .15);
      const findIt = async () => {
        const text = $("#loc", el).value.trim(); if (!text) return;
        const m = text.replace(/,/g, "").match(/^(\S+?):(\d+)(?:-(\d+))?$/);
        if (m && seqs.some(r => r.name === m[1])) { $("#loc", el).value = ""; return go(m[1], Math.max(0, +m[2] - 1), m[3] ? +m[3] : +m[2] + 1000); }
        const hits = (await E.call("find", { q: text })).filter(h => !h.hidden);
        if (!hits.length) return toast(`Nothing called ${text} in the sequences, tracks or bookmarks.`);
        $("#loc", el).value = "";
        if (hits.length === 1) return go(hits[0].seq, Math.max(0, hits[0].start - pad(hits[0])), hits[0].end + pad(hits[0]));
        $("#hits", el).innerHTML = `<div class="row small" style="margin-top:8px">${hits.slice(0, 24).map((h, i) => `<button class="chip" data-hit="${i}">${esc(h.label)} <span class="muted">${esc(h.kind)}</span></button>`).join("")}</div>`;
        $$("[data-hit]", el).forEach(b => b.onclick = () => { const h = hits[+b.dataset.hit]; go(h.seq, Math.max(0, h.start - pad(h)), h.end + pad(h)); });
      };
      $("#go", el).onclick = findIt;
      $("#loc", el).addEventListener("keydown", e => { if (e.key === "Enter") findIt(); });
      $$("[data-fig]", el).forEach(b => b.onclick = e => guarded(e.currentTarget, () =>
        saveFigure($("#gv", el), `${AT.seq}_${Math.round(AT.start) + 1}-${Math.round(AT.end)}`, `${AT.seq}:${fmt(Math.round(AT.start) + 1)}–${fmt(Math.round(AT.end))} · Everyome`, b.dataset.fig)));

      // Bookmarks: list, go to, edit the note, remove, download as BED.
      const bookmarks = async list => {
        list = list || await E.call("bookmarks");
        $("#bms", el).innerHTML = list.length ? `<table class="small"><tbody>${list.map(b => `<tr data-b="${esc(b.id)}" style="${b.hidden ? "opacity:.5" : ""}">
            <td><input type="text" data-bname value="${esc(b.name)}" style="width:140px" aria-label="Bookmark name"></td>
            <td class="mono">${esc(b.seq)}:${fmt(b.start + 1)}–${fmt(b.end)}</td>
            <td><input type="text" data-bnote value="${esc(b.note)}" placeholder="note" style="width:160px" aria-label="Bookmark note"></td>
            <td style="white-space:nowrap"><button class="btn small" data-bgo ${b.hidden ? "disabled" : ""}>Go</button> <button class="btn small" data-bdel aria-label="Remove bookmark">✕</button></td></tr>`).join("")}</tbody></table>
            <div class="row" style="margin-top:10px"><button class="btn small" id="bbed">Download as BED</button></div>`
          : `<p class="small muted">None yet. Use <b>Bookmark this view</b> to mark the stretch you're looking at.</p>`;
        const bb = $("#bbed", el);
        if (bb) bb.onclick = e => guarded(e.currentTarget, async () => { const r = await E.call("bookmarks_bed"); location.href = E.downloadUrl(r.file); });
        $$("[data-bgo]", el).forEach(b => b.onclick = () => { const x = list.find(y => y.id === b.closest("tr").dataset.b); go(x.seq, Math.max(0, x.start - pad(x)), x.end + pad(x)); });
        $$("[data-bdel]", el).forEach(b => b.onclick = e => guarded(e.currentTarget, async () => { await bookmarks(await E.call("bookmark_delete", { id: b.closest("tr").dataset.b })); show(); }));
        $$("[data-bname],[data-bnote]", el).forEach(i => i.onchange = () => guarded(null, async () => {
          const tr = i.closest("tr");
          await E.call("bookmark_edit", { id: tr.dataset.b, name: $("[data-bname]", tr).value, note: $("[data-bnote]", tr).value }); show();
        }));
      };
      $("#mark", el).onclick = e => guarded(e.currentTarget, async () => {
        const name = prompt("Name this bookmark (optional):", "") ?? null;
        if (name === null) return;
        const r = await E.call("bookmark", { seq: AT.seq, start: Math.round(AT.start), end: Math.round(AT.end), name });
        await bookmarks(r.bookmarks); show(); toast("Bookmarked.", true);
      });

      // Find a sequence: runs in the background; the matches become a track and a table.
      const matches = async () => {
        const m = await E.call("matches");
        if (!m.pattern) { $("#mres", el).innerHTML = ""; return; }
        $("#mres", el).innerHTML = `<p class="small" style="margin-top:10px">${fmt(m.hits.length)}${m.truncated ? "+" : ""} match${m.hits.length === 1 ? "" : "es"} for <code>${esc(m.pattern)}</code>${m.mismatches ? ` with up to ${m.mismatches} mismatch${m.mismatches > 1 ? "es" : ""}` : ""}${m.truncated ? " (the first 2,000)" : ""}.</p>` +
          (m.hits.length ? `<div style="max-height:220px;overflow:auto"><table class="small"><thead><tr><th>Where</th><th>Strand</th><th class="num">Mismatches</th><th>Bases</th><th></th></tr></thead><tbody>${m.hits.slice(0, 300).map((h, i) =>
            `<tr><td class="mono">${esc(h.seq)}:${fmt(h.start + 1)}</td><td>${h.strand}</td><td class="num">${h.mismatches}</td><td class="mono">${esc(h.text)}</td><td><button class="btn small" data-mgo="${i}">Go</button></td></tr>`).join("")}</tbody></table></div>` : "");
        $$("[data-mgo]", el).forEach(b => b.onclick = () => { const h = m.hits[+b.dataset.mgo]; go(h.seq, Math.max(0, h.start - 100), h.end + 100); });
      };
      $("#find", el).onclick = e => guarded(e.currentTarget, async () => {
        const scope = $("input[name=scope]:checked", el).value === "here" ? AT.seq : "";
        await E.call("search", { pattern: $("#pat", el).value, mismatches: +$("#mm", el).value, scope });
        await followTask($("#mprog", el));
        await matches(); show();
      });

      // Drag to move; double-click to zoom in; click the top bar to jump; click a feature for its details.
      const box = $("#view", el);
      let drag = null;
      const toBp = px => px / (v.W - v.Lm - v.R) * (AT.end - AT.start);
      const svgX = ev => { const r = box.querySelector("svg").getBoundingClientRect(); return (ev.clientX - r.left) * v.W / r.width; };
      box.addEventListener("mousedown", ev => { if (v && !ev.target.closest("[data-jump],[data-f],[data-bm]")) drag = { x: ev.clientX, s: AT.start, e: AT.end, moved: false }; });
      const move = ev => { if (!drag) return; const dx = ev.clientX - drag.x; if (Math.abs(dx) > 3) drag.moved = true; const svg = box.querySelector("svg"); if (svg) svg.style.transform = `translateX(${dx}px)`; };
      const up = ev => {
        if (!drag) return;
        const d = drag; drag = null;
        if (!document.body.contains(box)) { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); return; }
        const svg = box.querySelector("svg"); if (svg) svg.style.transform = "";
        if (!d.moved) return;
        const r = svg.getBoundingClientRect(), shift = toBp((ev.clientX - d.x) * v.W / r.width), w = d.e - d.s;
        AT.start = Math.max(0, Math.min(v.length - w, d.s - shift)); AT.end = AT.start + w; show();
      };
      window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
      box.addEventListener("dblclick", ev => { if (!v) return; const x = svgX(ev); if (x > v.Lm) zoom(0.33, AT.start + toBp(x - v.Lm)); });
      box.addEventListener("click", ev => {
        if (!v) return;
        if (ev.target.closest("[data-jump]")) {
          const x = svgX(ev), c = (x - v.Lm) / (v.W - v.Lm - v.R) * v.length, w = AT.end - AT.start;
          AT.start = Math.max(0, Math.min(v.length - w, c - w / 2)); AT.end = AT.start + w; return show();
        }
        const f = ev.target.closest("[data-f]");
        if (f) { const [tid, i] = f.dataset.f.split(":"); details(meta.find(t => t.id === tid), v.tracks.find(t => t.id === tid).items[+i]); }
      });

      function details(t, x) {
        if (!t || !x) return;
        const info = $("#info", el); info.hidden = false;
        const tr = (k, val) => `<tr><td class="muted" style="width:160px">${k}</td><td>${val}</td></tr>`;
        const where = `<span class="mono">${esc(AT.seq)}:${fmt(x.start + 1)}–${fmt(x.end)}</span>`;
        let rows = tr("Track", esc(t.name)) + tr("Where", where + (x.strand && x.strand !== "." ? ` (${x.strand === "-" ? "minus" : "plus"} strand)` : "")) + tr("Length", bp(x.end - x.start));
        if (t.kind === "genes") rows += (x.exons ? tr("Exons", fmt(x.exons.length)) : "") + (x.product ? tr("Product", esc(x.product)) : "") + (x.type ? tr("Type", esc(x.type)) : "") + tr("In the input", `<span class="mono">${esc(x.id)}</span> on <span class="mono">${esc(x.contig)}</span>`);
        if (t.kind === "regions") rows += (x.name ? tr("Name", esc(x.name)) : "") + (x.signal != null ? tr("Signal", x.signal) : "") + (x.q != null ? tr("−log10 q", x.q) : "") + (x.summit != null ? tr("Summit", fmt(x.summit + 1)) : "") + (x.score ? tr("Score", esc(x.score)) : "");
        if (t.kind === "variants") rows += tr("Change", `<span class="mono">${esc(x.ref)} → ${esc(x.alt)}</span> (${esc(x.kind)})`) + tr("QUAL · FILTER", `${esc(x.qual)} · ${esc(x.filter)}`) + (x.id ? tr("ID", esc(x.id)) : "") +
          (x.gts && t.samples ? tr("Genotypes", t.samples.map((s, k) => `${esc(s)}: ${{ "0": "reference", "1": "one copy", "2": "two copies", ".": "unknown" }[x.gts[k]] || "?"}`).join(" · ")) : "");
        info.innerHTML = `<div class="label">${esc(x.name || x.id || t.name)}</div><table class="small"><tbody>${rows}</tbody></table>
          <div class="row" style="margin-top:12px"><button class="btn small" id="fz">Zoom to it</button><button class="btn small" id="fb">Bookmark it</button><button class="btn small" id="fc">Copy its sequence</button><button class="btn small" id="ff">Save as FASTA</button></div>`;
        const getSeq = async () => {
          const d = await E.call("sequence", { seq: AT.seq, start: x.start, end: x.end });
          // Intent: a feature on the minus strand is given as it is read (reverse-complemented).
          if (x.strand !== "-") return d.bases;
          const comp = { A: "T", C: "G", G: "C", T: "A", N: "N" };
          return d.bases.split("").reverse().map(b => comp[b] || "N").join("");
        };
        $("#fz", info).onclick = () => go(AT.seq, Math.max(0, x.start - pad(x)), x.end + pad(x));
        $("#fb", info).onclick = e => guarded(e.currentTarget, async () => { const r = await E.call("bookmark", { seq: AT.seq, start: x.start, end: x.end, name: x.name || x.id || "" }); await bookmarks(r.bookmarks); show(); toast("Bookmarked.", true); });
        $("#fc", info).onclick = e => guarded(e.currentTarget, async () => { await navigator.clipboard.writeText(await getSeq()); toast("Sequence copied.", true); });
        $("#ff", info).onclick = e => guarded(e.currentTarget, async () => {
          const s = await getSeq(), name = x.name || x.id || `${AT.seq}_${x.start + 1}`;
          download(new Blob([`>${name} ${AT.seq}:${x.start + 1}-${x.end}(${x.strand || "+"})\n${s.match(/.{1,60}/g).join("\n")}\n`], { type: "text/plain" }), `${name}.fa`);
        });
      }
      trackList(); bookmarks(); matches();
      await show();
    }
    return { browse, goTo, at: AT };
  };
})();
