"""Example data for the genome viewer: a made-up draft assembly with things worth finding and fixing, and tracks to
draw on it.

A small eukaryote-like genome (three chromosomes, each with telomere repeats at both ends) is cut into contigs at known
places. Some contigs are written reverse-complemented and in shuffled order, as an assembler would; there are small
fragments, a mitochondrion-like contig (low GC, very high coverage) and a bacterial contaminant (high GC, low coverage).
One contig has a stretch where read coverage collapses (as at a misassembly) and one where it doubles and more (as over
a collapsed repeat).

Tracks, in tracks/: read coverage (bigWig), ATAC-seq-like signal for two control and two treated libraries (bigWig),
their peaks (narrowPeak, some stronger in treated), repeats (BED) and variants in four samples (VCF). Genes (GFF3)
sit next to the genome.

The answer is known: chr2 is contigs ctg_04 (flipped), ctg_09 and ctg_02 in that order, and so on (see TRUTH).
"""
from __future__ import annotations

import gzip
import math
import random
import struct
import zlib
from pathlib import Path

from .genome import revcomp

# chromosome -> contigs, in order, as (contig name, length, written reversed in the FASTA)
TRUTH = {
    "chr1": [("ctg_01", 420_000, False), ("ctg_07", 260_000, True), ("ctg_03", 330_000, False)],
    "chr2": [("ctg_04", 300_000, True), ("ctg_09", 180_000, False), ("ctg_02", 360_000, False)],
    "chr3": [("ctg_05", 290_000, False), ("ctg_06", 240_000, True)],
}
EXTRA = [("ctg_08", 16_500, 0.24, 900.0, "mitochondrion-like: low GC, many copies"),
         ("ctg_10", 85_000, 0.67, 4.0, "bacterial contaminant: high GC, low coverage")]
FRAGMENTS = 14                      # short leftovers (1-4 kb)
DEPTH = 30.0
TELOMERE = "TTAGGG"
TELO_COPIES = 300
DROP = ("ctg_03", 150_000, 153_000)          # coverage falls to almost nothing here
SPIKE = ("ctg_05", 200_000, 204_000)         # and rises about four-fold here
SAMPLES = ["control_1", "control_2", "treated_1", "treated_2"]


def _dna(rng: random.Random, n: int, gc: float) -> str:
    a = (1 - gc) / 2
    return "".join(rng.choices("ACGT", weights=(a, gc / 2, gc / 2, a), k=n))


# ---------------------------------------------------------------------------------------------------- bigWig and bigBed
def _bbi(path: Path, magic: int, chroms: dict[str, int], full: list, zrows: dict, zoom: int, field_count: int = 0, summary: tuple = (0, 0.0, 0.0, 0.0, 0.0)):
    """Write a bigWig or bigBed: one zoom level, one-leaf sequence tree and R-trees (enough for a few thousand blocks;
    real tools write the same format with deeper trees). full: (chrom id, start, end, compressed block) in order."""
    names = sorted(chroms)
    cid = {n: i for i, n in enumerate(names)}
    key = max(len(n) for n in names)

    def zoom_blocks():
        out = []
        for n in names:
            rows = zrows.get(n, [])
            for i in range(0, len(rows), 512):
                chunk = rows[i:i + 512]
                out.append((cid[n], chunk[0][0], chunk[-1][1], zlib.compress(b"".join(
                    struct.pack("<IIIIffff", cid[n], s, e, t[0], t[1], t[2], t[3], t[4]) for s, e, t in chunk))))
        return out

    def rtree(blks, offsets):
        head = struct.pack("<IIQIIIIQII", 0x2468ACE0, max(1, len(blks)), len(blks), blks[0][0] if blks else 0, blks[0][1] if blks else 0,
                           blks[-1][0] if blks else 0, blks[-1][2] if blks else 0, 0, 1, 0)
        return head + struct.pack("<BBH", 1, 0, len(blks)) + b"".join(struct.pack("<IIIIQQ", c, s, c, e, off, size)
                                                                       for (c, s, e, _), (off, size) in zip(blks, offsets))

    zblk = zoom_blocks()
    buf = bytearray(64 + 24)                                   # header and one zoom header, filled in at the end
    summary_off = len(buf)
    buf += struct.pack("<Qdddd", *summary)
    tree_off = len(buf)
    buf += struct.pack("<IIIIQQ", 0x78CA8C91, len(names), key, 8, len(names), 0)
    buf += struct.pack("<BBH", 1, 0, len(names)) + b"".join(n.encode().ljust(key, b"\0") + struct.pack("<II", cid[n], chroms[n]) for n in names)
    data_off = len(buf)
    buf += struct.pack("<Q", len(full))
    offs = []
    for b in full:
        offs.append((len(buf), len(b[3]))); buf += b[3]
    index_off = len(buf)
    buf += rtree(full, offs)
    zdata_off = len(buf)
    buf += struct.pack("<I", sum(len(r) for r in zrows.values()))    # zoom records count, as the format puts first
    zoffs = []
    for b in zblk:
        zoffs.append((len(buf), len(b[3]))); buf += b[3]
    zindex_off = len(buf)
    buf += rtree(zblk, zoffs)
    unzip = max([len(zlib.decompress(b[3])) for b in full + zblk] + [1])
    buf[0:64] = struct.pack("<IHHQQQHHQQIQ", magic, 4, 1, tree_off, data_off, index_off, field_count, min(field_count, 3), 0, summary_off, unzip, 0)
    buf[64:88] = struct.pack("<IIQQ", zoom, 0, zdata_off, zindex_off)
    path.write_bytes(bytes(buf))


