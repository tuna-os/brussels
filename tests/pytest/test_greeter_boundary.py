"""The production graph is composed by us: greetd + regreet on weston, no GNOME."""

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PRODUCTION_DEPS = REPO / "elements" / "xfce-linux" / "deps.bst"
STACK = REPO / "elements" / "oci" / "layers" / "xfce-linux-stack.bst"
OCI = REPO / "elements" / "oci" / "xfce-linux.bst"


def _active(path):
    return "\n".join(
        line for line in path.read_text().splitlines()
        if not line.lstrip().startswith("#")
    )


def test_production_deps_use_greetd_regreet_on_weston():
    deps = _active(PRODUCTION_DEPS)
    assert "xfce-linux/greetd.bst" in deps
    assert "xfce-linux/regreet.bst" in deps
    assert "components/weston.bst" in deps


def test_no_gnome_stack_in_the_image_graph():
    for path in (PRODUCTION_DEPS, STACK, OCI):
        text = _active(path)
        for banned in (
            "gdm", "cage", "gnomeos/stack", "gnomeos/image",
            "meta-gnome-core-shell", "sdk-platform",
        ):
            assert banned not in text, f"{banned} in {path.name}"


def test_greetd_hosts_regreet_on_weston_kiosk_shell():
    text = (REPO / "elements" / "xfce-linux" / "greetd.bst").read_text()
    assert "cage" not in text
    assert "weston --shell=kiosk-shell.so -- /usr/bin/regreet" in text
    assert "components/weston.bst" in text
