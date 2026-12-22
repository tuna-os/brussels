"""Guard the remote-execution configuration against silent local fallback."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ACTION = (REPO / ".github/actions/generate-bst-ci-config/action.yml").read_text()
WORKFLOW = (REPO / ".github/workflows/build-and-publish-xfce-linux.yml").read_text()


def test_remote_execution_uses_mtls_for_every_service():
    assert ACTION.count("url: https://cache.projectbluefin.io:11002") >= 5
    assert "client-key: /src/client.key" in ACTION
    assert "client-cert: /src/client.crt" in ACTION
    for service in ("execution-service:", "storage-service:", "action-cache-service:"):
        assert service in ACTION


def test_remote_execution_fails_closed():
    assert "remote execution was requested but CASD client credentials are missing" in ACTION
    assert "Remote Execution Configuration" in WORKFLOW
    assert "remote execution requested but not engaged" in WORKFLOW


def test_credentials_are_removed_even_after_failure():
    cleanup = re.search(
        r"- name: Remove CASD client credentials\n(?P<body>(?:\s+.*\n)+)", WORKFLOW
    )
    assert cleanup
    assert "if: always()" in cleanup.group("body")
    assert "rm -f client.key client.crt" in cleanup.group("body")



def test_local_only_config_keeps_runner_defaults():
    assert "BUILDERS=12" in ACTION
    assert "logdir: /src/logs" in ACTION


def test_junctions_match_dakota():
    """Junction elements reuse Dakota's artifacts only with Dakota's keys.

    tuna-os/bst-ci#142: cache.projectbluefin.io serves junction elements
    whose refs, patch queues and options match projectbluefin/dakota.
    """
    fdsdk = (REPO / "elements/freedesktop-sdk.bst").read_text()
    gnome = (REPO / "elements/gnome-build-meta.bst").read_text()
    # The ref values move with Dakota: follow-dakota.yml copies them daily, so
    # pinning one here fails every PR that workflow opens. Assert the shape
    # (tracked branch, `git describe` ref) and leave the value to the bot.
    assert "track: freedesktop-sdk-26.08*" in fdsdk
    assert re.search(r"^  ref: freedesktop-sdk-26\.08\.\d+-\d+-g[0-9a-f]{40}$", fdsdk, re.M)
    assert "path: patches/freedesktop-sdk-dakota" in fdsdk
    assert "track: gnome-51" in gnome
    assert re.search(r"^  ref: 51\.\d+(-\d+)?-g[0-9a-f]{40}$", gnome, re.M)
    # The bot does not copy options, and gnome-build-meta's default differs.
    assert re.search(r"^    recc: passthrough$", gnome, re.M)
    assert "x86_64_v3: false" in fdsdk and "x86_64_v3: false" in gnome
    assert (REPO / "patches/gnome-build-meta/0100-generated-boot-keys-mr-4289.patch").is_file()
    assert not (REPO / "patches/gnome-build-meta/4289.patch").exists()