def _zoom(chroms: dict, rows_by: dict, zoom: int, value=lambda r: r[2]):
    out = {}
    for n in sorted(chroms):
        acc = {}
        for r in rows_by.get(n, []):
            s, e, v = r[0], r[1], value(r)
            for b in range(s // zoom, (e - 1) // zoom + 1):
                lo, hi = max(s, b * zoom), min(e, (b + 1) * zoom)
                t = acc.setdefault(b, [0, v, v, 0.0, 0.0])
                t[0] += hi - lo; t[1] = min(t[1], v); t[2] = max(t[2], v); t[3] += v * (hi - lo); t[4] += v * v * (hi - lo)
        out[n] = [(b * zoom, min(chroms[n], (b + 1) * zoom), t) for b, t in sorted(acc.items())]
    return out


def write_bigwig(path: Path, chroms: dict[str, int], values: dict[str, list[tuple[int, int, float]]], zoom: int = 5000):
    """A small but complete bigWig. values: per sequence, (start, end, value) runs in order."""
    cid = {n: i for i, n in enumerate(sorted(chroms))}
    full = []
    for n in sorted(chroms):
        rows = values.get(n, [])
        for i in range(0, len(rows), 512):
            chunk = rows[i:i + 512]
            head = struct.pack("<IIIIIBBH", cid[n], chunk[0][0], chunk[-1][1], 0, 0, 1, 0, len(chunk))
            full.append((cid[n], chunk[0][0], chunk[-1][1], zlib.compress(head + b"".join(struct.pack("<IIf", s, e, v) for s, e, v in chunk))))
    allrows = [r for rows in values.values() for r in rows]
    summary = (sum(e - s for s, e, _ in allrows), min(v for *_, v in allrows), max(v for *_, v in allrows),
               sum(v * (e - s) for s, e, v in allrows), sum(v * v * (e - s) for s, e, v in allrows))
    _bbi(path, 0x888FFC26, chroms, full, _zoom(chroms, values, zoom), zoom, 0, summary)


def write_bigbed(path: Path, chroms: dict[str, int], rows: dict[str, list[tuple]], zoom: int = 20000):
    """A small but complete bigBed. rows: per sequence, (start, end, name, score, strand, ...) in order."""
    cid = {n: i for i, n in enumerate(sorted(chroms))}
    full = []
    for n in sorted(chroms):
        rs = rows.get(n, [])
        for i in range(0, len(rs), 256):
            chunk = rs[i:i + 256]
            body = b"".join(struct.pack("<III", cid[n], r[0], r[1]) + "\t".join(str(x) for x in r[2:]).encode() + b"\0" for r in chunk)
            full.append((cid[n], chunk[0][0], max(r[1] for r in chunk), zlib.compress(body)))
    fields = 3 + max((len(r) - 2 for rs in rows.values() for r in rs), default=0)
    _bbi(path, 0x8789F2EB, chroms, full, _zoom(chroms, rows, zoom, value=lambda r: 1.0), zoom, fields)


# ---------------------------------------------------------------------------------------------------- the genome
def build(out: Path, seed: int = 11):
    out.mkdir(parents=True, exist_ok=True)
    (out / "tracks").mkdir(exist_ok=True)
    rng = random.Random(seed)
    contigs: dict[str, str] = {}
    flipped: dict[str, bool] = {}
    depth_of: dict[str, float] = {}
    for chrom, parts in TRUTH.items():
        for name, n, rev in parts:
            contigs[name], flipped[name], depth_of[name] = _dna(rng, n, 0.38 + rng.uniform(-0.02, 0.02)), rev, DEPTH
    for name, n, gc, depth, _ in EXTRA:
        contigs[name], flipped[name], depth_of[name] = _dna(rng, n, gc), False, depth
    for i in range(FRAGMENTS):
        name = f"frag_{i + 1:02d}"
        contigs[name], flipped[name], depth_of[name] = _dna(rng, rng.randint(1000, 4000), 0.40), False, DEPTH * rng.uniform(0.3, 1.5)
    # Telomeres: each chromosome starts with the C-rich repeat and ends with the G-rich one (in its true orientation).
    arr = TELOMERE * TELO_COPIES
    for chrom, parts in TRUTH.items():
        first, last = parts[0][0], parts[-1][0]
        contigs[first] = revcomp(arr) + contigs[first][len(arr):]
        contigs[last] = contigs[last][:-len(arr)] + arr
    # A few stretches of unknown bases inside the large contigs, as in real drafts.
    for name in ("ctg_01", "ctg_02", "ctg_05"):
        s = contigs[name]
        at = len(s) // 3
        contigs[name] = s[:at] + "N" * 500 + s[at + 500:]

    # Genes (on the contigs as the true chromosome reads them), then written in the contigs' FASTA orientation.
    def place(name, a, b, strand="."):
        """An interval in true orientation, as it sits in the FASTA (flipped contigs are written reversed)."""
        n = len(contigs[name])
        if flipped[name]:
            return n - b, n - a, {"+": "-", "-": "+"}.get(strand, strand)
        return a, b, strand

    gff = ["##gff-version 3"]
    repeats, peaks, vcf = [], [], []
    k = 0
    for name, s in contigs.items():
        if name.startswith("frag"):
            continue
        n, pos = len(s), rng.randint(2500, 8000)
        prok = name == "ctg_10"
        while pos < n - 12000:
            k += 1
            strand = rng.choice("+-")
            gid = f"gene{k:04d}"
            if prok:
                glen = rng.randint(600, 2400)
                exons = [(pos, pos + glen)]
            else:
                exons, x = [], pos
                for _ in range(rng.randint(1, 6)):
                    e = rng.randint(120, 600)
                    exons.append((x, x + e)); x += e + rng.randint(200, 1500)
                glen = exons[-1][1] - pos
            rows = [("gene", pos, pos + glen, f"ID={gid};Name={'mt' if name == 'ctg_08' else ''}{'G' if not prok else 'b'}{k}")]
            rows.append(("mRNA", pos, pos + glen, f"ID={gid}.t1;Parent={gid};product=made-up protein {k}"))
            for j, (a, b) in enumerate(exons):
                rows.append(("exon", a, b, f"ID={gid}.t1.exon{j + 1};Parent={gid}.t1"))
                ca, cb = (a + (60 if j == 0 else 0), b - (60 if j == len(exons) - 1 else 0))
                if cb > ca:
                    rows.append(("CDS", ca, cb, f"ID={gid}.t1.cds;Parent={gid}.t1"))
            for kind, a, b, attr in rows:
                a, b, st = place(name, a, b, strand)
                gff.append(f"{name}\tEveryome_demo\t{kind}\t{a + 1}\t{b}\t.\t{st}\t{'0' if kind == 'CDS' else '.'}\t{attr}")
            # Open chromatin just upstream of some genes (an ATAC-seq peak), stronger in treated for a few.
            if not prok and name != "ctg_08" and rng.random() < 0.6:
                tss = pos if strand == "+" else pos + glen
                c, h = tss + (-150 if strand == "+" else 150), rng.uniform(20, 60)
                fold = rng.choice([1.0, 1.0, 1.0, 3.0, 0.3])
                peaks.append((name, c, h, fold))
            pos += glen + rng.randint(4000, 20000)
        for _ in range(max(1, n // 60000)):
            a = rng.randint(3000, n - 5000)
            rl = rng.randint(300, 2500)
            fa, fb, _ = place(name, a, a + rl)
            repeats.append((name, fa, fb, rng.choice(["LINE", "LTR", "DNA", "simple"]), rng.randint(200, 1000)))
        # Variants: a few hundred SNVs and indels, with genotypes in four samples.
        if name.startswith("ctg_0") or name == "ctg_10":
            for _ in range(n // 20000):
                p0 = rng.randint(3000, n - 3000)
                fp, _, _ = place(name, p0, p0 + 1)
                ref = contigs[name][p0] if not flipped[name] else revcomp(contigs[name][p0])
                if ref == "N":
                    continue
                if rng.random() < 0.8:
                    alt = rng.choice([b for b in "ACGT" if b != ref])
                    refs, alts = ref, alt
                else:
                    refs, alts = ref, ref + "".join(rng.choices("ACGT", k=rng.randint(1, 6)))
                diff = rng.random() < 0.2                  # some variants separate the groups
                gts = [("1/1" if diff and smp.startswith("treated") else "0/0" if diff else rng.choice(["0/0", "0/1", "0/1", "1/1"])) for smp in SAMPLES]
                vcf.append((name, fp + 1, refs, alts, round(rng.uniform(30, 900), 1), gts))

    fasta = []
    for name, s in contigs.items():
        written = revcomp(s) if flipped[name] else s
        fasta.append(f">{name}")
        fasta += [written[i:i + 60] for i in range(0, len(written), 60)]
    order = list(contigs)
    rng.shuffle(order)                                         # an assembler's order, not the chromosomes'
    text = []
    for name in order:
        i = fasta.index(f">{name}")
        j = next((x for x in range(i + 1, len(fasta)) if fasta[x].startswith(">")), len(fasta))
        text += fasta[i:j]
    (out / "draft_genome.fa").write_text("\n".join(text) + "\n")
    (out / "draft_genes.gff3").write_text("\n".join(gff) + "\n")
    lengths = {n: len(s) for n, s in contigs.items()}
    written = {n: (revcomp(s) if flipped[n] else s) for n, s in contigs.items()}

    # Read coverage in 200 bp runs: the contig's depth with noise, zero over Ns, with the planted drop and spike.
    cov = {}
    for name, s in written.items():
        rows, d = [], depth_of[name]
        for a in range(0, len(s), 200):
            b = min(len(s), a + 200)
            v = 0.0 if s[a:b].count("N") > (b - a) / 2 else max(0.0, rng.gauss(d, d * 0.15))
            for (cn, x0, x1), f in ((DROP, 0.03), (SPIKE, 4.2)):
                fx0, fx1, _ = place(cn, x0, x1)
                if name == cn and a >= fx0 and b <= fx1:
                    v *= f
            rows.append((a, b, round(v, 2)))
        cov[name] = rows
    write_bigwig(out / "tracks" / "reads_coverage.bw", lengths, cov)

    # ATAC-like signal: low background plus a peak at each open site; treated changes some peaks.
    by_contig = {}
    for name, c, h, fold in peaks:
        by_contig.setdefault(name, []).append((place(name, c, c + 1)[0], h, fold))
    for smp in SAMPLES:
        treated, sig = smp.startswith("treated"), {}
        for name, s in written.items():
            rows, here = [], sorted(by_contig.get(name, []))
            for a in range(0, len(s), 50):
                v = 0.4 + rng.random() * 0.4
                for c, h, fold in here:
                    if abs(a + 25 - c) < 600:
                        v += h * (fold if treated else 1.0) * math.exp(-((a + 25 - c) / 160) ** 2) * rng.uniform(0.85, 1.15)
                rows.append((a, min(len(s), a + 50), round(v, 2)))
            sig[name] = rows
        write_bigwig(out / "tracks" / f"atac_{smp.replace('_', '_rep')}.bw", lengths, sig, zoom=2000)
    # Peaks called on all libraries together (MACS2 narrowPeak: signal, -log10 p and q, summit offset).
    np_rows = []
    for name, here in sorted(by_contig.items()):
        for i, (c, h, fold) in enumerate(sorted(here)):
            a = max(0, c - 250 - rng.randint(0, 80))
            b = c + 250 + rng.randint(0, 80)
            signal = h * (1 + fold) / 2
            np_rows.append(f"{name}\t{a}\t{b}\tpeak_{name}_{i + 1}\t{min(1000, int(signal * 15))}\t.\t{signal:.2f}\t{signal / 2:.2f}\t{signal / 2.5:.2f}\t{c - a}")
    (out / "tracks" / "atac_peaks.narrowPeak").write_text("\n".join(np_rows) + "\n")
    (out / "tracks" / "repeats.bed").write_text("".join(f"{c}\t{a}\t{b}\t{t}\t{sc}\t.\n" for c, a, b, t, sc in sorted(repeats)))
    head = ["##fileformat=VCFv4.2", "##source=Everyome demo"] + [f"##contig=<ID={n},length={ln}>" for n, ln in lengths.items()] + [
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">', "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t" + "\t".join(SAMPLES)]
    body = [f"{c}\t{p}\t.\t{r}\t{a}\t{q}\tPASS\t.\tGT\t" + "\t".join(g) for c, p, r, a, q, g in sorted(vcf, key=lambda v: (v[0], v[1]))]
    # Intent: mtime=0, so the example is byte-for-byte the same every time it's built.
    with gzip.GzipFile(out / "tracks" / "variants.vcf.gz", "wb", mtime=0) as fh:
        fh.write(("\n".join(head + body) + "\n").encode())
