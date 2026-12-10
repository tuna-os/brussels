"""Guard: SECURITY.md names every remote cache that the build reads.

BuildStream takes a part of the image from a remote cache by cache key and
checks no signature on it, so each server in the build configuration can
change what is in the published image. SECURITY.md is where a person who
checks the image signatures learns that. A server added to the build
configuration and not to that page is trust that nobody wrote down.

See issue #386. Stdlib only.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

REPO = Path(__file__).resolve().parents[2]

# Files that give BuildStream its remote caches in CI.
CONFIGS = (
    "buildstream-ci.conf",
    "project.conf",
    ".github/actions/generate-bst-ci-config/action.yml",
)

URL_RE = re.compile(r"^\s*(?:-\s+)?url:\s*(\S+)")
SERVER_RE = re.compile(r"^\s*-\s+url:\s*(\S+)")


def remote_hosts(text):
    """Hosts of every `url:` entry that is not in a comment."""
    hosts = set()
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = URL_RE.match(line)
        if m and "://" in m.group(1):
            hosts.add(urlsplit(m.group(1)).hostname)
    return hosts


def security_section():
    text = (REPO / "SECURITY.md").read_text()
    m = re.search(r"^## Remote Build Caches\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, "SECURITY.md has no 'Remote Build Caches' section"
    return m.group(1)


def test_remote_hosts_reads_entries_and_skips_comments():
    sample = (
        "artifacts:\n"
        "  servers:\n"
        "  - url: https://one.example:11001\n"
        "    push: false\n"
        "#  - url: https://commented.example:11001\n"
        "  storage-service:\n"
        "    url: https://two.example:11002\n"
        "  url: pypi:not/a/server.tar.gz\n"
    )
    assert remote_hosts(sample) == {"one.example", "two.example"}


@pytest.mark.parametrize("config", CONFIGS)
def test_each_config_names_a_remote_cache(config):
    """The guard below is empty if the parser finds no server."""
    assert remote_hosts((REPO / config).read_text()), f"{config} names no remote"


@pytest.mark.parametrize("config", CONFIGS)
def test_security_md_names_every_remote_cache(config):
    section = security_section()
    missing = sorted(
        host for host in remote_hosts((REPO / config).read_text()) if host not in section
    )
    assert not missing, (
        f"{config} reads from {missing}; add each one to 'Remote Build Caches' "
        "in SECURITY.md and say who operates it"
    )


def test_multirunner_config_only_reads():
    """buildstream-ci.conf is the config of the publish build. Each server
    in it must be pull-only: CI holds no credential for them, and a build
    that writes to a shared cache can change another project's image."""
    lines = (REPO / "buildstream-ci.conf").read_text().splitlines()
    servers = [i for i, line in enumerate(lines) if SERVER_RE.match(line)]
    assert servers, "buildstream-ci.conf names no cache server"
    for i in servers:
        entry = []
        for line in lines[i + 1:]:
            if SERVER_RE.match(line) or (line and not line.startswith(" ")):
                break
            entry.append(line.strip())
        assert "push: false" in entry, f"{lines[i].strip()} is not 'push: false'"
