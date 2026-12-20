"""capture-screenshots.yml must install via plain-test-qemu, not bcvk (#425).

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


def test_workflow_uses_plain_install_not_bcvk():
    assert "plain-test-qemu xfce-linux stable" in WF
    assert "iso-sd-boot" in WF
    assert "bcvk" not in WF
    assert not re.search(r"just generate-bootable-image(\s|$)", WF)


def test_workflow_stops_qemu_before_capture():
    assert WF.index("Make /dev/kvm usable") < WF.index("just output_dir=output plain-test-qemu")
    assert WF.index("just output_dir=output plain-test-qemu") < WF.index("xfce-linux-qemu-plain-installed.sock")
    assert WF.index("xfce-linux-qemu-plain-installed.sock") < WF.index("python3 -I scripts/capture-screenshots.py")


def test_workflow_is_read_only_and_uploads_serial_logs():
    assert "contents: read" in WF and "packages: read" in WF
    assert "contents: write" not in WF
    assert "xfce-linux-qemu-plain-*-serial.log" in WF


def test_recipe_forwards_install_options():
    for opt in ("--composefs-backend", "--bootloader systemd", "--filesystem",
                "--karg systemd.firstboot=no", "--karg splash", "--karg quiet",
                "--karg console=tty0", "--karg console=ttyS0",
                "--karg systemd.debug_shell=ttyS1"):
        assert opt in RECIPE, opt
