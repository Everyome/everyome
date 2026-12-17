"""Sequence pieces shared by the molecular-biology modules: read a sequence (GenBank, FASTA or pasted), list its
features for the map, find restriction sites, and digest it into fragment sizes for a virtual gel.

Imports Biopython and pydna; used inside the app (local modules), not in records.
"""
from __future__ import annotations

import re
from pathlib import Path

from Bio.Restriction import Analysis, RestrictionBatch
from Bio.Seq import Seq
from pydna.dseqrecord import Dseqrecord
from pydna.readers import read

FASTA_EXT = {".fa", ".fasta", ".fna", ".fas", ".txt"}
# Intent: a ready list of enzymes people commonly have, shown on maps and offered in the pickers.
COMMON = ("EcoRI BamHI HindIII XhoI XbaI SalI PstI SacI KpnI NotI NcoI NdeI BglII SpeI NheI ApaI SmaI EcoRV ClaI MluI "
          "AgeI AscI PacI SphI BsaI BsmBI")
# Intent: a generic 1 kb ladder (band sizes in bp), close to the common commercial ones.
LADDER = [250, 500, 750, 1000, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 8000, 10000]


def label(f) -> str:
    for k in ("label", "gene", "product", "note", "standard_name"):
        if f.qualifiers.get(k):
            return str(f.qualifiers[k][0])
    return f.type


def features(rec) -> list[dict]:
    """Features for the map: 1-based start and end, strand, label and type (skipping the whole-record 'source')."""
    out = []
    for f in rec.features:
        if f.type in ("source",):
            continue
        start, end = int(f.location.start) + 1, int(f.location.end)
        if end < start:            # Intent: a feature across the origin of a circular sequence; show its first part.
            end = len(rec)
        out.append({"start": start, "end": end, "strand": f.location.strand or 1, "label": label(f), "type": f.type})
    return out


def read_sequence(path: str | None = None, text: str | None = None, topology: str = "auto", default_circular=False):
    """A pydna Dseqrecord from a GenBank or FASTA file, or from pasted bases (plain or FASTA)."""
    if path:
        p = Path(path)
        try:
            rec = read(str(p))
        except Exception as e:  # noqa: BLE001  (pydna raises plain ValueError/IndexError for unreadable files)
            raise ValueError(f"Couldn't read {p.name} as GenBank or FASTA ({e}).") from None
        circular = rec.circular if p.suffix.lower() not in FASTA_EXT else default_circular
    elif text and text.strip():
        name = "pasted sequence"
        body = text.strip()
        if body.startswith(">"):
            name = body[1:].splitlines()[0].split()[0] or name
            body = "\n".join(body.splitlines()[1:])
        bases = re.sub(r"[^ACGTNacgtn]", "", body)
        if not bases:
            raise ValueError("The pasted text has no DNA bases (A, C, G, T or N).")
        rec = Dseqrecord(bases.upper(), name=name[:16], id=name)
        circular = default_circular
    else:
        raise ValueError("Give a sequence file or paste a sequence.")
    if topology in ("circular", "linear"):
        circular = topology == "circular"
    rec = rec.looped() if circular and not rec.circular else rec
    return rec


def enzymes(names) -> RestrictionBatch:
    names = [n for n in (re.split(r"[\s,]+", names) if isinstance(names, str) else names) if n]
    try:
        return RestrictionBatch(names)
    except ValueError as e:
        raise ValueError(f"Unknown enzyme name ({e}). Use names as suppliers write them, for example EcoRI or BsaI.") from None


def sites(seq: str, circular: bool, names=COMMON, once=True) -> list[dict]:
    """Cut positions (1-based) of each enzyme; with once=True only enzymes that cut exactly once."""
    hits = Analysis(enzymes(names), Seq(seq), linear=not circular).full()
    out = []
    for enz, pos in sorted(hits.items(), key=lambda kv: str(kv[0])):
        if pos and (len(pos) == 1 or not once):
            out += [{"name": str(enz), "pos": p} for p in pos]
    return sorted(out, key=lambda s: s["pos"])


def cut_counts(seq: str, circular: bool, names) -> dict[str, int]:
    hits = Analysis(enzymes(names), Seq(seq), linear=not circular).full()
    return {str(e): len(p) for e, p in hits.items()}


def digest(seq: str, circular: bool, names) -> list[int]:
    """Fragment sizes (bp, largest first) after cutting with all the named enzymes together."""
    cuts = sorted({p for e in enzymes(names) for p in e.search(Seq(seq), linear=not circular)})
    n = len(seq)
    if not cuts:
        return [n]
    if circular:
        sizes = [b - a for a, b in zip(cuts, cuts[1:])] + [n - cuts[-1] + cuts[0]]
    else:
        edges = [1] + cuts + [n + 1]
        sizes = [b - a for a, b in zip(edges, edges[1:])]
    return sorted((s for s in sizes if s > 0), reverse=True)


def gc(seq: str) -> float:
    return round(100 * sum(seq.upper().count(b) for b in "GC") / max(1, len(seq)), 1)


def summary(rec, enzyme_names=COMMON) -> dict:
    s = str(rec.seq).upper()
    return {"name": rec.name, "length": len(rec), "circular": bool(rec.circular), "gc": gc(s),
            "features": features(rec), "sites": sites(s, rec.circular, enzyme_names)}
