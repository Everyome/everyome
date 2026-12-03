"""The edited genome: which sequences are kept, in what order, under what names, and which contigs they are made of.

A layout is a list of sequences. Each has a name, a hidden flag and its parts: the input contigs it is built from,
in order, each read forwards or reverse-complemented, with a run of N bases (its gap) before every part but the
first. An unedited genome is one part per sequence; joining contigs makes a scaffold of several parts.

Every edit is a pure function from one layout to the next, so the engine can undo by replaying all edits but the
last, and a repeat of the run gives the same genome. Coordinates are 0-based with the end excluded.
"""
from __future__ import annotations

import copy
import re

NAME = re.compile(r"^[^\s>,;]{1,200}$")


def initial(seqs: list[dict]) -> dict:
    return {"seqs": [{"name": s["name"], "hidden": False, "parts": [{"contig": s["name"], "rev": False, "gap": 0}]} for s in seqs]}


def length(seq: dict, lengths: dict) -> int:
    return sum(p["gap"] + lengths[p["contig"]] for p in seq["parts"])


def placed(seq: dict, lengths: dict) -> list[dict]:
    """Each part with where it sits in the sequence: {contig, rev, gap, start, end} (start..end are its own bases)."""
    out, x = [], 0
    for p in seq["parts"]:
        x += p["gap"]
        out.append({**p, "start": x, "end": x + lengths[p["contig"]]})
        x += lengths[p["contig"]]
    return out


def where(layout: dict, lengths: dict) -> dict:
    """contig -> (sequence name, offset of the part, contig length, reversed, hidden): to move features onto the layout."""
    out = {}
    for s in layout["seqs"]:
        for p in placed(s, lengths):
            out[p["contig"]] = (s["name"], p["start"], p["end"] - p["start"], p["rev"], s["hidden"])
    return out


def lift(w: tuple, start: int, end: int, strand: str = ".") -> tuple[int, int, str]:
    """An interval on a contig, moved onto its sequence in the layout (flipped if the part is reverse-complemented)."""
    _, off, n, rev, _ = w
    if not rev:
        return off + start, off + end, strand
    return off + n - end, off + n - start, {"+": "-", "-": "+"}.get(strand, strand)


def n50(lengths: list[int]) -> int:
    ls, total, acc = sorted(lengths, reverse=True), sum(lengths), 0
    for x in ls:
        acc += x
        if acc * 2 >= total:
            return x
    return 0


