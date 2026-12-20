"""The `bootc` helper recipe must work for loopback installs in CI.

Run 50679663916 of capture-screenshots.yml failed with
"root partition 3 has type <none>" because the container had no host udev
database, and `-it` fails without a TTY. Pure source inspection.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
JUST = (REPO / "just/disk-image.just").read_text()

m = re.search(r"^bootc \*ARGS:\n((?:[ \t]+.*\n?|\n)+)", JUST, re.M)
assert m, "bootc recipe not found in just/disk-image.just"
BOOTC = m.group(1)


def test_bootc_mounts_host_udev_database():
    assert "-v /run/udev:/run/udev:ro" in BOOTC


def test_bootc_only_uses_tty_flag_when_attached_to_tty():
    # No unconditional -it on the podman run line.
    for line in BOOTC.splitlines():
        if "tty_flag=-it" in line:
            assert "[ -t 0 ]" in line and "[ -t 1 ]" in line
        else:
            assert not re.search(r"(^|\s)-it(\s|\\|$)", line), line
    assert "$tty_flag" in BOOTC
