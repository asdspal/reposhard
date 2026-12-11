"""Acceptance test for the viewer page statics (M7.3, R-024)."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "viewer" / "web"
PKG = Path("/home/pauli/wspace/devpost/neo4j/relate/surfaces/relate-wasm/pkg")

MICROCOPY = ("The shard stayed on this computer; no network request was made "
             "after the page assets loaded.")


def test_page_exists_and_microcopy_exact():
    html = WEB / "index.html"
    assert html.exists(), "viewer/web/index.html missing"
    text = html.read_text()
    assert MICROCOPY in text, "the microcopy must match OD-006 item 12 byte for byte"


def test_no_external_url():
    for name in ("index.html", "viewer.js"):
        text = (WEB / name).read_text()
        urls = re.findall(r"https?://[^\s\"'<>)]+" , text)
        assert not urls, f"external URLs in {name}: {urls}"


def test_open_disabled_during_read():
    js = (WEB / "viewer.js").read_text()
    assert "arrayBuffer" in js, "the file must be read with file.arrayBuffer()"
    assert "openBundle" in js, "the bytes must go to RelateDb.openBundle"
    # Open is disabled while a read runs
    assert re.search(r"open\.disabled\s*=\s*true|openBtn\.disabled\s*=\s*true", js), \
        "Open is not disabled in the read code path"


def test_package_files_copied_unchanged():
    for name in ("relate.js", "relate_bg.wasm", "envelope.js"):
        copied = WEB / name
        assert copied.exists(), f"{name} not copied into viewer/web"
        want = hashlib.sha256((PKG / name).read_bytes()).hexdigest()
        got = hashlib.sha256(copied.read_bytes()).hexdigest()
        assert got == want, f"{name} differs from the built package"


def test_wasm_snippets_copied():
    """relate.js imports ./snippets/relate-wasm-*/js/opfs.js — the module graph
    fails to load in the browser without it."""
    import shutil
    src = PKG / "snippets"
    dst = WEB / "snippets"
    assert dst.is_dir(), "viewer/web/snippets missing — relate.js cannot load"
    for path in src.rglob("*"):
        if path.is_file():
            rel = path.relative_to(src)
            assert (dst / rel).exists(), f"snippets/{rel} not copied"
            assert (dst / rel).read_bytes() == path.read_bytes(), rel


def test_no_service_worker_or_external_fetch():
    js = (WEB / "viewer.js").read_text()
    assert "fetch(" not in js, "the viewer must not fetch after assets load"
    assert "XMLHttpRequest" not in js
    assert "serviceWorker" not in (WEB / "index.html").read_text()
