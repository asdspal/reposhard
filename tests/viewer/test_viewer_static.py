"""Acceptance test for the viewer page statics (M7.3, R-024)."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "viewer" / "web"
PKG = Path("/home/pauli/wspace/devpost/neo4j/relate/surfaces/relate-wasm/pkg")

MICROCOPY = ("A shard you open never leaves this machine")


def test_page_exists_and_microcopy_exact():
    html = WEB / "index.html"
    assert html.exists(), "viewer/web/index.html missing"
    text = html.read_text()
    assert MICROCOPY in text, "the microcopy must match OD-006 item 12 byte for byte"


def test_no_external_url():
    """No external *resource* may be loaded by the page: scripts, stylesheets,
    images, fonts, frames. Anchor hrefs to the project's GitHub pages are
    user-initiated navigation, not requests the page makes — the zero-network
    contract (proven in T-024) is about what the page fetches, and a user
    clicking a link has deliberately left the page."""
    for name in ("index.html", "viewer.js", "explorer.js"):
        text = (WEB / name).read_text()
        resources = []
        # resource-loading elements only — anchor hrefs are user navigation
        resources += re.findall(
            r'<(?:script|link|img|iframe|source|video|audio|embed)\b[^>]*'
            r'(?:src|href)=["\'](https?://[^"\']+)["\']', text)
        resources += re.findall(r'url\(["\']?(https?://[^)"\']+)', text)
        resources += re.findall(r'import\s*\(?\s*["\'](https?://[^"\']+)', text)
        assert not resources, f"external resources in {name}: {resources}"
    # fonts must be self-hosted under viewer/web/fonts
    html = (WEB / "index.html").read_text()
    assert "fonts/space-grotesk" in html, "display font must be self-hosted"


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
    src = PKG / "snippets"
    dst = WEB / "snippets"
    assert dst.is_dir(), "viewer/web/snippets missing — relate.js cannot load"
    for path in src.rglob("*"):
        if path.is_file():
            rel = path.relative_to(src)
            assert (dst / rel).exists(), f"snippets/{rel} not copied"
            assert (dst / rel).read_bytes() == path.read_bytes(), rel


def test_no_service_worker_or_external_fetch():
    """The user's shard bytes never travel: openBytes receives them from the
    file input's arrayBuffer(), and no fetch/XHR carries them. The one fetch in
    the page loads a *public sample* shard from this same static host when the
    user explicitly clicks a sample button — user files never touch it. T-024
    proves the stricter property end-to-end: zero network requests after the
    file input is set."""
    js = (WEB / "viewer.js").read_text()
    fetches = re.findall(r'fetch\(([^)]*)\)', js)
    assert fetches, "the sample-shard fetch is gone — the sample buttons are dead"
    for call in fetches:
        assert "shards/" in call and "http" not in call, \
            f"fetch target is not a same-origin sample shard: {call}"
    assert "XMLHttpRequest" not in js
    assert "serviceWorker" not in (WEB / "index.html").read_text()
    # the user-file path reads bytes locally, never through fetch
    assert "arrayBuffer" in js
