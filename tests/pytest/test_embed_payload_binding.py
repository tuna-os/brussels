"""embed-oci-payload.sh binds the whole ISO to payload_ref (brussels#298)."""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "embed-oci-payload.sh"
SRC_ETC = REPO / "xfce-linux" / "src" / "etc" / "bootc-installer"
STABLE = "ghcr.io/tuna-os/xfce-linux:stable"

# Stand-in for `podman run ... -v <dir>:/layout`: writes a one-image layout.
FAKE_PODMAN = """#!/usr/bin/bash
for a in "$@"; do
  case "$a" in *:/layout) d="${a%:/layout}";; esac
done
m=$(printf 'a%.0s' {1..64}); c=$(printf 'b%.0s' {1..64})
mkdir -p "$d/blobs/sha256"
echo '{"manifests":[{"digest":"sha256:'"$m"'"}]}' > "$d/index.json"
echo '{"config":{"digest":"sha256:'"$c"'"}}' > "$d/blobs/sha256/$m"
echo '{"os":"linux","architecture":"amd64"}' > "$d/blobs/sha256/$c"
"""


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_embed_binds_installer_to_payload_ref(tmp_path):
    root = tmp_path / "root"
    (root / "etc/bootc-installer").mkdir(parents=True)
    (root / "etc/tuna-installer").mkdir(parents=True)
    for name in ("recipe.json", "images.json"):
        shutil.copy(SRC_ETC / name, root / "etc/bootc-installer" / name)
    shutil.copy(SRC_ETC / "images.json", root / "etc/tuna-installer/images.json")

    bindir = tmp_path / "bin"
    bindir.mkdir()
    podman = bindir / "podman"
    podman.write_text(FAKE_PODMAN)
    podman.chmod(podman.stat().st_mode | stat.S_IXUSR)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}

    subprocess.run(
        ["bash", str(SCRIPT), str(tmp_path / "p.oci"), STABLE, str(root), "tools"],
        check=True, env=env, capture_output=True,
    )

    etc = root / "etc"
    receipt = json.loads((etc / "bootc-installer/media-input.json").read_text())
    assert receipt["image"] == STABLE
    assert receipt["targetImgref"] == STABLE
    assert json.loads((etc / "bootc-installer/recipe.json").read_text())["imgref"] == STABLE
    for catalog in ("bootc-installer", "tuna-installer"):
        data = json.loads((etc / catalog / "images.json").read_text())
        assert data["default_image"] == STABLE
        assert [i["imgref"] for i in data["images"]] == [STABLE]
