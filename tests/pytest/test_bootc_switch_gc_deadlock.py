"""brussels#353: the image's bootc must not deadlock in `bootc switch`.

bootc 1.16.7 (gnome-build-meta 50.4) never ends `bootc switch` or `bootc
upgrade` on a composefs system: its GC asks for an exclusive flock on
/sysroot/composefs while the pull-time handle of the same process holds a
shared one (bootc-dev/bootc#2364, fixed in v1.16.8). tunaOS image-installer
run 47172222668 logged "Starting composefs garbage collection" and then
nothing for 2400 s.

The image takes bootc from the junction unless gnome-build-meta.bst
overrides gnomeos-deps/bootc.bst, so this test checks that bootc in the
image is the local element and that its release is 1.16.8 or newer.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
JUNCTION = REPO / "elements" / "gnome-build-meta.bst"
BOOTC = REPO / "elements" / "gnomeos-deps" / "bootc.bst"
FIXED = (1, 16, 8)


def test_the_junction_takes_bootc_from_this_project():
    overrides = yaml.safe_load(JUNCTION.read_text())["config"]["overrides"]
    target = overrides.get("gnomeos-deps/bootc.bst")
    assert target, "gnome-build-meta's bootc (1.16.7 at 50.4) is in the image"
    assert (REPO / "elements" / target).is_file()


def test_the_bootc_release_has_the_gc_deadlock_fix():
    sources = yaml.safe_load(BOOTC.read_text())["sources"]
    git = next(s for s in sources if s["kind"] == "git_repo")
    assert git["url"].endswith("bootc-dev/bootc.git")
    match = re.match(r"v(\d+)\.(\d+)\.(\d+)-", git["ref"])
    assert match, git["ref"]
    assert tuple(int(x) for x in match.groups()) >= FIXED
