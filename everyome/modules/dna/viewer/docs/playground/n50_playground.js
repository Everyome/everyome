/* Playground for the genome viewer: a made-up assembly as its contigs, longest first, and how leaving out short
   contigs or joining contigs into scaffolds changes total size, N50 and contig N50. */
"use strict";
(() => {
  const E = window.Everyome, H = E.helpers;
  const bp = n => n >= 1e6 ? (n / 1e6).toFixed(2) + " Mb" : n >= 1e3 ? (n / 1e3).toFixed(1) + " kb" : Math.round(n) + " bp";

  // Repeatable random numbers, so the same settings always draw the same assembly.
  function rng(seed) { let s = seed >>> 0; return () => (s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32; }
  function contigs(n, spread, genome, seed) {
    const r = rng(seed), raw = [];
    for (let i = 0; i < n; i++) { const u = Math.max(1e-9, r()), v = r(); raw.push(Math.exp(spread * Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v))); }
    const k = genome / raw.reduce((a, b) => a + b, 0);
    return raw.map(x => Math.max(200, Math.round(x * k))).sort((a, b) => b - a);
  }
  const n50 = ls => { const s = [...ls].sort((a, b) => b - a), t = s.reduce((a, b) => a + b, 0); let acc = 0; for (const x of s) { acc += x; if (2 * acc >= t) return x; } return 0; };

  function render(S, el) {
    const C = H.COL(), all = contigs(S.n, S.spread, S.genome * 1e6, 7);
    const kept = all.filter(x => x >= S.min * 1e3), gone = all.length - kept.length;
    // Intent: join the longest contigs in groups of `per`, as a scaffolder might; each join adds a gap of 100 N.
    const per = Math.max(1, S.per), scaff = [];
    kept.forEach((x, i) => { if (i < S.joined * per) { const g = Math.floor(i / per); scaff[g] = (scaff[g] || 0) + x + (i % per ? 100 : 0); } else scaff.push(x); });
    const seqs = scaff.filter(Boolean).sort((a, b) => b - a);
    const total = seqs.reduce((a, b) => a + b, 0);
    // The Nx curve: how long a sequence you reach at each share of the genome.
    const w = 560, h = 230, L = 60, B = 34, T = 10, R = 12, lo = Math.log10(200), hi = Math.log10(Math.max(...seqs, ...all) * 1.2);
    const X = v => L + v * (w - L - R), Y = v => T + (1 - (Math.log10(Math.max(v, 200)) - lo) / (hi - lo)) * (h - B - T);
    const curve = ls => { let acc = 0, t = ls.reduce((a, b) => a + b, 0), d = ""; ls.forEach((x, i) => { d += `${i ? "L" : "M"}${X(acc / t).toFixed(1)} ${Y(x).toFixed(1)}`; acc += x; d += `L${X(acc / t).toFixed(1)} ${Y(x).toFixed(1)}`; }); return d; };
    let svg = `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Nx curves before and after">`;
    for (let e = Math.ceil(lo); e <= hi; e++) svg += `<line x1="${L}" x2="${w - R}" y1="${Y(10 ** e)}" y2="${Y(10 ** e)}" stroke="${C.rule}"/><text x="${L - 6}" y="${Y(10 ** e) + 4}" text-anchor="end" class="ax">${bp(10 ** e)}</text>`;
    svg += `<line x1="${X(.5)}" x2="${X(.5)}" y1="${T}" y2="${h - B}" stroke="${C.muted}" stroke-dasharray="4 3"/><text x="${X(.5) + 4}" y="${T + 10}" class="ax">N50</text>`;
    svg += `<path d="${curve(all)}" fill="none" stroke="${C.rule}" stroke-width="2"/><path d="${curve(seqs)}" fill="none" stroke="${C.golddk}" stroke-width="2.2"/>`;
    [0, .25, .5, .75, 1].forEach(v => svg += `<text x="${X(v)}" y="${h - B + 15}" text-anchor="middle" class="ax">${v * 100}%</text>`);
    svg += `<text x="${(w + L) / 2}" y="${h - 4}" text-anchor="middle" class="ax">Share of the assembly in sequences at least this long</text></svg>`;
    const m = (k, v, note) => `<div class="m"><span class="k">${k}</span><span class="v">${v}</span><span class="n">${note}</span></div>`;
    el.innerHTML = `<section class="pg-card"><div class="label">Contiguity, before (grey) and after (gold)</div>${svg}
        ${H.legend([["as assembled", C.rule], ["after your changes", C.golddk]])}</section>
      <section class="pg-card"><div class="label">The numbers</div><div class="metrics">
        ${m("Sequences", `${seqs.length}`, `${all.length} contigs to start with${gone ? `; ${gone} left out` : ""}`)}
        ${m("Total size", bp(total), `${bp(all.reduce((a, b) => a + b, 0))} to start with`)}
        ${m("N50", bp(n50(seqs)), `${bp(n50(all))} to start with`)}
        ${m("Contig N50", bp(n50(kept)), "the contigs alone, ignoring joins")}</div>
        <p class="note">Joining raises N50 but not contig N50: the joins add no new sequence, only a claim about order. Leaving out short contigs barely moves N50 but shrinks the total, which matters if those contigs were real genome.</p></section>`;
  }

  window.N50Playground = E.makePlayground({
    defaults: { genome: 50, n: 300, spread: 1.2, min: 0, joined: 0, per: 4 },
    controls: [
      { group: "The assembly", items: [
        { key: "genome", label: "Genome size (Mb)", type: "range", min: 5, max: 500, step: 5 },
        { key: "n", label: "Number of contigs", type: "range", min: 10, max: 2000, step: 10, help: "More contigs for the same genome means shorter ones." },
        { key: "spread", label: "How much contig lengths vary", type: "range", min: 0.2, max: 2.5, step: 0.1, help: "Higher gives a few very long contigs and many short ones." }] },
      { group: "Your edits", items: [
        { key: "min", label: "Leave out contigs shorter than (kb)", type: "range", min: 0, max: 100, step: 1 },
        { key: "joined", label: "Scaffolds to make from the longest contigs", type: "range", min: 0, max: 50, step: 1 },
        { key: "per", label: "Contigs in each scaffold", type: "range", min: 2, max: 20, step: 1 }] },
    ],
    presets: [
      ["A typical draft (the defaults)", {}, "Many contigs of very different lengths: N50 sits well below the longest."],
      ["Clear out the small pieces", { min: 20 }, "N50 hardly moves, but the total shrinks: check what you drop."],
      ["Scaffold the longest contigs", { joined: 10, per: 6 }, "N50 jumps while contig N50 stays put."],
      ["A near-complete assembly", { n: 30, spread: 0.6 }, "Few, even contigs: N50 is close to the typical contig."],
    ],
    render: (S, el) => render(Object.fromEntries(Object.entries(S).map(([k, v]) => [k, Number(v)])), el),
  });
})();
