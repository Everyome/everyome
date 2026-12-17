"""Genome viewer end to end with no cluster at all ("This computer"): index the demo draft assembly, read every track,
edit it into the known chromosomes, export, check the exported genome and genes against the truth, and repeat the run
exactly from its bundle. Also the readers on their own: gzipped and unevenly wrapped FASTA, GTF, bedGraph, bigWig zoom
levels, bigBed, MACS peaks, VCF, BAM (when pysam is installed), and the layout edits.
"""
import gzip
import os
import subprocess
import sys

import pytest

from everyome.modules.dna.viewer import layout as L
from everyome.modules.dna.viewer.demo_data import DROP, TRUTH, build, write_bigbed, write_bigwig
from everyome.modules.dna.viewer.genome import Genome, revcomp
from everyome.modules.dna.viewer.tracks import BedGraph, BigBed, BigWig, Variants, kind_of, open_coverage, read_bed, read_genes
from flow_helpers import call, demo_client, done, ok, wait  # noqa: F401

MID = "dna.viewer"


def read_fasta(path):
    out, name = {}, None
    for line in open(path):
        line = line.strip()
        if line.startswith(">"):
            name = line[1:].split()[0]; out[name] = []
        elif name:
            out[name].append(line)
    return {k: "".join(v) for k, v in out.items()}


