"""Guard: third-party container images run by this repo are pinned by digest.

A tag is a name the upstream registry can repoint; a digest is content.
Covers workflows, the Justfiles, Containerfiles and tools/ (tuna-os/brussels#287).
Images published by tuna-os itself (ghcr.io/tuna-os/...) are exempt.

Stdlib only.
"""

import re
import tempfile
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}")
# Any registry-qualified image reference (host with a dot, then a path).
IMAGE = re.compile(
    r"(?<![\w./-])((?:registry\.gitlab\.com|quay\.io|docker\.io|ghcr\.io|gcr\.io"
    r"|[\w-]+\.pkg\.dev)/[\w./-]+(?::[\w.-]+)?(?:@sha256:[0-9a-f]+)?)"
)
FROM = re.compile(r"^FROM\s+(?:--platform=\S+\s+)?(\S+)", re.M)

# Added on main after this branch forked; offline --pull=never developer fixture
# gated on DAKOTA_OWNERSHIP_REAL_BST=1. Cannot be pinned on this branch without
# an add/add merge conflict with main; pin it once this PR lands or main is merged.
_EXEMPT_FILES = {
    "scripts/test_ownership_buildstream.py",
}


def _files():
    candidates = (
        *(REPO / ".github" / "workflows").glob("*.yml"),
        REPO / "Justfile",
        REPO / "iso.justfile",
        *(REPO / "just").glob("*.just"),
        *REPO.glob("**/Containerfile*"),
        *(REPO / "tools").glob("*.py"),
        *(REPO / "scripts").glob("*"),
        *(REPO / ".github" / "actions").glob("**/*.yml"),
    )
    for path in candidates:
        if path.is_file() and path.relative_to(REPO).as_posix() not in _EXEMPT_FILES:
            yield path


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


def _check_temp_script(name, content):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir()
        (root / "scripts" / name).write_text(content)
        with patch(f"{__name__}.REPO", root):
            test_images_are_pinned_by_digest()


def test_unpinned_script_is_rejected():
    try:
        _check_temp_script(
            "deploy.sh",
            "podman pull registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/bst2:latest\n",
        )
    except AssertionError as exc:
        assert "scripts/deploy.sh" in str(exc)
    else:
        raise AssertionError("expected unpinned script to fail")


def test_ownership_buildstream_fixture_is_exempt_until_pinned_on_main():
    _check_temp_script(
        "test_ownership_buildstream.py",
        'IMAGE = "registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/bst2"\n',
    )
