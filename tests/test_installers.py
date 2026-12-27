"""The downloadable apps' build files (installers/) agree with each other, the release workflow and the website.
The builds themselves run on GitHub's Mac and Windows machines (.github/workflows/installers.yml)."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INST = ROOT / "installers"
# Intent: these files are in the repository, not the package (the release tests run against the installed package).
if not (INST / "fetch_uv.py").exists():
    pytest.skip("installers/ is in the repository, not the package", allow_module_level=True)
sys.path.insert(0, str(INST))
import fetch_uv  # noqa: E402


def test_uv_is_pinned_by_checksum_for_every_platform_built():
    pin = json.loads((INST / "uv.json").read_text())
    for names in fetch_uv.TARGETS.values():
        for name in names:
            entry = pin["files"][name]
            assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
            assert entry["url"] == f"https://github.com/astral-sh/uv/releases/download/{pin['version']}/{name}"


def test_windows_installer_lists_files_that_exist():
    iss = (INST / "windows" / "everyome.iss").read_text()
    assert "AppId={{CDA5632A-64A7-4FB8-816F-A49415AE1671}" in iss  # Intent: never changes, or upgrades break
    for src in re.findall(r'^Source: "([^"]+)"', iss, re.M):
        if not src.startswith("{#Build}"):
            assert (INST / "windows" / src.replace("\\", "/")).resolve().exists(), src
    assert "PrivilegesRequired=lowest" in iss


def test_windows_setup_script_has_windows_line_endings():
    # Intent: cmd.exe can miss labels (goto failed) in a batch file with Unix line endings; .gitattributes keeps CRLF.
    attrs = (ROOT / ".gitattributes").read_text()
    assert re.search(r"^installers/windows/\*\.cmd\s+text eol=crlf", attrs, re.M)


def test_mac_and_windows_install_the_same_everyome():
    swift = (ROOT / "apple" / "Mac" / "Sources" / "Setup.swift").read_text()
    cmd = (INST / "windows" / "setup.cmd").read_text()
    assert '"everyome[all]>=\\(version)"' in swift and '"SPEC=everyome[all,window]>=%VERSION%"' in cmd
    for words in ['"python", "install", "3.12"', '"venv", "--allow-existing", "--python", "3.12"']:
        assert words in swift
    assert "python install 3.12" in cmd and 'set "PY=3.12"' in cmd and 'venv --allow-existing --python "%PY%"' in cmd
    # Intent: both trust the system's certificates (networks that inspect HTTPS) and keep Python inside Everyome's folder.
    for words in ('UV_TLS_CA_STORE', 'UV_PYTHON_INSTALL_BIN'):
        assert f'set "{words}=' in cmd and f'env["{words}"]' in swift


def test_windows_setup_says_what_went_wrong():
    """setup.cmd runs hidden, so the installer's message comes from its exit code; the two must agree."""
    cmd = (INST / "windows" / "setup.cmd").read_text()
    iss = (INST / "windows" / "everyome.iss").read_text()
    for label, code in (("blocked", 2), ("nopython", 3), ("failed", 1)):
        body = cmd.split(f"\n:{label}\n", 1)[1].split("\n:", 1)[0]
        assert f"exit /b {code}" in body
    assert "Code = 2" in iss and "Code = 3" in iss
    # Intent: every goto and call has its label.
    labels = set(re.findall(r"^:(\w+)", cmd, re.M))
    assert set(re.findall(r"(?:goto|call) :?(\w+)", cmd)) <= labels


def test_download_buttons_match_the_release_files():
    site = (ROOT / "site" / "index.html").read_text()
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    # Intent: the buttons go through get.everyome.app (site/counter, which counts website downloads), and the
    # counter forwards each one to a file the release really has.
    counter = (ROOT / "site" / "counter" / "src" / "index.js").read_text()
    assert "Everyome/everyome/releases/latest/download/" in counter
    for path, name in [("mac", "Everyome.dmg"), ("windows", "Everyome-Setup.exe")]:
        assert f'href="https://get.everyome.app/{path}"' in site
        assert f'{path}: "{name}"' in counter
        assert f"apps/{name}" in release


def test_windows_uses_git_bash_never_wsl(monkeypatch, tmp_path):
    # Intent: on Windows, This computer and the demo cluster use Git for Windows' bash; System32's bash.exe would run
    # commands inside WSL's Linux instead, and no bash at all gets a plain message.
    from everyome.core import backends
    monkeypatch.setattr(backends.os, "name", "nt")
    monkeypatch.setattr(backends.shutil, "which", lambda _: r"C:\Windows\System32\bash.exe")
    for k in ["ProgramFiles", "ProgramW6432", "LOCALAPPDATA"]:
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError, match="Git for Windows"):
        backends.find_bash()
    git = tmp_path / "Git" / "bin" / "bash.exe"
    git.parent.mkdir(parents=True)
    git.write_text("")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert backends.find_bash() == str(git)
