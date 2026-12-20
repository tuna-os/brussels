"""capture-screenshots.yml must build its disk with bcvk, not host loopback (#425).

Pure source inspection.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WF = (REPO / ".github/workflows/capture-screenshots.yml").read_text()
JUST = (REPO / "just/disk-image.just").read_text()

m = re.search(r"^generate-bootable-image-bcvk[^\n]*:\n((?:[ \t]+.*\n?|\n)+)", JUST, re.M)
assert m, "generate-bootable-image-bcvk recipe not found"
RECIPE = m.group(1)


def test_workflow_uses_bcvk_recipe_not_loopback():
    assert "just generate-bootable-image-bcvk" in WF
    assert not re.search(r"just generate-bootable-image(\s|$)", WF)


def test_bcvk_is_pinned_to_a_tag_or_rev():
    line = next(l for l in WF.splitlines() if "cargo install" in l)
    assert "--locked" in line
    assert re.search(r"--(tag\s+v?\d|rev\s+[0-9a-f]{7,})", line), line


def test_workflow_installs_bcvk_runtime_deps_and_checks_cargo():
    assert "virtiofsd" in WF
    assert "command -v cargo" in WF


def test_kvm_step_runs_before_disk_generation():
    assert WF.index("Make /dev/kvm usable") < WF.index("just generate-bootable-image-bcvk")


def test_recipe_forwards_install_options():
    for opt in ("--composefs-backend", "--bootloader systemd", "--filesystem",
                "--karg systemd.firstboot=no", "--karg splash", "--karg quiet",
                "--karg console=tty0", "--karg console=ttyS0",
                "--karg systemd.debug_shell=ttyS1"):
        assert opt in RECIPE, opt
