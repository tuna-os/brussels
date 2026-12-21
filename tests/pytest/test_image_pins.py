"""Keep the shared image digest check wired into the Unit Tests job."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "test.yml"
EXTRA_FILES = (
    "iso.justfile",
    "scripts/test_ownership_buildstream.py",
    "tools/bst-dashboard.py",
    "variants/retro/Containerfile",
    "xfce-linux/Containerfile",
    "xfce-linux/payload_ref",
    "xfce-linux/src/etc/bootc-installer/images.json",
    "xfce-linux/src/etc/bootc-installer/recipe.json",
)


def test_shared_image_pin_check_is_wired_into_unit_tests():
    workflow = WORKFLOW.read_text()
    step = re.search(
        r"(?ms)^      - name: Check image digest pins\n"
        r"        run: \|\n(?P<run>(?:          .*\n)+)",
        workflow,
    )
    assert step, "Unit Tests must run the shared image digest pin check"

    run = step.group("run")
    assert re.search(
        r"https://raw\.githubusercontent\.com/tuna-os/\.github/"
        r"[0-9a-f]{40}/scripts/check-image-digest-pins\.py",
        run,
    ), "shared checker URL must pin a full commit SHA"
    assert re.search(r"(?m)^          python3 check-image-digest-pins\.py\b", run)
    for path in EXTRA_FILES:
        assert f"--extra {path}" in run, f"shared checker must scan {path}"
