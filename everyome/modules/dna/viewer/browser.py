"""The genome browser any DNA module can mix into its engine: windows of a genome with any number of tracks, bookmarks,
sequence search and assembly checks.

A host engine provides self.g (an indexed Genome), self.lay (the layout: sequences made of contig parts, see layout.py),
_need() (the genome, indexed if need be) and _track_specs() (the files to draw). The genome viewer edits its layout;
other modules (ATAC-seq) use the genome as it is (BrowserHost below). Everything a view sends is worked out for one
window only, so a large genome stays quick.

Tracks are kept in the input genome's coordinates and moved onto the layout as they're drawn. Bookmarks and check
results are kept the same way, so they stay right when contigs are later flipped, joined or renamed.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import layout as L
from .genome import Genome, revcomp
from .tracks import Bam, BigBed, Intervals, Variants, kind_of, open_track

BASES_MAX = 2500             # widest window (bases) that sends the bases themselves
EXACT_MAX = 5_000_000        # windows up to this are counted from the bases; wider ones from the profile
FEATURES_MAX = 1500          # more genes or regions than this in a window are drawn as a density
GENOTYPES_MAX = 400          # variants in a window up to this send every sample's genotype
SAMPLES_MAX = 40
MATCHES_MAX = 2000
IUPAC = {"A": "A", "C": "C", "G": "G", "T": "T", "R": "AG", "Y": "CT", "S": "CG", "W": "AT", "K": "GT", "M": "AC", "B": "CGT",
         "D": "AGT", "H": "ACT", "V": "ACG", "N": "ACGT"}
TELOMERES = {"TTAGGG": "vertebrates, many fungi and other animals", "TTTAGGG": "most plants", "TTAGG": "insects and other arthropods",
             "TTGGGG": "some ciliates", "TTTTGGGG": "Oxytricha and other ciliates"}


def _iupac(pattern: str) -> str:
    p = re.sub(r"\s+", "", pattern or "").upper().replace("U", "T")
    bad = sorted(set(p) - set(IUPAC))
    if bad:
        raise ValueError(f"'{''.join(bad)}' isn't a base: use A, C, G, T or IUPAC codes such as N, R, Y.")
    return p


def _comp_iupac(p: str) -> str:
    c = {"A": "T", "C": "G", "G": "C", "T": "A", "R": "Y", "Y": "R", "S": "S", "W": "W", "K": "M", "M": "K", "B": "V", "V": "B",
         "D": "H", "H": "D", "N": "N"}
    return "".join(c[x] for x in reversed(p))


class Browser:
    # ---------------------------------------------------------------- the layout
    def _lengths(self) -> dict:
        g = self._need()
        if getattr(self, "_len_for", None) is not g:
            self._len_cache, self._len_for = {s["name"]: s["length"] for s in g.seqs}, g
        return self._len_cache

    def _seq(self, name: str) -> dict:
        return self.lay["seqs"][L._find(self.lay, name)]

    def _pieces(self, seq: dict, start: int, end: int) -> list[dict]:
        """Parts of a sequence overlapping start..end, each with the contig interval it shows there."""
        out = []
        for p in L.placed(seq, self._lengths()):
            a, b = max(p["start"], start), min(p["end"], end)
            if b <= a:
                continue
            n = p["end"] - p["start"]
            cs, ce = (a - p["start"], b - p["start"]) if not p["rev"] else (p["end"] - b, p["end"] - a)
            out.append({**p, "a": a, "b": b, "cs": cs, "ce": ce, "n": n})
        return out

    def _bases(self, seq: dict, start: int, end: int) -> str:
        """The bases of a (possibly edited) sequence: gaps as N, flipped parts reverse-complemented."""
        chunks, x = [], start
        for p in self._pieces(seq, start, end):
            if p["a"] > x:
                chunks.append("N" * (p["a"] - x))
            s = self.g.fetch(p["contig"], p["cs"], p["ce"])
            chunks.append(revcomp(s) if p["rev"] else s)
            x = p["b"]
        if end > x:
            chunks.append("N" * (end - x))
        return "".join(chunks)

    def _where(self) -> dict:
        return L.where(self.lay, self._lengths())

    # ---------------------------------------------------------------- tracks
    def _track_specs(self) -> list[dict]:
        """[{id, name, group, kind, path}] for the host's files. Hosts override this."""
        return []

    def _tr(self) -> dict:
        """Every track, read or opened once. A file that can't be read becomes a warning, not an error."""
        if getattr(self, "_tracks", None) is None:
            items, warnings, names = [], [], set(self._lengths())
            for i, sp in enumerate(self._track_specs()):
                path = Path(sp["path"])
                kind = sp.get("kind") or kind_of(path)
                label = sp.get("name") or path.name
                if not path.is_file():
                    warnings.append(f"Can't find {path}; the track {label} is left out.")
                    continue
                if kind is None:
                    warnings.append(f"Don't know how to draw {path.name} (expected bigWig, bedGraph, BAM, BED, narrowPeak, bigBed, GFF3, GTF or VCF).")
                    continue
                try:
                    data = open_track(path, kind)
                except (ValueError, OSError) as e:
                    warnings.append(f"The track {label} couldn't be read: {e}")
                    continue
                info = {}
                if kind == "genes":
                    data, info = data
                seqs = (set(data) if isinstance(data, dict) else set(data.data) if isinstance(data, Variants) else set(getattr(data, "chroms", {})))
                if seqs and not seqs & names:
                    warnings.append(f"None of the sequence names in {path.name} are in the genome, so the track {label} is empty. The names must match the FASTA headers.")
                elif isinstance(data, dict) and seqs - names:
                    other = sorted(seqs - names)
                    warnings.append(f"{len(other)} sequence name(s) in {path.name} are not in the genome (for example {', '.join(other[:3])}); their features are not shown.")
                items.append({"id": sp.get("id") or f"t{i + 1}", "name": label, "group": sp.get("group") or "", "kind": kind, "path": str(path),
                              "file": path.name, "data": data, "info": info, "liftable": kind in ("genes", "regions") and isinstance(data, dict),
                              "samples": data.samples if isinstance(data, Variants) else None,
                              "peaks": kind == "regions" and isinstance(data, dict) and any("signal" in f for iv in list(data.values())[:3] for f in iv.items[:5])})
            self._tracks = {"items": items, "warnings": warnings}
        return self._tracks

    def _track(self, tid: str) -> dict:
        t = next((x for x in self._tr()["items"] if x["id"] == tid), None)
        if t is None:
            raise ValueError(f"No track called {tid}.")
        return t

    def tracks(self):
        """The tracks, for the track list: name, group, kind and what was read."""
        self._need()
        tr = self._tr()
        out = []
        for t in tr["items"]:
            d = t["data"]
            count = (sum(len(iv.items) for iv in d.values()) if isinstance(d, dict) else d.count if isinstance(d, Variants) else None)
            out.append({k: t[k] for k in ("id", "name", "group", "kind", "file", "samples", "peaks")} | {"count": count,
                       "format": type(d).__name__ if t["kind"] == "signal" else ("bigBed" if isinstance(d, BigBed) else t["info"].get("format", ""))})
        return {"tracks": out, "warnings": tr["warnings"], "prefs": self.state.get("track_prefs") or {}}

    def track_prefs(self, prefs: dict):
        """How the tracks are drawn (order, shown, colour, height, scale). Not part of the analysis, so not replayed."""
        allowed = {"order", "hidden", "own", "colours", "heights", "scale", "fixed", "gc"}
        self.state["track_prefs"] = {k: v for k, v in (prefs or {}).items() if k in allowed}
        self._save_state()
        return self.state["track_prefs"]

    # ---------------------------------------------------------------- one window
    def view(self, seq: str, start: int = 0, end: int | None = None, width: int = 1000):
        """Everything drawn for one window of one sequence: GC, gaps, contigs, every track, bookmarks, matches, checks."""
        g = self._need()
        s = self._seq(seq)
        n_all = L.length(s, self._lengths())
        start = max(0, int(start)); end = n_all if end is None else min(n_all, int(end))
        if end - start < 20:
            mid = (start + end) // 2
            start = max(0, min(n_all - 20, mid - 10)); end = min(n_all, start + 20)
        span = end - start
        nb = max(1, min(int(width) // 2, span))
        w = span / nb
        edges = [start + round(i * w) for i in range(nb + 1)]
        gc, ns = [None] * nb, [0.0] * nb
        if span <= EXACT_MAX:
            # Intent: zoomed in, a bin is only a base or two; GC is taken over a window around it so the line means something.
            half = max(0, (max(10, span // 80) - int(w)) // 2)
            lo, hi = max(0, start - half), min(n_all, end + half)
            b = self._bases(s, lo, hi)
            for i in range(nb):
                chunk = b[edges[i] - lo:edges[i + 1] - lo]
                nn = chunk.count("N")
                ns[i] = nn / max(1, len(chunk))
                win = b[max(0, edges[i] - half - lo):edges[i + 1] + half - lo] if half else chunk
                wn = win.count("N")
                gc[i] = (win.count("G") + win.count("C")) / (len(win) - wn) if len(win) > wn else None
        else:
            pieces = self._pieces(s, start, end)
            for i in range(nb):
                blo, bhi = edges[i], edges[i + 1]
                tot_gc = tot_n = 0.0
                for p in pieces:
                    a, bb = max(p["a"], blo), min(p["b"], bhi)
                    if bb <= a:
                        continue
                    cs, ce = (a - p["start"], bb - p["start"]) if not p["rev"] else (p["end"] - bb, p["end"] - a)
                    c_gc, c_n = g.counts(p["contig"], cs, ce)
                    tot_gc += c_gc; tot_n += c_n
                covered = sum(max(0, min(p["b"], bhi) - max(p["a"], blo)) for p in pieces)
                tot_n += (bhi - blo) - covered                 # scaffold gaps are Ns too
                ns[i] = tot_n / max(1, bhi - blo)
                gc[i] = tot_gc / ((bhi - blo) - tot_n) if (bhi - blo) > tot_n else None
        out = {"seq": seq, "length": n_all, "start": start, "end": end, "bins": nb, "gc": [None if v is None else round(v, 4) for v in gc],
               "ns": [round(v, 3) for v in ns], "parts": [{"contig": p["contig"], "rev": p["rev"], "start": p["start"], "end": p["end"]}
                                                         for p in L.placed(s, self._lengths()) if p["end"] > start and p["start"] < end]}
        out["bases"] = self._bases(s, start, end) if span <= BASES_MAX else None
        out["tracks"] = []
        hidden = set((self.state.get("track_prefs") or {}).get("hidden") or [])
        for t in self._tr()["items"]:
            if t["id"] in hidden:
                continue
            d = {"id": t["id"], "kind": t["kind"]}
            if t["kind"] == "signal":
                d["values"] = self._signal_bins(s, t["data"], start, end, nb, edges)
            elif t["kind"] == "regions" and isinstance(t["data"], BigBed):
                d.update(self._bigbed(s, t["data"], start, end, nb, edges))
            elif t["kind"] == "variants":
                d.update(self._features(s, t["data"].data, start, end, nb, limit=FEATURES_MAX))
                if "items" in d and (d["count"] > GENOTYPES_MAX or len(t["samples"]) > SAMPLES_MAX):
                    for it in d["items"]:
                        it.pop("gts", None)
            else:
                d.update(self._features(s, t["data"], start, end, nb))
            out["tracks"].append(d)
        out["bookmarks"] = [b for b in self._bookmarks_here() if b["seq"] == seq and b["end"] > start and b["start"] < end]
        m = getattr(self, "_matches", None)
        out["matches"] = [h for h in (m or {}).get("hits", []) if h["seq"] == seq and h["end"] > start and h["start"] < end][:FEATURES_MAX]
        out["checks"] = [c for c in self._check_marks() if c["seq"] == seq and c["end"] > start and c["start"] < end]
        return out

    def _features(self, s: dict, track: dict, start: int, end: int, nb: int, limit: int = FEATURES_MAX) -> dict:
        found = []
        for p in self._pieces(s, start, end):
            iv = track.get(p["contig"])
            if iv:
                w = (s["name"], p["start"], p["n"], p["rev"], False)
                found += [(f, w) for f in iv.overlap(p["cs"], p["ce"])]
        if len(found) > limit:
            dens = [0] * nb
            for f, w in found:
                a, b, _ = L.lift(w, f["start"], f["end"])
                dens[max(0, min(nb - 1, int((a - start) / ((end - start) / nb))))] += 1
            return {"density": dens, "count": len(found)}
        items = []
        for f, w in found:
            a, b, strand = L.lift(w, f["start"], f["end"], f.get("strand", "."))
            item = {k: f[k] for k in ("id", "name", "product", "type", "score", "signal", "p", "q", "ref", "alt", "qual", "filter", "kind", "gts") if k in f}
            item.update(start=a, end=b, strand=strand, contig=f["seq"])
            if "summit" in f:
                item["summit"] = L.lift(w, f["summit"], f["summit"] + 1)[0]
            for k in ("exons", "cds"):
                if f.get(k):
                    item[k] = sorted(L.lift(w, x, y)[:2] for x, y in f[k])
            items.append(item)
        return {"items": items, "count": len(items)}

    def _bigbed(self, s: dict, bb: BigBed, start: int, end: int, nb: int, edges: list) -> dict:
        items = []
        for p in self._pieces(s, start, end):
            got = bb.overlap_seq(p["contig"], p["cs"], p["ce"], cap=FEATURES_MAX)
            if got is None or len(items) + len(got) > FEATURES_MAX:
                return {"cover": self._binned(s, lambda c, a, b, k: bb.density(c, a, b, k), start, end, nb, edges, mean=True), "count": None}
            w = (s["name"], p["start"], p["n"], p["rev"], False)
            for f in got:
                a, b, strand = L.lift(w, f["start"], f["end"], f.get("strand", "."))
                item = {k: f[k] for k in ("name", "score", "signal") if k in f} | {"start": a, "end": b, "strand": strand, "contig": p["contig"]}
                if "summit" in f:
                    item["summit"] = L.lift(w, f["summit"], f["summit"] + 1)[0]
                items.append(item)
        return {"items": items, "count": len(items)}

    def _binned(self, s: dict, fn, start: int, end: int, nb: int, edges: list, mean: bool = True) -> list:
        """A per-bin value from a per-contig function fn(contig, start, end, k) -> k values, across the parts in the window."""
        tot, wt = [0.0] * nb, [0.0] * nb
        width = (end - start) / nb
        for p in self._pieces(s, start, end):
            i0, i1 = int((p["a"] - start) / width), min(nb - 1, int((p["b"] - 1 - start) / width))
            k = i1 - i0 + 1
            lo, hi = max(p["a"], edges[i0]), min(p["b"], edges[i1 + 1])
            cs, ce = (lo - p["start"], hi - p["start"]) if not p["rev"] else (p["end"] - hi, p["end"] - lo)
            vals = fn(p["contig"], cs, ce, k)
            if p["rev"]:
                vals = vals[::-1]
            for j, v in enumerate(vals):
                if v is not None:
                    tot[i0 + j] += v; wt[i0 + j] += 1
        return [round(tot[i] / wt[i], 3) if wt[i] else None for i in range(nb)]

    def _signal_bins(self, s: dict, reader, start: int, end: int, nb: int, edges: list) -> list:
        return self._binned(s, reader.bins, start, end, nb, edges)

    def _signal_mean(self, reader, contig: str) -> float | None:
        """A signal's mean over a whole input contig (cached)."""
        cache = self.__dict__.setdefault("_sigmeans", {})
        key = (id(reader), contig)
        if key not in cache:
            n = self._lengths()[contig]
            if isinstance(reader, Bam):
                # Intent: the BAM index already counts reads per sequence; reading every read would be slow.
                stats = {x.contig: x.mapped for x in reader.bam.get_index_statistics()}
                for c, ln in self._lengths().items():
                    cache[(id(reader), c)] = round(stats.get(c, 0) * reader.read_length / max(1, ln), 2)
            else:
                v = reader.bins(contig, 0, n, 1)[0]
                cache[key] = round(v, 2) if v is not None else None
        return cache.get(key)

    # ---------------------------------------------------------------- bases and search
    def sequence(self, seq: str, start: int = 0, end: int | None = None):
        """Bases of a stretch (up to 1 Mb), for copying or saving as FASTA."""
        self._need()
        s = self._seq(seq)
        n = L.length(s, self._lengths())
        start, end = max(0, int(start)), n if end is None else min(n, int(end))
        if end - start > 1_000_000:
            raise ValueError("Choose a stretch of at most 1 Mb to copy.")
        return {"seq": seq, "start": start, "end": end, "bases": self._bases(s, start, end)}

    def find(self, q: str):
        """Sequences, contigs, genes, regions and bookmarks matching a name, with where they are now."""
        self._need()
        q = (q or "").strip()
        if not q:
            return []
        low, lengths = q.lower(), self._lengths()
        w = self._where()
        hits = []
        for s in self.lay["seqs"]:
            if low in s["name"].lower():
                hits.append({"kind": "sequence", "label": s["name"], "seq": s["name"], "start": 0, "end": L.length(s, lengths), "hidden": s["hidden"]})
            for p in L.placed(s, lengths):
                if low in p["contig"].lower() and p["contig"] != s["name"]:
                    hits.append({"kind": "contig", "label": f"{p['contig']} (in {s['name']})", "seq": s["name"], "start": p["start"], "end": p["end"], "hidden": s["hidden"]})
        for b in self._bookmarks_here():
            if low in f"{b['name']} {b['note']}".lower():
                hits.append({"kind": "bookmark", "label": b["name"], "seq": b["seq"], "start": b["start"], "end": b["end"], "hidden": b["hidden"]})
        for t in self._tr()["items"]:
            if t["kind"] not in ("genes", "regions", "variants") or not isinstance(t["data"], (dict, Variants)):
                continue
            data = t["data"].data if isinstance(t["data"], Variants) else t["data"]
            for contig, iv in data.items():
                if contig not in w:
                    continue
                for f in iv.items:
                    text = f"{f.get('id', '')} {f.get('name', '')} {f.get('product', '')}".lower()
                    if low in text:
                        a, b, _ = L.lift(w[contig], f["start"], f["end"])
                        label = (f.get("name") or f.get("id") or "") + (f" · {f['product']}" if f.get("product") else "")
                        hits.append({"kind": {"genes": "gene", "regions": "region", "variants": "variant"}[t["kind"]], "label": label or t["name"],
                                     "seq": w[contig][0], "start": a, "end": b, "hidden": w[contig][4]})
                        if len(hits) >= 60:
                            return hits
        return hits[:60]

    def search(self, pattern: str, mismatches: int = 0, scope: str = ""):
        """Find a short sequence (a motif or primer, IUPAC codes allowed) on both strands, with up to 3 mismatches."""
        self._need()
        p = _iupac(pattern)
        mm = int(mismatches)
        if not 4 <= len(p) <= 200:
            raise ValueError("Give a sequence of 4 to 200 bases.")
        if not 0 <= mm <= 3:
            raise ValueError("Allow 0 to 3 mismatches.")
        if mm and len(p) // (mm + 1) < 4:
            raise ValueError(f"{mm} mismatch{'es' if mm > 1 else ''} in {len(p)} bases would match almost anywhere: allow fewer, or search a longer sequence.")
        seqs = [s for s in self.lay["seqs"] if not s["hidden"] and (not scope or s["name"] == scope)]
        if scope and not seqs:
            raise ValueError(f"No sequence called {scope}.")
        self._matches = None
        return self._background(self._search, p, mm, seqs)

    def _search(self, p: str, mm: int, seqs: list):
        sets = {k: set(v) for k, v in IUPAC.items()}
        strands = [("+", p)] + ([("-", _comp_iupac(p))] if _comp_iupac(p) != p else [])
        k = len(p)
        # Intent: a match with at most mm mismatches has at least one of mm+1 pieces exactly right (pigeonhole), so find
        # the pieces exactly, then check the whole pattern around each.
        size = k // (mm + 1)
        seeds = [(i * size, (i + 1) * size if i < mm else k) for i in range(mm + 1)]
        total = sum(L.length(s, self._lengths()) for s in seqs) or 1
        done, hits, seen, chunk = 0, [], set(), 2_000_000
        for s in seqs:
            n = L.length(s, self._lengths())
            for x in range(0, n, chunk):
                b = self._bases(s, x, min(n, x + chunk + k - 1))
                for strand, pat in strands:
                    for a0, a1 in seeds:
                        rx = re.compile("(?=" + "".join(f"[{IUPAC[c]}]" if len(IUPAC[c]) > 1 else c for c in pat[a0:a1]) + ")")
                        for m in rx.finditer(b):
                            st = m.start() - a0
                            if st < 0 or st + k > len(b) or (x + st >= x + chunk and x + chunk < n):
                                continue
                            key = (s["name"], x + st, strand)
                            if key in seen:
                                continue
                            text = b[st:st + k]
                            miss = sum(1 for c, q in zip(text, pat) if c not in sets[q])
                            if miss <= mm and "N" not in text:
                                seen.add(key)
                                hits.append({"seq": s["name"], "start": x + st, "end": x + st + k, "strand": strand, "mismatches": miss,
                                             "text": text if strand == "+" else revcomp(text)})
                                if len(hits) >= MATCHES_MAX:
                                    self._matches = {"pattern": p, "mismatches": mm, "hits": hits, "truncated": True}
                                    return
                done += min(chunk, n - x)
                self._prog(min(99, int(100 * done / total)), f"Searched {done / 1e6:.1f} of {total / 1e6:.1f} Mb")
        hits.sort(key=lambda h: (h["mismatches"], h["seq"], h["start"]))
        self._matches = {"pattern": p, "mismatches": mm, "hits": hits, "truncated": False}

    def matches(self):
        m = getattr(self, "_matches", None)
        return m or {"pattern": None, "hits": []}

    # ---------------------------------------------------------------- bookmarks
    def _bookmarks_here(self) -> list[dict]:
        """Bookmarks, moved onto the current layout (they are kept on the input contigs)."""
        w, out = self._where(), []
        for b in self.state.get("bookmarks", []):
            spans = {}
            for contig, cs, ce in b["pieces"]:
                if contig in w:
                    a, e, _ = L.lift(w[contig], cs, ce)
                    sq = w[contig][0]
                    lo, hi = spans.get(sq, (a, e))
                    spans[sq] = (min(lo, a), max(hi, e))
            for sq, (a, e) in spans.items():
                hidden = any(w[c][4] for c, _, _ in b["pieces"] if c in w and w[c][0] == sq)
                out.append({"id": b["id"], "name": b["name"], "note": b["note"], "seq": sq, "start": a, "end": e, "hidden": hidden})
        return out

    def bookmarks(self):
        return self._bookmarks_here()

    def bookmark(self, seq: str, start: int, end: int, name: str = "", note: str = ""):
        """Mark a stretch, with a name and a note. It's kept on the input contigs, so later edits move it along."""
        self._need()
        s = self._seq(seq)
        start, end = max(0, int(start)), min(L.length(s, self._lengths()), int(end))
        pieces = [[p["contig"], p["cs"], p["ce"]] for p in self._pieces(s, start, end)]
        if end <= start or not pieces:
            raise ValueError("A bookmark needs some sequence in it (not only a gap).")
        marks = self.state.setdefault("bookmarks", [])
        bid = f"b{max([int(b['id'][1:]) for b in marks] + [0]) + 1}"
        name = (name or "").strip() or f"{seq}:{start + 1}-{end}"
        marks.append({"id": bid, "name": name[:120], "note": (note or "").strip()[:2000], "pieces": pieces, "made": time.strftime("%Y-%m-%d %H:%M")})
        self._record("bookmarked a region", name=name, seq=seq, start=start, end=end)
        return {"id": bid, "bookmarks": self._bookmarks_here()}

    def bookmark_edit(self, id: str, name: str | None = None, note: str | None = None):
        b = next((x for x in self.state.get("bookmarks", []) if x["id"] == id), None)
        if b is None:
            raise ValueError(f"No bookmark {id}.")
        if name is not None and name.strip():
            b["name"] = name.strip()[:120]
        if note is not None:
            b["note"] = note.strip()[:2000]
        self._save_state()
        return self._bookmarks_here()

    def bookmark_delete(self, id: str):
        marks = self.state.get("bookmarks", [])
        if not any(b["id"] == id for b in marks):
            raise ValueError(f"No bookmark {id}.")
        self.state["bookmarks"] = [b for b in marks if b["id"] != id]
        self._record("removed a bookmark", id=id)
        return self._bookmarks_here()

    def _write_bookmarks(self, path: Path) -> int:
        """Bookmarks as BED (name in column 4; the note after it, as a comment column)."""
        rows = sorted(self._bookmarks_here(), key=lambda b: (b["seq"], b["start"]))
        with open(path, "w") as fh:
            fh.write('track name="Everyome bookmarks"\n')
            for b in rows:
                if not b["hidden"]:
                    # Intent: worked out before the f-string, which can't hold a backslash on Python 3.10.
                    note = re.sub(r"[\t\n]+", " ", b["note"])
                    name = re.sub(r"[\t\n ]+", "_", b["name"])
                    fh.write(f"{b['seq']}\t{b['start']}\t{b['end']}\t{name}\t0\t.\t{note}\n")
        return len(rows)

    def bookmarks_bed(self):
        """Save the bookmarks as results/bookmarks.bed (in the current sequence names and positions) for download."""
        self._need()
        n = self._write_bookmarks(self.dir / "results" / "bookmarks.bed")
        return {"file": "bookmarks.bed", "count": n}

    # ---------------------------------------------------------------- assembly checks
    def run_checks(self, motif: str = "TTAGGG", end_window: int = 5000, min_copies: int = 20, signal: str = "", low: float = 0.2, high: float = 3.0,
                   min_run: int = 2000):
        """Telomere repeats at each contig's ends and inside it, and stretches where a signal track (read coverage)
        falls well below or rises well above the genome's typical level. Kept per input contig, so edits don't undo them."""
        self._need()
        m = _iupac(motif)
        if not 4 <= len(m) <= 12 or set(m) - set("ACGT"):
            raise ValueError("Give the telomere repeat as 4 to 12 bases of A, C, G and T (for example TTAGGG).")
        sig = self._track(signal)["data"] if signal else None
        if sig is not None and self._track(signal)["kind"] != "signal":
            raise ValueError("Coverage checks need a signal track (bigWig, bedGraph or BAM).")
        return self._background(self._checks, m, int(end_window), int(min_copies), sig, signal, float(low), float(high), int(min_run))

    def _checks(self, motif, ew, minc, sig, sig_id, low, high, min_run):
        g, rc, lengths = self.g, revcomp(motif), self._lengths()
        out, total, done = {}, sum(lengths.values()) or 1, 0
        bin_ = 1000
        for c, n in lengths.items():
            # Telomere repeats: copies of the G-rich repeat (motif) and of its C-rich partner (reverse complement).
            head, tail = g.fetch(c, 0, min(n, ew)), g.fetch(c, max(0, n - ew), n)
            ends = {"start": {"g": head.count(motif), "c": head.count(rc)}, "end": {"g": tail.count(motif), "c": tail.count(rc)}}
            inside = []
            for x in range(ew, max(ew, n - ew), 200_000):
                b = g.fetch(c, x, min(n - ew, x + 200_000))
                for k in range(0, len(b), bin_):
                    piece = b[k:k + bin_]
                    copies = piece.count(motif) + piece.count(rc)
                    if copies * len(motif) >= bin_ * 0.5:
                        if inside and inside[-1][1] == x + k:
                            inside[-1][1] = x + k + len(piece); inside[-1][2] += copies
                        else:
                            inside.append([x + k, x + k + len(piece), copies])
            out[c] = {"ends": ends, "inside": inside, "drops": []}
            done += n
            self._prog(min(90, int(90 * done / total)), f"Checked telomeres on {done / 1e6:.1f} of {total / 1e6:.1f} Mb")
        med = None
        if sig is not None:
            # Coverage in 1 kb bins (wider for very long contigs), the genome's median, then runs far below or above it.
            per = {}
            vals = []
            for c, n in lengths.items():
                nb = max(1, min(20000, n // bin_))
                v = sig.bins(c, 0, n, nb)
                edges = [round(i * n / nb) for i in range(nb + 1)]
                nfr = [g.counts(c, edges[i], edges[i + 1])[1] / max(1, edges[i + 1] - edges[i]) for i in range(nb)]
                per[c] = (v, edges, nfr)
                vals += [x for x, f in zip(v, nfr) if x is not None and f < 0.5]
            vals.sort()
            med = vals[len(vals) // 2] if vals else None
            if med:
                for c, (v, edges, nfr) in per.items():
                    def close(run):
                        if run and run[2] - run[1] >= min_run:
                            out[c]["drops"].append({"kind": run[0], "start": run[1], "end": run[2], "mean": round(sum(run[3]) / len(run[3]), 2)})
                    run = None
                    for i, x in enumerate(v):
                        kind = None
                        # Intent: a contig's first and last bins and stretches of N are left alone (reads thin out there anyway).
                        if 0 < i < len(v) - 1 and nfr[i] < 0.5:
                            xx = x or 0.0
                            kind = "low" if xx < low * med else "high" if xx > high * med else None
                        if run and kind == run[0]:
                            run[2] = edges[i + 1]; run[3].append(x or 0.0)
                            continue
                        close(run)
                        run = [kind, edges[i], edges[i + 1], [x or 0.0]] if kind else None
                    close(run)
        self._check_res = {"motif": motif, "end_window": ew, "min_copies": minc, "median": med, "signal": sig_id, "low": low, "high": high,
                           "contigs": out}
        (self.out / "checks.json").write_text(json.dumps(self._check_res))
        self._prog(100, "Checks done")

    def _checks_loaded(self):
        if getattr(self, "_check_res", None) is None and (self.out / "checks.json").exists():
            self._check_res = json.loads((self.out / "checks.json").read_text())
        return getattr(self, "_check_res", None)

    def checks(self):
        """The checks, read for the current layout: each sequence's ends, telomeres inside it (including at joins), coverage."""
        res = self._checks_loaded()
        if not res:
            return {"done": False}
        self._need()
        lengths, minc, rows = self._lengths(), res["min_copies"], []
        for s in self.lay["seqs"]:
            if s["hidden"]:
                continue
            parts = L.placed(s, lengths)
            # A contig's own start/end, as they now sit: a flipped part swaps its ends and the two strands of the repeat.
            def end_of(p, which):
                e = res["contigs"][p["contig"]]["ends"]["end" if (which == "start") == p["rev"] else "start"]
                g, c = (e["c"], e["g"]) if p["rev"] else (e["g"], e["c"])
                return {"g": g, "c": c}
            left, right = end_of(parts[0], "start"), end_of(parts[-1], "end")
            # Intent: by convention a chromosome starts with the C-rich repeat and ends with the G-rich one.
            verdict = []
            lt, rt = left["g"] + left["c"] >= minc, right["g"] + right["c"] >= minc
            if lt and rt:
                verdict.append("telomeres at both ends: looks like a whole chromosome")
            elif lt or rt:
                verdict.append(f"telomere at the {'start' if lt else 'end'} only")
            if (lt and left["g"] > left["c"]) or (rt and right["c"] > right["g"]):
                verdict.append("the repeats face the other way from usual: this sequence may read backwards (try Flip)")
            inner = []
            for i, p in enumerate(parts):
                for which in ("start", "end"):
                    if (i == 0 and which == "start") or (i == len(parts) - 1 and which == "end"):
                        continue
                    e = end_of(p, which)
                    if e["g"] + e["c"] >= minc:
                        pos = p["start"] if which == "start" else p["end"]
                        inner.append({"start": max(0, pos - 500), "end": pos + 500, "what": f"telomere at a join ({p['contig']} {which}): this join may be wrong"})
                for a, b, copies in res["contigs"][p["contig"]]["inside"]:
                    x0, x1, _ = L.lift((s["name"], p["start"], p["end"] - p["start"], p["rev"], False), a, b)
                    inner.append({"start": x0, "end": x1, "what": f"telomere-like repeats inside the sequence ({copies} copies)"})
            if inner:
                verdict.append(f"{len(inner)} telomere-like stretch{'es' if len(inner) > 1 else ''} inside")
            drops = []
            for p in parts:
                for d in res["contigs"][p["contig"]]["drops"]:
                    x0, x1, _ = L.lift((s["name"], p["start"], p["end"] - p["start"], p["rev"], False), d["start"], d["end"])
                    drops.append({"start": x0, "end": x1, "kind": d["kind"], "mean": d["mean"]})
            if drops:
                verdict.append(f"{len(drops)} coverage {'change' if len(drops) == 1 else 'changes'}")
            rows.append({"name": s["name"], "length": L.length(s, lengths), "left": left, "right": right, "inside": inner, "drops": drops,
                         "verdict": "; ".join(verdict)})
        return {"done": True, "motif": res["motif"], "median": res["median"], "signal": res["signal"], "low": res["low"], "high": res["high"],
                "end_window": res["end_window"], "min_copies": minc, "rows": rows}

    def _check_marks(self) -> list[dict]:
        if not self._checks_loaded():
            return []
        out = []
        for r in self.checks()["rows"]:
            for x in r["inside"]:
                out.append({"seq": r["name"], "start": x["start"], "end": x["end"], "what": x["what"], "kind": "telomere"})
            for d in r["drops"]:
                out.append({"seq": r["name"], "start": d["start"], "end": d["end"], "kind": d["kind"],
                            "what": f"coverage {'far below' if d['kind'] == 'low' else 'far above'} typical (mean {d['mean']})"})
        return out


class BrowserHost(Browser):
    """For modules that browse a genome without editing it (ATAC-seq): index the FASTA once into the session folder,
    lay it out as it is, and read the module's own files as tracks."""

    def _genome_path(self) -> Path:
        raise NotImplementedError

    def _need(self) -> Genome:
        if getattr(self, "g", None) is None:
            if self.task["running"] and self.task.get("step") == "_index_genome":
                raise RuntimeError("Still reading the genome; this view will appear when it's done.")
            self._index_genome()
        return self.g

    def _index_genome(self):
        path = self._genome_path()
        if not path.is_file():
            raise ValueError(f"Can't find the genome file {path}.")
        self.g = Genome(path, self.out / "genome", progress=self._prog)
        self.lay = L.initial(self.g.seqs)

    def browse_overview(self):
        """Start indexing the genome if it isn't yet, and say when it's ready."""
        if getattr(self, "g", None) is None:
            if not self.task["running"]:
                self._background(self._index_genome)
            return {"indexing": True, "task": self.task}
        tr = self._tr()
        return {"indexing": False, "sequences": [{"name": s["name"], "length": s["length"]} for s in self.g.seqs], "warnings": tr["warnings"]}
