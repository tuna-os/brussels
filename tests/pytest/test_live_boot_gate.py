"""The merge gate of brussels#160: both workflows boot through one script."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
ISO_WF = (ROOT / ".github/workflows/build-iso.yml").read_text()
MULTI_WF = (ROOT / ".github/workflows/build-multirunner.yml").read_text()
SCRIPT = ROOT / "scripts/live-boot-check.sh"
GATE = "github.event_name == 'workflow_dispatch' && inputs.boot_test"


def test_script_requires_live_and_session_ready():
    text = SCRIPT.read_text()
    assert "XFCE_LINUX_LIVE_READY" in text
    assert "XFCE_LINUX_SESSION_READY" in text
    assert "TUNAOS_BRANDING_" in text


def test_both_workflows_call_the_script():
    assert "scripts/live-boot-check.sh" in ISO_WF
    assert "scripts/live-boot-check.sh" in MULTI_WF
    # The inline QEMU body moved out of build-iso.yml.
    assert "qemu-system-x86_64" not in ISO_WF


def test_boot_test_input_defaults_false():
    m = re.search(r"boot_test:\n(?:\s+.*\n){1,4}?\s+default: (\w+)", MULTI_WF)
    assert m and m.group(1) == "false"


def test_boot_test_builds_an_iso_and_boots_it_without_a_push():
    build = MULTI_WF[
        MULTI_WF.index("- name: Build live ISO from the exported image"):MULTI_WF.index("- name: Upload build logs")
    ]
    assert build.count(GATE) == 2  # the ISO build and its upload
    assert "iso-sd-boot xfce-linux" in build
    job = MULTI_WF[MULTI_WF.index("\n  boot_test:\n    name:"):MULTI_WF.index("\n  secure_boot_sign:\n")]
    assert GATE in job
    assert "needs: build_final" in job
    # build_final can run in the AWS pool, which has no /dev/kvm.
    assert "runs-on: ubuntu-26.04" in job
    for block in (build, job):
        assert "secrets." not in block
        assert "podman push" not in block
