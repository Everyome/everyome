"""Reading a genome FASTA without loading it: an index for jumping to any position, and a GC/N profile for zoomed-out views.

One pass over the file records, for every sequence, where it starts in the file and its line layout (the same
information as a samtools .fai index), plus running counts of G+C and N bases every PROFILE_BIN bases. Later reads
seek straight to the bases asked for, so a window anywhere in a large genome comes back quickly.

A gzipped FASTA, or one whose lines are not all the same length, cannot be read by position; it is written out once,
as plain FASTA with even lines, into the run's session folder, and read from there.

Pure Python (no numpy), so the viewer runs on any Everyome install.
"""
from __future__ import annotations

import gzip
import json
from array import array
from pathlib import Path

PROFILE_BIN = 1000          # bases per profile bin
LINE = 60                   # line length for FASTA Everyome writes
COMP = str.maketrans("ACGTRYKMBVDHNacgtrykmbvdhn", "TGCAYRMKVBHDNtgcayrmkvbhdn")
INDEX_VERSION = 1


def revcomp(s: str) -> str:
    return s.translate(COMP)[::-1]


def _open(path: Path):
    return gzip.open(path, "rb") if str(path).endswith(".gz") else open(path, "rb")


def _even(path: Path) -> bool:
    """True if every sequence's lines are the same length (all but its last), so bases can be found by position."""
    with _open(path) as fh:
        width, short = None, False
        for line in fh:
            if line.startswith(b">"):
                width, short = None, False
                continue
            n = len(line.rstrip(b"\r\n"))
            if short and n:
                return False                       # a full line after a short one
            if width is None:
                width = n
            elif n != width:
                short = n < width
                if n > width:
                    return False
    return True