def test_viewer_with_no_cluster(demo_client, tmp_path):
    c = demo_client
    ok(c.post("/api/connect", json={"mode": "local"}))
    ex = tmp_path / "Everyome/examples" / MID
    ok(c.post("/api/project/create", json={"name": "draft"}))
    # The tracks table fills from the example's tracks folder, with groups guessed from the file names.
    filled = ok(c.post(f"/api/modules/{MID}/helpers/scan_tracks", json={"path": str(ex / "tracks")}))
    groups = {r["name"]: r["group"] for r in filled["rows"]}
    assert groups["atac_control_rep1"] == groups["atac_control_rep2"] == "control" and len(filled["rows"]) == 8
    values = {"genome": str(ex / "draft_genome.fa"), "annotation": str(ex / "draft_genes.gff3"), "tracks_dir": str(ex / "tracks"),
              "tracks": filled["rows"], "output_name": "draft_v2"}
    run = ok(c.post("/api/run/create", json={"module": MID, "values": values}))
    assert run["jobs"] == {}
    assert ok(c.post("/api/session/start"))["local"] is True

    # The first look starts indexing; then the overview has the genome and every track.
    first = call(c, "overview")
    if first["indexing"]:
        wait(lambda: done(c), every=0.1)
    o = call(c, "overview")
    assert o["input"]["sequences"] == 8 + 2 + 14 and o["warnings"] == []
    assert o["genes"]["format"] == "GFF3" and o["coverage_track"] == "reads_coverage"
    kinds = {t["name"]: t["kind"] for t in call(c, "tracks")["tracks"]}
    assert kinds == {"Genes": "genes", "atac_control_rep1": "signal", "atac_control_rep2": "signal", "atac_peaks": "regions", "atac_treated_rep1": "signal",
                     "atac_treated_rep2": "signal", "reads_coverage": "signal", "repeats": "regions", "variants": "variants"}

    # The odd ones stand out: the mitochondrion-like contig by coverage, the contaminant by GC.
    rows = {r["name"]: r for r in call(c, "contigs", n=100)["rows"]}
    assert rows["ctg_08"]["coverage"] > 500 and rows["ctg_08"]["gc"] < 0.3
    assert rows["ctg_10"]["gc"] > 0.6 and rows["ctg_10"]["coverage"] < 10
    assert 20 < rows["ctg_01"]["coverage"] < 40

    # A bookmark made before the edits follows its contig: ctg_09 ends up inside chr2.
    call(c, "bookmark", seq="ctg_09", start=1000, end=2000, name="before_join", note="on ctg_09")

    # Assembly checks before editing: telomeres at the true chromosome ends, the planted coverage drop and spike.
    sig = next(t["id"] for t in call(c, "tracks")["tracks"] if t["name"] == "reads_coverage")
    call(c, "run_checks", motif="TTAGGG", signal=sig)
    wait(lambda: done(c), every=0.1)
    ck = {r["name"]: r for r in call(c, "checks")["rows"]}
    assert "start only" in ck["ctg_01"]["verdict"] and "end only" in ck["ctg_03"]["verdict"]
    assert any(d["kind"] == "low" and d["start"] <= DROP[1] + 1000 and d["end"] >= DROP[2] - 1000 for d in ck["ctg_03"]["drops"])
    assert any(d["kind"] == "high" for d in ck["ctg_05"]["drops"])
    assert not ck["ctg_09"]["drops"] and not ck["ctg_09"]["verdict"]

    # Edits: leave out fragments and the contaminant, name the mitochondrion, rebuild the chromosomes, order by name.
    call(c, "hide_shorter", min_length=5000)
    call(c, "hide", names=["ctg_10"])
    call(c, "rename", name="ctg_08", new="chrM")
    bad = c.post("/api/s/call/rename", json={"name": "ctg_01", "new": "has space"})
    assert bad.status_code == 400 and "can't be a sequence name" in bad.json()["detail"]
    for chrom, parts in TRUTH.items():
        for name, _, rev in parts:
            if rev:
                call(c, "reverse", name=name)
        call(c, "join", names=[p[0] for p in parts], name=chrom)
    call(c, "reverse", name="chrM")
    call(c, "undo")                                           # take back the last flip
    s = call(c, "sort", by="name")
    assert s["sequences"] == 4 and s["hidden"] == 15
    order = [r["name"] for r in call(c, "contigs", n=100)["rows"] if not r["hidden"]]
    assert order == ["chr1", "chr2", "chr3", "chrM"]

    # The checks, read for the new layout: each rebuilt chromosome has telomeres at both ends, the usual way round.
    ck = {r["name"]: r for r in call(c, "checks")["rows"]}
    for chrom in TRUTH:
        assert "both ends" in ck[chrom]["verdict"] and "backwards" not in ck[chrom]["verdict"], (chrom, ck[chrom]["verdict"])
    drop = next(d for d in ck["chr1"]["drops"] if d["kind"] == "low")
    assert drop["start"] > TRUTH["chr1"][0][1] + TRUTH["chr1"][1][1]        # in ctg_03, the third part of chr1
    bm = next(b for b in call(c, "bookmarks") if b["name"] == "before_join")
    assert bm["seq"] == "chr2" and bm["start"] == TRUTH["chr2"][0][1] + 100 + 1000

    # Browse: a wide window comes from the profile, a narrow one has the bases, genes, peaks, signal and variants.
    v = call(c, "view", seq="chr2", start=0, end=None, width=800)
    by = {t["id"]: t for t in v["tracks"]}
    assert v["length"] == sum(p[1] for p in TRUTH["chr2"]) + 200 and len(v["parts"]) == 3 and by["genes"]["count"] > 0
    assert all(len(by[t]["values"]) == v["bins"] for t in by if by[t]["kind"] == "signal") and v["bookmarks"][0]["name"] == "before_join"
    gene = call(c, "find", q="G1")[0]
    near = call(c, "view", seq=gene["seq"], start=gene["start"], end=gene["start"] + 2000, width=800)
    assert len(near["bases"]) == 2000 and next(t for t in near["tracks"] if t["kind"] == "genes")["items"]
    hits = call(c, "find", q="ctg_09")
    assert hits[0]["seq"] == "chr2" and hits[0]["start"] == TRUTH["chr2"][0][1] + 100
    # Peaks carry their signal and summit; treated signal is higher at peaks that open in treated.
    peaks_id = next(t["id"] for t in call(c, "tracks")["tracks"] if t["name"] == "atac_peaks")
    wide = call(c, "view", seq="chr1", start=0, end=None, width=800)
    pk = next(t for t in wide["tracks"] if t["id"] == peaks_id)["items"]
    assert pk and all("signal" in p and p["start"] <= p["summit"] < p["end"] for p in pk)
    # Variants: genotypes for every sample when zoomed in.
    var = next(t for t in v["tracks"] if t["kind"] == "variants")
    assert var["count"] > 0 and all(len(x["gts"]) == 4 for x in var["items"])

    # Find a sequence: an exact copy of 20 bases from chr3, then the same with one base changed (needs a mismatch).
    target = call(c, "sequence", seq="chr3", start=123456, end=123476)["bases"]
    call(c, "search", pattern=target, mismatches=0, scope="chr3")
    wait(lambda: done(c), every=0.1)
    m = call(c, "matches")
    assert any(h["start"] == 123456 and h["strand"] == "+" for h in m["hits"])
    changed = target[:10] + ("A" if target[10] != "A" else "C") + target[11:]
    call(c, "search", pattern=revcomp(changed), mismatches=1, scope="")
    wait(lambda: done(c), every=0.1)
    hit = next(h for h in call(c, "matches")["hits"] if h["seq"] == "chr3" and h["start"] == 123456)
    assert hit["strand"] == "-" and hit["mismatches"] == 1
    assert c.post("/api/s/call/search", json={"pattern": "ACGTA", "mismatches": 2}).status_code == 400
    assert c.post("/api/s/call/search", json={"pattern": "ACXT"}).status_code == 400

    # Export, then check the genome against the truth: chr2 is ctg_04 flipped back, 100 N, ctg_09, 100 N, ctg_02.
    r = call(c, "export", name="draft_v2")
    files = r["files"]
    assert files == ["draft_v2.fa", "draft_v2.agp", "draft_v2_names.tsv", "draft_v2.gff3", "draft_v2_atac_peaks.narrowPeak", "draft_v2_repeats.bed",
                     "draft_v2_bookmarks.bed"]
    assert sorted(r["not_moved"]) == ["atac_control_rep1", "atac_control_rep2", "atac_treated_rep1", "atac_treated_rep2", "reads_coverage", "variants"]
    rd = tmp_path / "Everyome/projects/draft/runs" / run["id"]
    src, out = read_fasta(ex / "draft_genome.fa"), read_fasta(rd / "results/draft_v2.fa")
    assert list(out) == ["chr1", "chr2", "chr3", "chrM"]
    want = "N" * 100
    assert out["chr2"] == want.join(revcomp(src[n]) if rev else src[n] for n, _, rev in TRUTH["chr2"])
    assert out["chrM"] == src["ctg_08"]
    agp = (rd / "results/draft_v2.agp").read_text().splitlines()
    assert "chr2\t1\t300000\t1\tW\tctg_04\t1\t300000\t-" in agp and "chr2\t300001\t300100\t2\tN\t100\tscaffold\tyes\tunspecified" in agp
    # Every lifted gene still covers the same bases it did on its input contig, on the same strand of the DNA.
    src_genes, _ = read_genes(ex / "draft_genes.gff3")
    new_genes, _ = read_genes(rd / "results/draft_v2.gff3")
    g = next(x for x in src_genes["ctg_04"].items)
    moved = next(x for x in new_genes["chr2"].items if x["id"] == g["id"])
    assert out["chr2"][moved["start"]:moved["end"]] == revcomp(src["ctg_04"][g["start"]:g["end"]]) and moved["strand"] != g["strand"]
    assert "ctg_10" not in (rd / "results/draft_v2.gff3").read_text()
    # A peak on a flipped contig keeps its summit on the same base.
    src_pk = read_bed(ex / "tracks/atac_peaks.narrowPeak")
    new_pk = read_bed(rd / "results/draft_v2_atac_peaks.narrowPeak")
    p0 = src_pk["ctg_04"].items[0]
    p1 = next(x for x in new_pk["chr2"].items if x["name"] == p0["name"])
    assert out["chr2"][p1["summit"]] == revcomp(src["ctg_04"][p0["summit"]]) and p1["end"] - p1["start"] == p0["end"] - p0["start"]
    names = (rd / "results/draft_v2_names.tsv").read_text()
    assert "chrM\tctg_08\t+" in names and "\tctg_10\t+\t1\t85000\t85000\tleft out" in names
    assert "before_join\t0\t.\ton ctg_09" in (rd / "results/draft_v2_bookmarks.bed").read_text()

    rec = ok(c.post("/api/run/record"))
    for phrase in ("15 sequences", "every sequence shorter than 5,000 bp", "8 contigs were joined by hand into 3 scaffolds", "100 N bases",
                   "3 contigs were reverse-complemented", "1 sequence was renamed", "ordered by name", "AGP 2.1",
                   "the tracks Genes, atac_peaks and repeats were moved", "should be made again on the edited genome", "1 region marked while browsing"):
        assert phrase in rec["methods"], phrase

    # Repeat from the bundle: no jobs, the same edits and bookmark replayed (undo included), the same files.
    new = tmp_path / "repeat_viewer"
    args = [sys.executable, "-m", "everyome.core.rerun", str(rd / "record/rerun"), str(new)]
    p1 = subprocess.run(args, capture_output=True, text=True, env=os.environ)
    assert p1.returncode == 0 and "no cluster stages" in p1.stdout, p1.stderr
    p2 = subprocess.run(args + ["--session"], capture_output=True, text=True, env=os.environ)
    assert p2.returncode == 0, p2.stderr
    for f in files:
        assert (new / "results" / f).read_text() == (rd / "results" / f).read_text(), f


