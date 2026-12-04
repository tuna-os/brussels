"""Relative links and repo paths in changed Markdown must resolve.

Scope (tuna-os/tromso#467 ruling, item 3): only the *.md files that the change
modifies against the PR base are checked, so debt in untouched files does not
fail unrelated PRs.

Base selection: $DOC_REFS_BASE (a git ref; CI sets it to the PR base), else the
first of upstream/main, origin/main, main that exists. Uncommitted and
untracked *.md files are checked too. With no base available the repo test
skips, because there is nothing to compare with.

Check 1: each `[text](path)` / `[text](path#anchor)` link that is not a URL or
a bare #anchor resolves from the directory of the file that holds it.
Check 2: each backticked token with a "/" whose first segment is a top-level
entry of this repository resolves from the repository root.
Fenced code blocks are skipped. Intended exceptions live in
tests/doc-references-allow.txt, each with a reason. No network access.
"""

import os
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

import pytest

REPO = Path(__file__).resolve().parents[2]
ALLOWLIST = REPO / "tests" / "doc-references-allow.txt"

LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|!\[[^\]]*\]\(\s*<?([^)\s>]+)>?")
TICK_RE = re.compile(r"`([^`\n]+)`")
URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
PATH_RE = re.compile(r"^[A-Za-z0-9_.@+-][A-Za-z0-9_.@+/-]*$")
LINENO_RE = re.compile(r":\d+(-\d+)?$")


def load_allowlist(path=ALLOWLIST):
    """Return {(md_file_or_*, reference)}. An entry without a reason is an error."""
    entries = set()
    if not path.is_file():
        return entries
    for n, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("::")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"{path.name}:{n}: want '<file|*> :: <reference> :: <reason>'")
        entries.add((parts[0], parts[1]))
    return entries


def _strip_fences(text):
    """Yield (lineno, line) outside fenced code blocks."""
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            marker = m.group(1)
            if fence is None:
                fence = marker[0] * 3
            elif marker[0] == fence[0]:
                fence = None
            continue
        if fence is None:
            yield n, line


def check_file(md, root, allow=frozenset()):
    """Return a list of 'file:line: message' failures for one Markdown file."""
    root = Path(root).resolve()
    md = Path(md)
    rel = md.resolve().relative_to(root).as_posix()
    tops = {p.name for p in root.iterdir() if p.name != ".git"}
    errors = []

    def allowed(ref):
        return (rel, ref) in allow or ("*", ref) in allow

    for n, line in _strip_fences(md.read_text(encoding="utf-8", errors="replace")):
        for m in LINK_RE.finditer(line):
            ref = m.group(1) or m.group(2)
            if ref.startswith("#") or URL_RE.match(ref) or ref.startswith("//"):
                continue
            target = unquote(re.split(r"[#?]", ref, maxsplit=1)[0])
            if not target or allowed(ref):
                continue
            base = root if target.startswith("/") else md.resolve().parent
            if not (base / target.lstrip("/")).resolve().exists():
                errors.append(f"{rel}:{n}: link does not resolve: {ref}")
        for m in TICK_RE.finditer(line):
            tok = m.group(1).strip()
            if "/" not in tok or not PATH_RE.match(tok):
                continue
            if any(c in tok for c in "*<>{}$"):
                continue
            path = LINENO_RE.sub("", tok).rstrip("/")
            if path.startswith("/") or path.split("/")[0] not in tops:
                continue
            if allowed(tok) or allowed(path):
                continue
            if not (root / path).exists():
                errors.append(f"{rel}:{n}: path does not exist: {tok}")
    return errors


def check_files(files, root, allow=frozenset()):
    errors = []
    for f in files:
        errors += check_file(f, root, allow)
    return errors


def _git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)


def changed_markdown():
    """Return (files, base) or (None, None) if no base is available."""
    candidates = [os.environ.get("DOC_REFS_BASE", "")] if os.environ.get("DOC_REFS_BASE") else [
        "upstream/main", "origin/main", "main"]
    for base in candidates:
        if _git("rev-parse", "--verify", "--quiet", base + "^{commit}").returncode != 0:
            continue
        diff = _git("diff", "--name-only", "--diff-filter=d", f"{base}...HEAD", "--", "*.md")
        if diff.returncode != 0:
            continue
        names = set(diff.stdout.split())
        names |= set(_git("diff", "--name-only", "--diff-filter=d", "HEAD", "--", "*.md").stdout.split())
        names |= set(_git("ls-files", "--others", "--exclude-standard", "--", "*.md").stdout.split())
        return sorted(REPO / n for n in names if (REPO / n).is_file()), base
    return None, None


def test_changed_markdown_references_resolve():
    files, base = changed_markdown()
    if files is None:
        pytest.skip("no base ref (set DOC_REFS_BASE) to find changed Markdown")
    errors = check_files(files, REPO, load_allowlist())
    assert not errors, f"unresolved references in Markdown changed against {base}:\n" + "\n".join(errors)


def test_allowlist_entries_have_reasons():
    load_allowlist()


# --- self-test -------------------------------------------------------------

def _tree(tmp_path, body):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "real.sh").write_text("")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "other.md").write_text("")
    doc = tmp_path / "docs" / "page.md"
    doc.write_text(body)
    return doc


def test_resolver_fails_on_broken_link_and_missing_path(tmp_path):
    doc = _tree(tmp_path, "intro\n[gone](missing.md)\nrun `scripts/deleted.sh` now\n")
    errors = check_file(doc, tmp_path)
    assert len(errors) == 2
    assert "docs/page.md:2: link does not resolve: missing.md" in errors[0]
    assert "docs/page.md:3: path does not exist: scripts/deleted.sh" in errors[1]


def test_resolver_passes_on_good_references(tmp_path):
    doc = _tree(tmp_path, (
        "[ok](other.md#top) [web](https://example.org/x) [anchor](#here)\n"
        "run `scripts/real.sh` or `scripts/real.sh:12` or `scripts/*.sh`\n"
        "`nodir/file.sh` is not a repo top-level path\n"
        "```\n[x](nothing.md) `scripts/nope.sh`\n```\n"
    ))
    assert check_file(doc, tmp_path) == []


def test_allowlist_suppresses_entry(tmp_path):
    doc = _tree(tmp_path, "`scripts/built-at-runtime.sh`\n")
    assert check_file(doc, tmp_path)
    assert check_file(doc, tmp_path, {("docs/page.md", "scripts/built-at-runtime.sh")}) == []


def test_allowlist_requires_reason(tmp_path):
    f = tmp_path / "allow.txt"
    f.write_text("* :: scripts/x.sh\n")
    with pytest.raises(ValueError):
        load_allowlist(f)
