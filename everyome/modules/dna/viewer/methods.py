"""Draft methods text for a genome viewer run, written from its record (the last export)."""
from __future__ import annotations


def _n(k: int, one: str, many: str | None = None) -> str:
    return f"{k:,} {one if k == 1 else (many or one + 's')}"


def _bp(n: int) -> str:
    return f"{n / 1e6:.2f} Mb" if n >= 1e6 else f"{n / 1e3:.1f} kb" if n >= 1e3 else f"{n} bp"


def methods(rec: dict) -> str:
    hist = (rec.get("session") or {}).get("history", [])
    ex = next((h for h in reversed(hist) if h["action"] == "exported the edited genome"), None)
    if not ex:
        return f"The genome was viewed with the genome viewer of Everyome (version {rec['everyome']}); no edited genome was exported.\n"
    short = next((h["shorter_than"] for h in reversed(hist) if h["action"] == "left out short sequences"), None)
    text = (f"The genome assembly ({ex.get('input_file', 'FASTA')}, {_n(ex['input'], 'sequence')}) was inspected and edited with the genome viewer "
            f"of Everyome (version {rec['everyome']}). ")
    done = []
    if ex["removed"]:
        done.append(f"{_n(ex['removed'], 'sequence')} ({_bp(ex['removed_bases'])}) {'was' if ex['removed'] == 1 else 'were'} left out"
                    + (f", including every sequence shorter than {short:,} bp" if short else ""))
    if ex["scaffolds"]:
        gaps = ex.get("gaps") or []
        gap = f"{gaps[0]:,} N" if len(gaps) == 1 else "runs of N"
        done.append(f"{_n(ex['joined'], 'contig')} {'was' if ex['joined'] == 1 else 'were'} joined by hand into {_n(ex['scaffolds'], 'scaffold')}, "
                    f"with {gap} bases between adjacent contigs to mark gaps of unknown size")
    if ex["reversed"]:
        done.append(f"{_n(ex['reversed'], 'contig')} {'was' if ex['reversed'] == 1 else 'were'} reverse-complemented")
    if ex["renamed"]:
        done.append(f"{_n(ex['renamed'], 'sequence')} {'was' if ex['renamed'] == 1 else 'were'} renamed")
    order = ex.get("order")
    if order in ("length", "name", "by hand"):
        done.append({"length": "sequences were ordered by length, longest first", "name": "sequences were ordered by name",
                     "by hand": "sequences were put in order by hand"}[order])
    if done:
        text += done[0][0].upper() + done[0][1:] + ("; " + "; ".join(done[1:]) if len(done) > 1 else "") + ". "
    text += (f"The edited genome has {_n(ex['output'], 'sequence')} totalling {_bp(ex['bases'])} (N50 {_bp(ex['n50'])}). "
             "How each output sequence was built from the input contigs is given in AGP 2.1 format, with a table of input and output names")
    lifted = list((ex.get("lifted") or {}).keys())
    if lifted:
        text += (f"; {'the track' if len(lifted) == 1 else 'the tracks'} {_and(lifted)} {'was' if len(lifted) == 1 else 'were'} moved onto the new "
                 "sequences, keeping each feature's position and strand")
    text += "."
    if ex.get("not_moved"):
        nm = ex["not_moved"]
        text += f" {'The track' if len(nm) == 1 else 'The tracks'} {_and(nm)} (signal or variants) {'was' if len(nm) == 1 else 'were'} not moved and should be made again on the edited genome."
    if ex.get("bookmarks"):
        text += f" {_n(ex['bookmarks'], 'region')} marked while browsing {'is' if ex['bookmarks'] == 1 else 'are'} given as BED."
    return text + "\n"


def _and(xs: list) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