def test_runs_made_in_the_same_second_stay_apart(demo_client, tmp_path, monkeypatch):
    # Two runs created within one second used to get the same ID, and the second overwrote the first.
    from everyome.core import runs
    real = runs.time.strftime
    monkeypatch.setattr(runs.time, "strftime", lambda fmt, *a: real(fmt, (2026, 12, 12, 18, 18, 27, 0, 0, -1)))
    c = demo_client
    ok(c.post("/api/connect", json={"mode": "local"}))
    ex = tmp_path / "Everyome/examples" / MID
    p = ok(c.post("/api/project/create", json={"name": "two_at_once"}))
    made = [ok(c.post("/api/run/create", json={"module": MID, "values": {"genome": str(ex / g)}}))
            for g in ("draft_genome.fa", "draft_genome.fa", "draft_genome.fa")]
    assert [r["id"] for r in made] == ["viewer_20261212-181827", "viewer_20261212-181827-2", "viewer_20261212-181827-3"]
    listed = ok(c.post("/api/project/open", json={"dir": p["dir"]}))["runs"]
    assert [r["id"] for r in listed] == [r["id"] for r in made]
    assert all((tmp_path / "Everyome/projects/two_at_once/runs" / r["id"] / "params.json").exists() for r in made)


def test_fasta_index_gz_and_uneven(tmp_path):
    """Any line layout and gzip read back the same bases at any position, and the GC profile adds up."""
    import random
    r = random.Random(3)
    seqs = {"a": "".join(r.choices("ACGTN", weights=(3, 2, 2, 3, .2), k=12345)), "b": "".join(r.choices("ACGT", k=999)), "c": "GGCC" * 700}
    even = "".join(f">{k} some description\n" + "\n".join(v[i:i + 70] for i in range(0, len(v), 70)) + "\n" for k, v in seqs.items())
    def ragged(v):                                   # 50-base lines, then 61-base ones: not readable by position
        return [v[i:i + 50] for i in range(0, min(500, len(v)), 50)] + [v[i:i + 61] for i in range(500, len(v), 61)]
    uneven = "".join(f">{k}\n" + "\n".join(ragged(v)) + "\n" for k, v in seqs.items())
    (tmp_path / "even.fa").write_text(even)
    (tmp_path / "uneven.fa").write_text(uneven.replace("\n", "\r\n", 3))
    with gzip.open(tmp_path / "even.fa.gz", "wt") as fh:
        fh.write(even)
    for name in ("even.fa", "uneven.fa", "even.fa.gz"):
        g = Genome(tmp_path / name, tmp_path / ("cache_" + name))
        assert [s["name"] for s in g.seqs] == ["a", "b", "c"] and g.by_name["a"]["length"] == 12345
        assert (g.path == tmp_path / name) == (name == "even.fa")         # only an even, plain FASTA is read in place
        for k, v in seqs.items():
            for a, b in ((0, 10), (69, 71), (5000, 6234), (len(v) - 3, len(v) + 50)):
                assert g.fetch(k, a, b) == v[a:b], (name, k, a, b)
        gc, n = g.counts("a", 0, 12345)
        assert gc == sum(seqs["a"].count(x) for x in "GC") and n == seqs["a"].count("N")
        gc, _ = g.counts("a", 2000, 5000)
        assert gc == sum(seqs["a"][2000:5000].count(x) for x in "GC")
    # A cached index is reused, and rebuilt when the file changes.
    g = Genome(tmp_path / "even.fa", tmp_path / "cache_even.fa")
    (tmp_path / "even.fa").write_text(even + ">d\nACGT\n")
    assert [s["name"] for s in Genome(tmp_path / "even.fa", tmp_path / "cache_even.fa").seqs][-1] == "d"
    (tmp_path / "dup.fa").write_text(">x\nAC\n>x\nGT\n")
    with pytest.raises(ValueError, match="more than one sequence"):
        Genome(tmp_path / "dup.fa", tmp_path / "cache_dup")


