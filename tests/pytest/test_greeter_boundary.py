"""The production graph is composed by us: greetd + regreet on weston, no GNOME."""

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PRODUCTION_DEPS = REPO / "elements" / "xfce-linux" / "deps.bst"
STACK = REPO / "elements" / "oci" / "layers" / "xfce-linux-stack.bst"
OS_SERVICES = REPO / "elements" / "xfce-linux" / "os-services.bst"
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
    for path in (PRODUCTION_DEPS, OS_SERVICES, STACK, OCI):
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


def test_the_image_keeps_what_the_gnome_os_parent_supplied():
    """Without the parent image, each of these comes only from a list of ours.

    The first build of this composition had no findutils, procps, rsync,
    Wi-Fi supplicant, sound firmware, printing or fonts."""
    assert "xfce-linux/os-services.bst" in _active(PRODUCTION_DEPS)
    services = _active(OS_SERVICES)
    for element in (
        "bootstrap/findutils.bst", "components/procps.bst", "components/rsync.bst",
        "components/tar.bst", "components/sof-firmware.bst", "components/wireless-regdb-bin.bst",
        "gnomeos-deps/wpa-supplicant-config.bst", "gnomeos-deps/firewalld.bst",
        "gnomeos-deps/noto-cjk.bst", "core-deps/udisks2.bst", "components/cups-daemon.bst",
        "components/dosfstools.bst", "components/btrfs-progs.bst", "gnomeos-deps/flathub-config.bst",
    ):
        assert element in services, element
