"""Tracks drawn along the genome: genes (GFF3 or GTF), regions (BED, MACS peaks, bigBed), signal (bigWig, bedGraph or
BAM coverage) and variants (VCF).

Every track is read in the genome's own coordinates (0-based, end excluded) and on its own sequence names; the
engine maps them onto the edited layout (renamed, flipped, joined) when it draws or exports them.

bigWig, bigBed, bedGraph and VCF are read in pure Python (struct and zlib), so no extra package is needed. BAM coverage needs
pysam (pip install "everyome[genome]") and the BAM's index (.bai or .csi) next to it.
"""
from __future__ import annotations

import bisect
import gzip
import re
import struct
import zlib
from pathlib import Path


def _open_text(path: Path):
    return gzip.open(path, "rt") if str(path).endswith(".gz") else open(path)


class Intervals:
    """Features on one sequence, sorted by start, for quick look-up of everything overlapping a window."""

    def __init__(self, items: list[dict]):
        self.items = sorted(items, key=lambda f: f["start"])
        self.starts = [f["start"] for f in self.items]
        self.longest = max((f["end"] - f["start"] for f in self.items), default=0)

    def overlap(self, start: int, end: int) -> list[dict]:
        hi = bisect.bisect_left(self.starts, end)
        lo = bisect.bisect_left(self.starts, start - self.longest)
        return [f for f in self.items[lo:hi] if f["end"] > start]

    def count(self, start: int, end: int) -> int:
        return len(self.overlap(start, end))


# ---------------------------------------------------------------------------------------------------- genes
def _attrs(text: str, gtf: bool) -> dict:
    if gtf:
        return {m.group(1): m.group(2) for m in re.finditer(r'(\S+)\s+"([^"]*)"', text)}
    out = {}
    for kv in text.split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k.strip()] = v.strip()
    return out


RNA_KINDS = ("mRNA", "transcript", "ncRNA", "rRNA", "tRNA", "lnc_RNA", "snRNA", "snoRNA", "miRNA")
# Lines that describe a whole sequence rather than a feature on it.
WHOLE_SEQUENCE = ("region", "chromosome", "scaffold", "contig", "supercontig", "sequence_assembly")


def _loose(f: list, a: dict, kind: str, start: int, end: int) -> dict:
    """A feature with no gene above it, drawn as one block. RepeatMasker names it in Target "Motif:<family>"."""
    m = re.search(r'Motif:([^"\s]+)', f[8])
    name = a.get("Name") or (m.group(1) if m else "") or a.get("ID", "")
    return {"id": a.get("ID") or name or kind, "seq": f[0], "start": start, "end": end, "strand": f[6], "name": name,
            "type": kind, "product": a.get("product", ""), "exons": [(start, end)], "cds": [], "_tx": None}


