"""Gather what the Everyome Pocket app bundles, so it works with no network: the Pocket web app, the catalogue
(suites, picker rules, manuals, guides) and the playground scripts.

    python apple/build_web.py [OUT]        (default apple/Pocket/Web; Xcode runs this before each build)

The app's scheme handler (apple/Shared/WebBundle.swift) serves OUT at everyome-app://localhost/, with two paths
mapped as the Everyome server has them:
  /api/pocket/catalogue                -> catalogue.json
  /api/modules/<module>/playground/<n> -> playground/<module>/<n>.js
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

STATIC = ROOT / "everyome" / "static"
# Intent: only what the Pocket page loads; nothing for analyses.
FILES = ["pocket.html", "pocket.js", "app.js", "notebook.js", "tools.js", "app.css", "themes.json", "favicon.svg", "apple-touch-icon.png"]


def build(out: Path) -> dict:
    from everyome.core import pocket, server
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for f in FILES:
        shutil.copy2(STATIC / f, out / f)
    shutil.copytree(STATIC / "fonts", out / "fonts")
    cat = pocket.catalogue(server.S.suites, server.S.modules)
    (out / "catalogue.json").write_text(json.dumps(cat))
    n_scripts = 0
    for m in server.S.modules.values():
        pg = (m.learn.get("playground") or {}) if m.source == "everyome" else {}
        for i, f in enumerate(pg.get("scripts", [])):
            d = out / "playground" / m.id
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{i}.js").write_text((m.dir / f).read_text())
            n_scripts += 1
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    return {"out": str(out), "modules": len(cat["modules"]), "manuals": len(cat["manuals"]), "playground_scripts": n_scripts,
            "megabytes": round(size / 1e6, 1)}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "apple" / "Pocket" / "Web"
    print(json.dumps(build(out), indent=1))
