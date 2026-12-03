"""Genome viewer on this computer: browse a genome FASTA with any number of tracks (genes, regions and peaks, signal,
variants), tidy it (order, rename, flip, leave out, join into scaffolds), check it (telomeres, coverage) and export the
edited genome with its genes, regions and bookmarks moved to match.

The genome is never loaded whole: genome.py indexes it once (cached in the run's session folder) and reads only the
bases a view needs. Edits change a layout (layout.py), never the input file. Drawing, tracks, bookmarks, search and
checks are shared with other DNA modules (browser.py).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from everyome.core.engine import BaseEngine

from . import layout as L
from .browser import TELOMERES, Browser
from .genome import LINE, Genome
from .tracks import PEAK, BigBed, _open_text

OUT_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
COVERAGE = re.compile(r"cov|read|depth|\.bam$|wgs|dna", re.I)


class Engine(Browser, BaseEngine):
    API = ("overview", "contigs", "view", "sequence", "find", "tracks", "track_prefs", "search", "matches",
           "bookmarks", "bookmark", "bookmark_edit", "bookmark_delete", "bookmarks_bed", "run_checks", "checks",
           "rename", "rename_many", "reverse", "hide", "hide_shorter", "sort", "move", "join", "split", "undo", "reset", "export", "files")
    REPLAY = ("rename", "rename_many", "reverse", "hide", "hide_shorter", "sort", "move", "join", "split", "undo", "reset",
              "bookmark", "bookmark_edit", "bookmark_delete", "export")

    def __init__(self, run_dir: str):
        super().__init__(run_dir)
        if not self.params.get("genome"):
            raise ValueError("Choose the genome FASTA file.")
        self.path = Path(self.params["genome"])
        if not self.path.is_file():
            raise ValueError(f"Can't find the genome file {self.path}.")
        self.g = None
        self._tracks = None
        self.layout_path = self.out / "layout.json"
        self.state.setdefault("edits", [])

    def status(self):
        return {**super().status(), "ready": self.g is not None, "edits": len(self.state.get("edits", []))}

    # ---------------------------------------------------------------- loading
    def _index(self):
        self.g = Genome(self.path, self.out, progress=self._prog)
        self._load_layout()
        self._prog(100, "Genome ready")

    def _need(self) -> Genome:
        """The indexed genome; built now if no view has started it yet (repeats of a run come this way)."""
        if self.g is None:
            if self.task["running"]:
                raise RuntimeError("Still reading the genome; this view will appear when it's done.")
            self._index()
        return self.g

    def _load_layout(self):
        self.start = L.initial(self.g.seqs)
        self.lay = json.loads(self.layout_path.read_text()) if self.layout_path.exists() else self._replay(self.state["edits"])

    def _replay(self, edits: list) -> dict:
        lay, lengths = self.start, {s["name"]: s["length"] for s in self.g.seqs}
        for method, args in edits:
            lay = L.apply(lay, lengths, method, args)
        return lay

    def _track_specs(self) -> list[dict]:
        """The gene annotation first, then every row of the tracks table (file, name, group)."""
        specs = []
        if (self.params.get("annotation") or "").strip():
            p = Path(self.params["annotation"].strip())
            specs.append({"id": "genes", "name": "Genes", "kind": "genes", "path": p})
        for i, row in enumerate(self.params.get("tracks") or []):
            f = (row.get("file") or "").strip()
            if f:
                specs.append({"id": f"t{i + 1}", "name": (row.get("name") or "").strip() or Path(f).name, "group": (row.get("group") or "").strip(), "path": Path(f)})
        return specs

    def _save(self, lay: dict, method: str, args: dict, action: str, **details):
        self.lay = lay
        self._matches = None                      # positions of earlier matches no longer hold
        self.state["edits"].append([method, args])
        self.layout_path.write_text(json.dumps(self.lay))
        self._record(action, **details)
        return self._summary()

    def _stats(self, seq: dict) -> dict:
        lengths, by = self._lengths(), self.g.by_name
        n = L.length(seq, lengths)
        gaps = sum(p["gap"] for p in seq["parts"])
        ns = gaps + sum(by[p["contig"]]["ns"] for p in seq["parts"])
        gc = sum(by[p["contig"]]["gc"] * (lengths[p["contig"]] - by[p["contig"]]["ns"]) for p in seq["parts"])
        return {"length": n, "ns": ns, "gc": round(gc / max(1, n - ns), 4)}

    def _summary(self) -> dict:
        lengths = self._lengths()
        kept = [L.length(s, lengths) for s in self.lay["seqs"] if not s["hidden"]]
        return {"sequences": len(kept), "hidden": sum(1 for s in self.lay["seqs"] if s["hidden"]), "bases": sum(kept), "n50": L.n50(kept),
                "largest": max(kept, default=0), "edits": len(self.state["edits"])}

    def tracks(self):
        out = super().tracks()
        # Intent: read coverage starts on its own scale, so ATAC or ChIP signal drawn next to it isn't flattened.
        if "track_prefs" not in self.state:
            own = [t["id"] for t in self._tr()["items"] if t["kind"] == "signal" and COVERAGE.search(f"{t['name']} {t['file']}")]
            others = [t for t in self._tr()["items"] if t["kind"] == "signal" and t["id"] not in own]
            out["prefs"] = self.track_prefs({"own": own if others else [], "scale": "shared"})
        return out

    def _first(self, kind: str) -> dict | None:
        items = [t for t in self._tr()["items"] if t["kind"] == kind and (kind != "regions" or isinstance(t["data"], dict))]
        if kind == "signal":
            # Intent: for the coverage column and checks, prefer what looks like read coverage over, say, ATAC signal.
            items.sort(key=lambda t: 0 if COVERAGE.search(f"{t['name']} {t['file']} {t['group']}") else 1)
        return items[0] if items else None

    # ---------------------------------------------------------------- views
    def overview(self):
        if self.g is None:
            if not self.task["running"]:
                self._background(self._index)
            return {"indexing": True, "task": self.task}
        tr, lengths = self._tr(), self._lengths()
        ins = list(lengths.values())
        genes, sig = self._first("genes"), self._first("signal")
        return {"indexing": False, "file": self.path.name, "input": {"sequences": len(ins), "bases": sum(ins), "n50": L.n50(ins), "largest": max(ins),
                "gc": round(sum(s["gc"] * (s["length"] - s["ns"]) for s in self.g.seqs) / max(1, sum(s["length"] - s["ns"] for s in self.g.seqs)), 4),
                "ns": sum(s["ns"] for s in self.g.seqs)},
                "now": self._summary(),
                "tracks": [{k: t[k] for k in ("id", "name", "group", "kind", "file")} for t in tr["items"]],
                "genes": genes["info"] if genes else None, "coverage_track": sig["name"] if sig else None, "coverage_id": sig["id"] if sig else None,
                "warnings": tr["warnings"], "gap": int(self.params.get("gap_length") or 100),
                "output_name": self.params.get("output_name") or "genome_edited", "telomeres": TELOMERES}

    def contigs(self, q: str = "", offset: int = 0, n: int = 500):
        """The sequences in their current order (a page of them), and points for the overview chart. Genes come from the
        gene annotation; coverage from the first signal track."""
        self._need()
        genes, sig = self._first("genes"), self._first("signal")
        rows = []
        for i, s in enumerate(self.lay["seqs"]):
            st = self._stats(s)
            cov = [self._signal_mean(sig["data"], p["contig"]) for p in s["parts"]] if sig else []
            cov = [c for c in cov if c is not None]
            rows.append({"index": i, "name": s["name"], "hidden": s["hidden"], **st,
                         "parts": [{"contig": p["contig"], "rev": p["rev"], "gap": p["gap"]} for p in s["parts"]],
                         "genes": sum(len(genes["data"][p["contig"]].items) for p in s["parts"] if p["contig"] in genes["data"]) if genes else None,
                         "coverage": round(sum(cov) / len(cov), 2) if cov else None})
        q = (q or "").strip().lower()
        hits = [r for r in rows if not q or q in r["name"].lower() or any(q in p["contig"].lower() for p in r["parts"])]
        top = sorted(rows, key=lambda r: -r["length"])[:3000]
        return {"total": len(rows), "matches": len(hits), "rows": hits[int(offset):int(offset) + int(n)], "summary": self._summary(),
                "coverage_track": sig["name"] if sig else None,
                "points": [{k: r[k] for k in ("name", "length", "gc", "coverage", "hidden")} for r in top]}

    # ---------------------------------------------------------------- edits
    def _edit(self, method: str, args: dict, action: str, **details):
        self._need()
        lay = L.apply(self.lay, self._lengths(), method, args)
        return self._save(lay, method, args, action, **details)

    def rename(self, name: str, new: str):
        return self._edit("rename", {"name": name, "new": new}, "renamed a sequence", old=name, new=new.strip())

    def rename_many(self, names: dict):
        return self._edit("rename_many", {"names": names}, "renamed sequences", count=len(names))

    def reverse(self, name: str):
        return self._edit("reverse", {"name": name}, "reverse-complemented a sequence", name=name)

    def hide(self, names: list[str], hidden: bool = True):
        return self._edit("hide", {"names": list(names), "hidden": bool(hidden)}, "left out sequences" if hidden else "put sequences back",
                          names=list(names)[:50], count=len(names))

    def hide_shorter(self, min_length: int):
        if int(min_length) < 0:
            raise ValueError("The length can't be negative.")
        return self._edit("hide_shorter", {"min_length": int(min_length)}, "left out short sequences", shorter_than=int(min_length))

    def sort(self, by: str = "length"):
        out = self._edit("sort", {"by": by}, "ordered the sequences", by=by)
        self.state["order"] = by
        self._save_state()
        return out

    def move(self, name: str, index: int):
        out = self._edit("move", {"name": name, "index": int(index)}, "moved a sequence", name=name, to=int(index) + 1)
        self.state["order"] = "by hand"
        self._save_state()
        return out

    def join(self, names: list[str], name: str, gap: int | None = None):
        gap = int(self.params.get("gap_length") or 100) if gap is None else int(gap)
        return self._edit("join", {"names": list(names), "name": name, "gap": gap}, "joined sequences into a scaffold",
                          parts=list(names), name=name.strip(), gap=gap)

    def split(self, name: str):
        return self._edit("split", {"name": name}, "split a scaffold into its contigs", name=name)

    def undo(self):
        self._need()
        if not self.state["edits"]:
            raise ValueError("Nothing to undo.")
        last = self.state["edits"].pop()
        self.lay = self._replay(self.state["edits"])
        self._matches = None
        self.layout_path.write_text(json.dumps(self.lay))
        self._record("undid an edit", edit=last[0])
        return self._summary()

    def reset(self):
        self._need()
        self.state["edits"] = []
        self.lay = self.start
        self._matches = None
        self.layout_path.write_text(json.dumps(self.lay))
        self.state.pop("order", None)
        self._record("undid every edit")
        return self._summary()

    # ---------------------------------------------------------------- export
    def export(self, name: str | None = None):
        """Write the edited genome and everything that goes with it into results/."""
        self._need()
        name = (name or self.params.get("output_name") or "genome_edited").strip()
        if not OUT_NAME.match(name):
            raise ValueError("Use letters, numbers, dots, dashes and underscores for the file name (no spaces).")
        res = self.dir / "results"
        lengths = self._lengths()
        kept = [s for s in self.lay["seqs"] if not s["hidden"]]
        if not kept:
            raise ValueError("Every sequence is left out; put at least one back before exporting.")
        files = []
        # The genome.
        with open(res / f"{name}.fa", "w") as fh:
            for s in kept:
                fh.write(f">{s['name']}\n")
                n, x = L.length(s, lengths), 0
                while x < n:
                    chunk = self._bases(s, x, min(n, x + LINE * 20000))
                    for i in range(0, len(chunk), LINE):
                        fh.write(chunk[i:i + LINE] + "\n")
                    x += len(chunk)
        files.append(f"{name}.fa")
        # How it was built (AGP 2.1): each part a W line, each gap an N line.
        with open(res / f"{name}.agp", "w") as fh:
            fh.write("##agp-version\t2.1\n# Made by Everyome's genome viewer from " + self.path.name + "\n")
            for s in kept:
                k = 0
                for p in L.placed(s, lengths):
                    if p["gap"]:
                        k += 1
                        fh.write(f"{s['name']}\t{p['start'] - p['gap'] + 1}\t{p['start']}\t{k}\tN\t{p['gap']}\tscaffold\tyes\tunspecified\n")
                    k += 1
                    fh.write(f"{s['name']}\t{p['start'] + 1}\t{p['end']}\t{k}\tW\t{p['contig']}\t1\t{p['end'] - p['start']}\t{'-' if p['rev'] else '+'}\n")
        files.append(f"{name}.agp")
        # Old and new names, including what was left out.
        with open(res / f"{name}_names.tsv", "w") as fh:
            fh.write("new_name\tinput_name\torientation\tstart\tend\tlength\tstatus\n")
            for s in self.lay["seqs"]:
                for p in L.placed(s, lengths):
                    fh.write(f"{s['name'] if not s['hidden'] else ''}\t{p['contig']}\t{'-' if p['rev'] else '+'}\t{p['start'] + 1}\t{p['end']}\t{p['end'] - p['start']}\t"
                             f"{'left out' if s['hidden'] else 'kept'}\n")
        files.append(f"{name}_names.tsv")
        # Genes and every text regions track, moved onto the new sequences; tracks that can't be moved are listed.
        w = L.where(self.lay, lengths)
        lifted, not_moved, used = {}, [], set()
        for t in self._tr()["items"]:
            src = Path(t["path"])
            if t["kind"] == "genes":
                ext = "gtf" if re.search(r"\.gtf(\.gz)?$", src.name, re.I) else "gff3"
                out = f"{name}.{ext}" if "genes" not in used else f"{name}_{_slug(t['name'])}.{ext}"
                used.add("genes")
                lifted[t["name"]] = self._lift_gff(src, res / out, w, ext == "gff3", kept, lengths)
                files.append(out)
            elif t["kind"] == "regions" and not isinstance(t["data"], BigBed):
                m = PEAK.search(src.name)
                ext = m.group(1) if m else "bed"
                out = f"{name}_{_slug(t['name'])}.{ext}"
                lifted[t["name"]] = self._lift_bed(src, res / out, w, peaks=bool(m))
                files.append(out)
            else:
                not_moved.append(t["name"])
        if self.state.get("bookmarks"):
            self._write_bookmarks(res / f"{name}_bookmarks.bed")
            files.append(f"{name}_bookmarks.bed")
        ch = L.changes(self.start, self.lay, lengths)
        self.state["step"] = "exported"
        self._record("exported the edited genome", files=files, name=name, order=self.state.get("order", "input"), **ch, lifted=lifted,
                     not_moved=not_moved, bookmarks=len(self.state.get("bookmarks", [])), input_file=self.path.name)
        return {"files": files, "changes": ch, "lifted": lifted, "not_moved": not_moved}

    def _lift_gff(self, src: Path, dst: Path, w: dict, gff3: bool, kept: list, lengths: dict) -> dict:
        kept_n = dropped = 0
        with _open_text(src) as fh, open(dst, "w") as out:
            out.write("##gff-version 3\n" if gff3 else "")
            if gff3:
                for s in kept:
                    out.write(f"##sequence-region {s['name']} 1 {L.length(s, lengths)}\n")
            for line in fh:
                if line.startswith("##FASTA"):
                    break
                if line.startswith("#"):
                    if not line.startswith(("##gff-version", "##sequence-region")):
                        out.write(line)
                    continue
                f = line.rstrip("\n").split("\t")
                if len(f) < 9 or f[0] not in w or w[f[0]][4]:
                    dropped += 1 if len(f) >= 9 else 0
                    continue
                a, b, strand = L.lift(w[f[0]], int(f[3]) - 1, int(f[4]), f[6])
                f[0], f[3], f[4], f[6] = w[f[0]][0], str(a + 1), str(b), strand
                out.write("\t".join(f) + "\n")
                kept_n += 1
        return {"kept": kept_n, "dropped": dropped}

    def _lift_bed(self, src: Path, dst: Path, w: dict, peaks: bool = False) -> dict:
        kept_n = dropped = 0
        with _open_text(src) as fh, open(dst, "w") as out:
            for line in fh:
                if not line.strip() or line.startswith(("#", "track", "browser")):
                    out.write(line)
                    continue
                f = line.rstrip("\n").split("\t")
                if len(f) < 3 or f[0] not in w or w[f[0]][4] or not f[1].isdigit():
                    dropped += 1
                    continue
                ww = w[f[0]]
                a, b, strand = L.lift(ww, int(f[1]), int(f[2]), f[5] if len(f) > 5 else ".")
                n = int(f[2]) - int(f[1])
                f[0], f[1], f[2] = ww[0], str(a), str(b)
                if len(f) > 5:
                    f[5] = strand
                if peaks:
                    # Intent: a MACS summit is an offset from the peak's start; a flipped peak counts it from the other end.
                    if len(f) >= 10 and f[9].isdigit() and ww[3]:
                        f[9] = str(n - 1 - int(f[9]))
                else:
                    if len(f) > 7 and f[6].isdigit() and f[7].isdigit():      # thickStart/thickEnd move with the region
                        ta, tb, _ = L.lift(ww, int(f[6]), int(f[7]))
                        f[6], f[7] = str(ta), str(tb)
                    if len(f) >= 12 and ww[3]:
                        # Intent: blocks (exons) are listed left to right, so a flipped region lists them the other way round.
                        sizes = [int(x) for x in f[10].strip(",").split(",") if x]
                        starts = [int(x) for x in f[11].strip(",").split(",") if x]
                        pairs = sorted((n - (st + sz), sz) for st, sz in zip(starts, sizes))
                        f[10] = ",".join(str(sz) for _, sz in pairs) + ","
                        f[11] = ",".join(str(st) for st, _ in pairs) + ","
                out.write("\t".join(f) + "\n")
                kept_n += 1
        return {"kept": kept_n, "dropped": dropped}

    def files(self):
        d = self.dir / "results"
        return [{"name": p.name, "size": p.stat().st_size} for p in sorted(d.iterdir()) if p.is_file()]


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "track"