def read_genes(path: Path) -> tuple[dict[str, Intervals], dict]:
    """Genes per sequence, each with its exons and coding parts (from the gene's first transcript), and a summary.

    GFF3 genes are linked to transcripts by Parent and transcripts to exons and CDS the same way; GTF uses gene_id
    and transcript_id. A file with only CDS lines (some bacterial annotations) gives one gene per CDS. An RNA with
    no parent gene is drawn as its own gene; a file with no genes at all (RepeatMasker GFF, motif or region lists)
    draws each feature as a block.
    """
    gtf = bool(re.search(r"\.gtf(\.gz)?$", str(path), re.I))
    genes, tx_gene, tx_parts, cds_only, types, loose = {}, {}, {}, [], {}, []
    with _open_text(path) as fh:
        for line in fh:
            if line.startswith("##FASTA"):
                break
            if line.startswith("#") or not line.strip():
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 9 or not f[3].isdigit() or not f[4].isdigit():
                continue
            kind, a = f[2], _attrs(f[8], gtf)
            types[kind] = types.get(kind, 0) + 1
            start, end = int(f[3]) - 1, int(f[4])
            if gtf:
                gid, tid = a.get("gene_id", ""), a.get("transcript_id", "")
                if kind == "gene" or (gid and gid not in genes and kind in ("transcript", "exon", "CDS")):
                    g = genes.setdefault(gid, {"id": gid, "seq": f[0], "start": start, "end": end, "strand": f[6], "name": a.get("gene_name", ""),
                                               "type": a.get("gene_biotype") or a.get("gene_type", ""), "exons": [], "cds": [], "_tx": None})
                    g["start"], g["end"] = min(g["start"], start), max(g["end"], end)
                if tid and kind in ("exon", "CDS"):
                    tx_gene[tid] = gid
                    tx_parts.setdefault(tid, {"exons": [], "cds": []})["exons" if kind == "exon" else "cds"].append((start, end))
                continue
            fid = a.get("ID", "")
            parents = [p for p in a.get("Parent", "").split(",") if p]
            if kind in RNA_KINDS and not parents:
                # Intent: an RNA with no gene above it (tRNAscan-SE, Infernal, some merged files) is its own gene.
                genes[fid or f"{kind}{len(genes) + 1}"] = _loose(f, a, kind, start, end)
                if fid:
                    tx_gene[fid] = fid
                    tx_parts.setdefault(fid, {"exons": [], "cds": []})
            elif kind in ("gene", "pseudogene", "ncRNA_gene"):
                genes[fid] = {"id": fid, "seq": f[0], "start": start, "end": end, "strand": f[6], "name": a.get("Name") or a.get("gene", ""),
                              "type": a.get("biotype") or a.get("gene_biotype", ""), "product": a.get("product", ""), "exons": [], "cds": [], "_tx": None}
            elif kind in RNA_KINDS:
                tx_gene[fid] = parents[0]
                tx_parts.setdefault(fid, {"exons": [], "cds": []})
                if a.get("product") and parents[0] in genes and not genes[parents[0]].get("product"):
                    genes[parents[0]]["product"] = a["product"]
            elif kind in ("exon", "CDS"):
                for p in parents:
                    tx_parts.setdefault(p, {"exons": [], "cds": []})["exons" if kind == "exon" else "cds"].append((start, end))
                if kind == "CDS":
                    cds_only.append({"id": a.get("ID") or a.get("locus_tag") or a.get("Name", ""), "seq": f[0], "start": start, "end": end, "strand": f[6],
                                     "name": a.get("Name") or a.get("gene", ""), "product": a.get("product", ""), "parents": parents})
            elif not parents and kind not in WHOLE_SEQUENCE:
                loose.append(_loose(f, a, kind, start, end))
    # Intent: draw each gene's first transcript; a CDS whose parent is the gene itself (some annotations skip mRNA) counts too.
    for tid, parts in tx_parts.items():
        gid = tx_gene.get(tid, tid)
        g = genes.get(gid)
        if g is not None and g["_tx"] is None and (parts["exons"] or parts["cds"]):
            g["_tx"] = tid
            g["exons"] = sorted(parts["exons"]) or sorted(parts["cds"])
            g["cds"] = sorted(parts["cds"])
    if not genes:
        for c in cds_only:
            genes[c["id"] or f"cds{len(genes) + 1}"] = {**c, "type": "CDS", "exons": [(c["start"], c["end"])], "cds": [(c["start"], c["end"])], "_tx": None}
    if not genes:
        # Intent: a file of plain features (RepeatMasker, motif hits, regions) draws each one as a block, not "none here".
        for i, g in enumerate(loose):
            genes[f"{g['id']}\t{i}"] = g
    by_seq: dict[str, list] = {}
    for g in genes.values():
        g.pop("_tx", None); g.pop("parents", None)
        g.setdefault("product", "")
        by_seq.setdefault(g["seq"], []).append(g)
    return {s: Intervals(v) for s, v in by_seq.items()}, {"features": types, "genes": len(genes), "format": "GTF" if gtf else "GFF3"}


# ---------------------------------------------------------------------------------------------------- regions
PEAK = re.compile(r"\.(narrowPeak|broadPeak|gappedPeak)(\.gz)?$", re.I)


