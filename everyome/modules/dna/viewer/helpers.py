"""Fills the genome viewer's tracks table from a folder: every file it can draw, named after the file, with a group
guessed from the name (atac_control_rep1.bw -> control), which colours and scales tracks together."""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from .tracks import GENES, REGIONS, SIGNAL, VARIANTS

INDEX = re.compile(r"\.(bai|csi|crai|tbi|fai|gzi|idx)$", re.I)
EXT = re.compile(r"(\.(bw|bigwig|bedgraph|bg|bdg|bam|cram|bed|narrowpeak|broadpeak|gappedpeak|bb|bigbed|gff3?|gtf|vcf))(\.gz|\.bgz)?$", re.I)
REP = re.compile(r"[_.-]?(rep|r|replicate)?\d+$", re.I)


def _group(stem: str) -> str:
    # Intent: drop a replicate number and common prefixes, so replicates of one condition share a group.
    s = REP.sub("", stem)
    s = re.sub(r"^(atac|chip|cutrun|cut_and_run|rna|dnase|cov|coverage)[_.-]", "", s, flags=re.I)
    return s or stem


def scan_tracks(backend, path: str = "") -> dict:
    if not path:
        raise ValueError("Choose the folder with your track files first.")
    files = sorted(e.name for e in backend.listdir(path) if not e.is_dir)
    rows = []
    for n in files:
        if INDEX.search(n) or not any(rx.search(n) for rx in (SIGNAL, REGIONS, GENES, VARIANTS)):
            continue
        stem = EXT.sub("", n)
        rows.append({"file": str(PurePosixPath(path.rstrip("/")) / n), "name": stem, "group": _group(stem)})
    if not rows:
        raise ValueError("No track files found there (bigWig, bedGraph, BAM, BED, narrowPeak, bigBed, GFF3, GTF or VCF).")
    kinds = {}
    for r in rows:
        k = next(k for k, rx in (("signal", SIGNAL), ("regions", REGIONS), ("genes", GENES), ("variants", VARIANTS)) if rx.search(r["file"]))
        kinds[k] = kinds.get(k, 0) + 1
    words = {"signal": "signal", "regions": "region or peak", "genes": "gene", "variants": "variant"}
    return {"rows": rows, "message": f"Found {len(rows)} track file{'s' if len(rows) != 1 else ''}: "
                                     + ", ".join(f"{v} {words[k]}" for k, v in kinds.items())
                                     + ". Check the names and groups: tracks in one group share a colour and can share a scale."}