def test_tracks(tmp_path):
    gtf = tmp_path / "genes.gtf"
    gtf.write_text('c1\tx\tgene\t101\t900\t.\t-\t.\tgene_id "g1"; gene_name "abc1"; gene_biotype "protein_coding";\n'
                   'c1\tx\texon\t101\t300\t.\t-\t.\tgene_id "g1"; transcript_id "t1";\n'
                   'c1\tx\texon\t601\t900\t.\t-\t.\tgene_id "g1"; transcript_id "t1";\n'
                   'c1\tx\tCDS\t150\t300\t.\t-\t0\tgene_id "g1"; transcript_id "t1";\n'
                   'c1\tx\texon\t101\t900\t.\t-\t.\tgene_id "g1"; transcript_id "t2";\n')
    genes, info = read_genes(gtf)
    g = genes["c1"].items[0]
    assert info["format"] == "GTF" and (g["name"], g["start"], g["end"], g["strand"], g["type"]) == ("abc1", 100, 900, "-", "protein_coding")
    assert g["exons"] == [(100, 300), (600, 900)] and g["cds"] == [(149, 300)]
    prokka = tmp_path / "p.gff"
    prokka.write_text("##gff-version 3\nc1\tProkka\tCDS\t10\t99\t.\t+\t0\tID=X_1;product=thing\n##FASTA\n>c1\nACGT\n")
    pg, _ = read_genes(prokka)
    assert pg["c1"].items[0]["product"] == "thing"
    # tRNAscan-SE / Infernal style: RNAs with no gene above them are their own genes, next to normal genes.
    mixed = tmp_path / "mixed.gff3"
    mixed.write_text("##gff-version 3\nc1\tx\tregion\t1\t5000\t.\t+\t.\tID=c1\n"
                     "c1\tx\tgene\t101\t900\t.\t+\t.\tID=g1\nc1\tx\tmRNA\t101\t900\t.\t+\t.\tID=g1.t1;Parent=g1\n"
                     "c1\tx\tCDS\t101\t900\t.\t+\t0\tParent=g1.t1\n"
                     "c1\ttRNAscan-SE\ttRNA\t2001\t2072\t50\t-\t.\tID=trna1;Name=tRNA-Ala(AGC)\n"
                     "c1\tInfernal\trRNA\t3001\t3120\t.\t+\t.\tID=rrna1;Name=5S_rRNA\n"
                     "c1\tRepeatMasker\tdispersed_repeat\t4001\t4200\t.\t+\t.\tID=1\n")
    mg, minfo = read_genes(mixed)
    assert [(g["name"] or g["id"], g["start"], g["end"]) for g in mg["c1"].items] == \
        [("g1", 100, 900), ("tRNA-Ala(AGC)", 2000, 2072), ("5S_rRNA", 3000, 3120)]
    assert mg["c1"].items[1]["exons"] == [(2000, 2072)] and mg["c1"].items[1]["cds"] == [] and minfo["genes"] == 3
    # RepeatMasker GFF: no genes at all, so every feature is drawn as a block, named by its repeat family.
    rm = tmp_path / "repeats.gff"
    rm.write_text('##gff-version 2\nc1\tRepeatMasker\tdispersed_repeat\t1\t500\t3.0\t+\t.\tID=1;Target "Motif:rnd-5_family-1152" 4310 10338\n'
                  'c1\tRepeatMasker\tdispersed_repeat\t501\t800\t0.0\t+\t.\tID=2;Target "Motif:(CCCTAA)n" 1 300\n'
                  'c1\tRepeatMasker\tdispersed_repeat\t501\t800\t0.0\t-\t.\tID=2;Target "Motif:(CCCTAA)n" 1 300\n')
    rg, rinfo = read_genes(rm)
    assert [g["name"] for g in rg["c1"].items] == ["rnd-5_family-1152", "(CCCTAA)n", "(CCCTAA)n"]  # repeated IDs kept apart
    assert rg["c1"].count(0, 600) == 3 and rinfo["genes"] == 3
    bed = tmp_path / "r.bed"
    bed.write_text("track name=x\nc1\t10\t20\tpeak1\t5\t+\nc1\t15\t40\nc2\t0\t5\n")
    b = read_bed(bed)
    assert [f["name"] for f in b["c1"].overlap(18, 19)] == ["peak1", ""] and b["c1"].overlap(40, 50) == []

    bg = tmp_path / "cov.bedgraph"
    bg.write_text("c1\t0\t100\t2\nc1\t100\t200\t4\nc1\t300\t400\t10\n")
    cov = open_coverage(bg)
    assert isinstance(cov, BedGraph)
    assert cov.bins("c1", 0, 200, 2) == [2.0, 4.0] and cov.bins("c1", 50, 150, 1) == [3.0] and cov.bins("c1", 200, 300, 1) == [None]

    # bigWig: full-resolution values exactly, and zoomed-out means from the zoom level close to them.
    vals = {"c1": [(i * 100, i * 100 + 100, float(i % 7)) for i in range(400)], "c2": [(0, 50, 1.5)]}
    write_bigwig(tmp_path / "cov.bw", {"c1": 40000, "c2": 50}, vals, zoom=1000)
    bw = open_coverage(tmp_path / "cov.bw")
    assert isinstance(bw, BigWig) and set(bw.chroms) == {"c1", "c2"}
    assert bw.bins("c1", 0, 300, 3) == [0.0, 1.0, 2.0] and bw.bins("c2", 0, 50, 1) == [1.5]
    exact = [sum(i % 7 for i in range(k * 10, k * 10 + 10)) / 10 for k in range(40)]
    zoomed = bw.bins("c1", 0, 40000, 40)                 # 1 kb bins: read from the zoom level
    assert all(abs(a - b) < 1e-4 for a, b in zip(zoomed, exact))
    assert bw.bins("nope", 0, 10, 2) == [None, None]