def read_bed(path: Path) -> dict[str, Intervals]:
    """BED (3 to 12 columns), or MACS peaks (narrowPeak, broadPeak): signal, p and q values, and the summit if given."""
    peaks = bool(PEAK.search(str(path)))
    by_seq: dict[str, list] = {}
    with _open_text(path) as fh:
        for i, line in enumerate(fh):
            if not line.strip() or line.startswith(("#", "track", "browser")):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 3:
                f = line.split()
            if len(f) < 3 or not f[1].isdigit() or not f[2].isdigit():
                continue
            item = {"seq": f[0], "start": int(f[1]), "end": int(f[2]), "name": f[3] if len(f) > 3 and f[3] != "." else "",
                    "score": f[4] if len(f) > 4 else "", "strand": f[5] if len(f) > 5 and f[5] in "+-" else ".", "line": i}
            if peaks and len(f) >= 9:
                try:
                    item["signal"], item["p"], item["q"] = float(f[6]), float(f[7]), float(f[8])
                    if len(f) >= 10 and f[9].lstrip("-").isdigit() and int(f[9]) >= 0:
                        item["summit"] = int(f[1]) + int(f[9])
                except ValueError:
                    pass
            by_seq.setdefault(f[0], []).append(item)
    return {s: Intervals(v) for s, v in by_seq.items()}


# ---------------------------------------------------------------------------------------------------- variants
class Variants:
    """A VCF (plain or gzipped/bgzipped), held in memory: each variant with its type and every sample's genotype.

    Genotypes are stored as one character per sample: 0 same as the reference, 1 one copy of the variant, 2 two copies
    (or more), . unknown. Multi-allelic sites count any non-reference allele as the variant.
    """

    def __init__(self, path: Path, limit: int = 2_000_000):
        self.samples, by_seq, n = [], {}, 0
        with _open_text(path) as fh:
            for line in fh:
                if line.startswith("##"):
                    continue
                if line.startswith("#"):
                    self.samples = line.rstrip("\n").split("\t")[9:]
                    continue
                f = line.rstrip("\n").split("\t")
                if len(f) < 8 or not f[1].isdigit():
                    continue
                n += 1
                if n > limit:
                    raise ValueError(f"{path.name} has more than {limit:,} variants; filter it (for example to PASS) before viewing.")
                pos, ref, alts = int(f[1]) - 1, f[3], [a for a in f[4].split(",") if a not in (".", "*", "<*>", "<NON_REF>")]
                kind = ("SNV" if all(len(a) == 1 for a in alts) and len(ref) == 1 else
                        "indel" if all(not a.startswith("<") for a in alts) else "other") if alts else "ref"
                gts = ""
                if len(f) > 9:
                    key = f[8].split(":")
                    gi = key.index("GT") if "GT" in key else None
                    for col in f[9:]:
                        if gi is None:
                            gts += "."; continue
                        gt = col.split(":")[gi] if col else "."
                        alleles = [a for a in re.split(r"[/|]", gt) if a not in (".", "")]
                        gts += "." if not alleles else str(min(2, sum(1 for a in alleles if a != "0")) if len(alleles) > 1 else (2 if alleles[0] != "0" else 0))
                by_seq.setdefault(f[0], []).append({"seq": f[0], "start": pos, "end": pos + max(1, len(ref)), "id": f[2] if f[2] != "." else "",
                                                     "ref": ref, "alt": ",".join(alts) or ".", "qual": f[5], "filter": f[6], "kind": kind, "gts": gts})
        self.data = {s: Intervals(v) for s, v in by_seq.items()}
        self.count = n