def _natural(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _find(layout: dict, name: str) -> int:
    for i, s in enumerate(layout["seqs"]):
        if s["name"] == name:
            return i
    raise ValueError(f"No sequence called {name}.")


def _check_name(layout: dict, new: str, allow: set = frozenset()) -> str:
    new = (new or "").strip()
    if not NAME.match(new):
        raise ValueError(f"'{new}' can't be a sequence name: use letters, numbers and symbols such as _ . - | : with no spaces (up to 200 characters).")
    if new not in allow and any(s["name"] == new for s in layout["seqs"]):
        raise ValueError(f"There is already a sequence called {new}.")
    return new


# ---------------------------------------------------------------------------------------------------- edits
def rename(layout, lengths, name: str, new: str):
    i = _find(layout, name)
    layout["seqs"][i]["name"] = _check_name(layout, new, {name})
    return layout


def rename_many(layout, lengths, names: dict):
    """Rename several at once ({old: new}), for example from a pasted table; names may swap."""
    if not names:
        raise ValueError("Give at least one name to change.")
    current = {s["name"] for s in layout["seqs"]}
    missing = [o for o in names if o not in current]
    if missing:
        raise ValueError(f"No sequence called {missing[0]}.")
    final = (current - set(names)) | {_check_name({"seqs": []}, n) for n in names.values()}
    if len(final) != len(current):
        raise ValueError("Two sequences would end up with the same name.")
    for s in layout["seqs"]:
        if s["name"] in names:
            s["name"] = names[s["name"]].strip()
    return layout


def reverse(layout, lengths, name: str):
    """Reverse-complement a sequence: its parts in the opposite order, each flipped, with the same gaps between them."""
    s = layout["seqs"][_find(layout, name)]
    old = s["parts"]
    s["parts"] = [{"contig": p["contig"], "rev": not p["rev"], "gap": old[len(old) - i]["gap"] if i else 0} for i, p in enumerate(reversed(old))]
    return layout


def hide(layout, lengths, names: list[str], hidden: bool = True):
    for n in names:
        layout["seqs"][_find(layout, n)]["hidden"] = bool(hidden)
    return layout


def hide_shorter(layout, lengths, min_length: int):
    """Leave out every sequence shorter than this (already hidden ones stay hidden; longer ones are not changed)."""
    for s in layout["seqs"]:
        if length(s, lengths) < int(min_length):
            s["hidden"] = True
    return layout


def sort(layout, lengths, by: str = "length"):
    """Order by length (longest first), by name (numbers in order: chr2 before chr10) or back to the input order."""
    if by == "length":
        layout["seqs"].sort(key=lambda s: -length(s, lengths))
    elif by == "name":
        layout["seqs"].sort(key=lambda s: _natural(s["name"]))
    elif by == "input":
        order = {c: i for i, c in enumerate(lengths)}
        layout["seqs"].sort(key=lambda s: order[s["parts"][0]["contig"]])
    else:
        raise ValueError("Sort by length, name or input.")
    return layout


def move(layout, lengths, name: str, index: int):
    s = layout["seqs"].pop(_find(layout, name))
    layout["seqs"].insert(max(0, min(int(index), len(layout["seqs"]))), s)
    return layout


def join(layout, lengths, names: list[str], name: str, gap: int = 100):
    """Join sequences, in the order given, into one scaffold with `gap` Ns between them. It takes the first one's place."""
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError("Choose at least two different sequences to join.")
    idx = [_find(layout, n) for n in names]
    if any(layout["seqs"][i]["hidden"] for i in idx):
        raise ValueError("Show the left-out sequences again before joining them.")
    gap = int(gap)
    if gap < 0:
        raise ValueError("The gap can't be negative.")
    new = _check_name(layout, name, set(names))
    parts = []
    for k, i in enumerate(idx):
        for j, p in enumerate(layout["seqs"][i]["parts"]):
            parts.append({**p, "gap": p["gap"] if j else (gap if k else 0)})
    at = min(idx)
    keep = [s for i, s in enumerate(layout["seqs"]) if i not in idx]
    keep.insert(sum(1 for i in range(at) if i not in idx), {"name": new, "hidden": False, "parts": parts})
    layout["seqs"] = keep
    return layout


def split(layout, lengths, name: str):
    """Break a scaffold back into its contigs (each keeps its orientation and takes its input name)."""
    i = _find(layout, name)
    s = layout["seqs"][i]
    if len(s["parts"]) < 2:
        raise ValueError(f"{name} is a single contig; there is nothing to split.")
    taken = {x["name"] for x in layout["seqs"]} - {name}
    out = []
    for p in s["parts"]:
        n, k = p["contig"], 2
        while n in taken:
            n, k = f"{p['contig']}_{k}", k + 1
        taken.add(n)
        out.append({"name": n, "hidden": s["hidden"], "parts": [{**p, "gap": 0}]})
    layout["seqs"][i:i + 1] = out
    return layout


EDITS = {"rename": rename, "rename_many": rename_many, "reverse": reverse, "hide": hide, "hide_shorter": hide_shorter, "sort": sort,
         "move": move, "join": join, "split": split}


def apply(layout: dict, lengths: dict, method: str, args: dict) -> dict:
    """The layout after one edit (the input is left unchanged, so a failed edit changes nothing)."""
    return EDITS[method](copy.deepcopy(layout), lengths, **args)


def changes(start: dict, end: dict, lengths: dict) -> dict:
    """What the edits did overall, for the run record and the methods text."""
    kept = [s for s in end["seqs"] if not s["hidden"]]
    gone = [s for s in end["seqs"] if s["hidden"]]
    scaffolds = [s for s in kept if len(s["parts"]) > 1]
    gaps = sorted({p["gap"] for s in scaffolds for p in s["parts"][1:]})
    first = [s["name"] for s in start["seqs"]]
    return {"input": len(start["seqs"]), "output": len(kept), "removed": len(gone), "removed_bases": sum(length(s, lengths) for s in gone),
            "renamed": sum(1 for s in kept if len(s["parts"]) == 1 and s["name"] != s["parts"][0]["contig"]),
            "reversed": sum(1 for s in kept for p in s["parts"] if p["rev"]),
            "scaffolds": len(scaffolds), "joined": sum(len(s["parts"]) for s in scaffolds), "gaps": gaps,
            "reordered": [s["parts"][0]["contig"] for s in kept] != [n for n in first if n in {s["parts"][0]["contig"] for s in kept}],
            "bases": sum(length(s, lengths) for s in kept), "n50": n50([length(s, lengths) for s in kept])}
