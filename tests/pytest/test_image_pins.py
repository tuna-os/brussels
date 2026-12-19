"""Guard: third-party container images run by this repo are pinned by digest.

A tag is a name the upstream registry can repoint; a digest is content.
Covers workflows, the Justfiles, Containerfiles and tools/ (tuna-os/brussels#287).
Images published by tuna-os itself (ghcr.io/tuna-os/...) are exempt.

Stdlib only.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}")
# Any registry-qualified image reference (host with a dot, then a path).
IMAGE = re.compile(
    r"(?<![\w./-])((?:registry\.gitlab\.com|quay\.io|docker\.io|ghcr\.io|gcr\.io"
    r"|[\w-]+\.pkg\.dev)/[\w./-]+(?::[\w.-]+)?(?:@sha256:[0-9a-f]+)?)"
)
FROM = re.compile(r"^FROM\s+(?:--platform=\S+\s+)?(\S+)", re.M)


def _files():
    yield from (REPO / ".github" / "workflows").glob("*.yml")
    yield from [REPO / "Justfile", REPO / "iso.justfile"]
    yield from (REPO / "just").glob("*.just")
    yield from REPO.glob("**/Containerfile*")
    yield from (REPO / "tools").glob("*.py")
    yield from (REPO / "scripts").glob("*")
    yield from (REPO / ".github" / "actions").glob("**/*.yml")


def _refs(path):
    text = path.read_text()
    text = re.sub(r"([\"'])\s*\n\s*([\"'])", "", text)
    # Prose is not a pull: skip comment and echo lines.
    code = "\n".join(
        ln for ln in text.splitlines() if not re.match(r"\s*(#|echo\b)", ln) and "echo " not in ln
    )
    for m in IMAGE.finditer(code):
        yield m.group(1).rstrip(".")
    if path.name.startswith("Containerfile"):
        stages = set(re.findall(r"\bAS\s+(\S+)", text, re.I))
        for ref in FROM.findall(text):
            if ref not in stages and ref != "scratch" and "$" not in ref:
                yield ref


def test_images_are_pinned_by_digest():
    bad = [
        f"{p.relative_to(REPO)}: {r}"
        for p in _files()
        if p.is_file()
        for r in _refs(p)
        if not DIGEST.search(r) and not r.startswith("ghcr.io/tuna-os")
    ]
    assert not bad, "image reference without @sha256 digest:\n" + "\n".join(bad)