class Genome:
    """A FASTA with its index (names, lengths, file offsets) and GC/N profile, built once and cached in a folder."""

    def __init__(self, path: str | Path, cache: Path, progress=None):
        self.source = Path(path)
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        meta = cache / "genome_index.json"
        stamp = {"source": str(self.source), "size": self.source.stat().st_size, "mtime": int(self.source.stat().st_mtime), "version": INDEX_VERSION}
        info = json.loads(meta.read_text()) if meta.exists() else None
        if not info or info.get("stamp") != stamp:
            info = self._build(stamp, progress)
            meta.write_text(json.dumps(info))
        self.path = Path(info["path"])
        self.seqs = info["seqs"]                    # in file order: {name, length, offset, bases, width, gc, ns}
        self.by_name = {s["name"]: s for s in self.seqs}
        self._gc = array("I"); self._n = array("I")
        raw = (cache / "genome_profile.bin").read_bytes()
        half = len(raw) // 2
        self._gc.frombytes(raw[:half]); self._n.frombytes(raw[half:])

    # ---------------------------------------------------------------- building the index
    def _build(self, stamp: dict, progress) -> dict:
        src = self.source
        plain = not str(src).endswith(".gz") and _even(src)
        target = src if plain else self.cache / "genome.fa"
        total = src.stat().st_size
        seqs, gc_cum, n_cum = [], array("I"), array("I")
        out = None if plain else open(target, "wb")
        cur, pos_out, done = None, 0, 0

        def close_seq():
            # The last bin's running totals, then this sequence's totals.
            if cur is None:
                return
            if out is not None and cur["_buf"]:
                out.write(cur["_buf"] + b"\n")
            gc_cum.append(cur["_gc"]); n_cum.append(cur["_n"])
            cur["gc"] = round(cur["_gc"] / max(1, cur["length"] - cur["_n"]), 4)
            cur["ns"] = cur["_n"]
            for k in ("_gc", "_n", "_buf", "_bin"):
                cur.pop(k)
            seqs.append(cur)

        with _open(src) as fh:
            offset = 0
            for line in fh:
                done += len(line)
                if progress and done % (1 << 24) < len(line):
                    progress(min(99, int(100 * done / max(1, total))), f"Reading the genome: {done / 1e6:.0f} MB")
                if line.startswith(b">"):
                    close_seq()
                    name = (line[1:].split() or [f"seq{len(seqs) + 1}".encode()])[0].decode(errors="replace")
                    if out is not None:
                        out.write(b">" + name.encode() + b"\n"); pos_out = out.tell()
                    cur = {"name": name, "length": 0, "offset": (offset + len(line)) if plain else pos_out, "bases": 0, "width": 0,
                           "profile": len(gc_cum), "_gc": 0, "_n": 0, "_buf": b"", "_bin": 0}
                    gc_cum.append(0); n_cum.append(0)
                    offset += len(line)
                    continue
                offset += len(line)
                if cur is None:
                    continue
                s = line.rstrip(b"\r\n")
                if plain and not cur["bases"] and s:
                    cur["bases"], cur["width"] = len(s), len(line)
                # Intent: count G+C and N per profile bin; a line can cross a bin edge, so split it there.
                i = 0
                while i < len(s):
                    room = PROFILE_BIN - cur["_bin"]
                    piece = s[i:i + room].upper()
                    cur["_gc"] += piece.count(b"G") + piece.count(b"C")
                    cur["_n"] += piece.count(b"N")
                    cur["_bin"] += len(piece); i += len(piece)
                    if cur["_bin"] == PROFILE_BIN:
                        gc_cum.append(cur["_gc"]); n_cum.append(cur["_n"]); cur["_bin"] = 0
                cur["length"] += len(s)
                if out is not None:
                    buf = cur["_buf"] + s
                    while len(buf) >= LINE:
                        out.write(buf[:LINE] + b"\n"); buf = buf[LINE:]
                    cur["_buf"] = buf
            close_seq()
        if out is not None:
            out.close()
            for s in seqs:
                s["bases"], s["width"] = LINE, LINE + 1
        (self.cache / "genome_profile.bin").write_bytes(gc_cum.tobytes() + n_cum.tobytes())
        if not seqs:
            raise ValueError(f"No sequences found in {src.name}. Is it a FASTA file (lines starting with >)?")
        names = [s["name"] for s in seqs]
        if len(set(names)) != len(names):
            dup = next(n for n in names if names.count(n) > 1)
            raise ValueError(f"The name {dup} is used for more than one sequence in {src.name}; each sequence needs its own name.")
        return {"stamp": stamp, "path": str(target), "seqs": seqs}

    # ---------------------------------------------------------------- reading
    def fetch(self, name: str, start: int, end: int) -> str:
        """Bases start..end (0-based, end excluded) of one sequence, as stored (forward strand)."""
        s = self.by_name[name]
        start, end = max(0, start), min(s["length"], end)
        if end <= start:
            return ""
        b, w = s["bases"], s["width"]
        first = s["offset"] + (start // b) * w + start % b
        last = s["offset"] + ((end - 1) // b) * w + (end - 1) % b
        with open(self.path, "rb") as fh:
            fh.seek(first)
            raw = fh.read(last - first + 1)
        return raw.replace(b"\n", b"").replace(b"\r", b"").decode(errors="replace").upper()

    def counts(self, name: str, start: int, end: int) -> tuple[float, float]:
        """(G+C, N) between start and end, from the profile: exact at bin edges, shared out evenly within a bin."""
        s = self.by_name[name]
        start, end = max(0, min(start, s["length"])), max(0, min(end, s["length"]))

        def cum(arr, x):
            k, r = divmod(x, PROFILE_BIN)
            base = s["profile"]
            last_full = (s["length"] // PROFILE_BIN)
            a = arr[base + k]
            if r == 0:
                return a
            # Intent: the next stored total covers a full bin, or the sequence's short last bin.
            span = PROFILE_BIN if k < last_full else s["length"] - k * PROFILE_BIN
            b = arr[base + k + 1]
            return a + (b - a) * r / max(1, span)
        return cum(self._gc, end) - cum(self._gc, start), cum(self._n, end) - cum(self._n, start)