# ---------------------------------------------------------------------------------------------------- bigWig and bigBed
class BBI:
    """The file layout bigWig and bigBed share (Kent et al. 2010): header, zoom levels, sequence tree and R-tree index."""
    MAGIC = 0
    WHAT = "BBI"

    def __init__(self, path: Path):
        self.fh = open(path, "rb")
        head = self.fh.read(64)
        if struct.unpack("<I", head[:4])[0] == self.MAGIC:
            self.e = "<"
        elif struct.unpack(">I", head[:4])[0] == self.MAGIC:
            self.e = ">"
        else:
            raise ValueError(f"{path.name} is not a {self.WHAT} file.")
        (_, _, zooms, chrom_tree, _full_data, full_index, _, _, _, _summary, self.unzip) = struct.unpack(self.e + "IHHQQQHHQQI", head[:56])
        self.zooms = []
        for i in range(zooms):
            red, _, data, index = struct.unpack(self.e + "IIQQ", self.fh.read(24))
            self.zooms.append((red, index))
        self.full_index = full_index
        self.chroms = self._chroms(chrom_tree)          # name -> (id, size)
        self.names = {v[0]: k for k, v in self.chroms.items()}

    def _read(self, off: int, n: int) -> bytes:
        self.fh.seek(off)
        return self.fh.read(n)

    def _chroms(self, off: int) -> dict:
        magic, block, key, val, count, _ = struct.unpack(self.e + "IIIIQQ", self._read(off, 32))
        out = {}

        def node(o):
            leaf, _, n = struct.unpack(self.e + "BBH", self._read(o, 4))
            o += 4
            for _ in range(n):
                k = self._read(o, key).rstrip(b"\0").decode(); o += key
                if leaf:
                    cid, size = struct.unpack(self.e + "II", self._read(o, 8)); o += 8
                    out[k] = (cid, size)
                else:
                    child, = struct.unpack(self.e + "Q", self._read(o, 8)); o += 8
                    node(child)
        node(off + 32)
        return out

    def _blocks(self, index: int, cid: int, start: int, end: int) -> list[tuple[int, int]]:
        """(offset, size) of every data block that overlaps the window, from the R-tree."""
        out = []

        def node(o):
            leaf, _, n = struct.unpack(self.e + "BBH", self._read(o, 4))
            o += 4
            for _ in range(n):
                if leaf:
                    sc, sb, ec, eb, off, size = struct.unpack(self.e + "IIIIQQ", self._read(o, 32)); o += 32
                else:
                    sc, sb, ec, eb, off = struct.unpack(self.e + "IIIIQ", self._read(o, 24)); o += 24
                if (sc, sb) < (cid, end) and (ec, eb) > (cid, start):
                    out.append((off, size)) if leaf else node(off)
        node(index + 48)
        return out

    def _data(self, off: int, size: int) -> bytes:
        raw = self._read(off, size)
        return zlib.decompress(raw) if self.unzip else raw

    def _zoom_records(self, cid: int, start: int, end: int, bin_width: float):
        """(start, end, sum, bases covered) from the coarsest zoom level that is still finer than half a bin, if any."""
        zoom = max((z for z in self.zooms if z[0] <= bin_width / 2), default=None, key=lambda z: z[0])
        if not zoom:
            return None
        out = []
        for off, size in self._blocks(zoom[1], cid, start, end):
            d = self._data(off, size)
            for i in range(0, len(d) - 31, 32):
                c, s, e, valid, _mn, _mx, total, _sq = struct.unpack(self.e + "IIIIffff", d[i:i + 32])
                if c == cid and e > start and s < end:
                    out.append((s, e, total, valid))
        return out

    @staticmethod
    def _share(records, start: int, end: int, n: int):
        """Share (start, end, sum, bases) records out between n equal bins; returns per-bin sums and bases."""
        width = (end - start) / n
        tot, cov = [0.0] * n, [0.0] * n
        for s, e, total, valid in records:
            span = e - s
            a, b = max(s, start), min(e, end)
            i = int((a - start) / width)
            while i < n and start + i * width < b:
                lo, hi = max(a, start + i * width), min(b, start + (i + 1) * width)
                if hi > lo:
                    frac = (hi - lo) / span
                    tot[i] += total * frac; cov[i] += valid * frac
                i += 1
        return tot, cov

    def close(self):
        self.fh.close()


class BigWig(BBI):
    """A minimal bigWig reader. bins() averages over the bases that have a value, as pyBigWig and UCSC do; zoom levels
    (summaries made when the file was written) are used for wide windows, so zoomed-out views stay fast."""
    MAGIC = 0x888FFC26
    WHAT = "bigWig"

    def _records(self, cid: int, start: int, end: int, bin_width: float):
        z = self._zoom_records(cid, start, end, bin_width)
        if z is not None:
            yield from z
            return
        for off, size in self._blocks(self.full_index, cid, start, end):
            d = self._data(off, size)
            c, cs, ce, step, span, kind, _, n = struct.unpack(self.e + "IIIIIBBH", d[:24])
            if c != cid:
                continue
            for i in range(n):
                if kind == 1:
                    s, e, v = struct.unpack_from(self.e + "IIf", d, 24 + 12 * i)
                elif kind == 2:
                    s, v = struct.unpack_from(self.e + "If", d, 24 + 8 * i); e = s + span
                else:
                    v, = struct.unpack_from(self.e + "f", d, 24 + 4 * i); s = cs + i * step; e = s + span
                if e > start and s < end:
                    yield s, e, v * (e - s), e - s

    def bins(self, seq: str, start: int, end: int, n: int) -> list[float | None]:
        """Mean value in each of n equal bins between start and end (None where nothing was measured)."""
        if seq not in self.chroms or end <= start or n <= 0:
            return [None] * max(n, 0)
        cid = self.chroms[seq][0]
        tot, cov = self._share(self._records(cid, start, end, (end - start) / n), start, end, n)
        return [tot[i] / cov[i] if cov[i] > 0 else None for i in range(n)]


