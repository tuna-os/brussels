"""Every Markdown page under docs/ must be linked from another tracked page.

A reader who starts at README.md or docs/README.md can only find a page that
some other Markdown file links to by a relative link. A link to a directory
counts for the files under it. Archive folders are not meant to be indexed
and are listed in ARCHIVE_DIRS. Links inside fenced code blocks and code
spans do not count. See issue #309.
"""

import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

REPO = Path(__file__).resolve().parents[2]

# Folders of historical reports that are deliberately not indexed.
ARCHIVE_DIRS = ("docs/reference/", "docs/technical/")

FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
CODE_SPAN_RE = re.compile(r"(`+)(?:(?!\1).)+?\1")
# [text](target) and reference definitions [id]: target
LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*)?\)")
REFDEF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)", re.M)


def tracked_markdown():
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.md"],
        cwd=REPO, check=True, capture_output=True, text=True,
    ).stdout
    return [p for p in out.split("\0") if p and (REPO / p).is_file()]


def link_targets(text):
    """Yield link targets found outside fenced blocks and code spans."""
    kept, fence = [], None
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        kept.append(CODE_SPAN_RE.sub("", line))
    body = "\n".join(kept)
    yield from LINK_RE.findall(body)
    yield from REFDEF_RE.findall(body)


def resolve(source, target):
    target = unquote(target.split("#", 1)[0].split("?", 1)[0])
    if not target or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("//"):
        return None
    base = PurePosixPath(source).parent
    parts = []
    joined = PurePosixPath(target[1:]) if target.startswith("/") else base / target
    for part in joined.parts:
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def unreachable(files):
    files = list(files)
    linked = set()
    for src in files:
        text = (REPO / src).read_text(encoding="utf-8", errors="replace")
        for t in link_targets(text):
            dest = resolve(src, t)
            if dest and dest != src:
                linked.add(dest.rstrip("/"))

    def is_linked(page):
        if page in linked:
            return True
        # a link to a directory covers the pages under it
        return any(page.startswith(d + "/") for d in linked)

    return [
        f for f in files
        if f.startswith("docs/") and not f.startswith(ARCHIVE_DIRS)
        and not is_linked(f)
    ]


def test_every_docs_page_is_linked_from_another_page():
    orphans = unreachable(tracked_markdown())
    assert not orphans, (
        "These docs pages have no relative Markdown link from any other "
        "tracked .md file. Link them from docs/README.md (or README.md), or "
        "add their folder to ARCHIVE_DIRS if it is an archive:\n  "
        + "\n  ".join(orphans)
    )


def test_archive_dirs_exist():
    for d in ARCHIVE_DIRS:
        assert (REPO / d).is_dir(), f"{d} no longer exists; drop it from ARCHIVE_DIRS"


def _write(tmp_path, monkeypatch, files):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    monkeypatch.setattr(__import__(__name__), "REPO", tmp_path, raising=False)
    return list(files)


def test_detects_orphan_and_accepts_links(tmp_path, monkeypatch):
    files = _write(tmp_path, monkeypatch, {
        "README.md": "[idx](docs/README.md)\n",
        "docs/README.md": "[a](a.md) and [b](sub/)\n",
        "docs/a.md": "# a\n",
        "docs/sub/b.md": "# b\n",
        "docs/orphan.md": "# o\n",
    })
    assert unreachable(files) == ["docs/orphan.md"]


def test_fenced_and_code_span_links_do_not_count(tmp_path, monkeypatch):
    files = _write(tmp_path, monkeypatch, {
        "README.md": "`[x](docs/x.md)`\n```\n[y](docs/y.md)\n```\n",
        "docs/x.md": "# x\n",
        "docs/y.md": "# y\n",
    })
    assert unreachable(files) == ["docs/x.md", "docs/y.md"]


def test_archive_dirs_and_self_links_are_skipped(tmp_path, monkeypatch):
    files = _write(tmp_path, monkeypatch, {
        "docs/reference/old.md": "# old\n",
        "docs/self.md": "[me](self.md)\n",
    })
    assert unreachable(files) == ["docs/self.md"]