def test_bam_coverage(tmp_path):
    pysam = pytest.importorskip("pysam")
    header = {"HD": {"VN": "1.6", "SO": "coordinate"}, "SQ": [{"SN": "c1", "LN": 100000}]}
    path = tmp_path / "r.bam"
    with pysam.AlignmentFile(str(path), "wb", header=header) as out:
        for i in range(0, 50000, 10):              # 100 bp reads every 10 bp: depth about 10
            a = pysam.AlignedSegment(out.header)
            a.query_name, a.reference_id, a.reference_start, a.mapping_quality = f"r{i}", 0, i, 60
            a.cigarstring, a.query_sequence, a.query_qualities = "100M", "A" * 100, pysam.qualitystring_to_array("I" * 100)
            out.write(a)
    pysam.index(str(path))
    cov = open_coverage(path)
    near = cov.bins("c1", 1000, 2000, 10)
    assert all(abs(x - 10) < 0.01 for x in near)
    wide = cov.bins("c1", 0, 100000, 4)
    assert abs(wide[0] - 10) < 0.5 and wide[3] == 0


def test_layout_edits():
    lengths = {"a": 100, "b": 50, "c": 30}
    lay = L.initial([{"name": n} for n in lengths])
    j = L.apply(lay, lengths, "join", {"names": ["b", "a"], "name": "s1", "gap": 10})
    assert [s["name"] for s in j["seqs"]] == ["s1", "c"] and L.length(j["seqs"][0], lengths) == 160
    r = L.apply(j, lengths, "reverse", {"name": "s1"})
    assert [(p["contig"], p["rev"], p["gap"]) for p in r["seqs"][0]["parts"]] == [("a", True, 0), ("b", True, 10)]
    assert L.apply(r, lengths, "reverse", {"name": "s1"}) == j                 # flipping twice changes nothing
    w = L.where(r, lengths)
    assert L.lift(w["b"], 0, 5, "+") == (155, 160, "-")                       # the start of b is now the end of s1
    sp = L.apply(r, lengths, "split", {"name": "s1"})
    assert [(s["name"], s["parts"][0]["rev"]) for s in sp["seqs"]] == [("a", True), ("b", True), ("c", False)]
    swapped = L.apply(lay, lengths, "rename_many", {"names": {"a": "b", "b": "a"}})
    assert [s["name"] for s in swapped["seqs"]] == ["b", "a", "c"]
    with pytest.raises(ValueError, match="already a sequence"):
        L.apply(lay, lengths, "rename", {"name": "a", "new": "b"})
    with pytest.raises(ValueError, match="at least two"):
        L.apply(lay, lengths, "join", {"names": ["a"], "name": "x"})
    srt = L.apply(L.apply(lay, lengths, "rename_many", {"names": {"a": "chr10", "b": "chr2", "c": "chr1"}}), lengths, "sort", {"by": "name"})
    assert [s["name"] for s in srt["seqs"]] == ["chr1", "chr2", "chr10"]
    assert [s["name"] for s in L.apply(srt, lengths, "sort", {"by": "input"})["seqs"]] == ["chr10", "chr2", "chr1"]
    assert L.apply(lay, lengths, "move", {"name": "c", "index": 0})["seqs"][0]["name"] == "c"
    assert [s["hidden"] for s in L.apply(lay, lengths, "hide_shorter", {"min_length": 60})["seqs"]] == [False, True, True]
    assert lay["seqs"][0]["name"] == "a" and len(lay["seqs"]) == 3          # edits never change the layout they start from