class BigBed(BBI):
    """A minimal bigBed reader: the regions in a window (as BED fields), or, zoomed far out, how much of each bin they cover."""
    MAGIC = 0x8789F2EB
    WHAT = "bigBed"

    def overlap_seq(self, seq: str, start: int, end: int, cap: int = 10 ** 9) -> list[dict] | None:
        """Regions overlapping the window; None if there are more than cap (draw a density instead)."""
        if seq not in self.chroms:
            return []
        cid, out = self.chroms[seq][0], []
        for off, size in self._blocks(self.full_index, cid, start, end):
            d, i = self._data(off, size), 0
            while i + 12 <= len(d):
                c, s, e = struct.unpack_from(self.e + "III", d, i)
                j = d.index(b"\0", i + 12)
                rest = d[i + 12:j].decode(errors="replace").split("\t")
                i = j + 1
                if c == cid and e > start and s < end:
                    item = {"seq": seq, "start": s, "end": e, "name": rest[0] if rest and rest[0] != "." else "",
                            "score": rest[1] if len(rest) > 1 else "", "strand": rest[2] if len(rest) > 2 and rest[2] in "+-" else "."}
                    if len(rest) >= 6:          # narrowPeak-style bigBed: signal, p, q, summit
                        try:
                            item["signal"] = float(rest[3])
                            if len(rest) >= 7 and int(rest[6]) >= 0:
                                item["summit"] = s + int(rest[6])
                        except ValueError:
                            pass
                    out.append(item)
                    if len(out) > cap:
                        return None
        return out

    def density(self, seq: str, start: int, end: int, n: int) -> list[float]:
        """Share of each bin covered by regions (from a zoom level when one fits, otherwise from the regions)."""
        if seq not in self.chroms:
            return [0.0] * n
        cid, width = self.chroms[seq][0], (end - start) / n
        recs = self._zoom_records(cid, start, end, width)
        if recs is None:
            recs = [(r["start"], r["end"], 0.0, r["end"] - r["start"]) for r in self.overlap_seq(seq, start, end)]
        _, cov = self._share(recs, start, end, n)
        return [min(1.0, c / width) for c in cov]


class BedGraph:
    """Coverage from a bedGraph (seq, start, end, value), held in memory with running sums for quick windows."""

    def __init__(self, path: Path):
        raw: dict[str, list] = {}
        with _open_text(path) as fh:
            for line in fh:
                if not line.strip() or line.startswith(("#", "track", "browser")):
                    continue
                f = line.split()
                if len(f) >= 4:
                    try:
                        raw.setdefault(f[0], []).append((int(f[1]), int(f[2]), float(f[3])))
                    except ValueError:
                        continue
        self.data = {}
        for s, rows in raw.items():
            rows.sort()
            self.data[s] = ([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows])
        self.chroms = {s: (i, max(v[1])) for i, (s, v) in enumerate(self.data.items())}

    def bins(self, seq: str, start: int, end: int, n: int) -> list[float | None]:
        if seq not in self.data or end <= start or n <= 0:
            return [None] * max(n, 0)
        st, en, val = self.data[seq]
        width = (end - start) / n
        tot, cov = [0.0] * n, [0.0] * n
        i = max(0, bisect.bisect_right(st, start) - 1)
        while i < len(st) and st[i] < end:
            a, b = max(st[i], start), min(en[i], end)
            k = int((a - start) / width)
            while b > a and k < n and start + k * width < b:
                lo, hi = max(a, start + k * width), min(b, start + (k + 1) * width)
                if hi > lo:
                    tot[k] += val[i] * (hi - lo); cov[k] += hi - lo
                k += 1
            i += 1
        return [tot[k] / cov[k] if cov[k] > 0 else None for k in range(n)]

    def close(self):
        pass


class Bam:
    """Read depth from a sorted, indexed BAM (needs pysam). Exact depth for narrow windows; for wide ones, reads
    starting in each bin times the typical read length, divided by the bin width (close to the mean depth)."""

    def __init__(self, path: Path):
        try:
            import pysam
        except ImportError:
            raise ValueError('Coverage from a BAM file needs pysam: pip install "everyome[genome]". bigWig and bedGraph files work without it.')
        self.bam = pysam.AlignmentFile(str(path), "rb")
        if not self.bam.has_index():
            raise ValueError(f"{path.name} has no index. Make one with: samtools index {path.name}")
        self.chroms = {s: (i, n) for i, (s, n) in enumerate(zip(self.bam.references, self.bam.lengths))}
        lengths = [r.query_length or r.reference_length or 0 for _, r in zip(range(2000), self.bam.fetch(until_eof=True))]
        self.read_length = (sum(lengths) / len(lengths)) if lengths else 100

    def bins(self, seq: str, start: int, end: int, n: int) -> list[float | None]:
        if seq not in self.chroms or end <= start or n <= 0:
            return [None] * max(n, 0)
        width = (end - start) / n
        if end - start <= 20000:
            acgt = self.bam.count_coverage(seq, start, end, quality_threshold=0)
            depth = [sum(x) for x in zip(*acgt)]
            return [sum(depth[int(i * width):max(int(i * width) + 1, int((i + 1) * width))]) / max(1, int((i + 1) * width) - int(i * width)) for i in range(n)]
        counts = [0] * n
        for r in self.bam.fetch(seq, start, end):
            k = int((r.reference_start - start) / width)
            if 0 <= k < n:
                counts[k] += 1
        return [c * self.read_length / width for c in counts]

    def close(self):
        self.bam.close()


def _magic(path: Path) -> set:
    head = open(path, "rb").read(4)
    return {struct.unpack("<I", head)[0], struct.unpack(">I", head)[0]} if len(head) == 4 else set()


def open_coverage(path: Path):
    """The right reader for a signal file, chosen by its first bytes (bigWig) or its name (BAM), or else read as bedGraph."""
    if BigWig.MAGIC in _magic(path):
        return BigWig(path)
    if str(path).lower().endswith((".bam", ".cram")):
        return Bam(path)
    return BedGraph(path)


SIGNAL = re.compile(r"\.(bw|bigwig|bedgraph|bg|bdg|bam|cram)(\.gz)?$", re.I)
REGIONS = re.compile(r"\.(bed|narrowpeak|broadpeak|gappedpeak|bb|bigbed)(\.gz)?$", re.I)
GENES = re.compile(r"\.(gff3?|gtf)(\.gz)?$", re.I)
VARIANTS = re.compile(r"\.vcf(\.gz|\.bgz)?$", re.I)


def kind_of(path: Path) -> str | None:
    """What a file draws as, from its name (and, for bigWig/bigBed, its first bytes): signal, regions, genes or variants."""
    name = str(path)
    if path.exists() and path.is_file():
        m = _magic(path)
        if BigWig.MAGIC in m:
            return "signal"
        if BigBed.MAGIC in m:
            return "regions"
    for kind, rx in (("signal", SIGNAL), ("regions", REGIONS), ("genes", GENES), ("variants", VARIANTS)):
        if rx.search(name):
            return kind
    return None


def open_track(path: Path, kind: str):
    """Read or open one track file; regions come back as {seq: Intervals} or a BigBed reader."""
    if kind == "genes":
        return read_genes(path)
    if kind == "regions":
        return BigBed(path) if BigBed.MAGIC in _magic(path) else read_bed(path)
    if kind == "variants":
        return Variants(path)
    if kind == "signal":
        return open_coverage(path)
    raise ValueError(f"Don't know how to draw {path.name}.")