def test_demo_build_is_repeatable(tmp_path):
    build(tmp_path / "a"); build(tmp_path / "b")
    for f in ("draft_genome.fa", "draft_genes.gff3", "tracks/repeats.bed", "tracks/reads_coverage.bw", "tracks/atac_control_rep1.bw",
              "tracks/atac_peaks.narrowPeak", "tracks/variants.vcf.gz"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f


def test_peaks_bigbed_and_vcf(tmp_path):
    np_ = tmp_path / "x.narrowPeak"
    np_.write_text("c1\t100\t400\tp1\t500\t.\t12.5\t8.1\t6.2\t150\nc1\t900\t1000\tp2\t10\t.\t2.0\t1.0\t0.5\t-1\n")
    pk = read_bed(np_)["c1"].items
    assert (pk[0]["signal"], pk[0]["q"], pk[0]["summit"]) == (12.5, 6.2, 250) and "summit" not in pk[1]
    rows = {"c1": [(i * 1000, i * 1000 + 300, f"r{i}", 0, "+") for i in range(500)], "c2": [(10, 20, "only", 5, "-")]}
    write_bigbed(tmp_path / "r.bb", {"c1": 600_000, "c2": 100}, rows, zoom=20000)
    assert kind_of(tmp_path / "r.bb") == "regions"
    bb = BigBed(tmp_path / "r.bb")
    got = bb.overlap_seq("c1", 2500, 5100)
    assert [x["name"] for x in got] == ["r3", "r4", "r5"] and got[0]["strand"] == "+"
    assert bb.overlap_seq("c1", 0, 600_000, cap=100) is None                 # too many: drawn as a density instead
    dens = bb.density("c1", 0, 500_000, 10)
    assert all(abs(d - 0.3) < 0.02 for d in dens)                           # 300 of every 1,000 bases covered
    assert bb.overlap_seq("c2", 0, 100)[0]["name"] == "only" and bb.overlap_seq("nope", 0, 10) == []
    vcf = tmp_path / "v.vcf"
    vcf.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ta\tb\tc\n"
                   "c1\t10\trs1\tA\tG\t50\tPASS\t.\tGT:DP\t0/1:3\t1|1:4\t./.:0\n"
                   "c1\t20\t.\tAT\tA,ATT\t20\tq10\t.\tGT\t0/0\t1/2\t0/2\n")
    va = Variants(vcf)
    x, y = va.data["c1"].items
    assert va.samples == ["a", "b", "c"] and (x["start"], x["kind"], x["gts"], x["id"]) == (9, "SNV", "12.", "rs1")
    assert (y["kind"], y["gts"], y["end"]) == ("indel", "021", 21)
